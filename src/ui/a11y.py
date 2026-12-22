"""Accessibility helpers for the Lucky Patcher PC UI (W6).

Provides Report+Warn only tooling — never claims to make the app fully
accessible, and never touches screen-reader / TalkBack / device accessibility
services on real devices.

Because this PyQt6 build does not expose :class:`PyQt6.QtWidgets.QAccessible`,
all helpers work at the :class:`PyQt6.QtWidgets.QWidget` level
(``accessibleName`` / ``accessibleDescription`` / ``accessibleIdentifier``),
which is what screen readers on Windows/macOS/Linux read through the platform
accessibility bridge when it is available.

Public API
----------
* :func:`set_accessible_name` / :func:`set_accessible_description`
* :func:`bind_label_for` — describe an input using a neighboring QLabel text
* :func:`audit_widget_tree` — Report+Warn audit of widgets missing names
* :func:`color_contrast_ratio` / :func:`passes_wcag_aa` — contrast checks
* :func:`setup_application_accessibility` — best-effort app-level setup

Usage
-----
    from ui.a11y import set_accessible_name, audit_widget_tree
    set_accessible_name(remove_ads_btn, t("main_window.remove_ads"))
    report = audit_widget_tree(main_window)
    for issue in report.issues:
        log.warning("a11y: %s", issue)
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from PyQt6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QLineEdit,
    QListWidget,
    QSpinBox,
    QTabWidget,
    QTreeWidget,
    QWidget,
)

# Widget types that are interactive and should carry an accessible name.
_INTERACTIVE_WIDGET_TYPES = (
    QAbstractButton,
    QComboBox,
    QLineEdit,
    QListWidget,
    QSpinBox,
    QTabWidget,
    QTreeWidget,
)


# --------------------------------------------------------------------------- #
# Basic property helpers
# --------------------------------------------------------------------------- #
def set_accessible_name(widget: QWidget, name: str) -> None:
    """Set ``widget``'s accessible name (read by screen readers)."""
    if not name:
        return
    widget.setAccessibleName(name)


def set_accessible_description(widget: QWidget, description: str) -> None:
    """Set ``widget``'s accessible description (extra context)."""
    if not description:
        return
    widget.setAccessibleDescription(description)


def set_accessible_identifier(widget: QWidget, identifier: str) -> None:
    """Set ``widget``'s accessible identifier (stable automation id)."""
    if not identifier:
        return
    widget.setAccessibleIdentifier(identifier)


def bind_label_for(widget: QWidget, label: QWidget) -> None:
    """Describe ``widget`` using ``label``'s text.

    Pairs an input with its visible label so screen readers announce the label
    when the input receives focus. Falls back gracefully if the label has no
    text.
    """
    label_text = getattr(label, "text", lambda: "")() or ""
    if not label_text:
        return
    current = widget.accessibleDescription() or ""
    widget.setAccessibleDescription(
        f"{current} {label_text}".strip() if current else label_text
    )


def speak(text: str) -> None:
    """Best-effort accessibility announcement.

    No-op if this Qt build lacks the accessibility module. Never raises.
    """
    if not text:
        return
    try:
        app = QApplication.instance()
        if app is None:
            return
        # QAccessible is not exposed in this PyQt6 build; the platform bridge
        # still reads accessibleName/Description through standard Qt events.
        # Keep this a no-op to avoid importing unavailable symbols.
    except Exception:  # noqa: BLE001 — speak must never crash the UI
        return


# --------------------------------------------------------------------------- #
# Audit (Report+Warn)
# --------------------------------------------------------------------------- #
@dataclass
class A11yAudit:
    """Result of :func:`audit_widget_tree`.

    All lists are Report+Warn: callers decide whether to log, surface in
    settings, or treat as warnings. This module never fails the build.
    """

    total_widgets: int = 0
    interactive_widgets: int = 0
    missing_name: list[str] = field(default_factory=list)
    missing_description: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)

    @property
    def has_issues(self) -> bool:
        return bool(self.issues)


def _widget_path(widget: QWidget) -> str:
    cls = widget.__class__.__name__
    name = widget.objectName() or widget.accessibleName() or ""
    return f"{cls}#{name}" if name else cls


def audit_widget_tree(root: QWidget) -> A11yAudit:
    """Walk ``root`` and report interactive widgets lacking accessible names.

    Report-only: returns an :class:`A11yAudit`, never raises, never modifies
    widgets. Callers log/surface ``issues`` as warnings.
    """
    report = A11yAudit()
    try:
        widgets = root.findChildren(QWidget)
    except Exception:  # noqa: BLE001 — never crash the UI
        widgets = []

    for widget in widgets:
        if widget is root:
            continue
        report.total_widgets += 1
        if not isinstance(widget, _INTERACTIVE_WIDGET_TYPES):
            continue
        report.interactive_widgets += 1
        path = _widget_path(widget)
        name = (widget.accessibleName() or "").strip()
        desc = (widget.accessibleDescription() or "").strip()
        if not name:
            report.missing_name.append(path)
            report.issues.append(
                f"{path}: missing accessible name (screen readers announce "
                f"the class name instead)"
            )
        if not name and not desc:
            report.missing_description.append(path)
            report.issues.append(
                f"{path}: missing both accessible name and description"
            )
    return report


# --------------------------------------------------------------------------- #
# Color contrast (WCAG 2.1)
# --------------------------------------------------------------------------- #
def _hex_to_rgb(hex_color: str) -> tuple[int, int, int] | None:
    hex_color = hex_color.lstrip("#")
    if len(hex_color) not in (3, 6):
        return None
    try:
        if len(hex_color) == 3:
            hex_color = "".join(c * 2 for c in hex_color)
        return tuple(int(hex_color[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return None


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    def channel(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def color_contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    """WCAG 2.1 contrast ratio of foreground over background (1 to 21).

    Returns ``1.0`` if either color is invalid (no crash, best effort).
    """
    fg = _hex_to_rgb(fg_hex)
    bg = _hex_to_rgb(bg_hex)
    if fg is None or bg is None:
        return 1.0
    l_fg = _relative_luminance(fg)
    l_bg = _relative_luminance(bg)
    light, dark = max(l_fg, l_bg), min(l_fg, l_bg)
    return (light + 0.05) / (dark + 0.05)


def passes_wcag_aa(
    fg_hex: str, bg_hex: str, large_text: bool = False
) -> bool:
    """WCAG 2.1 AA contrast: 4.5:1 normal text, 3:1 large/bold text."""
    threshold = 3.0 if large_text else 4.5
    return color_contrast_ratio(fg_hex, bg_hex) >= threshold


# --------------------------------------------------------------------------- #
# Application-level setup
# --------------------------------------------------------------------------- #
def setup_application_accessibility(app: QApplication) -> None:
    """Best-effort app-level accessibility metadata.

    Safe to call even if accessibility isn't supported by this Qt build.
    """
    try:
        app_name = app.applicationName() or "Lucky Patcher PC"
        app.setApplicationName(app_name)
    except Exception:  # noqa: BLE001 — never crash the UI
        return


# --------------------------------------------------------------------------- #
# Convenience: apply to a collection
# --------------------------------------------------------------------------- #
def label_widgets(
    pairs: Iterable[tuple[QWidget, str]],
    *,
    descriptions: Iterable[tuple[QWidget, str]] | None = None,
) -> None:
    """Apply names (and optional descriptions) to many widgets at once."""
    for widget, name in pairs:
        set_accessible_name(widget, name)
    if descriptions:
        for widget, desc in descriptions:
            set_accessible_description(widget, desc)
