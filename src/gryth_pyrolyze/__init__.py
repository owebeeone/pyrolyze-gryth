"""Application-owned GRIP graph and Magic Tabs desktop. Native modules load on mount."""

from __future__ import annotations

import asyncio
from contextlib import ExitStack
from dataclasses import KW_ONLY, dataclass, replace
from uuid import uuid4

from grip_core import Grip, GripRegistry, Grok, create_function_tap
from grip_core import create_atom_value_tap as atom
from grip_pyrolyze import install_grip_session
from pyrolyze.api import MountSelector
from pyrolyze.desktop import DEFAULT_DESKTOP_BACKEND, load_desktop_backend
from pyrolyze.magic_tabs import Applied, PaneGroup, Rejected, TabBinding, Workbench

from gryth import AccessPolicy as AccessPolicy
from gryth import ID, Invocation, Keys, Plugin, ToolLink, frozen, payload

from .appearance import THEMES, install_appearance, validate_colors
from .binding import TAB as TAB, Binding, Delivery, register
from .storage import SessionState


@dataclass(frozen=True)
class Navigation:
    brand: str = "Gryth"
    _: KW_ONLY
    include_launchers: bool = False
    allow_debug: bool = False
    menu_only: bool = False
    overlay: bool = False
    hidden_tools: tuple[str, ...] = ()


@dataclass(eq=False)
class Registration:
    plugin: Plugin
    resources: ExitStack
    row_readers: dict
    retiring: bool = False


def _reduce_layout(node, remove, promote):
    """Keep sibling weights when a nested split returns to one pane."""
    if isinstance(node, str):
        return None if node in remove else promote.get(node, node)
    children = []
    weights = []
    for i, child in enumerate(node.children):
        kept = _reduce_layout(child, remove, promote)
        if kept is not None:
            children.append(kept)
            if node.weights:
                weights.append(node.weights[i])
    if not children:
        return None
    if len(children) == 1:
        return children[0]
    return replace(node, children=tuple(children), weights=tuple(weights) or None)


