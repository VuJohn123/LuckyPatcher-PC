"""Download and verify the external Java tools Lucky Patcher PC needs.

The JARs are not committed (see ``.gitignore``): apktool, smali, baksmali,
uber-apk-signer and bundletool are fetched from their official GitHub
releases on first use. GDA is proprietary and stays optional.

Env:
  LP_TOOL_AUTO_DOWNLOAD=0        disable automatic downloads
  LP_TOOLS_DIR=<path>            override the tools directory
"""
from __future__ import annotations

import contextlib
import fnmatch
import json
import logging
import os
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

_DISABLE = os.environ.get(
    "LP_TOOL_AUTO_DOWNLOAD", "1"
).strip().lower() in ("0", "false", "no", "off")

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_TOOLS_DIR = _PROJECT_ROOT / "tools"
GITHUB_LATEST = "https://api.github.com/repos/{repo}/releases/latest"

_MIN_JAR_SIZE = 4096
_ZIP_MAGIC = b"PK\x03\x04"
_USER_AGENT = "LuckyPatcher-PC-ToolSetup/1.0"


class ToolDownloadError(RuntimeError):
    """A tool could not be downloaded or failed validation."""


@dataclass(frozen=True)
class ToolSpec:
    key: str
    filename: str
    repo: str
    asset_patterns: tuple[str, ...]
    optional: bool = False
    min_size: int = _MIN_JAR_SIZE
    fallback_urls: tuple[str, ...] = ()


TOOL_SPECS: tuple[ToolSpec, ...] = (
    ToolSpec(
        "apktool", "apktool.jar", "iBotPeaches/Apktool",
        ("apktool_*.jar",),
    ),
    ToolSpec(
        "smali", "smali.jar", "google/smali",
        ("smali-*.jar",),
    ),
    ToolSpec(
        "baksmali", "baksmali.jar", "google/smali",
        ("baksmali-*.jar",),
    ),
    ToolSpec(
        "uber-apk-signer", "uber-apk-signer.jar",
        "patrickfav/uber-apk-signer",
        ("uber-apk-signer-*.jar",),
    ),
    ToolSpec(
        "bundletool", "bundletool.jar", "google/bundletool",
        ("bundletool-all-*.jar", "bundletool-*.jar"),
        optional=True,
    ),
)

SPECS_BY_KEY: dict[str, ToolSpec] = {spec.key: spec for spec in TOOL_SPECS}
ESSENTIAL_SPECS: tuple[ToolSpec, ...] = tuple(
    spec for spec in TOOL_SPECS if not spec.optional
)


def tools_root(tools_dir: str | os.PathLike[str] | None = None) -> Path:
    if tools_dir:
        return Path(tools_dir)
    override = os.environ.get("LP_TOOLS_DIR")
    return Path(override) if override else DEFAULT_TOOLS_DIR


def bin_dir(tools_dir: str | os.PathLike[str] | None = None) -> Path:
    return tools_root(tools_dir) / "bin"


def tool_path(
    key: str, tools_dir: str | os.PathLike[str] | None = None,
) -> Path:
    spec = SPECS_BY_KEY.get(key)
    filename = spec.filename if spec else key
    return bin_dir(tools_dir) / filename


def is_installed(
    spec: ToolSpec, tools_dir: str | os.PathLike[str] | None = None,
) -> bool:
    path = tool_path(spec.key, tools_dir)
    try:
        return path.stat().st_size >= spec.min_size
    except OSError:
        return False


def missing_tools(
    tools_dir: str | os.PathLike[str] | None = None,
    include_optional: bool = True,
) -> list[ToolSpec]:
    specs = TOOL_SPECS if include_optional else ESSENTIAL_SPECS
    return [spec for spec in specs if not is_installed(spec, tools_dir)]


