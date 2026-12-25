import asyncio
import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import pytest

from gryth_pyrolyze.geometry import Display, Rect, WindowPlacement, capture_qt_window


left = Display("left", Rect(-1600, -200, 1600, 1000), "abc")
primary = Display("main", Rect(0, 0, 1920, 1080))
saved = WindowPlacement(Rect(-1200, 50, 700, 450), left)


def test_rearrange_and_scale():
    assert saved.resolve([primary, left]) == saved.bounds
    moved = Display("new connector", Rect(1920, 40, 1200, 800), "abc")
    assert saved.resolve([left, moved]) == saved.bounds
    assert saved.resolve([primary, Display("left", left.area), moved]) == Rect(2220, 240, 700, 450)
    assert saved.resolve([primary, Display("left", moved.area)]) == Rect(2220, 240, 700, 450)


def test_missing_and_oversized():
    assert saved.resolve([]) is None
    assert saved.resolve([primary]) == Rect(480, 270, 700, 450)
    tiny = Display("replacement", Rect(-1300, 0, 600, 400))
    assert saved.resolve([primary, tiny], frame=(10, 30)) == Rect(-1300, 0, 590, 370)


def test_qt_restart(tmp_path):
    if not find_spec("pyrolyze_qt6"):
        pytest.skip("Qt provider unavailable")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=os.pathsep.join(sys.path),
               PYROLYZE_RUNTIME_MODE="transactional")
    for phase in ("save", "restore"):
        subprocess.run([sys.executable, __file__, str(tmp_path / "desk.json"), phase],
                       check=True, timeout=20, env=env)


def run(path, phase):
    from desk_fixture import example

    desk = example("qt6", store=path)
    root = desk.mount()
    host = desk.host
    try:
        root.host.show()
        app = root.host.app
        app.processEvents()
        host.tick()
        if phase == "restore":
            # A title bar applied in the first tick moves the window on Windows.
            window = root.windows[0]
            window.move(window.x() + 2, window.y() - 2)
            window.resize(window.width() + 2, window.height())
        for _ in range(5):
            app.processEvents()
            host.tick()
        window = next(v.window() for v in host.views.values() if v.kind == "bar")
        expected = Rect(53, 67, 680, 480)
        if phase == "save":
            window.resize(expected.width, expected.height)
            app.processEvents()
            host.tick()
            window.move(expected.x, expected.y)
            app.processEvents()
            assert desk.save()
        assert capture_qt_window(window).bounds == expected
        assert desk.window_placement.get().bounds == expected
    finally:
        host.close()
        root.close()
        asyncio.run(desk.shutdown())


if __name__ == "__main__":
    run(Path(sys.argv[1]), sys.argv[2])
