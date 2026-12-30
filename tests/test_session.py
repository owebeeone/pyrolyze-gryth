import asyncio
import json
from dataclasses import replace
from inspect import signature

import pytest
from grip_core import GripRegistry, Grok, create_atom_value_tap

from gryth import Command, Keys, Plugin, ToolLink
from gryth_pyrolyze.geometry import Display, Rect, WindowPlacement
from gryth_pyrolyze import AccessPolicy, Desktop
from gryth_pyrolyze.storage import SessionStore
from gryth_pyrolyze.appearance import Appearance, WallpaperDownloads, permitted
from desk_fixture import example


def test_reopen_reset_and_drafts(tmp_path):
    path = tmp_path / "desk.json"
    d = example("tk", store=path)
    d.window_size = (991, 622)
    d.update_appearance(
        theme="gyldan",
        zoom=1.3,
        font_scale=7,
        animations="slow",
        themed=False,
        wallpaper="https://example.org/test.png",
    )
    source = next(iter(d.sessions.values()))
    d.workbench.split(source.id, region="main", edge="right")
    d.open_wired(source.id, ToolLink("example.inspector.detail"))
    assert d.save()
    asyncio.run(d.shutdown())
    d = example("tk", store=path)
    try:
        assert d.window_size == (991, 622)
        assert d.appearance.get().theme == "gyldan" and len(d.sessions) == 4
        assert d.appearance.get().animations == "slow"
        sink = next(t for t in d.sessions.values() if t.source)
        assert d.sessions[sink.source].key == source.key
        d.edit("Field notes", "draft")
        assert d.reset()
        assert not path.exists() and len(d.workbench.snapshot.regions) == 2
        assert len(d.sessions) == 3 and d.appearance.get() == Appearance()
        assert d.appearance.get().animations == "system"
        assert d.documents.get()["Field notes"] == "draft"
    finally:
        asyncio.run(d.shutdown())


@pytest.mark.parametrize("choice", ["system", "medium", "fast", "slow", "off"])
def test_legacy_animation_defaults_and_explicit_roundtrip(choice):
    d = example("qt6")
    try:
        d.update_appearance(animations=choice)
        snapshot = d.snapshot()
        assert snapshot["version"] == 2
        legacy = {**snapshot, "version": 1, "appearance": {"animations": "medium"}}
        for data, expected in (
            (snapshot, choice),
            (legacy, "system"),
            ({**legacy, "appearance": {}}, "system"),
            ({**legacy, "appearance": {"animations": "off"}}, "off"),
        ):
            target = Desktop()
            try:
                target.restore(data)
                assert target.appearance.get().animations == expected
            finally:
                asyncio.run(target.shutdown())
    finally:
        asyncio.run(d.shutdown())


def test_animation_choices():
    from pyrolyze.motion import Mode

    a = Appearance()
    assert a.change(animations="off").motion.mode == Mode.INSTANT
    policies = [a.change(animations=speed).motion for speed in ("fast", "medium", "slow")]
    for family in ("layout", "button", "background"):
        fast, medium, slow = [getattr(policy, family).duration_ms for policy in policies]
        assert 0 < fast < medium < slow
    with pytest.raises(ValueError):
        a.change(animations="invalid")


def assert_published(desk, key, expected):
    from threading import Event

    drip = desk.grok.query(key, desk.main)
    ready = Event()
    stop = drip.subscribe_priority(lambda value: ready.set() if value == expected else None)
    try:
        if drip.get() != expected:
            ready.wait(2)
        assert drip.get() == expected
    finally:
        stop()


