"""
DeviceConnectDialog — "Don't know how to connect?" ADB setup wizard.

Shown from the installed-apps empty state. It walks the user through getting a
device visible to ADB, in one of two modes:

  * **Direct** — type ``ip:port`` and Connect (wireless / emulator), or
    Quick-scan the *whole local subnet* (optimized, concurrent) and pick one.
  * **Cloud / special** — paste a provider connect command (e.g. an Appetize.io
    ``ssh -L`` tunnel + ``adb connect``), pick a template, and Run it.

A live checklist ticks green as each prerequisite is satisfied (adb present →
device authorized → visible to ``adb devices``).

All ADB work (connect / scan / special run / status probe) runs on worker
threads and is marshalled back via signals, so the UI never blocks and never
touches Qt off-thread. Closing the dialog cancels any in-flight subnet scan.
"""
from __future__ import annotations

import threading

from PyQt6.QtCore import QEvent, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core import adb_connect
from core.i18n import t


class DeviceConnectDialog(QDialog):
    """Modal-ish wizard that helps the user get a device connected."""

    # Emitted with the new device count once a connection succeeds, so the host
    # window can refresh the installed-apps list.
    devices_connected = pyqtSignal(int)
    # Worker → UI thread marshalling (connect / scan / special / status).
    _connect_done = pyqtSignal(bool, str)
    _scan_done = pyqtSignal(list)
    _special_done = pyqtSignal(bool, str)
    _status_done = pyqtSignal(dict)

    _DONE = "✅"
    _TODO = "⬜"

    # Brand-name template ids shown in the picker (only "custom" is translated;
    # the rest are proper nouns kept verbatim in every locale).
    _TEMPLATES = (
        ("appetize", "Appetize.io"),
        ("genymotion", "Genymotion Cloud"),
        ("corellium", "Corellium"),
        ("browserstack", "BrowserStack"),
        ("saucelabs", "Sauce Labs"),
        ("awsdevicefarm", "AWS Device Farm"),
        ("samsung", "Samsung Remote Test Lab"),
        ("custom", None),  # None → use t("device_connect.tpl_custom")
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("device_connect.title"))
        # Fixed minimum that fits the taller (special) mode so switching modes
        # never triggers a rejected setGeometry (the Qt/Windows warning).
        self.setMinimumSize(500, 640)
        self.resize(500, 640)
        self._closed = False
        self._cancel_scan = threading.Event()
        self._build()
        self._connect_done.connect(self._on_connect_done)
        self._scan_done.connect(self._on_scan_done)
        self._special_done.connect(self._on_special_done)
        self._status_done.connect(self._on_status_done)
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

        # --- mode picker ---
        self.mode = QComboBox()
        self.mode.addItem(t("device_connect.mode_direct"))
        self.mode.addItem(t("device_connect.mode_special"))
        self.mode.currentIndexChanged.connect(self._on_mode_changed)
        layout.addWidget(self.mode)

        # --- direct mode: address row ---
        self.direct_widget = QWidget()
        direct_row = QHBoxLayout(self.direct_widget)
        direct_row.setContentsMargins(0, 0, 0, 0)
        self.addr_edit = QLineEdit()
        self.addr_edit.setPlaceholderText("192.168.1.10:5555")
        self.addr_edit.returnPressed.connect(self._on_connect)
        direct_row.addWidget(self.addr_edit, 1)

        self.btn_connect = QPushButton(t("device_connect.connect"))
        self.btn_connect.clicked.connect(self._on_connect)
        direct_row.addWidget(self.btn_connect)

        self.btn_scan = QPushButton(t("device_connect.quick_scan"))
        self.btn_scan.clicked.connect(self._on_scan)
        direct_row.addWidget(self.btn_scan)
        layout.addWidget(self.direct_widget)

        # --- special mode: template + command ---
        self.special_widget = QWidget()
        special = QVBoxLayout(self.special_widget)
        special.setContentsMargins(0, 0, 0, 0)
        special.setSpacing(6)

        tpl_row = QHBoxLayout()
        tpl_row.addWidget(QLabel(t("device_connect.template")))
        self.tpl_combo = QComboBox()
        for _tid, label in self._TEMPLATES:
            self.tpl_combo.addItem(label if label else t("device_connect.tpl_custom"))
        self.tpl_combo.currentIndexChanged.connect(self._on_template_changed)
        tpl_row.addWidget(self.tpl_combo, 1)
        special.addLayout(tpl_row)

        hint = QLabel(t("device_connect.special_hint"))
        hint.setStyleSheet("color: #8b949e;")
        hint.setWordWrap(True)
        special.addWidget(hint)

        self.cmd_edit = QTextEdit()
        self.cmd_edit.setPlaceholderText(
            "ssh -fN -L6000:localhost:5601 ... && adb connect localhost:6000"
        )
        self.cmd_edit.setMinimumHeight(64)
        self.cmd_edit.setStyleSheet(
            "QTextEdit { background:#0d1117; color:#c9d1d9;"
            " border:1px solid #21262d; border-radius:6px; padding:6px; }"
        )
        special.addWidget(self.cmd_edit)
        self.tpl_hint = QLabel("")
        self.tpl_hint.setStyleSheet("color: #6e7681; font-size: 11px;")
        self.tpl_hint.setWordWrap(True)
        special.addWidget(self.tpl_hint)
        self._on_template_changed(self.tpl_combo.currentIndex())

        self.btn_run = QPushButton(t("device_connect.run"))
        self.btn_run.clicked.connect(self._on_run_special)
        run_row = QHBoxLayout()
        run_row.addStretch()
        run_row.addWidget(self.btn_run)
        special.addLayout(run_row)
        layout.addWidget(self.special_widget)

        self._on_mode_changed(0)  # start in Direct mode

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
        self.output.setMinimumHeight(110)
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
    def _on_mode_changed(self, idx: int) -> None:
        is_direct = idx == 0
        self.direct_widget.setVisible(is_direct)
        self.special_widget.setVisible(not is_direct)

    def _on_template_changed(self, idx: int) -> None:
        tid = self._TEMPLATES[idx][0] if 0 <= idx < len(self._TEMPLATES) else "custom"
        tmpl = adb_connect.CONNECTION_TEMPLATES.get(tid)
        self.cmd_edit.setPlainText(tmpl.command if tmpl else "")
        if hasattr(self, "tpl_hint"):
            self.tpl_hint.setText(t(tmpl.hint_key) if tmpl else "")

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
        """Probe ADB state on a worker thread (never blocks the UI)."""
        def _worker():
            self._status_done.emit(adb_connect.device_status())

        threading.Thread(target=_worker, daemon=True).start()

    def _on_status_done(self, status: dict) -> None:
        if self._closed:
            return
        self._set_check("adb", bool(status.get("adb_available")))
        connected = bool(status.get("device_connected"))
        self._set_check("authorized", connected)
        self._set_check("visible", connected)
        if connected:
            devices = ", ".join(status.get("devices", []))
            self._append(t("device_connect.already_connected", devices=devices))
            self.devices_connected.emit(len(status.get("devices", [])))

    def _append(self, text: str) -> None:
        if not self._closed:
            self.output.append(text)

    # ------------------------------------------------------------------ #
    # Direct mode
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
        if self._closed:
            return
        self.btn_connect.setEnabled(True)
        self._append(msg)
        self._append(
            t("device_connect.connect_ok") if ok
            else t("device_connect.connect_failed")
        )
        self.refresh_status()

    def _on_scan(self) -> None:
        self.btn_scan.setEnabled(False)
        self._cancel_scan.clear()
        # If the user already typed a host, scan just that host's common ports;
        # otherwise scan the whole local subnet (optimized, concurrent).
        parsed = adb_connect.parse_ip_port(self.addr_edit.text().strip())
        if parsed:
            host = parsed[0]
            self._append(t("device_connect.scanning", host=host))

            def _worker_one():
                ports = adb_connect.scan_common_ports(host)
                self._scan_done.emit([f"{host}:{p}" for p in ports])

            threading.Thread(target=_worker_one, daemon=True).start()
            return

        self._append(t("device_connect.scan_subnet"))

        def _worker():
            found = adb_connect.scan_subnet(cancel_event=self._cancel_scan)
            self._scan_done.emit(found)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_scan_done(self, found: list) -> None:
        if self._closed:
            return
        self.btn_scan.setEnabled(True)
        if not found:
            self._append(t("device_connect.scan_none", host=t("device_connect.no_subnet")))
            self.refresh_status()
            return
        self._append(t("device_connect.scan_found_multi", found=", ".join(found)))
        # Pre-fill the first candidate so one more click connects.
        self.addr_edit.setText(found[0])
        self.refresh_status()

    # ------------------------------------------------------------------ #
    # Cloud / special mode
    # ------------------------------------------------------------------ #
    def _on_run_special(self) -> None:
        conn = adb_connect.parse_connect_command(self.cmd_edit.toPlainText())
        if conn is None:
            self._append(t("device_connect.invalid_addr"))
            return
        self.btn_run.setEnabled(False)
        self._append(t("device_connect.running"))

        def _worker():
            ok, msg = adb_connect.run_special(conn)
            self._special_done.emit(ok, msg)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_special_done(self, ok: bool, msg: str) -> None:
        if self._closed:
            return
        self.btn_run.setEnabled(True)
        if msg:
            self._append(msg)
        self._append(
            t("device_connect.run_ok") if ok else t("device_connect.run_failed")
        )
        self.refresh_status()

    # ------------------------------------------------------------------ #
    def closeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt override)
        self._closed = True
        self._cancel_scan.set()
        super().closeEvent(event)
