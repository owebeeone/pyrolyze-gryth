# fmt: off
#@pyrolyze
# fmt: on
"""Mount transformed plugin content using the tab's long-lived matching context."""

from grip_pyrolyze import GRIP_CONTEXT_KEY, use_grip
from pyrolyze.api import ComponentRef, app_context_override, pyrolyze, use_memo
from pyrolyze.magic_tabs import Arrangement, Workbench, WorkbenchView
from pyrolyze.motion import MOTION_POLICY
from pyrolyze.windows import WindowRoot

from gryth import Plugin, Tool

from .shell import Mount


@pyrolyze
def app(desktop, surface: ComponentRef[[Workbench, Arrangement]]):
    board = use_grip(desktop.board_key)
    appearance = use_grip(desktop.keys.APPEARANCE)
    reduced = use_grip(desktop.reduced_key)
    with app_context_override[MOTION_POLICY](appearance.resolved_motion(reduced)):
        with WindowRoot():
            WorkbenchView(board, surface)


@pyrolyze
def ToolBody(context):
    body: ComponentRef[[object]] = context.body
    with app_context_override[GRIP_CONTEXT_KEY](context.context):
        body(context)


@pyrolyze
def Panel(tab, build):
    owner = use_memo(
        lambda: Mount(tab.desk.host, "page", tab, build), deps=(tab, build)
    )
    view: ComponentRef[[object]] = tab.desk.host.module.panel
    view(owner)


@pyrolyze
def missing(tab):
    Panel(tab, missing_form)


def missing_form(tab):
    from .shell import Item

    return [
        Item("title", "heading", "Missing tool"),
        Item("name", "hint", tab.tool_id),
        Item("retry", "button", "Retry", lambda: tab.desk.retry(tab.id)),
    ]


@pyrolyze
def settings(tab):
    from .shell import settings_form

    Panel(tab, settings_form)


@pyrolyze
def help_page(tab):
    Panel(tab, help_form)


def help_form(tab):
    from .shell import Item

    return [
        Item("intro", "heading", "Gryth help"),
        Item(
            "menu-hint",
            "hint",
            "Use the upper-left menu to open tools and switch views. Choose a tab before splitting, floating or closing it.",
        ),
        Item(
            "views",
            "hint",
            "Click × on a tab or close its floating window to close that view. Drag the window’s dock handle back to keep the view.",
        ),
        Item(
            "about",
            "hint",
            "Notes in the sample workspace last until you quit. Saving the desk stores window placement and appearance only.",
        ),
    ]


def help_plugin(keys):
    from gryth import Command, ToolLink

    return Plugin(
        keys.plugin("gryth.help"),
        tools={"gryth.help": Tool("Help", views=all_views(help_page), role="crew")},
        commands={
            "gryth.help.open": Command(
                "Help", lambda i: i.open(ToolLink("gryth.help")), hotkey="Mod+/"
            )
        },
    )


@pyrolyze
def welcome(tab):
    Panel(tab, welcome_form)


def welcome_form(tab):
    from .shell import Item

    k = tab.keys
    windows = tab.read(k.WINDOWS)
    return [
        Item("welcome", "heading", "gryth"),
        Item("workspace-name", "label", f"Workspace · {tab.read(k.WORKSPACE_NAME)}"),
        Item(
            "explain",
            "hint",
            "Every open view is a record in the desktop’s GRIP state. Move a tab, split a pane or drag a tab outside the window and the workspace updates with it.",
        ),
        Item(
            "window-count",
            "hint",
            f"{len(windows)} open views · {sum(place == 'floating' for _, _, place in windows)} floating",
        ),
        Item(
            "tips",
            "hint",
            "Open tools from the left menu. Use Unsplit / Join to reunite panes. Drag a floating tab back to dock it. Closing its window closes the tab.",
        ),
    ]


def welcome_plugin(keys):
    return Plugin(
        keys.plugin("gryth.welcome"),
        tools={
            "gryth.welcome": Tool(
                "Welcome", views=all_views(welcome), default_size=(520, 280)
            )
        },
    )


def settings_plugin(keys):
    return Plugin(
        keys.plugin("gryth.settings"),
        tools={
            "gryth.settings": Tool("Settings", views=all_views(settings), role="crew")
        },
    )


def all_views(component):
    return {"*": component}
