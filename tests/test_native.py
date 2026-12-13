"""Exercise real native controls in an isolated process for each installed adapter."""

import asyncio
import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from time import monotonic

import pytest


@pytest.mark.parametrize("backend", ["qt6", "tk", "appkit"])
def test_native(backend):
    if not find_spec("pyrolyze_" + backend) or (
        backend == "appkit" and sys.platform != "darwin"
    ):
        pytest.skip("adapter unavailable")
    env = dict(
        os.environ, QT_QPA_PLATFORM="offscreen", PYROLYZE_RUNTIME_MODE="transactional"
    )
    env["PYTHONPATH"] = os.pathsep.join(sys.path)
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), backend],
        env=env,
        capture_output=True,
        check=False,
        timeout=40,
        text=True,
        errors="replace",
    )
    assert (
        result.returncode == 0
        and "completed" in result.stdout
        and "Traceback" not in result.stderr
    ), (result.stdout, result.stderr[-2000:])


def drag_qt(view, cancel):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QTabWidget

    window = view.window()
    pane = next(w for w in window.findChildren(QTabWidget) if w.objectName() == "main")
    bar = pane.tabBar()
    start = bar.tabRect(pane.currentIndex()).center()
    end = bar.mapFromGlobal(window.frameGeometry().topRight() + QPoint(35, 100))
    QTest.mousePress(bar, Qt.LeftButton, pos=start)
    QTest.mouseMove(bar, end)
    if cancel:
        QTest.keyClick(bar, Qt.Key_Escape)
    QTest.mouseRelease(bar, Qt.LeftButton, pos=end)


def descendants(widget, children):
    for child in children(widget):
        yield child
        yield from descendants(child, children)


def drag_tk(view, cancel):
    import tkinter as tk
    from tkinter.ttk import Notebook

    w = view.window()
    book = next(
        c
        for c in descendants(w, lambda parent: parent.winfo_children())
        if isinstance(c, Notebook) and len(c.tabs()) == 2
    )
    index = book.index("current")
    for x in range(4, book.winfo_width(), 3):
        try:
            if book.index(f"@{x},10") == index:
                break
        except tk.TclError:
            continue
    end = w.winfo_rootx() + w.winfo_width() + 30 - book.winfo_rootx()
    book.focus_force()
    book.event_generate("<ButtonPress-1>", x=x + 5, y=10)
    book.event_generate("<B1-Motion>", x=end, y=100, state=256)
    if cancel:
        book.event_generate("<Escape>")
    book.event_generate("<ButtonRelease-1>", x=end, y=100)


def drag_appkit(view, cancel):
    import AppKit as A

    w = view.window()
    strip = next(
        c
        for c in descendants(w.contentView(), lambda parent: parent.subviews())
        if isinstance(c, A.NSSegmentedControl) and c.segmentCount() == 2
    )
    start = strip.convertPoint_toView_(
        (strip.bounds().size.width * 0.75, strip.bounds().size.height / 2), None
    )
    end = (w.frame().size.width + 30, 250)

    def mouse(kind, point):
        return A.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
            kind,
            point,
            0,
            A.NSProcessInfo.processInfo().systemUptime(),
            w.windowNumber(),
            None,
            1,
            1,
            1,
        )

    events = [
        mouse(A.NSEventTypeLeftMouseDown, start),
        mouse(A.NSEventTypeLeftMouseDragged, end),
    ]
    if cancel:
        events.append(
            A.NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
                A.NSEventTypeKeyDown,
                end,
                0,
                0,
                w.windowNumber(),
                None,
                chr(27),
                chr(27),
                False,
                53,
            )
        )
    events.append(mouse(A.NSEventTypeLeftMouseUp, end))
    for event in events:
        A.NSApp().postEvent_atStart_(event, False)


