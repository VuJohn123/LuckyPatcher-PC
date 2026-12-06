"""
Rebuild dialog (tree) — tree per patch, checkbox to select.

v3 (2026):
  - Fix: summary label created BEFORE _build_tree.
  - Fix: _update_summary method defined.
  - Signal rebuild_requested(str) — controller intercepts.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from core.i18n import t

from .preview_dialog import PreviewDialog

# The "Tweaks & Network" leaves, grouped by theme. Shared with TweaksDialog so
# the dedicated dialog and the tree stay in lockstep. This is the full set —
# every tweak (including the experimental ones) lives here.
TWEAKS_TREE_STRUCTURE: list[
    tuple[str, list[tuple[str, str, str | None]]]
] = [
    ("rebuild_tree.group.net", [
        ("rebuild_tree.tweaks.ssl_pinning", "net", "ssl_pinning"),
        ("rebuild_tree.tweaks.cleartext", "net", "cleartext"),
        ("rebuild_tree.tweaks.native_ssl", "native", "ssl_unpin"),
    ]),
    ("rebuild_tree.group.privacy", [
        ("rebuild_tree.tweaks.privacy_trackers", "privacy", "trackers"),
    ]),
    ("rebuild_tree.group.capture", [
        ("rebuild_tree.tweaks.flag_secure", "ui", "flag_secure"),
        ("rebuild_tree.tweaks.force_update", "ui", "force_update"),
        ("rebuild_tree.tweaks.rating_prompt", "ui", "rating_prompt"),
    ]),
    ("rebuild_tree.group.debug", [
        ("rebuild_tree.tweaks.debuggable", "debug", "debuggable"),
        ("rebuild_tree.tweaks.backup_enable", "backup", "enable"),
        ("rebuild_tree.tweaks.anti_analysis", "anti", "analysis"),
    ]),
]

# Section 1 — the classic Lucky Patcher patch set ("Others"). The new
# "rewarded ad" leaf is intentionally excluded here; it lives under Custom.
ORIGINAL_TREE_GROUPS: list[
    tuple[str, list[tuple[str, str, str | None]]]
] = [
    ("rebuild_tree.group.license", [
        ("rebuild_tree.license.auto", "license", "auto"),
        ("rebuild_tree.license.dex", "license", "dex"),
        ("rebuild_tree.license.reverse", "license", "reverse"),
        ("rebuild_tree.license.extreme", "license", "extreme"),
        ("rebuild_tree.license.amazon", "license", "amazon"),
        ("rebuild_tree.license.samsung", "license", "samsung"),
        ("rebuild_tree.license.pairip", "pairip", "bypass"),
    ]),
    ("rebuild_tree.group.ads", [
        ("rebuild_tree.ads.remove", "ads", "remove"),
        ("rebuild_tree.ads.offline", "ads", "offline"),
        ("rebuild_tree.ads.links", "ads", "links"),
        ("rebuild_tree.ads.full_offline", "ads", "full_offline"),
    ]),
    ("rebuild_tree.group.iap", [
        ("rebuild_tree.iap.dex", "iap", "dex"),
        ("rebuild_tree.iap.proxy", "iap", "proxy"),
        ("rebuild_tree.iap.aidl", "aidl_proxy", None),
    ]),
    ("rebuild_tree.group.other", [
        ("rebuild_tree.other.change_perms", "change_perms", None),
        ("rebuild_tree.other.resign", "resign", None),
        ("rebuild_tree.other.custom", "custom", None),
        ("rebuild_tree.other.sig_disable", "sig_disable", None),
        ("rebuild_tree.other.sig_integrity", "sig_integrity", None),
        ("rebuild_tree.other.sig_killer", "sig_killer", None),
        ("rebuild_tree.other.sig_fake_archive", "sig_fake_archive", None),
    ]),
]

# Section 2 — Custom: every new feature we added, surfaced together to
# acknowledge them. Headed by the rewarded-ad leaf (group_key None → rendered
# directly under the section), then the themed tweak groups.
CUSTOM_TREE_GROUPS: list[
    tuple[str | None, list[tuple[str, str, str | None]]]
] = [
    (None, [("rebuild_tree.ads.reward", "ads", "reward")]),
] + TWEAKS_TREE_STRUCTURE

# Top-level sections: (section_key, groups). A group key of None renders its
# leaves directly under the section (no group header).
TREE_SECTIONS: list[
    tuple[str, list[tuple[str | None, list[tuple[str, str, str | None]]]]]
] = [
    ("rebuild_tree.section.original", ORIGINAL_TREE_GROUPS),
    ("rebuild_tree.section.custom", CUSTOM_TREE_GROUPS),
]


class RebuildTreeDialog(QDialog):
    rebuild_requested = pyqtSignal(str)

    def __init__(
        self,
        app_name: str,
        package: str = "",
        preselected_action: str | None = None,
        parent=None,
        preselected_keys: list[str] | None = None,
    ):
        super().__init__(parent)
        self.app_name = app_name
        self.package = package
        self.preselected = preselected_action
        self.preselected_keys = preselected_keys or []
        self.item_map: dict[str, QTreeWidgetItem] = {}

        # Summary label reference (initialized None — set in _init_ui)
        self.summary_lbl: QLabel | None = None

        self.setWindowTitle(
            t("rebuild_tree.title", name=app_name)
        )

        from PyQt6.QtWidgets import QApplication
        screen = QApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            w = min(640, int(avail.width() * 0.5))
            h = min(720, int(avail.height() * 0.85))
            self.resize(w, h)
            self.setMinimumSize(520, 400)
        else:
            self.resize(640, 720)

        self._init_ui()
        if preselected_action:
            self._preselect(preselected_action)
        if self.preselected_keys:
            self._preselect_keys(self.preselected_keys)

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

        # === Tree ===
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(18)
        self.tree.setAnimated(True)
        self.tree.itemChanged.connect(self._on_item_changed)

        # === Summary label BEFORE _build_tree ===
        self.summary_lbl = QLabel(
            t("rebuild_tree.summary", count=0)
        )
        self.summary_lbl.setStyleSheet(
            "color:#58a6ff; font-size:11px; font-weight:bold;"
        )

        # Build tree AFTER summary_lbl exists
        self._build_tree()
        layout.addWidget(self.tree, 1)

        # Add summary label to layout
        layout.addWidget(self.summary_lbl)

        # Advanced
        adv = QGroupBox(t("rebuild_tree.advanced"))
        adv_layout = QVBoxLayout(adv)
        adv_layout.setSpacing(6)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel(t("rebuild_tree.key_type")))
        self.key_combo = QComboBox()
        self.key_combo.addItems(
            ["testkey", "platform", "media", "shared"]
        )
        row1.addWidget(self.key_combo)
        row1.addStretch()
        adv_layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel(t("rebuild_tree.forced_pkg")))
        self.pkg_spin = QSpinBox()
        self.pkg_spin.setRange(1, 127)
        self.pkg_spin.setValue(127)
        row2.addWidget(self.pkg_spin)
        row2.addStretch()
        adv_layout.addLayout(row2)

        layout.addWidget(adv)

        # Buttons
        btns = QHBoxLayout()
        preview = QPushButton(t("rebuild_tree.btn_preview"))
        preview.clicked.connect(self._show_preview)
        btns.addWidget(preview)

        select_all = QPushButton(t("rebuild_tree.btn_select_all"))
        select_all.clicked.connect(self._select_all)
        btns.addWidget(select_all)

        deselect = QPushButton(t("rebuild_tree.btn_deselect"))
        deselect.clicked.connect(self._deselect_all)
        btns.addWidget(deselect)

        btns.addStretch()

        build = QPushButton(t("rebuild_tree.btn_build"))
        build.setStyleSheet(
            "background-color:#238636; color:white; font-weight:bold;"
            " padding:8px 20px; border-radius:6px;"
        )
        build.clicked.connect(self._on_build)
        btns.addWidget(build)

        cancel = QPushButton(t("dialog.common.cancel"))
        cancel.clicked.connect(self.reject)
        btns.addWidget(cancel)
        layout.addLayout(btns)

    # ============================================================
    # TREE BUILD
    # ============================================================
    def _build_tree(self) -> None:
        self.tree.blockSignals(True)

        root = QTreeWidgetItem(
            self.tree, [t("rebuild_tree.root")]
        )
        root.setExpanded(True)
        root.setFlags(
            root.flags() & ~Qt.ItemFlag.ItemIsUserCheckable
        )

        for section_key, groups in TREE_SECTIONS:
            section = QTreeWidgetItem(root, [t(section_key)])
            section.setExpanded(True)
            # Sections are organizational headers, not selectable.
            section.setFlags(
                section.flags() & ~Qt.ItemFlag.ItemIsUserCheckable
            )

            for group_key, leaves in groups:
                if group_key is None:
                    # Leaves rendered directly under the section.
                    for leaf_key, name, mode in leaves:
                        self._add_leaf(section, t(leaf_key), name, mode)
                    continue

                grp = QTreeWidgetItem(section, [t(group_key)])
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
    # SUMMARY
    # ============================================================
    def _update_summary(self) -> None:
        """Update the label counting selected patches."""
        if self.summary_lbl is None:
            return
        n = len(self._collect_selection())
        self.summary_lbl.setText(
            t("rebuild_tree.summary", count=n)
        )

    # ============================================================
    # PRESELECT / SELECTION
    # ============================================================
    def _preselect(self, action: str) -> None:
        for key, item in self.item_map.items():
            if key == action or key.startswith(action + ":"):
                item.setCheckState(0, Qt.CheckState.Checked)

    def _preselect_keys(self, keys: list[str]) -> None:
        """Preselect exact tree keys (e.g. ``license:auto``, ``iap:dex``).

        A key matches exactly, or — when it carries no ``:mode`` suffix — every
        ``key:mode`` leaf under it (mirrors :meth:`_preselect`).
        """
        for key, item in self.item_map.items():
            for want in keys:
                if key == want or (
                    ":" not in want and key.startswith(want + ":")
                ):
                    item.setCheckState(0, Qt.CheckState.Checked)
                    break
        self._update_summary()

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
    def _show_preview(self) -> None:
        selected = self._collect_selection()
        if not selected:
            QMessageBox.warning(
                self, t("rebuild_tree.no_selection_title"),
                t("rebuild_tree.no_selection_msg"),
            )
            return
        items = []
        for s in selected:
            if ":" in s:
                name, mode = s.split(":", 1)
                items.append({"label": name, "mode": mode})
            else:
                items.append({"label": s})
        dlg = PreviewDialog(items, self)
        if dlg.exec():
            self._on_build()

    def _on_build(self) -> None:
        selected = self._collect_selection()
        if not selected:
            QMessageBox.warning(
                self, t("rebuild_tree.no_selection_title"),
                t("rebuild_tree.no_selection_msg"),
            )
            return
        self.rebuild_requested.emit(",".join(selected))
        self.accept()

    # ============================================================
    # PUBLIC
    # ============================================================
    def get_key_type(self) -> str:
        return self.key_combo.currentText()

    def get_forced_package_id(self) -> int | None:
        v = self.pkg_spin.value()
        return None if v == 127 else v