def _http_get(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={
        "User-Agent": _USER_AGENT,
        "Accept": "application/vnd.github+json, application/octet-stream",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _version_key(name: str) -> tuple[int, ...]:
    """Best-effort numeric version tuple parsed from an asset filename."""
    import re as _re

    m = _re.search(r"(\d+(?:\.\d+)+)", name)
    if not m:
        return ()
    try:
        return tuple(int(x) for x in m.group(1).split("."))
    except ValueError:
        return ()


def latest_asset(
    spec: ToolSpec, timeout: float = 15.0,
) -> tuple[str, str]:
    """Return ``(download_url, asset_name)`` for the newest matching asset.

    When several assets match (e.g. a repo publishing multiple versions), the
    one with the highest embedded version number is chosen instead of whichever
    happens to appear first — this is what previously caused an *older* tool to
    be downloaded when a newer release was available.
    """
    payload = _http_get(GITHUB_LATEST.format(repo=spec.repo), timeout)
    data = json.loads(payload.decode("utf-8"))
    assets = data.get("assets") or []
    for pattern in spec.asset_patterns:
        matches: list[tuple[tuple[int, ...], str, str]] = []
        for asset in assets:
            name = str(asset.get("name", ""))
            if not fnmatch.fnmatch(name.lower(), pattern.lower()):
                continue
            url = asset.get("browser_download_url")
            if url:
                matches.append((_version_key(name), str(url), name))
        if matches:
            # Highest version first; stable on name for equal versions.
            matches.sort(key=lambda t: (t[0], t[2]), reverse=True)
            _, url, name = matches[0]
            return url, name
    if spec.fallback_urls:
        return spec.fallback_urls[0], spec.filename
    raise ToolDownloadError(
        f"{spec.key}: no asset matching {spec.asset_patterns} in "
        f"{spec.repo}"
    )


def download_tool(
    spec: ToolSpec,
    tools_dir: str | os.PathLike[str] | None = None,
    timeout: float = 120.0,
    log=logger.info,
) -> Path:
    url, asset_name = latest_asset(spec, timeout)
    destination_dir = bin_dir(tools_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / spec.filename
    part = destination.with_name(destination.name + ".part")

    log(f"Downloading {spec.key} ({asset_name})...")
    payload = _http_get(url, timeout)
    if len(payload) < spec.min_size:
        raise ToolDownloadError(
            f"{spec.key}: download too small ({len(payload)} bytes)"
        )
    if not payload.startswith(_ZIP_MAGIC):
        raise ToolDownloadError(
            f"{spec.key}: download is not a JAR/ZIP archive"
        )
    part.write_bytes(payload)
    os.replace(part, destination)
    log(f"Installed {spec.key} -> {destination}")
    return destination


def ensure_tools(
    tools_dir: str | os.PathLike[str] | None = None,
    include_optional: bool = True,
    allow_download: bool | None = None,
    log=logger.info,
) -> dict[str, str]:
    """Install missing tools. Returns ``{key: ok|downloaded|missing|failed}``.

    ``include_optional`` defaults to True so bundletool is auto-installed too;
    its failure is non-fatal (see :func:`failed_tools`, which only reports
    essential tools).
    """
    if allow_download is None:
        allow_download = not _DISABLE
    specs = TOOL_SPECS if include_optional else ESSENTIAL_SPECS
    result: dict[str, str] = {}
    for spec in specs:
        if is_installed(spec, tools_dir):
            result[spec.key] = "ok"
            continue
        if not allow_download:
            result[spec.key] = "missing"
            continue
        try:
            download_tool(spec, tools_dir, log=log)
        except (ToolDownloadError, OSError) as e:
            log(f"Failed to download {spec.key}: {e}")
            result[spec.key] = "failed"
        else:
            result[spec.key] = "downloaded"
    return result


def failed_tools(result: dict[str, str]) -> list[str]:
    """Essential tools that are missing/failed — these DO abort the pipeline.

    Optional tools (bundletool) are intentionally excluded so a failed
    bundletool download never blocks a build that does not need AAB support.
    """
    essential = {spec.key for spec in ESSENTIAL_SPECS}
    return sorted(
        key for key, status in result.items()
        if status in ("missing", "failed") and key in essential
    )


def failed_optional_tools(result: dict[str, str]) -> list[str]:
    """Optional tools (bundletool) that are missing/failed — non-fatal info."""
    optional = {spec.key for spec in TOOL_SPECS} - {
        spec.key for spec in ESSENTIAL_SPECS
    }
    return sorted(
        key for key, status in result.items()
        if status in ("missing", "failed") and key in optional
    )


# ============================================================
# ADB (platform-tools) — a platform-specific binary, not a JAR
# ============================================================
_ADB_URLS = {
    "win32": "https://dl.google.com/android/repository/"
             "platform-tools-latest-windows.zip",
    "linux": "https://dl.google.com/android/repository/"
             "platform-tools-latest-linux.zip",
    "darwin": "https://dl.google.com/android/repository/"
              "platform-tools-latest-darwin.zip",
}
_ADB_BINARY_NAME = {
    "win32": "adb.exe",
    "linux": "adb",
    "darwin": "adb",
}


def adb_url() -> str | None:
    """Return the platform-tools download URL for this OS, or ``None``."""
    if sys.platform.startswith("win"):
        return _ADB_URLS["win32"]
    if sys.platform.startswith("linux"):
        return _ADB_URLS["linux"]
    if sys.platform.startswith("darwin"):
        return _ADB_URLS["darwin"]
    return None


def adb_path(tools_dir: str | os.PathLike[str] | None = None) -> Path:
    """Where the ``adb`` binary is (or would be) installed."""
    name = _ADB_BINARY_NAME.get(
        "win32" if sys.platform.startswith("win")
        else "linux" if sys.platform.startswith("linux")
        else "darwin",
        "adb",
    )
    return bin_dir(tools_dir) / name


def is_adb_installed(tools_dir: str | os.PathLike[str] | None = None) -> bool:
    try:
        return adb_path(tools_dir).stat().st_size >= 1024
    except OSError:
        return False


def ensure_adb(
    tools_dir: str | os.PathLike[str] | None = None,
    log=logger.info,
) -> bool:
    """Download Google's platform-tools zip and extract ``adb`` into tools/bin.

    Returns True when ``adb`` is present afterwards. Never raises — a failure is
    logged (adb is optional; the GUI/pipelines degrade without it).
    """
    import zipfile
    from io import BytesIO

    if is_adb_installed(tools_dir):
        log("adb already present")
        return True

    url = adb_url()
    if not url:
        log(f"adb: unsupported platform ({sys.platform})")
        return False

    dest = adb_path(tools_dir)
    try:
        log(f"Downloading adb (platform-tools) from {url}...")
        payload = _http_get(url, 120.0)
        if not payload.startswith(_ZIP_MAGIC):
            raise ToolDownloadError("adb: download is not a ZIP archive")
        with zipfile.ZipFile(BytesIO(payload)) as zf:
            target_name = _ADB_BINARY_NAME.get(
                "win32" if sys.platform.startswith("win")
                else "linux" if sys.platform.startswith("linux")
                else "darwin",
                "adb",
            )
            member = None
            for info in zf.infolist():
                base = info.filename.rsplit("/", 1)[-1]
                if base == target_name and "/platform-tools/" in (
                    "/" + info.filename
                ):
                    member = info
                    break
            if member is None:
                raise ToolDownloadError(
                    f"adb: {target_name} not found in platform-tools zip"
                )
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member) as src, open(dest, "wb") as out:
                out.write(src.read())
        if sys.platform.startswith("linux") or sys.platform.startswith(
            "darwin"
        ):
            with contextlib.suppress(OSError):
                dest.chmod(0o755)
        log(f"Installed adb -> {dest}")
        return True
    except (ToolDownloadError, OSError, zipfile.BadZipFile) as e:
        log(f"Failed to install adb: {e}")
        return False
