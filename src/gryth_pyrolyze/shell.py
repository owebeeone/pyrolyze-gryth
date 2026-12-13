"""Shared interactive form model. Adapters retain native controls by item key."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from time import monotonic

from gryth import ToolLink

from .appearance import THEMES, download, landscape


@dataclass(frozen=True)
class Item:
    id: str
    kind: str
    label: str
    action: Callable | None = None
    value: object = None
    enabled: bool = True
    row: str = ""
    weight: float = 1.0


def settings_form(tab):
    d = tab.desk
    k = tab.keys
    a = tab.read(k.APPEARANCE)
    change = tab.read(k.SET_APPEARANCE)
    allowed = not d.read_only and bool(change)
    result = [Item("display", "heading", "Display")]
    for key, label, val, step, low, high in (
        ("zoom", "Scale", a.zoom, 0.05, 0.7, 1.5),
        ("font_scale", "Font scale", a.font_scale, 0.5, 5, 15),
    ):

        def adjust(direction, key=key, step=step, low=low, high=high):
            v = getattr(d.appearance.get(), key)
            change(**{key: max(low, min(high, v + step * direction))})

        result.extend(
            [
                Item(key, "label", label, row=key, weight=3),
                Item(
                    key + "-",
                    "button",
                    "−",
                    partial(adjust, -1),
                    enabled=allowed and val > low,
                    row=key,
                ),
                Item(
                    key + "-value",
                    "number",
                    f"{val:.0%}" if key == "zoom" else f"{val:g}",
                    row=key,
                    weight=2,
                ),
                Item(
                    key + "+",
                    "button",
                    "+",
                    partial(adjust, 1),
                    enabled=allowed and val < high,
                    row=key,
                ),
            ]
        )
    result.append(Item("theme", "heading", "Theme"))
    for i, (key, t) in enumerate(THEMES.items()):
        result.append(
            Item(
                key,
                "card",
                t.label,
                partial(change, theme=key) if change else None,
                key == a.theme,
                allowed,
                "palette" + str(i // 2),
            )
        )
    url_hint = "One wide image across the desk. A custom HTTPS image overrides the theme wallpaper."
    if not d.image_hosts:
        url_hint += "  Custom images require an approved host."
    result.extend(
        [
            Item("wallpaper", "heading", "Wallpaper"),
            Item("instructions", "hint", url_hint),
            Item(
                "themed",
                "check",
                "Use the theme’s wallpaper",
                lambda: change(themed=not a.themed),
                a.themed,
                allowed,
            ),
            Item(
                "url",
                "input",
                "https://… custom image URL (overrides the theme wallpaper)",
                lambda url: change(wallpaper=url.strip()),
                a.wallpaper,
                allowed and bool(d.image_hosts or a.wallpaper),
            ),
        ]
    )
    if d.host.image_status:
        result.append(Item("image-status", "hint", d.host.image_status))
    scope = (
        "This desk is in memory. Layout reset is unavailable."
        if not d.store
        else "Layout is saved here. Reset layout keeps your separate appearance."
        if d.external
        else "This desk is saved locally. Reset layout restores the initial desk and all display defaults."
    )
    if any(op in ("save", "restore", "reset") for op, _ in d.errors):
        scope += " A storage operation failed. Check the desk file before relying on saved changes."
    result.extend(
        [
            Item("desk", "heading", "Desk"),
            Item("scope", "hint", scope),
            Item(
                "reset",
                "button",
                "Reset layout",
                tab.read(k.RESET_LAYOUT),
                enabled=bool(d.store) and allowed,
            ),
        ]
    )
    return result


class Mount:
    def __init__(self, shell, kind, tab=None, build=None):
        self.shell, self.kind, self.tab, self.build = shell, kind, tab, build

    def attach(self, widget):
        surface = self.shell.module.Surface(widget, self)
        self.shell.views[id(widget)] = surface
        self.shell.desk.changed()

    def detach(self, widget):
        view = self.shell.views.pop(id(widget), None)
        if view:
            view.close()

    def items(self):
        if self.kind == "bar":
            return self.shell.toolbar()
        if self.kind == "rail":
            return self.shell.rail()
        if self.tab.retired:
            return []
        return self.build(self.tab)


class BaseSurface:
    """Only the form layout is shared. Magic Tabs owns native page placement."""

    def __init__(self, widget, mount):
        self.widget, self.mount = widget, mount
        self.shell = mount.shell
        self.kind = mount.kind
        self.controls = {}
        self.items = {}
        self.last = None

    def invoke(self, key, *args):
        item = self.items.get(key)
        if (
            item
            and item.action
            and item.enabled
            and id(self.widget) in self.shell.views
            and not (self.mount.tab and self.mount.tab.retired)
        ):
            if self.mount.tab and self.shell.desk.live(self.mount.tab.id):
                self.mount.tab.last_control = key
                self.shell.desk.workbench.select(self.mount.tab.id)
            self.shell.desk.safe("action", key, item.action, *args)
            self.shell.desk.changed()

    def is_child(self):
        bar = next((v for v in self.shell.views.values() if v.kind == "bar"), None)
        return bar and self.window() is not None and self.window() != bar.window()

    def accessible(self, item):
        return {
            "zoom-": "Decrease scale",
            "zoom+": "Increase scale",
            "font_scale-": "Decrease font scale",
            "font_scale+": "Increase font scale",
            "collapse": "Expand or collapse sidebar",
            "back": "Return to application",
        }.get(item.id, item.label)

    def refresh(self):
        d = self.shell.desk
        appearance = d.appearance.get()
        self.a = appearance
        self.t = appearance.palette
        self.bg = self.t.panel if self.kind == "rail" else self.t.window
        width = self.shell.rail_width() if self.kind == "rail" else self.width()
        key = (
            d.serial,
            width,
            self.viewport_height(),
            appearance,
            self.shell.image_version,
        )
        if key == self.last:
            return
        self.last = key
        try:
            rows = self.mount.items()
        except Exception:
            d.error("render", self.kind)
            rows = [Item("error", "hint", "This tool could not render.")]
            self.last = (d.serial, *key[1:])
        self.items = {item.id: item for item in rows}
        for name in set(self.controls) - self.items.keys():
            self.remove(self.controls.pop(name))
        z = appearance.zoom
        font = 15 * z * appearance.font_scale / 10
        gap = max(3, round(8 * z))
        pad = round(14 * z)
        total = max(1, width - 2 * pad - (13 if self.kind == "rail" else 0))
        y = pad
        self.begin(width)
        groups = []
        for item in rows:
            if groups and item.row and item.row == groups[-1][0].row:
                groups[-1].append(item)
            else:
                groups.append([item])
        for group in groups:
            if group[0].kind == "card" and total < 2 * (74 * z + 7 * font):
                lanes = [[item] for item in group]
            elif group[0].kind == "label" and len(group) == 4 and total < 14 * font:
                lanes = [group[:1], group[1:]]
            else:
                lanes = [group]
            for lane in lanes:
                available = total - gap * (len(lane) - 1)
                weight = sum(i.weight for i in lane)
                x = pad
                h = 0
                for item in lane:
                    w = max(1, round(available * item.weight / weight))
                    size = max(
                        9,
                        round(
                            font
                            * {"heading": 1.08, "hint": 0.8, "card": 0.82}.get(
                                item.kind, 0.88
                            )
                        ),
                    )
                    height = max(
                        round((52 if item.kind == "card" else 32) * z), size + 12
                    )
                    if item.kind == "hint":
                        height = max(
                            height,
                            round(
                                size * 1.5 * (1 + len(item.label) * size * 0.58 // w)
                            ),
                        )
                    if item.kind == "heading":
                        y += round(4 * z)
                    h = max(h, height)
                    self.put(item, (x, y, w, height), size)
                    x += w + gap
                y += h + gap
        self.end(y + pad)


class Shell:
    def __init__(self, desk, module):
        self.desk, self.module = desk, module
        self.views = {}
        self.bar = Mount(self, "bar")
        self.sidebar = Mount(self, "rail")
        self.image_status = ""
        self.image = None
        self.url = None
        self.image_version = 0
        self.future = None
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="wallpaper")
        self.due = 0
        self.updated = None
        self.save_after = None
        self.alive = True
        self.last_state = None
        self.after_join = None
        self.pending_drop = None
        self.modal = False

    def resize(self, width):
        self.desk.sidebar_width = max(150, min(420, round(width)))
        self.desk.changed()

    def show_debug(self):
        if self.desk.navigation.allow_debug:
            self.desk.debug = True
            self.desk.collapsed = False
            self.desk.changed()

    def back(self):
        self.desk.debug = False
        self.desk.collapsed = False
        self.desk.changed()
        self.focus_menu = True

    focus_menu = False

    def expanded(self):
        return self.desk.debug and self.desk.navigation.allow_debug

    def rail_width(self):
        d = self.desk
        if not self.expanded() and d.navigation.navigation:
            return 1
        return 82 if d.collapsed else d.sidebar_width

    def collapse(self):
        self.desk.collapsed = not self.desk.collapsed
        self.desk.changed()

    def menu_width(self):
        return self.rail_width() if self.rail_width() > 1 else 145

    def tear_out(self, tab_id, point):
        from pyrolyze.magic_tabs import Applied

        if isinstance(self.desk.workbench.detach(tab_id), Applied):
            self.pending_drop = (self.desk.sessions[tab_id], point)

    def toggle_float(self):
        work = self.desk.workbench
        active = work.presentation.active
        if active is not None:
            if any(f.tab.id == active for f in work.presentation.floating):
                self.desk.reveal(active)
            else:
                work.detach(active)

    def split(self):
        a = self.desk.workbench.presentation
        for region in a.regions:
            if any(t.id == a.active for t in region.tabs):
                self.desk.workbench.split(a.active, region=region.id, edge="right")
                return

    def join(self):
        board = self.desk.workbench
        active = self.desk.sessions.get(board.presentation.active)
        if board.join() is True and active:
            self.after_join = active

    def toolbar(self):
        return [
            Item(
                "menu",
                "primary",
                "☰" if self.desk.collapsed else "☰  " + self.desk.navigation.brand,
                self.popup,
            )
        ]

    def actions(self):
        d = self.desk
        state = d.workbench.presentation
        active = state.active
        floating = any(f.tab.id == active for f in state.floating)
        return [
            Item("panes", "heading", "Tabs"),
            Item(
                "split",
                "button",
                "Split",
                self.split,
                enabled=bool(active) and not floating,
            ),
            Item(
                "join",
                "button",
                "Unsplit / Join",
                self.join,
                enabled=len(state.regions) > 1,
            ),
            Item(
                "float",
                "button",
                "Dock" if floating else "Float",
                self.toggle_float,
                enabled=bool(active),
            ),
            Item(
                "close",
                "button",
                "Close tab",
                lambda: d.close(active),
                enabled=bool(active),
            ),
            Item(
                "settings",
                "button",
                "Settings",
                d.settings,
                enabled="gryth.settings" in d.tools,
            ),
        ]

    def popup(self):
        bar = next(v for v in self.views.values() if v.kind == "bar")
        self.modal = True
        try:
            bar.menu(self.menu())
        finally:
            self.modal = False

    def menu(self):
        d = self.desk
        actions = (
            list(d.navigation.navigation(d))
            if d.navigation.navigation and not self.expanded()
            else self.launchers()
        )
        actions = [i for i in actions if i.id != "gryth.settings"]
        actions.extend(
            [
                Item("workspace", "heading", "Workspace"),
                *self.windows(),
                Item(
                    "reset",
                    "button",
                    "Reset layout",
                    d.reset,
                    enabled=bool(d.store) and not d.read_only,
                ),
                *self.actions(),
            ]
        )
        if self.expanded():
            actions.append(Item("return", "button", "Return to application", self.back))
        elif d.navigation.allow_debug:
            actions.append(
                Item("debug", "button", "Show Gryth debug panel", self.show_debug)
            )
        return actions

    def windows(self):
        d = self.desk
        return [
            Item(
                f"window-{t.id}",
                "choice",
                f"{t.title}  ·  {t.id}",
                partial(d.reveal, t.id),
                t.id == d.workbench.presentation.active,
            )
            for t in d.sessions.values()
            if not t.retired
        ]

    def launchers(self):
        d = self.desk
        rows = [Item("tools", "heading", "Tools")]
        for name, tool in d.tools.items():
            if name == "gryth.help":
                continue
            params = (
                {"document": d.document_id}
                if any(f.name == "document" and f.required for f in tool.link_fields)
                else {}
            )
            rows.append(
                Item(
                    name,
                    "button",
                    tool.label,
                    partial(d.open, ToolLink(name, params)),
                    enabled=not params or bool(d.document_id),
                )
            )
        if d.commands:
            rows.append(Item("commands", "heading", "Commands"))
        for name, c in d.commands.items():
            rows.append(
                Item(
                    "command-" + name,
                    "button",
                    c.label + ("  " + c.hotkey if c.hotkey else ""),
                    partial(d.dispatch, name),
                    enabled=d.enabled(name),
                )
            )
        return rows

    def shortcut(self, chord):
        d = self.desk
        if self.modal or chord.casefold() in {
            "mod+q",
            "mod+w",
            "mod+c",
            "mod+x",
            "mod+v",
            "mod+z",
        }:
            return False
        names = [
            name
            for name, c in d.commands.items()
            if c.hotkey and c.hotkey.casefold() == chord.casefold()
        ]
        if len(names) > 1:
            d.error("shortcut collision", "desktop")
            return False
        return bool(names and d.dispatch(names[0]))

    def rail(self):
        d = self.desk
        if self.rail_width() == 1:
            return []
        rows = [
            Item(
                "collapse", "button", "›" if d.collapsed else "Collapse", self.collapse
            )
        ]
        if self.expanded():
            rows.append(
                Item(
                    "back",
                    "button",
                    "↩" if d.collapsed else "Return to application",
                    self.back,
                )
            )
        if d.collapsed:
            return rows
        if d.navigation.content and not self.expanded():
            return rows + list(d.navigation.content(d))
        rows.extend(self.actions())
        rows.extend(i for i in self.launchers() if i.id != "gryth.settings")
        rows.append(Item("windows", "heading", "Windows"))
        rows.extend(self.windows())
        if self.expanded():
            rows.extend(
                [
                    Item("debug", "heading", "Developer"),
                    Item(
                        "health",
                        "hint",
                        f"{len(d.plugins)} plugins · {len(d.sessions)} bindings",
                    ),
                    Item(
                        "readonly",
                        "check",
                        "Read only",
                        lambda: d.mode.set(not d.read_only),
                        d.read_only,
                    ),
                ]
            )
            t = d.sessions.get(d.workbench.presentation.active)
            if t:
                rows.append(
                    Item(
                        "context",
                        "hint",
                        f"{t.tool_id} · source {t.source or 'none'} · route {t.route}",
                    )
                )
            for i, (kind, name) in enumerate(d.errors[-3:]):
                rows.append(Item(f"error{i}", "hint", kind + " · " + name))
        return rows

    def wallpaper(self):
        a = self.desk.appearance.get()
        if self.image is not None:
            return self.image
        return landscape(a.palette.scheme) if a.themed else None

    def poll_image(self):
        url = self.desk.appearance.get().wallpaper
        if self.url != url:
            self.url = url
            self.image = None
            self.image_version += 1
            if self.future:
                self.future.cancel()
            self.future = None
            self.due = monotonic() + 0.5 if url else 0
            self.image_status = "Loading wallpaper…" if url else ""
        if self.due and monotonic() >= self.due:
            self.due = 0
            self.future = self.pool.submit(download, url, self.desk.image_hosts)
        if self.future and self.future.done():
            try:
                self.image = self.future.result()
                self.image_status = ""
            except Exception:
                self.image_status = (
                    "Wallpaper unavailable. Check the URL and approved hosts."
                )
            self.image_version += 1
            self.future = None

    def tick(self):
        if not self.alive:
            return
        d = self.desk
        if d.resetting:
            d.finish_reset()
            return
        if d.pending_floats:
            active = d.workbench.snapshot.active
            for id in d.pending_floats:
                d.workbench.detach(id)
            d.pending_floats.clear()
            if active is not None:
                d.workbench.select(active)
        a = d.workbench.presentation
        if a is not self.last_state:
            self.last_state = a
            windows = []
            for t in tuple(d.sessions.values()):
                placement = next(
                    (r.id for r in a.regions if any(x.id == t.id for x in r.tabs)),
                    "floating",
                )
                if not t.retired:
                    windows.append((t.id, t.title, placement))
                t.atoms[d.keys.PLACEMENT].set(placement)
                t.atoms[d.keys.FOCUSED].set(a.active == t.id)
            d.windows.set(tuple(windows))
            d.changed()
        self.poll_image()
        for v in tuple(self.views.values()):
            v.refresh()
        if self.after_join:
            tab = self.after_join
            self.after_join = None
            for v in self.views.values():
                if v.mount.tab is tab:
                    enabled = [i for i in v.items.values() if i.action and i.enabled]
                    if enabled:
                        target = next(
                            (
                                i
                                for i in enabled
                                if i.id == getattr(tab, "last_control", None)
                            ),
                            enabled[0],
                        )
                        v.focus_control(target.id)
                    break
        if self.pending_drop:
            tab, point = self.pending_drop
            if not any(f.tab.id == tab.id for f in a.floating):
                self.pending_drop = None
            else:
                for view in self.views.values():
                    if view.mount.tab is tab and view.width() > 5 and view.is_child():
                        self.pending_drop = None
                        view.place_float(point)
                        break
        if self.focus_menu:
            for v in self.views.values():
                if v.kind == "bar":
                    v.focus()
            self.focus_menu = False
        signature = (
            d.workbench.snapshot.revision,
            d.sidebar_width,
            d.appearance.get(),
            d.document_id,
            tuple((t.id, t.route) for t in d.sessions.values()),
        )
        if self.updated != signature:
            self.updated = signature
            self.save_after = monotonic() + 0.35
        if self.save_after and monotonic() > self.save_after:
            self.save_after = None
            d.save()

    def close(self):
        self.alive = False
        self.pool.shutdown(wait=False, cancel_futures=True)
