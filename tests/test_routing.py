import asyncio
from concurrent.futures import Future
from types import SimpleNamespace

import pytest

from gryth import ToolLink
from desk_fixture import example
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


def test_collapse_reversal_and_manual_resize(desk, monkeypatch):
    now = 0.0
    monkeypatch.setattr("gryth_pyrolyze.shell.monotonic", lambda: now)
    provider = SimpleNamespace(reduced_motion=lambda: False)
    shell = Shell(desk, provider)
    try:
        desk.update_appearance(animations="slow")
        shell.collapse()
        now = 0.25
        shell.tick()
        middle = shell.rail_width()
        assert 82 < middle == shell.menu_width() == shell.sidebar_width < desk.sidebar_width
        shell.collapse()
        assert shell.rail_width() == middle
        now += 0.1
        shell.tick()
        assert middle < shell.rail_width() < desk.sidebar_width
        shell.resize(270)
        assert shell.rail_width() == 270
        now += 1
        shell.tick()
        assert shell.menu_width() == 270
        desk.update_appearance(animations="off")
        shell.collapse()
        assert shell.rail_width() == 82
        desk.update_appearance(animations="fast")
        provider.reduced_motion = lambda: True
        shell.collapse()
        assert shell.rail_width() == 82
        desk.update_appearance(animations="system")
        shell.tick()
        assert shell.rail_width() == 270
    finally:
        shell.close()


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
    from gryth_pyrolyze.appearance import WallpaperDownloads
    d = desk
    downloads = WallpaperDownloads(d, {'example.org'})
    s = Shell(d, SimpleNamespace())
    try:
        s.poll_image()
        old = Future()
        old.set_running_or_notify_cancel()
        downloads.future = old
        d.update_appearance(wallpaper="https://example.org/new", themed=False)
        s.poll_image()
        old.set_result(object())
        s.poll_image()
        assert s.wallpaper() is None
        current = Future()
        downloads.future = current
        current.set_exception(ValueError("secret"))
        s.poll_image()
        assert "unavailable" in s.image_status and "secret" not in s.image_status
        d.update_appearance(wallpaper="", themed=True)
        s.poll_image()
        assert s.wallpaper() is not None and not s.image_status
    finally:
        s.close()


def test_wallpaper_split_reveals_one_continuous_image():
    from PIL import Image

    from gryth_pyrolyze.appearance import Wallpaper

    picture = Image.new("RGB", (8, 1))
    for x in range(8):
        picture.putpixel((x, 0), (x, 0, 0))
    desk = Wallpaper()
    regions = [SimpleNamespace(id=name, tabs=()) for name in ("left", "right")]
    slices = {}
    divider = 3
    for region in regions:
        name = region.id
        layer = SimpleNamespace(
            bounds=lambda key=name: (
                picture.size,
                (0, 0, divider, 1) if key == "left" else (divider, 0, 8, 1),
            ),
            draw=lambda part, key=name: slices.update({key: part.tobytes()}),
        )
        desk.attach(name, layer, name)
    for divider in (3, 6):
        desk.refresh(picture, regions)
        assert len(slices["left"]) == divider * 3
        assert slices["left"] + slices["right"] == picture.tobytes()


def test_tab_grip_is_local_and_released(desk):
    from gryth_pyrolyze import TAB

    a = next(t for t in desk.sessions.values() if t.tool_id == "example.outline.tree")
    b = next(t for t in desk.sessions.values() if t.tool_id == "gryth.settings")
    assert a.read(TAB) is a and b.read(TAB) is b
    assert desk.grok.query(TAB, desk.main).get() is None
    assert not b.pass_binding
    assert a.pass_binding  # outline example still accepts the positional tab
    desk.close(a.id)
    assert a.released and a.atoms[TAB].get_home_context() is None
    assert desk.grok.query(TAB, a.context.get_grip_consumer_context()).get() is None
    assert b.read(TAB) is b
