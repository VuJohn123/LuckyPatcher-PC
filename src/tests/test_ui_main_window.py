"""
UI test cho MainWindow — layout, shortcuts, drag-drop, page switching.

Mock controller.load_device_apps() để tránh ADB.
"""
from __future__ import annotations

import pytest
from PyQt6.QtCore import QMimeData, Qt, QUrl

from ui.main_window import MainWindow


@pytest.fixture
def window(qtbot, monkeypatch):
    # Ngăn ADB call trong __init__
    monkeypatch.setattr(
        "ui.app_controller.get_installed_apps", lambda: [],
    )
    w = MainWindow()
    qtbot.addWidget(w)
    return w


# ============================================================
# Basic construction
# ============================================================
class TestConstruction:
    def test_window_has_title(self, window):
        assert "Lucky Patcher PC" in window.windowTitle()

    def test_title_includes_version(self, window):
        from core.version import VERSION

        assert VERSION in window.windowTitle()

    def test_window_has_icon(self, window):
        from PyQt6.QtGui import QIcon

        icon = window.windowIcon()
        assert isinstance(icon, QIcon)
        assert not icon.isNull()

    def test_has_stacked_widget_with_3_pages(self, window):
        assert window.stacked.count() == 4

    def test_has_splitter(self, window):
        assert hasattr(window, "main_splitter")
        assert window.main_splitter.count() == 2

    def test_has_log_widget(self, window):
        assert window.log is not None

    def test_has_status_bar(self, window):
        assert window.status_bar is not None

    def test_has_sidebar_buttons(self, window):
        assert window.btn_apps is not None
        assert window.btn_detail is not None
        assert window.btn_tools is not None
        assert window.btn_settings is not None


# ============================================================
# Language selection
# ============================================================
class TestLanguageSelection:
    def test_combo_lists_all_manifest_languages(self, window):
        from core.i18n import SUPPORTED_LANGUAGES
        codes = [
            window.lang_combo.itemData(i)
            for i in range(window.lang_combo.count())
        ]
        assert codes == list(SUPPORTED_LANGUAGES)
        assert codes[0] == "en"

    def test_combo_uses_native_names(self, window):
        assert window.lang_combo.currentText() == "English"
        for code, native in (
            ("ja", "日本語"),
            ("ar", "العربية"),
            ("hi", "हिन्दी"),
            ("th", "ไทย"),
        ):
            index = window.lang_combo.findData(code)
            assert index >= 0
            assert window.lang_combo.itemText(index) == native

    def test_switching_to_arabic_sets_rtl(self, window):
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        assert isinstance(app, QApplication)

        window.lang_combo.setCurrentIndex(window.lang_combo.findData("ar"))
        assert window.controller.get_language() == "ar"
        assert app.layoutDirection() == Qt.LayoutDirection.RightToLeft

        window.lang_combo.setCurrentIndex(window.lang_combo.findData("en"))
        assert window.controller.get_language() == "en"
        assert app.layoutDirection() == Qt.LayoutDirection.LeftToRight


# ============================================================
# Page switching via sidebar
# ============================================================
class TestPageSwitching:
    def test_initial_page_is_apps(self, window):
        assert window.stacked.currentIndex() == 0

    def test_click_detail_switches(self, window, qtbot):
        window.btn_detail.click()
        assert window.stacked.currentIndex() == 1

    def test_click_tools_switches(self, window, qtbot):
        window.btn_tools.click()
        assert window.stacked.currentIndex() == 2

    def test_click_settings_switches(self, window, qtbot):
        window.btn_settings.click()
        assert window.stacked.currentIndex() == 3

    def test_click_apps_back(self, window):
        window.btn_detail.click()
        window.btn_apps.click()
        assert window.stacked.currentIndex() == 0

    def test_escape_returns_to_apps(self, window):
        window.btn_detail.click()
        window._on_escape()
        assert window.stacked.currentIndex() == 0

    def test_sidebar_highlight_follows_back_button(self, window):
        window._show_detail_page()
        assert window.btn_detail.isChecked()
        assert not window.btn_apps.isChecked()
        back = _find_back_button(window)
        assert back is not None
        back.click()
        assert window.stacked.currentIndex() == 0
        assert window.btn_apps.isChecked()
        assert not window.btn_detail.isChecked()

    def test_sidebar_highlight_follows_show_detail_page(self, window):
        window._show_detail_page()
        assert window.btn_detail.isChecked()
        assert not window.btn_apps.isChecked()
        assert not window.btn_tools.isChecked()

    def test_sidebar_highlight_follows_escape(self, window):
        window.btn_tools.click()
        window._on_escape()
        assert window.btn_apps.isChecked()
        assert not window.btn_tools.isChecked()