def test_desktop_inputs_and_pre_use_layout(tmp_path):
    assert tuple(signature(Desktop).parameters) == ("grok", "backend")
    d = Desktop()
    try:
        assert d.mcp is d.downloads is d.persistence is None
        saved = d.snapshot()
        d.configure_layout("main")
        original = d.workbench
        assert d.board_atom.get() is original
        assert len(original.snapshot.regions) == 1
        with pytest.raises(ValueError):
            d.configure_layout("side")
        assert d.workbench is original
        SessionStore(d, tmp_path / "desk.json")
        d.restore(saved)
        assert len(d.workbench.snapshot.regions) == 2
        with pytest.raises(RuntimeError):
            d.configure_layout("main")
        assert d.reset()
        assert d.board_atom.get() is d.workbench and d.workbench is not original
        assert len(d.workbench.snapshot.regions) == 1
    finally:
        asyncio.run(d.shutdown())


@pytest.fixture
def authority():
    grok = Grok(GripRegistry())
    keys = Keys(grok.get_registry())
    tap = create_atom_value_tap(keys.ACCESS, initial=AccessPolicy())
    grok.main_home_context.register_tap(tap)
    try:
        yield grok, tap
    finally:
        if tap.get_home_context() is not None:
            grok.main_home_context.unregister_tap(tap)
        grok.close()


def test_access_and_optional_services_before_mount(tmp_path, authority):
    permissions = {"read"}
    grok, tap = authority
    tap.set(AccessPolicy(permissions=permissions, read_only=True,
                         can_access=lambda doc: doc == "allowed"))
    d = Desktop(grok)
    permissions.clear()
    try:
        store = SessionStore(d, tmp_path / "desk.json")
        downloads = WallpaperDownloads(d, {"example.org"})
        with pytest.raises(RuntimeError):
            SessionStore(d, tmp_path / "other.json")
        with pytest.raises(RuntimeError):
            WallpaperDownloads(d, {"other.org"})
        assert d.access.permissions == {"read"}
        assert_published(d, d.keys.READ_ONLY, True)
        assert not d.edit("allowed", "draft") and not d.save() and not d.reset()
        d.mode.set(False)
        assert d.read_only and not d.edit("allowed", "draft")
        tap.set(replace(tap.get(), read_only=False))
        assert_published(d, d.keys.READ_ONLY, False)
        with pytest.raises(ValueError, match="inaccessible document"):
            d.restore({**d.snapshot(), "document": "denied"})
        assert not d.edit("denied", "draft")
        assert d.edit("allowed", "draft") and d.save()
    finally:
        asyncio.run(d.shutdown())
    assert downloads.closed and store.path is None and not store.save()


def test_shell_mounts_follow_values_and_release_owners(authority):
    from gryth_pyrolyze import Navigation
    from gryth_pyrolyze.components import missing
    from gryth_pyrolyze.shell import Shell, Item
    from pyrolyze.windows import child_windows

    grok, tap = authority
    tap.set(AccessPolicy(can_access=lambda _: False))
    desk = Desktop(grok, backend="qt6")
    try:
        desk.configure_navigation(Navigation("Example", menu_only=True, overlay=True))
        assert desk.workspace.get() == "Example"
        with pytest.raises(ValueError, match="GRIP key"):
            desk.add(lambda k: Plugin(k.plugin("test.invalid"), navigation=lambda: ()))
        with pytest.raises(ValueError, match="named window mount"):
            desk.add(lambda k: Plugin(k.plugin("test.invalid"), window_mounts={"tab": missing}))
        with pytest.raises(ValueError, match="transformed window"):
            desk.add(lambda k: Plugin(k.plugin("test.invalid"), window_mounts={child_windows: lambda: None}))
        key = desk.keys.key("test.rows")
        rows = create_atom_value_tap(key, initial=())
        first = desk.add(lambda k: Plugin(k.plugin("test.first"), navigation=key,
                                         root_taps=lambda _: (rows,), window_mounts={child_windows: missing},
                                         theme_wallpaper=wallpaper))
        assert_published(desk, desk.keys.WINDOW_MOUNTS, ((child_windows, missing),))
        assert_published(desk, desk.keys.THEME_WALLPAPER, wallpaper)
        with pytest.raises(ValueError, match="duplicate window mount"):
            desk.add(lambda k: Plugin(k.plugin("test.other"), window_mounts={child_windows: missing}))
        shell = Shell(desk, None)
        desk.stack.callback(shell.close)
        assert shell.menu() == []
        items = (Item("one", "heading", "First"),)
        rows.set(items)
        assert_published(desk, key, items)
        assert shell.menu() == list(items) and shell.rail()[-1] == items[0]
        with pytest.raises(ValueError, match="invalid document"):
            desk.document("private")
        asyncio.run(desk.remove(first))
        assert shell.menu() == shell.launchers()
        assert_published(desk, desk.keys.WINDOW_MOUNTS, ())
        assert_published(desk, desk.keys.THEME_WALLPAPER, None)
        desk.add(lambda k: Plugin(k.plugin("test.other"), window_mounts={child_windows: missing},
                                  rail=key, root_taps=lambda _: (create_atom_value_tap(key, initial=items),)))
        assert_published(desk, key, items)
        assert shell.rail()[-1] == items[0]
    finally:
        asyncio.run(desk.shutdown())


