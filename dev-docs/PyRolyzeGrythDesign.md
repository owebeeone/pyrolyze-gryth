# Gryth for PyRolyze

**Design proposal · 14 December 2026 · The Gryth Python interfaces below are proposed.**

Build a small desktop container above GRIP and Magic Tabs. An application chooses trusted plugins and navigation. A plugin declares tools and commands. Opening a tool creates a logical tab whose GRIP context survives changes of presentation. The same open action serves the left menu, shortcuts, other tools and the debug panel.

**First milestone** — open two independent views of one document, wire an inspector to either one, float and return a tab, switch navigation, then close everything with no orphaned subscriptions. Run the same scenario on Qt, Tk and AppKit. Defer distributed sessions, loading arbitrary files, hot code reload, replay rendering and a pixel-for-pixel browser desktop.

## What the TypeScript sources establish

The [v2 draft][doc] rejects the v1 RPC design (`createInstance`, `contextFor`, `PluginContextSpec`, minted grip IDs and `Tools.Contexts`). Contexts supply instance scope. The draft describes a runtime `Tool.View` grip. The [implemented contract][reg] instead advertises `windowComponent`, optional `tabTaps` and `linkFields`. Follow that implementation for the first port. Keep dynamic provider selection for *data* in the graph.

The full Gryth [composition][co] loads [eager local modules and explicitly imported packages][pl]. [Boot][b] calls [registerAllTaps][gt] and mounts a provider. Imported plugins publish entries under typed grips in a copy-on-write `Plugins.Registry` atom. Re-adding a key replaces its entry. `allTools` and `allCommands` flatten entries, with later entries winning collisions. Root taps register separately. [Commands][cmd] have labels, handlers and optional hotkeys. [Desktop][desk] invokes them with the Grok and main presentation context. [Read-only][gr] is advisory.

### One real path through the container

1. Chopstitch’s [loader][main] establishes stores and origin before importing [boot][boot]. Its [plugin module][cp] calls `addEntry(CS_PLUGIN, CHOPSTITCH)` and registers `ROOT_TAPS`. The [canvas ID][ids] is `chopstitch.canvas`. Its definition selects the canvas role, LayoutCanvas, canvasTabTaps and PROJECT_LINK. Composition attaches the registry and desktop taps. [GuidedWorkspace][guided] renders Desktop.
2. [New view of this project][nav] calls the `DESKTOP_OPEN_TOOL` value with the canvas ID. This particular call passes no parameters. [openToolAt][tap] resolves the definition, allocates a tab, uses size and role to place it, publishes the windows and reveals the requested tab even when docking merges frames.
3. [Window][win] obtains the active tab’s [matching context][tabs], lazily seeds taps once and connects a source if wired. [ToolBody][tb] wraps the chosen component in a provider with the ready context, tab ID and params. It owns no seeds.
4. [Canvas taps][ct] own selection and view state. [LayoutCanvas][cv] reads selection and writes its handle. Wired followers inherit the source’s project grip. Owned link fields mirror changes between params and atoms, suppressing echoes. The [tab reaper][tabs] watches live tab records, unregisters taps, releases subscriptions and drops removed entries. Unmounting an inactive body alone does none of this.

## Proposed Python contract

### New repository and dependency boundary

**`pyrolyze-gryth`** is a standalone Git repository in the `grip-pyrolyze-wz` workspace, alongside `grip-py` and `pyrolyze`. GWZ created and registered this local member with `gwz repo create pyrolyze-gryth`. GWZ manages membership and pins. Paths in this document are relative to this repository’s root.

The Python 3.12+ library distribution `pyrolyze-gryth` owns both imports and the built-in plugins. The library repository also hosts native tests and two independently installable example plugins under `examples/`. The sample desk, launchers and reload driver live in `grip-py-demo`. Plugin authors import `Plugin`, `Tool`, `Command` and `ToolLink` from `gryth`. This module uses `grip_core` from `grip-core-py`. Hosts import `Desktop` and `Navigation` from `gryth_pyrolyze`, which depends on `gryth`, `pyrolyze` and `grip_pyrolyze`. Keep native imports lazy. Install just the selected extra (`qt6`, `tk` or `appkit`) for its matching `pyrolyze-*` backend. Applications and plugin bodies can depend on the chosen UI libraries. Existing members need no dependency back to Gryth.

### Composition and discovery