class Board(Workbench):
    def __init__(self, desktop, regions, layout):
        self.desktop = desktop
        super().__init__(
            regions, desktop.bind, allow_detach=True, layout=layout,
            show_tab_chooser=desktop.show_tab_chooser, closable_tabs=True,
        )

    @property
    def host(self):
        return self.desktop.host

    def _ensure_pane(self, region):
        expand = self.desktop.lazy_panes.get(region)
        if expand and not self._layouts.knows(region):
            self._layouts.split(expand(self.presentation.docking_layout))
            self._layouts.commit_layout()
            return True
        return False

    def _open(self, descriptor, region):
        expanded = self._ensure_pane(region)
        result = super()._open(descriptor, region)
        if isinstance(result, Applied):
            self.desktop._layout_started = True
        if expanded and isinstance(result, Rejected):
            self._layouts.split(self.presentation.docking_layout)
            self._layouts.commit_layout()
        return result

    def _dock(self, host):
        if host in self.presentation.floating:
            self._ensure_pane(host.home)
        return super()._dock(host)

    def _publish(self, *, terminal=False):
        # Moves, closes and tear-outs all publish here. Do the reduction before
        # any native backend sees a transient empty pane. Restore opens tabs
        # individually, so wait until the complete snapshot has been replayed.
        if not terminal and (self.desktop.lazy_panes or any(".split-" in r.id for r in self.snapshot.regions)):
            current = self._layouts.arrange(self._tabs, self._floating, self._active, 0)
            occupied = {r.id for r in self.snapshot.regions if r.tabs}
            if any(not r.tabs and r.id in occupied for r in current.regions):
                self._collapse_empty(current)
        super()._publish(terminal=terminal)

    def finish_restore(self):
        if self._collapse_empty(self.snapshot):
            super()._publish()

    def _collapse_empty(self, state):
        # Magic Tabs names descendants <original>.split-N, including nested
        # splits. Preserve each original area, even when the whole area is empty.
        panes = {r.id: r for r in state.regions}
        remove = {name for name, pane in panes.items() if not pane.tabs and ".split-" in name}
        promote = {}
        for name, pane in panes.items():
            if ".split-" not in name or not pane.tabs:
                continue
            base = name.partition(".split-")[0]
            if base in panes and not panes[base].tabs and base not in remove:
                remove.add(base)
                promote[name] = base
        remove.update(name for name in self.desktop.lazy_panes
                      if name in panes and not panes[name].tabs and name not in promote.values())
        if not remove:
            return False

        layout = _reduce_layout(state.docking_layout, remove, promote)
        initial = self.desktop.initial_layout
        if (self.desktop.lazy_panes and isinstance(layout, PaneGroup)
                and isinstance(initial, PaneGroup) and layout.children == initial.children
                and layout.vertical == initial.vertical and remove.intersection(self.desktop.lazy_panes)):
            layout = initial
        for source, target in promote.items():
            for tab in panes[source].tabs:
                self._layouts.move(tab.id, target, None)
            if panes[source].selected is not None:
                self._layouts.select(panes[source].selected)
        self._layouts.split(layout)
        self._layouts.commit_layout()
        self._floating = tuple(
            replace(f, home=f.home.partition(".split-")[0])
            if ".split-" in f.home and (f.home in remove or f.home in promote)
            else f
            for f in self._floating
        )
        return True

    def join(self):
        """Collapse one sibling pair without retiring any bindings.

        Workbench exposes split but no inverse. Keep its placement mutation,
        commit and publication together under the same command guard.
        """
        return self._run(self._join)

    def _join(self):
        state = self.presentation
        panes = {r.id: r for r in state.regions}
        pairs = []

        def visit(node):
            if isinstance(node, str):
                return
            for child in node.children:
                visit(child)
            for left, right in zip(node.children, node.children[1:]):
                if isinstance(left, str) and isinstance(right, str):
                    pairs.append((left, right))

        visit(state.docking_layout)
        if not pairs:
            return Rejected("no adjacent panes to join")

        def rank(pair):
            active = any(
                t.id == state.active for name in pair for t in panes[name].tabs
            )
            latest = max(
                (
                    int(name.rsplit(".split-", 1)[1])
                    for name in pair
                    if name.rsplit(".split-", 1)[-1].isdigit() and ".split-" in name
                ),
                default=0,
            )
            return active, latest

        keep, drop = max(pairs, key=rank)
        if (
            drop == "main"
            or (drop == "side" and keep != "main")
            or keep.startswith(drop + ".split-")
        ):
            keep, drop = drop, keep

        layout = _reduce_layout(state.docking_layout, {drop}, {})
        for tab in panes[drop].tabs:
            self._layouts.move(tab.id, keep, None)
        if state.active is not None:
            self._layouts.select(state.active)
        self._layouts.split(layout)
        self._layouts.commit_layout()
        self._floating = tuple(
            replace(f, home=keep) if f.home == drop else f for f in self._floating
        )
        self._publish()
        return True

    def close(self, tab_id):
        tab = self.desktop.sessions.get(tab_id)
        result = super().close(tab_id)
        if isinstance(result, Applied) and tab:
            tab.retire()
        return result


_DENIED = AccessPolicy(read_only=True, can_access=lambda _: False)
_DEFAULT = AccessPolicy()


class _Authority:
    """Pin an application registration before the desk accepts any plugins."""

    def __init__(self, grok, key):
        self.key = key
        self.grok = grok
        # Prefer the application home. Never resolve authority through a
        # plugin, tab, presentation override or another desk's context.
        self.home = grok.main_home_context
        self.record = self._record()

    def _record(self):
        return self.home.get_context_node().get_producers().get(self.key)

    def watch(self, stack, refresh):
        if self.record is not None:
            drip = self.grok.query(self.key, self.home)
            stack.callback(drip.subscribe_priority(refresh))

    def get(self):
        if self.record is None:
            return _DEFAULT
        if self._record() is not self.record:
            return _DENIED
        try:
            value = self.record.tap.get()
        except Exception:
            return _DENIED
        return value if isinstance(value, AccessPolicy) else _DENIED


