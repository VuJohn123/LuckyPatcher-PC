"""
APKDetailWidget — hiển thị thông tin chi tiết APK.

v5 (2026):
- i18n integration: dùng core.i18n.t() cho label chính.
- Row background color cho mỗi finding theo loại.
- Packer warning box.
- "Open Menu of Patches" button.
- Copy-paste support for package name, app name, etc.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QAction, QFont, QKeySequence, QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.i18n import t
from core.version import HOMEBREW_BADGE, HOMEBREW_BADGE_COLOR

# ============================================================
# COLOR SCHEME
# ============================================================
_COLOR_MAP = {
    "green":  ("detail.color.green", "#3fb950"),
    "yellow": ("detail.color.yellow", "#d29922"),
    "blue":   ("detail.color.blue", "#58a6ff"),
    "cyan":   ("detail.color.cyan", "#39c5cf"),
    "purple": ("detail.color.purple", "#a371f7"),
    "magenta": ("detail.color.magenta", "#db61a2"),
    "orange": ("detail.color.orange", "#db6d28"),
    "red":    ("detail.color.red", "#f85149"),
    "white":  ("detail.color.white", "#8b949e"),
}

_ROW_BG = {
    "green":  "#0d2818",
    "blue":   "#0d1e3d",
    "cyan":   "#0d2b2e",
    "yellow": "#2b1e0d",
    "purple": "#1e0d3d",
    "magenta": "#2b0d22",
    "orange": "#2b1409",
    "red":    "#3d0d0d",
}

_ACTION_STYLE = {
    "green": (
        "background-color:#238636; color:#fff;"
        "border:1px solid #2ea043;"
    ),
    "blue": (
        "background-color:#1f6feb; color:#fff;"
        "border:1px solid #388bfd;"
    ),
    "yellow": (
        "background-color:#9e6a03; color:#fff;"
        "border:1px solid #bb8009;"
    ),
    "orange": (
        "background-color:#bd561d; color:#fff;"
        "border:1px solid #db6d28;"
    ),
    "default": (
        "background-color:#21262d; color:#c9d1d9;"
        "border:1px solid #30363d;"
    ),
}

# Derive action từ finding.type nếu finding.action trống
_TYPE_TO_ACTION = {
    "license":      "remove_license",
    "ads":          "remove_ads",
    "iap":          "iap_emulation",
    "custom_patch": "apply_custom_patch",
    "permissions":  "manage_permissions",
}


class APKDetailWidget(QWidget):
    patch_action_requested = pyqtSignal(str)
    rebuild_requested = pyqtSignal()
    menu_of_patches_requested = pyqtSignal()
    select_recommended_requested = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("apkDetailWidget")
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setObjectName("apkDetailScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area = scroll
        self.content_widget = QWidget()
        self.content_widget.setObjectName("apkDetailContent")
        # Fusion style paints QScrollArea viewport with palette Base (#ffffff)
        # which ignores the global dark QSS. A local rule on the content
        # widget is the only reliable way to cover it.
        self.content_widget.setStyleSheet(
            "QWidget#apkDetailContent { background-color: #0d1117; }"
        )
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(16, 16, 16, 16)
        self.content_layout.setSpacing(14)
        scroll.setWidget(self.content_widget)
        main_layout.addWidget(scroll)
        self._rec_panel = None

        # Enable context menu for copy-paste
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        self._setup_shortcuts()

    def _setup_shortcuts(self):
        """Setup keyboard shortcuts for copy/select all."""
        copy_action = QAction(self)
        copy_action.setShortcut(QKeySequence.StandardKey.Copy)
        copy_action.triggered.connect(self._copy_selection)
        self.addAction(copy_action)

        select_all_action = QAction(self)
        select_all_action.setShortcut(QKeySequence.StandardKey.SelectAll)
        select_all_action.triggered.connect(self._select_all)
        self.addAction(select_all_action)

    def _show_context_menu(self, pos):
        """Show context menu with copy options."""
        menu = QMenu(self)

        # Check if there's selected text
        has_selection = self._has_text_selection()

        copy_action = menu.addAction(t("detail.ctx_copy"))
        copy_action.triggered.connect(self._copy_selection)
        copy_action.setEnabled(has_selection)

        copy_all_action = menu.addAction(t("detail.ctx_copy_all"))
        copy_all_action.triggered.connect(self._copy_all_details)

        menu.addSeparator()

        # Copy specific fields
        copy_pkg_action = menu.addAction(t("detail.ctx_copy_package"))
        copy_pkg_action.triggered.connect(self._copy_package_name)

        copy_name_action = menu.addAction(t("detail.ctx_copy_app_name"))
        copy_name_action.triggered.connect(self._copy_app_name)

        copy_version_action = menu.addAction(t("detail.ctx_copy_version"))
        copy_version_action.triggered.connect(self._copy_version)

        copy_sha256_action = menu.addAction(t("detail.ctx_copy_sha256"))
        copy_sha256_action.triggered.connect(self._copy_sha256)

        menu.exec(self.mapToGlobal(pos))

    def _has_text_selection(self) -> bool:
        """Check if any child widget has text selection."""
        # Check content widget and its children
        for child in self.content_widget.findChildren(QLabel):
            if child.hasSelectedText():
                return True
        return False

    def _copy_selection(self):
        """Copy currently selected text from any label."""
        from PyQt6.QtWidgets import QApplication
        clipboard = QApplication.clipboard()
        for child in self.content_widget.findChildren(QLabel):
            if child.hasSelectedText():
                clipboard.setText(child.selectedText())
                return

    def _select_all(self):
        """Select all text in all labels (not practical, but standard shortcut)."""
        # In a detail widget, select all isn't very useful
        # but we provide it for completeness
        pass

    def _copy_all_details(self):
        """Copy all detail text to clipboard."""
        from PyQt6.QtWidgets import QApplication
        clipboard = QApplication.clipboard()
        texts = []
        for child in self.content_widget.findChildren(QLabel):
            text = child.text()
            if text and text.strip():
                texts.append(text)
        clipboard.setText("\n".join(texts))

    def _copy_package_name(self):
        """Copy package name to clipboard."""
        from PyQt6.QtWidgets import QApplication
        clipboard = QApplication.clipboard()
        # Find the package label
        prefix = t("detail.label_package")
        for child in self.content_widget.findChildren(QLabel):
            text = child.text()
            if text.startswith(prefix):
                # Extract package name after the colon
                parts = text.split(":", 1)
                if len(parts) > 1:
                    clipboard.setText(parts[1].strip())
                return

    def _copy_app_name(self):
        """Copy app name to clipboard."""
        from PyQt6.QtWidgets import QApplication
        clipboard = QApplication.clipboard()
        for child in self.content_widget.findChildren(QLabel):
            text = child.text()
            if child.font().bold() and child.font().pointSize() >= 16:
                clipboard.setText(text)
                return

    def _copy_version(self):
        """Copy version to clipboard."""
        from PyQt6.QtWidgets import QApplication
        clipboard = QApplication.clipboard()
        prefix = t("detail.label_version")
        for child in self.content_widget.findChildren(QLabel):
            text = child.text()
            if text.startswith(prefix):
                parts = text.split(":", 1)
                if len(parts) > 1:
                    clipboard.setText(parts[1].strip().split("|")[0].strip())
                return

    def _copy_sha256(self):
        """Copy SHA256 to clipboard."""
        from PyQt6.QtWidgets import QApplication
        clipboard = QApplication.clipboard()
        for child in self.content_widget.findChildren(QLabel):
            text = child.text()
            if text.startswith("SHA256:") or text.startswith("SHA256") and len(text) > 10:
                parts = text.split(":", 1)
                if len(parts) > 1:
                    clipboard.setText(parts[1].strip())
                return

    # ============================================================
    # PUBLIC
    # ============================================================
    def clear(self) -> None:
        self._rec_panel = None
        while self.content_layout.count():
            child = self.content_layout.takeAt(0)
            widget = child.widget()
            if widget is None:
                continue
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()

    def populate(self, analyzer_result: dict) -> None:
        self.clear()
        from core.findings_i18n import localize_findings

        findings = localize_findings(analyzer_result.get("findings", []))
        summary = analyzer_result.get("summary", {})
        colors = analyzer_result.get("colors", ["white"])
        is_homebrew = any(
            f.get("type") == "watermark"
            for f in analyzer_result.get("findings", [])
        )

        self._add_header(summary, is_homebrew)
        self._add_primary_actions()
        self._add_color_bar(colors)
        self._add_packer_warning(findings)
        self._add_limitations_warning(findings)
        self._add_features(findings)
        self._add_quick_actions(findings)
        self.content_layout.addStretch()
        bar = self.scroll_area.verticalScrollBar()
        if bar is not None:
            bar.setValue(0)

    # ============================================================
    # HEADER
    # ============================================================
    def _make_icon_label(self, icon_path: str) -> QLabel:
        """Build the 64×64 header icon.

        Uses the downloaded store icon when available (and loadable); otherwise
        falls back to the generic 📱 placeholder so the header never breaks.
        """
        label = QLabel()
        label.setFixedSize(64, 64)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet(
            "background-color:#161b22; border:1px solid #30363d;"
            "border-radius:12px;"
        )

        pixmap = self._load_icon_pixmap(icon_path)
        if pixmap is not None and not pixmap.isNull():
            label.setPixmap(pixmap)
        else:
            label.setText("📱")
            label.setFont(QFont("Segoe UI", 36))
        return label

    @staticmethod
    def _load_icon_pixmap(icon_path: str) -> QPixmap | None:
        """Load and scale a downloaded icon to fit 64×64 (keep aspect ratio)."""
        if not icon_path:
            return None
        try:
            pm = QPixmap(icon_path)
            if pm.isNull():
                return None
            return pm.scaled(
                64, 64,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        except Exception:  # pragma: no cover - cosmetic
            return None

    def _add_header(self, summary: dict, is_homebrew: bool = False) -> None:
        header = QWidget()
        h = QHBoxLayout(header)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)

        icon = self._make_icon_label(summary.get("icon_path", ""))
        h.addWidget(icon)

        info = QVBoxLayout()
        info.setSpacing(4)

        app_name = summary.get("app_name", "Unknown")
        name = QLabel()
        name.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        name.setStyleSheet("color: #f0f6fc;")
        name.setText(self._elide(app_name, 60))
        name.setToolTip(app_name)
        name.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info.addWidget(name)

        # Home-made (beta) badge — this build is not from the original LP.
        if is_homebrew:
            badge = QLabel(HOMEBREW_BADGE)
            badge.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            badge.setStyleSheet(
                f"color: {HOMEBREW_BADGE_COLOR}; background-color: #21262d;"
                "border: 1px solid #30363d; border-radius: 4px;"
                "padding: 1px 6px;"
            )
            badge.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            info.addWidget(badge)

        package = summary.get("package", "N/A")
        pkg = QLabel()
        pkg.setStyleSheet("color: #8b949e; font-size: 12px;")
        pkg.setText(
            f"{t('detail.label_package')} {self._elide(package, 55)}"
        )
        pkg.setToolTip(package)
        pkg.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info.addWidget(pkg)

        ver = QLabel(
            f"{t('detail.label_version')} {summary.get('version', 'N/A')} | "
            f"{t('detail.label_size')} "
            f"{self._format_size(summary.get('size', 0))}"
        )
        ver.setStyleSheet("color: #6e7681; font-size: 11px;")
        ver.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        info.addWidget(ver)

        # SHA256
        sha256 = summary.get("sha256", "")
        if sha256:
            sha_lbl = QLabel(
                f"{t('detail.label_sha256')} {sha256[:64]}..."
            )
            sha_lbl.setStyleSheet("color: #6e7681; font-size: 10px; font-family: monospace;")
            sha_lbl.setToolTip(sha256)
            sha_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            info.addWidget(sha_lbl)

        h.addLayout(info, 1)
        self.content_layout.addWidget(header)

    # ============================================================
    # PRIMARY ACTIONS
    # ============================================================
    def _add_primary_actions(self) -> None:
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)

        btn_rebuild = QPushButton(t("detail.rebuild_btn"))
        btn_rebuild.setStyleSheet(
            "background-color:#238636; color:white; font-weight:bold;"
            "padding:12px; font-size:13px; border-radius:6px;"
        )
        btn_rebuild.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rebuild.clicked.connect(self.rebuild_requested.emit)
        rl.addWidget(btn_rebuild, 1)

        btn_menu = QPushButton(t("detail.menu_btn"))
        btn_menu.setStyleSheet(
            "background-color:#1f6feb; color:white; font-weight:bold;"
            "padding:12px; font-size:13px; border-radius:6px;"
        )
        btn_menu.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_menu.clicked.connect(self.menu_of_patches_requested.emit)
        rl.addWidget(btn_menu, 1)

        self.content_layout.addWidget(row)

    # ============================================================
    # COLOR BAR
    # ============================================================
    def _add_color_bar(self, colors: list[str]) -> None:
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(12)

        for c in colors:
            key, clr = _COLOR_MAP.get(c, ("", "#8b949e"))
            lbl = QLabel(t(key) if key else "")
            lbl.setStyleSheet(
                f"color: {clr}; font-weight: bold; font-size: 12px;"
            )
            lbl.setToolTip(c.capitalize())
            rl.addWidget(lbl)

        rl.addStretch()
        self.content_layout.addWidget(row)

    # ============================================================
    # PACKER WARNING
    # ============================================================
    def _add_packer_warning(self, findings: list[dict]) -> None:
        for f in findings:
            if f.get("type") == "packer":
                warn = QFrame()
                warn.setStyleSheet(
                    "background-color:#3d1c1c;"
                    "border:1px solid #f85149;"
                    "border-radius:6px;"
                )
                wl = QVBoxLayout(warn)
                wl.setContentsMargins(12, 10, 12, 10)

                title = QLabel(
                    f"<b style='color:#f85149;'>"
                    f"⚠️ {f.get('title', 'Packer detected')}</b>"
                )
                wl.addWidget(title)

                desc = QLabel(f.get("description", ""))
                desc.setStyleSheet(
                    "color: #c9d1d9; font-size: 11px;"
                )
                desc.setWordWrap(True)
                wl.addWidget(desc)

                details = f.get("details", [])
                if details:
                    det = QLabel("• " + "\n• ".join(details))
                    det.setStyleSheet(
                        "color: #8b949e; font-size: 10px;"
                    )
                    det.setWordWrap(True)
                    wl.addWidget(det)

                self.content_layout.addWidget(warn)
                return

    # ============================================================
    # LIMITATIONS WARNING — server/native checks (non-blocking)
    # ============================================================
    def _add_limitations_warning(self, findings: list[dict]) -> None:
        limits = [
            f for f in findings
            if str(f.get("type", "")).startswith("limit_")
        ]
        if not limits:
            return
        box = QFrame()
        box.setStyleSheet(
            "background-color:#2b1409;"
            "border:1px solid #db6d28;"
            "border-radius:6px;"
        )
        bl = QVBoxLayout(box)
        bl.setContentsMargins(12, 10, 12, 10)

        title = QLabel(
            f"<b style='color:#db6d28;'>"
            f"⚠️ {t('detail.limitations_title')}</b>"
        )
        bl.addWidget(title)

        for f in limits:
            sev = f.get("severity", "hard")
            badge = (
                "<span style='color:#f85149;'>[HARD]</span> "
                if sev == "hard"
                else "<span style='color:#d29922;'>[SOFT]</span> "
            )
            item = QLabel(
                f"• {badge}{f.get('title', '')}: {f.get('description', '')}"
            )
            item.setStyleSheet("color: #c9d1d9; font-size: 11px;")
            item.setWordWrap(True)
            item.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            bl.addWidget(item)

        note = QLabel(t("detail.limitations_note"))
        note.setStyleSheet("color: #8b949e; font-size: 10px;")
        note.setWordWrap(True)
        bl.addWidget(note)

        self.content_layout.addWidget(box)

    # ============================================================
    # FEATURES — with colored rows
    # ============================================================
    def _add_features(self, findings: list[dict]) -> None:
        rows = [
            f for f in findings
            if f.get("type") != "packer"
            and not str(f.get("type", "")).startswith("limit_")
        ]
        if not rows:
            return

        group = QGroupBox(t("detail.features_title"))
        outer = QVBoxLayout(group)
        outer.setSpacing(6)
        outer.setContentsMargins(12, 20, 12, 12)

        for f in rows:
            row_widget = self._make_feature_row(f)
            outer.addWidget(row_widget)

        self.content_layout.addWidget(group)

    def _make_feature_row(self, finding: dict) -> QFrame:
        color = finding.get("color")
        if not isinstance(color, str):
            color = ""
        bg = _ROW_BG.get(color, "#161b22")
        border = _COLOR_MAP.get(color, ("", "#30363d"))[1]

        row = QFrame()
        row.setStyleSheet(
            f"QFrame {{"
            f"  background-color: {bg};"
            f"  border: 1px solid #30363d;"
            f"  border-left: 3px solid {border};"
            f"  border-radius: 4px;"
            f"}}"
        )
        h = QHBoxLayout(row)
        h.setContentsMargins(10, 8, 10, 8)
        h.setSpacing(10)

        icon_txt = {
            "green": "🟢", "blue": "🔵", "cyan": "🔵", "yellow": "🟡",
            "purple": "🟣", "magenta": "🟣", "orange": "🟠", "red": "🔴",
        }.get(color, "⚪")
        icon = QLabel(icon_txt)
        icon.setFixedWidth(22)
        icon.setStyleSheet("background: transparent;")
        h.addWidget(icon)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        text_col.setContentsMargins(0, 0, 0, 0)

        title = QLabel(finding.get("title", ""))
        title.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        title.setStyleSheet(
            "color: #f0f6fc; background: transparent;"
        )
        title.setWordWrap(True)
        title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text_col.addWidget(title)

        desc_text = finding.get("description", "")
        if desc_text:
            desc = QLabel(self._elide(desc_text, 130))
            desc.setStyleSheet(
                "color: #8b949e; font-size: 11px; background: transparent;"
            )
            desc.setWordWrap(True)
            desc.setToolTip(desc_text)
            desc.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            text_col.addWidget(desc)

        h.addLayout(text_col, 1)
        return row

    # ============================================================
    # RECOMMENDED PATCHES — adaptive, evidence-bound (advisory)
    # ============================================================
    def set_recommendations(self, plan) -> None:
        """Insert/replace the Recommended Patches panel from a Plan.

        Called after :meth:`populate` (which clears the layout and appends a
        trailing stretch). The panel is inserted *before* that stretch so it
        sits directly under the quick actions.
        """
        self._remove_recommendations()
        if plan is None or plan.is_empty:
            return
        panel = self._build_recommendations(plan)
        self._rec_panel = panel
        # Insert before the trailing stretch (last item, widget() is None).
        idx = self.content_layout.count() - 1
        if idx < 0:
            idx = 0
        self.content_layout.insertWidget(idx, panel)

    def _remove_recommendations(self) -> None:
        panel = getattr(self, "_rec_panel", None)
        if panel is not None:
            self.content_layout.removeWidget(panel)
            panel.hide()
            panel.setParent(None)
            panel.deleteLater()
            self._rec_panel = None

    def _build_recommendations(self, plan):
        group = QGroupBox(t("recommendations.title"))
        v = QVBoxLayout(group)
        v.setSpacing(8)
        v.setContentsMargins(12, 16, 12, 12)

        sub = QLabel(t("recommendations.subtitle"))
        sub.setStyleSheet("color: #8b949e; font-size: 11px;")
        sub.setWordWrap(True)
        v.addWidget(sub)

        for rec in plan.recommendations:
            v.addWidget(self._build_rec_card(rec))

        for rec in plan.limits:
            v.addWidget(self._build_rec_card(rec))

        if plan.conflicts:
            for c in plan.conflicts:
                warn = QLabel(f"⚠️ {c.message}")
                warn.setStyleSheet(
                    "color: #d29922; font-size: 11px;"
                    " background: transparent;"
                )
                warn.setWordWrap(True)
                v.addWidget(warn)

        keys = list(plan.selectable_keys)
        if keys:
            sel = QPushButton(t("recommendations.select_all"))
            sel.setStyleSheet(
                "QPushButton {"
                "  background-color:#238636; color:#fff; font-weight:bold;"
                "  border-radius:6px; padding:8px 16px;"
                "}"
                "QPushButton:hover { background-color:#2ea043; }"
            )
            sel.setCursor(Qt.CursorShape.PointingHandCursor)
            sel.setMinimumHeight(36)
            sel.clicked.connect(
                lambda _=None, k=keys:
                self.select_recommended_requested.emit(k)
            )
            v.addWidget(sel)

        return group

    def _build_rec_card(self, rec):
        card = QFrame()
        border = "#f85149" if not rec.client_patchable else "#30363d"
        card.setStyleSheet(
            "background-color:#161b22; border:1px solid "
            + border + "; border-radius:6px;"
        )
        h = QHBoxLayout(card)
        h.setContentsMargins(10, 8, 10, 8)
        h.setSpacing(8)

        col = QVBoxLayout()
        col.setSpacing(2)

        title_txt = t(rec.title_key)
        if rec.companion:
            title_txt = f"{title_txt} · {t('recommendations.companion')}"
        if not rec.client_patchable:
            title_txt = f"{title_txt} · {t('recommendations.remaining')}"
        title = QLabel(f"<b>{title_txt}</b>")
        title.setStyleSheet("color: #f0f6fc; background: transparent;")
        title.setWordWrap(True)
        col.addWidget(title)

        desc = QLabel(t(rec.desc_key))
        desc.setStyleSheet("color: #8b949e; font-size: 11px;")
        desc.setWordWrap(True)
        col.addWidget(desc)

        badges = [f"{t('recommendations.priority')} {rec.priority}"]
        badges.append(f"{t('recommendations.confidence')}: "
                      f"{t('recommendations.conf_' + rec.confidence)}")
        if rec.order:
            badges.append(t("recommendations.order", value=rec.order))
        if rec.evidence:
            badges.append(
                t("recommendations.evidence", value=", ".join(rec.evidence))
            )
        badge_lbl = QLabel(" | ".join(badges))
        badge_lbl.setStyleSheet("color: #58a6ff; font-size: 10px;")
        badge_lbl.setWordWrap(True)
        col.addWidget(badge_lbl)

        h.addLayout(col, 1)
        return card

    # ============================================================
    # QUICK ACTIONS — robust + i18n
    # ============================================================
    def _add_quick_actions(self, findings: list[dict]) -> None:
        action_items = []
        seen_actions: set[str] = set()

        for f in findings:
            action = self._derive_action(f)
            if not action or action in seen_actions:
                continue
            seen_actions.add(action)
            action_items.append(action)

        if not action_items:
            return

        group = QGroupBox(t("detail.quick_actions"))
        layout = QVBoxLayout(group)
        layout.setSpacing(8)
        layout.setContentsMargins(12, 20, 12, 12)

        for action in action_items:
            btn = self._create_action_button(action)
            if btn is None:
                continue
            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.addWidget(btn)
            wl.addStretch()
            layout.addWidget(wrap)

        self.content_layout.addWidget(group)

    def _derive_action(self, finding: dict) -> str | None:
        action = finding.get("action")
        if action:
            return action
        ftype = finding.get("type", "")
        return _TYPE_TO_ACTION.get(ftype)

    def _create_action_button(
        self, action: str,
    ) -> QPushButton | None:
        action_map = {
            "remove_license": (
                "detail.action_remove_license", "green",
            ),
            "remove_ads": (
                "detail.action_remove_ads", "blue",
            ),
            "iap_emulation": (
                "detail.action_iap", "orange",
            ),
            "apply_custom_patch": (
                "detail.action_custom", "yellow",
            ),
            "manage_permissions": (
                "detail.action_perms", "default",
            ),
            "change_perms": (
                "detail.action_perms", "default",
            ),
            "resign": (
                "detail.action_resign", "default",
            ),
        }
        info = action_map.get(action)
        if not info:
            return None
        i18n_key, style_key = info
        label = t(i18n_key)

        btn = QPushButton(label)
        style = _ACTION_STYLE.get(
            style_key, _ACTION_STYLE["default"]
        )
        btn.setStyleSheet(
            f"QPushButton {{ {style}"
            "  border-radius:6px; padding:10px 16px;"
            "  font-weight:bold; text-align:left;"
            "}"
            "QPushButton:hover { border-color:#58a6ff; }"
        )
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setMinimumHeight(38)
        btn.clicked.connect(
            lambda _=None, a=action:
            self.patch_action_requested.emit(a)
        )
        return btn

    # ============================================================
    # HELPERS
    # ============================================================
    def _elide(self, text: str, max_chars: int) -> str:
        if not text:
            return ""
        if len(text) <= max_chars:
            return text
        return text[:max_chars - 3] + "..."

    def _format_size(self, size_bytes: int) -> str:
        if not size_bytes:
            return "0 B"
        sizes = ["B", "KB", "MB", "GB"]
        i = 0
        size = float(size_bytes)
        while size >= 1024 and i < len(sizes) - 1:
            size /= 1024.0
            i += 1
        return f"{size:.1f} {sizes[i]}"
