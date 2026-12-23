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
"""
