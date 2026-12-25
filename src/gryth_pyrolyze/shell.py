"""Shared interactive form model. Adapters retain native controls by item key."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from time import monotonic
import webbrowser

from pyrolyze.desktop import PanelItem as Item
from pyrolyze.motion import LayoutMotion

from gryth import ToolLink

from .appearance import ANIMATIONS, THEMES, Wallpaper, download, landscape, swatch, valid_color
from .color_picker import ColorEntry, pick_color
from .geometry import capture_qt_window, restore_qt_window
from .scrollbar import Scrollbar


@dataclass(frozen=True)
class MenuAction:
    """One persistent checkable choice, keyed within its button."""

    object_name: str
    label: str
    checked: bool
    action: Callable[[], None]


@dataclass(frozen=True, kw_only=True)
class PanelControl(Item):
    """Optional native identity, accessibility and lifetime hooks for a panel row."""

    object_name: str = ""
    tooltip: str = ""
    accessible_name: str = ""
    on_mount: Callable[[object], None] | None = None
    on_unmount: Callable[[object], None] | None = None
    menu_actions: tuple[MenuAction, ...] = ()

    def __post_init__(self):
        names = {entry.object_name for entry in self.menu_actions}
        if "" in names or len(names) != len(self.menu_actions):
            raise ValueError("Menu actions need distinct nonempty object names")


def color_items(tab, appearance, registry, drafts, edit, allowed):
    desk = tab.desk
    theme = appearance.theme
    overrides = {name: value for key, name, value in appearance.color_overrides if key == theme}
    for plugin in registry.values():
        for name, spec in plugin.theme_colors.items():
            key = (theme, name)
            current = overrides.get(name, spec.defaults[theme])
            text, preview = drafts.get(key, (current, current))
            valid = valid_color(text.strip())
            row = "color-" + name

            def commit(value, key=key):
                if desk.set_theme_color(key[1], value, theme=key[0]):
                    edit({k: v for k, v in drafts.items() if k != key})

            def update(value, key=key, last=preview):
                color = value.strip() if valid_color(value.strip()) else last
                edit({**drafts, key: (value, color)})

            entry = ColorEntry(row, "input", "#RRGGBB", update, text, allowed,
                               row=row, weight=2, background=preview,
                               foreground=spec.preview_foregrounds.get(theme, appearance.palette.text))

            def choose(entry=entry, title=spec.label, apply_color=commit):
                value = pick_color(tab, entry, title)
                if value and not tab.retired and not desk.read_only:
                    apply_color(value)

            yield Item(row + ":label", "label", spec.label)
            yield entry
            if desk.backend in ("qt6", "tk", "appkit"):
                yield Item(row + ":pick", "button", "Pick…", choose, enabled=allowed, row=row)
            if not valid:
                yield Item(row + ":hint", "hint", "Enter a six-digit color such as #204060.")
            yield Item(row + ":apply", "button", "Apply", partial(commit, text.strip()),
                       enabled=allowed and valid and text != current, row=row + ":actions")
            yield Item(row + ":reset", "button", "Reset", partial(commit, None),
                       enabled=allowed and (name in overrides or key in drafts), row=row + ":actions")


@dataclass(frozen=True)
class Slider(Item):
    """A stepped numeric panel item. Actions receive values in the model's units."""

    kind: str = "slider"
    label: str = ""
    minimum: float = 0
    maximum: float = 1
    step: float = 1
    stationary: bool = False
    value_format: str = "g"


