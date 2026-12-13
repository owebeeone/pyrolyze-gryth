# fmt: off
#@pyrolyze
# fmt: on
from io import BytesIO
from time import monotonic

import AppKit as A
import Quartz  # noqa: F401 - registers CGColorRef conversions for CALayer
from pyrolyze.api import (
    advertise_mount,
    keyed,
    mount,
    mount_key,
    pyrolyze,
    slotted,
    use_effect,
    use_memo,
)
from pyrolyze.magic_tabs import FloatingOutlet
from pyrolyze.motion import Motion
from pyrolyze.windows import Window, child_windows
from pyrolyze_appkit.extensions._tab_docking import AppKitDocking
from pyrolyze_appkit.extensions.magic_tabs import FloatingTab, _host_boundary, _Pane
from pyrolyze_appkit.generated_library import AppKitUiLibrary as AK
from pyrolyze_appkit.native_host import mount_root as mount_root

from .appearance import THEMES, crop, swatch
from .shell import BaseSurface, Mount


def column(v):
    v.setAlignment_(A.NSLayoutAttributeLeading)
    v.setHuggingPriority_forOrientation_(490, 0)
    v.setContentHuggingPriority_forOrientation_(1, 0)
    v.setDistribution_(A.NSStackViewDistributionFill)


def row(v):
    v.setAlignment_(A.NSLayoutAttributeTop)
    v.setHuggingPriority_forOrientation_(490, 1)
    v.setContentHuggingPriority_forOrientation_(1, 0)
    v.setDistribution_(A.NSStackViewDistributionFill)


@pyrolyze
def panel(tab, build):
    owner = use_memo(
        lambda: Mount(tab.desk.host, "page", tab, build), deps=(tab, build)
    )
    AK.view(on_mount=owner.attach, on_unmount=owner.detach)


class Docking(AppKitDocking):
    def _handle(self, event):
        if (
            event.type() == A.NSEventTypeLeftMouseUp
            and self._press
            and self._dragging
            and self._root
        ):
            drag, strip, _, token = self._press
            win = self._root.window()
            if win and event.window() is win and strip.window() is win:
                point = win.convertPointToScreen_(event.locationInWindow())
                if not A.NSPointInRect(point, win.frame()):
                    self.cancel()
                    if (
                        token is AppKitDocking._latest_press
                        and drag.arrangement is self.workbench.presentation
                    ):
                        self.workbench.desktop.host.tear_out(drag.tab_id, point)
                    return True
        return super()._handle(event)


@pyrolyze
def DockedTabs(board, state):
    boundary = slotted(_host_boundary)
    docking = use_memo(lambda: Docking(board, boundary), deps=(board, boundary))
    use_effect(lambda: docking.project(state), deps=(docking, state))
    with AK.row(
        spacing=8, motion=Motion.OFF, on_mount=docking.mount, on_unmount=docking.unmount
    ):
        for region in keyed(state.regions, key=lambda r: r.id):
            with mount(AK.mounts.views()):
                with _Pane(board, region, boundary, docking):
                    for tab in keyed(region.tabs, key=lambda t: t.id):
                        advertise_mount(
                            tab.mount_name,
                            target=mount_key(tab.mount_name),
                            expose=True,
                        )


@pyrolyze
def surface(board, state):
    host = board.desktop.host
    with Window(
        "Gryth",
        width=1160,
        height=790,
        center=True,
        on_close_requested=board.desktop.stop,
    ):
        with AK.row(spacing=6, on_mount=row):
            with AK.column(spacing=6, on_mount=column):
                AK.view(on_mount=host.bar.attach, on_unmount=host.bar.detach)
                with mount(AK.mounts.views(stretch=1)):
                    AK.view(
                        on_mount=host.sidebar.attach, on_unmount=host.sidebar.detach
                    )
            with mount(AK.mounts.views(stretch=1)):
                with DockedTabs(board, state):
                    for region in keyed(state.regions, key=lambda r: r.id):
                        for tab in keyed(region.tabs, key=lambda t: t.id):
                            advertise_mount(
                                tab.mount_name,
                                target=mount_key(tab.mount_name),
                                expose=True,
                            )
        with mount(child_windows):
            FloatingOutlet(board)
            for child in keyed(state.floating, key=lambda f: f):
                with FloatingTab(board, child):
                    advertise_mount(
                        child.tab.mount_name,
                        target=mount_key(child.tab.mount_name),
                        expose=True,
                    )


