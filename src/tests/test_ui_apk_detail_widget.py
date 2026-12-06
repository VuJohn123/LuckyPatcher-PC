"""
UI test cho APKDetailWidget — không cần full MainWindow.

Dùng pytest-qt `qtbot` fixture để tạo QApplication headless-safe.
"""
from __future__ import annotations

import pytest

from ui.apk_detail_widget import (
    _TYPE_TO_ACTION,
    APKDetailWidget,
)


# ============================================================
# Fixtures
# ============================================================
@pytest.fixture
def widget(qtbot):
    w = APKDetailWidget()
    qtbot.addWidget(w)
    return w


def _sample_result(findings=None, colors=None):
    return {
        "findings": findings or [],
        "summary": {
            "app_name": "Test App",
            "package": "com.example.test",
            "version": "1.0.0",
            "size": 12 * 1024 * 1024,
        },
        "colors": colors or ["white"],
    }


# ============================================================
# Header + Summary
# ============================================================
class TestHeader:
    def test_header_renders_app_name(self, widget):
        widget.populate(_sample_result())
        # Search tất cả QLabel text
        all_labels = _collect_label_texts(widget)
        assert any("Test App" in t for t in all_labels), all_labels

    def test_header_renders_package(self, widget):
        widget.populate(_sample_result())
        all_labels = _collect_label_texts(widget)
        assert any("com.example.test" in t for t in all_labels)

    def test_icon_label_falls_back_to_placeholder(self, widget):
        lbl = widget._make_icon_label("")
        assert lbl.text() == "📱"
        assert lbl.pixmap().isNull()

    def test_icon_label_uses_real_icon(self, widget, tmp_path):
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QPixmap

        pm = QPixmap(32, 32)
        pm.fill(Qt.GlobalColor.red)
        icon_file = tmp_path / "icon.png"
        pm.save(str(icon_file))

        lbl = widget._make_icon_label(str(icon_file))
        assert not lbl.pixmap().isNull()
        assert lbl.pixmap().width() <= 64
        assert lbl.pixmap().height() <= 64

    def test_icon_label_bad_path_falls_back(self, widget):
        lbl = widget._make_icon_label("/no/such/icon.png")
        assert lbl.text() == "📱"

    def test_populate_with_icon_path(self, widget, tmp_path):
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QPixmap

        pm = QPixmap(16, 16)
        pm.fill(Qt.GlobalColor.blue)
        icon_file = tmp_path / "app_icon.png"
        pm.save(str(icon_file))

        result = _sample_result()
        result["summary"]["icon_path"] = str(icon_file)
        widget.populate(result)  # must not crash
        assert widget.content_layout.count() > 0

    def test_format_size_mb(self, widget):
        assert "12.0 MB" in widget._format_size(12 * 1024 * 1024)

    def test_format_size_gb(self, widget):
        assert "1.5 GB" in widget._format_size(int(1.5 * 1024**3))

    def test_format_size_bytes(self, widget):
        assert widget._format_size(512) == "512.0 B"

    def test_format_size_zero(self, widget):
        assert widget._format_size(0) == "0 B"

    def test_elide_short_text(self, widget):
        assert widget._elide("hello", 10) == "hello"

    def test_elide_long_text(self, widget):
        out = widget._elide("a" * 100, 10)
        assert out == "a" * 7 + "..."

    def test_elide_empty(self, widget):
        assert widget._elide("", 10) == ""


# ============================================================
# Clear
# ============================================================
class TestClear:
    def test_clear_removes_all_widgets(self, widget):
        widget.populate(_sample_result())
        n_before = widget.content_layout.count()
        assert n_before > 0
        widget.clear()
        assert widget.content_layout.count() == 0

    def test_populate_is_idempotent(self, widget):
        widget.populate(_sample_result())
        widget.populate(_sample_result())
        # Không crash, không duplicate về mặt logic
        assert widget.content_layout.count() > 0