class Desktop(SessionState):
    # Add a constructor parameter only for a clear construction-time need,
    # such as an essential dependency. Prefer reactive plugin mounts for live
    # content and dedicated configuration methods for other setup.
    def __init__(
        self,
        grok=None,
        *,
        backend=DEFAULT_DESKTOP_BACKEND,
    ):
        if not isinstance(backend, str) or not backend.isidentifier():
            raise ValueError("unknown backend")
        self.backend = backend
        self.show_tab_chooser = False
        self.navigation = Navigation()
        self.roles = {"browser": "main", "crew": "side"}
        self._layout_started = False
        self.initial_layout = PaneGroup(("main", "side"), weights=(3, 2))
        self.lazy_panes = {}
        self.owns_grok = grok is None
        self.grok = grok or Grok(GripRegistry())
        self.uid = uuid4().hex
        self.keys = k = Keys(self.grok.get_registry())
        self.context = (
            self.grok.main_presentation_context.get_or_create_matching_context(
                "desk:" + self.uid
            )
        )
        self.home = self.context.get_grip_home_context()
        self.main = self.context.get_grip_consumer_context()
        self.stack = ExitStack()
        self.sessions = {}
        self.plugins = {}
        self.tools = {}
        self.commands = {}
        self.errors = []
        self.failed = set()
        self.services = ExitStack()
        self.retire_listeners = set()
        self.persistence = None
        self.downloads = None
        self.mcp = None
        self._document_id = None
        self.delivery = Delivery()
        self.window_size = None
        self.track_window = False
        self.revision = self.serial = 0
        self.closed = self.stopping = self.debug = self.collapsed = False
        self.sidebar_width = 200
        self.resetting = False
        self.setup = lambda d: d.settings() if "gryth.settings" in d.tools else None
        self.host = None
        self.quit = lambda: None
        self.pending_floats = []
        self.workbench = self.new_board()

        def root(grip, value):
            return register(self.stack, self.home, atom(grip, initial=value))

        self.window_placement = root(k.key("WINDOW_PLACEMENT"), None)
        self.board_key = k.key("WORKBENCH")
        self.board_atom = root(self.board_key, self.workbench)
        self.reduced_key = k.key("SYSTEM_REDUCED_MOTION")
        self.reduced = root(self.reduced_key, False)
        self.registry = root(k.REGISTRY, frozen({}))
        self.mode = root(k.LOCAL_READ_ONLY, False)
        self.workspace = root(k.WORKSPACE_NAME, self.navigation.brand)
        self.windows = root(k.WINDOWS, ())
        self.notice_key = k.key('STATUS_NOTICE')
        self.notice = root(self.notice_key, None)
        self._drafts = {}
        self.documents = root(k.DOCUMENTS, frozen({}))
        self.current = root(k.DOCUMENT, None)
        self.image_status = root(k.IMAGE_STATUS, "")

        def derive(output, inputs, compute):
            register(self.stack, self.home, create_function_tap(
                provides=[output], home_param_grips=inputs,
                compute=lambda args: {output: compute(*(args.get_home_param(i) for i in inputs))},
            ))

        self._authority = _Authority(self.grok, k.ACCESS)
        self._effective = root(k.EFFECTIVE_ACCESS, self.access)
        self._read_only = root(k.READ_ONLY, self.read_only)
        self._authority.watch(self.stack, self._access_changed)
        local = self.grok.query(k.LOCAL_READ_ONLY, self.home)
        self.stack.callback(local.subscribe_priority(self._access_changed))
        self.appearance = install_appearance(self, root, derive)
        derive(k.WINDOW_MOUNTS, [k.REGISTRY], lambda plugins: tuple(
            entry for plugin in plugins.values() for entry in plugin.window_mounts.items()
        ))
        derive(k.THEME_WALLPAPER, [k.REGISTRY], lambda plugins: next(
            (p.theme_wallpaper for p in plugins.values() if p.theme_wallpaper is not None), None
        ))
        derive(k.STATUS_VIEWS, [k.REGISTRY], lambda plugins: tuple(
            (key.name, view) for key, plugin in plugins.items()
            if (view := plugin.status_for(backend)) is not None
        ))
        for grip, fn in (
            (k.OPEN_TOOL, self.open),
            (k.OPEN_WIRED, self.open_wired),
            (k.DISPATCH, self.dispatch),
            (k.REVEAL, self.reveal),
            (k.EDIT_DOCUMENT, self.edit),
            (k.RESET_LAYOUT, self.reset),
            (k.SET_APPEARANCE, self.update_appearance),
        ):
            root(grip, fn)
        for grip in (k.APPEARANCE, k.READ_ONLY):
            self.stack.callback(
                self.grok.query(grip, self.main).subscribe_priority(
                    lambda _: self.changed()
                )
            )

    @property
    def authority_available(self):
        return self._authority.get() is not _DENIED

    @property
    def access(self):
        policy = self._authority.get()
        if self.mode.get() and not policy.read_only:
            return replace(policy, read_only=True)
        return policy

    @property
    def read_only(self):
        return self.access.read_only

    @property
    def document_id(self):
        doc = self._document_id
        return doc if doc is not None and self.access.allows(doc) else None

    def _access_changed(self, _):
        if self.stopping:
            return
        self.revision += 1
        self._read_only.set(self.read_only)
        self.current.set(self.document_id)
        self._publish_documents()
        self._effective.set(self.access)
        self.changed()

    def changed(self):
        self.serial += 1

    def error(self, kind, identity):
        self.errors.append((kind, identity))
        del self.errors[:-30]
        if not self.stopping:
            self.notice.set((self.serial, kind, identity))
        self.changed()

    def safe(self, kind, identity, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception:
            self.error(kind, identity)
            return False

    def configure(self, store):
        install_grip_session(
            store,
            self.grok,
            main_presentation_context=self.main,
            main_home_context=self.home,
        )

    def configure_layout(self, layout):
        """Validate and replace the unused board, keeping the layout for reset."""
        if self.host is not None or self._layout_started or self.sessions or self.resetting or self.stopping:
            raise RuntimeError("configure layout before restoring or opening tabs")
        if not isinstance(layout, (str, PaneGroup)):
            raise TypeError("expected a pane name or PaneGroup")
        board = self.new_board(layout)
        previous = self.workbench
        self.initial_layout = layout
        self.workbench = board
        self.board_atom.set(board)
        previous.dispose()

    def configure_navigation(self, navigation: Navigation):
        """Choose native shell structure before mount. Plugins own the live rows."""
        if self.host is not None:
            raise RuntimeError("configure navigation before mount")
        if self.workspace.get() == self.navigation.brand:
            self.workspace.set(navigation.brand)
        self.navigation = navigation

    def pane(self, region, *, roles=(), expand=None):
        """Route roles to a region and optionally create it on first use."""
        if self.host is not None or self.sessions:
            raise RuntimeError("configure panes before opening tabs")
        if expand is not None:
            if not callable(expand) or region in self.lazy_panes:
                raise ValueError("invalid or duplicate pane expansion")
            self.lazy_panes[region] = expand
        self.roles.update(dict.fromkeys(roles, region))

    def set_default_theme(self, theme):
        if self.host is not None:
            raise RuntimeError("set the internal theme before mounting")
        self.appearance.set_default_theme(theme)

    def enable_tab_chooser(self):
        if self.host is not None:
            raise RuntimeError("enable the chooser before mounting")
        self.show_tab_chooser = self.workbench.show_tab_chooser = True

    def add(self, factory):
        if self.stopping:
            raise ValueError("desktop closing")
        plugin = factory(self.keys)
        if (
            not isinstance(plugin, Plugin)
            or plugin.api_version != 2
            or plugin.key in self.plugins
            or plugin.key is not self.keys.plugin(plugin.key.name)
        ):
            raise ValueError("invalid or duplicate plugin")
        validate_colors(plugin)
        outlets = {"navigation": plugin.navigation, "rail": plugin.rail}
        for slot, key in outlets.items():
            if key is not None and not isinstance(key, Grip):
                raise ValueError(slot + " requires a GRIP key")
        if plugin.theme_wallpaper is not None:
            if not callable(plugin.theme_wallpaper):
                raise ValueError("invalid theme_wallpaper")
            if any(r.plugin.theme_wallpaper is not None for r in self.plugins.values()):
                raise ValueError("duplicate theme_wallpaper")
        for selector, view in plugin.window_mounts.items():
            if not isinstance(selector, MountSelector) or selector.kind != "named":
                raise ValueError("expected a named window mount")
            if not hasattr(view, "_pyrolyze_meta"):
                raise ValueError("missing transformed window contribution")
            if any(selector in r.plugin.window_mounts for r in self.plugins.values()):
                raise ValueError("duplicate window mount")
        status = plugin.status_for(self.backend)
        if status is not None and not hasattr(status, "_pyrolyze_meta"):
            raise ValueError("missing transformed status view for " + self.backend)
        for collection, defs in (
            ("tools", plugin.tools),
            ("commands", plugin.commands),
            ("theme_colors", plugin.theme_colors),
        ):
            # A retiring owner still supplies dependencies to mounted bindings.
            catalogue = {
                name
                for r in self.plugins.values()
                for name in getattr(r.plugin, collection)
            }
            for name, item in defs.items():
                if name in catalogue:
                    owner = next(
                        reg.plugin.key.name
                        for reg in self.plugins.values()
                        if name in getattr(reg.plugin, collection)
                    )
                    raise ValueError(
                        f"{name} collides between {owner} and {plugin.key.name}"
                    )
                if not ID.fullmatch(name) or not item.label.strip():
                    raise ValueError("invalid contribution")
        for tool in plugin.tools.values():
            if not hasattr(tool.view_for(self.backend), "_pyrolyze_meta"):
                raise ValueError("missing transformed view for " + self.backend)
            if (
                any(f.grip in self.keys.access_keys for f in tool.link_fields)
                or len({f.name for f in tool.link_fields}) != len(tool.link_fields)
                or len({f.grip for f in tool.link_fields}) != len(tool.link_fields)
                or any(not f.name or not callable(f.validate) for f in tool.link_fields)
                or not callable(tool.tab_taps)
            ):
                raise ValueError("invalid field or seed factory")
        for command in plugin.commands.values():
            if (
                not callable(command.run)
                or not callable(command.enabled)
                or (command.hotkey is not None and not isinstance(command.hotkey, str))
            ):
                raise ValueError("invalid command")
        with ExitStack() as undo:
            for tap in plugin.root_taps(self.keys):
                if self.keys.access_keys.intersection(tap.provides):
                    raise ValueError("reserved access grip")
                register(undo, self.home, tap)
            readers = {}
            for slot, key in outlets.items():
                if key is not None:
                    reader = self.main.get_or_create_consumer(key)
                    undo.callback(reader.subscribe_priority(lambda _: self.changed()))
                    readers[slot] = reader
            reg = Registration(plugin, undo.pop_all(), readers)
        self.plugins[plugin.key] = reg
        self.publish()
        return reg

    def publish(self):
        entries = {k: r.plugin for k, r in self.plugins.items() if not r.retiring}
        self.tools = frozen(
            {n: t for p in entries.values() for n, t in p.tools.items()}
        )
        self.commands = frozen(
            {n: c for p in entries.values() for n, c in p.commands.items()}
        )
        chords = set()
        for name, command in self.commands.items():
            if command.hotkey:
                chord = command.hotkey.casefold()
                if chord in chords:
                    self.error("shortcut collision", name)
                chords.add(chord)
        self.registry.set(frozen(entries))
        self.changed()

    async def remove(self, reg):
        if self.plugins.get(reg.plugin.key) is not reg or reg.retiring:
            return False
        for retire in tuple(self.retire_listeners):
            retire(reg)
        reg.retiring = True
        self.publish()
        victims = [t for t in self.sessions.values() if t.tool_id in reg.plugin.tools]
        for tab in victims:
            if not tab.retired:
                self.close(tab.id)
        await self.drain(victims)
        reg.resources.close()
        del self.plugins[reg.plugin.key]
        return True

    async def drain(self, tabs):
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 15
        while pending := [t.tool_id for t in tabs if not t.released]:
            if loop.time() > deadline:
                raise TimeoutError("Waiting for presentations: " + ", ".join(pending))
            await asyncio.sleep(0.005)
        if self.failed:
            raise RuntimeError("binding cleanup failed")

    async def shutdown(self):
        if self.closed:
            return
        self.stopping = True
        self.services.close()
        self.delivery.close()
        victims = list(self.sessions.values())
        for tab in victims:
            tab.retire()
        self.workbench.dispose()
        await self.drain(victims)
        for reg in reversed(list(self.plugins.values())):
            reg.resources.close()
        self.plugins.clear()
        self.publish()
        self.stack.close()
        if self.owns_grok:
            self.grok.close()
        self.closed = True

    def document(self, doc):
        if doc is not None and (
            not isinstance(doc, str) or not doc or not self.access.allows(doc)
        ):
            raise ValueError("invalid document")
        self._document_id = doc
        self.current.set(doc)
        self.changed()

    def _publish_documents(self):
        policy = self.access
        self.documents.set(frozen({doc: text for doc, text in self._drafts.items()
                                   if policy.allows(doc)}))

    def resume_drafts(self, previous):
        """Transfer local edits on reload only under the same application authority."""
        if (self._authority.record is not previous._authority.record
                or not self.authority_available or not previous.authority_available):
            raise RuntimeError("access provider changed during reload")
        self.mode.set(previous.mode.get())
        self._drafts.update(previous._drafts)
        self._publish_documents()

    def edit(self, doc, text):
        if (
            self.stopping
            or self.read_only
            or not doc
            or not self.access.allows(doc)
            or not isinstance(text, str)
        ):
            return False
        self.revision += 1
        self._drafts[doc] = text
        self._publish_documents()
        self.changed()
        return True

    def set_theme_color(self, name, value, *, theme=None):
        """Override one registered color. None restores the plugin default."""
        if self.stopping or self.read_only:
            return False
        current = self.appearance.get()
        key = current.theme if theme is None else theme
        if key not in THEMES or not any(name in p.theme_colors for p in self.registry.get().values()):
            raise ValueError("Unknown theme or color")
        rows = [row for row in current.color_overrides if row[:2] != (key, name)]
        if value is not None:
            rows.append((key, name, value))
        return self.update_appearance(color_overrides=rows)

    def update_appearance(self, **changes):
        if self.stopping or self.read_only:
            return False
        value = self.appearance.get().change(**changes)
        if value != self.appearance.get():
            self.appearance.set(value)
            self.changed()
        return True

    def invocation(self):
        return Invocation(
            self.document_id,
            self.workbench.presentation.active,
            self.read_only,
            self.access.permissions,
            self.open,
        )

    def enabled(self, name, state=None):
        c = self.commands.get(name)
        s = self.invocation()
        if state is not None and state != s:
            return False
        if not self.authority_available or (self._document_id and not s.document_id):
            return False
        return bool(
            c
            and not self.stopping
            and not (c.writes and s.read_only)
            and (not c.permission or c.permission in s.permissions)
            and self.safe("eligibility", name, c.enabled, s)
        )

    def dispatch(self, name):
        state = self.invocation()
        command = self.commands.get(name)
        if not self.enabled(name, state):
            return False
        # A plugin eligibility callback can trigger a policy or registry change.
        if command is not self.commands.get(name) or state != self.invocation() or not self.authority_available:
            return False
        result = self.safe("command", name, command.run, state)
        return result is not False and not isinstance(result, Rejected)

    def new_board(self, layout=None):
        if layout is None:
            layout = self.initial_layout
        def regions(node):
            if isinstance(node, str):
                yield node
            else:
                for child in node.children:
                    yield from regions(child)

        names = tuple(regions(layout))
        if "main" not in names:
            raise ValueError("layout must include main")
        return Board(self, names, layout)

    def bind(self, request):
        from .components import ToolBody

        entry = Binding(self, request)
        if not entry.authorized():
            raise ValueError("access denied")
        try:
            entry.prepare()
        except Exception:
            entry.close()
            self.error("bind", entry.tool_id)
            raise ValueError("tool could not start") from None
        self.sessions[entry.id] = entry
        self.changed()
        return TabBinding(entry.title, ToolBody, entry, release=entry.close)

    def checked(self, link, *, restore=False, wired=False):
        tool_id = {"settings": "gryth.settings", "welcome": "gryth.welcome"}.get(
            link.tool_id, link.tool_id
        )
        tool = self.tools.get(tool_id)
        if link.version != 1 or not ID.fullmatch(tool_id) or (not tool and not restore):
            raise ValueError("unknown tool or version")
        params = payload(link.params)
        if tool:
            tool.validate(params, wired)
        if "document" in params and not self.access.allows(params["document"]):
            raise ValueError("access denied")
        return ToolLink(tool_id, params)

    def open(self, link, *, region=None, _wired=False):
        if self.stopping or self.resetting:
            return Rejected("desktop closing")
        try:
            link = self.checked(link, wired=_wired)
        except Exception:
            return Rejected("invalid or unavailable tool link")
        if region is None:
            preferred = self.roles.get(self.tools[link.tool_id].role, "main")
            region = (
                preferred
                if preferred in self.lazy_panes or any(r.id == preferred for r in self.workbench.presentation.regions)
                else "main"
            )
        return self.workbench.open((link, uuid4().hex), region=region)

    def open_wired(self, source, link):
        if not self.live(source) or not self.sessions[source].authorized():
            return Rejected("missing source")
        try:
            checked = self.checked(link, wired=True)
            tool = self.tools[checked.tool_id]
            origin = self.sessions[source]
            if not self.compatible(tool, origin):
                return Rejected("incompatible source")
        except Exception:
            return Rejected("invalid wired link")
        result = self.open(checked, _wired=True)
        if isinstance(result, Applied) and not self.wire(result.tab_id, source):
            self.close(result.tab_id)
            return Rejected("invalid source")
        return result

    def live(self, id):
        return (
            not self.stopping and id in self.sessions and not self.sessions[id].retired
        )

    def retry(self, id):
        old = self.sessions.get(id)
        if not self.live(id) or old.tool or old.tool_id not in self.tools:
            return Rejected("not retryable")
        try:
            link = self.checked(ToolLink(old.tool_id, old.params))
        except Exception:
            return Rejected("invalid link")
        region = next(
            (
                r.id
                for r in self.workbench.presentation.regions
                if any(t.id == id for t in r.tabs)
            ),
            "main",
        )
        result = self.workbench.open((link, old.key), region=region)
        if isinstance(result, Applied):
            self.close(id)
        return result

    def invalidate(self, entry):
        entry.route += 1
        for child in self.sessions.values():
            if child.source == entry.id and not child.retired:
                self.invalidate(child)
        self.changed()

    def compatible(self, tool, origin):
        if not tool or not origin.tool:
            return False
        fields = [f for f in tool.link_fields if f.inherited]
        if not fields or any(f.grip not in origin.tool.exports for f in fields):
            return False
        for f in fields:
            value = origin.read(f.grip)
            if value is None:
                if f.required:
                    return False
            elif not self.safe("wire", origin.tool_id, f.validate, value):
                return False
        return True

    def wire(self, sink, source):
        if not self.live(sink) or not self.live(source):
            return False
        target, origin = self.sessions[sink], self.sessions[source]
        if not target.authorized() or not origin.authorized() or not self.compatible(target.tool, origin):
            return False
        current = origin
        while current:
            if current is target:
                return False
            current = self.sessions.get(current.source)
        if target.source == origin.id:
            return True
        target.connect(origin)
        return True

    def pin(self, id):
        if not self.live(id):
            return False
        entry = self.sessions[id]
        if not entry.source:
            return False
        values = {
            f.name: entry.read(f.grip) for f in entry.tool.link_fields if f.inherited
        }
        return self.retarget(id, values, unlink=True)

    def retarget(self, id, changes, *, unlink=False):
        if not self.live(id) or self.read_only or not self.sessions[id].authorized():
            return False
        entry = self.sessions[id]
        try:
            link = self.checked(ToolLink(entry.tool_id, {**entry.params, **changes}))
        except Exception:
            return False
        if (
            entry.source
            and not unlink
            and any(f.inherited and f.name in changes for f in entry.tool.link_fields)
        ):
            return False
        if not unlink and entry.params == link.params:
            return True
        self.invalidate(entry)
        entry.params = frozen(link.params)
        entry.atoms[self.keys.PARAMS].set(entry.params)
        if unlink:
            entry.connect(None)
        else:
            entry.install_fields()
        return True

    def _floating_host(self, tab_id):
        return next((host for host in self.workbench.presentation.floating
                     if host.tab.id == tab_id), None)

    def focus(self, tab_id):
        """Select in place and request native focus, even if already active."""
        result = self.workbench.select(tab_id)
        if not isinstance(result, Rejected) and self.host is not None:
            self.host.request_focus(self.sessions[tab_id], self._floating_host(tab_id))
        return result

    def dock(self, tab_id):
        """Return a floating tab to its home pane, retaining the session."""
        host = self._floating_host(tab_id)
        if host is None:
            return Rejected("tab is not floating")
        return self.workbench.dock(host)

    def reveal(self, id):
        """Legacy select-and-dock operation, also exposed through REVEAL."""
        host = self._floating_host(id)
        return self.workbench.dock(host) if host else self.workbench.select(id)

    def close(self, id):
        return self.workbench.close(id)

    def settings(self):
        return self.open(ToolLink("settings"))

    def stop(self):
        self.quit()

    def mount(self):
        from .components import StatusOutlet, app
        from .shell import Shell

        module = load_desktop_backend(self.backend)
        self.status_view = StatusOutlet
        self.host = Shell(self, module)
        return module.mount_root(
            app, self, module.surface, configure_store=self.configure
        )
