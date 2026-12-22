"""Installer builder (W8).

Builds the Lucky Patcher PC GUI distributable with PyInstaller against
``src/run_gui.spec`` into a versioned ``dist/`` dir and reports the result.

This is a REPORTED (soft) gate: PyInstaller may be absent, or the full build
may be slow/unsupported in some environments, so this never hard-fails. It
returns 0 and prints [ISSUE]/[OK] findings instead.

Usage:
    python tools/scripts/build_installer.py           # full build (slow)
    python tools/scripts/build_installer.py --no-build  # validate spec only (fast)

Honest-degradation contract: this only *builds* a distributable bundle. It
makes no claims about the frozen app bypassing signature verification, DRM,
attestation, or Play Protect on real devices.
"""
from __future__ import annotations

import ast
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

VERSION_FILE = ROOT / "src" / "core" / "version.py"
SPEC_FILE = ROOT / "src" / "run_gui.spec"

REPORT: list[str] = []
ISSUES: list[str] = []


def _note(msg: str) -> None:
    REPORT.append(f"  [NOTE] {msg}")


def _issue(msg: str) -> None:
    ISSUES.append(msg)
    REPORT.append(f"  [ISSUE] {msg}")


def _ok(msg: str) -> None:
    REPORT.append(f"  [OK] {msg}")


def _source_version() -> str:
    namespace: dict[str, object] = {}
    exec(VERSION_FILE.read_text(encoding="utf-8"), namespace)  # noqa: S102
    version = namespace.get("VERSION")
    if not isinstance(version, str):
        raise ValueError(f"{VERSION_FILE}: VERSION is not a string")
    return version


def validate_spec() -> bool:
    """Return True if the spec file parses and defines Analysis/EXE/COLLECT."""
    if not SPEC_FILE.exists():
        _issue(f"spec file missing: {SPEC_FILE}")
        return False
    try:
        tree = ast.parse(SPEC_FILE.read_text(encoding="utf-8"))
    except SyntaxError as e:  # noqa: BLE001
        _issue(f"spec file is not valid Python: {e}")
        return False
    names: set[str] = set()
    calls: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                calls.add(func.id)
    required = {"Analysis", "EXE", "COLLECT"}
    missing = required - calls
    if missing:
        _issue(f"spec file missing required calls: {sorted(missing)}")
        return False
    _ok(f"spec file valid ({SPEC_FILE.relative_to(ROOT)})")
    return True


def _find_pyinstaller() -> str | None:
    import shutil

    return shutil.which("pyinstaller") or shutil.which("pyinstaller.exe")


def build(version: str, no_build: bool) -> dict:
    """Run PyInstaller (unless --no-build) and return a report dict."""
    result: dict = {
        "version": version,
        "spec": str(SPEC_FILE),
        "dist_dir": str(ROOT / "dist" / f"lp-pc-gui-{version}"),
        "exe": None,
        "exe_size": None,
        "build_seconds": None,
        "pyinstaller": None,
        "returncode": None,
        "ok": False,
    }

    if not validate_spec():
        return result

    pyinst = _find_pyinstaller()
    result["pyinstaller"] = pyinst
    if not pyinst:
        _issue("pyinstaller not on PATH — cannot build installer")
        return result
    _ok(f"pyinstaller found: {pyinst}")

    if no_build:
        _ok("--no-build: spec validated, full build skipped")
        result["ok"] = True
        return result

    dist_dir = Path(result["dist_dir"])
    work_dir = ROOT / "build" / f"lp-pc-gui-{version}"
    if dist_dir.exists():
        shutil.rmtree(dist_dir, ignore_errors=True)
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)

    cmd = [
        pyinst,
        str(SPEC_FILE),
        f"--distpath={dist_dir}",
        f"--workpath={work_dir}",
        f"--specpath={ROOT / 'src'}",
        "--clean",
        "--noconfirm",
    ]
    _note(f"running: {' '.join(cmd)}")
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)  # noqa: S603
    result["returncode"] = proc.returncode
    result["build_seconds"] = round(time.time() - t0, 2)

    exe = dist_dir / "lp-pc-gui.exe"
    if proc.returncode == 0 and exe.exists():
        result["exe"] = str(exe)
        result["exe_size"] = exe.stat().st_size
        result["ok"] = True
        _ok(f"built {exe.name} ({result['exe_size']:,} bytes) in {result['build_seconds']}s")
    else:
        tail = (proc.stderr or proc.stdout or "")[-800:]
        _issue(f"PyInstaller failed (rc={proc.returncode}): {tail}")
    return result


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:]) if argv is None else list(argv)
    no_build = "--no-build" in argv

    print("Installer builder (W8) — reported only, never hard-fails")
    print(f"root: {ROOT}")
    try:
        version = _source_version()
    except Exception as e:  # noqa: BLE001
        _issue(f"could not read version: {e}")
        version = "0.0.0"
    _ok(f"version = {version}")
    print()

    result = build(version, no_build)
    print(f"  version = {result['version']}")
    print(f"  spec    = {result['spec']}")
    print(f"  dist    = {result['dist_dir']}")
    print(f"  exe     = {result['exe'] or '(none)'}")
    if result["exe_size"] is not None:
        print(f"  size    = {result['exe_size']:,} bytes")
    if result["build_seconds"] is not None:
        print(f"  time    = {result['build_seconds']}s")
    print()

    if ISSUES:
        print(f"INSTALLER BUILD: {len(ISSUES)} issue(s)")
        for issue in ISSUES:
            print(f"  - {issue}")
    elif result["ok"]:
        print("INSTALLER BUILD: OK")
    else:
        print("INSTALLER BUILD: not built (see issues above)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
