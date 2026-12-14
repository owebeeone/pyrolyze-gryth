# Gryth for PyRolyze

A portable, single-desk plugin host for PyRolyze desktop providers. The current providers are Qt 6, Tk and AppKit. Gryth is in development and has no public release yet. See the [design](dev-docs/PyRolyzeGrythDesign.md) for the contract and references.

## Run the sample

Use Python 3.12+ with GRIP and grip-pyrolyze. Use matching development builds of PyRolyze and the backend with the desktop extension. Install workspace packages from your own checkouts if they are unavailable on your package index. Choose an extra matching the backend. Tk also requires a Python with Tcl/Tk.

```sh
python -m pip install -e ".[qt6,test]" -e examples/outline -e examples/inspector
gryth qt6 --example
```

For Tk use the `tk` extra and `gryth tk --example`. For macOS use the `appkit` extra and `gryth appkit --example`. Use `--memory` to skip disk storage or `--seconds 5` for a timed smoke run. Omit `--example` for the stock rail with Welcome, Help and Settings. The target runtime is transactional.

Press **Control-Tab** for the next tab or **Control-Shift-Tab** for the previous one, including on macOS. Within a pane both wrap in tab order. From the sidebar, shortcuts use the active multi-tab pane or the first pane with multiple tabs. Left and Right also work when the strip has keyboard focus. Plain arrows in an editor stay with that editor. The optional tab list is off by default. Use `--tab-chooser` or pass `show_tab_chooser=True` to Desktop to enable it.

1. Start in **Welcome**. The workspace name and counts are live GRIP values. Select the **Outline** tab and choose **Sources**, type a note and choose **Inspect this view**. Change the selection again.
2. Choose **Gryth → New outline** or press Ctrl+Shift+O (Command+Shift+O on Mac). The note is shared. Individual selections are independent. Switch the Inspector source, then pin it.
3. Use **Split** and **Unsplit / Join** in the left rail. Join combines neighbouring panes and preserves their tabs. Drag a tab outside the main window and release to float it. A label follows the pointer across windows. To bring it back, drag **Drag to dock** in the title bar (AppKit, Qt 6.9+ on Windows and macOS, recent Windows Tk and Aqua Tk 9) or in the separate strip on other systems onto a tab strip, a centre target to join, or an edge target to split. On Windows, dragging the grip temporarily hides the floating window to expose the destination. Escape or releasing outside a valid destination brings it back. Dragging the native title bar still moves the window. Closing a floating window closes only its tab. To close a docked tab, use the × on the selected or hovered tab, **Command-W** on macOS, **Control-W** on Windows or Linux, or **Close tab** in the sidebar. In tightly compressed strips the × can be hidden to leave room for the label. Other instances and the plugin registration stay available.
4. The demo starts with the Gryth debug rail open. Choose **Return to application** and then **Gryth → Show Gryth debug panel** to switch back. Resize with the sidebar edge or its arrow keys, try read-only mode, collapse and return. The stock composition disables developer access.
5. Open **Settings**. Change a preset, UI scale, font scale or the wallpaper toggle. Under **Animations**, **System** (default) shows **Off** when the OS requests reduced motion and **Medium** otherwise. Choose **Fast**, **Medium** or **Slow** to allow motion for this desk even over Remote Desktop. **Off** stops animations. Return to **System** to follow the OS again. Collapse and expand the debug sidebar or reorder two tabs to compare speeds. Dragging the sidebar divider always resizes the workspace directly. Each Settings action opens a new tab. All copies edit the same GRIP value. Use the Windows list to reveal an existing tab.

   Saved desks remember the choice. Older records used Medium as an implicit default, so those reopen on System. Previously saved Fast, Slow and Off choices are preserved.

   Change **Theme** with a tab floating to compare the main and floating title bars. On Windows 11, Qt and Tk request the palette’s canvas and text colours for both native captions. Windows high contrast takes priority. Older systems can retain native colours. AppKit uses the canvas behind native controls and selects Aqua or Dark Aqua.
6. Choose **Clear active document** in the application menu. New Outline is unavailable until you open Field notes again. Help stays available.

### Reloading the example

Save your Python edits and click **Reload** near the top of the Gryth debug sidebar.
The example reimports Gryth, Outline and Inspector
in the same Python process. It rebuilds the windows from the current layout, including
in-memory notes, Outline selections and the theme. A counter confirms each reload.
If an import fails, the existing desk stays open. Fix the error shown in the
console and click **Reload** again.

