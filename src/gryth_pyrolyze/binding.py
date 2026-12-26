"""Lifetime of one logical tab. Context and local producers outlive native mounts."""

from __future__ import annotations

from collections import deque
from contextlib import ExitStack
from dataclasses import dataclass
from inspect import signature
from threading import Lock
from typing import Any
from uuid import uuid4

from grip_core import Grip, create_atom_value_tap as atom
from grip_pyrolyze import define_grip

from gryth import frozen, payload


class Delivery:
    """Only the native event loop drains this desk's queue."""

    def __init__(self):
        self.pending = deque()
        self.lock = Lock()
        self.closed = False

    def post(self, callback):
        with self.lock:
            if not self.closed:
                self.pending.append(callback)

    def drain(self):
        # Bound each turn so a stream of results cannot starve input.
        for _ in range(64):
            with self.lock:
                if not self.pending:
                    return
                callback = self.pending.popleft()
            callback()

    def close(self):
        with self.lock:
            self.closed = True
            pending, self.pending = self.pending, deque()
        pending.clear()


@dataclass(frozen=True)
class Seed:
    id: int
    params: Any
    keys: Any
    guard: Any
    cleanup: Any
    ui_guard: Any


def register(stack, home, tap):
    if tap.get_home_context() is not None:
        raise ValueError("taps must be fresh")
    home.register_tap(tap)
    stack.callback(home.unregister_tap, tap)
    return tap


