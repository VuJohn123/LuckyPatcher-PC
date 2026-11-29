"""Test core/system_tools.py — ADB-backed toolbox system tools."""
from __future__ import annotations

from core import system_tools
from core.system_tools import SystemToolResult, execute


class TestExecute:
    def test_clear_dalvik_no_adb(self, monkeypatch):
        # No adb / no device → honest failure, never raises.
        monkeypatch.setattr(
            system_tools.device_bridge, "run_shell",
            lambda *a, **k: (False, "no device connected"),
        )
        res = execute("clear_dalvik")
        assert isinstance(res, SystemToolResult)
        assert res.success is False
        assert res.requires_root is True
        assert "no device connected" in res.message

    def test_clear_dalvik_success(self, monkeypatch):
        monkeypatch.setattr(
            system_tools.device_bridge, "run_shell",
            lambda cmd, **k: (True, ""),
        )
        res = execute("clear_dalvik")
        assert res.success is True

    def test_install_supersu_always_guides(self, monkeypatch):
        # No universal installer — must return guidance, not fake success.
        called = {"n": 0}
        monkeypatch.setattr(
            system_tools.device_bridge, "run_shell",
            lambda *a, **k: called.__setitem__("n", called["n"] + 1) or (True, ""),
        )
        res = execute("install_supersu")
        assert res.success is False
        assert called["n"] == 0  # never even shells out

    def test_busybox_present(self, monkeypatch):
        monkeypatch.setattr(
            system_tools.device_bridge, "run_shell",
            lambda *a, **k: (True, "BusyBox v1.36"),
        )
        res = execute("install_busybox")
        assert res.success is True
        assert "BusyBox" in res.message

    def test_busybox_absent(self, monkeypatch):
        monkeypatch.setattr(
            system_tools.device_bridge, "run_shell",
            lambda *a, **k: (False, "not found"),
        )
        res = execute("install_busybox")
        assert res.success is False
        assert res.requires_root is True

    def test_xposed_tools_guide(self, monkeypatch):
        monkeypatch.setattr(
            system_tools.device_bridge, "run_shell",
            lambda *a, **k: (True, ""),
        )
        for key in ("xposed_iap", "xposed_enable"):
            res = execute(key)
            assert res.success is False
            assert res.requires_root is True

    def test_change_dir_not_a_device_tool(self):
        res = execute("change_dir")
        assert res.success is False
        assert res.requires_root is False

    def test_unknown_tool(self):
        res = execute("does_not_exist")
        assert res.success is False
        assert "Unknown system tool" in res.message

    def test_disable_billing_roots(self, monkeypatch):
        monkeypatch.setattr(
            system_tools.device_bridge, "run_shell",
            lambda cmd, **k: (False, "device not rooted"),
        )
        res = execute("disable_billing")
        assert res.requires_root is True
        assert res.success is False
