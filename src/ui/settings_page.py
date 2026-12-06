"""
SettingsPage — in-app settings for Lucky Patcher PC.

One ``QGroupBox`` per section so the page stays organized and easy to extend:

  1. Appearance   — base font size / font family (live-applied + persisted).
  2. MCP Server   — running status + start/stop toggle.
  3. Configuration — edit config values directly (no manual file editing);
                     changes are deep-merged and saved to config/default.yaml.

The page never touches files itself: it emits signals that MainWindow wires to
:mod:`core.settings_io` (persistence) and the application stylesheet (apply).
This keeps the widget testable and free of global side effects.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.i18n import t

# Common UI font families offered in the Appearance section. The configured
# value is always injected as well, so a custom family is never lost.
_FONT_FAMILIES = (
    "Segoe UI",
    "Arial",
    "Tahoma",
    "Verdana",
    "Roboto",
    "Consolas",
)


class SettingsPage(QWidget):
    """Organized, scalable settings page (one group box per section)."""

    # font_size (int), font_family (str)
    appearance_changed = pyqtSignal(int, str)
    # nested updates dict, e.g. {"ui": {"font_size": 16}}
    config_changed = pyqtSignal(dict)
    # "start" | "stop"
    mcp_action = pyqtSignal(str)

    def __init__(self, config: dict | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self._config: dict = config or {}
        # (section, key) -> default value (drives type-aware parsing on save)
        self._config_defaults: dict[tuple[str, str], object] = {}
        # (section, key) -> genuinely complex leaf (e.g. list of dicts) that
        # cannot be safely edited as a flat string and stays read-only.
        self._config_readonly: set[tuple[str, str]] = set()
        self._build()
        self.reload_config(self._config)

    # ------------------------------------------------------------------ #
    # Construction
    # ------------------------------------------------------------------ #
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        outer.addWidget(scroll)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(24, 20, 24, 20)
        body_layout.setSpacing(16)
        body_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        body_layout.addWidget(self._build_appearance_section())
        body_layout.addWidget(self._build_mcp_section())
        body_layout.addWidget(self._build_config_section())
        body_layout.addStretch()

        scroll.setWidget(body)

    def _build_appearance_section(self) -> QGroupBox:
        box = QGroupBox(t("settings.appearance"))
        form = QFormLayout(box)
        form.setSpacing(10)
        self._appearance_labels: dict[str, QLabel] = {}

        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(8, 32)
        self.font_size_spin.setValue(14)
        self.font_size_spin.setSuffix(" px")
        self._add_form_row(form, "font_size", t("settings.font_size"),
                           self.font_size_spin)

        self.font_family_combo = QComboBox()
        self.font_family_combo.setEditable(True)
        self.font_family_combo.addItems(_FONT_FAMILIES)
        self._add_form_row(form, "font_family", t("settings.font_family"),
                           self.font_family_combo)

        self.theme_combo = QComboBox()
        self.theme_combo.addItem("Dark", "dark")
        self._add_form_row(form, "theme", t("settings.theme"),
                           self.theme_combo)

        self.btn_apply_appearance = QPushButton(t("settings.apply"))
        self.btn_apply_appearance.clicked.connect(self._on_apply_appearance)
        form.addRow(self.btn_apply_appearance)

        return box

    def _add_form_row(self, form: QFormLayout, key: str, text: str,
                      field: QWidget) -> None:
        label = QLabel(text)
        self._appearance_labels[key] = label
        form.addRow(label, field)

    def _build_mcp_section(self) -> QGroupBox:
        box = QGroupBox(t("settings.mcp_server"))
        layout = QVBoxLayout(box)
        layout.setSpacing(10)

        status_row = QHBoxLayout()
        status_row.addWidget(QLabel(t("settings.mcp_status")))
        self.mcp_status_label = QLabel(t("settings.mcp_stopped"))
        self.mcp_status_label.setStyleSheet("color: #8b949e; font-weight: bold;")
        status_row.addWidget(self.mcp_status_label)
        status_row.addStretch()
        layout.addLayout(status_row)

        btn_row = QHBoxLayout()
        self.btn_mcp_toggle = QPushButton(t("settings.mcp_start"))
        self.btn_mcp_toggle.clicked.connect(self._on_mcp_toggle)
        btn_row.addWidget(self.btn_mcp_toggle)

        self.btn_mcp_refresh = QPushButton(t("settings.mcp_refresh"))
        self.btn_mcp_refresh.clicked.connect(self._on_mcp_refresh)
        btn_row.addWidget(self.btn_mcp_refresh)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        return box

    def _build_config_section(self) -> QGroupBox:
        box = QGroupBox(t("settings.config_editor"))
        layout = QVBoxLayout(box)
        layout.setSpacing(10)

        desc = QLabel(t("settings.config_desc"))
        desc.setStyleSheet("color: #8b949e;")
        desc.setWordWrap(True)
        self.config_desc_label = desc
        layout.addWidget(desc)

        hint = QLabel(t("settings.config_edit_hint"))
        hint.setStyleSheet("color: #6e7681; font-style: italic;")
        hint.setWordWrap(True)
        self.config_hint_label = hint
        layout.addWidget(hint)

        self.config_tree = QTreeWidget()
        self.config_tree.setColumnCount(2)
        self.config_tree.setHeaderLabels(["Key", "Value"])
        self.config_tree.setAlternatingRowColors(True)
        self.config_tree.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        layout.addWidget(self.config_tree)

        btn_row = QHBoxLayout()
        self.btn_config_save = QPushButton(t("settings.config_save"))
        self.btn_config_save.clicked.connect(self._on_config_save)
        btn_row.addWidget(self.btn_config_save)

        self.btn_config_reload = QPushButton(t("settings.config_reload"))
        self.btn_config_reload.clicked.connect(self._on_config_reload)
        btn_row.addWidget(self.btn_config_reload)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        return box

    # ------------------------------------------------------------------ #
    # Appearance
    # ------------------------------------------------------------------ #
    def _on_apply_appearance(self) -> None:
        size = int(self.font_size_spin.value())
        family = self.font_family_combo.currentText().strip() or "Segoe UI"
        self.appearance_changed.emit(size, family)

    def set_appearance(self, font_size: int, font_family: str | None) -> None:
        """Reflect the active appearance in the widgets (no signal)."""
        self.font_size_spin.setValue(int(font_size))
        if font_family:
            idx = self.font_family_combo.findText(font_family)
            if idx >= 0:
                self.font_family_combo.setCurrentIndex(idx)
            else:
                self.font_family_combo.setEditText(font_family)

    # ------------------------------------------------------------------ #
    # MCP server
    # ------------------------------------------------------------------ #
    def _on_mcp_toggle(self) -> None:
        # Button text is "Start" when stopped, "Stop" when running.
        action = "stop" if self.mcp_running else "start"
        self.mcp_action.emit(action)

    def _on_mcp_refresh(self) -> None:
        # Re-emit current state so MainWindow can re-poll the real process.
        self.mcp_action.emit("refresh")

    def set_mcp_running(self, running: bool) -> None:
        """Update the MCP status indicator + toggle button from real state."""
        self.mcp_running = bool(running)
        if running:
            self.mcp_status_label.setText(t("settings.mcp_running"))
            self.mcp_status_label.setStyleSheet(
                "color: #3fb950; font-weight: bold;"
            )
            self.btn_mcp_toggle.setText(t("settings.mcp_stop"))
        else:
            self.mcp_status_label.setText(t("settings.mcp_stopped"))
            self.mcp_status_label.setStyleSheet(
                "color: #8b949e; font-weight: bold;"
            )
            self.btn_mcp_toggle.setText(t("settings.mcp_start"))

    # ------------------------------------------------------------------ #
    # Configuration editor
    # ------------------------------------------------------------------ #
    def reload_config(self, config: dict) -> None:
        """Rebuild the config tree from ``config`` (defaults-guide the types)."""
        self._config = config or {}
        self.config_tree.clear()
        self._config_defaults.clear()
        self._config_readonly.clear()

        sections: dict[str, list[tuple[str, object]]] = {}
        for path, value in _flatten(self._config):
            section, _, key = path.partition(".")
            sections.setdefault(section, []).append((key or path, value))

        for section in sorted(sections):
            parent = QTreeWidgetItem([section, ""])
            parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsEditable)
            for key, value in sections[section]:
                child = QTreeWidgetItem([key, _format_value(value)])
                full = (section, key)
                self._config_defaults[full] = value
                if _is_complex(value):
                    # e.g. a list of dicts — no safe flat-string form.
                    self._config_readonly.add(full)
                    child.setFlags(
                        child.flags() & ~Qt.ItemFlag.ItemIsEditable
                    )
                    child.setBackground(1, QBrush(QColor("#21262d")))
                    child.setToolTip(1, t("settings.config_value_readonly"))
                else:
                    # Editable value cell: the default QTreeWidgetItem flags do
                    # NOT include ItemIsEditable, which is why the editor looked
                    # read-only. Add it explicitly and tint the cell so it's
                    # discoverable.
                    child.setFlags(
                        child.flags() | Qt.ItemFlag.ItemIsEditable
                    )
                    child.setBackground(1, QBrush(QColor("#1f6feb22")))
                    child.setToolTip(
                        1, t("settings.config_value_editable")
                    )
                parent.addChild(child)
            self.config_tree.addTopLevelItem(parent)
        self.config_tree.expandToDepth(0)

    def _on_config_reload(self) -> None:
        # Ask MainWindow for the authoritative on-disk config, then rebuild.
        self.config_changed.emit({"__reload__": True})

    def _on_config_save(self) -> None:
        updates: dict = {}
        for i in range(self.config_tree.topLevelItemCount()):
            section_item = self.config_tree.topLevelItem(i)
            section = section_item.text(0)
            for j in range(section_item.childCount()):
                child = section_item.child(j)
                key = child.text(0)
                if (section, key) in self._config_readonly:
                    continue
                raw = child.text(1)
                default = self._config_defaults.get((section, key))
                value = _parse_value(raw, default)
                if value is None:
                    continue
                # ``key`` may itself be a dotted path (e.g. "safety.enabled")
                # for nested config; expand it so the deep-merge writes the
                # real nested value instead of a literal dotted key (which
                # silently reverted on reload — the "can't edit" symptom).
                full_path = f"{section}.{key}" if key else section
                parts = full_path.split(".")
                node = updates
                for part in parts[:-1]:
                    node = node.setdefault(part, {})
                node[parts[-1]] = value
        if updates:
            self.config_changed.emit(updates)

    # ------------------------------------------------------------------ #
    # Retranslation (live language switch)
    # ------------------------------------------------------------------ #
    def retranslate(self) -> None:
        # Appearance form labels.
        labels = getattr(self, "_appearance_labels", {})
        if "font_size" in labels:
            labels["font_size"].setText(t("settings.font_size"))
        if "font_family" in labels:
            labels["font_family"].setText(t("settings.font_family"))
        if "theme" in labels:
            labels["theme"].setText(t("settings.theme"))
        self.btn_apply_appearance.setText(t("settings.apply"))
        self.config_desc_label.setText(t("settings.config_desc"))
        if hasattr(self, "config_hint_label"):
            self.config_hint_label.setText(t("settings.config_edit_hint"))
        self.btn_mcp_refresh.setText(t("settings.mcp_refresh"))
        self.btn_config_save.setText(t("settings.config_save"))
        self.btn_config_reload.setText(t("settings.config_reload"))
        # Group-box titles + status reflect the current language.
        self._retranslate_group_titles()
        self.set_mcp_running(getattr(self, "mcp_running", False))

    def _retranslate_group_titles(self) -> None:
        boxes = self.findChildren(QGroupBox)
        titles = {
            0: t("settings.appearance"),
            1: t("settings.mcp_server"),
            2: t("settings.config_editor"),
        }
        for idx, box in enumerate(boxes):
            if idx in titles:
                box.setTitle(titles[idx])


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _flatten(data: dict, prefix: str = ""):
    """Yield ``(dotted_path, leaf_value)`` for every non-dict leaf."""
    for key, value in data.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            yield from _flatten(value, f"{path}.")
        else:
            yield path, value


def _is_complex(value: object) -> bool:
    """True for values with no safe flat-string edit form (list of dicts, etc.)."""
    if isinstance(value, (list, tuple)):
        return any(isinstance(v, (dict, list, tuple)) for v in value)
    return isinstance(value, dict)


def _format_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return str(value)


def _parse_value(raw: str, default: object) -> object | None:
    """Parse an edited string back to the type of its default value.

    ``default`` is the original config value (not just its type) so lists can be
    parsed element-by-element. Returns ``None`` to signal "no change /
    unparseable" so the caller can skip the key rather than write a wrong-typed
    value.
    """
    text = raw.strip()
    if isinstance(default, bool):
        return text.lower() in ("true", "1", "yes", "on")
    if isinstance(default, int):
        try:
            return int(text)
        except ValueError:
            return None
    if isinstance(default, float):
        try:
            return float(text)
        except ValueError:
            return None
    if isinstance(default, (list, tuple)):
        if text == "":
            return []
        parts = [p.strip() for p in text.split(",") if p.strip() != ""]
        # Parse each element using the type of the first default element.
        elem_default = default[0] if default else ""
        return [_parse_value(p, elem_default) for p in parts]
    # str / None default: empty -> None, otherwise the literal string.
    if text == "":
        return None
    return text
