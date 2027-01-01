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
    native_platform = {"darwin": "cocoa", "win32": "windows"}.get(sys.platform)
    if backend == "qt6" and native_platform and os.getenv("QT_QPA_PLATFORM") == native_platform:
        env["QT_QPA_PLATFORM"] = native_platform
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


def drag_back(view, cancel):
    """Drag the floating plugin's own grip to the visible main group."""
    host = view.shell
    header = view.float_header
    assert header is not None
    backend = host.desk.backend
    pane = host.docking._panes["main"]
    window = view.window()
    if backend == "qt6":
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        covered = QApplication.platformName() == "windows"
        position = QPoint(pane.width() - 25, 10)
        if covered:
            # Windows may deny foreground activation during an unattended run.
            # Keep just this test's source and destination above unrelated apps.
            import ctypes as c

            for target in (pane.window(), window):
                assert c.windll.user32.SetWindowPos(
                    c.c_void_p(int(target.winId())), c.c_void_p(-1), 0, 0, 0, 0, 0x13
                )
            pane.window().raise_()
            position = pane.rect().center() - QPoint(145, 115)
            window.setWindowOpacity(0.8)
            window.raise_()
        window.move(pane.mapToGlobal(position))
        yield
        dest = header.mapFromGlobal(pane.mapToGlobal(pane.rect().center()))
        previous = window.windowOpacity()
        if covered and cancel:
            QTest.mousePress(header, Qt.LeftButton, pos=header.rect().center())
            QTest.mouseMove(header, dest)
            yield
            assert window.windowOpacity() == 0
            # Release away from the painted destination.
            QTest.mouseRelease(header, Qt.LeftButton, pos=header.rect().center())
            assert window.windowOpacity() == previous
        QTest.mousePress(header, Qt.LeftButton, pos=header.rect().center())
        assert window.windowOpacity() == previous
        QTest.mouseMove(header, dest)
        yield
        if covered:
            assert window.isVisible() and window.windowOpacity() == 0
        assert host.docking._marker.painted, (host.docking._marker.drop, view.floating.tab.id, cancel)
        if cancel:
            QTest.keyClick(header, Qt.Key_Escape)
        QTest.mouseRelease(header, Qt.LeftButton, pos=dest)
        if cancel:
            assert window.windowOpacity() == previous
    elif backend == "tk":
        area = pane.notebook.master
        x, y = area.winfo_rootx(), area.winfo_rooty()
        covered = sys.platform == "win32"
        if covered:
            window.geometry(f"+{x + area.winfo_width() // 2 - 145}+{y + area.winfo_height() // 2 - 115}")
            window.attributes("-alpha", 0.8)
            window.lift()
        elif window.tk.call("tk", "windowingsystem") == "x11":
            # X11 rejects a dock if the source obscures any marker stroke.
            window.geometry(f"+{x + area.winfo_width() + 10}+{y}")
        else:
            window.geometry(f"+{x + area.winfo_width() - 25}+{y}")
        yield
        dest = dict(x=x + area.winfo_width() // 2 - header.winfo_rootx(),
                    y=y + area.winfo_height() // 2 - header.winfo_rooty())
        header.focus_force()
        sources = (window, header.winfo_toplevel()) if covered else ()
        previous = [w.attributes("-alpha") for w in sources]
        if covered and cancel:
            header.event_generate("<ButtonPress-1>", x=10, y=12)
            header.event_generate("<B1-Motion>", state=256, **dest)
            yield
            assert all(w.attributes("-alpha") == 0 for w in sources)
            header.event_generate("<ButtonRelease-1>", x=10, y=12)
            assert [w.attributes("-alpha") for w in sources] == previous
        header.event_generate("<ButtonPress-1>", x=10, y=12)
        assert [w.attributes("-alpha") for w in sources] == previous
        header.event_generate("<B1-Motion>", state=256, **dest)
        yield
        assert all(w.winfo_ismapped() and w.attributes("-alpha") == 0 for w in sources)
        assert host.docking._painted is not None
        if cancel:
            header.event_generate("<Escape>")
        header.event_generate("<ButtonRelease-1>", **dest)
        if cancel:
            assert [w.attributes("-alpha") for w in sources] == previous
    else:
        import AppKit as A

        rect = pane.window().convertRectToScreen_(pane.convertRect_toView_(pane.bounds(), None))
        window.setFrameTopLeftPoint_((A.NSMaxX(rect) - 25, A.NSMaxY(rect)))
        yield
        start = header.convertPoint_toView_((10, 12), None)
        dest = window.convertPointFromScreen_((A.NSMidX(rect), A.NSMidY(rect)))

        def send(kind, point):
            A.NSApp().sendEvent_(A.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
                kind, point, 0, 0, window.windowNumber(), None, 1, 1, 1,
            ))

        send(A.NSEventTypeLeftMouseDown, start)
        send(A.NSEventTypeLeftMouseDragged, dest)
        yield
        assert host.docking._marker.painted is not None
        if cancel:
            A.NSApp().sendEvent_(A.NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
                A.NSEventTypeKeyDown, dest, 0, 0, window.windowNumber(), None,
                chr(27), chr(27), False, 53,
            ))
        send(A.NSEventTypeLeftMouseUp, dest)


