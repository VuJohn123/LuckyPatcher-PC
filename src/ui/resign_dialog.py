"""Resign dialog — chọn key_type + forced package ID."""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
)

from core.i18n import t


class ResignDialog(QDialog):
    # Backward-compat: keep KEY_INFO for legacy test imports.
    # Descriptions are loaded from i18n, not hardcoded here.
    KEY_INFO = {
        "testkey":  "Default test key — used by most apps",
        "platform": "Platform key — Android system apps",
        "media":    "Media key — system media apps",
        "shared":   "Shared key — shared libraries",
    }
    KEY_ORDER = ("testkey", "platform", "media", "shared")

    def __init__(self, app_name: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(
            f"{t('dialog.resign.title')} - {app_name}"
        )
        self.setMinimumSize(460, 340)
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        layout.addWidget(QLabel(
            f"<b>{t('dialog.resign.header')}</b>"
        ))

        # Key type
        key_group = QGroupBox(t("dialog.resign.key_group"))
        kg_layout = QVBoxLayout(key_group)
        self._key_group = QButtonGroup(self)
        for key in self.KEY_ORDER:
            key_label = t(f"dialog.resign.key.{key}")
            desc = t(f"dialog.resign.desc.{key}")
            rb = QRadioButton(f"<b>{key_label}</b> — {desc}")
            rb.setChecked(key == "testkey")
            rb.toggled.connect(
                lambda on, k=key: self._set_key(k) if on else None
            )
            self._key_group.addButton(rb)
            kg_layout.addWidget(rb)
        layout.addWidget(key_group)

        self._key_type = "testkey"

        # Forced package ID
        pkg_group = QGroupBox(t("dialog.resign.pkg_group"))
        pg_layout = QHBoxLayout(pkg_group)
        pg_layout.addWidget(QLabel(t("dialog.resign.pkg_label")))
        self.pkg_spin = QSpinBox()
        self.pkg_spin.setRange(1, 127)
        self.pkg_spin.setValue(127)
        pg_layout.addWidget(self.pkg_spin)
        pg_layout.addStretch()
        layout.addWidget(pkg_group)

        layout.addStretch()

        btns = QHBoxLayout()
        btns.addStretch()
        cancel = QPushButton(t("dialog.common.cancel"))
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        ok = QPushButton(t("dialog.resign.btn_ok"))
        ok.setStyleSheet(
            "background-color:#238636; color:white;"
            "font-weight:bold; padding:8px 20px; border-radius:6px;"
        )
        ok.clicked.connect(self.accept)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def _set_key(self, key: str) -> None:
        self._key_type = key

    def get_key_type(self) -> str:
        return self._key_type

    def get_forced_package_id(self) -> int | None:
        v = self.pkg_spin.value()
        return None if v == 127 else v
