"""Test ui/app_icon.py — runtime-drawn clover icon."""
from __future__ import annotations

from PyQt6.QtGui import QIcon, QPixmap

from ui.app_icon import make_icon, make_pixmap


def test_make_pixmap_returns_sized_pixmap(qapp):
    pm = make_pixmap(128)
    assert isinstance(pm, QPixmap)
    assert pm.width() == 128
    assert pm.height() == 128
    assert not pm.isNull()


def test_make_pixmap_is_not_fully_transparent(qapp):
    # The clover tile must actually paint something (opaque background).
    pm = make_pixmap(64)
    img = pm.toImage()
    c = img.pixelColor(32, 32)
    assert c.alpha() > 0


def test_make_icon_not_null(qapp):
    icon = make_icon(128)
    assert isinstance(icon, QIcon)
    assert not icon.isNull()


def test_make_icon_has_available_sizes(qapp):
    icon = make_icon(256)
    assert icon.availableSizes()
