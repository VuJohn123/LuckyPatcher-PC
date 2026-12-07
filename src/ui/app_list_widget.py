"""App list widget — card-style items with color coding + copy-paste support."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QAction, QKeySequence, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from core.i18n import t

_COLOR_MAP = {
    "green": "#3fb950",
    "yellow": "#d29922",
    "blue": "#58a6ff",
    "cyan": "#39c5cf",
    "purple": "#a371f7",
    "magenta": "#db61a2",
    "orange": "#db6d28",
    "red": "#f85149",
    "white": "#8b949e",
}

_COLOR_EMOJI = {
    "green": "🔑",
    "yellow": "🧩",
    "blue": "📢",
    "cyan": "📢",
    "purple": "⚙️",
    "magenta": "🔄",
    "orange": "📦",
    "red": "🔒",
    "white": "📱",
}

# The toolbar combo shows localized labels, but the filter logic is keyed on
# canonical English names. Map both spellings to the same key.
_FILTER_ALIASES = {
    "all": "All",
    "tất cả": "All",
    "license check": "License check",
    "kiểm tra license": "License check",
    "ads": "Ads",
    "quảng cáo": "Ads",
    "custom patch": "Custom patch",
    "system": "System",
    "hệ thống": "System",
}

# Decoded APK icons memoized by path so the same icon isn't re-decoded from
# disk for every row (the list can show hundreds of apps).
_ICON_CACHE: dict[str, QPixmap] = {}


class _AppItemWidget(QWidget):
    """Card-style item — stripe màu + icon + text vertical-center."""

    def __init__(self, name: str, package: str, colors: list[str],
                 is_patched: bool = False, is_odex: bool = False,
                 icon_path: str | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("appItem")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumHeight(64)

        primary = colors[0] if colors else "white"
        primary_hex = _COLOR_MAP.get(primary, "#8b949e")
        emoji = _COLOR_EMOJI.get(primary, "📱")

        # === Base style (background + border-radius) ===
        self.setStyleSheet("""
            QWidget#appItem {
                background-color: #161b22;
                border: 1px solid #21262d;
                border-radius: 8px;
            }
            QWidget#appItem:hover {
                background-color: #1c232c;
                border-color: #30363d;
            }
            QWidget#appItem[selected="true"] {
                background-color: #1f6feb22;
                border-color: #1f6feb;
            }
        """)

        # === Outer layout: stripe | content ===
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- Left stripe (colored) ---
        stripe = QFrame()
        stripe.setFixedWidth(4)
        stripe.setStyleSheet(
            f"background-color: {primary_hex};"
            "border-top-left-radius: 8px;"
            "border-bottom-left-radius: 8px;"
        )
        outer.addWidget(stripe)

        # --- Content area (padding bên trong) ---
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        content_layout = QHBoxLayout(content)
        content_layout.setContentsMargins(14, 8, 16, 8)
        content_layout.setSpacing(14)

        # Icon 42x42 — real APK icon when available, emoji fallback otherwise.
        icon = QLabel()
        icon.setFixedSize(42, 42)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = self._load_icon_pixmap(icon_path)
        if pixmap is not None:
            icon.setPixmap(pixmap)
            icon.setStyleSheet(
                f"background-color: {primary_hex}22;"
                f"border: 1px solid {primary_hex}55;"
                "border-radius: 10px;"
            )
        else:
            icon.setText(emoji)
            icon.setStyleSheet(
                f"background-color: {primary_hex}22;"
                f"border: 1px solid {primary_hex}55;"
                "border-radius: 10px;"
                "font-size: 20px;"
            )
        content_layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)

        # Text column (VERTICAL CENTER)
        text_col = QVBoxLayout()
        text_col.setSpacing(3)
        text_col.setContentsMargins(0, 0, 0, 0)

        # Row 1: name + clover + badges
        top = QHBoxLayout()
        top.setSpacing(8)
        top.setContentsMargins(0, 0, 0, 0)

        name_lbl = QLabel(name)
        name_lbl.setStyleSheet(
            "color: #f0f6fc; font-size: 13px; font-weight: 600;"
            "background: transparent;"
        )
        top.addWidget(name_lbl)

        if is_patched:
            clover = QLabel("🍀")
            clover.setToolTip(t("app_list.patched_by_lppc"))
            clover.setStyleSheet("font-size: 14px; background: transparent;")
            top.addWidget(clover)

        if is_odex:
            star = QLabel("⭐")
            star.setToolTip(t("app_list.odex_changed"))
            star.setStyleSheet("font-size: 14px; background: transparent;")
            top.addWidget(star)

        if "purple" in colors or "orange" in colors:
            top.addWidget(self._badge("SYS", "#d29922"))
        if "red" in colors:
            top.addWidget(self._badge("PROTECTED", "#f85149"))

        top.addStretch()
        text_col.addLayout(top)

        # Row 2: package
        pkg_lbl = QLabel(package)
        pkg_lbl.setStyleSheet(
            "color: #6e7681; font-size: 10px; background: transparent;"
        )
        text_col.addWidget(pkg_lbl)

        # Wrap text_col trong widget để vertical-center
        text_wrap = QWidget()
        text_wrap.setStyleSheet("background: transparent;")
        text_wrap.setLayout(text_col)
        content_layout.addWidget(text_wrap, 1, Qt.AlignmentFlag.AlignVCenter)

        # Right: color dots
        dots_wrap = QWidget()
        dots_wrap.setStyleSheet("background: transparent;")
        dots = QHBoxLayout(dots_wrap)
        dots.setSpacing(5)
        dots.setContentsMargins(0, 0, 0, 0)
        for c in colors[:6]:
            dot = QLabel()
            dot.setFixedSize(10, 10)
            dot.setStyleSheet(
                f"background-color: {_COLOR_MAP.get(c, '#8b949e')};"
                "border-radius: 5px;"
            )
            dot.setToolTip(c.capitalize())
            dots.addWidget(dot)
        content_layout.addWidget(dots_wrap, 0, Qt.AlignmentFlag.AlignVCenter)

        outer.addWidget(content, 1)

        # Tooltip
        tooltip = [f"<b>{name}</b>", package]
        if colors:
            tooltip.append(
                t("app_list.tooltip_colors")
                + ", ".join(c.capitalize() for c in colors)
            )
        if is_patched:
            tooltip.append(t("app_list.tooltip_patched"))
        self.setToolTip("<br>".join(tooltip))

    @staticmethod
    def _load_icon_pixmap(icon_path: str | None) -> QPixmap | None:
        """Load and scale an APK icon to fit 42×42 (keep aspect ratio).

        The decoded pixmap is memoized by ``icon_path`` so decoding the same
        icon for every list row only happens once.
        """
        if not icon_path:
            return None
        cached = _ICON_CACHE.get(icon_path)
        if cached is not None:
            return cached
        pm = QPixmap(icon_path)
        if pm.isNull():
            return None
        scaled = pm.scaled(
            42, 42,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        _ICON_CACHE[icon_path] = scaled
        return scaled

    def _badge(self, text: str, color: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setStyleSheet(f"""
            color: {color};
            background-color: {color}22;
            border: 1px solid {color}55;
            border-radius: 3px;
            padding: 1px 6px;
            font-size: 9px;
            font-weight: bold;
        """)
        return lbl


class AppListWidget(QListWidget):
    """List widget — card-style items, hover/selected do widget tự xử lý + copy-paste support."""

    app_context_menu_requested = pyqtSignal(str, str, list, list)
    app_action_requested = pyqtSignal(str, str, str)  # (action, package, name)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        self.setSpacing(4)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.setUniformItemSizes(False)

        # Custom widget tự vẽ background → tắt selection style mặc định
        self.setStyleSheet("""
            QListWidget {
                background-color: #0d1117;
                border: none;
                outline: none;
                padding: 6px;
            }
            QListWidget::item {
                background: transparent;
                border: none;
                padding: 0;
                margin: 0;
            }
            QListWidget::item:selected,
            QListWidget::item:hover {
                background: transparent;
            }
        """)

        self.all_items: list[QListWidgetItem] = []
        self.currentItemChanged.connect(self._on_current_changed)

        # Setup keyboard shortcuts for copy-paste
        self._setup_shortcuts()

    def _setup_shortcuts(self):
        """Setup keyboard shortcuts for copy operations."""
        copy_action = QAction(self)
        copy_action.setShortcut(QKeySequence.StandardKey.Copy)
        copy_action.triggered.connect(self._copy_selected_item)
        self.addAction(copy_action)

        select_all_action = QAction(self)
        select_all_action.setShortcut(QKeySequence.StandardKey.SelectAll)
        select_all_action.triggered.connect(self.selectAll)
        self.addAction(select_all_action)

    def _copy_selected_item(self):
        """Copy selected item's package name and app name to clipboard."""
        current = self.currentItem()
        if not current:
            return
        data = current.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        text = f"Name: {data.get('name', '')}\nPackage: {data.get('package', '')}"
        QApplication.clipboard().setText(text)

    # ------------------------------------------------------------------
    def add_app(self, name: str, package: str, colors: list[str],
                is_patched: bool = False, is_odex: bool = False,
                icon_path: str | None = None) -> None:
        findings = self._colors_to_findings(colors)
        item = QListWidgetItem()
        widget = _AppItemWidget(
            name, package, colors, is_patched, is_odex, icon_path
        )
        # sizeHint() ignores the widget's minimumHeight, so the row would be
        # 58px while the card needs 64px and got clipped by 6px at the bottom.
        hint = widget.sizeHint()
        hint.setHeight(max(hint.height(), widget.minimumHeight()))
        item.setSizeHint(hint)
        item.setData(Qt.ItemDataRole.UserRole, {
            "name": name,
            "package": package,
            "colors": colors,
            "findings": findings,
            "is_patched": is_patched,
            "is_odex": is_odex,
        })
        self.addItem(item)
        self.setItemWidget(item, widget)
        self.all_items.append(item)

    # ------------------------------------------------------------------
    def _on_current_changed(self, current, previous) -> None:
        """Highlight selected card bằng property selector."""
        for it in (previous, current):
            if it is None:
                continue
            w = self.itemWidget(it)
            if w is not None:
                w.setProperty("selected", it is current)
                style = w.style()
                if style is not None:
                    style.unpolish(w)
                    style.polish(w)
                w.update()

    # ------------------------------------------------------------------
    def _colors_to_findings(self, colors: list[str]) -> list[dict]:
        findings = []
        if "green" in colors:
            findings.append({"type": "license", "color": "green",
                             "description": t("findings.license.title")})
        if "blue" in colors or "cyan" in colors:
            findings.append({"type": "ads",
                             "color": "cyan" if "cyan" in colors else "blue",
                             "description": t("findings.ads.title")})
        if "purple" in colors:
            findings.append({"type": "system_boot", "color": "purple",
                             "description": t("findings.system_boot.title")})
        if "magenta" in colors:
            findings.append({"type": "system_boot", "color": "magenta",
                             "description": t("findings.system_boot.title")})
        if "orange" in colors:
            findings.append({"type": "system", "color": "orange",
                             "description": t("findings.system.title")})
        if "yellow" in colors:
            findings.append({"type": "custom_patch", "color": "yellow",
                             "description": t("findings.custom_patch.title")})
        if "red" in colors:
            findings.append({"type": "protected", "color": "red",
                             "description": t("findings.protected.desc")})
        return findings

    # ------------------------------------------------------------------
    def _show_context_menu(self, pos):
        item = self.itemAt(pos)
        if not item:
            return
        data = item.data(Qt.ItemDataRole.UserRole)

        menu = QMenu(self)

        act_patches = menu.addAction(t("app_list.context_open_patches"))
        act_patches.triggered.connect(
            lambda: self.app_context_menu_requested.emit(
                data["package"], data["name"],
                data["colors"], data["findings"],
            )
        )

        act_rebuild = menu.addAction(t("app_list.context_rebuild"))
        act_rebuild.triggered.connect(
            lambda: self.app_context_menu_requested.emit(
                data["package"], data["name"],
                data["colors"], data["findings"],
            )
        )

        menu.addSeparator()

        act_copy_pkg = menu.addAction(t("app_list.context_copy_package_name"))
        act_copy_pkg.triggered.connect(
            lambda: QApplication.clipboard().setText(data["package"])
        )

        act_copy_name = menu.addAction(t("app_list.context_copy_app_name"))
        act_copy_name.triggered.connect(
            lambda: QApplication.clipboard().setText(data["name"])
        )

        act_copy_both = menu.addAction(t("app_list.context_copy_both"))
        act_copy_both.triggered.connect(
            lambda: QApplication.clipboard().setText(f"Name: {data['name']}\nPackage: {data['package']}")
        )

        menu.addSeparator()

        act_copy_path = menu.addAction(t("app_list.context_copy_apk_path"))
        act_copy_path.triggered.connect(
            lambda: QApplication.clipboard().setText(f"Package: {data['package']}")
        )

        menu.addSeparator()

        act_backup = menu.addAction(t("app_list.context_backup"))
        act_backup.triggered.connect(
            lambda: self.app_action_requested.emit(
                "backup", data["package"], data["name"]
            )
        )
        act_reinstall = menu.addAction(t("app_list.context_reinstall"))
        act_reinstall.triggered.connect(
            lambda: self.app_action_requested.emit(
                "reinstall", data["package"], data["name"]
            )
        )

        menu.exec(self.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------
    def filter(self, text: str, filter_type: str = "All") -> None:
        """Filter by free text + category.

        `filter_type` may be a canonical English key ("All", "License check",
        "Ads", "Custom patch", "System") or the localized label actually shown
        in the toolbar combo. Comparing against raw combo text used to fail
        for every non-English locale, leaving all rows visible.
        """
        text = (text or "").lower()
        key = _FILTER_ALIASES.get(
            (filter_type or "").strip().lower(), (filter_type or "").strip()
        )
        for item in self.all_items:
            data = item.data(Qt.ItemDataRole.UserRole)
            colors = data.get("colors", [])
            name = data.get("name", "").lower()
            package = data.get("package", "").lower()

            visible = True
            if text and text not in name and text not in package:
                visible = False
            if (
                (key == "License check" and "green" not in colors)
                or (key == "Ads" and "blue" not in colors)
                or (
                    key == "Custom patch"
                    and "yellow" not in colors
                )
                or (
                    key == "System"
                    and not ("purple" in colors or "orange" in colors)
                )
            ):
                visible = False

            item.setHidden(not visible)

    # ------------------------------------------------------------------
    def clear_all(self) -> None:
        self.clear()
        self.all_items.clear()
