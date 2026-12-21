"""Gryth Settings RGB field and desktop-provider color dialogs."""
from dataclasses import dataclass
from pkgutil import resolve_name

from pyrolyze.desktop import PanelItem


@dataclass(frozen=True)
class ColorEntry(PanelItem):
    background: str = ""
    foreground: str = ""

    def preview(self, desk, field):
        bg, fg = self.background, self.foreground
        if desk.backend == "qt6":
            # The provider restores the panel's default stylesheet on each layout.
            field.setStyleSheet(field.styleSheet() +
                                f"QLineEdit {{background-color:{bg}; color:{fg};}}")
        elif desk.backend == "tk":
            field.configure(background=bg, foreground=fg, insertbackground=fg,
                            disabledbackground=bg, disabledforeground=fg)
        elif desk.backend == "appkit":
            color = desk.host.module.color
            field.setDrawsBackground_(True)
            field.setBackgroundColor_(color(bg))
            field.setTextColor_(color(fg))
            editor = field.currentEditor()
            if editor is not None:
                editor.setTextColor_(color(fg))
                editor.setBackgroundColor_(color(bg))
                editor.setInsertionPointColor_(color(fg))


def _place_qt(provider, button, dialog):
    center = button.mapToGlobal(button.rect().center())
    screen = provider.QApplication.screenAt(center) or button.screen()
    area = screen.availableGeometry()
    frame = dialog.frameGeometry()
    width, height = frame.width(), frame.height()
    left, top = area.x(), area.y()
    right, bottom = left + area.width(), top + area.height()
    origin = button.mapToGlobal(button.rect().topLeft())
    x, y = origin.x(), origin.y()
    gap = 8
    beside = x + button.width() + gap
    below = y + button.height() + gap
    if beside + width <= right:
        x, y = beside, center.y() - height // 2
    elif x - gap - width >= left:
        x, y = x - gap - width, center.y() - height // 2
    else:
        x = center.x() - width // 2
        y = below if bottom - below >= y - top - gap else y - gap - height
    dialog.move(max(left, min(x, right - width)), max(top, min(y, bottom - height)))


def pick_color(tab, entry, title):
    """Return the confirmed color, or None when cancelled."""
    desk = tab.desk
    provider = desk.host.module
    controls = next(v.controls for v in desk.host.views.values()
                    if v.mount.tab is tab and entry.id in v.controls)
    field = controls[entry.id]
    if desk.backend == "qt6":
        button = controls[entry.id + ":pick"]
        spec = provider.Q.WIDGET_SPECS["QColorDialog"]
        picker = resolve_name(spec.mounted_type_name)
        dialog = picker(entry.background, button.window())
        try:
            # The system color panel remembers a global position across windows.
            dialog.setOption(picker.ColorDialogOption.DontUseNativeDialog)
            dialog.setCurrentColor(entry.background)
            dialog.setWindowTitle(title)
            dialog.adjustSize()
            _place_qt(provider, button, dialog)
            # Include window decorations once the platform has mapped the dialog.
            timer = provider.QTimer(dialog)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda: _place_qt(provider, button, dialog))
            timer.start(0)
            return dialog.selectedColor().name() if dialog.exec() else None
        finally:
            dialog.deleteLater()
    if desk.backend == "tk":
        value = field.tk.call("tk_chooseColor", "-parent", field.winfo_toplevel(),
                              "-initialcolor", entry.background, "-title", title)
        return str(value) if value else None
    if desk.backend == "appkit":
        A = provider.A
        alert = A.NSAlert.alloc().init()
        alert.setMessageText_(title)
        alert.addButtonWithTitle_("Choose")
        alert.addButtonWithTitle_("Cancel")
        well = A.NSColorWell.alloc().initWithFrame_(((0, 0), (180, 34)))
        well.setColor_(provider.color(entry.background))
        alert.setAccessoryView_(well)
        try:
            if alert.runModal() == A.NSAlertFirstButtonReturn:
                rgb = well.color().colorUsingColorSpace_(A.NSColorSpace.sRGBColorSpace())
                if rgb is not None:
                    return "#" + "".join(f"{round(c * 255):02x}" for c in
                                         (rgb.redComponent(), rgb.greenComponent(), rgb.blueComponent()))
        finally:
            well.deactivate()
    return None