Start with explicit imports and an ordered list of plugin factories. Optionally enumerate installed distributions with `importlib.metadata.entry_points(group="gryth.plugins")`. Listing metadata must not import plugins. The composition root selects an allowlist of distribution, entry name and supported version before `load()`. Both routes call the same factory with a shared key catalogue. No directory scan or import-time desktop mutation. In-process code is trusted and has process privileges.

| Owner | Responsibility |
|---|---|
| Proposed `gryth` package | Typed plugin keys, immutable declarations, links, commands, validation and graph bindings. No toolkit imports. |
| Application | Own Grok, stores, backend selection, approved plugins, navigation, role-to-region map and debug policy. Supply a primary workspace chooser before a document exists. |
| Proposed `gryth_pyrolyze` container | Own registry atom, command routing, document and tab lifetimes, Workbench and native adapters. Use one registry per running desk. |
| Plugin | Export declarations and factories for root and per-tab taps. Provide PyRolyze bodies for supported backends. Keep widgets and subscriptions out of registration. |

[GripRegistry][key] keys identify values. The **plugin registry** is a separate reactive value keyed by `Grip[Plugin]`. Publish fresh, read-only maps and frozen descriptors through a [GRIP atom][atom]. Derive launchers and shortcuts from one revision. Validate API version, namespaced IDs, supported views, field codecs and conflicting contributions before registering root taps. Roll back partial registration. Reject duplicate tool or command IDs with both owners named. Require explicit same-key replacement after dependants retire. This deliberately tightens TypeScript collision handling.

### Author sketch

Proposed names below are illustrative. `keys.plugin` interns a typed key in the host catalogue. `views` maps backend IDs to transformed components. `document_field`, `outline_taps` and `outline_views` are supplied by the app or plugin.

```python
from gryth import Command, Plugin, Tool, ToolLink

def outline_plugin(keys):
    return Plugin(
        key=keys.plugin("example.outline"), api_version=2,
        tools={"example.outline.tree": Tool(
            label="Outline", role="browser", default_size=(300, 480),
            views=outline_views, link_fields=(document_field,),
            tab_taps=outline_taps,
        )},
        commands={"example.outline.open": Command(
            label="Open outline", hotkey="Mod+Shift+O",
            enabled=lambda state: state.document_id is not None,
            run=lambda invocation: invocation.open(ToolLink(
                "example.outline.tree", {"document": invocation.document_id})),
        )},
    )
```

A body gets one immutable tab argument. This example uses the existing [grip-pyrolyze hooks][hooks] with proposed shared grips and an app-supplied view. Place the component in a `#@pyrolyze` module.

```python
@pyrolyze
def outline(tab):
    document = use_grip(DOCUMENT)
    selected = use_grip(SELECTION)
    select = use_grip(SELECT_ITEM)
    open_wired = use_grip(OPEN_WIRED)
    OutlineView(document=document, selected=selected, on_select=select,
                on_inspect=lambda: open_wired(
                    tab.id, ToolLink("example.inspector.detail", {})) if open_wired else None,
                inspect_enabled=open_wired is not None)
```

`tab_taps(seed)` creates fresh taps once per binding. For example, create `value = create_atom_value_tap(SELECTION, initial=None)` and advertise a guarded setter under `SELECT_ITEM` using a second atom. Python’s atom helper has no TypeScript `handleGrip` option. `invocation.open` resolves the same `OPEN_TOOL` intent as the menu.

`Command.enabled` is a pure predicate on the desk’s immutable invocation state (current document ID or `None`, active tab, read-only flag and permissions). Omission means true, always subject to host authorization. Recompute on GRIP changes for every menu and shortcut. At dispatch resolve the current registration, recheck policy and predicate on a fresh snapshot, and pass that snapshot to the handler. A missing registration, denial or predicate error prevents execution. Report errors without payloads and marshal results to the UI thread. Host shortcuts win. Report conflicting plugin chords, retain clickable commands and respect text editing and modal focus.

### First use and undo

With an installed backend and an application-owned Grok, construct `desk = Desktop(grok, backend="qt6")` and call `desk.configure_navigation(Navigation("Example"))`. Call `registration = desk.add(outline_plugin)`. A failed add rolls back and can be retried with the same call. After selecting a document, `desk.open(ToolLink("example.outline.tree", {"document": "D"}))` returns `Applied(tab_id)` or `Rejected(reason)`. Use `desk.retry(tab_id)` for a restored missing tool after its plugin becomes available. Revalidate and bind a fresh session, retaining the durable key. On failure keep the placeholder. Return a float via the window close control. Use `desk.close(tab_id)` for logical closure and `await desk.remove(registration)` to withdraw that registration after retirement. A stale registration cannot remove its successor.

