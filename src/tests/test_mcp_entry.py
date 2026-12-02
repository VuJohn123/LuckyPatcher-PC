"""Tests for the MCP server entry points (Issue #8).

These verify the server is launchable via ``python -m src.mcp`` /
``python -m src.mcp.server`` and that the console-script target exists,
without actually running the blocking stdio loop.
"""
from __future__ import annotations

import importlib

import pytest


def test_server_main_callable():
    from src.mcp import server

    assert callable(server.main)
    assert callable(server.run_mcp_server)


def test_mcp_main_module_exposes_main():
    # ``python -m src.mcp`` imports this module; it must expose ``main``.
    mod = importlib.import_module("src.mcp.__main__")
    assert callable(mod.main)


def test_mcp_package_exports():
    import src.mcp as mcp

    for name in (
        "MCPServer",
        "MCPServerConfig",
        "run_mcp_server",
        "register_tools",
        "register_resources",
        "register_prompts",
    ):
        assert hasattr(mcp, name), name


@pytest.mark.asyncio
async def test_initialize_handshake():
    from src.mcp.server import MCPServer, MCPServerConfig

    server = MCPServer(MCPServerConfig())
    response = await server.handle_request({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"clientInfo": {"name": "test", "version": "0"}},
    })
    assert response["result"]["protocolVersion"]
    assert response["result"]["serverInfo"]["name"] == "LP-PC Suite"