def exercise(d):
    from gryth import ToolLink

    host = d.host

    def view(key):
        state = d.workbench.presentation
        shown = {r.selected for r in state.regions} | {f.tab.id for f in state.floating}
        return next(
            v
            for v in host.views.values()
            if key in v.controls and (v.mount.tab is None or v.mount.tab.id in shown)
        )

    def click(key):
        v = view(key)
        c = v.controls[key]
        if d.backend == "tk":
            assert c.winfo_width() > 5
            c.invoke()
        elif d.backend == "qt6":
            assert c.width() > 5
            c.click()
        else:
            assert c.frame().size.width > 5
            c.performClick_(None)

    for v in host.views.values():
        print(v.kind, v.width(), list(v.controls), flush=True)
    assert view("nord").width() > 150 and view("welcome").width() > 150
    assert "Field notes" in view("welcome").items["workspace-name"].label
    assert view("split").kind == "rail"
    welcome = view("welcome").mount.tab
    d.reveal(welcome.id)
    yield
    drag = {"qt6": drag_qt, "tk": drag_tk, "appkit": drag_appkit}[d.backend]
    drag(view("welcome"), True)
    yield
    assert not d.workbench.presentation.floating
    drag(view("welcome"), False)
    yield
    assert d.workbench.presentation.floating[0].tab.id == welcome.id
    assert view("welcome").is_child()
    d.reveal(welcome.id)
    yield
    assert view("welcome").mount.tab is welcome and not view("welcome").is_child()
    click("settings")
    yield
    assert len([t for t in d.sessions.values() if t.tool_id == "gryth.settings"]) == 2
    click("split")
    yield
    assert len(d.workbench.presentation.regions) == 3
    selected = d.workbench.presentation.active
    click("join")
    yield
    assert (
        len(d.workbench.presentation.regions) == 2
        and d.workbench.presentation.active == selected
    )
    d.reveal(
        next(t.id for t in d.sessions.values() if t.tool_id == "example.outline.tree")
    )
    yield
    click("nord")
    yield
    click("zoom+")
    yield
    click("font_scale-")
    yield
    click("themed")
    yield
    a = d.appearance.get()
    assert (a.theme, a.zoom, a.font_scale, a.themed) == ("nord", 1.05, 9.5, False)
    settings = view("solar").mount.tab
    change = settings.read(d.keys.SET_APPEARANCE)
    change(zoom=1.5, font_scale=15, theme="dark")
    yield
    assert not view("zoom+").items["zoom+"].enabled
    assert not view("font_scale+").items["font_scale+"].enabled
    d.mode.set(True)
    yield
    assert not view("light").items["light"].enabled and not change(theme="light")
    d.mode.set(False)
    change(zoom=0.7, font_scale=5)
    yield
    assert not view("zoom-").items["zoom-"].enabled
    change(zoom=1, font_scale=10)
    yield
    outline = view("inspect").mount.tab
    click("Sources")
    yield
    click("inspect")
    yield
    detail = view("pin").mount.tab
    assert detail.read(d.keys.SELECTION) == "Sources"
    host.show_debug()
    yield
    click("collapse")
    yield
    assert d.collapsed
    click("back")
    yield
    assert not d.debug
    d.settings()
    yield
    secondary = d.open(ToolLink("settings"), region="main").tab_id
    yield
    host.toggle_float()
    yield
    assert d.workbench.presentation.floating[0].tab.id == secondary
    copies = [v for v in host.views.values() if "solar" in v.items]
    assert len(copies) >= 2
    next(v for v in copies if v.mount.tab.id == secondary).invoke("solar")
    yield
    assert all(v.items["solar"].value for v in copies)
    d.reveal(secondary)
    yield
    d.close(secondary)
    yield
    assert secondary not in d.sessions and outline.read(d.keys.SELECTION) == "Sources"
    d.reveal(outline.id)
    yield
    assert view("inspect").mount.tab is outline
    d.workbench.split(outline.id, region="main", edge="right")
    yield
    assert view("inspect").mount.tab is outline
    d.settings()
    yield
    click("reset")
    yield
    assert len(d.sessions) == 3 and d.appearance.get().theme == "light"
    assert view("welcome").mount.tab is not welcome
    assert not d.errors, d.errors


def native(backend):
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as temp:
        launch(backend, Path(temp) / "desk.json")


def launch(backend, path):
    from gryth_pyrolyze.cli import example

    d = example(backend, store=path)
    root = d.mount()
    advance = d.host.tick
    steps = exercise(d)
    due = monotonic() + 0.4
    done = False

    def tick():
        nonlocal done, due
        advance()
        if not done and monotonic() > due:
            try:
                next(steps)
                due = monotonic() + 0.16
            except StopIteration:
                done = True
                print("completed", flush=True)
            except Exception:
                import traceback

                traceback.print_exc()
                done = True

    d.host.tick = tick
    try:
        d.host.module.run(root, d, 12)
    finally:
        d.host.close()
        root.close()
        asyncio.run(d.shutdown())


if __name__ == "__main__":
    native(sys.argv[1])
