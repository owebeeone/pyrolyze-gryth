# fmt: off
#@pyrolyze
# fmt: on
from pyrolyze.api import pyrolyze
from pyrolyze_tk.generated_library import TkinterUiLibrary as UI
from plain_tool import mounted


@pyrolyze
def native(tab):
    UI.CTtkEntry(on_mount=mounted)