def wallpaper(scheme):
    return scheme


def test_status_outlet_tracks_backend_and_plugin_lifetime():
    from gryth_pyrolyze.components import missing, settings

    desk = Desktop(backend="qt6")
    try:
        key = desk.keys.STATUS_VIEWS
        assert_published(desk, key, ())
        with pytest.raises(ValueError, match="status view"):
            desk.add(lambda k: Plugin(k.plugin("test.invalid"), status_views={"qt6": lambda: None}))
        desk.add(lambda k: Plugin(k.plugin("test.tk"), status_views={"tk": missing}))
        reg = desk.add(lambda k: Plugin(k.plugin("test.first"),
                                        status_views={"*": missing, "qt6": settings}))
        desk.add(lambda k: Plugin(k.plugin("test.second"), status_views={"*": missing}))
        assert_published(desk, key, (("test.first", settings), ("test.second", missing)))
        asyncio.run(desk.remove(reg))
        assert_published(desk, key, (("test.second", missing),))
    finally:
        asyncio.run(desk.shutdown())


def test_preferences_publish_independent_values_and_resolved_motion():
    d = Desktop()
    try:
        k = d.keys
        d.reduced.set(True)
        assert_published(d, k.RESOLVED_MOTION, Appearance(animations="off").motion)
        assert d.update_appearance(theme="gyldan", animations="slow")
        assert_published(d, k.THEME, "gyldan")
        assert_published(d, k.PALETTE, Appearance(theme="gyldan").palette)
        assert_published(d, k.RESOLVED_MOTION, Appearance(animations="slow").motion)
        assert_published(d, k.APPEARANCE, d.appearance.get())
        assert_published(d, k.FONT_SCALE, 10)
        with pytest.raises(ValueError):
            d.update_appearance(theme="light", font_scale=500)
        assert_published(d, k.THEME, "gyldan")
    finally:
        asyncio.run(d.shutdown())


