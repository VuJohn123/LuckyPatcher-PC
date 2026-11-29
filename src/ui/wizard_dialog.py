"""Simple wizard dialog for beginners."""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from core.i18n import t


class WizardDialog(QDialog):
    OPTIONS = [
        ("iap_dex", "dialog.wizard.opt.iap_dex"),
        ("ads_full_offline", "dialog.wizard.opt.ads_full_offline"),
        ("license:extreme", "dialog.wizard.opt.license_extreme"),
        ("multi:license,ads,iap_dex", "dialog.wizard.opt.multi_full"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("dialog.wizard.title"))
        self.setMinimumSize(450, 320)
        self._selected = "iap_dex"

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"<b>{t('dialog.wizard.header')}</b>"))

        self._group = QButtonGroup(self)
        for key, label_key in self.OPTIONS:
            rb = QRadioButton(t(label_key))
            rb.setChecked(key == self._selected)
            rb.toggled.connect(lambda on, k=key: self._select(k) if on else None)
            self._group.addButton(rb)
            layout.addWidget(rb)

        btns = QHBoxLayout()
        ok = QPushButton(t("dialog.wizard.btn_ok"))
        ok.clicked.connect(self.accept)
        cancel = QPushButton(t("dialog.wizard.btn_cancel"))
        cancel.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def _select(self, key: str) -> None:
        self._selected = key

    def get_mode(self) -> str:
        return self._selected
