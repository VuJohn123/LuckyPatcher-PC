"""
TweaksDialog — dedicated "Tweaks & Network" picker.

A focused, categorized alternative to the full Rebuild tree: it shows only the
Tweaks & Network leaves (grouped by theme) so the user can apply one or more
tweaks without scrolling past License / Ads / IAP / Signature.

Emits ``tweaks_requested(str)`` with a comma-joined list of ``name:mode`` keys
(matching ``core.mode_registry.MODE_MAP``) and is routed through the same
pipeline path as the rebuild tree.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from core.i18n import t

from .rebuild_tree_dialog import TWEAKS_TREE_STRUCTURE


class TweaksDialog(QDialog):
    tweaks_requested = pyqtSignal(str)

    def __init__(
        self,
        app_name: str,
        package: str = "",
        preselected_action: str | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.app_name = app_name
        self.package = package
        self.preselected = preselected_action
        self.item_map: dict[str, QTreeWidgetItem] = {}
        self.summary_lbl: QLabel | None = None

        self.setWindowTitle(t("tweaks_dialog.title", name=app_name))

        from PyQt6.QtWidgets import QApplication
        screen = QApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            w = min(480, int(avail.width() * 0.4))
            h = min(560, int(avail.height() * 0.8))
            self.resize(w, h)
            self.setMinimumSize(420, 360)
        else:
            self.resize(480, 560)

        self._init_ui()
        if preselected_action:
            self._preselect(preselected_action)

    # ============================================================
    # UI
    # ============================================================
    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        layout.addWidget(QLabel(f"<b>{self.app_name}</b>"))
        pkg = QLabel(
            t("rebuild_tree.package_line", package=self.package)
        )
        pkg.setStyleSheet("color:#8b949e; font-size:11px;")
        pkg.setWordWrap(True)
        layout.addWidget(pkg)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(18)
        self.tree.setAnimated(True)
        self.tree.itemChanged.connect(self._on_item_changed)

        self.summary_lbl = QLabel(t("tweaks_dialog.summary", count=0))
        self.summary_lbl.setStyleSheet(
            "color:#58a6ff; font-size:11px; font-weight:bold;"
        )

        self._build_tree()
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.summary_lbl)

        btns = QHBoxLayout()
        select_all = QPushButton(t("rebuild_tree.btn_select_all"))
        select_all.clicked.connect(self._select_all)
        btns.addWidget(select_all)

        deselect = QPushButton(t("rebuild_tree.btn_deselect"))
        deselect.clicked.connect(self._deselect_all)
        btns.addWidget(deselect)

        btns.addStretch()

        apply = QPushButton(t("tweaks_dialog.build"))
        apply.setStyleSheet(
            "background-color:#238636; color:white; font-weight:bold;"
            " padding:8px 20px; border-radius:6px;"
        )
        apply.clicked.connect(self._on_apply)
        btns.addWidget(apply)

        cancel = QPushButton(t("dialog.common.cancel"))
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        layout.addLayout(btns)

    # ============================================================
    # TREE BUILD
    # ============================================================
    def _build_tree(self) -> None:
        self.tree.blockSignals(True)

        root = QTreeWidgetItem(self.tree, [t("rebuild_tree.root")])
        root.setExpanded(True)
        root.setFlags(
            root.flags() & ~Qt.ItemFlag.ItemIsUserCheckable
        )

        for group_key, leaves in TWEAKS_TREE_STRUCTURE:
            grp = QTreeWidgetItem(root, [t(group_key)])
            grp.setExpanded(True)
            grp.setFlags(
                grp.flags() | Qt.ItemFlag.ItemIsAutoTristate
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            grp.setCheckState(0, Qt.CheckState.Unchecked)

            for leaf_key, name, mode in leaves:
                self._add_leaf(grp, t(leaf_key), name, mode)

        self.tree.blockSignals(False)
        self._update_summary()

    def _add_leaf(
        self,
        parent: QTreeWidgetItem,
        text: str,
        name: str,
        mode: str | None,
    ) -> None:
        item = QTreeWidgetItem(parent, [text])
        item.setFlags(
            item.flags() | Qt.ItemFlag.ItemIsUserCheckable
        )
        item.setCheckState(0, Qt.CheckState.Unchecked)
        key = f"{name}:{mode}" if mode else name
        self.item_map[key] = item

    # ============================================================
    # SUMMARY / SELECTION
    # ============================================================
    def _update_summary(self) -> None:
        if self.summary_lbl is None:
            return
        n = len(self._collect_selection())
        self.summary_lbl.setText(
            t("tweaks_dialog.summary", count=n)
        )

    def _preselect(self, action: str) -> None:
        for key, item in self.item_map.items():
            if key == action or key.startswith(action + ":"):
                item.setCheckState(0, Qt.CheckState.Checked)

    def _select_all(self) -> None:
        for item in self.item_map.values():
            item.setCheckState(0, Qt.CheckState.Checked)

    def _deselect_all(self) -> None:
        for item in self.item_map.values():
            item.setCheckState(0, Qt.CheckState.Unchecked)

    def _collect_selection(self) -> list[str]:
        return [
            key for key, item in self.item_map.items()
            if item.checkState(0) == Qt.CheckState.Checked
        ]

    def _on_item_changed(self, _item, _col) -> None:
        self._update_summary()

    # ============================================================
    # ACTIONS
    # ============================================================
    def _on_apply(self) -> None:
        selected = self._collect_selection()
        if not selected:
            QMessageBox.warning(
                self, t("rebuild_tree.no_selection_title"),
                t("rebuild_tree.no_selection_msg"),
            )
            return
        self.tweaks_requested.emit(",".join(selected))
        self.accept()
