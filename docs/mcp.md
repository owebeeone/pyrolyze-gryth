# Desktop MCP

Install the `mcp` extra alongside the desired desktop provider. A desktop with
no configuration has no service or MCP section. A configured desktop also
starts off. Its standard Settings page can start and stop a local listener
without restarting the application. The user's choice is not persisted.
The SDK loads only when starting a service. If it is missing, Settings names
the `extra` to install. Set `help_url` in `MCPConfig` to an HTTPS page to add a
button that opens your installation instructions.

## Application setup

This example uses a dedicated directory under the user's home. Choose a
directory owned by the user, private to this application. The application name
identifies the server. A friendly instance name describes one running desktop.

```python
from pathlib import Path
from gryth_pyrolyze import Desktop
from gryth_pyrolyze.components import settings_plugin
from gryth_pyrolyze.mcp import DesktopMCP, MCPConfig

directory = Path.home() / ".notes" / "sessions"
desk = Desktop()
DesktopMCP(desk, MCPConfig(
    name="Notes", directory=directory, instance_name="Work",
    scope="Clients can read the notebook label, inspect GRIP topology and change the theme.",
))
desk.add(settings_plugin)

def install(server, desk, ui):
    @server.tool()
    async def notebook_label() -> str:
        """Read the current notebook label."""
        return await ui(lambda: desk.workspace.get())

desk.mcp.register(install)
```

Mount and run the desktop normally. Custom settings views should subscribe
to `use_grip(keys.MCP_STATUS)` and pass its value as `mcp_status=` to
`settings_form`. Status contains enabled, busy and a public message. Actual
connections drive the caption indicator on providers supporting it.

## Tool permissions

The built-ins are `list_themes`, `get_theme`, `set_theme` and `grip_graph`.
Theme changes respect read-only mode. Graph output contains topology without
grip values. Identifiers can still reveal information about the application.
GUI commands, files and plugin tools are never published automatically.

Only register trusted installers. They execute in the application process
with its privileges. Declare the scope in Settings and check permissions in
each tool, including read-only restrictions on changes. Keep launch permissions
in application code. Avoid returning secrets or including them in exceptions.
Use asynchronous handlers and route all desktop access through
`await ui(sync_callable)`. The callback runs on the desktop queue and checks
that the request still belongs to an enabled service. Queued work can time
out after 30 seconds. Started operations run to completion.

Register before starting. For a plugin, pass the registration returned by
`desk.add` as `desk.mcp.register(install, owner=registration)`. Removal
withdraws its installer and stops the existing service. Restart to publish
the remaining catalogue. Duplicate installers and tool names are rejected.

## Transports and discovery

* For a dedicated child process, call `desk.mcp.start_stdio(on_exit=desk.stop)`
  after mounting and before running the event loop. Supply the application's
  actual quit callback when the provider uses a different exit hook. Reserve
  standard output for MCP. Settings pauses and resumes tool access on the
  existing connection. No discovery record or network listener is created.
* For HTTP, Settings and `desk.mcp.start()` both open an ephemeral loopback
  port. Requests require the exact loopback Host, no Origin header and bearer
  authorization. Never expose the listener through a proxy. Both start methods
  return whether startup was launched. Check `desk.mcp.status.get()` after
  startup completes. Close the service before destroying UI resources.
  The host and desktop shutdown paths also close it.
* Before starting, `desk.mcp.configure(instance_name="Work", metadata={"kind": "notes"})`
  sets public discovery information. Use only non-sensitive JSON data.
  A separately supplied `token=` must be a random URL-safe string of at
  least 32 characters and is never saved by Gryth. An omitted token on a
  fresh desktop generates a new per-listener credential. Same-user processes
  can retrieve it with `local_token(directory, instance_id)`. Consider those
  processes trusted. Local credentials use private file permissions on POSIX
  and user-bound DPAPI on Windows.
* Import `discover` and `local_token` from `gryth_pyrolyze.mcp_registry`.
  `list(discover(directory, instance_name="Work"))` filters by exact name.
  Omit the filter to list the directory. Multiple instances can share a
  name. Choose a unique `instance_id` before connecting. Records also include
  pid, endpoint, start time and metadata. Runtime IDs determine filenames.
  Clean shutdown removes the record and credential. Discovery reaps abandoned
  records only when it acquires their corresponding lock.

## Opt in to workspace tools

An application can register the workspace extension before starting its
service. Describe the permissions in `MCPConfig.scope`, including any
application-window contents the client can capture.

```python
from functools import partial
from gryth_pyrolyze.mcp_workspace import Button, install as install_workspace

def buttons(tab):
    if tab.tool_id == "notes.outline":
        yield Button("refresh", "Refresh", True, refresh_outline)

desk.mcp.register(partial(install_workspace, buttons=buttons, snapshots=True))
```

Here `refresh_outline` is the application's existing callback. Resolve current
controls on every call and expose only actions that are safe for this client.
Omitting `buttons` keeps both button tools unavailable. A `describe(tab)`
callback can optionally add a JSON-safe application context to each tab.

`inspect_workspace` returns tab IDs, titles, tool IDs, the layout tree, region
selections and floating home regions. `manage_tab` supports focus, detach,
dock, move and split. Use a returned revision to guard against layout changes.
`list_buttons` and `press_button` resolve actions for selected or detached tabs
on the desktop thread. Read-only mode blocks changes. With `snapshots=True`,
Qt6 also provides `capture_window` for the main or a specified detached window.
The extension never captures the operating system desktop.