class Binding:
    def __init__(self, desk, request):
        link, key = request.descriptor
        self.desk, self.id, self.key = desk, request.tab_id, key
        self.tool_id = link.tool_id
        self.params = frozen(payload(link.params))
        self.token = uuid4().hex
        self.route = 0
        self.source = None
        self.context = desk.main.get_or_create_matching_context(
            f"{desk.uid}:{key}:{self.token}"
        )
        self.home = self.context.get_grip_home_context()
        self.stack = ExitStack()
        self.connection = ExitStack()
        self.released = self.retired = False
        self.fields = {}
        self.readers = {}
        self.tool = desk.tools.get(link.tool_id)
        self.keys = desk.keys

    def prepare(self):
        k = self.keys
        self.title = self.tool.label if self.tool else "Missing tool"
        self.atoms = {}
        for grip, value in (
            (TAB, self),
            (k.TOOL_ID, self.tool_id),
            (k.PARAMS, self.params),
            (k.SOURCE, None),
            (k.PLACEMENT, None),
            (k.FOCUSED, False),
            (k.TITLE, self.title),
            (k.STATUS, ""),
            (
                k.RETARGET,
                self.guard(lambda params: self.desk.retarget(self.id, params)),
            ),
        ):
            self.atoms[grip] = register(
                self.stack, self.home, atom(grip, initial=value)
            )
        for grip, handle in (
            (k.OPEN_TOOL, self.desk.open),
            (k.OPEN_WIRED, self.desk.open_wired),
            (k.REVEAL, self.desk.reveal),
            (k.DISPATCH, self.desk.dispatch),
            (k.EDIT_DOCUMENT, self.desk.edit),
            (k.SET_APPEARANCE, self.desk.update_appearance),
            (k.RESET_LAYOUT, self.desk.reset),
        ):

            def invoke(*args, fn=handle, **kwargs):
                if self.desk.live(self.id) and self.desk.sessions[self.id] is self and self.authorized():
                    return fn(*args, **kwargs)
                return False

            self.atoms[grip] = register(
                self.stack, self.home, atom(grip, initial=invoke)
            )
        if self.tool:
            self.install_fields()
            seed = Seed(self.id, self.params, k, self.guard, self.stack.callback, self.ui_guard)
            provided = set(self.atoms) | set(self.fields) | self.keys.access_keys
            for tap in self.tool.tab_taps(seed):
                if provided.intersection(tap.provides):
                    raise ValueError("duplicate tab producer")
                register(self.stack, self.home, tap)
                provided.update(tap.provides)
            self.body = self.tool.view_for(self.desk.backend)
        else:
            from .components import missing

            self.body = missing

        # Preserve the original call for views accepting a positional binding.
        # Decide once at bind time, never retry a view that raises TypeError.
        params = signature(self.body)
        try:
            params.bind(self)
        except TypeError:
            params.bind()
            self.pass_binding = False
        else:
            self.pass_binding = True

        titles = self.context.get_grip_consumer_context().get_or_create_consumer(k.TITLE)
        self.stack.callback(titles.subscribe_priority(self._title_changed))
        self.title = titles.get() or self.title

    def _title_changed(self, value):
        def publish():
            desk = self.desk
            if not desk.live(self.id) or desk.sessions.get(self.id) is not self:
                return
            title = value or (self.tool.label if self.tool else "Missing tool")
            if isinstance(title, str) and title != self.title:
                self.title = title
                desk.workbench.rename(self.id, title)

        self.desk.delivery.post(publish)

    def authorized(self):
        # Check canonical link parameters, never a plugin-supplied DOCUMENT
        # override. A wired binding must also retain access to its source.
        current = self
        while current is not None:
            if "document" in current.params and not self.desk.access.allows(current.params["document"]):
                return False
            if current.source is None:
                return True
            current = self.desk.sessions.get(current.source)
        return False

    def guard(self, fn):
        def guarded(*args, **kwargs):
            if not self.retired and not self.desk.read_only and not self.desk.stopping and self.authorized():
                return self.desk.safe("write", self.tool_id, fn, *args, **kwargs)

        return guarded

    def ui_guard(self, callback):
        """Capture this route on the UI thread. The returned function may run anywhere."""
        ticket = self.ticket()
        desk = self.desk

        def post(*args, **kwargs):
            def deliver():
                # Native unmount holds can outlive logical workbench disposal.
                if (
                    not desk.resetting
                    and not self.released
                    and desk.sessions.get(self.id) is self
                    and any(tab.id == self.id for tab in desk.workbench.presentation.tabs)
                    and self.accepts(ticket)
                ):
                    callback(*args, **kwargs)

            desk.delivery.post(lambda: desk.safe("delivery", self.tool_id, deliver))

        return post

    def ticket(self):
        return self.token, self.route, self.desk.revision

    def accepts(self, ticket):
        if (
            self.retired
            or self.desk.stopping
            or self.desk.read_only
            or ticket != self.ticket()
            or not self.authorized()
        ):
            return False
        doc = self.read(self.keys.DOCUMENT)
        return not doc or bool(
            self.desk.safe("access", self.tool_id, self.desk.access.allows, doc)
        )

    def read(self, grip):
        if self.released:
            return None
        if grip not in self.readers:
            drip = self.context.get_grip_consumer_context().get_or_create_consumer(grip)
            self.stack.callback(drip.subscribe_priority(lambda _: self.desk.changed()))
            self.readers[grip] = drip
        return self.readers[grip].get()

    def install_fields(self):
        for spec in self.tool.link_fields:
            if self.source is not None and spec.inherited:
                continue
            value = self.params.get(spec.name)
            if spec.grip in self.fields:
                self.fields[spec.grip].set(value)
            else:
                tap = atom(spec.grip, initial=value)
                self.home.register_tap(tap)
                self.fields[spec.grip] = tap

    def connect(self, source):
        # Mirror only advertised values into a separate parent. Never grant the
        # sink all the source's writable handles by linking the entire home.
        edges = ExitStack()
        if source:
            try:
                parent = self.desk.grok.create_context()
                for grip in (f.grip for f in self.tool.link_fields if f.inherited):
                    drip = source.context.get_grip_consumer_context().get_or_create_consumer(
                        grip
                    )
                    proxy = register(edges, parent, atom(grip))
                    edges.callback(drip.subscribe_priority(proxy.set))
                    proxy.set(drip.get())
                self.desk.invalidate(self)
                self.home.add_parent(parent, priority=-1)
                edges.callback(self.home.unlink_parent, parent)
            except Exception:
                edges.close()
                raise
        self.connection.close()
        self.connection = edges
        self.source = source.id if source else None
        if self.tool:
            for spec in self.tool.link_fields:
                if source and spec.inherited and spec.grip in self.fields:
                    self.home.unregister_tap(self.fields.pop(spec.grip))
            self.install_fields()
        self.atoms[self.keys.SOURCE].set(self.source)

    def retire(self):
        if self.retired:
            return
        self.retired = True
        self.route += 1
        for tab in tuple(self.desk.sessions.values()):
            if tab.source == self.id and not tab.retired:
                self.desk.invalidate(tab)
                tab.connect(None)

    def close(self):
        if self.released:
            return
        self.retire()
        try:
            self.connection.close()
            for tap in self.fields.values():
                self.home.unregister_tap(tap)
            self.stack.close()
        except Exception:
            self.desk.error("release", self.tool_id)
            self.desk.failed.add(self.key)
        finally:
            self.readers.clear()
            self.released = True
            if self.desk.sessions.get(self.id) is self:
                del self.desk.sessions[self.id]
            self.desk.changed()


# A shared identifier only. The producer is owned by the individual tab.
TAB: Grip[Binding | None] = define_grip("TAB", scope="gryth", value_type=Binding)
