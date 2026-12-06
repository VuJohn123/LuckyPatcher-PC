"""
MCP Server — Model Context Protocol server for AI agent integration.

Exposes Lucky Patcher PC capabilities via MCP protocol:
- analyze_apk: Deep analysis of APK (license, ads, IAP, root, packer detection)
- patch_apk: Apply patches (license, ads, IAP, signature, custom)
- rebuild_apk: Rebuild and sign patched APK
- install_apk: Install APK via ADB
- download_custom_patch: Download patch from patch.chelpus.com
- list_devices: List connected ADB devices
- get_device_info: Get device properties
- execute_adb_shell: Execute ADB shell command
- manage_patches: List/apply/remove custom patches

MCP Protocol:
- JSON-RPC 2.0 over stdio
- Tools: structured function calls
- Resources: file/data access
- Prompts: reusable prompt templates

Integration with AI agents (Claude, GPT, etc.) via MCP clients.
"""
from __future__ import annotations

import os as _os
import sys as _sys

# --- Headless import bootstrap -------------------------------------------
# The MCP tools import project modules by their top-level names
# (``from main import run_pipeline``, ``from scanner.analyzer import ...``,
# ``from core.device_bridge import ...``, ``from adb.device import ...``).
# Those resolve only when ``src/`` is on ``sys.path``. When the server is
# launched headlessly via ``python -m src.mcp`` (or the ``lp-pc-mcp`` console
# script) only the *project root* is on the path, so every tool call would
# fail with ``ModuleNotFoundError``. Prepend ``src/`` so the tools work no
# matter how the server is started.
_SRC_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _SRC_DIR not in _sys.path:
    _sys.path.insert(0, _SRC_DIR)

from .prompts import register_prompts  # noqa: E402
from .resources import register_resources  # noqa: E402
from .server import MCPServer, MCPServerConfig, run_mcp_server  # noqa: E402
from .tools import TOOL_SCHEMAS, register_tools  # noqa: E402

__all__ = [
    "MCPServer",
    "MCPServerConfig",
    "run_mcp_server",
    "TOOL_SCHEMAS",
    "register_tools",
    "register_resources",
    "register_prompts",
]

try:  # Single source of truth for the project version.
    from core import version as _version
    __version__ = _version.VERSION
except Exception:  # pragma: no cover - standalone import fallback
    __version__ = "5.7.0"