def settings_form(tab, a, change, reset, read_only, reduced, image_status, registry, drafts, edit,
                  *, mcp_status=None):
    d = tab.desk
    allowed = not read_only and bool(change)
    result = []
    if d.mcp is not None:
        enabled, busy, message = mcp_status or d.mcp.status.get()
        config = d.mcp.config
        result.extend([
            Item("mcp", "heading", "Model Context Protocol"),
            Item("mcp-enabled", "check", config.label, d.mcp.toggle, enabled, not read_only and not busy),
            Item("mcp-status", "hint", message),
        ])
        if d.mcp.setup_required and config.help_url:
            result.append(Item("mcp-help", "button", "How to enable MCP...",
                               partial(webbrowser.open, config.help_url)))
        result.append(Item("mcp-scope", "hint", config.scope))
    result.append(Item("display", "heading", "Display"))
    for key, label, val, step, low, high in (
        ("zoom", "Scale", a.zoom, 0.05, 0.7, 1.5),
        ("font_scale", "Font scale", a.font_scale, 0.5, 5, 15),
    ):

        spec = ".0%" if key == "zoom" else "g"
        # Older providers and other backends keep their existing steppers.
        if getattr(d.host.module.Surface, "supports_slider", False):
            def set_scale(value, key=key):
                change(**{key: value})

            result.extend([
                Item(key, "label", label, row=key, weight=2),
                Item(key + "-value", "number", format(val, spec), row=key),
                Slider(key + "-slider", label=label, action=set_scale, value=val, enabled=allowed,
                       minimum=low, maximum=high, step=step, stationary=True, value_format=spec),
            ])
            continue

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
                    format(val, spec),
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
    speed_label = a.effective_speed(reduced).title()
    result.append(Item("animations", "heading", f"Animations · {speed_label}"))
    if reduced:
        status = ("System requests reduced motion." if speed_label == "Off"
                  else "Speed overrides reduced motion for this desk.")
    else:
        status = "System uses Medium. Choose a speed to override."
    result.append(Item("animations-status", "hint", status))
    for speed in ANIMATIONS:
        result.append(
            Item(
                "animations-" + speed,
                "choice",
                speed.title(),
                partial(change, animations=speed) if change else None,
                speed == a.animations,
                allowed,
                row="animations" if speed in ("system", "off") else "speeds",
            )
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
                image=swatch(t, a.zoom),
            )
        )
    colors = list(color_items(tab, a, registry, drafts, edit, allowed))
    if colors:
        result.append(Item("plugin-colors", "heading", "Plugin colors · " + a.palette.label))
        result.extend(colors)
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
    if image_status:
        result.append(Item("image-status", "hint", image_status))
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
                reset,
                enabled=bool(d.store) and allowed,
            ),
        ]
    )
    return result


class Mount:
    def __init__(self, shell, kind, tab=None, build=None):
        self.shell, self.kind, self.tab, self.build = shell, kind, tab, build

        self.rows = []

    def set_items(self, rows):
        self.rows = rows
        for surface in tuple(self.shell.views.values()):
            if surface.mount is self:
                surface.last = None
                self.refresh(surface)

    def refresh(self, surface):
        previous = surface.last
        surface.refresh()
        if self.kind != "bar" and surface.last != previous and hasattr(surface, "scroll"):
            Scrollbar.panel(self.shell.desk.backend, surface.scroll, self.shell.appearance.palette)
            for item in self.rows:
                if isinstance(item, ColorEntry) and item.id in surface.controls:
                    item.preview(self.shell.desk, surface.controls[item.id])

    def attach(self, widget):
        factory = self.shell.module.Surface
        if self.kind == "bar" and self.shell.menu_only:
            factory = getattr(self.shell.module, "TitleMenu", factory)
        surface = factory(widget, self)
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
        return self.rows if self.build is None else self.build(self.tab)

    def floating_host(self):
        # Older providers attach the grip to a single panel instead.
        if self.tab is None or hasattr(self.shell.module, "Caption"):
            return None
        return next((host for host in self.shell.desk.workbench.presentation.floating
                     if host.tab.id == self.tab.id), None)

    def invoke(self, item, *args):
        if self.tab and self.tab.retired:
            return
        desk = self.shell.desk
        if self.tab and desk.live(self.tab.id):
            self.tab.last_control = item.id
            desk.workbench.select(self.tab.id)
        desk.safe("action", item.id, item.action, *args)
        if self.kind == "rail" and self.shell.navigation_overlay and self.shell.overlay_open:
            self.shell.close_navigation()
        desk.changed()

    def accessible(self, item):
        return {
            "zoom-": "Decrease scale",
            "zoom+": "Increase scale",
            "font_scale-": "Decrease font scale",
            "font_scale+": "Increase font scale",
            "collapse": "Expand or collapse sidebar",
            "back": "Return to application",
        }.get(item.id, item.label)


@dataclass
class _RailTransition:
    start: int
    target: int
    started: float
    recipe: LayoutMotion
    width: int

    def advance(self, now: float) -> bool:
        elapsed = now - self.started
        duration = self.recipe.seconds
        value, _ = self.recipe.curve.sample(self.start, self.target, 0, elapsed, duration)
        self.width = round(value)
        return elapsed < duration


