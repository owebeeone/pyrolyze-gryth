"""Run the native desk. Install the sample distributions for the two-plugin example."""

import argparse
import asyncio
import os
from pathlib import Path

from gryth import ToolLink

from . import Desktop, Navigation
from .components import help_plugin, settings_plugin, welcome_plugin
from .shell import Item


def menu(d):
    return [
        Item("app", "heading", "Workspace · " + (d.document_id or "No document")),
        Item("new", "button", "Open Field notes", lambda: d.document("Field notes")),
        Item(
            "clear",
            "button",
            "Clear active document",
            lambda: d.document(None),
            enabled=d.document_id is not None,
        ),
        *d.host.launchers(),
    ]


def example(backend, **options):
    d = Desktop(
        backend=backend,
        navigation=Navigation("Gryth", navigation=menu, allow_debug=True),
        **options,
    )
    d.debug = True
    d.workspace.set("Field notes")
    d.add(welcome_plugin)
    d.add(settings_plugin)
    d.add(help_plugin)
    import inspector
    import outline

    d.add(outline.plugin)
    d.add(inspector.plugin)

    def setup(desk):
        desk.debug = True
        desk.document("Field notes")
        desk.dispatch("example.outline.open")
        desk.open(ToolLink("welcome"))
        desk.settings()

    d.setup = setup
    if not d.load():
        d.setup(d)
    return d


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "backend", choices=["qt6", "tk", "appkit"], nargs="?", default="qt6"
    )
    parser.add_argument("--seconds", type=float)
    parser.add_argument("--memory", action="store_true")
    parser.add_argument("--example", action="store_true")
    parser.add_argument("--image-host", action="append", default=[])
    args = parser.parse_args()
    os.environ.setdefault("PYROLYZE_RUNTIME_MODE", "transactional")
    options = dict(
        store=None
        if args.memory
        else Path.home() / ".gryth" / (args.backend + ".json"),
        image_hosts=args.image_host,
    )
    if args.example:
        d = example(args.backend, **options)
    else:
        d = Desktop(backend=args.backend, **options)
        d.add(welcome_plugin)
        d.add(settings_plugin)
        d.add(help_plugin)
        if not d.load():
            d.open(ToolLink("welcome"))
    try:
        root = d.mount()
        try:
            return d.host.module.run(root, d, args.seconds)
        finally:
            d.save()
            d.host.close()
            root.close()
    finally:
        asyncio.run(d.shutdown())


if __name__ == "__main__":
    main()
