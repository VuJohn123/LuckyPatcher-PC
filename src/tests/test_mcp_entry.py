"""Tests for the MCP server entry points (Issue #8).

These verify the server is launchable via ``python -m src.mcp`` /
``python -m src.mcp.server`` and that the console-script target exists,
without actually running the blocking stdio loop.
"""
from __future__ import annotations

import importlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[2]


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
    assert response["result"]["serverInfo"]["name"] == "Lucky Patcher PC"
    # Each capability must be an object (not a boolean) — strict clients reject
    # booleans (e.g. OpenCode's zod schema for initialize).
    caps = response["result"]["capabilities"]
    for key in ("tools", "resources", "prompts"):
        assert isinstance(caps[key], dict), f"capability {key!r} must be an object"


@pytest.mark.parametrize(
    "message",
    [
        "just a string",
        {"role": "system", "content": "you are helpful"},
        {"role": "user", "content": {"type": "text", "text": "already a block"}},
        {"role": "assistant", "content": ["a", "b"]},
        {"content": None},
        None,
    ],
)
def test_normalize_prompt_message_is_spec_compliant(message):
    from src.mcp.server import MCPServer

    norm = MCPServer._normalize_prompt_message(message)
    assert norm["role"] in ("user", "assistant"), norm
    assert isinstance(norm["content"], dict), norm
    assert norm["content"].get("type") == "text", norm
    assert isinstance(norm["content"].get("text"), str), norm


def _run_stdio(requests: list[dict]) -> list[dict]:
    """Spawn ``python -m src.mcp`` and return the JSON-RPC responses.

    The server reads stdin on a background thread; closing stdin after
    writing makes it drain the queue and exit, so ``communicate`` returns
    once every response has been flushed.
    """
    proc = subprocess.Popen(
        [sys.executable, "-m", "src.mcp"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        cwd=str(_PROJECT_ROOT),
    )
    assert proc.stdin is not None
    proc.stdin.write("\n".join(json.dumps(r) for r in requests) + "\n")
    proc.stdin.close()
    out, _err = proc.communicate(timeout=120)
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def test_tool_call_end_to_end_headless():
    """A real tool call over a headless ``python -m src.mcp`` must work.

    Regression: the tools import project modules by top-level name
    (``from adb.device import ...``). Launched as ``-m src.mcp`` only the
    project root is on ``sys.path``, so without the bootstrap in
    ``src/mcp/__init__.py`` the call fails with ``ModuleNotFoundError``.
    ``list_devices`` is device-free and degrades gracefully, so it isolates
    the import path from any ADB dependency.
    """
    responses = _run_stdio([
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"clientInfo": {"name": "test", "version": "0"}},
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "list_devices", "arguments": {}},
        },
    ])

    by_id = {r.get("id"): r for r in responses}
    assert 1 in by_id, responses
    assert 2 in by_id, responses

    result = by_id[2].get("result", {})
    # tools/call returns an MCP content-block list, not the raw dict.
    assert result.get("isError") is False, result
    payload = json.loads(result["content"][0]["text"])
    # The tool executed (no import failure); adb presence is irrelevant.
    assert "No module named" not in json.dumps(payload), payload
    assert payload.get("success") is True, payload
    assert isinstance(payload.get("devices"), list)


def test_write_stdout_emits_utf8(monkeypatch):
    """``_write_stdout`` must write UTF-8 bytes, not the console code page.

    On Windows ``sys.stdout`` defaults to cp1252, so a non-ASCII finding
    written with ``ensure_ascii=False`` would corrupt the JSON-RPC stream for
    a UTF-8 client. The server writes to the binary buffer as UTF-8 instead.
    """
    import io

    from src.mcp.server import MCPServer

    buf = io.BytesIO()

    class _FakeStdout:
        buffer = buf

    monkeypatch.setattr(sys, "stdout", _FakeStdout())
    server = MCPServer()
    server._write_stdout({
        "jsonrpc": "2.0",
        "id": 1,
        "result": {"msg": "ti\u1ebfng Vi\u1ec7t \u2014 \U0001f4da"},
    })

    raw = buf.getvalue()
    text = raw.decode("utf-8")  # strict: fails loudly on non-UTF-8 bytes
    assert "\u2014" in text and "\U0001f4da" in text
    assert text.endswith("\n")
    json.loads(text)  # still valid JSON


def test_non_ascii_resource_roundtrip_utf8():
    """A non-ASCII resource must survive the headless stdio round-trip.

    Spawns ``python -m src.mcp`` and reads ``file://know`` (Vietnamese +
    em-dashes), decoding stdout as strict UTF-8.
    """
    responses = _run_stdio([
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"clientInfo": {"name": "test", "version": "0"}},
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "resources/read",
            "params": {"uri": "file://know"},
        },
    ])

    by_id = {r.get("id"): r for r in responses}
    body = by_id[2]["result"]["contents"][0]["text"]
    assert any(ord(ch) > 127 for ch in body), "expected non-ASCII content"
