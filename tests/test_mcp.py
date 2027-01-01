"""Real desktop service tests with isolated transports and no CAD dependency."""

import asyncio
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
from threading import get_ident

import pytest

from gryth import Plugin
from gryth_pyrolyze import Desktop
from gryth_pyrolyze.mcp import DesktopMCP, MCPConfig, create_server
from gryth_pyrolyze.mcp_registry import discover, local_token, register


HELP = "https://example.com/enable-mcp"


def notes(directory):
    config = MCPConfig(name="Notes", directory=directory, instance_name="Field notes", help_url=HELP,
                       scope="Clients can read the notebook label, inspect topology and change the theme.")
    desk = Desktop(backend="qt6")
    DesktopMCP(desk, config)
    desk.workspace.set("Private notebook")
    owner = desk.add(lambda keys: Plugin(keys.plugin("notes.labels")))
    thread = get_ident()

    def install(server, desk, ui):
        @server.tool()
        async def notebook_label() -> str:
            def label():
                assert get_ident() == thread
                return desk.workspace.get()
            return await ui(label)

    desk.mcp.register(install, owner=owner)
    return desk, owner


def test_named_instances_and_cleanup(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    url = "http://127.0.0.1:3001/mcp"
    with register(a, url, "Desk") as first, register(a, url, "Desk") as second, register(b, url, "Desk") as third:
        assert first["instance_id"] != second["instance_id"]
        assert list(discover(b, "Desk")) == [third]
        assert not list(discover(a, "Other"))
        assert {i["instance_id"] for i in discover(a, "Desk")} == {first["instance_id"], second["instance_id"]}
    assert not list(a.iterdir()) and not list(b.iterdir())
    stale = a / ("a"*32 + ".json")
    stale.touch()
    assert not list(discover(a)) and stale.exists()
    stale.with_suffix(".lock").touch()
    assert not list(discover(a)) and not stale.exists()
    with pytest.raises(ValueError):
        local_token(a, "../other")


def test_optional_and_disabled(tmp_path, monkeypatch):
    desk = Desktop()
    assert desk.mcp is None
    asyncio.run(desk.shutdown())
    desk, _ = notes(tmp_path)
    try:
        assert not desk.mcp.enabled and not list(tmp_path.iterdir())
        desk.mcp.configure(token="invalid")
        assert not desk.mcp.start() and "Invalid" in desk.mcp.status.get()[2]
        desk.mcp.configure(token="")
        monkeypatch.setitem(sys.modules, "mcp.server.fastmcp", None)
        assert not desk.mcp.start() and "Install" in desk.mcp.status.get()[2]
        assert not desk.mcp.worker
    finally:
        asyncio.run(desk.shutdown())


def test_collisions_and_retirement(tmp_path):
    pytest.importorskip("mcp")
    desk, owner = notes(tmp_path)

    def collision(server, desk, ui):
        @server.tool()
        async def get_theme():
            pass

    try:
        asyncio.run(desk.remove(owner))
        assert "notebook_label" not in {t.name for t in asyncio.run(create_server(desk).list_tools())}
        desk.mcp.register(collision)
        with pytest.raises(ValueError, match="duplicate"):
            desk.mcp.register(collision)
        with pytest.raises(ValueError, match="Duplicate MCP tool"):
            create_server(desk)
        assert not desk.mcp.start() and desk.mcp.worker is None
    finally:
        asyncio.run(desk.shutdown())


def test_http_and_ui_dispatch(tmp_path):
    pytest.importorskip("mcp")
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async def scenario():
        desk, owner = notes(tmp_path)
        control = desk.mcp
        control.configure(instance_name="Project", metadata={"label": "Public"})
        try:
            async def pump():
                while True:
                    desk.delivery.drain()
                    await asyncio.sleep(.01)

            async def until(condition):
                while not condition():
                    await asyncio.sleep(.02)

            delivery = asyncio.create_task(pump())
            assert control.start() and not control.start()
            await until(lambda: not control.status.get()[1])
            entry, = discover(tmp_path, "Project")
            assert entry["metadata"] == {"label": "Public"}
            endpoint = entry["endpoint"]
            token = local_token(tmp_path, entry["instance_id"])
            assert token not in json.dumps(entry) and token not in repr(control.status.get())
            async with httpx.AsyncClient(trust_env=False) as client:
                assert (await client.get(endpoint)).status_code == 401
                client.headers.update({"Authorization": "Bearer " + token})
                assert (await client.get(endpoint, headers={"Origin": "https://example.org"})).status_code == 403
                assert (await client.get(endpoint, headers={"Host": "example.org"})).status_code == 403
                async with streamable_http_client(endpoint, http_client=client) as (r, w, _):
                    async with ClientSession(r, w) as session:
                        await session.initialize()
                        await until(lambda: control.sessions)
                        tools = {t.name for t in (await session.list_tools()).tools}
                        assert tools == {"get_theme", "list_themes", "set_theme", "grip_graph", "notebook_label"}
                        label = await session.call_tool("notebook_label")
                        assert label.content[0].text == "Private notebook"
                        graph = await session.call_tool("grip_graph")
                        assert graph.structuredContent["contexts"]
                        assert "Private notebook" not in str(graph)
                        changed = await session.call_tool("set_theme", {"theme": "Graphite Dark"})
                        assert changed.structuredContent["id"] == "dark" and desk.appearance.get().theme == "dark"
            await desk.remove(owner)
            await until(lambda: control.worker is None)
            assert not list(tmp_path.iterdir()) and not control.sessions
            control.configure(token=secrets.token_urlsafe(32))
            assert control.start()
            await until(lambda: not control.status.get()[1])
            assert len(list(discover(tmp_path))) == 1 and not list(tmp_path.glob("*.auth"))
        finally:
            delivery.cancel()
            await desk.shutdown()
        assert not list(tmp_path.iterdir())

    asyncio.run(asyncio.wait_for(scenario(), 20))


def test_workspace_permissions(tmp_path):
    pytest.importorskip("mcp")
    from gryth_pyrolyze import mcp_workspace
    from gryth_pyrolyze.components import settings_plugin

    async def exercise():
        desk, _ = notes(tmp_path)
        try:
            desk.add(settings_plugin)
            desk.settings()
            calls = []

            def actions(tab):
                yield mcp_workspace.Button("record", "Record", True, lambda: calls.append(tab.id))
                yield mcp_workspace.Button("disabled", "Disabled", False, lambda: calls.append(None))

            async def dispatch(fn):
                return fn()

            server = create_server(desk)
            mcp_workspace.install(server, desk, dispatch, buttons=actions)
            tools = {t.name for t in await server.list_tools()}
            assert "capture_window" not in tools
            assert {"manage_tab", "inspect_workspace", "list_buttons", "press_button"} <= tools

            # Drive the registered handlers synchronously with this test desktop's own queue.
            press = server._tool_manager.get_tool("press_button").fn
            manage = server._tool_manager.get_tool("manage_tab").fn
            tab = desk.workbench.presentation.active
            with pytest.raises(ValueError, match="unavailable"):
                await press(tab, "disabled")
            with pytest.raises(ValueError, match="Unknown"):
                await press(-1, "record")
            await press(tab, "record")
            desk.mode.set(True)
            with pytest.raises(ValueError, match="read-only"):
                await press(tab, "record")
            with pytest.raises(ValueError, match="read-only"):
                await manage(tab, "detach")
            assert calls == [tab]
        finally:
            await desk.shutdown()

    asyncio.run(exercise())


def test_brief_connection_stays_visible(tmp_path):
    pytest.importorskip("mcp")

    async def scenario():
        desk, _ = notes(tmp_path)
        control = desk.mcp
        server = create_server(desk)
        control.worker = threading.current_thread()
        control._stop = threading.Event()
        loop = asyncio.get_running_loop()
        try:
            started = loop.time()
            async with server.settings.lifespan(server):
                pass
            desk.delivery.drain()
            assert control.sessions
            while control.sessions:
                await asyncio.sleep(.02)
                desk.delivery.drain()
            assert .9 <= loop.time() - started < 3
        finally:
            control.worker = None
            await desk.shutdown()

    asyncio.run(asyncio.wait_for(scenario(), 10))


def test_paused_stdio_rejects_queued_changes(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from mcp.server.fastmcp import FastMCP

    async def idle(self):
        await asyncio.Event().wait()

    monkeypatch.setattr(FastMCP, "run_stdio_async", idle)

    async def scenario():
        desk, _ = notes(tmp_path)
        try:
            assert desk.mcp.start_stdio()
            server = create_server(desk)
            pending = asyncio.create_task(server.call_tool("set_theme", {"theme": "dark"}))
            await asyncio.sleep(.02)
            assert desk.delivery.pending
            desk.mcp.toggle()
            with pytest.raises(ValueError, match="disabled"):
                await server.call_tool("get_theme", {})
            desk.mcp.toggle()
            desk.delivery.drain()
            with pytest.raises(Exception, match="disabled"):
                await pending
            assert desk.appearance.get().theme == "light"
        finally:
            await desk.shutdown()
        assert desk.mcp.worker is None and not desk.mcp.sessions

    asyncio.run(scenario())


def test_stdio(tmp_path):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def scenario():
        params = StdioServerParameters(command=sys.executable,
            args=[str(Path(__file__).resolve()), "stdio", str(tmp_path)],
            env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)))
        async with stdio_client(params) as streams, ClientSession(*streams) as session:
            await session.initialize()
            label = await session.call_tool("notebook_label")
            assert label.content[0].text == "Private notebook"
            theme = await session.call_tool("get_theme")
            assert theme.structuredContent["id"] == "light"
            assert not list(tmp_path.iterdir())

    asyncio.run(asyncio.wait_for(scenario(), 15))


