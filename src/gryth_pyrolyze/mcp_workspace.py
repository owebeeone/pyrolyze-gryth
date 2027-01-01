"""Opt-in workspace controls for a Gryth MCP session, dispatched on its UI thread."""
from dataclasses import asdict, dataclass
from io import BytesIO
from typing import Any, Callable, Literal

from pyrolyze.magic_tabs import Rejected


@dataclass(frozen=True)
class Button:
    """A live application-approved action. Recreated on each query or press."""
    id: str
    label: str
    enabled: bool
    press: Callable[[], None]


def _window(desk, tab_id):
    if tab_id is None:
        bar = next((v for v in desk.host.views.values() if v.kind == "bar"), None)
        window = bar.window() if bar else None
    else:
        host = desk._floating_host(tab_id)
        if host is None:
            raise ValueError("Expected a floating tab ID")
        window = next((c.window() for c in desk.host.captions.values() if c.floating is host), None)
    if window is None or not window.isVisible():
        raise ValueError("Window is not visible yet")
    return window


def _capture(desk, tab_id):
    from PIL import Image

    window = _window(desk, tab_id)
    frame = window.grab().toImage()
    if frame.isNull():
        raise ValueError("Cannot capture this window")
    frame = frame.convertToFormat(frame.Format.Format_RGBA8888)
    image = Image.frombytes("RGBA", (frame.width(), frame.height()), bytes(frame.constBits()))
    out = BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def install(server, desk, ui, *, buttons=None, describe=None, snapshots=False):
    """Expose docking and optionally application-approved actions and Qt window images."""
    def writable():
        if desk.read_only:
            raise ValueError("Desktop is read-only")


    def current(tab_id):
        if not desk.live(tab_id):
            raise ValueError("Unknown or closed tab. Refresh inspect_workspace.")
        return desk.sessions[tab_id]

    def state():
        layout = desk.workbench.presentation
        tree = layout.docking_layout
        tabs = []
        for t in layout.tabs:
            tab = current(t.id)
            row = dict(tab_id=t.id, title=t.title, tool=tab.tool_id)
            if describe:
                row["context"] = describe(tab)
            tabs.append(row)
        return dict(revision=layout.revision, active=layout.active, tabs=tabs,
                    layout=tree if isinstance(tree, str) else asdict(tree),
                    regions=[dict(id=r.id, selected=r.selected, tabs=[t.id for t in r.tabs])
                             for r in layout.regions],
                    floating=[dict(tab_id=f.tab.id, home=f.home) for f in layout.floating])

    @server.tool()
    async def inspect_workspace() -> dict[str, Any]:
        """Get the live docking tree, tab and tool IDs, selected tabs and floating windows."""
        return await ui(state)

    @server.tool()
    async def manage_tab(tab_id: int, action: Literal["focus", "detach", "dock", "move", "split"],
                         region: str | None = None, edge: Literal["left", "right", "above", "below"] | None = None,
                         revision: int | None = None) -> dict[str, Any]:
        """Focus, detach or dock a tab. Move to a region or split at its edge. Optional layout revision guards stale requests."""
        def change():
            writable()
            bench = desk.workbench
            current(tab_id)
            if revision is not None and bench.presentation.revision != revision:
                raise ValueError("Layout changed. Refresh inspect_workspace.")
            if action in ("move", "split"):
                if not region or not any(r.id == region for r in bench.presentation.regions):
                    raise ValueError("Supply a current region ID")
                if desk._floating_host(tab_id) is not None:
                    raise ValueError("Dock the tab before moving it")
                if action == "split":
                    if not edge:
                        raise ValueError("Split requires an edge")
                    result = bench.split(tab_id, region=region, edge=edge)
                else:
                    if edge:
                        raise ValueError("Only split accepts an edge")
                    result = bench.move(tab_id, region=region)
            else:
                if edge or region:
                    raise ValueError("Only move and split accept a region")
                result = {"focus": desk.focus, "detach": bench.detach, "dock": desk.dock}[action](tab_id)
            if isinstance(result, Rejected):
                raise ValueError(result.reason)
            return state()
        return await ui(change)

    if snapshots and desk.backend == "qt6":
        from mcp.server.fastmcp import Image

        @server.tool()
        async def capture_window(tab_id: int | None = None) -> Image:
            """PNG of this application's main window, or a detached window by floating tab ID."""
            data = await ui(lambda: _capture(desk, tab_id))
            return Image(data=data, format="png")

    if buttons is None:
        return

    def actions(tab_id):
        tab = current(tab_id)
        if not (desk._floating_host(tab_id) or any(
                r.selected == tab_id for r in desk.workbench.presentation.regions)):
            raise ValueError("Focus this tab before inspecting its buttons")
        result = {}
        for button in buttons(tab):
            if button.id in result:
                raise ValueError("Ambiguous button ID")
            result[button.id] = button
        return result

    @server.tool()
    async def list_buttons(tab_id: int) -> list[dict]:
        """List visible buttons the application exposes on the selected or floating tab."""
        return await ui(lambda: [dict(id=b.id, label=b.label, enabled=b.enabled and not desk.read_only)
                                 for b in actions(tab_id).values()])

    @server.tool()
    async def press_button(tab_id: int, button_id: str) -> dict[str, Any]:
        """Invoke one enabled button from list_buttons. Refresh after the UI updates."""
        def press():
            writable()
            button = actions(tab_id).get(button_id)
            if not button or not button.enabled:
                raise ValueError("Button unavailable. Refresh list_buttons.")
            button.press()
            return dict(tab_id=tab_id, pressed=button_id)
        return await ui(press)
