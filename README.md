# Gryth for PyRolyze

A portable, single-desk plugin host for PyRolyze desktop providers. The current providers are Qt 6, Tk and AppKit. Install the library with the desktop extra for your application. See the [design](https://github.com/owebeeone/pyrolyze-gryth/blob/main/dev-docs/PyRolyzeGrythDesign.md) for the contract and references.

## Documentation

- [Start a new desktop app](https://github.com/owebeeone/pyrolyze-gryth/blob/main/docs/start-a-new-desktop-app.md) — a one-page brief for you or your coding assistant, from PyPI setup to your first working tool.
- [User guide](https://github.com/owebeeone/pyrolyze-gryth/blob/main/docs/user-guide.md) — arrange panes, float and dock tools, follow selections and change Settings.
- [Plugin contract and discovery protocol](https://github.com/owebeeone/pyrolyze-gryth/blob/main/docs/plugins.md) — package a factory, approve installed plugins and connect tools.
- [Application guide](https://github.com/owebeeone/pyrolyze-gryth/blob/main/docs/applications.md) — choose providers, compose a desk and manage its lifetime.

## Install the library

Use Python 3.12+ and matching releases for GRIP, grip-pyrolyze, PyRolyze and the desktop backend. Install one of `pyrolyze-gryth[qt6]`, `pyrolyze-gryth[tk]` or `pyrolyze-gryth[appkit]` (macOS). Tk needs Python with Tcl/Tk.

```sh
python -m pip install "pyrolyze-gryth[qt6]"
```

The distribution is `pyrolyze-gryth`. Its imports are `gryth` and `gryth_pyrolyze`. Welcome, Settings and Help are included. The separate `grip-py-demo` project owns the launcher, sample composition and reload driver. For the example below install Outline separately with `python -m pip install ./examples/outline`. Inspector installs independently from `./examples/inspector`.

## Compose an application

```python
import asyncio
from gryth import ToolLink, discover, load
from gryth_pyrolyze import Desktop, Navigation
from gryth_pyrolyze.components import settings_plugin

desk = Desktop(backend="qt6")
desk.configure_navigation(Navigation("Notes"))
desk.add(settings_plugin)
approved = {("gryth-example-outline", "outline", "0.1.0")}
for identity in sorted(approved.intersection(discover())):
    desk.add(load(identity, allow=approved))
desk.document("notes")
result = desk.open(ToolLink("example.outline.tree", {"document": "notes"}))
try:
    root = desk.mount()
    try:
        desk.host.module.run(root, desk.host, None)
    finally:
        desk.save()
        desk.host.close()
        root.close()
finally:
    asyncio.run(desk.shutdown())
```

The [Outline](https://github.com/owebeeone/pyrolyze-gryth/blob/main/examples/outline/outline/_plugin.py) and [Inspector](https://github.com/owebeeone/pyrolyze-gryth/blob/main/examples/inspector/inspector/_plugin.py) distributions can also be added explicitly. Plugins execute trusted in-process Python. Discovery reads metadata only. Each desk owns a reactive registry, with an optional caller-supplied Grok. Keep the GUI loop pumping during asynchronous plugin removal so holds can drain. Close the native root before awaiting final shutdown. The caller closes any caller-owned Grok.

A tool view can be a zero-argument PyRolyze component. Gryth selects its GRIP context before rendering. Read your own grips directly and request the current binding only when needed.

```python
from grip_pyrolyze import use_grip
from gryth_pyrolyze import TAB
from pyrolyze.api import pyrolyze


@pyrolyze
def details():
    tab = use_grip(TAB)
    title = use_grip(tab.keys.TITLE)
    # Render the title with your provider.
```

`TAB` belongs to the logical tab and survives floating and redocking. Outside a tab its default is `None`. Keep the binding out of saved state. Existing views that accept a positional argument still receive the binding, including views with an optional positional argument.

Use `all_views(component)` to register one transformed component for every provider. An explicit entry for a provider takes priority over the portable `"*"` fallback. `Panel` binds application actions and data to reusable panel descriptions. The desktop provider reconciles keyed native controls on a GUI timer. Plugin-specific components may consume GRIP directly inside the tab context. Keep view state in per-binding taps and document producers outside the binding. Use guarded setters for synchronous writes and `ui_guard` for asynchronous delivery. Use the RETARGET handle for link field changes. Persist JSON-safe identifiers and options only.

## Host-managed behavior

The floating window supplies one **Drag to dock** handle for every tool, including ordinary native components. Render your component directly. No placement check, placeholder panel or drag callbacks are required. A docked tool has no floating handle. Keep state in the binding or GRIP taps so it survives native remounts. Use matching development versions of Gryth and the Qt 6, Tk or AppKit provider for these features.

Create a delivery function on the UI thread for each new request. Both the setup seed and live tab expose `ui_guard(callback)`.

```python
def start_lookup(tab, pool, lookup, query, apply_result):
    deliver = tab.ui_guard(apply_result)

    def worker():
        deliver(lookup(query))

    return pool.submit(worker)
```

Calling `deliver` queues the callback for the desktop event loop, including when the caller is already on the UI thread. The host checks binding identity, route, document revision, access and read-only state at delivery. Results arriving after retargeting, reset, close or shutdown are discarded. Pass plain data from workers. Keep toolkit and GRIP access on the UI thread. The guard does not cancel the underlying job or order multiple requests on the same route.

### Restore window placement

Create the desktop, then attach `SessionStore(desk, path)` from `gryth_pyrolyze.storage` with a stable session file. Register the plugins, call `desk.load()` before mounting and open the initial tools only if loading returns false. Call `desk.save()` before teardown as above. Gryth tracks the last visible normal main window. It does not reopen minimized, maximized or full screen.

Qt 6 matches the display by serial number, then name, then overlap with the saved window, with the window's current display as fallback. It preserves the client size in logical pixels and maps the frame origin relative to the available work area. A smaller area can shrink the window. Display identifiers can be missing or duplicated. Native minimum sizes and compositor restrictions (especially Wayland) can limit placement.

Tk bounds the window within the virtual desktop. AppKit restores placement within the visible screen area. Older size-only records use the provider's bounded, centered size restore. Memory-only desks leave placement to the provider unless they call `restore_window_state`. Floating tool positions are not automatically persisted. To manage another Qt top-level window, keep a separate JSON record per stable window key:

```python
from dataclasses import asdict
from gryth_pyrolyze.geometry import WindowPlacement, capture_qt_window, restore_qt_window

# After showing the window
if saved := WindowPlacement.from_dict(settings.get("inspector")):
    restore_qt_window(window, saved)

# While visible, before hiding or closing
if current := capture_qt_window(window):
    settings["inspector"] = asdict(current)
```

To keep the main window's place without saving the session, call `desk.restore_window_state(saved)` before mounting (pass `None` the first time) and store the JSON data from `desk.window_state()` when closing.

For other toolkits, `WindowPlacement.resolve(displays, frame=(extra_width, extra_height))` accepts a sequence of `Display` values in logical coordinates, preferred fallback first. It returns a `Rect` or `None` for an empty list.

## Verification and boundaries

```sh
python -m pip install -e ".[qt6,test]" -e examples/outline -e examples/inspector
python -m pytest -q -rs
```

Native tests run each installed adapter in a subprocess with temporary storage. Tk and AppKit need an interactive desktop. Qt tests use the offscreen platform. The checks invoke native controls and synthesize toolkit press, motion, Escape and release events at the tab strip. They verify the torn-out content is in a different native window and re-docks with the same binding. Join uses internal Workbench placement methods. Each PyRolyze provider owns native docking, window placement, input, rendering and styling. Re-run the integration suite when updating PyRolyze. They do not certify screen-reader output, OS-level drag gestures, high-DPI visual fidelity or direct rendering mode.

Navigation uses an owned native popup menu. The sidebar, plugin forms and Magic Tabs headers share the appearance model. Gryth supplies the palette to each Magic Tabs backend, which draws the tab faces, labels, grips and selection indicator. New panes inherit the current palette. Older adapters without palette support keep their default tab colours. Platform menus and window frames retain native styling and sizing. Focus reporting follows tab activation and form actions. Remote session replication, arbitrary plugin sandboxing, recovery from exceptions inside arbitrary native components and persistent document storage are outside this library.


## Desktop providers

At mount time PyRolyze looks up the requested name in the `pyrolyze.desktop` entry point group. In source checkouts it can also load `pyrolyze_<name>.extensions.desktop`. A provider exports `display_name`, `mount_root`, `surface`, `panel`, `Surface`, `Caption`, `window_size`, `resize_window`, `placement` and `run`. Its floating surface attaches and detaches a caption alongside the tab contents. It takes its document, actions, palette and bindings from the host. Use the existing providers as examples. A new provider can use the same Gryth application and plugins without editing a backend list.

Gryth opens the desk and owns the GRIP session. `pyrolyze.desktop.PanelSurface` handles the layout of `PanelItem` descriptions. The adapter creates controls, handles focus, and implements the native event loop. Its placement hook captures geometry and returns a callback for a replacement window. Backend classes stay loaded across a sample reload.

For [focus requests](docs/applications.md#focus-an-existing-tool), implement `focus_tab(docking, tab_id, region, caption)`. The host passes a region ID for a docked page or the current caption for a floating window. Return `False` while the page is mounting and `True` once the native focus request has been issued. Providers without this hook still select the logical tab.

## Optional model context protocol service

Install `pyrolyze-gryth[mcp]` to use the [opt-in desktop MCP service](docs/mcp.md).
Applications choose their discovery directory, instance name and additional tools.
A normal desktop starts without a listener.