@pytest.mark.parametrize("context", ["main_home_context", "main_presentation_context", "root_context"])
def test_external_and_memory(tmp_path, context):
    grok = Grok(GripRegistry())
    keys = Keys(grok.get_registry())
    tap = create_atom_value_tap(keys.APPEARANCE, initial=Appearance(theme="solar"))
    home = getattr(grok, context)
    home.register_tap(tap)
    d = Desktop(grok)
    try:
        assert not d.reset()
        SessionStore(d, tmp_path / "desk.json")
        assert d.reset() and "appearance" not in d.snapshot()
        assert tap.get().theme == "solar"
        assert_published(d, keys.THEME, "solar")
        tap.set(Appearance(theme="gyldan"))
        assert_published(d, keys.THEME, "gyldan")
        assert_published(d, keys.PALETTE, tap.get().palette)
        assert d.update_appearance(zoom=1.25, animations="off")
        assert tap.get().zoom == 1.25
        assert_published(d, keys.ZOOM, 1.25)
        assert_published(d, keys.RESOLVED_MOTION, tap.get().motion)
        d.mode.set(True)
        assert not d.update_appearance(zoom=1.0)
        d.mode.set(False)
        with pytest.raises(RuntimeError):
            d.set_default_theme("light")
        data = d.snapshot()
        data["appearance"] = {"theme": "light", "zoom": 1.0}
        d.store.write_text(json.dumps(data))
        assert d.load() and d.save()
        assert "appearance" not in json.loads(d.store.read_text())
        assert d.reset()
        assert tap.get().zoom == 1.25 and tap.get().theme == "gyldan"
    finally:
        asyncio.run(d.shutdown())
    try:
        assert tap.get_home_context() is home
        tap.set(Appearance(theme="solar"))
        assert grok.query(keys.APPEARANCE).get() == tap.get()
    finally:
        home.unregister_tap(tap)
        grok.close()


def test_shared_appearance_follows_grip_resolution_and_releases_consumers():
    grok = Grok(GripRegistry())
    keys = Keys(grok.get_registry())
    home = grok.main_home_context
    shared = create_atom_value_tap(keys.APPEARANCE, initial=Appearance())
    home.register_tap(shared)
    first, second = Desktop(grok), Desktop(grok)
    try:
        override = create_atom_value_tap(keys.APPEARANCE, initial=Appearance(theme="solar"))
        grok.main_presentation_context.register_tap(override)
        try:
            assert_published(first, keys.THEME, "solar")
            assert first.update_appearance(theme="gyldan")
            assert_published(second, keys.THEME, "gyldan")
            assert shared.get() == Appearance()
        finally:
            grok.main_presentation_context.unregister_tap(override)
        assert_published(second, keys.THEME, "light")
        asyncio.run(first.shutdown())
        assert second.update_appearance(zoom=1.25)
        assert shared.get().zoom == 1.25
        asyncio.run(second.shutdown())
        record = home.get_context_node().get_producers()[keys.APPEARANCE]
        assert record.tap is shared and not record.get_destinations()
    finally:
        asyncio.run(first.shutdown())
        asyncio.run(second.shutdown())
        home.unregister_tap(shared)
        grok.close()


def test_discovery(monkeypatch):
    from types import SimpleNamespace

    import gryth

    loads = []
    ep = SimpleNamespace(
        dist=SimpleNamespace(name="sample", version="1"),
        name="example",
        load=lambda: loads.append(1),
    )
    monkeypatch.setattr(gryth.metadata, "entry_points", lambda group: [ep])
    (identity,) = gryth.discover()
    with pytest.raises(PermissionError):
        gryth.load(identity, allow=set())
    assert not loads
    gryth.load(identity, allow={identity})
    assert loads == [1]


def test_missing_retry(tmp_path):
    path = tmp_path / "desk.json"
    d = example("qt6", store=path)
    assert d.save()
    asyncio.run(d.shutdown())
    d = Desktop()
    SessionStore(d, path)
    try:
        assert d.load()
        entry = next(iter(d.sessions.values()))
        from outline import plugin

        registration = d.add(plugin)
        recovered = d.sessions[d.retry(entry.id).tab_id]
        assert (
            entry.released
            and recovered.context is not entry.context
            and recovered.key == entry.key
        )
        asyncio.run(d.remove(registration))
        assert recovered.released
        d.add(plugin)
        assert not asyncio.run(d.remove(registration))
    finally:
        asyncio.run(d.shutdown())


