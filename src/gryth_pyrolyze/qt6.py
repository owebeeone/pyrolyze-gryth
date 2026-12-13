# fmt: off
#@pyrolyze
# fmt: on
from PIL.ImageQt import ImageQt
from pyrolyze.api import (
    advertise_mount,
    keyed,
    mount,
    mount_key,
    pyrolyze,
    use_effect,
    use_memo,
)
from pyrolyze.magic_tabs import FloatingOutlet
from pyrolyze.windows import Window, child_windows
from pyrolyze_qt6.extensions._tab_drag import TabDrag
from pyrolyze_qt6.extensions.magic_tabs import FloatingTab, _Pane
from pyrolyze_qt6.generated_library import PySide6UiLibrary as Q
from pyrolyze_qt6.native_host import mount_root as mount_root
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QWidget,
)

from .appearance import THEMES, crop
from .shell import BaseSurface, Mount


@pyrolyze
def panel(tab, build):
    owner = use_memo(
        lambda: Mount(tab.desk.host, "page", tab, build), deps=(tab, build)
    )
    Q.CQWidget(on_mount=owner.attach, on_unmount=owner.detach)


class Docking(TabDrag):
    """Extend the adapter's own press so escape and translated hit tests agree."""

    def _track(self, event):
        press = self._press
        if (
            press
            and self._dragging
            and event.type() == QEvent.MouseButtonRelease
            and event.button() == Qt.LeftButton
            and self.workbench.presentation is press.drag.arrangement
            and not press.pane.window()
            .frameGeometry()
            .contains(event.globalPosition().toPoint())
        ):
            self._cancel()
            self.workbench.desktop.host.tear_out(
                press.drag.tab_id, event.globalPosition().toPoint()
            )
            return True
        return super()._track(event)


@pyrolyze
def DockedTabs(board, state):
    drag = use_memo(lambda: Docking(board), deps=(board,))
    use_effect(lambda: drag.arrangement_changed(state), deps=(drag, state))
    with Q.CQWidget(on_mount=drag.mount, on_unmount=drag.unmount):
        with Q.CQHBoxLayout(on_mount=drag.mount_layout):
            for region in keyed(state.regions, key=lambda r: r.id):
                with _Pane(board, region, drag):
                    for tab in keyed(region.tabs, key=lambda t: t.id):
                        advertise_mount(
                            tab.mount_name,
                            target=mount_key(tab.mount_name),
                            expose=True,
                        )


@pyrolyze
def surface(board, state):
    host = board.desktop.host
    with Window("Gryth", width=1160, height=790, center=True, min_width=600):
        with Q.CQWidget():
            with Q.CQHBoxLayout():
                with Q.CQVBoxLayout():
                    Q.CQWidget(on_mount=host.bar.attach, on_unmount=host.bar.detach)
                    Q.CQWidget(
                        on_mount=host.sidebar.attach, on_unmount=host.sidebar.detach
                    )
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


class Handle(QPushButton):
    def mousePressEvent(self, event):
        self.origin = event.globalPosition().x(), self.desk.sidebar_width

    def mouseMoveEvent(self, event):
        if event.buttons() and hasattr(self, "origin"):
            self.shell.resize(
                self.origin[1] + event.globalPosition().x() - self.origin[0]
            )

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Left, Qt.Key_Right):
            self.shell.resize(
                self.desk.sidebar_width + (10 if event.key() == Qt.Key_Right else -10)
            )
        else:
            super().keyPressEvent(event)


