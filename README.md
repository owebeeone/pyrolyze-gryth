# Gryth for PyRolyze

A native, single-desk plugin host for Qt 6, Tk and AppKit. See the [design](dev-docs/PyRolyzeGrythDesign.md) for the contract and references.

## Run the sample

Use a Python 3.12+ environment with compatible GRIP, grip-pyrolyze, PyRolyze and backend distributions available. Install workspace packages from your own checkouts if they are unavailable on your package index. Choose an extra matching the backend. Tk also requires a Python with Tcl/Tk.

```sh
python -m pip install -e ".[qt6,test]" -e examples/outline -e examples/inspector
gryth qt6 --example
```

For Tk use the `tk` extra and `gryth tk --example`. For macOS use the `appkit` extra and `gryth appkit --example`. Use `--memory` to skip disk storage or `--seconds 5` for a timed smoke run. Omit `--example` for the stock rail with Welcome, Help and Settings. The target runtime is transactional.

1. Start in **Welcome**. The workspace name and counts are live GRIP values. Select the **Outline** tab and choose **Sources**, type a note and choose **Inspect this view**. Change the selection again.
2. Choose **Gryth → New outline** or press Ctrl+Shift+O (Command+Shift+O on Mac). The note is shared. Individual selections are independent. Switch the Inspector source, then pin it.
3. Use **Split** and **Unsplit / Join** in the left rail. Join combines neighbouring panes and preserves their tabs. You can also drag a tab header outside the main window and release to float it, or press Escape to cancel before releasing. Closing the floating window docks its tab. **Close tab** retires it.
4. The demo starts with the Gryth debug rail open. Choose **Return to application** and then **Gryth → Show Gryth debug panel** to switch back. Resize with the sidebar edge or its arrow keys, try read-only mode, collapse and return. The stock composition disables developer access.
5. Open **Settings**. Change a preset, UI scale, font scale or the wallpaper toggle. Each Settings action opens a new tab. All copies edit the same GRIP value. Use the Windows list to reveal an existing tab.
6. Choose **Clear active document** in the application menu. New Outline is unavailable until you open Field notes again. Help stays available.

The default desk file is `.gryth/<backend>.json` under the user's home directory. It holds layout, tool links and appearance. **Demo document notes are memory-only**. Reset keeps those notes in the current process, clears the local desk and restores the startup layout and display defaults. A host-provided appearance atom survives reset. Memory-only desks disable reset. Avoid simultaneous writers to the same file.

Custom wallpaper requires an explicit HTTPS host allowlist, for example `--image-host images.example.org`. Only approve trusted public image hosts. Input URLs are stored with local preferences, so avoid tokens and secrets. Redirects are disabled. The loader limits input bytes, image formats and pixel count. Clearing the URL restores the scheme illustration or plain background. The original illustrations appear behind the command bar. The host has one desktop and no cross-desktop panning.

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

A tool supplies transformed PyRolyze components per backend. The included Panel helper reconciles keyed native controls on a GUI timer. Plugin-specific components may consume GRIP directly inside the tab context. Keep view state in per-binding taps and document producers outside the binding. Use guarded setters, capture `ticket()` before asynchronous work and check `accepts(ticket)` on the UI thread before applying a result. Use the RETARGET handle for link field changes. Persist JSON-safe identifiers and options only.

## Verification and boundaries

```sh
python -m pytest -q -rs
```

Native tests run each installed adapter in a subprocess with temporary storage. Tk and AppKit need an interactive desktop. Qt tests use the offscreen platform. The checks invoke native controls and synthesize toolkit press, motion, Escape and release events at the tab strip. They verify the torn-out content is in a different native window and re-docks with the same binding. Join uses internal Workbench placement methods and tear-out extends each adapter's internal docking class because the current public APIs lack these hooks. Re-run the integration suite when updating PyRolyze. They do not certify screen-reader output, OS-level drag gestures, high-DPI visual fidelity or direct rendering mode.

Navigation uses an owned native popup menu. The sidebar and plugin forms share the appearance model. Magic Tabs headers, platform menus and window frames retain toolkit styling and sizing. Focus reporting follows tab activation and form actions. Native title changes, remote session replication, arbitrary plugin sandboxing, recovery from exceptions inside arbitrary native components and persistent document storage are outside this sample.
