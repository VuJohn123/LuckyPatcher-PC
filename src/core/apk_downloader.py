"""Tải APK từ nhiều nguồn — có retry, timeout, URL validation, size limit."""
from __future__ import annotations

import contextlib
import html as html_module
import ipaddress
import logging
import os
import re
from urllib.parse import parse_qs, unquote, urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)


# ============================================================
# SECURITY CONSTANTS
# ============================================================
ALLOWED_SCHEMES = frozenset({"http", "https"})
MAX_DOWNLOAD_SIZE = 500 * 1024 * 1024          # 500 MB
MAX_REDIRECTS = 5
BLOCKED_HOSTS = frozenset({
    "localhost", "127.0.0.1", "0.0.0.0", "::1",
    "169.254.169.254",                          # AWS metadata
})

PLAY_SEARCH_URL = "https://play.google.com/store/search"
PLAY_DETAILS_URL = "https://play.google.com/store/apps/details"
FDROID_SEARCH_URL = "https://search.f-droid.org/"
FDROID_API_URL = "https://f-droid.org/api/v1/packages"
FDROID_REPO_URL = "https://f-droid.org/repo"
APKPURE_DOWNLOAD_URL = "https://d.apkpure.com/b"

ARCHIVE_MAGIC = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")

_PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
_PLAY_ID_RE = re.compile(r"[?&]id=([A-Za-z0-9_.]+)")
_FDROID_PKG_RE = re.compile(r"/packages/([A-Za-z0-9_.]+)")


class UnsafeDownloadError(Exception):
    """URL không an toàn — SSRF, scheme lạ, kích thước vượt giới hạn."""


def _validate_url(url: str) -> str:
    """
    Validate URL trước khi download. Chống:
      - Non-http(s) scheme (file://, ftp://, gopher://)
      - SSRF vào localhost / metadata endpoint / private IP
      - URL rỗng / không parse được
    """
    if not url or not isinstance(url, str):
        raise UnsafeDownloadError("Empty or invalid URL")

    parsed = urlparse(url.strip())

    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise UnsafeDownloadError(
            f"Scheme not allowed: {parsed.scheme!r} "
            f"(allowed: {sorted(ALLOWED_SCHEMES)})"
        )

    host = (parsed.hostname or "").lower()
    if not host:
        raise UnsafeDownloadError("URL is missing host")

    # Block hostname đen
    if host in BLOCKED_HOSTS:
        raise UnsafeDownloadError(f"Blocked host: {host}")

    # Block IP private/link-local/loopback nếu host là IP
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise UnsafeDownloadError(f"Blocked private IP: {host}")
    except ValueError:
        # host là domain, không phải IP → OK
        pass

    # Chỉ cho phép ký tự hợp lệ trong hostname
    if not re.match(r"^[a-z0-9.\-]+$", host):
        raise UnsafeDownloadError(f"Hostname contains invalid characters: {host}")

    return url.strip()


def _extract_package(text: str) -> str | None:
    """Return a package name from a package string or store URL."""
    value = (text or "").strip()
    if not value:
        return None
    if _PACKAGE_RE.match(value):
        return value

    parsed = urlparse(value if "://" in value else f"https://{value}")
    host = (parsed.hostname or "").lower()

    if host == "play.google.com":
        ids = parse_qs(parsed.query).get("id")
        if ids and _PACKAGE_RE.match(ids[0]):
            return ids[0]

    if host == "f-droid.org" or host.endswith(".f-droid.org"):
        match = _FDROID_PKG_RE.search(parsed.path)
        if match:
            return match.group(1)

    return None