def test_recheck_policy(authority):
    grok, tap = authority
    tap.set(AccessPolicy(permissions={"write"}))
    d = Desktop(grok)
    calls = []
    reg = d.add(
        lambda k: Plugin(
            k.plugin("cmd.plugin"),
            commands={
                "cmd.write": Command(
                    "Write", calls.append, writes=True, permission="write"
                )
            },
        )
    )
    try:
        assert d.enabled("cmd.write")
        serial = d.serial
        stale = d.invocation()
        tap.set(AccessPolicy())
        assert d.serial > serial and not d.enabled("cmd.write", stale)
        assert not d.enabled("cmd.write") and not d.dispatch("cmd.write")
        tap.set(AccessPolicy(permissions={"write"}))
        d.mode.set(True)
        assert not d.dispatch("cmd.write")
        d.mode.set(False)
        assert d.dispatch("cmd.write")
        asyncio.run(d.remove(reg))
        assert not d.dispatch("cmd.write") and len(calls) == 1
    finally:
        asyncio.run(d.shutdown())


def test_revocation_during_eligibility_blocks_dispatch(authority):
    grok, policy = authority
    policy.set(AccessPolicy(permissions={"write"}))
    desk = Desktop(grok)
    calls = []

    def revoke(_):
        policy.set(AccessPolicy())
        return True

    try:
        desk.add(lambda k: Plugin(k.plugin("test.revoke"), commands={
            "cmd.write": Command("Write", calls.append, enabled=revoke, permission="write")
        }))
        assert not desk.dispatch("cmd.write") and not calls
    finally:
        asyncio.run(desk.shutdown())
    record = grok.main_home_context.get_context_node().get_producers()[desk.keys.ACCESS]
    assert record.tap is policy and not record.get_destinations()


def test_revoke_existing_tabs_and_stale_actions(authority):
    from gryth_pyrolyze.shell import Shell
    from pyrolyze.magic_tabs import Rejected

    grok, policy = authority
    desk = example("qt6", grok=grok)
    shell = Shell(desk, None)
    try:
        k = desk.keys
        tab = next(iter(desk.sessions.values()))
        link = ToolLink("example.outline.tree", {"document": "Field notes"})
        wired = desk.open_wired(tab.id, ToolLink("example.inspector.detail"))
        sink = desk.sessions[wired.tab_id]
        write = tab.read(k.EDIT_DOCUMENT)
        select = tab.read(k.SELECT_ITEM)
        calls = []
        assert write("Field notes", "draft")
        sink.ui_guard(lambda: calls.append(True))()
        assert tab.authorized() and sink.authorized()
        stale = next(i for i in shell.launchers() if i.label == "Outline")
        assert stale.enabled

        policy.set(AccessPolicy(can_access=lambda doc: doc != "Field notes"))
        assert not tab.authorized() and not sink.authorized()
        assert desk.document_id is None
        assert_published(desk, k.DOCUMENT, None)
        assert_published(desk, k.DOCUMENTS, {})
        assert not next(i for i in shell.launchers() if i.label == "Outline").enabled
        assert not shell.shortcut("Mod+Shift+O")
        assert isinstance(stale.action(), Rejected)
        assert isinstance(desk.open(link), Rejected)
        assert isinstance(desk.open_wired(tab.id, ToolLink("example.inspector.detail")), Rejected)
        assert not write("another", "stale")
        select("Sources")
        assert tab.read(k.SELECTION) == "Introduction"
        assert not desk.retarget(tab.id, {"document": "another"})
        desk.delivery.drain()
        assert not calls
        policy.set(AccessPolicy())
        assert tab.authorized() and sink.authorized()
        assert desk.document_id == "Field notes"
        assert_published(desk, k.DOCUMENTS, {"Field notes": "draft"})
        assert shell.shortcut("Mod+Shift+O")
    finally:
        shell.close()
        asyncio.run(desk.shutdown())


