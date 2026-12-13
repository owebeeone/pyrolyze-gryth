import asyncio
from concurrent.futures import Future
from types import SimpleNamespace

import pytest

from gryth import ToolLink
from gryth_pyrolyze.cli import example
from gryth_pyrolyze.shell import Shell


@pytest.fixture
def desk():
    d = example("qt6")
    yield d
    asyncio.run(d.shutdown())


def test_links_route_and_release(desk):
    d = desk
    k = d.keys
    a = next(iter(d.sessions.values()))
    assert d.dispatch("example.outline.open")
    b = d.sessions[d.workbench.presentation.active]
    write = a.read(k.EDIT_DOCUMENT)
    write("Field notes", "shared")
    a.read(k.SELECT_ITEM)("Decisions")
    assert b.read(k.SELECTION) == "Introduction"
    assert b.read(k.DOCUMENTS)["Field notes"] == "shared"
    sink = d.sessions[d.open_wired(a.id, ToolLink("example.inspector.detail")).tab_id]
    assert sink.read(k.SELECTION) == "Decisions"
    old = sink.ticket()
    assert d.retarget(a.id, {"document": "next"})
    assert not sink.accepts(old) and sink.read(k.DOCUMENT) == "next"
    assert a.read(k.SELECTION) == "Decisions"
    assert d.wire(sink.id, b.id) and sink.read(k.SELECTION) == "Introduction"
    assert d.pin(sink.id)
    b.read(k.SELECT_ITEM)("Sources")
    assert sink.read(k.SELECTION) == "Introduction"
    d.close(a.id)
    assert not write("Field notes", "stale")
    assert b.read(k.DOCUMENTS)["Field notes"] == "shared"


def test_menu_and_policy(desk):
    d = desk
    s = Shell(d, SimpleNamespace())
    try:
        assert s.shortcut("Mod+Shift+O")
        d.document(None)
        assert not s.shortcut("Mod+Shift+O")
        assert s.shortcut("Mod+/")
        assert d.sessions[d.workbench.presentation.active].tool_id == "gryth.help"
        s.modal = True
        assert not s.shortcut("Mod+/")
    finally:
        s.close()


def test_superseded_image_and_fallback(desk):
    d = desk
    s = Shell(d, SimpleNamespace())
    try:
        s.poll_image()
        old = Future()
        old.set_running_or_notify_cancel()
        s.future = old
        d.update_appearance(wallpaper="https://example.org/new", themed=False)
        s.poll_image()
        old.set_result(object())
        s.poll_image()
        assert s.wallpaper() is None
        current = Future()
        s.future = current
        current.set_exception(ValueError("secret"))
        s.poll_image()
        assert "unavailable" in s.image_status and "secret" not in s.image_status
        d.update_appearance(wallpaper="", themed=True)
        s.poll_image()
        assert s.wallpaper() is not None and not s.image_status
    finally:
        s.close()