Restart the process for changes to the reload driver, GRIP, PyRolyze,
desktop providers or the underlying toolkit libraries. The button is only
available with `--example`.

The default desk file is `.gryth/<backend>.json` under the user's home directory. It holds layout, tool links and appearance. **Demo document notes are memory-only**. Reset keeps those notes in the current process, clears the local desk and restores the startup layout and display defaults. A host-provided appearance atom survives reset. Memory-only desks disable reset. Avoid simultaneous writers to the same file.

Custom wallpaper requires an explicit HTTPS host allowlist, for example `--image-host images.example.org`. Only approve trusted public image hosts. Input URLs are stored with local preferences, so avoid tokens and secrets. Redirects are disabled. The loader limits input bytes, image formats and pixel count. Clearing the URL restores the scheme illustration or plain background. The wallpaper spans the desk and shows through the command bar and empty panes. Moving a splitter reveals a different portion of the same image. The host has one desktop and no cross-desktop panning.

## Compose an application

```python
from gryth import ToolLink, discover, load
from gryth_pyrolyze import Desktop, Navigation
from gryth_pyrolyze.components import settings_plugin

desk = Desktop(backend="qt6", navigation=Navigation("Notes"))
desk.add(settings_plugin)
approved = {("gryth-example-outline", "outline", "0.1.0")}
for identity in sorted(approved.intersection(discover())):
    desk.add(load(identity, allow=approved))
desk.document("notes")
result = desk.open(ToolLink("example.outline.tree", {"document": "notes"}))
```

See [cli.py](src/gryth_pyrolyze/cli.py) for setup, mounting, event loop, saving and teardown. The [Outline](examples/outline/outline/__init__.py) and [Inspector](examples/inspector/inspector/__init__.py) distributions can also be added explicitly. Plugins execute trusted in-process Python. Discovery reads metadata only. Each desk owns a reactive registry, with an optional caller-supplied Grok. Keep the GUI loop pumping during asynchronous plugin removal so holds can drain. Close the native root before awaiting final shutdown. The caller closes any caller-owned Grok.

Use `all_views(component)` to register one transformed component for every provider. An explicit entry for a provider takes priority over the portable `"*"` fallback. `Panel` binds application actions and data to reusable panel descriptions. The desktop provider reconciles keyed native controls on a GUI timer. Plugin-specific components may consume GRIP directly inside the tab context. Keep view state in per-binding taps and document producers outside the binding. Use guarded setters, capture `ticket()` before asynchronous work and check `accepts(ticket)` on the UI thread before applying a result. Use the RETARGET handle for link field changes. Persist JSON-safe identifiers and options only.

## Verification and boundaries

```sh
python -m pytest -q -rs
```

Native tests run each installed adapter in a subprocess with temporary storage. Tk and AppKit need an interactive desktop. Qt tests use the offscreen platform. The checks invoke native controls and synthesize toolkit press, motion, Escape and release events at the tab strip. They verify the torn-out content is in a different native window and re-docks with the same binding. Join uses internal Workbench placement methods. Each PyRolyze provider owns native docking, window placement, input, rendering and styling. Re-run the integration suite when updating PyRolyze. They do not certify screen-reader output, OS-level drag gestures, high-DPI visual fidelity or direct rendering mode.

Navigation uses an owned native popup menu. The sidebar, plugin forms and Magic Tabs headers share the appearance model. Gryth supplies the palette to each Magic Tabs backend, which draws the tab faces, labels, grips and selection indicator. New panes inherit the current palette. Older adapters without palette support keep their default tab colours. Platform menus and window frames retain native styling and sizing. Focus reporting follows tab activation and form actions. Native title changes, remote session replication, arbitrary plugin sandboxing, recovery from exceptions inside arbitrary native components and persistent document storage are outside this sample.


## Desktop providers

At mount time PyRolyze looks up the requested name in the `pyrolyze.desktop` entry point group. In source checkouts it can also load `pyrolyze_<name>.extensions.desktop`. A provider exports `display_name`, `mount_root`, `surface`, `panel`, `Surface`, `placement` and `run`. It takes its document, actions, palette and bindings from the host. Use the existing providers as examples. A new provider can use the same Gryth application and plugins without editing a backend list.

Gryth opens the desk and owns the GRIP session. `pyrolyze.desktop.PanelSurface` handles the layout of `PanelItem` descriptions. The adapter creates controls, handles focus, and implements the native event loop. Its placement hook captures geometry and returns a callback for a replacement window. Backend classes stay loaded across a sample reload.
