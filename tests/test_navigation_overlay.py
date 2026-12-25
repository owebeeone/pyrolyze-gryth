"""The original navigation slides over content with identical native adapters."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("backend", ["qt6", "tk"])
def test_navigation_overlay(backend):
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), backend],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True, text=True, timeout=25,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def scenario(backend):
    import asyncio
    import time
    from grip_core import create_atom_value_tap
    from pyrolyze.desktop import PanelItem
    from gryth import Command, Plugin, ToolLink
    from gryth_pyrolyze import Desktop, Navigation
    from gryth_pyrolyze.components import settings_plugin, welcome_plugin

    desk = Desktop(backend=backend)
    desk.configure_navigation(Navigation(
        "Overlay", menu_only=True, overlay=True, hidden_tools=("gryth.welcome",),
    ))
    desk.add(settings_plugin)
    desk.add(welcome_plugin)
    desk.add(lambda keys: Plugin(keys.plugin("test.launcher"), commands={
        "test.new": Command("New welcome", lambda app: app.open(ToolLink("gryth.welcome"))),
    }))
    desk.open(ToolLink("gryth.welcome"))
    desk.update_appearance(animations="slow", themed=False)
    root = desk.mount()
    host = desk.host
    try:
        def pump():
            host.tick()
            if backend == "qt6":
                from PySide6.QtTest import QTest
                QTest.qWait(15)
            else:
                root.host.root.update()
                time.sleep(.015)

        def until(condition):
            deadline = time.monotonic() + 6
            while not condition():
                assert time.monotonic() < deadline, desk.errors
                pump()

        for _ in range(8):
            pump()
        bar = next(v for v in host.views.values() if v.kind == "bar")
        def native_popup(*args):
            raise AssertionError("overlay must not open a native popup")
        bar.menu = native_popup
        def click_title():
            button = bar.controls["menu"]
            button.click() if backend == "qt6" else button.invoke()
        def width(widget):
            return widget.width() if backend == "qt6" else widget.winfo_width()
        page = next(v.widget for v in host.views.values() if v.kind == "page")
        original_width = width(page)
        assert host.overlay_width() == 0
        click_title()
        until(lambda: 0 < host.overlay_width() < desk.sidebar_width)
        halfway = host.overlay_width()
        # A second click reverses the current slide instead of jumping.
        click_title()
        assert abs(host.overlay_width() - halfway) <= 1
        until(lambda: host.overlay_width() == 0)
        click_title()
        until(lambda: host.overlay_width() == desk.sidebar_width)
        assert width(page) == original_width
        rail = next(v for v in host.views.values() if v.kind == "rail")
        assert set(rail.items) == {i.id for i in host.rail()}
        assert {"split", "join", "float", "close", "settings", "windows", "command-test.new"} <= rail.items.keys()
        assert "gryth.welcome" not in rail.items
        assert "tools" not in rail.items  # No empty section after hiding the duplicate launcher.
        assert rail.items["panes"].kind == "heading" and rail.items["panes"].action is None
        assert rail.items["commands"].kind == "heading" and rail.items["commands"].action is None
        key = desk.keys.key("test.navigation")
        rows = create_atom_value_tap(key, initial=(PanelItem("app", "heading", "First"),))
        registration = desk.add(lambda k: Plugin(k.plugin("test.menu"), navigation=key,
                                                 root_taps=lambda _: (rows,)))
        until(lambda: "app" in rail.items)
        assert rail.items["app"].label == "First" and "settings" not in rail.items
        rows.set((PanelItem("app", "heading", "Edited"),))
        until(lambda: rail.items["app"].label == "Edited")
        asyncio.run(desk.remove(registration))
        until(lambda: "settings" in rail.items and "app" not in rail.items)
        assert width(page) == original_width
        rail.invoke("settings")
        until(lambda: not host.overlay_open and host.overlay_width() == 0)
        assert any(tab.tool_id == "gryth.settings" for tab in desk.sessions.values())
        click_title()
        until(lambda: host.overlay_width() == desk.sidebar_width)
        before = len(desk.sessions)
        rail.invoke("command-test.new")
        until(lambda: len(desk.sessions) == before + 1 and host.overlay_width() == 0)
        # Reduced motion and an explicit Off setting retain the same actions.
        desk.update_appearance(animations="off")
        click_title()
        assert host.overlay_width() == desk.sidebar_width
        rail.invoke("collapse")
        assert host.overlay_width() == 0
        host.system_reduced = lambda: True
        desk.update_appearance(animations="system")
        click_title()
        assert host.overlay_width() == desk.sidebar_width
        click_title()
        assert host.overlay_width() == 0
        assert not desk.errors
    finally:
        host.close()
        root.close()
        asyncio.run(desk.shutdown())
    assert not desk.errors


if __name__ == "__main__":
    scenario(sys.argv[1])
