"""Native library test desk, independent of the demo application."""

from gryth import ToolLink
from gryth_pyrolyze import Desktop, Navigation
from gryth_pyrolyze.storage import SessionStore
from gryth_pyrolyze.components import help_plugin, settings_plugin, welcome_plugin

import inspector
import outline


def example(backend, *, snapshot=None, store=None, grok=None):
    def setup(desk):
        desk.debug = True
        desk.document("Field notes")
        desk.dispatch("example.outline.open")
        desk.open(ToolLink("welcome"))
        desk.settings()

    desk = Desktop(grok, backend=backend)
    if store:
        SessionStore(desk, store)
    desk.configure_navigation(Navigation(allow_debug=True))
    desk.workspace.set("Field notes")
    for plugin in (welcome_plugin, settings_plugin, help_plugin, outline.plugin, inspector.plugin):
        desk.add(plugin)
    desk.setup = setup
    if snapshot is not None:
        desk.restore(snapshot)
    elif not desk.load():
        setup(desk)
    return desk
