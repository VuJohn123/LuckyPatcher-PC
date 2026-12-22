# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Lucky Patcher PC GUI (W8).

Builds a single-folder, windowed executable from ``src/run_gui.py`` and
bundles the runtime data assets (i18n catalog, blocklist, default config,
Java tool jars, signing keys) next to the executable.

Reproducible: output/work dirs are pinned to ``src/core/version.py`` (single
source of truth, 5.8.0) and tests/venv/.git are excluded.

Usage:
    pyinstaller src/run_gui.spec            # full build (slow)
    # or via tools/scripts/build_installer.py

Honest-degradation contract: this only *builds* a distributable bundle. It
makes no claims about the frozen app bypassing signature verification, DRM,
attestation, or Play Protect on real devices.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Single source of truth for the version (see src/core/version.py).
# PyInstaller spec namespace classes (PyInstaller injects them, but we import
# explicitly so the spec is a valid standalone Python module).
from PyInstaller.building.build_main import COLLECT, EXE, PYZ, Analysis  # noqa: E402

from core.version import VERSION  # noqa: E402

DIST_DIR = ROOT / "dist" / f"lp-pc-gui-{VERSION}"
WORK_DIR = ROOT / "build" / f"lp-pc-gui-{VERSION}"

# Runtime data assets bundled next to the executable (source, dest).
# dest is relative to the bundled application root (alongside the exe).
DATA: list[tuple[str, str]] = []
for p in sorted((ROOT / "assets" / "i18n").glob("*.json")):
    DATA.append((str(p), os.path.join("assets", "i18n", p.name)))
for p in (ROOT / "assets" / "AdsBlockList.txt", ROOT / "config" / "default.yaml"):
    if p.exists():
        DATA.append((str(p), p.parent.name))  # assets/ or config/
for p in sorted((ROOT / "tools" / "bin").glob("*.jar")):
    DATA.append((str(p), os.path.join("tools", "bin", p.name)))
for p in sorted((ROOT / "tools" / "keys").glob("*")):
    if p.is_file():
        DATA.append((str(p), os.path.join("tools", "keys", p.name)))

a = Analysis(
    ["src/run_gui.py"],
    pathex=[str(ROOT / "src"), str(ROOT)],
    binaries=[],
    datas=DATA,
    hiddenimports=[
        "PyQt6.sip",
        "PyQt6.QtCore",
        "PyQt6.QtGui",
        "PyQt6.QtWidgets",
        "requests",
        "urllib3",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "tests",
        "tests.",
        "unittest",
        "pytest",
        "hypothesis",
        "mypy",
        "ruff",
        "pip",
        "setuptools",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=None,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    datas=DATA,
    name="lp-pc-gui",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,          # UPX not guaranteed present in build env
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,      # windowed GUI app
    disabled_windowed=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
    version=None,
    manifest=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="lp-pc-gui",
)