def color(s):
    return A.NSColor.colorWithSRGBRed_green_blue_alpha_(
        *(int(s[i : i + 2], 16) / 255 for i in (1, 3, 5)), 1
    )


def image(im):
    data = BytesIO()
    im.save(data, format="PNG")
    return A.NSImage.alloc().initWithData_(
        A.NSData.dataWithBytes_length_(data.getvalue(), data.tell())
    )


class GrythBody(A.NSView):
    def isFlipped(self):
        return True


class GrythGrip(A.NSView):
    def mouseDown_(self, event):
        self.delta = event.locationInWindow().x - self.shell.desk.sidebar_width

    def mouseDragged_(self, event):
        self.shell.resize(event.locationInWindow().x - self.delta)

    def acceptsFirstResponder(self):
        return True

    def keyDown_(self, event):
        if event.keyCode() in (123, 124):
            self.shell.resize(
                self.shell.desk.sidebar_width + (10 if event.keyCode() == 124 else -10)
            )


class GrythAction(A.NSObject):
    def fire_(self, sender):
        self.surface.invoke(self.key)

    def controlTextDidChange_(self, n):
        self.surface.invoke(self.key, str(n.object().stringValue()))

    def pick_(self, sender):
        i = self.choices[sender.tag()]
        self.surface.shell.desk.safe("menu", i.id, i.action)


class Surface(BaseSurface):
    def __init__(self, w, m):
        super().__init__(w, m)
        self.targets = {}
        self.scroll = s = A.NSScrollView.alloc().initWithFrame_(w.bounds())
        s.setAutoresizingMask_(A.NSViewWidthSizable | A.NSViewHeightSizable)
        s.setHasVerticalScroller_(self.kind != "bar")
        s.setAutohidesScrollers_(True)
        self.body = GrythBody.alloc().initWithFrame_(w.bounds())
        s.setDocumentView_(self.body)
        w.addSubview_(s)
        if self.kind == "bar":
            self.fixed = w.heightAnchor().constraintEqualToConstant_(78)
            self.wall = A.NSImageView.alloc().init()
            self.wall.setImageScaling_(A.NSImageScaleAxesIndependently)
            self.body.addSubview_(self.wall)
        elif self.kind == "rail":
            self.fixed = w.widthAnchor().constraintEqualToConstant_(
                self.shell.menu_width()
            )
            self.handle = GrythGrip.alloc().init()
            self.handle.shell = self.shell
            self.handle.setWantsLayer_(True)
            w.addSubview_(self.handle)
        if self.kind != "page":
            self.fixed.setActive_(True)

    def window(self):
        return self.widget.window()

    def place_float(self, point):
        w = self.window()
        w.setContentSize_((640, 480))
        w.setFrameTopLeftPoint_((point.x - 320, point.y + 12))
        w.makeKeyAndOrderFront_(None)

    def viewport_height(self):
        return self.widget.bounds().size.height

    def width(self):
        return round(self.widget.bounds().size.width) - 15

    def begin(self, width):
        w = self.widget
        self.scroll.setBackgroundColor_(color(self.bg))
        win = w.window()
        if win:
            win.setAppearance_(
                A.NSAppearance.appearanceNamed_(
                    A.NSAppearanceNameDarkAqua
                    if self.t.scheme == "dark"
                    else A.NSAppearanceNameAqua
                )
            )
            win.setBackgroundColor_(color(self.t.canvas))
        if self.kind == "bar":
            h = round(64 * self.a.zoom)
            self.fixed.setConstant_(h)
            im = self.shell.wallpaper()
            self.wall.setFrame_(((0, 0), (max(width + 15, 1), h)))
            self.wall.setImage_(
                image(crop(im, width + 15, h)) if im and width > 0 else None
            )
        if self.kind == "rail":
            self.fixed.setConstant_(self.shell.menu_width())
            self.handle.setFrame_(((width - 6, 0), (6, w.bounds().size.height)))
            self.handle.layer().setBackgroundColor_(color(self.t.accent).CGColor())
            self.handle.setHidden_(width < 100)

    def put(self, item, box, size):
        key = item.id
        x, y, w, h = box
        if key not in self.controls:
            action = GrythAction.alloc().init()
            self.targets[key] = action
            action.surface = self
            action.key = key
            if item.kind == "input":
                c = A.NSTextField.alloc().init()
                c.setDelegate_(action)
            elif item.kind in ("hint", "label", "heading", "number"):
                c = A.NSTextField.wrappingLabelWithString_("")
                if item.kind == "number":
                    c.setAlignment_(A.NSTextAlignmentRight)
            else:
                c = A.NSButton.buttonWithTitle_target_action_("", action, "fire:")
                c.setBordered_(False)
                c.setWantsLayer_(True)
                c.layer().setCornerRadius_(6)
                if item.kind in ("check", "choice", "card"):
                    c.setButtonType_(A.NSButtonTypePushOnPushOff)
            self.body.addSubview_(c)
            self.controls[key] = c
        c = self.controls[key]
        c.setFrame_(((x, y), (w, h)))
        c.setEnabled_(item.enabled)
        c.setAccessibilityLabel_(self.accessible(item))
        c.setFont_(
            A.NSFont.boldSystemFontOfSize_(size)
            if item.kind == "heading"
            else A.NSFont.systemFontOfSize_(size)
        )
        t = self.t
        if isinstance(c, A.NSButton):
            selected = item.kind in ("check", "choice", "card") and bool(item.value)
            c.setState_(int(selected))
            c.setTitle_(("✓ " if selected else "") + item.label)
            c.layer().setBorderWidth_(2 if selected else 1)
            c.layer().setBorderColor_(
                color(t.accent if selected else t.panel).CGColor()
            )
            c.layer().setBackgroundColor_(
                color(t.accent if item.kind == "primary" else self.bg).CGColor()
            )
            c.setContentTintColor_(color(t.text))
            if item.kind == "card":
                c.setImage_(image(swatch(THEMES[key], self.a.zoom)))
                c.setImagePosition_(A.NSImageLeft)
                c.setAlignment_(A.NSTextAlignmentLeft)
        else:
            c.setTextColor_(color(t.text))
            if item.kind == "input":
                c.setPlaceholderString_(item.label)
                if c.stringValue() != item.value:
                    c.setStringValue_(item.value)
            else:
                c.setStringValue_(item.label)

    def end(self, height):
        self.body.setFrameSize_((max(1, self.width() + 15), height))

    def remove(self, c):
        c.removeFromSuperview()
        for key in tuple(self.targets):
            if key not in self.items:
                self.targets.pop(key)

    def close(self):
        self.targets.clear()
        self.scroll.removeFromSuperview()
        if self.kind != "page":
            self.fixed.setActive_(False)
        if self.kind == "rail":
            self.handle.removeFromSuperview()

    def focus_control(self, key):
        self.window().makeFirstResponder_(self.controls[key])

    def focus(self):
        self.widget.window().makeFirstResponder_(self.controls["menu"])

    def menu(self, items):
        menu = A.NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        action = GrythAction.alloc().init()
        action.surface = self
        action.choices = items
        for i, item in enumerate(items):
            entry = menu.addItemWithTitle_action_keyEquivalent_(item.label, "pick:", "")
            entry.setTarget_(action)
            entry.setTag_(i)
            entry.setEnabled_(item.enabled and bool(item.action))
        menu.popUpMenuPositioningItem_atLocation_inView_(
            None, (0, 0), self.controls["menu"]
        )


