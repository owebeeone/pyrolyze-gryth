# Hosting a Gryth application

Use [the installation instructions](../README.md#install-the-library) for Python 3.12 or newer. Install the backend extra for the application. Qt 6 uses `qt6`, Tk uses `tk` and macOS AppKit uses `appkit`. The application supplies the executable and event loop entry point.

## Run a minimal desktop

Save this example as a Python script and run it in the installed environment. It opens Welcome and Settings using built-in factories. It keeps changes in memory.

```python
import asyncio
from gryth import ToolLink
from gryth_pyrolyze import Desktop, Navigation
from gryth_pyrolyze.components import settings_plugin, welcome_plugin
from pyrolyze.magic_tabs import Rejected

desk = Desktop(backend="qt6")
desk.configure_navigation(Navigation("Notes"))
try:
    desk.add(welcome_plugin)
    desk.add(settings_plugin)
    for tool in ("gryth.welcome", "gryth.settings"):
        result = desk.open(ToolLink(tool))
        if isinstance(result, Rejected):
            raise RuntimeError(f"Could not open {tool}: {result}")
    root = desk.mount()
    try:
        desk.host.module.run(root, desk.host, None)
    finally:
        desk.host.close()
        root.close()
finally:
    asyncio.run(desk.shutdown())
```

For installed extensions, substitute the [approved discovery loop](plugins.md#check-an-installed-pair-without-a-gui) for explicit imports. Register the tools before trying to reopen their saved links.

## Decide what the application owns

| Layer | Responsibilities |
|---|---|
| Application | Choose plugins, navigation, initial layout, permissions and document storage. Supply the active document with `desk.document(id)`. |
| Gryth | Register tools and commands, allocate a GRIP context per instance, connect data sources, provide floating captions and manage session state. |
| PyRolyze | Provide Magic Tabs and the reactive component tree. The selected desktop adapter implements native controls, drawing, input and the event loop. |

Choose the shell before mounting with `desk.configure_navigation(Navigation("Notes", menu_only=True))`. Developer access defaults to disabled. `desk.enable_tab_chooser()` enables tab menus across layout resets. Use `desk.set_default_theme("gyldan")` before restoring internal appearance preferences.

### Contribute live content

`Plugin.navigation` and `Plugin.rail` take GRIP keys for sequences of `PanelItem` values. The shell concatenates contributions in registration order. An empty sequence hides the stock entries. Set `include_launchers=True` on `Navigation` to append standard launchers to custom menu rows.

```python
from grip_core import create_function_tap
from gryth import Plugin
from pyrolyze.desktop import PanelItem

def notes_menu(keys):
    rows = keys.key("notes.menu")

    def compute(args):
        name = args.get_home_param(keys.DOCUMENT) or "No document"
        return {rows: (PanelItem("notes.current", "heading", name),)}

    return Plugin(keys.plugin("notes.navigation"), navigation=rows,
                  root_taps=lambda _: (create_function_tap(
                      provides=[rows], home_param_grips=[keys.DOCUMENT], compute=compute),))

registration = desk.add(notes_menu)
```

`await desk.remove(registration)` withdraws the rows and releases subscriptions and taps. Removing the last owner restores stock entries. Bind individual actions to buttons and keep access checks in the action implementation.

Use `Plugin.status_views` for zero-argument transformed components keyed by backend or `"*"`. Each subscribes to its own grips. Use `Plugin.window_mounts` to map named PyRolyze window selectors to zero-argument transformed components. Workbench renders these on the native main window alongside its tab mounts. Each selector has one plugin owner. Removing the plugin withdraws its contribution without replacing the window. Floating tabs remain provider-owned.

A plugin may supply `theme_wallpaper(scheme)`. Removing its owner restores the built-in fallback. User-selected wallpaper takes precedence.

On Qt 6 and Tk, add `overlay=True` to that navigation configuration to make
the title button slide the original navigation panel over the content.
The panel keeps the tab actions, Settings, tool and command sections, and
window list. The title button or **Close menu** slides it closed; choosing an
action also closes it. The content keeps its size while the panel moves.
Animation speed and reduced motion follow Settings. Use `hidden_tools=(tool_id,)`
when a command already opens that tool, to keep one visible launch action
without removing the tool or command from the registry.

## Choose where tools open

The default desk has **main** and **side** panes weighted 3 to 2. The browser role targets main and the crew role targets side. Settings uses crew. To place browsers on the left and Settings on the right, configure routing before opening or restoring tabs.

```python
from pyrolyze.magic_tabs import PaneGroup

desk = Desktop(backend="qt6")
desk.configure_layout(PaneGroup(("catalog", "main", "details"), weights=(1, 3, 2)))
desk.pane("catalog", roles=("browser",))
desk.pane("details", roles=("crew",))
desk.pane("compare", expand=lambda layout: PaneGroup((layout, "compare")))
```

A layout must include main. A missing preferred region falls back to main unless the application supplies a matching expansion function through `desk.pane`. For one explicit destination use `desk.open(link, region="details")`. The application chooses the initial arrangement. Users can move views afterwards.

## Focus an existing tool

Call `desk.focus(tab_id)` on the UI thread to select a docked tab or bring its existing floating window forward. The Windows list uses this operation. It preserves the tool instance, pane layout and window placement. The return value describes the logical selection. Even `Unchanged` requests keyboard focus again when the desktop is mounted. The provider delivers focus after the menu closes and the page is ready.

Use `desk.dock(tab_id)` to return a floating tool to its home pane. It returns `Rejected` if the tool is already docked or closed. The existing `desk.reveal(tab_id)` and `REVEAL` action retain their original behaviour of docking a floating tool or selecting a docked tab.

## Keep state reactive

With either appearance provider, use `use_grip` inside a transformed view to read just the settings it needs. The individual keys are `THEME`, `ZOOM`, `FONT_SCALE`, `ANIMATIONS`, `THEMED` and `WALLPAPER`. Read `PALETTE` for resolved colours and `RESOLVED_MOTION` for motion policy. Use the `SET_APPEARANCE` action for edits. The combined `APPEARANCE` remains available. See the [Settings component](../src/gryth_pyrolyze/components.py).

Keep durable data in application storage. Keep a tool's transient state in its binding. Let the host handle floating and docking. Use [guarded delivery](../README.md#host-managed-behavior) for worker results.

## Share application appearance

By default each desk owns its field atoms, saves preferences in its session and
resets them with its layout. To share preferences, register a writable
`APPEARANCE` atom in the application's GRIP graph before constructing the desk.

```python
from grip_core import GripRegistry, Grok, create_atom_value_tap
from gryth import Keys
from gryth_pyrolyze import Desktop
from gryth_pyrolyze.appearance import Appearance

grok = Grok(GripRegistry())
keys = Keys(grok.get_registry())
theme = create_atom_value_tap(keys.APPEARANCE, initial=Appearance(theme="solar"))
grok.main_home_context.register_tap(theme)
desk = Desktop(grok)
```

Keep the atom registered throughout the desktop lifetime. Its `get()` returns an
`Appearance` and `set(value)` publishes edits. GRIP resolves the nearest provider.
Settings edits pass through the desk's read-only guard. Session save omits
application appearance, and restore and reset leave it untouched. After awaiting
shutdown of all desks, the application can unregister the atom and close its graph.

## Set authority and attach services

`Desktop(grok=None, *, backend=DEFAULT_DESKTOP_BACKEND)` accepts the graph
and backend. Register a single writable `ACCESS` atom on `grok.main_home_context`
**before** constructing the desks that share its policy.

```python
from dataclasses import replace
from grip_core import GripRegistry, Grok, create_atom_value_tap
from gryth import AccessPolicy, Keys
from gryth_pyrolyze import Desktop
from gryth_pyrolyze.appearance import WallpaperDownloads
from gryth_pyrolyze.storage import SessionStore

grok = Grok(GripRegistry())
keys = Keys(grok.get_registry())
policy = AccessPolicy(permissions={"notes.read"}, can_access=lambda doc: doc == "notes",
                      read_only=True)
authority = create_atom_value_tap(keys.ACCESS, initial=policy)
grok.main_home_context.register_tap(authority)
desk = Desktop(grok, backend="qt6")
desk.configure_layout("main")
SessionStore(desk, path)
WallpaperDownloads(desk, image_hosts={"images.example.org"})

# Change authority for every attached desk without rebuilding the UI.
authority.set(replace(policy, permissions={"notes.read", "notes.write"}, read_only=False))
```

The application owns this registration. Publish a new immutable policy whenever
permissions or document access change. Each desk pins its original registration.
Removing or replacing it denies document access, disables commands and enforces
read-only mode. Recreate the desk to trust a different registration. With no
registration at construction, a standalone desk permits documents and editing
and grants no named permissions.

Use `EFFECTIVE_ACCESS` in views and `READ_ONLY` for edit controls. Local
`desk.mode.set(True)` adds a per-desk restriction. Clearing it cannot relax
application policy. The host checks links, restored documents, commands and
existing tab actions at use time. Access keys are reserved. Presentation and tab
overrides cannot grant rights. Plugins execute trusted Python code in process.

Call `configure_layout` before restoring a session or opening tools. The layout
must include `main` and becomes the default on reset.
Install services before mounting. Only install wallpaper downloads with an
application-controlled host list. [DesktopMCP](mcp.md) is separately opt-in.
Host closure stops network services. Always await `desk.shutdown()` to release
the remaining resources, including for a desktop that never mounted.

## Enable session persistence

1. Attach `SessionStore(desk, path)` with a writable per-user file.
2. Register factories and call `desk.load()` before mounting. Open the initial tools only if restoration did not succeed. A missing file returns false. A failed restore records an error and disables the store to protect the original file.
3. Call `desk.save()` before closing the host and root. Check its return value if persistence is expected. Read-only and memory-only desks do not save. The main window size is restored within display bounds.
4. Close the native root before awaiting shutdown. If the application supplied a Grok, the application must close it after the desk releases its resources.

For a release check, launch from an installed wheel in a fresh environment. Exercise the [user walkthrough](user-guide.md), restart with a saved desk, and check that changing the title or floating a view preserves its selection.

## Use a vertical scrollbar in a plugin

Gryth panels, including Settings, keep the native scroll area's own range and
events. For a custom viewport, mount a vertical Qt QScrollBar, Tk ttk.Scrollbar
or AppKit NSScroller and retain a Gryth Scrollbar for its lifetime.

```python
from gryth_pyrolyze.scrollbar import Scrollbar

bar = Scrollbar(tab.desk.backend, control, tab.read(tab.keys.PALETTE), scroll_to)
bar.update(offset=20, visible=40, total=100)
```

The callback receives an absolute integer offset. Call `update` after the
viewport changes, using the same units for all three values. Updates clamp
the range and do not call back. Pass new GRIP palettes to `bar.style(palette)`
and call `bar.close()` before destroying the control. The binding owns the
control's scroll command. For a native scroll area, use `Scrollbar.panel`
instead, which leaves the native event and range bindings intact.

## Register plugin theme colors

Declare a namespaced color on the plugin with one RGB default per Gryth theme.

```python
from gryth import Plugin, ThemeColor

def plugin(keys):
    return Plugin(keys.plugin("example.editor"), theme_colors={
        "example.editor.paper": ThemeColor("Editor paper", {
            "light": "#ffffff", "dark": "#17191e",
            "gyldan": "#090e15", "solar": "#fff8e5",
        }),
    })
```

Read `use_grip(tab.keys.THEME_COLORS)["example.editor.paper"]` in the plugin
view. Gryth resolves the active theme, registered defaults and overrides.
The Settings panel lists the active plugins' colors under **Plugin colors**.
Confirming a color in **Pick…** applies it immediately. Cancel leaves the
current color and any draft alone. For typed hex values, choose **Apply**.
The entry previews the draft background. To preview a plugin’s text color,
pass a mapping of theme IDs to RGB strings as `preview_foregrounds` when
constructing `ThemeColor`. The default is the active palette’s text color. **Reset** restores that
color for the current theme. Other themes retain their own overrides.

A host can call `desk.set_theme_color("example.editor.paper", "#f5f0e9")`
or pass `None` to reset. Supply `theme="solar"` to edit a specific theme.
Read-only desks reject edits. Saved desks include overrides with appearance
preferences. External appearance providers own their persistence.
