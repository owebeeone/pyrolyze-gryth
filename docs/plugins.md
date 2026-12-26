# Gryth plugin contract and discovery protocol

This specification describes the Python implementation in pyrolyze-gryth 0.1.1. **Must** marks a requirement for interoperable plugins. **Should** marks guidance. Some obligations, such as avoiding import side effects, depend on the author. See the [contract types](../src/gryth/__init__.py) and [host](../src/gryth_pyrolyze/__init__.py).

## Three independent versions

| Identifier | Current example | Meaning |
|---|---|---|
| Distribution version | `0.1.1` | Installed package release used in the host allowlist |
| `Plugin.api_version` | `2` | Registration contract accepted by the host |
| `ToolLink.version` | `1` | Format of an open request or stored link |

A distribution can expose several factories. A factory supplies one plugin. A plugin can contribute several tools and commands. A tool can have many open tabs. Use a stable tool ID for saved links and a tab ID for one live instance. A title is display text.

## Publish a factory

The public entry point must resolve to a synchronous callable with the shape `plugin(keys: Keys) -> Plugin`. Import the contracts from `gryth`. Return a descriptor without opening windows or registering globally. For example, a command-only plugin can open the separately registered Outline tool.

```python
from gryth import Command, Keys, Plugin, ToolLink

def plugin(keys: Keys) -> Plugin:
    return Plugin(
        key=keys.plugin("notes.actions"),
        api_version=2,
        commands={
            "notes.actions.browse": Command(
                label="Browse notes",
                enabled=lambda state: state.document_id is not None,
                run=lambda state: state.open(ToolLink(
                    "example.outline.tree", {"document": state.document_id}
                )),
            )
        },
    )
```

If the factory is exported from the Python module `notes_actions`, add this table to the distribution's pyproject.toml and install it into the host interpreter.

```toml
[project.entry-points."gryth.plugins"]
browse = "notes_actions:plugin"
```

For a complete standalone tool see the [Outline manifest](../examples/outline/pyproject.toml), [import hook setup](../examples/outline/outline/__init__.py) and [factory and view](../examples/outline/outline/_plugin.py). Load PyRolyze before importing a decorated view module so its source transformation runs.

## Discover, approve, load, register

1. **Discover.** `gryth.discover()` enumerates installed entry points in `gryth.plugins` through Python package metadata. It returns a sorted tuple of `(distribution name, entry name, distribution version)` triples, omitting entries without a distribution. Listing does not load targets. Duplicate triples remain visible. There is no plugin directory scan.
2. **Approve.** The application must supply its own allowlist of exact triples. Comparison uses the strings returned by metadata, including case. Do not construct the allowlist from discovery results. Updating a package version requires a fresh approval.
3. **Load.** `load(identity, allow=approved)` raises `PermissionError` before lookup for an unapproved identity. It enumerates again and requires exactly one match. Zero or multiple matches raise `ValueError`. A unique match loads the target and returns it without calling the factory. Import and attribute errors can propagate.
4. **Register.** `registration = desk.add(factory)` calls the factory with this desk's keys, validates the descriptor, installs root taps and publishes the registry. Keep the returned registration for removal. An application that imports a trusted factory explicitly starts at this step and assumes responsibility for trust itself.

**Trust boundary.** Loading executes Python with the application's privileges. An identity match does not authenticate package contents. Control the installation environment and verify package provenance separately. Command permissions govern application actions and cannot isolate plugin code. Desktop providers use a different group, `pyrolyze.desktop`.

### Check an installed pair without a GUI