# ============================================================
# Tools page
# ============================================================
class TestToolsPage:
    def test_tools_page_has_action_buttons(self, window):
        from PyQt6.QtWidgets import QPushButton
        # The tools page (stacked index 2) exposes quick-action buttons.
        tools_page = window.stacked.widget(2)
        buttons = tools_page.findChildren(QPushButton)
        assert len(buttons) >= 6, len(buttons)

    def test_tools_items_tracked_for_retranslate(self, window):
        assert hasattr(window, "_tools_items")
        assert len(window._tools_items) >= 6

    def test_tools_page_buttons_enabled(self, window):
        from PyQt6.QtWidgets import QPushButton
        tools_page = window.stacked.widget(2)
        buttons = tools_page.findChildren(QPushButton)
        assert buttons
        assert all(b.isEnabled() and b.text() for b in buttons)

    def test_tools_table_present(self, window):
        # Issue #2: the tools page exposes a real name/status table.
        from PyQt6.QtWidgets import QTableWidget
        assert hasattr(window, "tools_table")
        assert isinstance(window.tools_table, QTableWidget)
        assert window.tools_table.columnCount() == 4
        assert window.tools_table.rowCount() >= 1

    def test_check_tools_button_present(self, window):
        assert hasattr(window, "btn_check_tools")
        assert window.btn_check_tools.text()

    def test_tools_update_done_populates_rows(self, window):
        # Simulate an update-check result and confirm rows render with versions.
        from core.tool_updater import ToolUpdateInfo

        window._tools_error = ""
        window._tools_update_done([
            ToolUpdateInfo(
                name="apktool", installed="2.9.0", latest="2.10.0",
                update_available=True, download_url="http://x",
            ),
        ])
        assert window.tools_table.rowCount() >= 1
        # Status text for apktool should reflect an available update.
        texts = {
            window.tools_table.item(r, 0).text(): window.tools_table.item(r, 3).text()
            for r in range(window.tools_table.rowCount())
        }
        from core.i18n import t
        assert texts.get("apktool") == t("main_window.tools_status_update")

    def test_mcp_start_handler_exists(self, window):
        # Issue #8: GUI exposes a "Start AI Agent (MCP)" action.
        assert callable(getattr(window, "_on_start_mcp", None))


# ============================================================
# Settings page
# ============================================================
class TestSettingsPage:
    @pytest.fixture(autouse=True)
    def _isolate_config(self, monkeypatch, tmp_path):
        # Never let a Settings-page apply/save touch the real user config.
        import core.settings_io as sio

        monkeypatch.setattr(
            sio, "config_path", lambda: tmp_path / "default.yaml"
        )

    def test_settings_page_present(self, window):
        assert hasattr(window, "settings_page")
        assert window.stacked.widget(3) is window.settings_page

    def test_has_three_sections(self, window):
        from PyQt6.QtWidgets import QGroupBox

        boxes = window.settings_page.findChildren(QGroupBox)
        # Appearance / MCP Server / Configuration — one group box each.
        assert len(boxes) == 3, len(boxes)

    def test_appearance_apply_emits_signal(self, window, qtbot):
        seen = []
        window.settings_page.appearance_changed.connect(
            lambda size, family: seen.append((size, family))
        )
        window.settings_page.font_size_spin.setValue(18)
        window.settings_page.btn_apply_appearance.click()
        assert seen and seen[-1][0] == 18

    def test_config_tree_lists_sections(self, window):
        tree = window.settings_page.config_tree
        assert tree.topLevelItemCount() >= 1
        # Top-level items are config sections (e.g. "ui").
        sections = {tree.topLevelItem(i).text(0)
                    for i in range(tree.topLevelItemCount())}
        assert "ui" in sections

    def test_mcp_toggle_reflects_state(self, window):
        page = window.settings_page
        page.set_mcp_running(True)
        assert page.mcp_running is True
        page.set_mcp_running(False)
        assert page.mcp_running is False

    def test_config_change_persists(self, window, monkeypatch, tmp_path):
        # Redirect persistence to a temp config and confirm a font edit round-trips.
        import core.settings_io as sio

        cfg = tmp_path / "default.yaml"
        monkeypatch.setattr(sio, "config_path", lambda: cfg)
        calls = []
        monkeypatch.setattr(
            sio, "update_config_values",
            lambda updates: (calls.append(updates) or (True, str(cfg), [])),
        )
        window.settings_page.config_changed.emit({"ui": {"font_size": 17}})
        # The first persistence call is the editor's own edit.
        assert calls and calls[0] == {"ui": {"font_size": 17}}

    def test_nested_config_save_expands_dotted_key(
        self, window, monkeypatch, tmp_path,
    ):
        """Editing a nested value (e.g. ``auto_tune.safety.enabled``) must emit
        a real nested mapping, not a literal dotted key (which silently
        reverted on reload — the "can't edit" symptom)."""
        import core.settings_io as sio

        cfg = tmp_path / "default.yaml"
        monkeypatch.setattr(sio, "config_path", lambda: cfg)
        calls = []
        monkeypatch.setattr(
            sio, "update_config_values",
            lambda updates: (calls.append(updates) or (True, str(cfg), [])),
        )
        page = window.settings_page
        page.reload_config({"auto_tune": {"safety": {"enabled": True}}})

        # Find the nested "safety.enabled" child and flip it.
        edited = False
        for i in range(page.config_tree.topLevelItemCount()):
            section = page.config_tree.topLevelItem(i)
            for j in range(section.childCount()):
                child = section.child(j)
                if child.text(0) == "safety.enabled":
                    child.setText(1, "false")
                    edited = True
        assert edited, "nested child not found in config tree"

        page._on_config_save()
        assert calls, "save did not emit config_changed"
        # Must be nested, never a literal "safety.enabled" key.
        assert calls[0] == {"auto_tune": {"safety": {"enabled": False}}}

    def test_list_value_is_editable_and_parses(self, window, monkeypatch, tmp_path):
        """Regression: list leaves used to be read-only. They must now be
        editable and parse back to a typed list (comma-separated)."""
        import core.settings_io as sio

        cfg = tmp_path / "default.yaml"
        monkeypatch.setattr(sio, "config_path", lambda: cfg)
        calls = []
        monkeypatch.setattr(
            sio, "update_config_values",
            lambda updates: (calls.append(updates) or (True, str(cfg), [])),
        )
        page = window.settings_page
        page.reload_config({"ui": {"flags": [1, 2, 3]}})

        edited = False
        for i in range(page.config_tree.topLevelItemCount()):
            section = page.config_tree.topLevelItem(i)
            for j in range(section.childCount()):
                child = section.child(j)
                if child.text(0) == "flags":
                    from PyQt6.QtCore import Qt
                    assert child.flags() & Qt.ItemFlag.ItemIsEditable
                    child.setText(1, "4, 5, 6")
                    edited = True
        assert edited, "list child not found in config tree"

        page._on_config_save()
        assert calls, "save did not emit config_changed"
        assert calls[0] == {"ui": {"flags": [4, 5, 6]}}


