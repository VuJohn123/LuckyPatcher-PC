"""
DeviceConnectDialog — "Don't know how to connect?" ADB setup wizard.

Shown from the installed-apps empty state. It walks the user through getting a
device visible to ADB:

  * type ``ip:port`` and Connect (wireless / emulator),
  * or Quick-scan the common ADB ports and pick one,
  * a live checklist ticks green as each prerequisite is satisfied
    (adb present → device authorized → visible to ``adb devices``).

All ADB work runs on a worker thread and is marshalled back via signals, so the
UI never blocks and never touches Qt off-thread.
"""
from __future__ import annotations

import threading

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from core import adb_connect
from core.i18n import t


class DeviceConnectDialog(QDialog):
    """Modal-ish wizard that helps the user get a device connected."""

    # Emitted with the new device count once a connection succeeds, so the host
    # window can refresh the installed-apps list.
    devices_connected = pyqtSignal(int)
    # Worker → UI thread marshalling (connect / scan run off the UI thread).
    _connect_done = pyqtSignal(bool, str)
    _scan_done = pyqtSignal(str, list)

    _DONE = "✅"
    _TODO = "⬜"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("device_connect.title"))
        self.setMinimumWidth(460)
        self._build()
        self._connect_done.connect(self._on_connect_done)
        self._scan_done.connect(self._on_scan_done)
        self.refresh_status()

    # ------------------------------------------------------------------ #
    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        intro = QLabel(t("device_connect.intro"))
        intro.setStyleSheet("color: #8b949e;")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        # --- address row ---
        addr_row = QHBoxLayout()
        self.addr_edit = QLineEdit()
        self.addr_edit.setPlaceholderText("192.168.1.10:5555")
        self.addr_edit.returnPressed.connect(self._on_connect)
        addr_row.addWidget(self.addr_edit, 1)

        self.btn_connect = QPushButton(t("device_connect.connect"))
        self.btn_connect.clicked.connect(self._on_connect)
        addr_row.addWidget(self.btn_connect)

        self.btn_scan = QPushButton(t("device_connect.quick_scan"))
        self.btn_scan.clicked.connect(self._on_scan)
        addr_row.addWidget(self.btn_scan)
        layout.addLayout(addr_row)

        # --- checklist ---
        self._checks: dict[str, QLabel] = {}
        for key, label in (
            ("adb", t("device_connect.check_adb")),
            ("authorized", t("device_connect.check_authorized")),
            ("visible", t("device_connect.check_visible")),
        ):
            row = QHBoxLayout()
            mark = QLabel(self._TODO)
            mark.setFixedWidth(18)
            text = QLabel(label)
            text.setStyleSheet("color: #c9d1d9;")
            row.addWidget(mark)
            row.addWidget(text, 1)
            layout.addLayout(row)
            self._checks[key] = mark

        # --- output ---
        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setMinimumHeight(120)
        self.output.setStyleSheet(
            "QTextEdit { background:#0d1117; color:#8b949e;"
            " border:1px solid #21262d; border-radius:6px; padding:6px; }"
        )
        layout.addWidget(self.output, 1)

        # --- footer ---
        foot = QHBoxLayout()
        foot.addStretch()
        close = QPushButton(t("dialog.common.close"))
        close.clicked.connect(self.accept)
        foot.addWidget(close)
        layout.addLayout(foot)

    # ------------------------------------------------------------------ #
    def _set_check(self, key: str, ok: bool) -> None:
        mark = self._checks.get(key)
        if mark is None:
            return
        mark.setText(self._DONE if ok else self._TODO)
        mark.setStyleSheet(
            "color: #3fb950; font-size: 13px;" if ok
            else "color: #6e7681; font-size: 13px;"
        )

    def refresh_status(self) -> None:
        """Re-probe ADB state and update the checklist (runs on the UI thread)."""
        status = adb_connect.device_status()
        self._set_check("adb", bool(status["adb_available"]))
        connected = bool(status["device_connected"])
        self._set_check("authorized", connected)
        self._set_check("visible", connected)
        if connected:
            devices = ", ".join(status["devices"])  # type: ignore[arg-type]
            self._append(t("device_connect.already_connected", devices=devices))
            self.devices_connected.emit(len(status["devices"]))  # type: ignore[arg-type]

    def _append(self, text: str) -> None:
        self.output.append(text)

    # ------------------------------------------------------------------ #
    def _on_connect(self) -> None:
        target = self.addr_edit.text().strip()
        if not adb_connect.parse_ip_port(target):
            self._append(t("device_connect.invalid_addr"))
            return
        self.btn_connect.setEnabled(False)
        self._append(t("device_connect.connecting", target=target))

        def _worker():
            ok, msg = adb_connect.connect(target)
            self._connect_done.emit(ok, msg)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_connect_done(self, ok: bool, msg: str) -> None:
        self.btn_connect.setEnabled(True)
        self._append(msg)
        if ok:
            self._append(t("device_connect.connect_ok"))
        else:
            self._append(t("device_connect.connect_failed"))
        self.refresh_status()

    def _on_scan(self) -> None:
        self.btn_scan.setEnabled(False)
        host = "127.0.0.1"
        parsed = adb_connect.parse_ip_port(self.addr_edit.text().strip())
        if parsed:
            host = parsed[0]
        self._append(t("device_connect.scanning", host=host))

        def _worker():
            ports = adb_connect.scan_common_ports(host)
            self._scan_done.emit(host, ports)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_scan_done(self, host: str, ports: list) -> None:
        self.btn_scan.setEnabled(True)
        if not ports:
            self._append(t("device_connect.scan_none", host=host))
            self.refresh_status()
            return
        found = ", ".join(f"{host}:{p}" for p in ports)
        self._append(t("device_connect.scan_found", found=found))
        # Pre-fill the first candidate so one more click connects.
        self.addr_edit.setText(f"{host}:{ports[0]}")
        self.refresh_status()
