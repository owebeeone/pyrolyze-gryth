"""Window placement in logical desktop coordinates. Qt is optional."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    def __post_init__(self):
        values = self.x, self.y, self.width, self.height
        if (not all(type(v) is int and abs(v) < 2**30 for v in values)
                or min(self.width, self.height) <= 0):
            raise ValueError("invalid desktop rectangle")

    def overlap(self, other: Rect) -> int:
        w = min(self.x + self.width, other.x + other.width) - max(self.x, other.x)
        h = min(self.y + self.height, other.y + other.height) - max(self.y, other.y)
        return max(w, 0) * max(h, 0)


@dataclass(frozen=True)
class Display:
    name: str
    area: Rect
    serial: str = ""


@dataclass(frozen=True)
class WindowPlacement:
    """Outer frame origin and client size, paired with the original work area."""

    bounds: Rect
    display: Display

    @classmethod
    def from_dict(cls, data: object) -> WindowPlacement | None:
        """Decode a dataclasses.asdict record, ignoring malformed optional metadata."""
        try:
            if not isinstance(data, dict):
                return None
            screen = data["display"]
            name, serial = screen["name"], screen.get("serial", "")
            if not isinstance(name, str) or not isinstance(serial, str):
                return None
            return cls(Rect(**data["bounds"]), Display(name, Rect(**screen["area"]), serial))
        except (KeyError, TypeError, ValueError):
            return None

    def resolve(self, displays: Sequence[Display], *, frame: tuple[int, int] = (0, 0)) -> Rect | None:
        """Pass the preferred fallback first. Frame is total extra width and height."""
        if not displays:
            return None
        old = self.display

        def rank(screen: Display):
            return (
                bool(old.serial and old.serial == screen.serial),
                bool(old.name and old.name == screen.name),
                screen.area.overlap(self.bounds),
            )

        area = max(displays, key=rank).area
        b = self.bounds

        def axis(pos, size, start, length, origin, extent, border):
            size = min(size, max(1, extent - border))
            offset = round((pos - start) * extent / length)
            return origin + max(0, min(offset, extent - size - border)), size

        a = old.area
        x, w = axis(b.x, b.width, a.x, a.width, area.x, area.width, frame[0])
        y, h = axis(b.y, b.height, a.y, a.height, area.y, area.height, frame[1])
        return Rect(x, y, w, h)


def _display(screen: Any) -> Display:
    return Display(screen.name(), Rect(*screen.availableGeometry().getRect()), screen.serialNumber())


def capture_qt_window(window: Any) -> WindowPlacement | None:
    """Sample a visible normal top-level window. Keep the last sample otherwise."""
    if (not window.isVisible() or not window.width() or not window.height()
            or window.isMinimized()
            or window.isMaximized() or window.isFullScreen()):
        return None
    screen = window.screen()
    if screen:
        screen = screen.virtualSiblingAt(window.frameGeometry().center()) or screen
    if not screen or screen.availableGeometry().isEmpty():
        return None
    return WindowPlacement(Rect(window.x(), window.y(), window.width(), window.height()),
                           _display(screen))


def restore_qt_window(window: Any, saved: WindowPlacement) -> bool:
    """Restore a shown top-level window. Return False when no display is usable."""
    current = window.screen()
    if not current:
        return False
    # Only sibling screens share this window's desktop coordinate space.
    screens = [current, *(s for s in current.virtualSiblings() if s != current)]
    displays = [_display(s) for s in screens if not s.availableGeometry().isEmpty()]
    if not displays:
        return False

    # Moving across DPI boundaries can change the native decoration margins.
    for _ in range(2):
        outer = window.frameGeometry()
        frame = outer.width() - window.width(), outer.height() - window.height()
        bounds = saved.resolve(displays, frame=frame)
        assert bounds is not None
        window.resize(bounds.width, bounds.height)
        window.move(bounds.x, bounds.y)
        after = window.frameGeometry()
        if frame == (after.width() - window.width(), after.height() - window.height()):
            break
    return True


def _tk_display(window: Any) -> Display:
    return Display(window.winfo_screen(), Rect(
        window.winfo_vrootx(), window.winfo_vrooty(),
        window.winfo_vrootwidth(), window.winfo_vrootheight()))


def _appkit_display(screen: Any) -> Display:
    area = screen.visibleFrame()
    return Display(str(screen.localizedName()), Rect(
        round(area.origin.x), round(area.origin.y),
        round(area.size.width), round(area.size.height)),
        str(screen.deviceDescription()["NSScreenNumber"]))


def capture_window(backend: str, window: Any, size: tuple[int, int]) -> WindowPlacement | None:
    """The provider has already checked that the window is visible and normal."""
    if backend == "tk":
        return WindowPlacement(Rect(window.winfo_x(), window.winfo_y(), *size), _tk_display(window))
    if backend == "appkit" and window.screen() is not None:
        origin = window.frame().origin
        return WindowPlacement(Rect(round(origin.x), round(origin.y), *size),
                               _appkit_display(window.screen()))
    if backend == "qt6":
        return capture_qt_window(window)
    return None


def restore_window(backend: str, window: Any, saved: WindowPlacement, provider: Any) -> bool:
    """Keep toolkit coordinates in their own frame and clamp to today's displays."""
    if backend == "qt6":
        return restore_qt_window(window, saved)
    if backend == "tk":
        bounds = saved.resolve([_tk_display(window)], frame=(24, 90))
        if bounds:
            window.geometry(f"{bounds.width}x{bounds.height}+{bounds.x}+{bounds.y}")
            return True
    if backend == "appkit":
        displays = [_appkit_display(screen) for screen in provider.window_screens()]
        bounds = saved.resolve(displays)
        if bounds:
            window.setFrame_display_(((bounds.x, bounds.y), (bounds.width, bounds.height)), True)
            return True
    return False