def test_only_original_host_registration_can_authorize(authority):
    grok, policy = authority
    policy.set(AccessPolicy(can_access=lambda _: False))
    desk = Desktop(grok)
    k = desk.keys
    home = grok.main_home_context
    shadow = create_atom_value_tap(k.ACCESS, initial=AccessPolicy(permissions={"write"}))
    grok.main_presentation_context.register_tap(shadow)
    other = Desktop(grok)
    try:
        for grip in k.access_keys:
            with pytest.raises(ValueError, match="reserved access"):
                desk.add(lambda keys: Plugin(keys.plugin("test.shadow"), root_taps=lambda _: (
                    create_atom_value_tap(grip, initial=AccessPolicy()),)))
        assert not desk.edit("secret", "x") and not other.edit("secret", "x")
        desk.mode.set(True)
        assert desk.read_only and not other.read_only
        desk.mode.set(False)
        policy.set(None)
        assert desk.read_only and not desk.edit("secret", "x")
        policy.set(AccessPolicy(can_access=lambda _: False))
        assert not desk.read_only
        home.unregister_tap(policy)
        assert desk.read_only and other.read_only
        assert_published(desk, k.READ_ONLY, True)
        replacement = create_atom_value_tap(k.ACCESS, initial=AccessPolicy())
        home.register_tap(replacement)
        try:
            assert not desk.edit("secret", "x") and desk.read_only
            assert not desk.update_appearance(theme="solar")
        finally:
            home.unregister_tap(replacement)
    finally:
        asyncio.run(desk.shutdown())
        asyncio.run(other.shutdown())
        grok.main_presentation_context.unregister_tap(shadow)


def test_image_policy():
    allowed = {"example.org"}
    assert permitted("https://example.org/file.png", allowed)
    for url in (
        "file:///foo",
        "http://example.org",
        "https://example.org.evil",
        "https://user@example.org",
    ):
        assert not permitted(url, allowed)