def run(root, d, seconds):
    app = A.NSApplication.sharedApplication()
    app.setActivationPolicy_(A.NSApplicationActivationPolicyRegular)

    def stop():
        app.stop_(None)
        app.postEvent_atStart_(
            A.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
                A.NSEventTypeApplicationDefined, (0, 0), 0, 0, 0, None, 0, 0, 0
            ),
            True,
        )

    d.quit = stop
    root.show()
    app.activateIgnoringOtherApps_(True)
    start = monotonic()

    def tick(timer):
        if seconds and monotonic() - start > seconds:
            stop()
        else:
            d.host.tick()

    def shortcut(e):
        if e.modifierFlags() & A.NSEventModifierFlagCommand:
            chord = (
                "Mod+"
                + ("Shift+" if e.modifierFlags() & A.NSEventModifierFlagShift else "")
                + (e.charactersIgnoringModifiers() or "")
            )
            if (
                e.window()
                and not isinstance(e.window().firstResponder(), A.NSTextView)
                and d.host.shortcut(chord)
            ):
                return None
        return e

    monitor = A.NSEvent.addLocalMonitorForEventsMatchingMask_handler_(
        A.NSEventMaskKeyDown, shortcut
    )
    timer = A.NSTimer.scheduledTimerWithTimeInterval_repeats_block_(0.032, True, tick)
    try:
        app.run()
    finally:
        timer.invalidate()
        A.NSEvent.removeMonitor_(monitor)