### Open, mount and retire

1. **Open.** A `ToolLink(tool_id, params)` carries a stable namespaced ID and a bounded, versioned JSON object. Validate fields, defaults and document access, then copy the payload. Never deserialize code, widget references, credentials or grip handles. Each open creates a fresh view. A separate `reveal(tab_id)` selects an existing one. Unknown restored tools retain their record in a removable, retryable missing-tool page. Reject malformed new requests before mutation.
2. **Bind.** Map role to a valid region and call [Workbench.open][work] with the descriptor. Allocate a durable tab key for saved records. Map it to the workbench-local integer `BindRequest.tab_id` for this run. Hold a strong reference to `main.get_or_create_matching_context(context_name)` in `TabBinding.context` because the [named cache][ctx] is weak. Build `context_name` from a unique desk lifetime, durable key and fresh binding generation. Never reuse a context on retry or restore. Register seeds on its home context. Return `TabBinding(label, ToolBody, context=session, release=session.close)`. Undo all partial work on bind failure. Handle `Rejected` without publishing a phantom record.
3. **Present.** Install the caller-owned Grok once per store via `install_grip_session`. Inside `ToolBody`, use `with app_context_override[GRIP_CONTEXT_KEY](session.context)` around the selected component. [WorkbenchView][view] keys content by tab ID. Advertise one current mount per tab and a `FloatingOutlet`. Keep the workbench above navigation switches. The [shared demo][shared], [Qt][qt], [Tk][tk] and [AppKit][appkit] surfaces show the split. Target transactional rendering first. AppKit’s demo uses private pane helpers. Prefer public DockedTabs and FloatingTab, and test any missing adapter capability separately.
4. **Move.** Use `select`, `move`, `split`, `detach` and `request_window_close`. Closing a floating window returns its tab home. Preserve the same binding, document reference and local taps across all placements. Put drafts, selection and zoom there whenever native remount could lose them. Logical state commits independently of optional motion.
5. **Retire.** On logical close fence writes and async completions immediately. Magic Tabs invokes `release` after presentation holds drain and the removal has rendered or the view has detached. Unsubscribe, unlink source edges, cancel work, unregister owned taps and drop references exactly once. A source document stays open until explicitly closed. Track each acquired binding until its release finishes, including logically closed tabs. On plugin removal disable new dispatch, disconnect followers and retire that plugin’s tabs. Await their releases before unregistering required root taps and removing the entry.

**Shutdown.** `await desk.shutdown()` stops admissions, invalidates outstanding work and requests `Workbench.dispose()`. Its return can precede the last release. Keep the UI loop running to drain mounted and floating presentations. Wait for all tracked bindings, including pending retirements, before dropping roots and reporting completion to the application. Only then may the application close its Grok. If cleanup stalls or fails, report the outstanding owners, keep required services available and withhold successful completion.

### Communication and persistence

| Direction or scope | Contract |
|---|---|
| Shell → tab | Seed tool ID, validated params, source reference and read-only state. Publish focus and placement from the current arrangement and native focus events. |
| Tab → shell | Resolve open, wire, reveal and command handles in context. Publish status and title for chrome. Start with the binding’s static tab label. Live native header renaming needs an adapter decision. |
| Document and environment | Document producers live above all views. Keep user appearance and sidebar width separate from document content. |
| Session and instance | Save versioned records with durable tab key, tool ID, params, optional source key and layout. Rebuild runtime IDs on restore. Keep gestures, native focus, tasks and handles local. |

The tab record owns declared link fields. Retarget by patching only those atoms. Validate writes back through the same reducer and skip equal values. Keep other seeds intact. For a wired inspector, add the source home as a parent and omit inherited local atoms. Reject cycles and cross-Grok edges. Share only intended grips via a projection context when a full parent would expose unrelated capabilities. Pinning copies the current destination into owned fields and unlinks. A disappearing source leaves a disconnected inspector with a reconnect action.

**Routing.** Before committing any retarget, rewire, pin or disconnect, advance the routing generation of every affected binding, including downstream followers. Also invalidate it on source loss or close. Capture binding generation, routing generation and document revision when queuing work. On delivery check all three against the live authorized destination before writing. Preserve unrelated instance state. A rejected route must leave the previous connection usable.

