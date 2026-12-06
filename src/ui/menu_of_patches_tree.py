"""
Menu of Patches dạng cây — mô phỏng Lucky Patcher.
Double-click để kích hoạt action.

v2 (2026):
  - Action key chuẩn cho change_perms.
  - Preselect finding action nếu có (vd: license → highlight License submenu).
  - Sync signals với MenuOfPatchesDialog.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from core.i18n import t

# Marker stored in the UserRole of description ("Explanation") rows so they are
# distinguishable from real action leaves (which carry a real action key).
_DESC_SENTINEL = "__description__"

# Map a scan color to (emoji, i18n key under "colors"). Labels are resolved
# at render time via t() so a language switch re-renders translated badges.
_COLOR_KEYS = {
    "green": ("🟢", "license"),
    "blue": ("🔵", "ads"),
    "cyan": ("🔵", "ads"),
    "yellow": ("🟡", "custom_patch"),
    "purple": ("🟣", "system_boot"),
    "magenta": ("🟣", "system_boot"),
    "orange": ("🟠", "system"),
    "red": ("🔴", "protected"),
    "white": ("⚪", "clean"),
}


def _color_label(color: str) -> str:
    emoji, key = _COLOR_KEYS.get(color, ("", ""))
    if not key:
        return color
    return f"{emoji} {t('colors.' + key)}"


class MenuOfPatchesTreeDialog(QDialog):
    action_requested = pyqtSignal(str)

    def __init__(
        self,
        app_name: str,
        package: str,
        colors: list[str] | None = None,
        findings: list[dict] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.app_name = app_name
        self.package = package
        self.colors = colors or []
        self.findings = findings or []

        self.setWindowTitle(
            t("menu_of_patches_tree.title", name=app_name)
        )

        from PyQt6.QtWidgets import QApplication
        screen = QApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            self.resize(
                min(600, int(avail.width() * 0.5)),
                min(720, int(avail.height() * 0.85)),
            )
            self.setMinimumSize(520, 400)
        else:
            self.resize(600, 720)

        self._init_ui()

    # ============================================================
    # UI
    # ============================================================
    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        # Header
        title = QLabel(
            f"<b style='font-size:14px;'>{self.app_name}</b>"
        )
        title.setStyleSheet("color: #f0f6fc;")
        layout.addWidget(title)

        pkg = QLabel(f"Package: {self.package}")
        pkg.setStyleSheet("color:#8b949e; font-size:11px;")
        pkg.setWordWrap(True)
        layout.addWidget(pkg)

        # Color badges
        if self.colors:
            badges = "  |  ".join(
                _color_label(c) for c in self.colors
            )
            badge = QLabel(badges)
            badge.setStyleSheet(
                "color:#58a6ff; font-size:11px;"
            )
            badge.setWordWrap(True)
            layout.addWidget(badge)

        # Hint
        hint = QLabel(
            f"<i style='color:#6e7681; font-size:10px;'>"
            f"{t('menu_of_patches_tree.hint')}</i>"
        )
        layout.addWidget(hint)

        # Tree
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(20)
        self.tree.setAnimated(True)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.setWordWrap(True)
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        self._build_tree()
        layout.addWidget(self.tree, 1)

        # Close button
        btns = QHBoxLayout()
        btns.addStretch()
        close = QPushButton(t("dialog.common.close"))
        close.clicked.connect(self.accept)
        btns.addWidget(close)
        layout.addLayout(btns)

    # ============================================================
    # TREE
    # ============================================================
    def _build_tree(self) -> None:
        root = QTreeWidgetItem(
            self.tree, [t("menu_of_patches_tree.root")]
        )
        root.setExpanded(True)

        # === Create Modified APK section ===
        rebuild = QTreeWidgetItem(
            root, [t("menu_of_patches_tree.create_modified")]
        )
        rebuild.setExpanded(True)

        self._add_leaf(
            rebuild, t("menu_of_patches_tree.multi_patch"),
            "open_rebuild",
        )

        # License submenu
        lic = QTreeWidgetItem(
            rebuild, [t("menu_of_patches_tree.license_header")]
        )
        lic.setExpanded(self._has_finding("license"))
        self._add_leaf(lic, t("menu_of_patches_tree.license_auto"),
                       "license:auto")
        self._add_leaf(lic, t("menu_of_patches_tree.license_dex"),
                       "license:dex")
        self._add_leaf(lic, t("menu_of_patches_tree.license_reverse"),
                       "license:reverse")
        self._add_leaf(lic, t("menu_of_patches_tree.license_extreme"),
                       "license:extreme")
        self._add_leaf(lic, t("menu_of_patches_tree.license_amazon"),
                       "license:amazon")
        self._add_leaf(lic, t("menu_of_patches_tree.license_samsung"),
                       "license:samsung")

        # Ads submenu
        ads = QTreeWidgetItem(
            rebuild, [t("menu_of_patches_tree.ads_header")]
        )
        ads.setExpanded(self._has_finding("ads"))
        self._add_leaf(ads, t("menu_of_patches_tree.ads_remove"), "ads:remove")
        self._add_leaf(ads, t("menu_of_patches_tree.ads_offline"), "ads:offline")
        self._add_leaf(ads, t("menu_of_patches_tree.ads_links"), "ads:links")
        self._add_leaf(
            ads, t("menu_of_patches_tree.ads_full_offline"), "ads:full_offline"
        )
        self._add_leaf(
            ads, t("menu_of_patches_tree.ads_reward"), "ads:reward"
        )

        # IAP submenu
        iap = QTreeWidgetItem(
            rebuild, [t("menu_of_patches_tree.iap_header")]
        )
        iap.setExpanded(self._has_finding("iap"))
        self._add_leaf(iap, t("menu_of_patches_tree.iap_dex"), "iap:dex")
        self._add_leaf(iap, t("menu_of_patches_tree.iap_proxy"), "iap:proxy")
        self._add_leaf(iap, t("menu_of_patches_tree.iap_aidl"), "aidl_proxy")

        # Misc
        misc = QTreeWidgetItem(rebuild, [t("menu_of_patches_tree.misc")])
        misc.setExpanded(True)
        self._add_leaf(
            misc, t("menu_of_patches_tree.change_perms"), "change_perms"
        )
        self._add_leaf(
            misc, t("menu_of_patches_tree.strip_dangerous_perms"),
            "privacy:strip_dangerous_perms",
        )
        self._add_leaf(misc, t("menu_of_patches_tree.resign"), "resign")
        self._add_leaf(misc, t("menu_of_patches_tree.custom"), "custom")
        self._add_leaf(misc, t("menu_of_patches_tree.sig_disable"),
                       "sig_disable")
        self._add_leaf(misc, t("menu_of_patches_tree.sig_integrity"),
                       "sig_integrity")
        self._add_leaf(misc, t("menu_of_patches_tree.sig_fake_archive"),
                       "sig_fake_archive")
        self._add_leaf(misc, t("menu_of_patches_tree.sig_killer"),
                       "sig_killer")
        self._add_leaf(
            misc, t("menu_of_patches_tree.disable_crc"),
            "integrity:disable_crc",
        )

        # Network submenu
        net = QTreeWidgetItem(
            rebuild, [t("menu_of_patches_tree.network_header")]
        )
        net.setExpanded(self._has_finding("net"))
        self._add_leaf(
            net, t("menu_of_patches_tree.net_offline"), "net:offline"
        )

        # === Direct actions ===
        layout = QTreeWidgetItem(
            root, [t("menu_of_patches_tree.direct_actions")]
        )
        layout.setExpanded(True)

        self._add_leaf(
            layout, t("menu_of_patches_tree.remove_license"),
            "remove_license",
        )
        self._add_leaf(
            layout, t("menu_of_patches_tree.remove_ads"),
            "remove_ads",
        )
        self._add_leaf(
            layout, t("menu_of_patches_tree.iap_emulation"),
            "iap_emulation",
        )
        self._add_leaf(
            layout, t("menu_of_patches_tree.apply_custom_patch"),
            "apply_custom_patch",
        )
        self._add_leaf(
            layout, t("menu_of_patches_tree.compatible_patches"),
            "compatible_patches",
        )
        self._add_leaf(
            layout, t("menu_of_patches.more_tweaks"),
            "open_tweaks",
        )
        self._add_leaf(
            layout, t("menu_of_patches_tree.change_perms"),
            "change_perms",
        )

        # === Other ===
        other = QTreeWidgetItem(root, [t("menu_of_patches_tree.other")])
        other.setExpanded(True)
        self._add_leaf(
            other, t("toolbox_menu.clone_app"), "clone_app"
        )
        self._add_leaf(other, t("menu_of_patches_tree.backup"), "backup")
        self._add_leaf(other, t("menu_of_patches_tree.launch"), "launch")
        self._add_leaf(other, t("menu_of_patches_tree.app_info"), "info")

    def _add_leaf(
        self,
        parent: QTreeWidgetItem,
        text: str,
        action: str,
    ) -> None:
        item = QTreeWidgetItem(parent, [text])
        item.setData(0, Qt.ItemDataRole.UserRole, action)

        # Collapsible "Explanation": a short description shown as an indented,
        # grey, italic child row. The leaf's expand/collapse arrow toggles it,
        # giving each mode a small description without cluttering the tree.
        desc = self._describe(action)
        item.setToolTip(0, desc or f"Action: {action}")
        if desc:
            child = QTreeWidgetItem(item, [desc])
            child.setForeground(0, QColor("#8b949e"))
            font = QFont(child.font(0))
            font.setItalic(True)
            font.setPointSize(max(8, font.pointSize() - 1))
            child.setFont(0, font)
            # The description row is informational only: it carries no action,
            # so double-clicking it does nothing. Keep it non-editable.
            child.setFlags(
                (child.flags() | Qt.ItemFlag.ItemIsEnabled)
                & ~Qt.ItemFlag.ItemIsEditable
            )
            child.setData(0, Qt.ItemDataRole.UserRole, _DESC_SENTINEL)

    # Map each action to its description i18n key. Reuses the rich ``actions.*``
    # tooltips where they exist; falls back to ``menu_of_patches_tree.desc_*``.
    _DESC_KEYS = {
        "license:auto": "actions.license_auto",
        "license:dex": "menu_of_patches_tree.desc_license_dex",
        "license:reverse": "menu_of_patches_tree.desc_license_reverse",
        "license:extreme": "menu_of_patches_tree.desc_license_extreme",
        "license:amazon": "menu_of_patches_tree.desc_license_amazon",
        "license:samsung": "menu_of_patches_tree.desc_license_samsung",
        "ads:remove": "actions.ads_remove",
        "ads:offline": "menu_of_patches_tree.desc_ads_offline",
        "ads:links": "menu_of_patches_tree.desc_ads_links",
        "ads:full_offline": "menu_of_patches_tree.desc_ads_full_offline",
        "ads:reward": "actions.ads_reward",
        "iap:dex": "actions.iap_dex",
        "iap:proxy": "menu_of_patches_tree.desc_iap_proxy",
        "aidl_proxy": "actions.aidl_proxy",
        "change_perms": "actions.change_perms",
        "privacy:strip_dangerous_perms": "actions.strip_dangerous_perms",
        "integrity:disable_crc": "actions.disable_crc",
        "net:offline": "actions.net_offline",
        "resign": "actions.resign",
        "custom": "actions.custom",
        "sig_disable": "actions.sig_disable",
        "sig_integrity": "actions.sig_integrity",
        "sig_fake_archive": "actions.sig_fake_archive",
        "sig_killer": "actions.sig_killer",
        "remove_license": "actions.remove_license",
        "remove_ads": "actions.remove_ads",
        "iap_emulation": "actions.iap_emulation",
        "apply_custom_patch": "actions.apply_custom_patch",
        "compatible_patches": "actions.compatible_patches",
        "open_rebuild": "actions.open_rebuild",
        "clone_app": "actions.clone",
        "backup": "actions.backup",
        "launch": "actions.launch",
        "info": "actions.info",
    }

    def _describe(self, action: str) -> str:
        key = self._DESC_KEYS.get(action)
        if not key:
            return ""
        text = t(key)
        # ``t`` returns the key itself when a translation is missing.
        return "" if text == key else text

    def _has_finding(self, ftype: str) -> bool:
        return any(
            f.get("type") == ftype for f in self.findings
        )

    # ============================================================
    # EVENT
    # ============================================================
    def _on_double_click(
        self, item: QTreeWidgetItem, _col: int,
    ) -> None:
        action = item.data(0, Qt.ItemDataRole.UserRole)
        if not action or action == _DESC_SENTINEL:
            return
        self.action_requested.emit(action)
        self.accept()
