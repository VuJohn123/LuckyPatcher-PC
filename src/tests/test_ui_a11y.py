"""UI test for src/ui/a11y.py — Report+Warn accessibility helpers.

All widget construction goes through qtbot so Qt objects are cleaned up.
No screen-reader / device accessibility is exercised (Report+Warn only).
"""
from __future__ import annotations

from PyQt6.QtWidgets import QLineEdit, QPushButton, QVBoxLayout, QWidget

from ui.a11y import (
    A11yAudit,
    audit_widget_tree,
    color_contrast_ratio,
    label_widgets,
    passes_wcag_aa,
    set_accessible_description,
    set_accessible_identifier,
    set_accessible_name,
    speak,
)

# Black on white ≈ 21:1, the maximum WCAG ratio.
_BLACK_ON_WHITE_RATIO = 21.0


def _make_root() -> QWidget:
    root = QWidget()
    layout = QVBoxLayout(root)
    btn = QPushButton("Remove Ads")
    btn.setObjectName("remove_ads_btn")
    edit = QLineEdit()
    edit.setObjectName("url_edit")
    layout.addWidget(btn)
    layout.addWidget(edit)
    return root


# =============================================================================
# Basic property helpers
# =============================================================================
def test_set_accessible_name_and_description(qtbot):
    btn = QPushButton("x")
    qtbot.addWidget(btn)
    set_accessible_name(btn, "Remove ads")
    set_accessible_description(btn, "Removes ad libraries from the APK")
    assert btn.accessibleName() == "Remove ads"
    assert btn.accessibleDescription() == "Removes ad libraries from the APK"


def test_set_accessible_name_ignores_empty(qtbot):
    btn = QPushButton("x")
    qtbot.addWidget(btn)
    set_accessible_name(btn, "")
    assert btn.accessibleName() == ""


def test_set_accessible_identifier(qtbot):
    btn = QPushButton("x")
    qtbot.addWidget(btn)
    set_accessible_identifier(btn, "automation:id.remove-ads")
    assert btn.accessibleIdentifier() == "automation:id.remove-ads"


def test_bind_label_for_sets_description(qtbot):
    from PyQt6.QtWidgets import QLabel

    from ui.a11y import bind_label_for

    root = QWidget()
    layout = QVBoxLayout(root)
    label = QLabel("Patch URL")
    edit = QLineEdit()
    layout.addWidget(label)
    layout.addWidget(edit)
    qtbot.addWidget(root)

    bind_label_for(edit, label)
    assert "Patch URL" in edit.accessibleDescription()


def test_speak_is_noop(qtbot):
    # Must not raise even with no QApplication / no accessibility module.
    speak("announcement")
    speak("")


# =============================================================================
# Audit (Report+Warn)
# =============================================================================
def test_audit_reports_missing_name(qtbot):
    root = _make_root()
    qtbot.addWidget(root)
    report = audit_widget_tree(root)
    assert isinstance(report, A11yAudit)
    assert report.total_widgets >= 2
    # QPushButton and QLineEdit are interactive; both lack names here.
    assert report.interactive_widgets >= 2
    assert any("QPushButton" in p for p in report.missing_name)
    assert report.has_issues


def test_audit_clean_when_named(qtbot):
    root = QWidget()
    layout = QVBoxLayout(root)
    btn = QPushButton("Remove Ads")
    btn.setObjectName("remove_ads_btn")
    set_accessible_name(btn, "Remove ads")
    set_accessible_description(btn, "Removes ad libraries")
    layout.addWidget(btn)
    qtbot.addWidget(root)
    report = audit_widget_tree(root)
    assert not report.has_issues
    assert "remove_ads_btn" not in report.missing_name


# =============================================================================
# Color contrast (WCAG 2.1)
# =============================================================================
def test_color_contrast_ratio_black_on_white():
    ratio = color_contrast_ratio("#000000", "#FFFFFF")
    assert abs(ratio - _BLACK_ON_WHITE_RATIO) < 0.01


def test_color_contrast_ratio_same_color_is_one():
    assert color_contrast_ratio("#1f6feb", "#1f6feb") == 1.0


def test_color_contrast_ratio_invalid_returns_one():
    assert color_contrast_ratio("not-a-color", "#FFFFFF") == 1.0
    assert color_contrast_ratio("#000000", "also-bad") == 1.0


def test_passes_wcag_aa_normal_and_large():
    # Black on white passes both.
    assert passes_wcag_aa("#000000", "#FFFFFF", large_text=False) is True
    assert passes_wcag_aa("#000000", "#FFFFFF", large_text=True) is True
    # Mid gray on white fails normal (4.5) but may pass large (3).
    gray_ratio = color_contrast_ratio("#7f7f7f", "#FFFFFF")
    assert gray_ratio < 4.5
    assert passes_wcag_aa("#7f7f7f", "#FFFFFF", large_text=False) is False


# =============================================================================
# Convenience
# =============================================================================
def test_label_widgets_applies_names(qtbot):
    a = QPushButton("a")
    b = QPushButton("b")
    qtbot.addWidget(a)
    qtbot.addWidget(b)
    label_widgets([(a, "Action A"), (b, "Action B")])
    assert a.accessibleName() == "Action A"
    assert b.accessibleName() == "Action B"
