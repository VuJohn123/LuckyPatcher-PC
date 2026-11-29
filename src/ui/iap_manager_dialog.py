"""Saved IAP transaction manager dialog."""
from __future__ import annotations

import time

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from core.i18n import t


class IAPManagerDialog(QDialog):
    def __init__(self, iap_manager, parent=None):
        super().__init__(parent)
        self.iap = iap_manager
        self.setWindowTitle(t("dialog.iap_manager.title"))
        self.resize(600, 400)

        layout = QVBoxLayout(self)
        self.list = QListWidget()
        layout.addWidget(self.list)

        btns = QHBoxLayout()
        refresh = QPushButton(t("dialog.iap_manager.refresh"))
        refresh.clicked.connect(self._load)
        delete = QPushButton(t("dialog.iap_manager.delete"))
        delete.clicked.connect(self._delete)
        repeat = QPushButton(t("dialog.iap_manager.repeat"))
        repeat.clicked.connect(self._repeat)
        close = QPushButton(t("dialog.common.close"))
        close.clicked.connect(self.accept)
        btns.addWidget(refresh)
        btns.addWidget(delete)
        btns.addWidget(repeat)
        btns.addStretch()
        btns.addWidget(close)
        layout.addLayout(btns)

        self._load()

    def _load(self) -> None:
        self.list.clear()
        try:
            transactions = self.iap.get_saved_purchases()
        except Exception:
            transactions = []
        for tx in transactions:
            ts = time.strftime(
                "%Y-%m-%d %H:%M", time.localtime(tx.get("timestamp", 0))
            )
            text = (
                f"[{tx.get('id')}] {tx.get('package')} :: "
                f"{tx.get('product')} ({ts})"
            )
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, tx.get("id"))
            self.list.addItem(item)

    def _delete(self) -> None:
        item = self.list.currentItem()
        if not item:
            return
        tid = item.data(Qt.ItemDataRole.UserRole)
        try:
            self.iap.delete_purchase(tid)
            self._load()
        except Exception as e:
            QMessageBox.warning(self, t("dialog.common.error"), str(e))

    def _repeat(self) -> None:
        item = self.list.currentItem()
        if not item:
            return
        tid = item.data(Qt.ItemDataRole.UserRole)
        for tx in self.iap.get_saved_purchases():
            if tx.get("id") == tid:
                self.iap.auto_repeat(tx.get("package"), tx.get("product"))
                QMessageBox.information(
                    self, t("dialog.common.ok"),
                    t("dialog.iap_manager.repeated"),
                )
                return
