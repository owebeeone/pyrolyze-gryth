"""Vertical scrollbar shared by Gryth panels and plugin-owned viewports."""


from functools import cache

from pyrolyze.desktop import load_desktop_backend


@cache
def _provider(backend):
    return load_desktop_backend(backend)


class Scrollbar:
    """Bind a mounted vertical control. Omit on_scroll for native scroll areas."""

    def __init__(self, backend, control, palette, on_scroll=None):
        self.backend, self.control = backend, control
        self.on_scroll = on_scroll
        self.offset = self.visible = self.total = 0
        self._target = None
        self.style(palette)
        if on_scroll is not None:
            if backend == "qt6":
                control.valueChanged.connect(self._move)
            elif backend == "tk":
                control.configure(command=self._tk_action)
            else:
                self._target = _provider(backend).PyrolyzeDesktopAction.alloc().init()
                self._target.surface = self
                self._target.key = "scroll"
                control.setTarget_(self._target)
                control.setAction_("fire:")

    @classmethod
    def panel(cls, backend, area, palette):
        if backend == "qt6":
            area = area.verticalScrollBar()
        elif backend == "appkit":
            area = area.verticalScroller()
        return cls(backend, area, palette)

    def style(self, palette):
        bar = self.control
        dark = palette.scheme == "dark"
        if self.backend == "qt6":
            thumb = "255,255,255" if dark else "0,0,0"
            sheet = (
                "QScrollBar:vertical {background:transparent; width:13px; margin:0; border:none;}"
                "QScrollBar::handle:vertical {margin:2px 3px; min-height:26px; border-radius:3px;"
                f"background:rgba({thumb},100);}}"
                f"QScrollBar::handle:vertical:hover {{background:rgba({thumb},155);}}"
                "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical "
                "{height:0; border:none; background:transparent;}"
                "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical "
                "{background:transparent;}"
            )
            if bar.styleSheet() != sheet:
                bar.setStyleSheet(sheet)
        elif self.backend == "tk":
            _provider("tk").style_scrollbar(bar, palette.tab_colors())
        elif self.backend == "appkit":
            A = _provider("appkit").A

            bar.setKnobStyle_(A.NSScrollerKnobStyleLight if dark else A.NSScrollerKnobStyleDark)
        else:
            raise ValueError(f"Unknown scrollbar backend {self.backend}")

    @property
    def maximum(self):
        return max(0, self.total - self.visible)

    def _move(self, value):
        value = min(self.maximum, max(0, round(value)))
        if value != self.offset:
            self.on_scroll(value)

    def invoke(self, key):
        """Receive a native desktop action from an AppKit scroller."""
        A = _provider("appkit").A
        steps = {
            A.NSScrollerDecrementLine: -1,
            A.NSScrollerIncrementLine: 1,
            A.NSScrollerDecrementPage: -self.visible,
            A.NSScrollerIncrementPage: self.visible,
        }
        step = steps.get(self.control.hitPart())
        self._move(self.offset + step if step is not None else self.control.doubleValue() * self.maximum)

    def _tk_action(self, op, amount, unit=None):
        if op == "moveto":
            self._move(float(amount) * self.total)
        elif op == "scroll":
            self._move(self.offset + int(amount) * (self.visible if unit == "pages" else 1))

    def update(self, offset, visible, total):
        """Mirror viewport state without sending a scroll request."""
        if self.on_scroll is None:
            raise ValueError("Native scroll areas own their range")
        self.total = max(0, total)
        self.visible = min(self.total, max(0, visible))
        self.offset = min(self.maximum, max(0, offset))
        bar = self.control
        if self.backend == "qt6":
            blocked = bar.blockSignals(True)
            try:
                bar.setRange(0, self.maximum)
                bar.setPageStep(self.visible)
                bar.setValue(self.offset)
            finally:
                bar.blockSignals(blocked)
        elif self.backend == "tk":
            bar.set(self.offset / max(1, self.total),
                    (self.offset + self.visible) / self.total if self.total else 1)
        else:
            bar.setEnabled_(bool(self.maximum))
            bar.setKnobProportion_(self.visible / self.total if self.total else 1)
            bar.setDoubleValue_(self.offset / max(1, self.maximum))

    def close(self):
        if self.on_scroll is None:
            return
        if self.backend == "qt6":
            self.control.valueChanged.disconnect(self._move)
        elif self.backend == "tk":
            self.control.configure(command="")
        else:
            self.control.setTarget_(None)
            self.control.setAction_(None)
            self._target.surface = None
        self.on_scroll = None
