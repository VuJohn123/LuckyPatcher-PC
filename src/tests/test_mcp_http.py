"""Tests for the MCP streamable-HTTP transport (Issue #3).

Regression: the MCP server was stdio-only, so a remote client configured with
``http://127.0.0.1:8765/mcp`` got ``ECONNREFUSED`` — there was no TCP listener.
These tests bind the HTTP transport on an ephemeral port and exercise the same
JSON-RPC flow a remote client uses.
"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

from mcp.http_server import make_http_server
from mcp.server import MCPServer, build_server


def _start(server: MCPServer):
    httpd = make_http_server(server, host="127.0.0.1", port=0)
    host, port = httpd.server_address[:2]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, f"http://{host}:{port}/mcp"


def _post(url: str, payload: dict) -> tuple[int, dict | None]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - localhost
            body = resp.read()
            return resp.status, (json.loads(body) if body else None)
    except urllib.error.HTTPError as e:  # noqa: PERF203
        body = e.read()
        return e.code, (json.loads(body) if body else None)


def test_http_initialize_handshake():
    server = build_server()
    httpd, url = _start(server)
    try:
        status, resp = _post(url, {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"clientInfo": {"name": "test", "version": "0"}},
        })
        assert status == 200, resp
        assert resp is not None
        assert resp["result"]["protocolVersion"]
        assert resp["result"]["serverInfo"]["name"] == "Lucky Patcher PC"
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_http_tool_call_list_devices():
    server = build_server()
    httpd, url = _start(server)
    try:
        status, resp = _post(url, {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "list_devices", "arguments": {}},
        })
        assert status == 200, resp
        assert resp is not None
        result = resp.get("result", {})
        # tools/call returns an MCP content-block list, not the raw dict.
        assert result.get("isError") is False, result
        payload = json.loads(result["content"][0]["text"])
        assert "No module named" not in json.dumps(payload)
        assert payload.get("success") is True
        assert isinstance(payload.get("devices"), list)
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_http_prompt_get_is_spec_compliant():
    """prompts/get must return role ∈ {user,assistant} + content-block objects.

    Regression: prompt helpers return role "system" + raw string content, which
    strict clients (OpenCode) reject with ``Invalid result for prompts/get``.
    """
    server = build_server()
    httpd, url = _start(server)
    try:
        status, resp = _post(url, {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "prompts/get",
            "params": {"name": "analyze_apk", "arguments": {"apk_path": "C:/x.apk"}},
        })
        assert status == 200, resp
        assert resp is not None
        result = resp["result"]
        messages = result["messages"]
        assert isinstance(messages, list) and messages
        for msg in messages:
            assert msg["role"] in ("user", "assistant"), msg
            content = msg["content"]
            assert isinstance(content, dict), content
            assert content.get("type") == "text", content
            assert isinstance(content.get("text"), str), content
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_http_notification_returns_202():
    server = build_server()
    httpd, url = _start(server)
    try:
        status, resp = _post(url, {
            "jsonrpc": "2.0",
            "method": "notifications/initialized",
            "params": {},
        })
        assert status == 202
        assert resp is None
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_http_get_is_405():
    server = build_server()
    httpd, url = _start(server)
    try:
        req = urllib.request.Request(url, method="GET")
        try:
            urllib.request.urlopen(req, timeout=30)  # noqa: S310 - localhost
            raise AssertionError("expected HTTP 405")
        except urllib.error.HTTPError as e:
            assert e.code == 405
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_http_unknown_path_is_404():
    server = build_server()
    httpd, _url = _start(server)
    host, port = httpd.server_address[:2]
    try:
        status, _resp = _post(f"http://{host}:{port}/nope", {
            "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {},
        })
        assert status == 404
    finally:
        httpd.shutdown()
        httpd.server_close()
