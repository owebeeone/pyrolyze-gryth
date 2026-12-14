import ast
import asyncio
from pathlib import Path
import sys

import pytest
from inspector import plugin as inspector
from outline import plugin as outline
from pyrolyze.magic_tabs import Rejected

from gryth import Plugin, Tool, ToolLink
from gryth_pyrolyze import Desktop


@pytest.fixture
def desk():
    d = Desktop(backend="qt6")
    d.add(outline)
    d.add(inspector)
    yield d
    asyncio.run(d.shutdown())


def test_cold_and_collision(desk):
    assert "AppKit" not in sys.modules
    old = desk.registry.get()
    with pytest.raises(ValueError):
        desk.add(
            lambda k: Plugin(
                k.plugin("bad.owner"),
                tools={"example.outline.tree": next(iter(desk.tools.values()))},
            )
        )
    assert desk.registry.get() is old
    assert not desk.dispatch("example.outline.open")
    desk.document("D")
    assert desk.dispatch("example.outline.open")
    desk.document(None)
    assert not desk.dispatch("example.outline.open")


def test_ownership(desk):
    desk.document("D")
    link = ToolLink("example.outline.tree", {"document": "D"})
    a, b = [desk.open(link).tab_id for _ in range(2)]
    assert a != b
    entry = desk.sessions[a]
    assert entry is not desk.sessions[b]
    detail = desk.open_wired(a, ToolLink("example.inspector.detail")).tab_id
    follower = desk.sessions[detail]
    previous = follower.ticket()
    assert desk.wire(detail, b)
    assert not follower.accepts(previous)
    desk.pin(detail)
    assert follower.source is None and follower.params["document"] == "D"
    assert desk.wire(detail, a)
    assert not desk.wire(a, detail)
    desk.close(a)
    assert follower.source is None and entry.released
    assert not desk.wire(detail, a)


def test_preflight_and_safe_errors(desk, caplog):
    desk.document("D")
    desk.dispatch("example.outline.open")
    data = desk.snapshot()
    data["tabs"] *= 2
    other = Desktop(backend="qt6")
    try:
        with pytest.raises(ValueError):
            other.restore(data)
        assert not other.sessions
    finally:
        asyncio.run(other.shutdown())

    def fail(*args):
        raise RuntimeError("sensitive-sentinel")

    desk.add(
        lambda k: Plugin(
            k.plugin("test.bad"),
            tools={
                "test.fail": Tool(
                    "Bad",
                    views={"qt6": next(iter(desk.tools.values())).view_for("qt6")},
                    tab_taps=fail,
                )
            },
        )
    )
    result = desk.open(ToolLink("test.fail"))
    assert isinstance(result, Rejected)
    assert "sensitive-sentinel" not in str(result) + caplog.text + str(desk.errors)


def test_hold_drain(desk):
    desk.document("D")
    desk.dispatch("example.outline.open")
    entry = next(iter(desk.sessions.values()))
    release = desk.workbench.hold_presentation(entry.id)

    async def check():
        task = asyncio.create_task(desk.shutdown())
        await asyncio.sleep(0)
        assert not entry.released and not task.done()
        release()
        await asyncio.wait_for(task, 1)
        assert entry.released

    asyncio.run(check())


def test_new_backend_can_use_the_same_tools_without_loading_a_toolkit():
    d = Desktop(backend="test_surface")
    try:
        d.add(outline)
        d.add(inspector)
        d.document("D")
        assert d.dispatch("example.outline.open")
        assert any(t.tool_id == "example.outline.tree" for t in d.sessions.values())
    finally:
        asyncio.run(d.shutdown())


def test_desktop_and_plugins_keep_toolkit_imports_in_providers():
    root = Path(__file__).resolve().parents[1]
    native = {
        "AppKit", "Foundation", "Quartz", "PySide6", "tkinter",
        "pyrolyze_appkit", "pyrolyze_qt6", "pyrolyze_tk",
    }
    for base in ("src", "examples"):
        for path in (root / base).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    modules = [name.name for name in node.names]
                elif isinstance(node, ast.ImportFrom):
                    modules = [node.module or ""]
                else:
                    continue
                assert not native.intersection(m.split(".")[0] for m in modules), path
