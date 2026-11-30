"""
Compatible Patches dialog — LP-parity "custom patches for this app".

Lists the custom patches (from patch.chelpus.com) whose package/version match
the loaded APK, ranked best-first. Selecting one downloads and applies it
through the normal custom-patch pipeline. A manual-URL escape hatch is offered
for when discovery is offline or empty.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from core.i18n import t


class CompatiblePatchesDialog(QDialog):
    # Emits the chosen patch detail URL to download + apply.
    patch_chosen = pyqtSignal(str)
    # Emits when the user wants to enter a URL manually.
    manual_requested = pyqtSignal()

    def __init__(
        self,
        app_name: str,
        package: str,
        matches: list[dict],
        parent=None,
    ):
        super().__init__(parent)
        self.app_name = app_name
        self.package = package
        self.matches = matches

        self.setWindowTitle(
            t("compatible_patches.title", name=app_name or package)
        )
        self.setMinimumSize(560, 420)

        layout = QVBoxLayout(self)

        header = QLabel(
            t("compatible_patches.header", package=package or app_name)
        )
        header.setStyleSheet("color:#8b949e; font-size:11px;")
        layout.addWidget(header)

        self.list = QListWidget()
        for match in matches:
            label = match.get("name", "?")
            version = match.get("version", "")
            if version:
                label = f"{label}  {version}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, match.get("url", ""))
            desc = match.get("description", "")
            if desc:
                item.setToolTip(desc)
            self.list.addItem(item)
        if matches:
            self.list.setCurrentRow(0)
        layout.addWidget(self.list)

        if not matches:
            empty = QLabel(t("compatible_patches.empty"))
            empty.setStyleSheet("color:#8b949e;")
            empty.setWordWrap(True)
            layout.addWidget(empty)

        buttons = QHBoxLayout()
        self.apply_btn = QPushButton(t("compatible_patches.apply"))
        self.apply_btn.setEnabled(bool(matches))
        self.apply_btn.clicked.connect(self._on_apply)
        buttons.addWidget(self.apply_btn)

        manual_btn = QPushButton(t("compatible_patches.manual"))
        manual_btn.clicked.connect(self.manual_requested.emit)
        buttons.addWidget(manual_btn)

        close_btn = QPushButton(t("compatible_patches.close"))
        close_btn.clicked.connect(self.reject)
        buttons.addWidget(close_btn)

        layout.addLayout(buttons)

    def _on_apply(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        url = item.data(Qt.ItemDataRole.UserRole)
        if not url:
            return
        self.patch_chosen.emit(url)
        self.accept()
