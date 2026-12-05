"""MCP ↔ GUI parity tests.

Regression: the MCP ``patch_apk`` mode enum was a small fixed subset and several
GUI operations (system tools, tool updates) had no MCP tool at all, so the claim
"MCP can do everything the GUI can" was false. These tests lock in parity:

* every mode in ``core.mode_registry.MODE_MAP`` is accepted by ``patch_apk``;
* the GUI-only tool groups (system tools, tool updates) are exposed as tools;
* the full expected tool set is registered.
"""
from __future__ import annotations

from core.lazy_loader import PATCHER_MAP
from core.mode_registry import MODE_MAP
from mcp.server import MCPServer
from mcp.tools import TOOL_SCHEMAS, register_tools

# Non-patcher modes handled inline by the executor.
_SPECIAL_MODES = {"clone", "backup", "save_purchase", "auto_repeat", "modded_play"}


def _gui_modes() -> set[str]:
    return set(MODE_MAP) | set(PATCHER_MAP) | _SPECIAL_MODES

EXPECTED_TOOLS = {
    "analyze_apk", "patch_apk", "rebuild_apk", "install_apk",
    "download_custom_patch", "list_devices", "get_device_info",
    "execute_adb_shell", "manage_patches",
    # Added for GUI parity:
    "system_tool", "check_tool_updates", "apply_tool_updates",
}


def _registered_tools() -> set[str]:
    server = MCPServer()
    register_tools(server)
    return set(server.tools)


def test_all_expected_tools_registered():
    assert _registered_tools() == EXPECTED_TOOLS


def test_patch_modes_cover_full_gui_mode_registry():
    """patch_apk must accept every GUI-selectable mode (parity)."""
    enum = set(TOOL_SCHEMAS["patch_apk"]["inputSchema"]["properties"]["modes"]["enum"])
    missing = _gui_modes() - enum
    assert not missing, f"GUI modes missing from MCP patch_apk: {sorted(missing)}"


def test_clone_and_aidl_modes_are_reachable():
    """Spot-check the modes the user explicitly asked about."""
    enum = set(TOOL_SCHEMAS["patch_apk"]["inputSchema"]["properties"]["modes"]["enum"])
    for mode in ("clone", "aidl_proxy", "iap:proxy", "resign:change_name",
                 "perms:change", "sig_killer"):
        assert mode in enum, mode


def test_new_tool_schemas_present():
    for name in ("system_tool", "check_tool_updates", "apply_tool_updates"):
        assert name in TOOL_SCHEMAS, name
        assert TOOL_SCHEMAS[name]["inputSchema"]["type"] == "object"
