"""The desk's icon component fills the mount its window advertises."""

import os
import subprocess
import sys

import pytest


@pytest.mark.parametrize("shown", ["icon", "plain"])
@pytest.mark.parametrize("backend", ["qt6", "tk", "appkit"])
def test_window_icon_component_reaches_the_native_window(backend, shown, tmp_path):
    pytest.importorskip("pyrolyze_" + backend) if backend != "appkit" else pytest.importorskip("AppKit")
    (tmp_path / "desk_icon.py").write_text(f'''#@pyrolyze
from pyrolyze.api import pyrolyze
from pyrolyze.windows import Window, WindowIcon

@pyrolyze
def icon():
    WindowIcon(({str(tmp_path / "icon.png")!r},))

events = []

@pyrolyze
def helper():
    Window("Help", on_mount=lambda w: events.append("mounted"),
           on_unmount=lambda w: events.append("unmounted"))
''')
    result = subprocess.run(
        [sys.executable, "-c", _SCRIPT, str(tmp_path), backend, shown],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, capture_output=True, text=True, timeout=40,
    )
    assert result.returncode == 0, result.stdout + result.stderr


_SCRIPT = '''
import sys
from pathlib import Path
from PIL import Image

folder, backend = sys.argv[1:3]
Image.new("RGBA", (32, 32), "red").save(Path(folder, "icon.png"))
sys.path.insert(0, folder)
import pyrolyze
from gryth_pyrolyze import Desktop, Navigation
from gryth_pyrolyze.components import welcome_plugin
from desk_icon import icon as brand, helper, events
from pyrolyze.windows import child_windows, window_icon

shown = sys.argv[3] == "icon"
from gryth import Plugin
desk = Desktop(backend=backend)
desk.configure_navigation(Navigation("Testing", menu_only=True, overlay=True))
if shown:
    owner = desk.add(lambda k: Plugin(k.plugin("test.brand"), window_mounts={window_icon: brand}))
desk.add(welcome_plugin)
root = desk.mount()
try:
    window = root.windows[0]
    if backend == "qt6":
        from PySide6.QtWidgets import QPushButton
        root.host.show()
        window.activateWindow()
        for _ in range(6):
            root.host.app.processEvents()
        button = window.findChild(QPushButton, "desktop.menu")
        for icon in (window.windowIcon(), button.icon()):
            assert icon.isNull() is not shown
            assert not shown or icon.pixmap(16, 16).toImage().pixelColor(9, 9).name() == "#ff0000"
        assert button.text().endswith("Testing") and ("☰" in button.text()) is not shown
        assert button.accessibleName() == "Testing menu"
        # The window focuses the button when it opens. Only Tab may show that.
        from PySide6.QtCore import Qt
        button.clearFocus()
        plain = button.grab().toImage()
        button.setFocus(Qt.ActiveWindowFocusReason)
        assert button.hasFocus() and button.grab().toImage() == plain
        button.clearFocus()
        from PySide6.QtTest import QTest
        QTest.mouseClick(button, Qt.LeftButton)
        assert button.hasFocus() and not button.property("keyboardFocus")
        desk.host.close_navigation()
        button.clearFocus()
        button.setFocus(Qt.TabFocusReason)
        assert button.grab().toImage() != plain
        button.clearFocus()
        assert button.grab().toImage() == plain
        # Reporting the icon must not rebuild the button that reports it.
        for _ in range(6):
            desk.host.tick()
            root.host.app.processEvents()
        assert window.findChildren(QPushButton, "desktop.menu") == [button]
    elif backend == "tk":
        assert [i.get(9, 9) for i in window._icon] == ([(255, 0, 0)] if shown else [])
        for _ in range(3):
            desk.host.tick()
            window.update()
        bar, = [view for view in desk.host.views.values() if "menu" in view.controls and hasattr(view, "icon")]
        button = bar.controls["menu"]
        assert "Testing" in button.cget("text") and ("☰" in button.cget("text")) is not shown
        assert not shown or (bar.icon.width(), bar.icon.get(3, 3)) == (16, (255, 0, 0))
        assert bool(button.cget("image")) is shown
    elif shown:
        import AppKit
        assert AppKit.NSApplication.sharedApplication().applicationIconImage().size().width == 32
    if shown and backend in ("qt6", "tk"):
        import asyncio
        import time

        def flush():
            for _ in range(20):
                desk.host.tick()
                if backend == "qt6":
                    QTest.qWait(10)
                else:
                    window.update()
                    time.sleep(0.01)

        # A second selector can mount and retire independently on the same window.
        other = desk.add(lambda k: Plugin(k.plugin("test.help"), window_mounts={child_windows: helper}))
        flush()
        assert events == ["mounted"], events
        asyncio.run(desk.remove(owner))
        flush()
        assert root.windows[0] is window
        if backend == "qt6":
            assert window.windowIcon().isNull() and button.icon().isNull()
        else:
            assert not window._icon and not button.cget("image")
        assert events == ["mounted"], events
        asyncio.run(desk.remove(other))
        flush()
        assert events == ["mounted", "unmounted"], events
finally:
    desk.host.close()
    root.close()
'''
