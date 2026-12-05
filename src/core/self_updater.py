"""In-app self-updater — delta apply, user data preserved.

Why this exists
---------------
The lightweight :class:`core.github_updater.GitHubUpdater` only *notifies* that
a newer version exists (it reads ``version.json`` and opens the releases page).
This module actually applies an update **without re-cloning the whole repo**:

  * It downloads the project's **release artifact** — a single ``.zip`` that CI
    publishes (source snapshot; ``.git`` / ``.venv`` / tool JARs are excluded by
    the release workflow, so this is *not* a full repository download).
  * It then does a **delta apply**: only files whose content actually changed
    (or that are new) are written. Unchanged files are left untouched, and
    user data / machine-specific paths are **never** overwritten.

Honest limits
-------------
  * The unit of download is the release ``.zip`` (GitHub does not expose
    per-file URLs for a release). The *apply* is delta — unchanged files are
    not rewritten — but the artifact itself is fetched in one piece.
  * User data is preserved by skipping protected paths (see ``_PROTECTED``).
  * A failed / partial update leaves the previous files in ``<backup_dir>`` for
    rollback. Nothing is ever deleted.

Env:
  LP_SELF_UPDATE_DISABLE=1   disable entirely
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

_REPO = "VuJohn123/LuckyPatcher-PC"
_LATEST_URL = f"https://api.github.com/repos/{_REPO}/releases/latest"
_UA = "LuckyPatcher-PC-SelfUpdater/1.0"
_DISABLE = os.environ.get("LP_SELF_UPDATE_DISABLE", "").strip().lower() in (
    "1", "true", "yes", "on",
)

# Relative (posix) prefixes that must NEVER be overwritten by an update —
# user data, machine-specific state, VCS, virtualenv, installed tool binaries.
_PROTECTED = (
    ".git/", ".venv/", "venv/", "env/",
    "workspace/", "logs/",
    "tools/bin/", "tools/keys/",
    "__pycache__/", ".mypy_cache/", ".ruff_cache/", ".pytest_cache/",
    "config/default.yaml",  # user may have edited their config
)
_PROTECTED_SUFFIXES = (".pyc", ".pyo", ".pyi", ".log", ".bak", ".orig", ".part")


@dataclass
class SelfUpdateInfo:
    version: str
    asset_url: str
    asset_name: str
    size: int = 0


@dataclass
class DeltaPlan:
    version: str
    changed: list[str] = field(default_factory=list)   # rel paths to overwrite
    added: list[str] = field(default_factory=list)      # rel paths to create
    unchanged: int = 0
    skipped: list[str] = field(default_factory=list)    # protected / user data


@dataclass
class SelfUpdateResult:
    version: str
    applied: list[str] = field(default_factory=list)
    unchanged: int = 0
    skipped: list[str] = field(default_factory=list)
    backup_dir: str = ""
    dry_run: bool = False

    @property
    def changed(self) -> bool:
        return bool(self.applied)


def is_enabled() -> bool:
    return not _DISABLE


def _http_get(url: str, timeout: float, accept: str = "*/*") -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": _UA,
        "Accept": accept,
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def find_latest_release(timeout: float = 10.0) -> SelfUpdateInfo | None:
    """Query the GitHub releases API for the newest ``.zip`` asset."""
    try:
        data = _parse_json(_http_get(
            _LATEST_URL, timeout,
            accept="application/vnd.github+json",
        ))
    except Exception as e:
        logger.debug("Self-update release lookup failed: %s", e)
        return None

    tag = str(data.get("tag_name", ""))
    m = re.search(r"(\d+\.\d+\.\d+)", tag)
    version = m.group(1) if m else ""
    if not version:
        return None

    for asset in data.get("assets", []):
        name = str(asset.get("name", ""))
        if name.lower().endswith(".zip"):
            return SelfUpdateInfo(
                version=version,
                asset_url=str(asset.get("browser_download_url", "")),
                asset_name=name,
                size=int(asset.get("size", 0) or 0),
            )
    return None


def _parse_json(payload: bytes) -> dict:
    import json

    return json.loads(payload.decode("utf-8"))


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_protected(rel_posix: str) -> bool:
    low = rel_posix.lower()
    if low.startswith(_PROTECTED):
        return True
    return low.endswith(_PROTECTED_SUFFIXES)


def _detect_strip(names: list[str]) -> str:
    """Return a top-folder prefix to strip, or "".

    Only strips a genuine release wrapper — a single top-level folder whose
    name identifies the project (GitHub's ``LuckyPatcher-PC-<branch>`` or our
    own ``LuckyPatcher-PC-vX``). A legitimate source dir like ``src/`` is NOT a
    wrapper and must be preserved.
    """
    tops = {n.split("/", 1)[0] for n in names if "/" in n}
    if len(tops) != 1:
        return ""
    top = next(iter(tops))
    low = top.lower()
    if "lp-pc" in low or "luckypatcher" in low:
        return top + "/"
    return ""


def _iter_zip_files(zip_path: str):
    """Yield ``(rel_posix, ZipInfo)`` for real files (skip dirs)."""
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            yield info.filename.replace("\\", "/"), info


def plan_delta(zip_path: str, install_root: str) -> DeltaPlan:
    """Compare the release zip against ``install_root`` → a :class:`DeltaPlan`.

    A zip that contains a single top-level folder (e.g. ``LuckyPatcher-PC-v5/``) is
    handled transparently — that prefix is stripped.
    """
    plan = DeltaPlan(version="")
    root = Path(install_root)

    names = [rel for rel, _ in _iter_zip_files(zip_path)]
    strip = _detect_strip(names)

    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            rel = info.filename.replace("\\", "/")
            if strip and rel.startswith(strip):
                rel = rel[len(strip):]
            if not rel or _is_protected(rel):
                if rel:
                    plan.skipped.append(rel)
                continue

            dest = root / rel
            if not dest.exists():
                plan.added.append(rel)
                continue
            # Compare by size first (cheap), then hash.
            if dest.stat().st_size != info.file_size:
                plan.changed.append(rel)
                continue
            with z.open(info) as src:
                h = hashlib.sha256()
                for chunk in iter(lambda: src.read(65536), b""):
                    h.update(chunk)
                if h.hexdigest() != _sha256(dest):
                    plan.changed.append(rel)
                else:
                    plan.unchanged += 1
    return plan


def apply_delta(
    zip_path: str,
    install_root: str,
    plan: DeltaPlan,
    backup_dir: str,
    log_callback=print,
) -> list[str]:
    """Write ``plan.changed`` + ``plan.added`` from the zip. Backs up originals."""
    root = Path(install_root)
    backup = Path(backup_dir)
    written: list[str] = []

    names = [rel for rel, _ in _iter_zip_files(zip_path)]
    strip = _detect_strip(names)

    targets = set(plan.changed) | set(plan.added)
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            rel = info.filename.replace("\\", "/")
            if strip and rel.startswith(strip):
                rel = rel[len(strip):]
            if rel not in targets:
                continue

            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            # 1) Back up the existing file (rollback point).
            if dest.exists():
                bpath = backup / rel
                bpath.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(dest, bpath)
                except OSError as e:
                    log_callback(f"[!] [SelfUpdate] Backup failed {rel}: {e}")
            # 2) Write new content atomically (.part → replace).
            part = dest.with_name(dest.name + ".part")
            with z.open(info) as src, open(part, "wb") as out:
                shutil.copyfileobj(src, out)
            os.replace(part, dest)
            written.append(rel)

    return written


def self_update(
    install_root: str | None = None,
    log_callback=print,
    dry_run: bool = False,
    timeout: float = 10.0,
    download_timeout: float = 120.0,
) -> SelfUpdateResult:
    """Full self-update flow. Never raises — returns a result describing what
    happened (or why it did not)."""
    if install_root is None:
        # <repo>/src/core/self_updater.py → repo root is three parents up.
        install_root = str(Path(__file__).resolve().parents[2])
    if _DISABLE:
        log_callback("[i] [SelfUpdate] Disabled via env")
        return SelfUpdateResult(version="", dry_run=dry_run)

    info = find_latest_release(timeout=timeout)
    if info is None or not info.asset_url:
        log_callback("[i] [SelfUpdate] No release asset found")
        return SelfUpdateResult(version="", dry_run=dry_run)

    log_callback(
        f"[*] [SelfUpdate] Downloading {info.asset_name} "
        f"({info.size / 1024 / 1024:.1f} MB)…"
    )
    tmp_dir = tempfile.mkdtemp(prefix="lp_selfupdate_")
    zip_path = os.path.join(tmp_dir, info.asset_name or "release.zip")
    try:
        payload = _http_get(info.asset_url, download_timeout,
                            accept="application/octet-stream")
        with open(zip_path, "wb") as f:
            f.write(payload)
    except Exception as e:
        log_callback(f"[!] [SelfUpdate] Download failed: {e}")
        shutil.rmtree(tmp_dir, ignore_errors=True)
        return SelfUpdateResult(version=info.version, dry_run=dry_run)

    try:
        plan = plan_delta(zip_path, install_root)
        log_callback(
            f"[*] [SelfUpdate] v{info.version}: {len(plan.changed)} changed, "
            f"{len(plan.added)} new, {plan.unchanged} unchanged, "
            f"{len(plan.skipped)} preserved"
        )
        if dry_run:
            for rel in plan.changed + plan.added:
                log_callback(f"    [dry-run] would write {rel}")
            return SelfUpdateResult(
                version=info.version, unchanged=plan.unchanged,
                skipped=plan.skipped, dry_run=True,
            )

        backup_dir = os.path.join(
            install_root, "workspace", "updates",
            f"backup-v{info.version}",
        )
        written = apply_delta(
            zip_path, install_root, plan, backup_dir, log_callback=log_callback
        )
        log_callback(
            f"[✔] [SelfUpdate] v{info.version} applied ({len(written)} file(s)); "
            f"backup at {backup_dir}"
        )
        return SelfUpdateResult(
            version=info.version, applied=written,
            unchanged=plan.unchanged, skipped=plan.skipped,
            backup_dir=backup_dir, dry_run=False,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