# ============================================================
# Color bar
# ============================================================
class TestColorBar:
    def test_color_bar_renders_license_label(self, widget):
        widget.populate(_sample_result(colors=["green"]))
        all_labels = _collect_label_texts(widget)
        assert any("License" in t for t in all_labels)

    def test_color_bar_multiple(self, widget):
        widget.populate(_sample_result(colors=["green", "blue"]))
        all_labels = _collect_label_texts(widget)
        assert any("License" in t for t in all_labels)
        assert any("Ads" in t for t in all_labels)

    def test_color_bar_unknown_fallback(self, widget):
        widget.populate(_sample_result(colors=["bogus"]))
        # Không crash
        assert widget.content_layout.count() > 0

    def test_color_bar_lp_exact_cyan_magenta(self, widget):
        # LP-exact palette emits cyan (ads) / magenta (boot); the color bar
        # must render non-empty labels for them (regression guard).
        widget.populate(_sample_result(colors=["cyan", "magenta"]))
        labels = [t for t in _collect_label_texts(widget) if t.strip()]
        assert any("Ads" in t for t in labels)
        assert any("System" in t for t in labels)

    def test_feature_row_lp_exact_colors(self, widget):
        findings = [
            {"type": "ads", "color": "cyan", "title": "Ads",
             "description": "x"},
            {"type": "system_boot", "color": "magenta", "title": "Boot",
             "description": "y"},
        ]
        widget.populate(_sample_result(findings=findings))
        # Rows render without crashing; titles are localized at display time.
        labels = _collect_label_texts(widget)
        assert any("Google Ads" in t for t in labels)
        assert any("System Startup App" in t for t in labels)


# ============================================================
# Packer warning
# ============================================================
class TestPackerWarning:
    def test_packer_warning_renders(self, widget):
        findings = [{
            "type": "packer",
            "color": "red",
            "title": "Packed: PairIP",
            "description": "APK packed by PairIP",
            "details": ["libpairipcore.so"],
        }]
        widget.populate(_sample_result(findings=findings))
        all_labels = _collect_label_texts(widget)
        assert any("PairIP" in t for t in all_labels)

    def test_no_packer_no_warning(self, widget):
        widget.populate(_sample_result())
        all_labels = _collect_label_texts(widget)
        assert not any("Packed:" in t for t in all_labels)

    def test_packer_not_duplicated_in_features(self, widget):
        """The packer finding renders once, in the warning box only."""
        findings = [{
            "type": "packer",
            "color": "red",
            "title": "Packed: PairIP",
            "description": "APK packed by PairIP",
        }]
        widget.populate(_sample_result(findings=findings))
        texts = _collect_label_texts(widget)
        # The warning box renders the title once; the feature row (which
        # used to repeat it) must not be created.
        assert sum(1 for t in texts if "Packed: PairIP" in t) == 1


# ============================================================
# Repopulate behaviour
# ============================================================
class TestRepopulate:
    def test_clear_hides_widgets_before_event_loop(self, widget):
        """Stale widgets must not stay painted until deleteLater() runs."""
        from PyQt6.QtWidgets import QLabel
        widget.populate(_sample_result())
        first = [
            lbl for lbl in widget.content_widget.findChildren(QLabel)
            if lbl.text() == "Test App"
        ]
        assert first
        widget.clear()
        # No event loop ran: the old label objects still exist, but they are
        # detached from the layout and no longer visible.
        assert widget.content_layout.count() == 0
        assert all(not lbl.isVisible() for lbl in first)

    def test_populate_resets_scroll_to_top(self, widget, qtbot):
        widget.resize(700, 220)
        widget.show()
        many = [
            {"type": "license", "color": "green", "title": f"F{i}",
             "description": "x " * 40}
            for i in range(12)
        ]
        widget.populate(_sample_result(findings=many))
        bar = widget.scroll_area.verticalScrollBar()
        qtbot.waitUntil(lambda: bar.maximum() > 0, timeout=3000)
        bar.setValue(bar.maximum())
        assert bar.value() > 0
        widget.populate(_sample_result(findings=many))
        assert bar.value() == 0


# ============================================================
# Features
# ============================================================
class TestFeatures:
    def test_feature_group_renders_title(self, widget):
        findings = [{
            "type": "license",
            "color": "green",
            "title": "License Verification Found",
            "description": "Class: Lx/LicenseValidator;",
        }]
        widget.populate(_sample_result(findings=findings))
        all_labels = _collect_label_texts(widget)
        assert any("License Verification Found" in t for t in all_labels)