**Restore.** Before any binding or tap creation, preflight the whole candidate snapshot. Require unique durable keys, unambiguous source references and an acyclic wiring graph. Reject the entire candidate on duplicate keys or ambiguous edges, keeping the running desk untouched. Represent absent sources as disconnected. Restore valid records first, then connect edges.

## Left menu and debug panel

**Observed.** [Desktop][desk] uses a replacement Navigation only in application mode, which also requires Content. [Chopstitch][boot] supplies both. Debug temporarily restores the stock left rail. Gryth allows it by default. [Chopstitch boot][boot] gates it on development builds. Its [menu][nav] opens a [modal dialog][menu] and sets both sidebar-open and debug flags. The stock rail starts at 200 CSS pixels and clamps drag width to 150–420.

Configure the brand and native shell before mounting. Plugins supply menu and rail rows through GRIP. The stock rail returns when the last contributor retires. Keep navigation mode, rail expansion and width separate. Compute debug visibility from host permission and request. Ignore saved debug requests when disabled and omit developer services from release composition.

- **Application mode.** A labelled upper-left Menu button opens an owned dialog or modal overlay without shrinking the work area. Group project actions, open workspaces, reopen panels, new view, layout reset, settings and help. Show current workspace, unavailable reasons and optional developer contributions. Use the same intents as the launcher. Close on activation, Escape or outside dismissal. Confine keyboard focus, block underlying input and restore the invoker unless the action explicitly transfers focus.
- **Debug mode.** “Show Gryth debug panel” closes the dialog and expands a docked left sidebar. Resize the remaining workbench with a keyboard-operable splitter. Start with the web limits in logical units, adjusting for text scale and minimum content width. Collapse to a narrow rail. Keep labelled Expand and Return to application controls available even collapsed. On return restore the original navigation, focus and previous width. Never rebuild the desk.
- **Developer controls.** Include tools, commands, workspace and window lists plus optional plugin health, selected-tab context, source links, redacted GRIP values and errors. Separate read-only inspection from explicit retry, reconnect and layout reset. Require permission in the action handlers. Protect sensitive values and avoid retaining inspected tabs. Provide accessible names, expanded state, visible focus, keyboard equivalents and reduced-motion behaviour on all backends.

## Settings plugin and theme parity

**Member amendment · after the original design review.** Include the stock Gryth Settings experience in the Python desktop. The references below describe source behaviour. The native plugin and visual comparisons are proposed work.

### Reference and ownership

Gryth [registers][settings-index] a regular `settings` tool titled **Settings**, role `crew`, default size 460 × 440, with full chrome. Match the [stock editor][settings-settings] and [its styles][settings-css], rather than Chopstitch’s [replacement][cp]. The desktop defines appearance grips. The plugin supplies [local producers][settings-taps] or a composition can supply a user-backed provider. The [editor’s identity and session hints][settings-grips] are separate from appearance.

In `pyrolyze-gryth`, ship a first-party Settings plugin using the same registration and binding path as Outline. Use `gryth.settings` as the canonical tool ID and translate the legacy `settings` link at ingress. The left menu’s **Settings** action reveals an existing Settings tab or opens one. Explicit opens can still create another view. Dock, split, float and return it like any other tool.

Give the application one appearance provider per composition, selected at composition. Register the plugin’s local taps once above tab contexts by default. An application can register a writable `APPEARANCE` atom in GRIP before desktop construction. When GRIP resolves one, derive individual fields from it and leave registration, persistence and teardown to the application. Keep values and guarded write handles separate. All open Settings views, menus, debug sidebar, tabs, drop indicators, floating windows and participating tool bodies consume the same live revision. Apply each edit immediately without Apply, remounting, changing focus or losing drafts. Closing Settings releases only view subscriptions. Without producers, render defaults and disable unavailable edits. In read-only mode disable **every** edit and reset, and reject stale writes at the handle.

### Visual and interaction contract

Use a scrollable single column with [0.9 rem outer padding][settings-deskcss]. Preserve this order, labels and grouping. Treat CSS sizes as logical reference units at 100% and convert once for native DPI.