# ============================================================
# Toolbar layout
# ============================================================
class TestToolbarLayout:
    def test_no_overflow_at_1280(self, window, qtbot):
        from PyQt6.QtWidgets import QPushButton, QToolBar
        window.resize(1280, 820)
        window.show()
        qtbot.waitExposed(window)
        tb = window.findChild(QToolBar)
        hidden = [
            b.text() for b in tb.findChildren(QPushButton)
            if not b.isVisible()
        ]
        assert not hidden, f"hidden toolbar buttons: {hidden}"

    def test_search_field_can_shrink(self, window):
        assert window.search_edit.minimumWidth() <= 160
        from PyQt6.QtWidgets import QSizePolicy
        assert (
            window.search_edit.sizePolicy().horizontalPolicy()
            == QSizePolicy.Policy.Expanding
        )

    def test_filter_combo_does_not_size_to_longest_item(self, window):
        # "Kiểm tra License" alone is ~268px at default policy.
        assert window.filter_combo.minimumContentsLength() == 9
        assert window.filter_combo.minimumSizeHint().width() < 268


# ============================================================
# Version consistency
# ============================================================
class TestVersion:
    def test_startup_log_uses_shared_version(self, window):
        from core.version import VERSION
        text = window.log.toPlainText()
        assert f"v{VERSION}" in text
        assert "v4.0.0" not in text

    def test_i18n_sidebar_version_matches_shared_version(self):
        from core.i18n import t
        from core.version import VERSION
        assert t("sidebar.version") == f"v{VERSION}"


# ============================================================
# Log panel
# ============================================================
class TestLogPanel:
    def test_clear_log(self, window):
        window.log.append_log("[test] line")
        window._clear_log()
        # LogWidget có method clear_log, không crash

    def test_toggle_collapse_expand(self, window):
        # Expand ban đầu
        window.main_splitter.setSizes([600, 150])
        window._toggle_collapse_log()  # collapse
        sizes = window.main_splitter.sizes()
        assert sizes[1] <= 60

        window._toggle_collapse_log()  # expand
        sizes = window.main_splitter.sizes()
        assert sizes[1] > 60


# ============================================================
# Shortcuts
# ============================================================
class TestShortcuts:
    def test_critical_shortcuts_registered(self, window):
        # Check via QShortcut.findChildren
        from PyQt6.QtGui import QShortcut
        shortcuts = window.findChildren(QShortcut)
        key_seqs = {sc.key().toString() for sc in shortcuts}
        # Ít nhất Ctrl+O, Ctrl+L, Ctrl+T, Ctrl+J, F5, Esc
        for expected in ("Ctrl+O", "Ctrl+L", "Ctrl+T",
                         "Ctrl+J", "F5", "Esc"):
            assert expected in key_seqs, (
                f"Missing shortcut: {expected}, got {key_seqs}"
            )


