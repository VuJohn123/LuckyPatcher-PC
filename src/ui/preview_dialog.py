"""Preview dialog for patches that will be applied."""
from __future__ import annotations

from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from core.i18n import t


class PreviewDialog(QDialog):
    def __init__(self, patches: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle(t("preview_dialog.title"))
        self.setMinimumSize(550, 450)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(t("preview_dialog.header")))

        text = QTextEdit()
        text.setReadOnly(True)
        lines = []
        for p in patches:
            lines.append(f"• {p.get('label', '?')}")
            if p.get("mode"):
                lines.append(
                    t("preview_dialog.mode_line", mode=p["mode"])
                )
            if p.get("description"):
                lines.append(f"  {p['description']}")
            lines.append("")
        text.setText("\n".join(lines))
        layout.addWidget(text)

        btns = QHBoxLayout()
        ok = QPushButton(t("preview_dialog.build"))
        ok.clicked.connect(self.accept)
        cancel = QPushButton(t("preview_dialog.back"))
        cancel.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel)
        btns.addWidget(ok)
        layout.addLayout(btns)
