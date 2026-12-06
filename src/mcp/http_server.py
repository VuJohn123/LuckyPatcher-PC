"""
Streamable-HTTP transport for the MCP server.

The stdio transport (``MCPServer.run_stdio``) is perfect for local MCP clients
that spawn the server as a child process, but it cannot be reached over a URL.
Remote clients (e.g. an OpenCode config with
``{"type": "remote", "url": "http://127.0.0.1:8765/mcp"}``) need a real TCP
listener — without one the client gets ``ECONNREFUSED``.

This module binds an HTTP endpoint (default ``127.0.0.1:8765/mcp``) and reuses
the exact same :class:`~mcp.server.MCPServer` request handler, so every tool /
resource / prompt registered for stdio is available over HTTP too.

Wire format (MCP "Streamable HTTP", 2025-03-26):
  * ``POST /mcp`` with a JSON-RPC request body → ``application/json`` response
    (single JSON object). Notifications (no ``id``) get ``202 Accepted`` with an
    empty body.
  * ``GET /mcp`` → ``405`` (this server is request/response only; it does not
    push server-initiated messages, so no long-lived SSE stream is needed).
  * ``OPTIONS /mcp`` → CORS preflight ``204``.

The transport is intentionally minimal and dependency-free (stdlib only) so it
runs anywhere the desktop app runs.
"""
from __future__ import annotations

import asyncio
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - typing only
    from .server import MCPServer

logger = logging.getLogger(__name__)

# Default bind — matches the value shipped in the OpenCode remote config.
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_PATH = "/mcp"


def _make_handler(server: MCPServer, path: str):
    """Build a request-handler class bound to ``server`` and ``path``."""

    class _MCPHTTPHandler(BaseHTTPRequestHandler):
        # Silence the default stderr access log (one line per request); the
        # desktop app surfaces MCP activity through its own log panel instead.
        def log_message(self, fmt: str, *args: Any) -> None:  # noqa: D401
            logger.debug("mcp-http: " + fmt, *args)

        # -- helpers ---------------------------------------------------
        def _send_json(self, status: int, payload: dict | None) -> None:
            body = b""
            if payload is not None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._send_cors()
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _send_empty(self, status: int) -> None:
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self._send_cors()
            self.end_headers()

        def _send_cors(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, Accept, Mcp-Session-Id, Mcp-Protocol-Version",
            )
            self.send_header("Access-Control-Expose-Headers", "Mcp-Session-Id")

        # -- verbs -----------------------------------------------------
        def do_OPTIONS(self) -> None:  # noqa: N802
            self._send_empty(204)

        def do_GET(self) -> None:  # noqa: N802
            # No server-initiated streaming in this transport.
            self._send_json(405, {"error": "Method Not Allowed; use POST"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path.rstrip("/") != path.rstrip("/"):
                self._send_json(404, {"error": f"Not found: {self.path}"})
                return

            length = int(self.headers.get("Content-Length", 0) or 0)
            raw = self.rfile.read(length) if length else b""

            try:
                request = json.loads(raw.decode("utf-8")) if raw else None
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                self._send_json(200, _parse_error(e))
                return

            if request is None:
                self._send_json(200, _parse_error("empty body"))
                return

            try:
                response = asyncio.run(server.handle_request(request))
            except Exception as e:  # noqa: BLE001 - never leak a traceback to client
                logger.exception("mcp-http: internal error")
                response = {
                    "jsonrpc": "2.0",
                    "id": request.get("id") if isinstance(request, dict) else None,
                    "error": {"code": -32603, "message": str(e)},
                }

            if response is None:
                # Notification (no id) → acknowledge with no body.
                self._send_empty(202)
            else:
                self._send_json(200, response)

    return _MCPHTTPHandler


def _parse_error(detail: Any) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": None,
        "error": {"code": -32700, "message": f"Parse error: {detail}"},
    }


def make_http_server(
    server: MCPServer,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    path: str = DEFAULT_PATH,
) -> ThreadingHTTPServer:
    """Create (but do not start) an HTTP server exposing ``server`` at ``path``."""
    handler = _make_handler(server, path)
    httpd = ThreadingHTTPServer((host, port), handler)
    httpd.daemon_threads = True
    return httpd


def run_http(
    server: MCPServer,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    path: str = DEFAULT_PATH,
) -> None:
    """Run the HTTP transport (blocking)."""
    httpd = make_http_server(server, host, port, path)
    url = f"http://{host}:{port}{path}"
    logger.info(
        "Starting MCP server (HTTP): %s v%s at %s | capabilities=%s",
        server.config.name,
        server.config.version,
        url,
        json.dumps(server.config.capabilities, sort_keys=True),
    )
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()


__all__ = [
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "DEFAULT_PATH",
    "make_http_server",
    "run_http",
]
