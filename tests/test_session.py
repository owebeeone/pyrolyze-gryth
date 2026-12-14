import asyncio

import pytest
from grip_core import GripRegistry, Grok, create_atom_value_tap

from gryth import Command, Keys, Plugin, ToolLink
from gryth_pyrolyze import Desktop
from gryth_pyrolyze.appearance import Appearance, permitted
from gryth_pyrolyze.cli import example


def test_reopen_reset_and_drafts(tmp_path):
    path = tmp_path / "desk.json"
    d = example("tk", store=path)
    d.update_appearance(
        theme="nord",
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
        assert d.appearance.get().theme == "nord" and len(d.sessions) == 4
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


def test_external_and_memory(tmp_path):
    grok = Grok(GripRegistry())
    keys = Keys(grok.get_registry())
    tap = create_atom_value_tap(keys.APPEARANCE, initial=Appearance(theme="solar"))
    d = Desktop(grok, appearance=tap)
    try:
        assert not d.reset()
        d.store = tmp_path / "desk.json"
        assert d.reset() and "appearance" not in d.snapshot()
        assert tap.get().theme == "solar"
    finally:
        asyncio.run(d.shutdown())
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
    d = Desktop(store=path)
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


def test_recheck_policy():
    d = Desktop(permissions={"write"})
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
        d.mode.set(True)
        assert not d.dispatch("cmd.write")
        d.mode.set(False)
        assert d.dispatch("cmd.write")
        asyncio.run(d.remove(reg))
        assert not d.dispatch("cmd.write") and len(calls) == 1
    finally:
        asyncio.run(d.shutdown())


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
