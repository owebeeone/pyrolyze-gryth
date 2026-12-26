# fmt: off
#@pyrolyze
# fmt: on
"""Mount transformed plugin content using the tab's long-lived matching context."""

from grip_pyrolyze import GRIP_CONTEXT_KEY, use_grip
from pyrolyze.api import ComponentRef, app_context_override, keyed, pyrolyze, use_effect, use_memo, use_state
from pyrolyze.magic_tabs import Arrangement, Workbench, WorkbenchView
from pyrolyze.motion import MOTION_POLICY
from pyrolyze.windows import WindowRoot

from gryth import Plugin, Tool

from .appearance import Appearance
from .binding import TAB
from .shell import Mount, settings_form


@pyrolyze
def app(desktop, surface: ComponentRef[[Workbench, Arrangement]]):
    board = use_grip(desktop.board_key)
    window_mounts = use_grip(desktop.keys.WINDOW_MOUNTS)
    motion = use_grip(desktop.keys.RESOLVED_MOTION)
    with app_context_override[MOTION_POLICY](motion):
        with WindowRoot():
            WorkbenchView(board, surface, window_mounts=window_mounts or ())


@pyrolyze
def StatusOutlet(desktop):
    """Each plugin owns its status component and subscribes to its own inputs."""
    views = use_grip(desktop.keys.STATUS_VIEWS)
    for entry in keyed(views, key=lambda item: item[0]):
        body: ComponentRef[[]] = entry[1]
        body()


@pyrolyze
def ToolBody(context):
    access = use_grip(context.keys.EFFECTIVE_ACCESS)
    if access is None or not context.authorized():
        return
    with app_context_override[GRIP_CONTEXT_KEY](context.context):
        if context.pass_binding:
            legacy: ComponentRef[[object]] = context.body
            legacy(context)
        else:
            body: ComponentRef[[]] = context.body
            body()


@pyrolyze
def Panel(tab, build):
    owner = use_memo(
        lambda: Mount(tab.desk.host, "page", tab, build), deps=(tab, build)
    )
    view: ComponentRef[[object]] = tab.desk.host.module.panel
    view(owner)


@pyrolyze
def missing():
    tab = use_grip(TAB)
    Panel(tab, missing_form)


def missing_form(tab):
    from .shell import Item

    return [
        Item("title", "heading", "Missing tool"),
        Item("name", "hint", tab.tool_id),
        Item("retry", "button", "Retry", lambda: tab.desk.retry(tab.id)),
    ]


@pyrolyze
def settings():
    tab = use_grip(TAB)
    keys = tab.keys
    theme = use_grip(keys.THEME)
    registry = use_grip(keys.REGISTRY)
    overrides = use_grip(keys.COLOR_OVERRIDES)
    drafts, edit = use_state({})
    zoom = use_grip(keys.ZOOM)
    font_scale = use_grip(keys.FONT_SCALE)
    themed = use_grip(keys.THEMED)
    wallpaper = use_grip(keys.WALLPAPER)
    animations = use_grip(keys.ANIMATIONS)
    reduced = use_grip(tab.desk.reduced_key)
    read_only = use_grip(keys.READ_ONLY)
    change = use_grip(keys.SET_APPEARANCE)
    reset = use_grip(keys.RESET_LAYOUT)
    image_status = use_grip(keys.IMAGE_STATUS)
    mcp_status = use_grip(keys.MCP_STATUS)
    notice = use_grip(tab.desk.notice_key)
    appearance = Appearance(theme=theme, zoom=zoom, font_scale=font_scale,
                            themed=themed, wallpaper=wallpaper, animations=animations,
                            color_overrides=overrides)
    owner = use_memo(lambda: Mount(tab.desk.host, "page", tab), deps=(tab,))
    use_effect(
        lambda: owner.set_items(settings_form(
            tab, appearance, change, reset, read_only, reduced, image_status, registry, drafts, edit,
            mcp_status=mcp_status,
        )),
        deps=(owner, appearance, change, reset, read_only, reduced, image_status, mcp_status, notice, registry, drafts),
    )
    view: ComponentRef[[object]] = tab.desk.host.module.panel
    view(owner)


@pyrolyze
def help_page():
    tab = use_grip(TAB)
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
def welcome():
    tab = use_grip(TAB)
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
