"""Desktop adapter for a persistent menu of declarative checkable actions."""


class CheckMenu:
    """Bind one menu per mounted PyRolyze button, preserving its QAction state."""

    button = None
    menu = None

    def __init__(self, provider):
        self.provider = provider

    def attach(self, button):
        self.button = button

    def detach(self, button):
        if self.button is button:
            if self.menu is not None:
                self.menu.close()
            self.button = None

    def popup(self, theme):

        button = self.button
        if button is None or self.menu is not None:
            return

        if popup := getattr(self.provider, "popup_choices", None):
            return popup(button)
        Qt = self.provider.Qt

        class Choices(self.provider.QMenu):
            def mouseReleaseEvent(self, event):
                action = self.actionAt(event.position().toPoint())
                if action and event.button() == Qt.LeftButton and action.isCheckable():
                    if action.isEnabled():
                        action.trigger()
                    return
                super().mouseReleaseEvent(event)

            def keyPressEvent(self, event):
                action = self.activeAction()
                if action and event.key() == Qt.Key_Space and action.isCheckable():
                    if action.isEnabled() and not event.isAutoRepeat():
                        action.trigger()
                    return
                super().keyPressEvent(event)

        self.menu = menu = Choices(button)
        menu.setObjectName(button.objectName() + ".menu")
        menu.addActions(button.actions())
        menu.setStyleSheet(
            f"QMenu {{background:{theme.window};color:{theme.text};padding:5px;border:1px solid {theme.border};}}"
            "QMenu::item {padding:6px 26px;}"
            f"QMenu::item:selected {{background:{theme.accent};color:{theme.on_accent};}}"
        )

        def hidden():
            self.menu = None
            menu.deleteLater()

        menu.aboutToHide.connect(hidden)
        menu.popup(button.mapToGlobal(button.rect().bottomLeft()))
