"""Opt-in Gryth MCP service. Importing the desktop never imports the MCP SDK."""

import asyncio
from collections.abc import Callable
from concurrent.futures import Future
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from secrets import compare_digest, token_urlsafe
import socket
from threading import Event, Thread
from typing import Any

MIN_GLOW = 1.0  # seconds the window shows a connection, however brief


@dataclass(frozen=True, kw_only=True)
class MCPConfig:
    name: str
    directory: Path
    instance_name: str
    scope: str = "Connected clients can inspect GRIP topology and read or change the desktop theme."
    label: str = "Enable MCP for this desktop"
    extra: str = "pyrolyze-gryth"
    help_url: str = ""

    def __post_init__(self):
        from .mcp_registry import validate_name

        validate_name(self.name)
        validate_name(self.instance_name)
        if self.help_url and not self.help_url.startswith("https://"):
            raise ValueError("MCP help URL must use HTTPS")
        object.__setattr__(self, "directory", Path(self.directory).absolute())


class DesktopMCP:
    """Configure, register and start on the desktop thread. One listener per desk."""

    def __init__(self, desk, config):
        from grip_core import create_atom_value_tap
        from .binding import register

        if desk.mcp is not None or desk.host is not None or desk.stopping:
            raise RuntimeError("install one MCP service before mount")
        self.desk, self.config = desk, config
        self.status = register(desk.stack, desk.home, create_atom_value_tap(
            desk.keys.MCP_STATUS, initial=(False, False, "Off")))
        self.instance_name = config.instance_name
        self.metadata = {}
        self._token = ""
        self._installers = []
        self.stdio = self.enabled = self.closed = False
        self.setup_required = False
        self.worker = None
        self.sessions = set()
        self.generation = 0
        desk.mcp = self
        desk.retire_listeners.add(self.retire)
        desk.services.callback(self.close)

    def _require_idle(self):
        if self.closed or self.worker is not None:
            raise RuntimeError("Configure MCP only while stopped")

    def configure(self, *, token=None, instance_name=None, metadata=None):
        from .mcp_registry import validate_name

        self._require_idle()
        if instance_name is not None:
            self.instance_name = validate_name(instance_name)
        if metadata is not None:
            self.metadata = dict(metadata)
        if token is not None:
            self._token = token

    def register(self, installer: Callable, *, owner=None):
        """Install explicit tools at server construction, optionally bound to a plugin lifetime."""
        self._require_idle()
        if not callable(installer) or any(fn == installer for fn, _ in self._installers):
            raise ValueError("Invalid or duplicate MCP installer")
        if owner is not None and (owner.retiring or self.desk.plugins.get(owner.plugin.key) is not owner):
            raise ValueError("MCP owner must be a live plugin on this desktop")
        self._installers.append((installer, owner))

    def retire(self, owner):
        if any(reg is owner for _, reg in self._installers):
            self.stop()
            self._installers = [(fn, reg) for fn, reg in self._installers if reg is not owner]

    def _indicator(self):
        if self.desk.host is not None:
            self.desk.host.caption_glow = self.enabled and bool(self.sessions)

    def _session(self, worker, session, connected):
        if self.closed or self.worker is not worker or self._stop.is_set():
            return
        if connected:
            self.sessions.add(session)
        else:
            self.sessions.discard(session)
        self._indicator()

    def toggle(self):
        if self.closed or self.desk.read_only:
            return
        if self.stdio and self.worker is not None and not self._stop.is_set():
            self.enabled = not self.enabled
            self.generation += 1
            self._indicator()
            self.status.set((self.enabled, False, "Standard I/O" if self.enabled else "Tool access paused"))
        elif self.enabled:
            self.stop()
        elif self.worker is None:
            self.start()

    def start(self):
        return self._start(stdio=False)

    def start_stdio(self, *, on_exit=None):
        return self._start(stdio=True, on_exit=on_exit)

    def _start(self, *, stdio, on_exit=None):
        if self.closed or self.worker is not None or self.desk.stopping:
            return False
        if not stdio and self._token and not valid_token(self._token):
            self.status.set((False, False, "Invalid MCP token. Check the launch environment."))
            return False
        self.generation += 1
        self.setup_required = False
        self.stdio = stdio
        stop = self._stop = Event()
        try:
            server = create_server(self.desk, http=not stdio)
        except ImportError:
            self.setup_required = True
            self.status.set((False, False, f"Install the {self.config.extra} mcp extra to enable MCP."))
            return False
        except Exception:
            self.status.set((False, False, "Unable to register MCP tools. Check the application configuration."))
            return False

        def started(endpoint):
            def update():
                if self.worker is worker and self.enabled and not stop.is_set():
                    self.status.set((True, False, endpoint))
            self.desk.delivery.post(update)

        async def run():
            shutdown = asyncio.Event()

            async def monitor():
                while not stop.is_set():
                    await asyncio.sleep(.05)
                shutdown.set()

            watcher = asyncio.create_task(monitor())
            try:
                if stdio:
                    task = asyncio.create_task(server.run_stdio_async())
                    try:
                        await asyncio.wait((task, watcher), return_when=asyncio.FIRST_COMPLETED)
                    finally:
                        if not task.done():
                            task.cancel()
                        await task
                else:
                    await serve_http(server, instance_name=self.instance_name, metadata=self.metadata,
                                     token=(self._token or token_urlsafe(32)).encode(),
                                     directory=self.config.directory, local_secret=not self._token,
                                     shutdown=shutdown, started=started)
            finally:
                watcher.cancel()

        def ended():
            if self.closed or self.worker is not worker:
                return
            self.worker = None
            self.enabled = False
            self.sessions.clear()
            self._indicator()
            message = "Off" if stop.is_set() or stdio else "Local server stopped unexpectedly."
            self.status.set((False, False, message))
            if stdio and on_exit and not stop.is_set():
                on_exit()

        def serve():
            try:
                asyncio.run(run())
            except (Exception, asyncio.CancelledError):
                # Never include request data, headers or launch credentials in diagnostics.
                pass
            finally:
                self.desk.delivery.post(ended)

        worker = self.worker = Thread(target=serve, daemon=True, name=self.config.name + " MCP")
        self.enabled = True
        self.status.set((True, not stdio, "Standard I/O" if stdio else "Starting local server..."))
        worker.start()
        return True

    def stop(self):
        self.enabled = False
        self.generation += 1
        self.sessions.clear()
        self._indicator()
        if self.worker is not None:
            self.status.set((False, True, "Stopping local server..."))
            self._stop.set()

    def close(self):
        if not self.closed:
            self.closed = True
            self.desk.retire_listeners.discard(self.retire)
            self.stop()
            if self.worker is not None:
                self.worker.join(timeout=5)
                if not self.worker.is_alive():
                    self.worker = None
            self.status.set((False, False, "Off"))
            self._token = ""


