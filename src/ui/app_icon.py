"""Runtime-drawn Lucky Patcher-style clover icon (no binary asset needed).

The project ships no image assets, so the window/app icon is drawn with
QPainter: a dark rounded tile with a green four-leaf clover and stem — the
recognisable Lucky Patcher mark. Drawn at call time so it stays crisp at any
size and adds nothing to the repo.
"""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap

_BG = QColor("#0d1117")
_LEAF = QColor("#3fb950")
_STEM = QColor("#2ea043")


def make_pixmap(size: int = 256) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)

    # Rounded dark tile background.
    p.setBrush(_BG)
    p.drawRoundedRect(QRectF(0.0, 0.0, size, size), size * 0.18, size * 0.18)

    # Four clover leaves.
    p.setBrush(_LEAF)
    r = size * 0.16
    cx, cy = size * 0.5, size * 0.44
    d = size * 0.16
    for dx, dy in ((-d, -d), (d, -d), (-d, d), (d, d)):
        p.drawEllipse(QPointF(cx + dx, cy + dy), r, r)

    # Stem.
    p.setBrush(_STEM)
    stem = QRectF(cx - size * 0.035, cy + size * 0.02,
                  size * 0.07, size * 0.3)
    p.drawRoundedRect(stem, size * 0.035, size * 0.035)

    p.end()
    return pm


def make_icon(size: int = 256) -> QIcon:
    return QIcon(make_pixmap(size))