# ============================================================
# Progress bar
# ============================================================
class TestProgressPanel:
    def test_progress_container_hidden_initially(self, window):
        assert not window.progress_container.isVisible()

    def test_show_progress_on_update(self, window):
        window._on_progress(1, 10)
        # Visible trên widget chưa show() có thể False; check property
        assert window.progress_bar.value() == 10

    def test_step_update_sets_label(self, window):
        window._on_step_update("Analyzing", 42)
        assert "Analyzing" in window.step_label.text()
        assert window.progress_bar.value() == 42

    def test_step_clamped_upper(self, window):
        window._on_step_update("Done", 200)
        assert window.progress_bar.value() == 100

    def test_step_clamped_lower(self, window):
        window._on_step_update("Start", -5)
        assert window.progress_bar.value() == 0

    def test_hide_progress(self, window):
        window._on_progress(5, 10)
        window._hide_progress()
        assert window.progress_bar.value() == 0


# ============================================================
# Drag-drop
# ============================================================
class TestDragDrop:
    def _make_mime(self, paths: list[str]) -> QMimeData:
        m = QMimeData()
        m.setUrls([QUrl.fromLocalFile(p) for p in paths])
        return m

    def test_valid_drop_apk(self, window):
        mime = self._make_mime(["C:/x/test.apk"])
        assert window._is_valid_drop(mime)

    def test_valid_drop_xapk(self, window):
        mime = self._make_mime(["C:/x/test.xapk"])
        assert window._is_valid_drop(mime)

    def test_valid_drop_apks(self, window):
        mime = self._make_mime(["C:/x/test.apks"])
        assert window._is_valid_drop(mime)

    def test_invalid_drop_txt(self, window):
        mime = self._make_mime(["C:/x/notes.txt"])
        assert not window._is_valid_drop(mime)

    def test_invalid_drop_no_urls(self, window):
        m = QMimeData()
        m.setText("plain text")
        assert not window._is_valid_drop(m)


# ============================================================
# Analysis → detail page
# ============================================================
class TestAnalysisFlow:
    def test_analysis_ready_populates_detail(self, window):
        window._on_analysis_ready({
            "findings": [{
                "type": "license",
                "color": "green",
                "title": "License",
                "description": "x",
            }],
            "summary": {
                "app_name": "App",
                "package": "com.x",
                "version": "1.0",
                "size": 1024,
            },
            "colors": ["green"],
        })
        # apk_detail có children
        assert window.apk_detail.content_layout.count() > 0

    def test_show_detail_page_switches_index(self, window):
        window._show_detail_page()
        assert window.stacked.currentIndex() == 1
        assert window.btn_detail.isChecked()


# ============================================================
# Filter / search
# ============================================================
class TestFilter:
    def test_filter_apps_no_crash(self, window):
        window.search_edit.setText("test")
        window.filter_combo.setCurrentIndex(1)  # License

    def test_filter_empty_no_crash(self, window):
        window.search_edit.setText("")
        window.filter_combo.setCurrentIndex(0)


# ============================================================
# Log append
# ============================================================
class TestLogAppend:
    def test_on_log_appends(self, window):
        window._on_log("[i] test message")

    def test_on_status_updates_bar(self, window):
        window._on_status("Ready")
        # Status bar message có thể empty nếu showMessage timeout;
        # ít nhất không crash


# ============================================================
# Drag/drop event handlers
# ============================================================
class TestDragEvents:
    def _mk_event(self, mime: QMimeData):
        class _E:
            def __init__(self, m):
                self._m = m
                self.accepted = False
                self.ignored = False

            def mimeData(self):  # noqa: N802
                return self._m

            def acceptProposedAction(self):  # noqa: N802
                self.accepted = True

            def ignore(self):
                self.ignored = True

        return _E(mime)

    def test_drag_enter_valid_accepts(self, window):
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile("/tmp/x.apk")])
        e = self._mk_event(mime)
        window.dragEnterEvent(e)
        assert e.accepted

    def test_drag_enter_invalid_ignores(self, window):
        mime = QMimeData()
        mime.setText("x")
        e = self._mk_event(mime)
        window.dragEnterEvent(e)
        assert e.ignored


# ============================================================
# Helpers
# ============================================================
def _find_back_button(window):
    from PyQt6.QtWidgets import QPushButton
    for btn in window.findChildren(QPushButton):
        if "Quay l" in btn.text() or "back" in btn.text().lower():
            return btn
    return None
