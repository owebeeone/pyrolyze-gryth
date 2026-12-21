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

desk = Desktop(backend="qt6", navigation=Navigation("Notes"))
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

Use `Navigation(brand="Notes", menu_only=True)` for a compact menu. Supply application commands through the navigation callbacks. Developer access defaults to disabled. Keep app-specific status content in the provider's supported `status_view` slot. Subscribe to data in the view so native widgets can be replaced safely.

## Choose where tools open

The default desk has **main** and **side** panes weighted 3 to 2. The browser role targets main and the crew role targets side. Settings uses crew. To place browsers on the left and Settings on the right, pass these options when building the desktop.

```python
from pyrolyze.magic_tabs import PaneGroup

options = dict(
    layout=PaneGroup(("catalog", "main", "details"), weights=(1, 3, 2)),
    roles={"browser": "catalog", "crew": "details"},
)
```

Use `Desktop(backend="qt6", **options)`. A layout must include main. A missing preferred region falls back to main unless the application supplies a matching expansion function in `lazy_panes`. For one explicit destination use `desk.open(link, region="details")`. The application chooses the initial arrangement. Users can move views afterwards.

## Focus an existing tool

Call `desk.focus(tab_id)` on the UI thread to select a docked tab or bring its existing floating window forward. The Windows list uses this operation. It preserves the tool instance, pane layout and window placement. The return value describes the logical selection. Even `Unchanged` requests keyboard focus again when the desktop is mounted. The provider delivers focus after the menu closes and the page is ready.

Use `desk.dock(tab_id)` to return a floating tool to its home pane. It returns `Rejected` if the tool is already docked or closed. The existing `desk.reveal(tab_id)` and `REVEAL` action retain their original behaviour of docking a floating tool or selecting a docked tab.

## Keep state reactive

With the default appearance provider, use `use_grip` inside a transformed view to read just the settings it needs. The individual keys are `THEME`, `ZOOM`, `FONT_SCALE`, `ANIMATIONS`, `THEMED` and `WALLPAPER`. Read `PALETTE` for resolved colours and `RESOLVED_MOTION` for motion policy. Use the `SET_APPEARANCE` action for edits. The combined `APPEARANCE` remains available. See the [Settings component](../src/gryth_pyrolyze/components.py).

Keep durable data in application storage. Keep a tool's transient state in its binding. Let the host handle floating and docking. Use [guarded delivery](../README.md#host-managed-behavior) for worker results.

## Enable session persistence

1. Supply a writable per-user file as `Desktop(store=path, ...)`. Configure `read_only`, `permissions` and `can_access` according to the current user.
2. Register factories and call `desk.load()` before mounting. Open the initial tools only if restoration did not succeed. A missing file returns false. A failed restore records an error and disables the store to protect the original file.
3. Call `desk.save()` before closing the host and root. Check its return value if persistence is expected. Read-only and memory-only desks do not save. The main window size is restored within display bounds.
4. Close the native root before awaiting shutdown. If the application supplied a Grok, the application must close it after the desk releases its resources.

For a release check, launch from an installed wheel in a fresh environment. Exercise the [user walkthrough](user-guide.md), restart with a saved desk, and check that changing the title or floating a view preserves its selection.