def valid_token(token):
    return (isinstance(token, str) and len(token) >= 32 and token.isascii()
            and all(c.isalnum() or c in "-_" for c in token))


def create_server(desk, *, http=False):
    """Build one tool catalogue on the UI thread, before starting its transport."""
    from mcp.server.fastmcp import FastMCP
    from threading import current_thread

    control = desk.mcp
    generation = control.generation
    request = ContextVar("gryth_mcp_request")
    names = set()

    @asynccontextmanager
    async def session_lifetime(_server):
        session, worker = object(), current_thread()
        loop = asyncio.get_running_loop()
        visible_until = loop.time() + MIN_GLOW
        desk.delivery.post(lambda: control._session(worker, session, True))
        try:
            yield {}
        finally:
            # If the server stops first, stop() or ended() clears the session instead.
            loop.call_at(visible_until, desk.delivery.post,
                         lambda: control._session(worker, session, False))

    def check(epoch):
        if (not control.enabled or control.closed or desk.stopping or epoch != control.generation
                or (http and epoch != generation)):
            raise ValueError("MCP disabled in Settings")

    class Server(FastMCP):
        def add_tool(self, fn, name=None, **kwargs):
            tool = name or fn.__name__
            if tool in names:
                raise ValueError(f"Duplicate MCP tool: {tool}")
            names.add(tool)
            super().add_tool(fn, name=name, **kwargs)

        async def call_tool(self, name, arguments):
            epoch = control.generation
            check(epoch)
            marker = request.set(epoch)
            try:
                return await super().call_tool(name, arguments)
            finally:
                request.reset(marker)

    server = Server(control.config.name, lifespan=session_lifetime, log_level="WARNING",
                    session_idle_timeout=120 if http else None)

    async def ui(fn):
        epoch = request.get()
        check(epoch)
        result = Future()

        def run():
            if not result.set_running_or_notify_cancel():
                return
            try:
                check(epoch)
                result.set_result(fn())
            except Exception as exc:
                result.set_exception(exc)

        desk.delivery.post(run)
        pending = asyncio.wrap_future(result)
        try:
            return await asyncio.wait_for(asyncio.shield(pending), timeout=30)
        except TimeoutError:
            if result.cancel():
                raise ValueError("Desktop unavailable") from None
            return await pending
        except asyncio.CancelledError:
            result.cancel()
            raise

    _desktop_tools(server, desk, ui)
    for installer, _ in control._installers:
        installer(server, desk, ui)
    return server