1. **Display** — two aligned rows with label, minus button, right-aligned tabular value and plus button. **Scale** starts at 100%, steps by 5 percentage points and clamps to 70–150%. **Font scale** starts at 10, steps by 0.5 and clamps to 5–15. Show integers without a decimal. [Desktop][desk] scales the whole UI separately from a 15 px base font multiplied by `font_scale / 10`. Recompute native geometry and pointer targets for UI zoom. Font scale changes typography independently.
2. **Theme** — two equal columns, half-rem gaps, row-major preset order below. Each transparent, left-aligned card has 0.4 rem padding, a 6 px corner radius and a faint foreground border. Draw a 52 × 34 preview with the candidate canvas colour, a 28 × 20 window inset 6 px from the top left showing **Aa** in candidate text, and a 10 px accent dot at bottom right. Use an accent border plus 1 px outer ring on selection. Keep keyboard focus distinct, expose the selected state to assistive technology and support pointer, Space and Enter.
3. **Wallpaper** — muted explanatory text, **Use the theme’s wallpaper** checked initially and a full-width custom image URL input, initially empty. A custom URL takes precedence even when unchecked. Clearing it restores the scheme image if enabled, otherwise the plain canvas. Match the [single wide image][settings-wall] panning across desktops, stationary on one. Supply approved light and dark assets. Validate custom HTTPS sources under host policy, load off the UI thread, discard superseded results and show an inline failure with a usable fallback.
4. **Desk** — explain actual local or user/session persistence. Show the session link only when available. End with **Reset layout**, a subtle outlined button with accent hover. Invoke the [desktop reset intent][tap]. The plugin must never independently reset the five controls.

**Reset scope.** Match the active Gryth composition. State the scope in the Desk hint before the user acts.

- **Local desk (default).** Gryth includes appearance by default. The [browser store][settings-layout] stops pending saves, clears that entry’s desk and reloads. Python should cancel pending writes, clear the same logical record and reopen the initial desk with default layout **and** appearance (Graphite Light, 100%, 10, themed wallpaper on, URL empty). Keep document data outside this reset.
- **Separate appearance.** With `persistAppearance=false`, the desk record excludes appearance. Reset the layout only. The [shared session composition][settings-sessiondesk] selects this policy. Its [session layout][settings-session] applies setup defaults and publishes the resulting change without a browser reload. Preserve the independently owned user appearance. This describes the future session path, without requiring remote replication in the first proof.
- **Unavailable storage.** The stock local adapter returns a no-op reset when there is no store. Reflect that limitation and report failures without claiming persistence. Verify actual restart, pending writes, unsaved draft handling and any host-specific reset override against the chosen composition before claiming runtime parity. Do not silently discard unsaved edits.

Use these [Gryth presets][settings-themes] exactly. Derive borders and tints from foreground. Default to Graphite Light on a missing or unknown ID.

| ID | Label | Scheme | Canvas | Panel | Window | Text | Accent |
|---|---|---|---|---|---|---|---|
| `light` | Graphite Light | light | `#e6e7ea` | `#dcdee3` | `#f5f6f8` | `#2b2e33` | `#4f7fe0` |
| `dark` | Graphite Dark | dark | `#1f2125` | `#26282d` | `#2c2f34` | `#d6d8dd` | `#6f9bff` |
| `nord` | Nord | dark | `#2e3440` | `#353c4a` | `#3b4252` | `#e5e9f0` | `#88c0d0` |
| `solar` | Solarized Light | light | `#eee8d5` | `#e4ddc4` | `#fdf6e3` | `#586e75` | `#268bd2` |

### Python support and acceptance

[Appearance and Theme][settings-appear] model opt-in panel roles. The demo [registers an atom][settings-runtime] for [Ocean and Plum][settings-presets]. [Qt][settings-pq] uses scoped style sheets, [Tk][settings-pt] sets widget colours and fonts with an Aqua button exception, and [AppKit][settings-pa] paints boxes and retains native buttons. [Unified context keys][settings-unified] require explicit consumption. These provide building blocks. Add the five desktop colours, scheme, scaling and wallpaper in Gryth, translating into existing panel roles where applicable. Render previews in each Gryth adapter with native input and accessibility. Allow platform-specific system chrome and font rasterization.

Keep the two-plugin proof below. Add a separate Settings integration fixture on each backend before claiming parity.

