"""Download and verify the external Java tools Lucky Patcher PC needs.

The JARs are not committed (see ``.gitignore``): apktool, smali, baksmali,
uber-apk-signer and bundletool are fetched from their official GitHub
releases on first use. GDA is proprietary and stays optional.

Env:
  LP_TOOL_AUTO_DOWNLOAD=0        disable automatic downloads
  LP_TOOLS_DIR=<path>            override the tools directory
"""
from __future__ import annotations

import fnmatch
import json
import logging
import os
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
        fallback_urls=(
            "https://bitbucket.org/JesusFreke/smali/downloads/"
            "smali-2.5.2.jar",
        ),
    ),
    ToolSpec(
        "baksmali", "baksmali.jar", "google/smali",
        ("baksmali-*.jar",),
        fallback_urls=(
            "https://bitbucket.org/JesusFreke/smali/downloads/"
            "baksmali-2.5.2.jar",
        ),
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


def latest_asset(
    spec: ToolSpec, timeout: float = 15.0,
) -> tuple[str, str]:
    """Return ``(download_url, asset_name)`` for the newest matching asset."""
    payload = _http_get(GITHUB_LATEST.format(repo=spec.repo), timeout)
    data = json.loads(payload.decode("utf-8"))
    assets = data.get("assets") or []
    for pattern in spec.asset_patterns:
        for asset in assets:
            name = str(asset.get("name", ""))
            if not fnmatch.fnmatch(name.lower(), pattern.lower()):
                continue
            url = asset.get("browser_download_url")
            if url:
                return str(url), name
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