def _desktop_tools(server, desk, ui):
    def theme_info(key):
        from gryth_pyrolyze.appearance import THEMES
        palette = THEMES[key]
        return dict(id=key, label=palette.label, scheme=palette.scheme)

    @server.tool()
    async def list_themes() -> list[dict]:
        """List the installed Gryth themes by ID, display label and colour scheme."""
        from gryth_pyrolyze.appearance import THEMES
        return await ui(lambda: [theme_info(key) for key in THEMES])

    @server.tool()
    async def get_theme() -> dict[str, str]:
        """Read the application theme for this desktop window."""
        return await ui(lambda: theme_info(desk.appearance.get().theme))

    @server.tool()
    async def set_theme(theme: str) -> dict[str, str]:
        """Apply a theme ID or full label to this desktop. Saved on normal exit."""
        from gryth_pyrolyze.appearance import THEMES

        def change():
            name = theme.strip().casefold()
            for key, palette in THEMES.items():
                if name in (key.casefold(), palette.label.casefold()):
                    if not desk.update_appearance(theme=key):
                        raise ValueError("Theme changes are disabled")
                    return theme_info(desk.appearance.get().theme)
            raise ValueError("Unknown theme. Choose an ID or label from list_themes.")
        return await ui(change)

    @server.tool()
    async def grip_graph() -> dict[str, Any]:
        """Inspect this desktop's GRIP context and provider topology without values."""
        from grip_core import GraphDumpOptions, GripGraphDumper

        def graph():
            nodes = GripGraphDumper(desk.grok, opts=GraphDumpOptions(include_values=False)).dump().nodes
            return dict(contexts=[dict(id=c.key, parents=[p["ctx"] for p in c.parents])
                                  for c in nodes.contexts],
                        providers=[dict(id=t.key, context=t.publisher_context, grips=list(t.provides_grips))
                                   for t in nodes.taps],
                        consumers=[dict(context=d.dest_context, grip=d.grip, provider=d.provider_tap)
                                   for d in nodes.drips])
        return await ui(graph)


async def serve_http(server, *, instance_name, token, shutdown, directory, started, local_secret, metadata=None):
    import uvicorn
    from starlette.responses import PlainTextResponse
    from .mcp_registry import register

    if not valid_token(token.decode("ascii", errors="replace")):
        raise ValueError("Invalid MCP token")

    app = server.streamable_http_app()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host = "127.0.0.1:" + str(sock.getsockname()[1])
        endpoint = "http://" + host + "/mcp"

        async def local(scope, receive, send):
            if scope["type"] == "http":
                headers = scope["headers"]
                hosts = [v for k, v in headers if k == b"host"]
                auth = [v for k, v in headers if k == b"authorization"]
                if hosts != [host.encode()] or any(k == b"origin" for k, _ in headers):
                    return await PlainTextResponse("Forbidden", 403)(scope, receive, send)
                if len(auth) != 1 or not compare_digest(auth[0], b"Bearer " + token):
                    return await PlainTextResponse("Unauthorized", 401)(scope, receive, send)
            elif scope["type"] == "websocket":
                return await send({"type": "websocket.close"})
            await app(scope, receive, send)

        config = uvicorn.Config(local, log_config=None, access_log=False, proxy_headers=False, log_level="warning",
                                timeout_graceful_shutdown=2, ws="none")
        http = uvicorn.Server(config)
        task = asyncio.create_task(http.serve(sockets=[sock]))
        try:
            while not http.started and not task.done() and not shutdown.is_set():
                await asyncio.sleep(.02)
            if http.started and not shutdown.is_set():
                with register(directory, endpoint, instance_name, metadata=metadata,
                              secret=token if local_secret else None):
                    started(endpoint)
                    stopping = asyncio.create_task(shutdown.wait())
                    try:
                        await asyncio.wait((task, stopping), return_when=asyncio.FIRST_COMPLETED)
                    finally:
                        stopping.cancel()
        finally:
            http.should_exit = True
            await task
