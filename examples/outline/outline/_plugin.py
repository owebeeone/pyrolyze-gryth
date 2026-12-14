# fmt: off
#@pyrolyze
# fmt: on
from grip_core import create_atom_value_tap as atom
from pyrolyze.api import pyrolyze

from gryth import Command, LinkField, Plugin, Tool, ToolLink
from gryth_pyrolyze.components import Panel, all_views


def seeds(seed):
    selection = atom(seed.keys.SELECTION, initial="Introduction")
    return selection, atom(seed.keys.SELECT_ITEM, initial=seed.guard(selection.set))


@pyrolyze
def outline(tab):
    Panel(tab, form)


def form(tab):
    from gryth_pyrolyze.shell import Item

    k = tab.keys
    doc = tab.read(k.DOCUMENT)
    selected = tab.read(k.SELECTION)
    select = tab.read(k.SELECT_ITEM)
    edit = tab.read(k.EDIT_DOCUMENT)
    inspect = tab.read(k.OPEN_WIRED)
    items = [
        Item("title", "heading", doc or "Outline"),
        Item(
            "sub",
            "hint",
            "Choose a section to inspect. Each outline has its own selection.",
        ),
    ]
    for name in ("Introduction", "Sources", "Decisions", "Next steps"):
        items.append(
            Item(name, "choice", name, lambda name=name: select(name), selected == name)
        )
    items.extend(
        [
            Item("note-title", "heading", "Shared document note"),
            Item(
                "note",
                "input",
                "Type a note…",
                lambda text: edit(doc, text),
                (tab.read(k.DOCUMENTS) or {}).get(doc, ""),
                not tab.desk.read_only,
            ),
            Item(
                "inspect",
                "primary",
                "Inspect this view",
                lambda: inspect(tab.id, ToolLink("example.inspector.detail")),
                enabled="example.inspector.detail" in tab.desk.tools,
            ),
        ]
    )
    return items


def plugin(keys):
    document = LinkField(
        "document",
        keys.DOCUMENT,
        lambda v: isinstance(v, str) and bool(v),
        required=True,
    )
    return Plugin(
        keys.plugin("example.outline"),
        tools={
            "example.outline.tree": Tool(
                "Outline",
                views=all_views(outline),
                role="browser",
                link_fields=(document,),
                tab_taps=seeds,
                exports=(keys.DOCUMENT, keys.SELECTION),
            )
        },
        commands={
            "example.outline.open": Command(
                "New outline",
                lambda i: i.open(
                    ToolLink("example.outline.tree", {"document": i.document_id})
                ),
                hotkey="Mod+Shift+O",
                enabled=lambda s: s.document_id is not None,
            )
        },
    )