class APKDownloader:
    """Tìm và tải APK từ Google Play (qua APKPure) và F-Droid."""

    def __init__(self, download_dir: str | None = None,
                 log_callback=print, config: dict | None = None):
        self.download_dir = download_dir or os.path.join(
            os.path.expanduser("~"), "Downloads", "LP_Downloads"
        )
        os.makedirs(self.download_dir, exist_ok=True)
        self.log = log_callback

        net_cfg = (config or {}).get("network", {})
        self.timeout = (
            net_cfg.get("connect_timeout", 10),
            net_cfg.get("read_timeout", 60),
        )
        self.max_size = net_cfg.get("max_download_size", MAX_DOWNLOAD_SIZE)

        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        })
        # Set redirect limit tại session level (không phải kwarg)
        # — requests.Session.get() không accept max_redirects kwarg.
        self.session.max_redirects = MAX_REDIRECTS

        retry = Retry(
            total=net_cfg.get("max_retries", 3),
            backoff_factor=net_cfg.get("backoff_factor", 1.5),
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=["GET", "HEAD"],
        )
        adapter = HTTPAdapter(
            max_retries=retry,
            pool_connections=10,
            pool_maxsize=20,
        )
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

    # ============================================================
    # SEARCH
    # ============================================================
    def search_google_play(self, query: str, limit: int = 10) -> list[dict]:
        """Search the public Play Store page and return app cards."""
        query = (query or "").strip()
        if not query:
            return []
        try:
            resp = self.session.get(
                PLAY_SEARCH_URL,
                params={"q": query, "c": "apps", "hl": "en", "gl": "us"},
                timeout=self.timeout,
            )
            resp.raise_for_status()
        except requests.RequestException as e:
            self.log(f"[!] Google Play search error: {e}")
            return []
        return self._parse_play_search(resp.text, limit)

    @staticmethod
    def _parse_play_search(html_text: str, limit: int = 10) -> list[dict]:
        results: list[dict] = []
        seen: set[str] = set()
        anchors = list(re.finditer(
            r'<a\b(?=[^>]*href="/store/apps/details\?id='
            r'([A-Za-z0-9_.]+)")[^>]*>',
            html_text,
        ))
        for index, match in enumerate(anchors):
            package = match.group(1)
            if package in seen:
                continue

            tag = match.group(0)
            label = re.search(r'aria-label="([^"]*)"', tag)
            title = ""
            if label and "screenshot" not in label.group(1).lower():
                title = html_module.unescape(label.group(1)).strip()

            # Card markup differs: the first result keeps its content after
            # the anchor, later results keep it inside the anchor.
            end = (
                anchors[index + 1].start()
                if index + 1 < len(anchors)
                else match.end() + 4000
            )
            card = html_text[match.start(): min(end, match.start() + 6000)]
            if not title:
                heading = re.search(
                    r'<span class="DdYX5">([^<]+)</span>', card
                )
                if heading:
                    title = html_module.unescape(heading.group(1)).strip()
            if not title:
                continue

            icon_match = re.search(
                r'<img[^>]+src="([^"]*=(?:s64|s128)-rw[^"]*)"', card
            )
            if icon_match is None:
                icon_match = re.search(r'<img[^>]+src="([^"]+)"', card)
            icon = icon_match.group(1) if icon_match else ""

            seen.add(package)
            results.append({
                "package": package,
                "title": title,
                "icon": icon,
                "source": "play",
            })
            if len(results) >= limit:
                break
        return results

    def search_fdroid(self, query: str, limit: int = 10) -> list[dict]:
        """Search F-Droid and return app cards."""
        query = (query or "").strip()
        if not query:
            return []
        try:
            resp = self.session.get(
                FDROID_SEARCH_URL,
                params={"q": query, "lang": "en"},
                timeout=self.timeout,
            )
            resp.raise_for_status()
        except requests.RequestException as e:
            self.log(f"[!] F-Droid search error: {e}")
            return []
        return self._parse_fdroid_search(resp.text, limit)

    @staticmethod
    def _parse_fdroid_search(html_text: str, limit: int = 10) -> list[dict]:
        card = re.compile(
            r'<a\s+class="package-header"\s+'
            r'href="https://f-droid\.org/[^"]*?/packages/'
            r'([A-Za-z0-9_.]+)">\s*'
            r'<img\s+class="package-icon"\s+src="([^"]*)"[^>]*>'
            r".*?<h4\s+class=\"package-name\">\s*([^<]+?)\s*</h4>",
            re.S,
        )
        results: list[dict] = []
        seen: set[str] = set()
        for match in card.finditer(html_text):
            package = match.group(1)
            if package in seen:
                continue
            seen.add(package)
            results.append({
                "package": package,
                "title": html_module.unescape(match.group(3)).strip(),
                "icon": match.group(2),
                "source": "fdroid",
            })
            if len(results) >= limit:
                break
        return results

    def search_apps(
        self, query: str, source: str = "play", limit: int = 10,
    ) -> list[dict]:
        """Search a store. ``source`` is ``play`` or ``fdroid``."""
        if source == "fdroid":
            return self.search_fdroid(query, limit)
        return self.search_google_play(query, limit)

    def resolve_package(self, text: str, source: str = "play") -> str | None:
        """Resolve an app name, package name, or store URL to a package."""
        package = _extract_package(text)
        if package:
            return package
        results = self.search_apps(text, source=source, limit=1)
        if results:
            return str(results[0]["package"])
        return None

    # ============================================================
    # APP INFO
    # ============================================================
    def get_google_play_app_info(self, package_name: str) -> dict | None:
        try:
            from google_play_scraper import app as gp_app
            info = gp_app(package_name)
            return {
                "title": info["title"],
                "package": package_name,
                "developer": info.get("developer", ""),
                "version": info.get("version", ""),
                "size": info.get("size", ""),
                "installs": info.get("installs", ""),
                "score": info.get("score") or 0,
                "icon": info.get("icon", ""),
                "description": (info.get("description", "") or "")[:200] + "...",
                "source": "play",
            }
        except ImportError:
            self.log("[!] google-play-scraper is not installed")
            return None
        except Exception as e:
            self.log(f"[!] Google Play error: {e}")
            return None

    def get_play_app_info_html(self, package: str) -> dict | None:
        """Read app metadata from the public Play Store details page."""
        try:
            resp = self.session.get(
                PLAY_DETAILS_URL,
                params={"id": package, "hl": "en", "gl": "us"},
                timeout=self.timeout,
            )
            resp.raise_for_status()
        except requests.RequestException as e:
            self.log(f"[!] Google Play info error: {e}")
            return None

        html_text = resp.text
        title_match = re.search(
            r'<meta property="og:title" content="([^"]*)"', html_text
        )
        if not title_match:
            return None
        title = html_module.unescape(title_match.group(1))
        for suffix in (" - Apps on Google Play", " - Google Play"):
            if title.endswith(suffix):
                title = title[: -len(suffix)]
                break

        description = re.search(
            r'<meta[^>]*name="description"[^>]*content="([^"]*)"', html_text
        )
        icon = re.search(
            r'<meta property="og:image" content="([^"]*)"', html_text
        )
        developer = re.search(
            r'"author"\s*:\s*\{[^}]*"name"\s*:\s*"([^"]+)"', html_text
        )
        score = re.search(r'"ratingValue"\s*:\s*"?([\d.]+)', html_text)
        installs = re.search(
            r'<div class="ClM7O">([^<]+)</div>\s*'
            r'<div class="g1rdde">Downloads</div>',
            html_text,
        )

        return {
            "title": title,
            "package": package,
            "developer": (
                html_module.unescape(developer.group(1)) if developer else ""
            ),
            "version": "",
            "size": "",
            "installs": installs.group(1).strip() if installs else "",
            "score": float(score.group(1)) if score else 0,
            "icon": icon.group(1) if icon else "",
            "description": (
                html_module.unescape(description.group(1)) if description else ""
            ),
            "source": "play",
        }

    def get_fdroid_app_info(self, package: str) -> dict | None:
        """Read version metadata from the F-Droid API."""
        try:
            resp = self.session.get(
                f"{FDROID_API_URL}/{package}", timeout=self.timeout
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
        except (requests.RequestException, ValueError) as e:
            self.log(f"[!] F-Droid info error: {e}")
            return None
        if not isinstance(data, dict):
            return None

        version_code = data.get("suggestedVersionCode")
        version_name = ""
        for entry in data.get("packages") or []:
            if not isinstance(entry, dict):
                continue
            if entry.get("versionCode") == version_code:
                version_name = str(entry.get("versionName") or "")
                break
        return {
            "title": package,
            "package": package,
            "developer": "",
            "version": version_name,
            "version_code": version_code,
            "size": "",
            "installs": "",
            "score": 0,
            "icon": "",
            "description": "",
            "source": "fdroid",
        }

    def get_app_info(self, package: str, source: str = "play") -> dict | None:
        """Return app metadata, falling back to the public store page."""
        if source == "fdroid":
            return self.get_fdroid_app_info(package)
        info = self.get_google_play_app_info(package)
        if info:
            return info
        return self.get_play_app_info_html(package)

    # ============================================================
    # DOWNLOAD
    # ============================================================
    def download_from_apkpure(
        self, package: str, kind: str = "apk", output_path: str | None = None,
    ) -> str | None:
        """Download an APK or XAPK from APKPure's package-based endpoint."""
        if not _PACKAGE_RE.match(package):
            self.log(f"[!] Invalid package name: {package!r}")
            return None
        archive = "XAPK" if kind.lower() == "xapk" else "APK"
        url = f"{APKPURE_DOWNLOAD_URL}/{archive}/{package}?version=latest"
        fallback_name = os.path.basename(
            self._out_path(package, "apkpure")
        )
        if archive == "XAPK":
            fallback_name = f"{fallback_name[:-4]}.xapk"
        return self._download(
            url,
            output_path,
            fallback_name=fallback_name,
            expect_archive=True,
        )

    def download_from_fdroid(
        self, package: str, output_path: str | None = None,
    ) -> str | None:
        """Download the suggested F-Droid build for a package."""
        if not _PACKAGE_RE.match(package):
            self.log(f"[!] Invalid package name: {package!r}")
            return None
        info = self.get_fdroid_app_info(package)
        if not info:
            return None
        version_code = info.get("version_code")
        if not version_code:
            self.log(f"[!] F-Droid has no version for {package}")
            return None
        version_name = str(info.get("version") or version_code)
        url = f"{FDROID_REPO_URL}/{package}_{version_code}.apk"
        return self._download(
            url,
            output_path,
            fallback_name=f"{package}_{version_name}.apk",
            expect_archive=True,
        )

    def download_from_direct_url(
        self, url: str, output_path: str | None = None,
    ) -> str | None:
        return self._download(url, output_path, expect_archive=True)

    # ============================================================
    # ICON
    # ============================================================
    # Icons are tiny; cap them hard so a hostile/mislabelled URL can't
    # pull a huge file through the icon path.
    MAX_ICON_SIZE = 8 * 1024 * 1024  # 8 MB
    _ICON_EXTS = (
        ("webp", ".webp"), ("png", ".png"),
        ("jpeg", ".jpg"), ("jpg", ".jpg"), ("gif", ".gif"),
    )

    def download_icon(
        self, icon_url: str, package: str, output_path: str | None = None,
    ) -> str | None:
        """Download an app's store icon next to the APK.

        Returns the local path to the saved image, or ``None`` on any failure
        (missing URL, unsafe URL, network error, oversize). Never raises — the
        icon is purely cosmetic, so a failure must not disturb the APK flow.
        """
        if not icon_url or not isinstance(icon_url, str):
            return None
        try:
            url = _validate_url(icon_url)
        except UnsafeDownloadError as e:
            self.log(f"[!] [Downloader] Icon URL rejected: {e}")
            return None

        try:
            resp = self.session.get(
                url, stream=True, timeout=self.timeout, allow_redirects=True,
            )
            resp.raise_for_status()

            content_type = resp.headers.get("Content-Type", "").lower()
            ext = ".png"
            for needle, candidate in self._ICON_EXTS:
                if needle in content_type:
                    ext = candidate
                    break

            content_length = int(resp.headers.get("content-length", 0) or 0)
            if content_length > self.MAX_ICON_SIZE:
                self.log("[!] [Downloader] Icon too large — skipped")
                return None

            if output_path is None:
                safe_pkg = re.sub(
                    r"[^a-zA-Z0-9._\-]", "_", package or "app"
                )[:100]
                output_path = os.path.join(
                    self.download_dir, f"{safe_pkg}_icon{ext}"
                )
            elif not os.path.splitext(output_path)[1]:
                output_path = output_path + ext

            os.makedirs(os.path.dirname(output_path), exist_ok=True)
            downloaded = 0
            with open(output_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    downloaded += len(chunk)
                    if downloaded > self.MAX_ICON_SIZE:
                        f.close()
                        os.remove(output_path)
                        self.log("[!] [Downloader] Icon exceeded size — skipped")
                        return None
                    f.write(chunk)

            if downloaded == 0:
                with contextlib.suppress(OSError):
                    os.remove(output_path)
                return None

            self.log(f"[✔] [Downloader] Icon saved: {output_path}")
            return output_path
        except requests.Timeout:
            self.log("[!] [Downloader] Icon download timeout")
        except requests.RequestException as e:
            self.log(f"[!] [Downloader] Icon network error: {e}")
        except OSError as e:
            self.log(f"[!] [Downloader] Icon I/O error: {e}")
        except Exception as e:  # noqa: BLE001 - cosmetic, never fatal
            self.log(f"[!] [Downloader] Icon download failed: {e}")
            logger.debug("Icon download crashed", exc_info=True)
        return None

    # ---------------- INTERNAL ----------------
    def _download(
        self,
        url: str,
        output_path: str | None,
        fallback_name: str | None = None,
        expect_archive: bool = False,
    ) -> str | None:
        # === SECURITY GATE ===
        try:
            url = _validate_url(url)
        except UnsafeDownloadError as e:
            self.log(f"[!] [Security] URL rejected: {e}")
            logger.warning("Unsafe URL rejected: %s", e)
            return None

        self.log(f"[*] [Downloader] GET {url}")
        try:
            resp = self.session.get(
                url, stream=True, timeout=self.timeout,
                allow_redirects=True,
            )
            resp.raise_for_status()

            content_type = resp.headers.get("Content-Type", "").lower()
            if "text/html" in content_type or "application/json" in content_type:
                self.log(
                    f"[!] Server returned {content_type or 'a web page'} "
                    "instead of an APK"
                )
                return None

            # === SIZE LIMIT ===
            content_length = int(resp.headers.get("content-length", 0) or 0)
            if content_length > self.max_size:
                self.log(
                    f"[!] File too large: {content_length / 1024 / 1024:.1f} MB "
                    f"(limit {self.max_size / 1024 / 1024:.0f} MB)"
                )
                return None

            if output_path is None:
                name = self._filename(url, resp)
                if fallback_name and (
                    name == "downloaded.apk"
                    or not name.lower().endswith(
                        (".apk", ".xapk", ".apks", ".zip")
                    )
                ):
                    name = self._sanitize_filename(fallback_name)
                output_path = os.path.join(self.download_dir, name)

            os.makedirs(os.path.dirname(output_path), exist_ok=True)
            downloaded = 0
            last_pct = -10

            with open(output_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    downloaded += len(chunk)

                    # Kiểm tra size ngay cả khi không có Content-Length
                    if downloaded > self.max_size:
                        f.close()
                        os.remove(output_path)
                        self.log(
                            f"[!] Exceeded size limit "
                            f"({self.max_size / 1024 / 1024:.0f} MB) — aborted"
                        )
                        return None

                    f.write(chunk)

                    if content_length:
                        pct = int(downloaded * 100 / content_length)
                        if pct - last_pct >= 10:
                            self.log(f"[*] [Downloader] {pct}%")
                            last_pct = pct

            if expect_archive and not self._is_zip(output_path):
                os.remove(output_path)
                self.log(
                    "[!] Downloaded file is not a valid APK/XAPK archive"
                )
                return None

            self.log(
                f"[✔] [Downloader] {output_path} "
                f"({downloaded / 1024 / 1024:.1f} MB)"
            )
            return output_path

        except requests.Timeout:
            self.log(f"[!] Download timeout: {url}")
        except requests.RequestException as e:
            self.log(f"[!] Download network error: {e}")
        except OSError as e:
            self.log(f"[!] Download I/O error: {e}")
        except Exception as e:
            self.log(f"[!] Download unexpected: {e}")
            logger.exception("Download crashed")
        return None

    @staticmethod
    def _is_zip(path: str) -> bool:
        try:
            with open(path, "rb") as f:
                return f.read(4) in ARCHIVE_MAGIC
        except OSError:
            return False

    def _out_path(self, package_name: str, source: str) -> str:
        # Sanitize package name để tránh path traversal
        safe_pkg = re.sub(r"[^a-zA-Z0-9._\-]", "_", package_name)[:100]
        return os.path.join(
            self.download_dir, f"{safe_pkg}_{source}.apk"
        )

    def _filename(self, url: str, resp) -> str:
        """
        Parse filename theo thứ tự ưu tiên:
          1. RFC 5987: filename*=UTF-8''name.ext
          2. RFC 6266: filename="name.ext"
          3. URL path basename
          4. Fallback: "downloaded.apk"
        """
        cd = resp.headers.get("Content-Disposition", "")

        # RFC 5987 — phải check TRƯỚC "filename=" (vì "filename*=..."
        # cũng chứa substring nhưng khác pattern)
        if "filename*=" in cd:
            m = re.search(r"filename\*=UTF-8''([^;]+)", cd)
            if m:
                name = unquote(m.group(1).strip().strip('"'))
                return self._sanitize_filename(name)

        # RFC 6266 legacy
        if "filename=" in cd:
            m = re.search(r'filename="?([^";]+)"?', cd)
            if m:
                return self._sanitize_filename(
                    m.group(1).strip().strip('"')
                )

        # URL path
        path = urlparse(url).path
        name = os.path.basename(path)
        if name and "." in name:
            return self._sanitize_filename(unquote(name))
        return "downloaded.apk"

    @staticmethod
    def _sanitize_filename(name: str) -> str:
        """Chỉ giữ basename + ký tự hợp lệ — chống path traversal."""
        name = os.path.basename(name.replace("\\", "/"))
        name = re.sub(r"[^\w.\-]", "_", name)
        return name[:200] or "download.apk"
