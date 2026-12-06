"""RecommendationDialog — the Adaptive Patch Recommendation plan in a dialog.

The detail page shows only a slim "Recommended Patches" banner; the full,
prioritised, evidence-bound plan lives here (moved out of the scrolling detail
log per user feedback). The dialog is **advisory**: "Select these modes"
pre-selects the Menu of Patches — the user still reviews and presses Build.
"""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.i18n import t


class RecommendationDialog(QDialog):
    """Modal dialog rendering a :class:`core.patch_recommender.Plan`."""

    select_requested = pyqtSignal(list)

    def __init__(self, plan, parent=None):
        super().__init__(parent)
        self.plan = plan
        self.setWindowTitle(t("recommendations.title"))
        self.setMinimumSize(560, 420)

        main = QVBoxLayout(self)
        main.setContentsMargins(16, 16, 16, 16)
        main.setSpacing(10)

        sub = QLabel(t("recommendations.subtitle"))
        sub.setStyleSheet("color: #8b949e; font-size: 12px;")
        sub.setWordWrap(True)
        main.addWidget(sub)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setStyleSheet(
            "QWidget { background-color: #0d1117; }"
        )
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)

        for rec in (plan.recommendations if plan else ()):
            v.addWidget(self._build_rec_card(rec))
        for rec in (plan.limits if plan else ()):
            v.addWidget(self._build_rec_card(rec))

        if plan and plan.conflicts:
            for c in plan.conflicts:
                warn = QLabel(f"⚠️ {c.message}")
                warn.setStyleSheet(
                    "color: #d29922; font-size: 11px;"
                    " background: transparent;"
                )
                warn.setWordWrap(True)
                v.addWidget(warn)

        v.addStretch()
        scroll.setWidget(body)
        main.addWidget(scroll, 1)

        btns = QHBoxLayout()
        btns.addStretch()

        close = QPushButton(t("dialog.common.close"))
        close.clicked.connect(self.reject)
        btns.addWidget(close)

        keys = list(plan.selectable_keys) if plan else []
        if keys:
            sel = QPushButton(t("recommendations.select_all"))
            sel.setStyleSheet(
                "QPushButton {"
                "  background-color:#238636; color:#fff; font-weight:bold;"
                "  border-radius:6px; padding:8px 20px;"
                "}"
                "QPushButton:hover { background-color:#2ea043; }"
            )
            sel.setCursor(Qt.CursorShape.PointingHandCursor)
            sel.setMinimumHeight(36)
            sel.clicked.connect(
                lambda _=None, k=keys: self._on_select(k)
            )
            btns.addWidget(sel)

        main.addLayout(btns)

    def _on_select(self, keys: list) -> None:
        self.select_requested.emit(list(keys))
        self.accept()

    def _build_rec_card(self, rec) -> QFrame:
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
        badges.append(
            f"{t('recommendations.confidence')}: "
            f"{t('recommendations.conf_' + rec.confidence)}"
        )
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
