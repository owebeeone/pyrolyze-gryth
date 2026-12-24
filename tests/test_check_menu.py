"""Qt menu keyboard, pointer and tab lifetime in a private event loop."""
import os
import subprocess
import sys

import pytest


def test_check_menu():
    pytest.importorskip("PySide6")
    subprocess.run([sys.executable, "-c", SCRIPT], check=True, timeout=30,
                   env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})


SCRIPT = """
from types import SimpleNamespace
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from gryth_pyrolyze.check_menu import CheckMenu

app = QApplication([])
button = QPushButton("Options")
button.show()
first = button.addAction("One")
second = button.addAction("Two")
for option in (first, second):
    option.setCheckable(True)
theme = SimpleNamespace(window="#eee", text="#333", border="#555", accent="#222", on_accent="#fff")
from pyrolyze.desktop import load_desktop_backend
binding = CheckMenu(load_desktop_backend("qt6"))
binding.attach(button)
binding.popup(theme)
app.processEvents()
menu = binding.menu
QTest.mouseClick(menu, Qt.LeftButton, pos=menu.actionGeometry(first).center())
assert menu.isVisible() and first.isChecked() and not second.isChecked()
menu.setActiveAction(second)
QTest.keyClick(menu, Qt.Key_Space)
assert menu.isVisible() and first.isChecked() and second.isChecked()
QTest.keyClick(menu, Qt.Key_Escape)
assert binding.menu is None
binding.popup(theme)
assert binding.menu.actions() == [first, second]
binding.detach(button)
assert binding.menu is None and binding.button is None

# The same popup can be owned by a shared panel across declarative refreshes.
from dataclasses import replace
from PySide6.QtWidgets import QWidget
from gryth_pyrolyze.appearance import Appearance
from gryth_pyrolyze.shell import MenuAction, PanelControl
from pyrolyze_qt6.extensions.desktop import Surface

host = QWidget()
host.resize(170, 160)
host.show()
events = []
shell = SimpleNamespace(appearance=Appearance(), views={}, revision=0, image_version=0,
                        backdrop=SimpleNamespace(detach=lambda _: None))
def attach(widget):
    events.append("attach")
    binding.attach(widget)
def detach(widget):
    events.append("detach")
    binding.detach(widget)
choice = MenuAction("files.keep", "Keep", False, lambda: events.append("stale"))
other = MenuAction("files.copy", "Copy", False, lambda: events.append("copy"))
items = [PanelControl("options", "button", "A long label " * 6, lambda: binding.popup(theme),
                      object_name="files.options", accessible_name="File options", tooltip="Choose options",
                      on_mount=attach, on_unmount=detach, menu_actions=(choice, other))]
mount = SimpleNamespace(shell=shell, kind="page", accessible=lambda item: item.label,
                        items=lambda: items, invoke=lambda item: item.action())
panel = Surface(host, mount)
shell.views[id(host)] = panel
def refresh():
    shell.revision += 1
    panel.refresh()
    app.processEvents()
refresh()
b = panel.controls["options"]
assert b.objectName() == "files.options" and b.accessibleName() == "File options"
assert b.toolTip() == "Choose options" and b.text() != items[0].label
b.click()
first, second = b.actions()
assert first.objectName() == "files.keep" and binding.menu.actions() == [first, second]
items[0] = replace(items[0], menu_actions=(replace(choice, checked=True, action=lambda: events.append("new")), other))
refresh()
assert b.actions() == binding.menu.actions() == [first, second] and first.isChecked()
first.trigger()
assert events == ["attach", "new"]
old = items.pop()
refresh()
assert events[-1] == "detach" and binding.menu is None
items.append(old)
refresh()
panel.close()
assert events == ["attach", "new", "detach", "attach", "detach"]
host.close()
"""
