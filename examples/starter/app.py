"""Launch the sample tool in a single Gryth desktop."""

import asyncio

from pyrolyze.magic_tabs import Rejected

from gryth import ToolLink
from gryth_pyrolyze import Desktop, Navigation


def open_notes(desk):
    # Import the component after PyRolyze has installed its import hook.
    from notes import plugin

    desk.configure_navigation(Navigation("Notes"))
    desk.add(plugin)
    result = desk.open(ToolLink("starter.notes.list"))
    if isinstance(result, Rejected):
        message = f"Could not open Notes: {result}"
        raise RuntimeError(message)  # noqa: TRY004 - the desktop rejected a valid request


def main():
    desk = Desktop(backend="qt6")
    try:
        open_notes(desk)
        root = desk.mount()
        try:
            desk.host.module.run(root, desk.host, None)
        finally:
            desk.host.close()
            root.close()
    finally:
        asyncio.run(desk.shutdown())


if __name__ == "__main__":
    main()
