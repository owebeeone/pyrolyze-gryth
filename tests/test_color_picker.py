"""Exercise the actual Qt picker without sharing the desktop's event loop."""
import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_qt_picker():
    if not find_spec("pyrolyze_qt6"):
        pytest.skip("Qt adapter unavailable")
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    subprocess.run([sys.executable, str(Path(__file__).resolve())], env=env, check=True, timeout=20)


def exercise():
    from PySide6.QtCore import QRect, QTimer
    from PySide6.QtGui import QColor
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QPushButton
    from pyrolyze.desktop import load_desktop_backend
    from gryth_pyrolyze.color_picker import ColorEntry, pick_color

    app = QApplication([])
    host = SimpleNamespace(module=load_desktop_backend("qt6"), views={})
    tab = SimpleNamespace(desk=SimpleNamespace(host=host, backend="qt6"))
    button = QPushButton("Pick…")
    button.resize(100, 36)
    host.views[1] = SimpleNamespace(mount=SimpleNamespace(tab=tab),
                                    controls={"color": button, "color:pick": button})
    entry = ColorEntry("color", "input", "test", background="#123456")
    area = app.primaryScreen().availableGeometry()
    for pos, accept in ((area.topLeft() + button.rect().bottomRight(), False),
                        (area.bottomRight() - button.rect().bottomRight() * 2, True)):
        button.move(pos)
        button.show()
        QTest.qWait(80)
        seen = []

        def inspect():
            dialog = app.activeModalWidget()
            seen.append((dialog.frameGeometry(), dialog.currentColor().name()))
            if accept:
                dialog.setCurrentColor(QColor("#203040"))
                dialog.accept()
            else:
                dialog.reject()

        QTimer.singleShot(120, inspect)
        assert pick_color(tab, entry, "Test") == ("#203040" if accept else None)
        frame, initial = seen[0]
        assert initial == entry.background, initial
        anchor = QRect(button.mapToGlobal(button.rect().topLeft()), button.size())
        assert area.contains(frame) and not frame.intersects(anchor)
        assert frame.intersects(anchor.adjusted(-16, -16, 16, 16))
    button.close()


if __name__ == "__main__":
    exercise()