class Surface(BaseSurface):
    def __init__(self, w, m):
        super().__init__(w, m)
        self.back = QLabel(w)
        self.scroll = QScrollArea(w)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.scroll.setWidget(self.body)
        self.scroll.show()
        if self.kind == "rail":
            self.handle = Handle(w)
            self.handle.desk = self.shell.desk
            self.handle.shell = self.shell
            self.handle.setCursor(Qt.SplitHCursor)
            self.handle.setAccessibleName("Resize sidebar")

    def window(self):
        return self.widget.window()

    def place_float(self, point):
        from PySide6.QtCore import QPoint

        w = self.widget.window()
        w.resize(640, 480)
        bounds = w.screen().availableGeometry()
        screen = QApplication.screenAt(point)
        if screen:
            bounds = screen.availableGeometry()
        w.move(
            QPoint(
                max(bounds.left(), min(point.x() - 320, bounds.right() - 640)),
                max(bounds.top(), min(point.y() - 12, bounds.bottom() - 100)),
            )
        )
        w.raise_()

    def viewport_height(self):
        return self.widget.height()

    def width(self):
        return self.widget.width() - 16

    def begin(self, width):
        w = self.widget
        if self.kind == "bar":
            w.setFixedWidth(self.shell.menu_width())
            w.setFixedHeight(round(64 * self.a.zoom))
            self.back.setGeometry(w.rect())
            image = self.shell.wallpaper()
            if image and w.width():
                self.back.setPixmap(
                    QPixmap.fromImage(ImageQt(crop(image, w.width(), w.height())))
                )
            else:
                self.back.clear()
            self.back.show()
            w.window().setStyleSheet(
                f"QWidget {{color:{self.t.text}; background:{self.t.canvas};}} QTabWidget::pane {{background:{self.t.window};}}"
            )
        if self.kind == "rail":
            w.setFixedWidth(width)
            self.handle.setGeometry(width - 7, 0, 7, w.height())
            self.handle.setStyleSheet(f"background:{self.t.accent};border:none")
            self.handle.setVisible(width > 100)
        self.scroll.setGeometry(
            0, 0, w.width() - (7 if self.kind == "rail" else 0), w.height()
        )
        self.scroll.setStyleSheet(
            "QScrollArea, QWidget {background: "
            + ("transparent" if self.kind == "bar" else self.bg)
            + ";}"
        )
        self.scroll.viewport().setAutoFillBackground(False)
        self.body.setAutoFillBackground(False)

    def put(self, item, box, size):
        key = item.id
        t = self.t
        if key not in self.controls:
            if item.kind in ("label", "hint", "heading", "number"):
                control = QLabel(self.body)
                control.setTextFormat(Qt.PlainText)
                control.setWordWrap(item.kind == "hint")
            elif item.kind == "input":
                control = QLineEdit(self.body)
                control.textEdited.connect(lambda text: self.invoke(key, text))
            else:
                control = (QCheckBox if item.kind == "check" else QPushButton)(
                    self.body
                )
                control.clicked.connect(lambda checked=False: self.invoke(key))
                if isinstance(control, QPushButton):
                    from PySide6.QtGui import QShortcut

                    accept = QShortcut(Qt.Key_Return, control)
                    accept.setContext(Qt.WidgetShortcut)
                    accept.activated.connect(control.click)
                control.setCursor(Qt.PointingHandCursor)
                if item.kind in ("choice", "card"):
                    control.setCheckable(True)
            self.controls[key] = control
            control.setObjectName("gryth." + key)
            control.show()
        c = self.controls[key]
        c.setGeometry(*box)
        c.setEnabled(item.enabled)
        c.setAccessibleName(self.accessible(item))
        bg = self.bg
        border = "transparent"
        ink = t.text
        if isinstance(c, QLineEdit):
            c.setPlaceholderText(item.label)
            if c.text() != item.value:
                c.setText(item.value)
            border = t.panel
        else:
            c.setText(item.label)
        if isinstance(c, QLabel):
            if item.kind == "number":
                c.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        elif not isinstance(c, QLineEdit) and c.isCheckable():
            c.setChecked(bool(item.value))
            border = t.accent if item.value else t.panel
        else:
            border = t.panel if self.kind != "rail" else t.window
        if item.kind == "primary":
            bg = t.accent
            ink = "#111827" if t.scheme == "dark" else "#ffffff"
        if item.kind == "card":
            from PySide6.QtCore import QSize
            from PySide6.QtGui import QColor, QPainter

            sw = THEMES[key]
            pix = QPixmap(104, 68)
            pix.fill(QColor(sw.canvas))
            p = QPainter(pix)
            p.fillRect(12, 12, 56, 40, QColor(sw.window))
            p.setPen(QColor(sw.text))
            p.drawText(12, 12, 56, 40, Qt.AlignCenter, "Aa")
            p.setBrush(QColor(sw.accent))
            p.setPen(Qt.NoPen)
            p.drawEllipse(74, 38, 20, 20)
            p.end()
            c.setIcon(QIcon(pix))
            c.setIconSize(QSize(round(52 * self.a.zoom), round(34 * self.a.zoom)))
        line = 2 if item.kind in ("choice", "card") and item.value else 1
        weight = 650 if item.kind == "heading" else 400
        align = "text-align:left;" if item.kind == "card" else ""
        c.setStyleSheet(
            f"* {{color:{ink};background:{bg};font-size:{size}px;font-weight:{weight};"
            f"border:{line}px solid {border};border-radius:6px;padding:3px;{align}}}"
            f"QPushButton:hover {{border:2px solid {t.accent};}} *:focus {{border:2px dashed {t.text};}}"
            f"QPushButton:pressed {{background:{t.panel};}} *:disabled {{color:#868e99;}}"
        )

    def end(self, height):
        self.body.resize(
            max(1, self.widget.width() - 20),
            height if self.kind != "bar" else self.widget.height(),
        )

    def remove(self, c):
        c.hide()
        c.deleteLater()

    def close(self):
        self.scroll.deleteLater()
        self.back.deleteLater()

    def focus_control(self, key):
        self.controls[key].setFocus()

    def focus(self):
        self.controls["menu"].setFocus()

    def menu(self, items):
        menu = QMenu(self.widget)
        t = self.t
        menu.setStyleSheet(
            f"QMenu {{background:{t.window};color:{t.text};padding:8px}} QMenu::item {{padding:7px 22px}} QMenu::item:selected {{background:{t.accent}}}"
        )
        choices = {}
        for item in items:
            if item.kind == "heading":
                menu.addSection(item.label)
            else:
                a = menu.addAction(item.label)
                a.setEnabled(item.enabled)
                choices[a] = item
        chosen = choices.get(
            menu.exec(
                self.controls["menu"].mapToGlobal(
                    self.controls["menu"].rect().bottomLeft()
                )
            )
        )
        menu.deleteLater()
        if chosen and chosen.action:
            chosen.action()


class Keys(QObject):
    def eventFilter(self, obj, event):
        if (
            event.type() == QEvent.KeyPress
            and not QApplication.activePopupWidget()
            and not QApplication.activeModalWidget()
            and not isinstance(QApplication.focusWidget(), QLineEdit)
        ):
            combo = event.keyCombination()
            from PySide6.QtGui import QKeySequence

            chord = (
                QKeySequence(combo)
                .toString()
                .replace("Ctrl+", "Mod+")
                .replace("Meta+", "Mod+")
            )
            return self.shell.shortcut(chord)
        return False


def run(root, d, seconds):
    app = root.host.app
    timer = QTimer()
    timer.timeout.connect(d.host.tick)
    timer.start(32)
    keys = Keys()
    keys.shell = d.host
    app.installEventFilter(keys)
    if seconds:
        QTimer.singleShot(round(seconds * 1000), app.quit)
    try:
        return root.host.exec()
    finally:
        app.removeEventFilter(keys)
        timer.stop()