- Compare captures against the pinned web editor at the reference size for every preset, selected and focused cards, spacing and scroll order. Verify token values and accessible names. Repeat at high DPI and both scale limits with reachable controls and accurate hit targets.
- Open docked and floating copies. Change each setting from either copy and from a GRIP handle. Assert one shared update, preserved selection and no feedback loop. Test read-only transitions, missing handles and unload with a pending image.
- Check custom URL precedence, clear, failure and stale completion, switching schemes, reopening, local restart, unavailable storage and layout reset. Assert local reset restores all five defaults even with a queued save. In a separate-provider fixture assert layout reset preserves all five custom values. Check no-store reset and truthful scope text.

## Proof and acceptance

Build **Outline** and **Inspector** as separate trusted packages over one in-memory document. Run an integration fixture against each native surface and a headless graph fixture for ownership failures.

| Exercise | Pass condition |
|---|---|
| Clean install of the proposed distribution with one backend extra | Author imports work without loading a toolkit. Host loads only its selected adapter. No existing member imports Gryth. |
| Outline and Help by menu and shortcut before selection, after selection and after closure | Help stays enabled. Outline runs only with a document. A queued shortcut after closure cannot invoke it. |
| Navigation alone and navigation with content | Python uses full navigation for both. Allowed debug temporarily replaces either and Return restores it. |
| Queue A, rewire to B at the same revision, deliver A | Stale result ignored, B still usable and local draft unchanged. Repeat for retarget, pin and disconnect. |
| Restore two records with one durable key plus a follower | Reject before seeding. No ambiguous edges, shared state or residual registrations. |
| Hold a floating presentation during shutdown, then release it | No early root removal or Grok closure. Release once, remove roots, complete shutdown, then close Grok. |
| Boot with one plugin, add the other, then attempt a collision | Launchers and commands update once per successful publication. No partial taps, duplicate shortcuts or imports from chrome. |
| Open Outline twice and wire Inspector to A | A and B share document edits and retain separate selections. Inspector follows A, then B after rewiring. Pin stops following. Cycles fail cleanly. |
| Retarget, split, float, return, restore | One tap factory call per live binding. Correct selection, draft and document survive placement. A fresh session restores declared fields and edges without transient state. |
| Switch menu → debug → collapse → application | Keyboard and pointer work, focus returns, layout survives. Release mode cannot activate debug via saved state or commands. |
| Fail a factory, lose a source, close during pending work, unload | Other tools remain usable. Errors identify plugin, tool and operation without payloads. No stale callbacks, subscriptions or double releases. |

**Open questions**

Which live title and focus changes warrant a public Magic Tabs extension? Which controls can share a portable view across all three toolkits? Which session schema and migration policy should ship after the in-memory proof? Validate these before promising persisted layouts or direct-mode parity.

