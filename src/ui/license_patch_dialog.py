"""License patch mode selection dialog."""
from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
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


class LicensePatchDialog(QDialog):
    patch_requested = pyqtSignal(str)

    OPTIONS = [
        ("auto", "dialog.license.opt.auto"),
        ("dex", "dialog.license.opt.dex"),
        ("extreme", "dialog.license.opt.extreme"),
        ("reverse", "dialog.license.opt.reverse"),
        ("amazon", "dialog.license.opt.amazon"),
        ("samsung", "dialog.license.opt.samsung"),
    ]

    def __init__(self, app_name: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("dialog.license.title", name=app_name))
        self.setMinimumSize(450, 380)
        self._selected = "auto"
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(t("dialog.license.header")))

        self._group = QButtonGroup(self)
        for key, label_key in self.OPTIONS:
            rb = QRadioButton(t(label_key))
            rb.setChecked(key == self._selected)
            rb.toggled.connect(lambda on, k=key: self._select(k) if on else None)
            self._group.addButton(rb)
            layout.addWidget(rb)

        btns = QHBoxLayout()
        ok = QPushButton(t("dialog.license.btn_apply"))
        ok.clicked.connect(self._apply)
        cancel = QPushButton(t("dialog.common.cancel"))
        cancel.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)

    def _select(self, key: str) -> None:
        self._selected = key

    def _apply(self) -> None:
        self.patch_requested.emit(f"license:{self._selected}")
        self.accept()