def test_deliver_only_to_live_generation(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import get_ident

    d = example("qt6", store=tmp_path / "desk.json")
    events = []
    tab = next(iter(d.sessions.values()))

    def record(value):
        events.append((get_ident(), value))

    try:
        with ThreadPoolExecutor(1) as pool:
            deliver = tab.ui_guard(record)
            pool.submit(deliver, "ok").result()
            assert not events
            d.delivery.drain()
            assert events == [(get_ident(), "ok")]
            pool.submit(deliver, "late").result()
            assert d.retarget(tab.id, {"document": "other"})
            d.delivery.drain()
            tab.ui_guard(record)("reset")
            assert d.reset()
            current = d.sessions[tab.id]
            assert current is not tab
            d.delivery.drain()
            current.ui_guard(record)("closed")
            d.close(current.id)
            d.delivery.drain()
            deliver = next(iter(d.sessions.values())).ui_guard(record)
            deliver("stopping")
    finally:
        asyncio.run(d.shutdown())
    deliver("disposed")
    d.delivery.drain()
    assert events == [(get_ident(), "ok")]


@pytest.mark.parametrize("size", [None, [-1, 4], [True, 800], ["3", 800], [500], {}])
def test_invalid_window_size_is_ignored(size):
    d = Desktop(backend="tk")
    try:
        d.restore(dict(d.snapshot(), window_size=size))
        assert d.window_size is None
    finally:
        asyncio.run(d.shutdown())


@pytest.mark.parametrize("backend", ["qt6", "tk", "appkit"])
def test_window_state_moves_between_memory_desks(backend):
    placement = WindowPlacement(Rect(53, 67, 920, 600), Display("one", Rect(0, 0, 1920, 1040)))
    first, second = Desktop(backend=backend), Desktop(backend=backend)
    try:
        assert first.window_state() == {}
        first.window_size = (920, 600)
        first.window_placement.set(placement)
        state = json.loads(json.dumps(first.window_state()))
        second.restore_window_state(state)
        assert second.window_size == (920, 600)
        assert second.window_placement.get() == placement
        assert "window_size" not in second.snapshot()
        second.restore_window_state("broken")
        assert second.window_size == (920, 600)
    finally:
        asyncio.run(first.shutdown())
        asyncio.run(second.shutdown())


@pytest.mark.parametrize("placement", [None, {"display": []}, {
    "display": {"name": "bad", "area": dict(x=0, y=0, width=0, height=600)},
    "bounds": dict(x=0, y=0, width=920, height=600),
}])
def test_size_survives_missing_or_invalid_placement(tmp_path, placement):
    d = Desktop(backend="qt6")
    SessionStore(d, tmp_path / "desk.json")
    try:
        data = dict(d.snapshot(), window_size=[920, 600])
        if placement is not None:
            data["window_placement"] = placement
        d.restore(data)
        assert d.window_size == (920, 600)
        assert "window_placement" not in d.snapshot()
    finally:
        asyncio.run(d.shutdown())


def test_memory_desk_does_not_restore_size():
    d = Desktop(backend="tk")
    try:
        d.restore(dict(d.snapshot(), window_size=[920, 600]))
        assert d.window_size is None
        assert "window_size" not in d.snapshot()
    finally:
        asyncio.run(d.shutdown())


def test_no_delivery_while_disposed_presentation_is_held():
    d = example("qt6")
    tab = next(iter(d.sessions.values()))
    end = d.workbench.hold_presentation(tab.id)
    events = []
    try:
        tab.ui_guard(events.append)("late")
        d.workbench.dispose()
        assert not tab.released
        d.delivery.drain()
        assert not events
    finally:
        end()
        asyncio.run(d.shutdown())


def test_plugin_colors_round_trip_and_retirement(tmp_path):
    from gryth import ThemeColor

    name = "example.editor.paper"
    defaults = dict(light="#ffffff", dark="#181818", gyldan="#091020", solar="#ffefdf")

    def plugin(keys):
        return Plugin(keys.plugin("example.editor"), theme_colors={name: ThemeColor("Paper", defaults)})

    path = tmp_path / "desk.json"
    d = example("tk", store=path)
    try:
        d.add(plugin)
        assert_published(d, d.keys.THEME_COLORS, {name: "#ffffff"})
        with pytest.raises(ValueError):
            d.set_theme_color(name, "#12")
        assert d.set_theme_color(name, "#BBee00")
        assert d.set_theme_color(name, "#121212", theme="dark")
        assert_published(d, d.keys.THEME_COLORS, {name: "#bbee00"})
        assert d.save()
    finally:
        asyncio.run(d.shutdown())
    d = example("tk", store=path)
    try:
        assert_published(d, d.keys.THEME_COLORS, {})
        reg = d.add(plugin)
        assert_published(d, d.keys.THEME_COLORS, {name: "#bbee00"})
        d.update_appearance(theme="dark")
        assert_published(d, d.keys.THEME_COLORS, {name: "#121212"})
        d.mode.set(True)
        assert not d.set_theme_color(name, None)
        d.mode.set(False)
        assert d.set_theme_color(name, None)
        assert_published(d, d.keys.THEME_COLORS, {name: "#181818"})
        assert asyncio.run(d.remove(reg))
        assert_published(d, d.keys.THEME_COLORS, {})
    finally:
        asyncio.run(d.shutdown())


def test_plugin_colors_require_namespaced_rgb_defaults():
    from gryth import ThemeColor

    d = Desktop()
    try:
        defaults = dict(light="#ffffff", dark="#181818", gyldan="#091020", solar="#ffefdf")
        for name, colors in (("other.tool.paper", defaults), ("example.editor.paper", {}),
                             ("example.editor.paper", dict(defaults, solar="bad"))):
            with pytest.raises(ValueError, match="Invalid theme color"):
                d.add(lambda k: Plugin(k.plugin("example.editor"),
                                      theme_colors={name: ThemeColor("Paper", colors)}))
        assert not d.plugins
    finally:
        asyncio.run(d.shutdown())
