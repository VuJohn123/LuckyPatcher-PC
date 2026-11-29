"""IAP emulation mode selection dialog."""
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


class IAPModeDialog(QDialog):
    OPTIONS = [
        ("iap_dex", "dialog.iap_mode.opt.dex"),
        ("iap_proxy", "dialog.iap_mode.opt.proxy"),
        ("aidl_proxy", "dialog.iap_mode.opt.aidl"),
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("dialog.iap_mode.title"))
        self.setMinimumSize(450, 300)
        self._selected = "iap_dex"
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(t("dialog.iap_mode.header")))

        self._group = QButtonGroup(self)
        for key, label_key in self.OPTIONS:
            rb = QRadioButton(t(label_key))
            rb.setChecked(key == self._selected)
            rb.toggled.connect(lambda on, k=key: self._select(k) if on else None)
            self._group.addButton(rb)
            layout.addWidget(rb)

        btns = QHBoxLayout()
        ok = QPushButton(t("dialog.iap_mode.btn_ok"))
        ok.clicked.connect(self.accept)
        cancel = QPushButton(t("dialog.common.cancel"))
        cancel.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def _select(self, key: str) -> None:
        self._selected = key

    def get_mode(self) -> str:
        return self._selected