def resize_sidebar(d, rail):
    """Start on the visible outside edge, without targeting a hidden handle."""
    handle = rail.handle
    widget = rail.widget
    before = d.sidebar_width
    if d.backend == "qt6":
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        start = QPoint(widget.width() - 4, widget.height() // 2)
        assert widget.childAt(start) is handle
        pos = handle.mapFrom(widget, start)
        QTest.mousePress(handle, Qt.LeftButton, pos=pos)
        QTest.mouseMove(handle, pos + QPoint(50, 0))
        QTest.mouseRelease(handle, Qt.LeftButton, pos=pos + QPoint(50, 0))
        width = widget.width
    elif d.backend == "tk":
        x = widget.winfo_rootx() + widget.winfo_width() - 4
        y = widget.winfo_rooty() + widget.winfo_height() // 2
        assert widget.winfo_containing(x, y) is handle
        handle.event_generate("<ButtonPress-1>", x=3, y=30)
        handle.event_generate("<B1-Motion>", x=53, y=30, state=256)
        yield
        widget.update_idletasks()
        edge = widget.winfo_rootx() + before + 50
        assert handle.winfo_rootx() + handle.winfo_width() == edge
        assert d.host.docking._root.winfo_rootx() == edge
        handle.event_generate("<ButtonRelease-1>", x=3, y=30)
        width = widget.winfo_width
    else:
        import AppKit as A

        w = rail.window()
        width = lambda: round(widget.bounds().size.width)
        x, y = widget.convertPoint_toView_((width() - 4, 40), None)
        assert w.contentView().hitTest_((x, y)) is handle
        for kind, dx in ((A.NSEventTypeLeftMouseDown, 0), (A.NSEventTypeLeftMouseDragged, 50),
                         (A.NSEventTypeLeftMouseUp, 50)):
            event = A.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
                kind, (x + dx, y), 0, 0, w.windowNumber(), None, 1, 1, 1,
            )
            A.NSApp().sendEvent_(event)
    yield
    assert width() == d.sidebar_width == before + 50, (width(), d.sidebar_width, before)
    rail.shell.resize(before)
    yield
    assert width() == before


