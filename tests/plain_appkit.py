# fmt: off
#@pyrolyze
# fmt: on
from pyrolyze.api import pyrolyze
from pyrolyze_appkit.generated_library import AppKitUiLibrary as UI
from plain_tool import mounted


@pyrolyze
def native(tab):
    UI.view(on_mount=mounted)
