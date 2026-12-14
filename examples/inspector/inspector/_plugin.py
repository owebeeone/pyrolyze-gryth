# fmt: off
#@pyrolyze
# fmt: on
from pyrolyze.api import pyrolyze

from gryth import LinkField, Plugin, Tool
from gryth_pyrolyze.components import Panel, all_views


@pyrolyze
def inspector(tab):
    Panel(tab, form)


def form(tab):
    from gryth_pyrolyze.shell import Item

    d = tab.desk
    k = tab.keys
    doc = tab.read(k.DOCUMENT)
    selection = tab.read(k.SELECTION)
    return [
        Item("title", "heading", "Inspector"),
        Item(
            "connection",
            "hint",
            f"Following Outline {tab.source}"
            if tab.source
            else ("Pinned" if tab.params else "Choose a source below"),
        ),
        Item("section", "heading", selection or "No selection"),
        Item("document", "label", doc or "No document"),
        Item(
            "note", "hint", (tab.read(k.DOCUMENTS) or {}).get(doc) or "No shared note"
        ),
        Item(
            "pin",
            "button",
            "Pin selection",
            lambda: d.pin(tab.id),
            enabled=bool(tab.source) and not d.read_only,
        ),
        Item("source", "heading", "Follow a view"),
        *[
            Item(
                str(t.id),
                "choice",
                f"Outline {t.id}",
                lambda t=t: d.wire(tab.id, t.id),
                tab.source == t.id,
            )
            for t in d.sessions.values()
            if not t.retired and t.tool_id == "example.outline.tree"
        ],
    ]


def plugin(keys):
    return Plugin(
        keys.plugin("example.inspector"),
        tools={
            "example.inspector.detail": Tool(
                "Inspector",
                views=all_views(inspector),
                role="crew",
                link_fields=(
                    LinkField(
                        "document", keys.DOCUMENT, lambda v: isinstance(v, str), True
                    ),
                    LinkField(
                        "section", keys.SELECTION, lambda v: isinstance(v, str), True
                    ),
                ),
            )
        },
    )