Install both examples as described in the [README](../README.md#verification-and-boundaries). Run this in the same environment. Both plugins are required here, so a missing installation fails visibly.

```python
import asyncio
from gryth import ToolLink, discover, load
from gryth_pyrolyze import Desktop
from pyrolyze.magic_tabs import Applied

approved = {
    ("gryth-example-outline", "outline", "0.1.0"),
    ("gryth-example-inspector", "inspector", "0.1.0"),
}
missing = approved.difference(discover())
if missing:
    raise RuntimeError(f"Missing approved plugins: {missing}")

desk = Desktop(backend="qt6")
try:
    for identity in sorted(approved):
        desk.add(load(identity, allow=approved))
    desk.document("notes")
    source = desk.open(ToolLink("example.outline.tree", {"document": "notes"}))
    assert isinstance(source, Applied), source
    detail = desk.open_wired(source.tab_id, ToolLink("example.inspector.detail"))
    assert isinstance(detail, Applied), detail
    assert desk.pin(detail.tab_id)
finally:
    asyncio.run(desk.shutdown())
```

## Registration rules

| Contribution | Required behavior |
|---|---|
| Plugin key | Obtain it from the supplied `keys.plugin(name)`. The host checks object identity and rejects duplicate owners. |
| IDs | Plugin, tool and command IDs must fully match `[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+`. Tool IDs must be unique among tools, command IDs among commands, including retiring owners. Labels must contain visible text. |
| `Plugin.root_taps(keys)` | Return an iterable of desk-level taps. Defaults to empty. The host unwinds registrations if installation fails. |
| `Tool(label, views)` | Map backend names to transformed PyRolyze components taking a tab. An exact entry wins over `"*"`. Use `all_views(component)` for a portable view. The selected backend must resolve at registration. |
| Tool options | `role` defaults to `"main"`, `default_size` to `(460, 440)`. The application maps roles to panes. `tab_taps(seed)` supplies instance state. `link_fields` declares inputs and `exports` lists grips available to followers. |
| `Command(label, run)` | Supply synchronous `run(invocation)` and optionally `enabled(invocation)`, `writes`, `permission` and a string `hotkey`. Duplicate shortcuts produce a diagnostic. |

Subscribe to `EFFECTIVE_ACCESS` for the current desk policy or `READ_ONLY` for the write restriction. Only the application can provide `ACCESS` on the graph’s main home context. Plugins must not publish access keys.

An invocation supplies `document_id`, `active` (tab ID or None), `read_only`, `permissions` and `open`. Dispatch checks eligibility again, including shutdown, write access, required permission and the enabled predicate. Return `False` or a rejected open result to signal refusal. Commands should declare writes and the underlying operation should enforce access too.

## Opening and connecting tools

Use `desk.open(ToolLink(tool_id, params))`. Check for `Applied` before reading `tab_id`. Invalid links yield `Rejected`. Params must be a string-keyed JSON object. The host round-trips it through JSON with non-finite numbers disabled and limits the serialized string to 16,384 characters. Unknown fields, missing required values, failed validators and inaccessible documents are rejected. Preserve stable identifiers rather than native widgets in links.

Each `LinkField(name, grip, validate, inherited=False, required=False)` must have a nonempty name and callable validator. Names and grips must each be unique within a tool. Normal opens validate supplied fields directly. A wired open obtains inherited fields from a live source instead. The source must export every inherited grip, even optional ones. A required value cannot be absent. Other values must pass the receiving validator.

[Inspector](../examples/inspector/inspector/_plugin.py) follows Outline's document and selection. Use `desk.wire(sink_id, source_id)` to change sources. Cycles are refused. Pinning snapshots inherited values into the link and disconnects the source. Read-only desks refuse retargeting. Use the host's `RETARGET` operation for parameter changes.

## Ownership and shutdown

- Keep shared producers in root taps and per-instance state in tab taps. Subscribe with `use_grip` in reactive components. Guard synchronous writes with `seed.guard`.
- Create a fresh [UI delivery guard](../README.md#host-managed-behavior) on the UI thread before starting each background request. The host discards obsolete routes. Authors handle cancellation and ordering within one unchanged route.
- Gryth owns floating captions and docking. A native view can remount while its binding survives. Closing a tab releases that instance without unregistering its plugin.
- To unload, await `desk.remove(registration)` while the GUI loop can still release presentations. The host withdraws contributions before releasing resources. Treat timeout or cleanup errors as failed removal. For final shutdown follow the [application lifecycle](../README.md#compose-an-application).
