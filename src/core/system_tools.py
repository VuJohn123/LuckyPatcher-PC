"""
System tools — real ADB-backed implementations for the Toolbox "Tools" menu.

Each tool maps a toolbox action key to a concrete `adb shell` operation and
returns a structured result. Honest degradation: when adb is missing, no device
is connected, or root is required but unavailable, the tool returns
success=False with a human-readable reason instead of faking success.

This replaces the previous log-only stubs in MainWindow._on_system_tool.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from core import device_bridge

logger = logging.getLogger(__name__)


@dataclass
class SystemToolResult:
    """Result of a system tool execution."""

    key: str
    success: bool
    message: str
    requires_root: bool = False


# Tools that need root on the device.
_ROOT_TOOLS = frozenset({
    "install_supersu",
    "install_busybox",
    "clear_dalvik",
    "move_system",
    "disable_billing",
})


def _run(key: str, command: str, *, requires_root: bool) -> SystemToolResult:
    ok, output = device_bridge.run_shell(command, require_root=requires_root)
    if ok:
        return SystemToolResult(key, True, output or "OK", requires_root)
    return SystemToolResult(key, False, output or "failed", requires_root)


def execute(tool_name: str) -> SystemToolResult:
    """Execute a toolbox system tool by key. Never raises.

    Returns a SystemToolResult whose `message` is safe to show in the UI.
    Unknown tools return success=False with an explanatory message.
    """
    requires_root = tool_name in _ROOT_TOOLS

    if tool_name == "clear_dalvik":
        return _run(
            tool_name, "rm -rf /data/dalvik-cache/*", requires_root=True
        )
    if tool_name == "install_busybox":
        # BusyBox install requires a device-specific binary; we can only probe.
        ok, output = device_bridge.run_shell(
            "busybox --version", require_root=False
        )
        if ok:
            return SystemToolResult(
                tool_name, True, "busybox present: " + output, False
            )
        return SystemToolResult(
            tool_name, False,
            "busybox not found; install a device-matched busybox binary "
            "first (no universal installer).",
            requires_root=True,
        )
    if tool_name == "install_supersu":
        return SystemToolResult(
            tool_name, False,
            "SuperSU must be flashed via recovery or installed as a "
            "device-matched APK; no safe universal ADB installer exists.",
            requires_root=True,
        )
    if tool_name == "move_system":
        return SystemToolResult(
            tool_name, False,
            "Moving an app to /system requires remounting the system "
            "partition read-write (device-specific); use a Magisk module "
            "or a recovery flash instead.",
            requires_root=True,
        )
    if tool_name == "disable_billing":
        # Disable Google Play billing service component (needs root).
        return _run(
            tool_name,
            "pm disable-user --user 0 com.android.vending",
            requires_root=True,
        )
    if tool_name == "change_dir":
        return SystemToolResult(
            tool_name, False,
            "Working directory is a host-side concept and is changed via "
            "the workspace button, not a device tool.",
            False,
        )
    if tool_name == "backup":
        return SystemToolResult(
            tool_name, False,
            "Use the per-app backup action from the patch menu.",
            False,
        )
    if tool_name in ("xposed_iap", "xposed_enable"):
        return SystemToolResult(
            tool_name, False,
            "Xposed/LSPosed module install requires a rooted device with "
            "LSPosed; build the module from the generator and install it "
            "via the Xposed installer app.",
            requires_root=True,
        )

    return SystemToolResult(
        tool_name, False, f"Unknown system tool: {tool_name}", requires_root
    )