def close_gestures(d, window):
    """Close the intended instance, including when another pane is active."""
    from gryth import ToolLink

    board = d.workbench
    docking = d.host.docking
    original = set(d.sessions)
    initial = board.presentation.active
    def opened():
        return d.open(ToolLink("settings"), region="main").tab_id

    def click_close(cancel):
        pane = docking._panes["main"]
        if d.backend == "qt6":
            from PySide6.QtCore import QPoint, Qt
            from PySide6.QtTest import QTest

            bar = pane.tabBar()
            rect = bar.tabRect(bar.currentIndex())
            pt = QPoint(rect.right() - 15, rect.center().y())
            QTest.mousePress(bar, Qt.LeftButton, pos=pt)
            QTest.mouseRelease(bar, Qt.LeftButton, pos=rect.center() if cancel else pt)
        elif d.backend == "tk":
            book = pane.notebook
            selected = book.index("current")
            right = max(x for x in range(book.winfo_width()) if book.identify(x, 12)
                        and book.index(f"@{x},12") == selected)
            book.event_generate("<ButtonPress-1>", x=right - 15, y=12)
            book.event_generate("<ButtonRelease-1>", x=right - (40 if cancel else 15), y=12)
        else:
            import AppKit as A

            strip, _, _ = docking._strips["main"]
            rect = docking._faces["main"].frames()[strip.selectedSegment()]
            for kind, dx in ((A.NSEventTypeLeftMouseDown, 16),
                             (A.NSEventTypeLeftMouseUp, 40 if cancel else 16)):
                pos = (A.NSMaxX(rect) - dx, A.NSMidY(rect))
                event = A.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
                    kind, pos, 0, 0, window.windowNumber(), None, 1, 1, 1,
                )
                A.NSApp().sendEvent_(event)

    tab = opened()
    yield
    yield
    click_close(True)
    yield
    assert tab in d.sessions
    click_close(False)
    yield
    assert set(d.sessions) == original and not board.presentation.floating
    opened()
    yield
    pane = docking._panes["main"]
    if d.backend == "qt6":
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt

        pane.tabBar().setFocus()
        window.activateWindow()
        yield
        QTest.keyClick(pane.tabBar(), Qt.Key_W, Qt.ControlModifier)
    elif d.backend == "tk":
        book = pane.notebook
        if book.tk.call("tk", "windowingsystem") == "aqua":
            # Without a menubar Aqua intercepts Command-W as Close Window.
            assert window.cget("menu")
        book.focus_force()
        yield
        mod = "Command" if book.tk.call("tk", "windowingsystem") == "aqua" else "Control"
        book.event_generate(f"<{mod}-KeyPress-w>")
    else:
        import AppKit as A

        window.makeFirstResponder_(docking._strips["main"][0])
        A.NSApp().sendEvent_(A.NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
            A.NSEventTypeKeyDown, (0, 0), A.NSEventModifierFlagCommand, 0, window.windowNumber(), None,
            "w", "w", False, 13,
        ))
    yield
    assert set(d.sessions) == original
    tab = opened()
    yield
    board.detach(tab)
    yield
    child = next(v.window() for v in d.host.views.values() if v.mount.tab is d.sessions[tab] and v.is_child())
    if d.backend == "qt6":
        child.close()
    elif d.backend == "tk":
        child.tk.call(child.protocol("WM_DELETE_WINDOW"))
    else:
        child.performClose_(None)
    yield
    yield
    assert set(d.sessions) == original and not board.presentation.floating
    d.reveal(initial)
    yield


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
            # Canvas windows below the fold are unmapped until scrolled into view.
            v.ensure(c)
            v.body.update_idletasks()
            assert c.winfo_ismapped()
            assert c.winfo_width() > 5
            c.invoke()
        elif d.backend == "qt6":
            assert c.width() > 5
            c.click()
        else:
            assert c.frame().size.width > 5
            c.performClick_(None)

    def check_panel(view):
        panel = view.widget
        if d.backend == "qt6":
            from PySide6.QtCore import QPoint
            from PySide6.QtWidgets import QTabWidget

            area = panel
            while not area.isWindow() and not isinstance(area, QTabWidget):
                area = area.parentWidget()
            origin = panel.mapTo(area, QPoint())
            assert origin.x() == 0 and panel.width() == area.width()
            assert origin.y() + panel.height() == area.height()
        elif d.backend == "tk":
            from tkinter.ttk import Notebook

            # The Toplevel and the newly packed tab content negotiate size at idle.
            panel.update_idletasks()
            area = panel
            while area != panel.winfo_toplevel() and not isinstance(area, Notebook):
                area = area.master
            assert panel.winfo_rootx() == area.winfo_rootx()
            assert panel.winfo_width() == area.winfo_width()
            assert panel.winfo_rooty() + panel.winfo_height() == (
                area.winfo_rooty() + area.winfo_height()
            ), (panel.winfo_geometry(), area.winfo_geometry())

    def check_tab_colors():
        palette = d.appearance.get().palette
        if d.backend == "appkit":
            strips = list(host.docking._faces.values())
        elif d.backend == "qt6":
            strips = [pane.tabBar() for pane in host.docking._panes.values()]
        else:
            strips = [pane.notebook for pane in host.docking._panes.values()]
        assert len(strips) == len(d.workbench.presentation.regions)
        for strip in strips:
            appearance = d.appearance.get()
            expected = 13 * appearance.zoom * appearance.font_scale / 10
            if d.backend == "appkit":
                assert strip.superview().font().pointSize() == pytest.approx(max(7, expected))
            elif d.backend == "qt6":
                assert strip.font().pixelSize() == max(7, round(expected))
            else:
                font = view("menu").style.lookup(str(strip.cget("style")) + ".Tab", "font")
                assert int(strip.tk.splitlist(font)[1]) == -max(7, round(expected))
            colors = strip._magic_tabs_colors
            assert colors["selected"] == palette.accent
            assert colors["selected_text"] == palette.on_accent
            assert colors["text"] == palette.text
            assert colors["idle"] == palette.window
            if d.backend == "tk":
                style = view("menu").style
                notebook_style = str(strip.cget("style"))
                assert style.lookup(notebook_style, "background") == palette.canvas
                tab_style = notebook_style + ".Tab"
                assert style.lookup(tab_style, "foreground", ("selected",)) == palette.on_accent
                assert style.lookup(tab_style, "foreground", ()) == palette.text

    def tab_metrics():
        if d.backend == "qt6":
            bar = host.docking._panes["main"].tabBar()
            return bar.font().pixelSize(), bar.tabRect(bar.currentIndex()).height()
        if d.backend == "tk":
            book = host.docking._panes["main"].notebook
            font = view("menu").style.lookup(str(book.cget("style")) + ".Tab", "font")
            # Adjacent pixel sizes can share a line height on some systems.
            # Read the size configured on the tab, as for Qt and AppKit.
            pixels = -int(book.tk.splitlist(font)[1])
            return pixels, book.nametowidget(book.select()).winfo_y()
        strip = host.docking._strips["main"][0]
        return strip.font().pointSize(), strip.frame().size.height

    def check_caption(w):
        palette = d.appearance.get().palette
        dark = palette.scheme == "dark"
        if d.backend == "appkit":
            import AppKit as A
            from pyrolyze_appkit.extensions.desktop import color

            names = [A.NSAppearanceNameAqua, A.NSAppearanceNameDarkAqua]
            assert w.effectiveAppearance().bestMatchFromAppearancesWithNames_(names) == names[dark]
            assert w.titlebarAppearsTransparent()
            assert w.backgroundColor() == color(palette.canvas)
        elif sys.platform == "win32" and sys.getwindowsversion().build >= 22000:
            import ctypes as c

            if d.backend == "qt6":
                from PySide6.QtWidgets import QApplication

                if QApplication.platformName() != "windows":
                    return
                hwnd = int(w.winId())
            else:
                ancestor = c.windll.user32.GetAncestor
                ancestor.restype = c.c_void_p
                hwnd = ancestor(c.c_void_p(w.winfo_id()), 2)
            value = c.c_int()
            assert c.windll.dwmapi.DwmGetWindowAttribute(
                c.c_void_p(hwnd), 20, c.byref(value), c.sizeof(value)
            ) == 0
            assert bool(value.value) == dark

    def check_appearance():
        check_caption(view("menu").window())
        check_tab_colors()
        menu = view("menu").controls["menu"]
        palette = d.appearance.get().palette
        if d.backend == "qt6":
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QPalette
            from PySide6.QtWidgets import QApplication

            assert menu.palette().color(QPalette.ButtonText).name() == palette.on_accent
            if QApplication.platformName() == "cocoa":
                dark = palette.scheme == "dark"
                expected = Qt.ColorScheme.Dark if dark else Qt.ColorScheme.Light
                assert QApplication.styleHints().colorScheme() == expected
        if d.backend == "appkit":
            import AppKit as A
            from pyrolyze_appkit.extensions.desktop import color

            ink = menu.attributedTitle().attribute_atIndex_effectiveRange_(
                A.NSForegroundColorAttributeName, 0, None
            )[0]
            assert ink == color(palette.on_accent)
        if d.backend != "tk":
            return
        for key in ("split", "dark"):
            v = view(key)
            name = v.scroll.cget("style")
            assert v.style.lookup(name, "troughcolor") == palette.canvas
            assert v.style.lookup(name, "background") == palette.tab_colors()["grip"]
            assert v.style.lookup(name, "background", ("active",)) == palette.text
            assert v.style.lookup(name, "background", ("pressed", "active")) == palette.accent
        for key, background in (
            ("menu", palette.accent),
            ("split", palette.panel),
            ("dark", palette.window),
        ):
            v = view(key)
            name = v.controls[key].cget("style")
            # Aqua can ignore a configured background on its native button face.
            assert v.style.layout(name)[0][0] == "PyrolyzeDesktop.fill"
            assert v.style.lookup(name, "background") == background
            ink = palette.on_accent if key == "menu" else palette.text
            assert v.style.lookup(name, "foreground") == ink

    # Startup can consume the entire initial timer interval. Wait for the
    # first native map and both restore ticks before checking actual layout.
    if d.backend == "tk":
        window = view("menu").window()
        for _ in range(15):
            if host.module.window_size(window) and not host.restore_size:
                break
            yield
        assert host.module.window_size(window) and not host.restore_size

    for v in host.views.values():
        print(v.kind, v.width(), list(v.controls), flush=True)
    window = view("menu").window()
    if d.backend == "tk" and sys.platform == "win32":
        # Keep scrollbar, resize and docking targets exposed to winfo_containing.
        window.attributes("-topmost", True)
    check_appearance()
    assert d.window_size == host.module.window_size(window)
    assert d.window_size[0] <= 1080 and d.window_size[1] <= 720
    host.module.resize_window(window, 1160, 790)
    yield
    assert d.window_size == host.module.window_size(window)
    assert d.save()
    assert d.window_placement.get() is not None
    import json

    assert json.loads(d.store.read_text(encoding="utf8"))["window_size"] == list(d.window_size)
    if d.backend == "qt6":
        assert window.windowTitle() == "Gryth · Qt 6"
        # The uncrowded Welcome tab must fit its title between grip and close.
        bar = host.docking._panes["main"].tabBar()
        index = bar.currentIndex()
        assert bar.tabRect(index).width() >= bar.fontMetrics().horizontalAdvance(bar.tabText(index)) + 20 + 25
    elif d.backend == "tk":
        assert window.title() == "Gryth · Tk"
        for key in ("menu", "split"):
            widget = view(key).widget
            assert widget.winfo_ismapped() and widget.winfo_width() == d.sidebar_width
    else:
        assert window.title() == "Gryth · AppKit"
    assert view("gyldan").width() > 150 and view("welcome").width() > 150
    for speed in ("slow", "system", "off", "fast", "medium"):
        click("animations-" + speed)
        yield
        appearance = d.appearance.get()
        assert appearance.animations == speed
        assert view("animations-" + speed).items["animations-" + speed].value
        if d.backend == "qt6":
            actual = host.docking._panes["main"].tabBar().recipe
        elif d.backend == "tk":
            actual = host.docking._panes["main"].strip.owner.recipe
        else:
            from pyrolyze_appkit.motion import presentations
            owner = presentations[id(host.docking._strips["main"][0])]
            actual = owner.layout
        expected = ("off" if host.module.reduced_motion() else "medium") if speed == "system" else speed
        assert view("animations").items["animations"].label == "Animations · " + expected.title()
        assert actual == (None if expected == "off" else appearance.motion.layout)
    import plain_tool

    d.add(lambda keys: plain_tool.plugin(d.backend, keys))
    custom = d.open(ToolLink("test.native.custom")).tab_id
    binding = d.sessions[custom]
    yield
    from threading import Thread, get_ident

    worker = Thread(target=plain_tool.deliver, args=("ready",))
    worker.start()
    worker.join()
    assert not plain_tool.events
    yield
    assert plain_tool.events == [(get_ident(), "ready")]
    assert plain_tool.control is not None
    if d.backend == "qt6":
        assert plain_tool.mounted_tab is binding
    assert not host.captions
    if d.backend == "qt6":
        point = window.geometry().center()
    elif d.backend == "tk":
        point = (window.winfo_rootx() + 340, window.winfo_rooty() + 40)
    else:
        point = window.frame().origin
    def labels():
        if d.backend == "qt6":
            from PySide6.QtWidgets import QTabWidget
            return [pane.tabText(i) for pane in window.findChildren(QTabWidget)
                    for i in range(pane.count())]
        if d.backend == "tk":
            from tkinter.ttk import Notebook
            return [pane.tab(i, "text") for pane in descendants(window, lambda w: w.winfo_children())
                    if isinstance(pane, Notebook) for i in pane.tabs()]
        import AppKit as A
        return [pane.labelForSegment_(i) for pane in descendants(window.contentView(), lambda w: w.subviews())
                if isinstance(pane, A.NSSegmentedControl) for i in range(pane.segmentCount())]

    binding.atoms[d.keys.TITLE].set("Docked title")
    yield
    assert next(t for t in d.workbench.presentation.tabs if t.id == custom).title == "Docked title"
    assert any("Docked title" in str(label) for label in labels()), labels()
    host.tear_out(custom, point)
    yield
    assert not any(v.mount.tab is binding for v in host.views.values())
    caption, = host.captions.values()
    assert caption.floating.tab.id == custom and caption.window() != window
    original = caption.window()
    control = plain_tool.control

    geometry = original.frame if d.backend == "appkit" else original.geometry

    def has_focus(w, field):
        if d.backend == "qt6":
            return w.isActiveWindow() and field.hasFocus()
        if d.backend == "tk":
            return w.focus_get() is field
        editor = field.currentEditor()
        return w.isKeyWindow() and editor is not None and editor == w.firstResponder()

    # The rail and menu use the same Windows actions. Returning to the main
    # window alone doesn't change the logical active tab.
    bounds = geometry()
    for attempt in range(2):
        # Tk treats a transient window as part of its owner and forbids
        # iconifying it independently.
        if attempt and d.backend != "tk":
            if d.backend == "qt6":
                original.showMinimized()
                minimized = original.isMinimized
            else:
                original.miniaturize_(None)
                minimized = original.isMiniaturized
            yield
            yield
            assert minimized()
        if d.backend == "qt6":
            window.activateWindow()
        elif d.backend == "tk":
            window.focus_force()
        else:
            window.makeKeyAndOrderFront_(None)
        view("menu").focus()
        yield
        assert not has_focus(original, control)
        click(f"window-{custom}")
        yield
        if attempt and d.backend != "tk":
            yield
            assert not minimized()
        assert list(host.captions.values()) == [caption]
        assert caption.window() == original and geometry() == bounds
        assert plain_tool.control is control and d.sessions[custom] is binding
        assert has_focus(original, control)
    binding.atoms[d.keys.TITLE].set("Floating title")
    yield
    assert caption.window() == original and list(host.captions.values()) == [caption]
    actual = original.windowTitle() if d.backend == "qt6" else original.title()
    assert actual == "Floating title", actual
    assert "Floating title" in caption.header_text
    assert host.pending_drop is None
    if d.backend == "qt6":
        assert plain_tool.control.window() == caption.window()
    elif d.backend == "tk":
        assert plain_tool.control.winfo_toplevel() == caption.window()
    else:
        assert plain_tool.control.window() == caption.window()
    assert binding.context is d.sessions[custom].context
    d.update_appearance(zoom=1.15)
    yield
    assert list(host.captions.values()) == [caption]
    d.update_appearance(zoom=1.0)
    yield
    yield from drag_back(caption, True)
    yield
    assert list(host.captions.values()) == [caption]
    yield from drag_back(caption, False)
    yield
    assert not host.captions and not d.workbench.presentation.floating
    if d.backend == "tk" and sys.platform == "darwin":
        # Closing the floating window can leave macOS without a key window.
        # Tk's invoke() skips the window activation of a real rail click.
        window.focus_force()
        view("menu").focus()
        yield
        assert not has_focus(window, plain_tool.control)
    click(f"window-{custom}")
    yield
    assert has_focus(window, plain_tool.control)
    assert d.sessions[custom] is binding and not binding.released
    assert any("Floating title" in str(label) for label in labels()), labels()
    d.close(custom)
    yield
    yield from close_gestures(d, window)
    yield from resize_sidebar(d, view("split"))
    check_panel(view("gyldan"))
    check_panel(view("welcome"))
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
    check_panel(view("welcome"))
    child, = host.captions.values()
    assert view("welcome").float_header is None
    check_caption(child.window())
    if sys.platform == "win32":
        handle = child.float_header
        floating_window = child.window()
        if d.backend == "tk" and sys.getwindowsversion().build >= 14393:
            import ctypes as c

            assert child.unified and "Drag to dock" in handle.cget("text")
            assert not floating_window.overrideredirect()
            for state in ("normal", "zoomed", "normal"):
                floating_window.state(state)
                yield
                assert handle.winfo_viewable()
                assert handle.winfo_rooty() + handle.winfo_height() <= floating_window.winfo_rooty()
                assert view("welcome").body.winfo_y() == 0
                user = c.windll.user32
                user.GetAncestor.restype = user.GetWindow.restype = c.c_void_p
                popup = user.GetAncestor(c.c_void_p(handle.winfo_id()), 2)
                owner = user.GetAncestor(c.c_void_p(floating_window.winfo_id()), 2)
                assert user.GetWindow(c.c_void_p(popup), 4) == owner
        elif d.backend == "qt6":
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QApplication

            if QApplication.platformName() == "windows" and hasattr(Qt, "ExpandedClientAreaHint"):
                assert child.unified and "Drag to dock" in handle.text()
                assert floating_window.windowFlags() & Qt.ExpandedClientAreaHint
                assert not window.windowFlags() & Qt.ExpandedClientAreaHint
                for show in (floating_window.showMaximized, floating_window.showNormal):
                    show()
                    yield
                    assert handle.isVisible()
                    assert handle.geometry().right() < floating_window.width() - 140
                    assert handle.geometry().bottom() < child.widget.height()
    for theme in ("dark", "light"):
        click(theme)
        yield
        check_caption(window)
        check_caption(child.window())
    if sys.platform == "darwin":
        if d.backend == "appkit":
            import AppKit as A

            full = A.NSWindowStyleMaskFullSizeContentView
            assert child.window().styleMask() & full
            assert not window.styleMask() & full
            assert child.float_header.frame().origin.x > 80
        elif d.backend == "tk":
            if int(window.tk.call("info", "patchlevel").split(".")[0]) >= 9:
                for w, expanded in ((window, False), (child.window(), True)):
                    flags = w.tk.call("wm", "attributes", w, "-stylemask")
                    assert ("fullsizecontentview" in flags) == expanded
                assert child.float_header.winfo_x() > 80
        else:
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QApplication

            if QApplication.platformName() == "cocoa" and hasattr(Qt, "ExpandedClientAreaHint"):
                assert child.window().windowFlags() & Qt.ExpandedClientAreaHint
                assert not window.windowFlags() & Qt.ExpandedClientAreaHint
                assert child.float_header.x() > 80
    floating = d.workbench.presentation.floating
    yield from drag_back(child, True)
    yield
    assert d.workbench.presentation.floating == floating
    yield from drag_back(child, False)
    yield
    assert not d.workbench.presentation.floating
    assert not host.captions
    assert view("welcome").mount.tab is welcome and not view("welcome").is_child()
    check_panel(view("welcome"))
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
    click("gyldan")
    yield
    check_appearance()
    active = d.workbench.presentation.active
    initial = tab_metrics()
    def track(key):
        row = view(key).controls[key]
        return row.track if d.backend != "appkit" else row

    def shift(control, delta):
        if d.backend == "qt6":
            control.setValue(control.value() + delta)
        elif d.backend == "tk":
            control.set(control.get() + delta)
        else:
            control.setIntegerValue_(control.integerValue() + delta)
            control.sendAction_to_(control.action(), control.target())

    def ticks(control):
        if d.backend == "qt6":
            return control.value(), control.maximum(), control.isEnabled()
        if d.backend == "tk":
            return control.get(), float(control.cget("to")), str(control.cget("state")) == "normal"
        return control.integerValue(), control.maxValue(), control.isEnabled()

    zoom = track("zoom-slider")
    font = track("font_scale-slider")
    shift(zoom, 1)
    yield
    larger = tab_metrics()
    assert larger[0] > initial[0] and larger[1] >= initial[1], (initial, larger)
    shift(font, -1)
    yield
    smaller = tab_metrics()
    assert smaller[0] < larger[0] and smaller[1] <= larger[1], (larger, smaller)
    assert d.workbench.presentation.active == active
    click("themed")
    yield
    a = d.appearance.get()
    assert (a.theme, a.zoom, a.font_scale, a.themed) == ("gyldan", 1.05, 9.5, False)
    settings = view("solar").mount.tab
    change = settings.read(d.keys.SET_APPEARANCE)
    change(zoom=1.5, font_scale=15, theme="dark")
    yield
    check_appearance()
    assert tab_metrics()[1] > larger[1]
    if d.backend == "tk":
        surface = view("zoom-slider")
        bar = surface.scroll
        assert bar.winfo_ismapped()
        surface.body.yview_moveto(0)
        yield
        x, y = bar.winfo_width() // 2, bar.winfo_height() - 5
        assert bar.identify(x, y).endswith("downarrow")
        bar.event_generate("<ButtonPress-1>", x=x, y=y)
        bar.event_generate("<ButtonRelease-1>", x=x, y=y)
        yield
        assert surface.body.yview()[0] > 0
        surface.body.yview_moveto(0)
    assert ticks(zoom) == (16, 16, True)
    assert ticks(font) == (20, 20, True)
    assert view("zoom-value").items["zoom-value"].label == "150%"
    d.mode.set(True)
    yield
    assert not ticks(zoom)[2] and not ticks(font)[2]
    assert not view("animations-slow").items["animations-slow"].enabled
    assert not view("light").items["light"].enabled and not change(theme="light")
    d.mode.set(False)
    change(zoom=0.7, font_scale=5)
    yield
    assert ticks(zoom)[0] == ticks(font)[0] == 0
    assert view("font_scale-value").items["font_scale-value"].label == "5"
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
    d.update_appearance(animations="slow")
    yield
    rail = view("collapse").widget
    if d.backend == "tk":
        rail_width = rail.winfo_width
    elif d.backend == "qt6":
        rail_width = rail.width
    else:
        def rail_width():
            return rail.bounds().size.width

    click("collapse")
    yield
    assert d.collapsed
    assert 82 < rail_width() < d.sidebar_width
    d.update_appearance(animations="off")
    yield
    assert rail_width() == 82
    click("collapse")
    yield
    assert rail_width() == d.sidebar_width
    d.update_appearance(animations="medium")
    click("back")
    yield
    assert not d.debug
    yield from resize_sidebar(d, next(v for v in host.views.values() if v.kind == "rail"))
    d.settings()
    yield
    secondary = d.open(ToolLink("settings"), region="main").tab_id
    yield
    host.toggle_float()
    yield
    assert d.workbench.presentation.floating[0].tab.id == secondary
    copies = [v for v in host.views.values() if "solar" in v.items]
    assert len(copies) >= 2
    floating = next(v for v in copies if v.mount.tab.id == secondary)
    floating.invoke("animations-fast")
    yield
    assert all(v.items["animations-fast"].value for v in copies)
    assert host._rail_recipe().duration_ms == 120
    floating.invoke("solar")
    yield
    assert all(v.items["solar"].value for v in copies)
    host.toggle_float()
    yield
    assert not host.captions and d.workbench.presentation.active == secondary
    d.close(secondary)
    yield
    assert secondary not in d.sessions and outline.read(d.keys.SELECTION) == "Sources"
    d.reveal(outline.id)
    yield
    assert view("inspect").mount.tab is outline
    d.workbench.split(outline.id, region="main", edge="right")
    yield
    assert view("inspect").mount.tab is outline
    # Newly mounted strips must inherit Solarized without another theme change.
    check_tab_colors()
    d.settings()
    yield
    click("reset")
    yield
    assert len(d.sessions) == 3 and d.appearance.get().theme == "light"
    check_appearance()
    assert view("welcome").mount.tab is not welcome
    settings = view("gyldan").mount.tab
    layout = d.workbench.snapshot.docking_layout
    d.workbench.split(settings.id, region="main", edge="below")
    yield
    assert len(d.workbench.presentation.regions) == 3
    if d.backend == "appkit":
        from pyrolyze_appkit.motion import frame

        def bounds():
            return {name: frame(pane.frame()) for name, pane in host.docking._panes.items()}

        stacked = bounds()
        assert len({rect[1] for rect in stacked.values()}) == 2
        for speed in ("slow", "off", "fast", "medium"):
            click("animations-" + speed)
            yield
            assert bounds() == stacked
            assert not host.docking._root.arrangedSubviews()
    d.workbench.move(settings.id, region="side")
    yield
    assert d.workbench.presentation.docking_layout == layout
    yield  # Allow the 280 ms layout transition to finish before checking bounds.
    check_panel(view("welcome"))
    # Move both tools alongside Settings, then repopulate the exposed pane.
    main = next(r for r in d.workbench.snapshot.regions if r.id == "main")
    for tab in main.tabs:
        d.workbench.move(tab.id, region="side")
    yield

    def painted():
        return {
            region
            for layer, region in host.backdrop.layers.values()
            if layer.last_box is not None
        }

    assert painted() == {None, "main"}
    d.update_appearance(themed=False)
    yield
    assert not painted()
    d.update_appearance(themed=True)
    yield
    assert painted() == {None, "main"}
    d.workbench.move(main.tabs[0].id, region="main")
    yield
    assert painted() == {None}
    assert not d.errors, d.errors


def native(backend):
    from tempfile import TemporaryDirectory

    with TemporaryDirectory() as temp:
        launch(backend, Path(temp) / "desk.json")


def launch(backend, path):
    from desk_fixture import example

    d = example(backend, store=path)
    d.window_size = (1080, 720)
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
                d.stop()
            except Exception:
                import traceback

                traceback.print_exc()
                done = True
                d.stop()

    d.host.tick = tick
    try:
        d.host.module.run(root, d.host, 28)
    finally:
        d.host.close()
        root.close()
        asyncio.run(d.shutdown())


if __name__ == "__main__":
    native(sys.argv[1])
