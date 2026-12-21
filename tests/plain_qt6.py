# fmt: off
#@pyrolyze
# fmt: on
from pyrolyze.api import pyrolyze
from pyrolyze_qt6.generated_library import PySide6UiLibrary as UI
from plain_tool import mounted


@pyrolyze
def native(tab):
    UI.CQLineEdit(on_mount=mounted)
