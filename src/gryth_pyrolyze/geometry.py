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
