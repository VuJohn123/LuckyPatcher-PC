"""UI tests for DeviceConnectDialog — mode switch, templates, scan result handling."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from core import adb_connect
from ui.device_connect_dialog import DeviceConnectDialog


@pytest.fixture
def dialog(qtbot):
    with patch.object(adb_connect, "device_status",
                      return_value={"adb_available": True, "device_connected": False,
                                    "devices": []}):
        dlg = DeviceConnectDialog()
        qtbot.addWidget(dlg)
        yield dlg


class TestModeSwitch:
    def test_starts_in_direct_mode(self, dialog):
        assert dialog.direct_widget.isVisibleTo(dialog)
        assert not dialog.special_widget.isVisibleTo(dialog)

    def test_switch_to_special(self, dialog):
        dialog.mode.setCurrentIndex(1)
        assert not dialog.direct_widget.isVisibleTo(dialog)
        assert dialog.special_widget.isVisibleTo(dialog)


class TestTemplates:
    def test_template_prefills_command(self, dialog):
        dialog.mode.setCurrentIndex(1)
        # Appetize is the first template.
        dialog.tpl_combo.setCurrentIndex(0)
        txt = dialog.cmd_edit.toPlainText()
        assert "appetize.io" in txt
        assert "adb connect localhost:6000" in txt

    def test_custom_template_is_empty(self, dialog):
        dialog.mode.setCurrentIndex(1)
        # Last entry is "custom".
        dialog.tpl_combo.setCurrentIndex(dialog.tpl_combo.count() - 1)
        assert dialog.cmd_edit.toPlainText() == ""

    def test_parse_from_typed_command(self, dialog):
        dialog.mode.setCurrentIndex(1)
        dialog.cmd_edit.setPlainText("adb connect 10.0.0.9:5555")
        conn = adb_connect.parse_connect_command(dialog.cmd_edit.toPlainText())
        assert conn is not None
        assert conn.target == "10.0.0.9:5555"


class TestScanResult:
    def test_scan_found_prefills_first(self, dialog, qtbot):
        with patch.object(adb_connect, "device_status",
                          return_value={"adb_available": True, "device_connected": False,
                                        "devices": []}):
            dialog._on_scan_done(["192.168.1.5:5555", "192.168.1.9:5555"])
        assert dialog.addr_edit.text() == "192.168.1.5:5555"

    def test_scan_none_reports(self, dialog):
        with patch.object(adb_connect, "device_status",
                          return_value={"adb_available": True, "device_connected": False,
                                        "devices": []}):
            dialog._on_scan_done([])
        assert "adb" in dialog.output.toPlainText().lower() or "subnet" in dialog.output.toPlainText().lower()
