# fmt: off
#@pyrolyze
# fmt: on
from grip_pyrolyze import use_grip
from gryth_pyrolyze import TAB
from pyrolyze.api import pyrolyze
from pyrolyze_qt6.generated_library import PySide6UiLibrary as UI
import plain_tool


@pyrolyze
def native():
    tab = use_grip(TAB)
    UI.CQLineEdit(on_mount=lambda widget: plain_tool.mounted(widget, tab))
