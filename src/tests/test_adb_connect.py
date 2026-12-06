"""Tests for core.adb_connect — device-connect wizard logic (Issue #6)."""
from __future__ import annotations

from unittest.mock import patch

from core import adb_connect


class TestParseIpPort:
    def test_valid(self):
        assert adb_connect.parse_ip_port("192.168.1.10:5555") == ("192.168.1.10", 5555)

    def test_hostname(self):
        assert adb_connect.parse_ip_port("emulator-5554:5555") == ("emulator-5554", 5555)

    def test_missing_port(self):
        assert adb_connect.parse_ip_port("192.168.1.10") is None

    def test_bad_port(self):
        assert adb_connect.parse_ip_port("host:70000") is None

    def test_empty(self):
        assert adb_connect.parse_ip_port("") is None


class TestConnect:
    def test_no_adb(self):
        with patch.object(adb_connect, "adb_available", return_value=False):
            ok, msg = adb_connect.connect("127.0.0.1:5555")
        assert ok is False
        assert "adb" in msg.lower()

    def test_invalid_address(self):
        with patch.object(adb_connect, "adb_available", return_value=True):
            ok, _msg = adb_connect.connect("not-an-address")
        assert ok is False

    def test_success(self):
        class _P:
            returncode = 0
            stdout = "connected to 127.0.0.1:5555"
            stderr = ""

        with patch.object(adb_connect, "adb_available", return_value=True), \
             patch("subprocess.run", return_value=_P()):
            ok, _msg = adb_connect.connect("127.0.0.1:5555")
        assert ok is True

    def test_failure(self):
        class _P:
            returncode = 1
            stdout = "cannot connect to 127.0.0.1:5555"
            stderr = ""

        with patch.object(adb_connect, "adb_available", return_value=True), \
             patch("subprocess.run", return_value=_P()):
            ok, _msg = adb_connect.connect("127.0.0.1:5555")
        assert ok is False


class TestScan:
    def test_scan_reports_open_ports(self):
        with patch.object(adb_connect, "_probe", side_effect=lambda h, p, t: p in (5555, 5037)):
            ports = adb_connect.scan_common_ports("127.0.0.1")
        assert ports == [5555, 5037]

    def test_scan_none(self):
        with patch.object(adb_connect, "_probe", return_value=False):
            assert adb_connect.scan_common_ports("127.0.0.1") == []


class TestDeviceStatus:
    def test_no_adb(self):
        with patch.object(adb_connect, "adb_available", return_value=False):
            status = adb_connect.device_status()
        assert status["adb_available"] is False
        assert status["device_connected"] is False
        assert status["devices"] == []

    def test_device_present(self):
        class _P:
            stdout = "List of devices attached\nemulator-5554\tdevice\n"

        with patch.object(adb_connect, "adb_available", return_value=True), \
             patch("subprocess.run", return_value=_P()):
            status = adb_connect.device_status()
        assert status["device_connected"] is True
        assert status["devices"] == ["emulator-5554"]
