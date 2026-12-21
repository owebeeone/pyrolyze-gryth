"""Exercise a plugin-owned control in each native backend's own process."""
import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import pytest

from gryth_pyrolyze.appearance import THEMES
from gryth_pyrolyze.scrollbar import Scrollbar


@pytest.mark.parametrize("backend", ["qt6", "tk", "appkit"])
def test_scrollbar(backend):
    if not find_spec("pyrolyze_" + backend):
        pytest.skip("adapter unavailable")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=os.pathsep.join(sys.path))
    subprocess.run([sys.executable, str(Path(__file__).resolve()), backend],
                   env=env, check=True, timeout=20)


def exercise(backend):
    if backend == "qt6":
        from PySide6.QtWidgets import QApplication, QScrollBar
        app = QApplication([])
        widget = QScrollBar()
    elif backend == "tk":
        import tkinter as tk
        from tkinter import ttk
        app = tk.Tk()
        app.withdraw()
        widget = ttk.Scrollbar(app)
    else:
        import AppKit as A
        app = A.NSApplication.sharedApplication()
        widget = A.NSScroller.alloc().initWithFrame_(((0, 0), (15, 200)))

    events = []
    bar = Scrollbar(backend, widget, THEMES["light"], events.append)
    bar.update(0, 0, 0)
    bar.update(100, 20, 100)
    assert bar.offset == 80
    bar.update(40, 20, 100)
    bar.style(THEMES["dark"])
    assert not events
    if backend == "qt6":
        assert widget.maximum() == 80 and widget.pageStep() == 20 and widget.value() == 40
        assert "255,255,255" in widget.styleSheet()
        widget.setValue(60)
    elif backend == "tk":
        assert widget.get() == (.4, .6)
        assert str(widget.cget("style"))
        widget.tk.call(widget.cget("command"), "scroll", 1, "pages")
    else:
        assert widget.doubleValue() == .5
        assert widget.knobProportion() == pytest.approx(.2)
        assert widget.knobStyle() == A.NSScrollerKnobStyleLight
        widget.setDoubleValue_(.75)
        widget.sendAction_to_(widget.action(), widget.target())
    assert events == [60]
    bar.close()
    if backend == "tk":
        app.destroy()


if __name__ == "__main__":
    exercise(sys.argv[1])