# ============================================================
# Quick Actions signal
# ============================================================
class TestQuickActions:
    def test_license_finding_emits_remove_license(
        self, widget, qtbot,
    ):
        findings = [{
            "type": "license",
            "color": "green",
            "title": "License",
            "description": "x",
            "action": "remove_license",
        }]
        widget.populate(_sample_result(findings=findings))

        # Find button by text pattern
        btn = _find_button(widget, "License")
        assert btn is not None

        with qtbot.waitSignal(
            widget.patch_action_requested, timeout=1000
        ) as blocker:
            btn.click()
        assert blocker.args == ["remove_license"]

    def test_iap_action_emits_correct_key(self, widget, qtbot):
        findings = [{
            "type": "iap",
            "color": "green",
            "title": "IAP",
            "description": "Billing",
            "action": "iap_emulation",
        }]
        widget.populate(_sample_result(findings=findings))

        btn = _find_button(widget, "IAP")
        assert btn is not None

        with qtbot.waitSignal(
            widget.patch_action_requested, timeout=1000
        ) as blocker:
            btn.click()
        assert blocker.args == ["iap_emulation"]

    def test_derive_action_from_type(self, widget):
        f = {"type": "license", "title": "x"}  # không có action
        assert widget._derive_action(f) == "remove_license"

    def test_derive_action_explicit(self, widget):
        f = {"type": "license", "action": "custom_override"}
        assert widget._derive_action(f) == "custom_override"

    def test_derive_action_unknown_type_returns_none(self, widget):
        f = {"type": "bogus_type"}
        assert widget._derive_action(f) is None

    def test_type_to_action_map_has_license(self):
        assert _TYPE_TO_ACTION["license"] == "remove_license"

    def test_type_to_action_map_has_iap(self):
        assert _TYPE_TO_ACTION["iap"] == "iap_emulation"

    def test_type_to_action_map_has_ads(self):
        assert _TYPE_TO_ACTION["ads"] == "remove_ads"


# ============================================================
# Rebuild / Menu signals
# ============================================================
class TestPrimarySignals:
    def test_rebuild_requested_emitted(self, widget, qtbot):
        widget.populate(_sample_result())
        btn = _find_button(widget, "Rebuild")
        assert btn is not None
        with qtbot.waitSignal(widget.rebuild_requested, timeout=1000):
            btn.click()

    def test_menu_of_patches_requested(self, widget, qtbot):
        widget.populate(_sample_result())
        btn = _find_button(widget, "Menu")
        assert btn is not None
        with qtbot.waitSignal(
            widget.menu_of_patches_requested, timeout=1000
        ):
            btn.click()


# ============================================================
# Recommended Patches panel (v5.7.0)
# ============================================================
class TestRecommendations:
    def test_set_recommendations_inserts_panel(self, widget):
        from core.patch_recommender import recommend

        widget.populate(_sample_result())
        plan = recommend([{
            "type": "license", "color": "green",
            "title": "License Verification Found",
            "description": "Class: Lx/LicenseValidator;",
            "details": ["Lx/LicenseValidator;"], "action": "remove_license",
        }])
        widget.set_recommendations(plan)
        assert widget._rec_panel is not None
        labels = _collect_label_texts(widget)
        assert any("Remove License Verification" in t for t in labels)

    def test_empty_plan_adds_no_panel(self, widget):
        from core.patch_recommender import recommend

        widget.populate(_sample_result())
        widget.set_recommendations(recommend([]))
        assert widget._rec_panel is None

    def test_select_button_emits_keys(self, widget, qtbot):
        from core.patch_recommender import recommend

        widget.populate(_sample_result())
        plan = recommend([{
            "type": "license", "color": "green", "title": "License",
            "description": "x", "details": ["x"], "action": "remove_license",
        }])
        widget.set_recommendations(plan)
        btn = _find_button(widget, "Select these modes")
        assert btn is not None
        with qtbot.waitSignal(
            widget.select_recommended_requested, timeout=1000
        ) as blocker:
            btn.click()
        assert blocker.args == [["license:auto"]]

    def test_repopulate_clears_stale_panel(self, widget):
        from core.patch_recommender import recommend

        widget.populate(_sample_result())
        widget.set_recommendations(recommend([{
            "type": "license", "color": "green", "title": "License",
            "description": "x", "details": ["x"], "action": "remove_license",
        }]))
        assert widget._rec_panel is not None
        widget.populate(_sample_result())
        assert widget._rec_panel is None


# ============================================================
# Helpers
# ============================================================
def _collect_label_texts(widget) -> list[str]:
    from PyQt6.QtWidgets import QLabel
    return [
        lbl.text() for lbl in widget.findChildren(QLabel) if lbl.text()
    ]


def _find_button(widget, text_substring: str):
    from PyQt6.QtWidgets import QPushButton
    for btn in widget.findChildren(QPushButton):
        if text_substring.lower() in btn.text().lower():
            return btn
    return None