[doc]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/dev-docs/GrythPluginContract.md
[reg]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/plugin-api/src/registry.ts
[co]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/src/compose.tsx
[pl]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/src/plugins/index.ts
[b]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/src/boot.tsx
[gt]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/src/taps.ts
[cmd]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/plugin-api/src/commands.ts
[desk]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/desktop/src/Desktop.tsx
[gr]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/plugin-api/src/grips.ts
[main]: https://github.com/owebeeone/chopstitch-ui/blob/ba1b2381edd537b91fa31bcc54e5b90cba3bb948/src/main.tsx
[boot]: https://github.com/owebeeone/chopstitch-ui/blob/ba1b2381edd537b91fa31bcc54e5b90cba3bb948/src/boot.tsx
[cp]: https://github.com/owebeeone/chopstitch-ui/blob/ba1b2381edd537b91fa31bcc54e5b90cba3bb948/src/plugin.ts
[ids]: https://github.com/owebeeone/chopstitch-ui/blob/ba1b2381edd537b91fa31bcc54e5b90cba3bb948/src/toolIds.ts
[guided]: https://github.com/owebeeone/chopstitch-ui/blob/ba1b2381edd537b91fa31bcc54e5b90cba3bb948/src/tools/GuidedTour.tsx
[nav]: https://github.com/owebeeone/chopstitch-ui/blob/ba1b2381edd537b91fa31bcc54e5b90cba3bb948/src/tools/ApplicationNavigation.tsx
[tap]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/desktop/src/taps.desktop.ts
[win]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/desktop/src/Window.tsx
[tabs]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/desktop/src/tabContexts.ts
[tb]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/desktop/src/ToolBody.tsx
[ct]: https://github.com/owebeeone/chopstitch-ui/blob/ba1b2381edd537b91fa31bcc54e5b90cba3bb948/src/taps.ts
[cv]: https://github.com/owebeeone/chopstitch-ui/blob/ba1b2381edd537b91fa31bcc54e5b90cba3bb948/src/tools/LayoutCanvas.tsx
[key]: https://github.com/owebeeone/grip-py/blob/f14b3a7b72218a0ff26300edff8db34d5a5ebbed/src/grip_core/core/grip.py
[atom]: https://github.com/owebeeone/grip-py/blob/f14b3a7b72218a0ff26300edff8db34d5a5ebbed/src/grip_core/core/atom_tap.py
[hooks]: https://github.com/owebeeone/grip-pyrolyze/blob/6bb885a2a9273ac274565eceaca1a0ec4c13b095/src/grip_pyrolyze/core.py
[work]: https://github.com/owebeeone/pyrolyze/blob/39c320bc12101ed5a3b916304271cdd475a81286/src/pyrolyze/magic_tabs/_workbench.py
[ctx]: https://github.com/owebeeone/grip-py/blob/f14b3a7b72218a0ff26300edff8db34d5a5ebbed/src/grip_core/core/context.py
[view]: https://github.com/owebeeone/pyrolyze/blob/39c320bc12101ed5a3b916304271cdd475a81286/src/pyrolyze/magic_tabs/_view.py
[shared]: https://github.com/owebeeone/grip-py-demo/blob/493710d753a0a73ddd5486a3e3f580c104a88ce0/src/grip_pyrolyze_demo/magic_tabs/shared.py
[qt]: https://github.com/owebeeone/grip-py-demo/blob/493710d753a0a73ddd5486a3e3f580c104a88ce0/src/grip_pyrolyze_demo/magic_tabs/qt.py
[tk]: https://github.com/owebeeone/grip-py-demo/blob/493710d753a0a73ddd5486a3e3f580c104a88ce0/src/grip_pyrolyze_demo/magic_tabs/tk.py
[appkit]: https://github.com/owebeeone/grip-py-demo/blob/493710d753a0a73ddd5486a3e3f580c104a88ce0/src/grip_pyrolyze_demo/magic_tabs/appkit.py
[menu]: https://github.com/owebeeone/chopstitch-ui/blob/ba1b2381edd537b91fa31bcc54e5b90cba3bb948/src/tools/menuBinding.ts
[settings-index]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/plugins/settings/src/index.ts
[settings-settings]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/plugins/settings/src/Settings.tsx
[settings-css]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/plugins/settings/src/settings.css
[settings-taps]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/plugins/settings/src/taps.ts
[settings-grips]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/plugins/settings/src/grips.ts
[settings-deskcss]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/desktop/src/desktop.css
[settings-wall]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/desktop/src/wallpaper.ts
[settings-layout]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/desktop/src/layoutStorageTap.ts
[settings-themes]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/desktop/src/themes.ts
[settings-appear]: https://github.com/owebeeone/grip-pyrolyze/blob/6bb885a2a9273ac274565eceaca1a0ec4c13b095/src/grip_pyrolyze/appearance.py
[settings-runtime]: https://github.com/owebeeone/grip-py-demo/blob/493710d753a0a73ddd5486a3e3f580c104a88ce0/src/grip_pyrolyze_demo/demo_runtime.py
[settings-presets]: https://github.com/owebeeone/grip-py-demo/blob/493710d753a0a73ddd5486a3e3f580c104a88ce0/src/grip_pyrolyze_demo/panel_theme.py
[settings-pq]: https://github.com/owebeeone/grip-py-demo/blob/493710d753a0a73ddd5486a3e3f580c104a88ce0/src/grip_pyrolyze_demo/panel_widgets.py
[settings-pt]: https://github.com/owebeeone/grip-py-demo/blob/493710d753a0a73ddd5486a3e3f580c104a88ce0/src/grip_pyrolyze_tk_demo/panel_widgets.py
[settings-pa]: https://github.com/owebeeone/grip-py-demo/blob/493710d753a0a73ddd5486a3e3f580c104a88ce0/src/grip_pyrolyze_appkit_demo/panel_widgets.py
[settings-unified]: https://github.com/owebeeone/pyrolyze/blob/39c320bc12101ed5a3b916304271cdd475a81286/src/pyrolyze/unified/context_keys.py
[settings-sessiondesk]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/plugins/settings/src/sessionDesk.ts
[settings-session]: https://github.com/owebeeone/gryth-ui/blob/26bbbe41640d504df32ba4896fd5b93dc9e9750c/packages/desktop/src/sessionLayout.ts
