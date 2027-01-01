# fmt: off
#@pyrolyze
# fmt: on
"""A selection atom and a derived preview in each Notes tab."""

from grip_core import create_atom_value_tap, create_function_tap
from grip_pyrolyze import use_grip
from pyrolyze.api import pyrolyze

from gryth import Plugin, Tool
from gryth_pyrolyze.binding import TAB
from gryth_pyrolyze.components import Panel, all_views
from gryth_pyrolyze.shell import Item

NOTES = {
    "Ideas": "Choose one small workflow to build.",
    "Next steps": "Replace these notes with your own data.",
}


def seeds(seed):
    keys = seed.keys
    selected = create_atom_value_tap(keys.SELECTION, initial="Ideas")
    preview = keys.key("starter.notes.preview")

    def compute(args):
        return {preview: NOTES[args.get_home_param(keys.SELECTION)]}

    return (
        selected,
        create_atom_value_tap(keys.SELECT_ITEM, initial=seed.guard(selected.set)),
        create_function_tap(
            provides=[preview], home_param_grips=[keys.SELECTION], compute=compute
        ),
    )


@pyrolyze
def notes():
    tab = use_grip(TAB)
    Panel(tab, form)


def form(tab):
    selected = tab.read(tab.keys.SELECTION)
    select = tab.read(tab.keys.SELECT_ITEM)
    preview = tab.read(tab.keys.key("starter.notes.preview"))
    return [
        Item("heading", "heading", "Choose a note"),
        *[
            Item(name, "choice", name, lambda name=name: select(name), selected == name)
            for name in NOTES
        ],
        Item("preview", "label", preview),
    ]


def plugin(keys):
    return Plugin(
        keys.plugin("starter.notes"),
        tools={
            "starter.notes.list": Tool("Notes", views=all_views(notes), tab_taps=seeds)
        },
    )