def test_standard_settings(tmp_path):
    pytest.importorskip("mcp")
    pytest.importorskip("pyrolyze_qt6")
    subprocess.run([sys.executable, str(Path(__file__).resolve()), "settings", str(tmp_path)],
                   env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path), QT_QPA_PLATFORM="offscreen"),
                   check=True, timeout=25)


def settings(desk):
    from gryth_pyrolyze.components import settings_plugin
    from PySide6.QtTest import QTest
    from time import monotonic, sleep

    desk.add(settings_plugin)
    desk.settings()
    root = desk.mount()
    try:
        def wait(condition):
            deadline = monotonic() + 7
            while not condition():
                assert monotonic() < deadline, (desk.errors, desk.mcp.status.get())
                desk.host.tick()
                QTest.qWait(5)
                sleep(.01)

        wait(lambda: any("mcp-enabled" in v.controls for v in desk.host.views.values()))
        page = next(v for v in desk.host.views.values() if "mcp-enabled" in v.controls)
        switch = page.controls["mcp-enabled"]
        assert page.items["mcp-scope"].label == desk.mcp.config.scope
        assert not switch.isChecked()
        assert "mcp-help" not in page.controls
        from unittest.mock import patch
        with patch.dict(sys.modules, {"mcp.server.fastmcp": None}), patch("webbrowser.open") as browser:
            switch.click()
            wait(lambda: "mcp-help" in page.controls)
            page.controls["mcp-help"].click()
            browser.assert_called_once_with(HELP)
        for _ in range(2):
            switch.click()
            wait(lambda: switch.isChecked() and switch.isEnabled() and not desk.mcp.status.get()[1])
            assert "mcp-help" not in page.controls
            assert len(list(discover(desk.mcp.config.directory))) == 1
            switch.click()
            wait(lambda: not switch.isChecked() and switch.isEnabled() and desk.mcp.worker is None)
            assert not list(desk.mcp.config.directory.iterdir())
        desk.mode.set(True)
        wait(lambda: not switch.isEnabled())
    finally:
        desk.host.close()
        root.close()


if __name__ == "__main__":
    import time
    desk, owner = notes(Path(sys.argv[2]))
    try:
        if sys.argv[1] == "stdio":
            exits = []
            assert desk.mcp.start_stdio(on_exit=lambda: exits.append(True))
            while not exits:
                desk.delivery.drain()
                time.sleep(.01)
        else:
            settings(desk)
    finally:
        asyncio.run(desk.shutdown())