class Shell:
    def __init__(self, desk, module):
        self.desk, self.module = desk, module
        self.views = {}
        self.captions = {}
        self.caption_glow = False
        self.backdrop = Wallpaper()
        self.docking = None
        self.strip_theme = None
        self.strip_scale = None
        self.bar = Mount(self, "bar")
        self.sidebar = Mount(self, "rail")
        self._rail_transition: _RailTransition | None = None
        self.overlay_open = False
        self._overlay_transition: _RailTransition | None = None
        self.image = None
        self.url = None
        self.image_version = 0
        self.wallpaper_provider = desk.main.get_or_create_consumer(desk.keys.THEME_WALLPAPER)
        desk.stack.callback(self.wallpaper_provider.subscribe_priority(self._wallpaper_changed))
        self.future = None
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="wallpaper")
        self.due = 0
        self.updated = None
        self.save_after = None
        self.alive = True
        self.last_state = None
        self.after_join = None
        self.pending_drop = None
        self.pending_focus = None
        self.modal = False
        self.reload = None
        self.reload_message = ""
        self.restore_window = None
        self.restore_size = desk.window_size
        self.restore_again = True

    @property
    def appearance(self):
        return self.desk.appearance.get()

    @property
    def revision(self):
        return self.desk.serial

    @property
    def sidebar_width(self):
        # Start a drag from the current frame, even partway through expansion.
        return self.rail_width()

    @property
    def title(self):
        if self.menu_only:
            return self.desk.navigation.brand
        return f"{self.desk.navigation.brand} · {self.module.display_name}"

    def request_close(self):
        self.desk.stop()

    def set_quit(self, quit_app):
        self.desk.quit = quit_app

    def invoke_menu(self, item):
        self.desk.safe("menu", item.id, item.action)

    def render_error(self, kind):
        self.desk.error("render", kind)

    def resize(self, width):
        self._rail_transition = None
        self.desk.collapsed = False
        self.desk.sidebar_width = max(150, min(420, round(width)))
        self.desk.changed()

    def show_debug(self):
        if self.desk.navigation.allow_debug:
            self._rail_transition = None
            self.desk.debug = True
            self.desk.collapsed = False
            self.desk.changed()

    def back(self):
        self._rail_transition = None
        self.desk.debug = False
        self.desk.collapsed = False
        self.desk.changed()
        self.focus_menu = True

    focus_menu = False

    def expanded(self):
        return self.desk.debug and self.desk.navigation.allow_debug

    def _rail_target(self):
        d = self.desk
        return 82 if d.collapsed else d.sidebar_width

    def rail_width(self):
        if self.navigation_overlay:
            return self.desk.sidebar_width
        transition = self._rail_transition
        return transition.width if transition else self._rail_target()

    def system_reduced(self):
        reduced = getattr(self.module, "reduced_motion", None)
        return bool(reduced and reduced())

    def _rail_recipe(self):
        policy = self.appearance.resolved_motion(self.system_reduced())
        if not policy.mode.spatial:
            return None
        return policy.resolve(LayoutMotion)

    def collapse(self):
        if self.navigation_overlay:
            self.close_navigation()
            return
        start = self.rail_width()
        self.desk.collapsed = not self.desk.collapsed
        target = self._rail_target()
        recipe = self._rail_recipe()
        self._rail_transition = (
            _RailTransition(start, target, monotonic(), recipe, start)
            if recipe and start != target else None
        )
        self.desk.changed()

    def appearance_ref(self):
        from grip_pyrolyze import use_grip
        return use_grip(self.desk.keys.APPEARANCE, self.desk.context)

    def menu_width(self):
        return self.rail_width()

    def tear_out(self, tab_id, point):
        from pyrolyze.magic_tabs import Applied

        if isinstance(self.desk.workbench.detach(tab_id), Applied):
            self.pending_drop = (self.desk.sessions[tab_id], point)

    def toggle_float(self):
        work = self.desk.workbench
        active = work.presentation.active
        if active is not None:
            if any(f.tab.id == active for f in work.presentation.floating):
                self.desk.dock(active)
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

    @property
    def menu_only(self):
        return self.desk.navigation.menu_only

    @property
    def navigation_overlay(self):
        return self.menu_only and self.desk.navigation.overlay

    def overlay_width(self):
        if self._overlay_transition:
            return self._overlay_transition.width
        return self.desk.sidebar_width if self.overlay_open else 0

    def toggle_navigation(self):
        start = self.overlay_width()
        self.overlay_open = not self.overlay_open
        target = self.desk.sidebar_width if self.overlay_open else 0
        recipe = self._rail_recipe()
        self._overlay_transition = (
            _RailTransition(start, target, monotonic(), recipe, start)
            if recipe and start != target else None
        )
        if not self.overlay_open:
            self.focus_menu = True
        self.desk.changed()

    def close_navigation(self):
        if self.overlay_open:
            self.toggle_navigation()

    def toolbar(self):
        if self.menu_only:
            return [Item("menu", "primary", self.desk.navigation.brand, self.popup)]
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
        if self.navigation_overlay:
            self.toggle_navigation()
            return
        bar = next(v for v in self.views.values() if v.kind == "bar")
        self.modal = True
        try:
            bar.menu(self.menu())
        finally:
            self.modal = False

    def _rows(self, slot):
        """None selects stock UI. An empty contributed sequence hides it."""
        rows = None
        for reg in self.desk.plugins.values():
            if reg.retiring or slot not in reg.row_readers:
                continue
            if rows is None:
                rows = []
            rows.extend(reg.row_readers[slot].get() or ())
        return rows

    def menu(self):
        d = self.desk
        actions = None if self.expanded() else self._rows("navigation")
        if actions is None:
            actions = self.launchers()
        elif d.navigation.include_launchers:
            actions.extend(self.launchers())
        if self.menu_only:
            return actions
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
                partial(d.focus, t.id),
                t.id == d.workbench.presentation.active,
            )
            for t in d.sessions.values()
            if not t.retired
        ]

    def launchers(self, *, include_settings=True):
        d = self.desk
        rows = []
        for name, tool in d.tools.items():
            if (name == "gryth.help" or name in d.navigation.hidden_tools
                    or (name == "gryth.settings" and not include_settings)):
                continue
            if not rows:
                rows.append(Item("tools", "heading", "Tools"))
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
        navigation = None if self.expanded() else self._rows("navigation")
        if navigation is not None and not self.navigation_overlay:
            return []
        rows = [
            Item(
                "collapse", "button", "Close menu" if self.navigation_overlay else
                "›" if d.collapsed else "Collapse", self.collapse
            )
        ]
        if self.expanded():
            if self.reload:
                rows.append(Item("reload", "button", "Reload", self.reload))
                if self.reload_message:
                    rows.append(Item("reload-message", "hint", self.reload_message))
            rows.append(
                Item(
                    "back",
                    "button",
                    "↩" if d.collapsed else "Return to application",
                    self.back,
                )
            )
        if d.collapsed and not self.navigation_overlay:
            return rows
        if self.navigation_overlay and navigation is not None:
            return rows + navigation + (self.launchers() if d.navigation.include_launchers else [])
        content = None if self.expanded() else self._rows("rail")
        if content is not None:
            return rows + content
        rows.extend(self.actions())
        rows.extend(self.launchers(include_settings=False))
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

    def attach_caption(self, floating, widget):
        self.captions[id(widget)] = self.module.Caption(widget, self, floating)

    def request_focus(self, tab, floating):
        # Wait for popup dismissal and native page selection. A second request
        # supersedes the first even if neither changed the model revision.
        self.pending_focus = (tab, floating, monotonic() + 1)

    def _deliver_focus(self, state):
        if self.pending_focus is None or self.modal:
            return
        tab, floating, deadline = self.pending_focus
        if (state.active != tab.id or self.desk.sessions.get(tab.id) is not tab
                or self.desk._floating_host(tab.id) is not floating
                or monotonic() > deadline):
            self.pending_focus = None
            return
        caption = region = None
        if floating is not None:
            caption = next((c for c in self.captions.values() if c.floating is floating), None)
            if caption is None or not caption.window():
                return
        else:
            region = next((r.id for r in state.regions if r.selected == tab.id), None)
            if region is None or self.docking is None:
                return
        focus = getattr(self.module, "focus_tab", None)
        if focus is None or focus(self.docking, tab.id, region, caption):
            self.pending_focus = None

    def detach_caption(self, widget):
        caption = self.captions.pop(id(widget), None)
        if caption is not None and caption.float_header is not None:
            caption.remove_header()

    def refresh_captions(self):
        for caption in tuple(self.captions.values()):
            if not self.docking or not caption.window():
                continue
            if caption.float_header is None:
                caption.float_header = caption.create_header()
                self.docking.bind_floating(caption.float_header, caption.floating)
            appearance = self.appearance
            title = self.desk.workbench.presentation.current_tab(caption.floating).title
            key = (appearance, caption.width(), title)
            if key != caption.last:
                caption.last = key
                caption.t = appearance.palette
                caption.header_height = round(32 * appearance.zoom)
                caption.header_text = f"⠿   {title}   ·   Drag to dock"
                caption.arrange()

    def bind_tabs(self, docking):
        self.docking = docking
        self.strip_theme = None
        self.strip_scale = None

        def unbind():
            if self.docking is docking:
                self.docking = None

        return unbind

    def _wallpaper_changed(self, _):
        self.image_version += 1
        self.desk.changed()

    def wallpaper(self):
        a = self.desk.appearance.get()
        if self.image is not None:
            return self.image
        provider = self.wallpaper_provider.get() or landscape
        return provider(a.palette.scheme) if a.themed else None

    @property
    def image_status(self):
        return self.desk.image_status.get()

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
            self.desk.image_status.set("Loading wallpaper…" if url else "")
        if self.due and monotonic() >= self.due:
            self.due = 0
            self.future = self.pool.submit(download, url, self.desk.image_hosts)
        if self.future and self.future.done():
            try:
                self.image = self.future.result()
                self.desk.image_status.set("")
            except Exception:
                self.desk.image_status.set(
                    "Wallpaper unavailable. Check the URL and approved hosts."
                )
            self.image_version += 1
            self.future = None

    def capture_window(self, window=None):
        """Refresh the last normal geometry, including saves between timer ticks."""
        d = self.desk
        if not self.alive or self.restore_window is not None or self.restore_size:
            return
        if window is None:
            bar = next((v for v in self.views.values() if v.kind == "bar"), None)
            window = bar.window() if bar else None
        if window is None or not hasattr(self.module, "window_size"):
            return
        if size := self.module.window_size(window):
            d.window_size = size
            if d.backend == "qt6":
                placement = capture_qt_window(window)
                if placement and placement != d.window_placement.get():
                    d.window_placement.set(placement)

    def tick(self):
        if not self.alive:
            return
        d = self.desk
        reduced = self.system_reduced()
        if reduced != d.reduced.get():
            d.reduced.set(reduced)
            d.changed()
        d.delivery.drain()
        if self.restore_window is not None or (
                (d.store or d.track_window) and hasattr(self.module, "window_size")):
            bar = next((v for v in self.views.values() if v.kind == "bar"), None)
            if bar and (window := bar.window()) is not None:
                if self.restore_window is not None:
                    self.restore_window(window)
                    self.restore_window = self.restore_size = None
                elif self.restore_size:
                    saved = d.window_placement.get()
                    if not saved or not restore_qt_window(window, saved):
                        self.module.resize_window(window, *self.restore_size)
                    # The views refreshed later in this tick can replace the window
                    # frame, which moves the window. Correct that on the next tick.
                    if self.restore_again:
                        self.restore_again = False
                    else:
                        self.restore_size = None
                else:
                    self.capture_window(window)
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
        appearance = d.appearance.get()
        # Keep standalone and palette-only adapters compatible. Providers own
        # native font units, strip layout and pointer targets.
        scale = appearance.zoom, appearance.font_scale / 10
        if self.strip_scale != scale:
            if hasattr(self.docking, "set_tab_scale"):
                self.docking.set_tab_scale(*scale)
            self.strip_scale = scale
        palette = appearance.palette
        if self.strip_theme != palette:
            # Older installed adapters keep their original tab colours.
            if hasattr(self.docking, "set_tab_colors"):
                self.docking.set_tab_colors(palette.tab_colors())
            self.strip_theme = palette
        transition = self._rail_transition
        if transition and (transition.target != self._rail_target()
                           or transition.recipe != self._rail_recipe()
                           or not transition.advance(monotonic())):
            self._rail_transition = None
        overlay = self._overlay_transition
        if overlay and (overlay.target != (d.sidebar_width if self.overlay_open else 0)
                        or overlay.recipe != self._rail_recipe()
                        or not overlay.advance(monotonic())):
            self._overlay_transition = None
        self.refresh_captions()
        for v in tuple(self.views.values()):
            if transition and v.kind == "bar":
                # The toolbar and rail share a width even before native layout catches up.
                v.last = None
            v.mount.refresh(v)
        if glow := getattr(self.module, "caption_glow", None):
            for surface in self.views.values():
                if surface.kind == "bar":
                    glow(surface.window(), self.caption_glow)
            for caption in self.captions.values():
                glow(caption.widget, self.caption_glow)
        self.backdrop.refresh(self.wallpaper(), a.regions)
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
                candidates = self.captions if hasattr(self.module, "Caption") else self.views
                for view in candidates.values():
                    if (view.floating and view.floating.tab.id == tab.id
                            and view.width() > 5 and view.window()):
                        self.pending_drop = None
                        view.place_float(point)
                        break
        if self.focus_menu:
            for v in self.views.values():
                if v.kind == "bar":
                    v.focus()
            self.focus_menu = False
        self._deliver_focus(a)
        signature = (
            d.workbench.snapshot.revision,
            d.window_size,
            d.window_placement.get(),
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
        if self.desk.mcp is not None:
            self.desk.mcp.close()
        self.desk.delivery.close()
        self.pool.shutdown(wait=False, cancel_futures=True)
