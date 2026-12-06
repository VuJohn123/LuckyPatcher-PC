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
        # 5037 (adb server) must never be reported as a connectable device.
        with patch.object(adb_connect, "_probe", side_effect=lambda h, p, t: p in (5555, 5037)):
            ports = adb_connect.scan_common_ports("127.0.0.1")
        assert ports == [5555]

    def test_scan_none(self):
        with patch.object(adb_connect, "_probe", return_value=False):
            assert adb_connect.scan_common_ports("127.0.0.1") == []

    def test_adb_running(self):
        with patch.object(adb_connect, "_probe", return_value=True) as m:
            assert adb_connect.adb_running() is True
        m.assert_called_once_with("127.0.0.1", adb_connect.ADB_SERVER_PORT, 0.3)


class TestSubnet:
    def test_subnet_hosts_24(self):
        hosts = adb_connect.subnet_hosts("192.168.1.10", 24)
        assert len(hosts) == 254
        assert "192.168.1.1" in hosts
        assert "192.168.1.254" in hosts
        assert "192.168.1.0" not in hosts  # network address excluded

    def test_subnet_hosts_invalid(self):
        assert adb_connect.subnet_hosts("not-an-ip", 24) == []

    def test_scan_subnet_finds_hosts(self):
        # Two local IPs in the same /24 → host list deduplicated; only .5:5555 open.
        with patch.object(adb_connect, "local_ipv4_addresses",
                          return_value=["192.168.1.10", "192.168.1.11"]), \
             patch.object(adb_connect, "_probe",
                          side_effect=lambda h, p, t: h == "192.168.1.5" and p == 5555):
            found = adb_connect.scan_subnet(prefix=24)
        assert found == ["192.168.1.5:5555"]

    def test_scan_subnet_no_local_ip(self):
        with patch.object(adb_connect, "local_ipv4_addresses", return_value=[]):
            assert adb_connect.scan_subnet() == []


class TestSpecial:
    def test_classify_appetize(self):
        assert adb_connect.classify_special("ssh ... appetize.io ...") == "appetize"

    def test_classify_genymotion(self):
        assert adb_connect.classify_special("genymotion cloud") == "genymotion"

    def test_classify_custom(self):
        assert adb_connect.classify_special("random command") == "custom"

    def test_parse_appetize(self):
        text = (
            "ssh -fN -o StrictHostKeyChecking=no -p 2200 user@dev.appetize.io "
            "-L6000:localhost:5601 && adb connect localhost:6000"
        )
        conn = adb_connect.parse_connect_command(text)
        assert conn is not None
        assert conn.kind == "appetize"
        assert conn.target == "localhost:6000"
        assert conn.command.startswith("ssh -fN")
        assert "adb connect" not in conn.command

    def test_parse_direct_only(self):
        conn = adb_connect.parse_connect_command("adb connect 10.0.0.2:5555")
        assert conn is not None
        assert conn.target == "10.0.0.2:5555"
        assert conn.command == ""

    def test_parse_empty(self):
        assert adb_connect.parse_connect_command("") is None
        assert adb_connect.parse_connect_command("   ") is None

    def test_run_special_no_adb(self):
        conn = adb_connect.SpecialConnection(kind="custom", command="", target="1.2.3.4:5555")
        with patch.object(adb_connect, "adb_available", return_value=False):
            ok, msg = adb_connect.run_special(conn)
        assert ok is False
        assert "adb" in msg.lower()

    def test_run_special_setup_failure(self):
        class _P:
            returncode = 1
            stdout = "ssh: connect failed"
            stderr = ""

        conn = adb_connect.SpecialConnection(kind="appetize", command="ssh bad", target="localhost:6000")
        with patch.object(adb_connect, "adb_available", return_value=True), \
             patch("subprocess.run", return_value=_P()):
            ok, msg = adb_connect.run_special(conn)
        assert ok is False
        assert "ssh: connect failed" in msg

    def test_run_special_then_connect(self):
        class _Setup:
            returncode = 0
            stdout = ""
            stderr = ""

        class _Conn:
            returncode = 0
            stdout = "connected to localhost:6000"
            stderr = ""

        conn = adb_connect.SpecialConnection(
            kind="appetize", command="ssh -fN -L6000:localhost:5601",
            target="localhost:6000",
        )
        with patch.object(adb_connect, "adb_available", return_value=True), \
             patch("subprocess.run", side_effect=[_Setup(), _Conn()]):
            ok, msg = adb_connect.run_special(conn)
        assert ok is True
        assert "connected to localhost:6000" in msg

    def test_run_special_no_target(self):
        class _Setup:
            returncode = 0
            stdout = "tunnel up"
            stderr = ""

        conn = adb_connect.SpecialConnection(kind="custom", command="do-setup", target="")
        with patch.object(adb_connect, "adb_available", return_value=True), \
             patch("subprocess.run", return_value=_Setup()):
            ok, msg = adb_connect.run_special(conn)
        assert ok is True
        assert "adb devices" in msg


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


class TestConnectionTemplates:
    def test_all_templates_have_command_and_hint(self):
        tmpls = adb_connect.CONNECTION_TEMPLATES
        # Every provider the dialog offers must be present.
        for tid in ("appetize", "genymotion", "corellium", "browserstack",
                    "saucelabs", "awsdevicefarm", "samsung", "custom"):
            assert tid in tmpls
            tmpl = tmpls[tid]
            assert isinstance(tmpl.command, str)
            assert tmpl.hint_key.startswith("device_connect.hint_")

    def test_appetize_template_is_ssh_tunnel(self):
        cmd = adb_connect.CONNECTION_TEMPLATES["appetize"].command
        assert cmd.startswith("ssh ")
        assert "appetize.io" in cmd
        assert "adb connect localhost:6000" in cmd

    def test_genymotion_uses_5555(self):
        assert adb_connect.CONNECTION_TEMPLATES["genymotion"].command == \
            "adb connect <public-ip>:5555"

    def test_corellium_uses_5001(self):
        assert adb_connect.CONNECTION_TEMPLATES["corellium"].command == \
            "adb connect localhost:5001"

    def test_custom_is_empty(self):
        assert adb_connect.CONNECTION_TEMPLATES["custom"].command == ""

    def test_hint_keys_resolve(self):
        from core.i18n import t
        for tmpl in adb_connect.CONNECTION_TEMPLATES.values():
            # Must resolve to a non-empty localized string in the base locale.
            assert t(tmpl.hint_key).strip()
