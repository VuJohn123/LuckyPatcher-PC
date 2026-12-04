"""
Ads blocklist — chặn URL quảng cáo + offline mode.

v3 (LP parity):
  - Load `assets/AdsBlockList.txt` + `assets/AdsBlockList_user_edit.txt`
    (LP-format 2 sections: [HTTP] + [ALL_STRINGS]).
  - Fallback DEFAULT_BLOCKLIST nếu không có file.
  - ReDoS-safe regex qua core.regex_safe.
  - Path prefilter + progress bar.
"""
from __future__ import annotations

import logging
import os
import re

from core.regex_safe import safe_sub
from patcher.base import BasePatcher

logger = logging.getLogger(__name__)

# A line is a usable hosts entry only if it is a real hostname (has a valid
# TLD). Shared by hosts_blocker (hosts generation) and validate_blocklist
# (the blocklist_check tool) so both agree on what counts as a host.
_DOMAIN_RE = re.compile(
    r"^(?=.{1,253}$)"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z]{2,63}$"
)

# A "host-like" entry is a bare token (no slash, no scheme) that was meant to
# be a domain. Used by validate_blocklist to flag malformed host entries.
_HOSTLIKE_RE = re.compile(r"^[a-z0-9.\-]+$")

# ---- Default fallback (nếu không có assets/) ----
DEFAULT_BLOCKLIST = (
    "doubleclick.net",
    "googleadservices.com",
    "googlesyndication.com",
    "admob.com",
    "applovin.com",
    "unity3d.com/ads",
    "facebook.com/ads",
    "ironsrc.com",
    "vungle.com",
    "chartboost.com",
    "adcolony.com",
    "mopub.com",
    "inmobi.com",
    "startapp.com",
    "pangle",
    "bytedance.com",
    "mintegral.com",
    "huawei.com/ads",
    "yandex.net/ads",
)

OFFLINE_METHODS = (
    "isOnline",
    "isConnected",
    "hasInternetConnection",
    "checkNetwork",
    "isNetworkAvailable",
    "isInternetAvailable",
    "hasNetwork",
    "isWifiConnected",
)

_METHOD_MODS = (
    r"(?:(?:public|private|protected|static|final|synthetic|abstract)\s+)+"
)

# safe_sub rejects patterns longer than 1000 chars. Group alternations into
# chunks so a large blocklist still fits, while scanning each file only once
# per chunk instead of once per pattern.
_MAX_ALTERNATION_CHUNK = 800


def _chunk_alternation(parts: list[str]) -> list[str]:
    """Group escaped literals into `(?:a|b|...)` chunks under the limit."""
    chunks: list[str] = []
    current: list[str] = []
    for part in parts:
        candidate_len = len("|".join([*current, part])) + 4
        if current and candidate_len > _MAX_ALTERNATION_CHUNK:
            chunks.append("(?:" + "|".join(current) + ")")
            current = [part]
        else:
            current.append(part)
    if current:
        chunks.append("(?:" + "|".join(current) + ")")
    return chunks


# Compile sẵn regex offline method
_OFFLINE_REGEX = {
    m: re.compile(
        r"(\.method\s+" + _METHOD_MODS + m
        + r"\(.*?\)Z.*?\.end\s+method)",
        re.DOTALL,
    )
    for m in OFFLINE_METHODS
}


# ============================================================
# LP-FORMAT PARSER
# ============================================================
def parse_ads_blocklist(filepath: str) -> tuple[list[str], list[str]]:
    """
    Parse file LP-format AdsBlockList.txt.

    Format:
        [HTTP]
        pattern1
        pattern2
        [ALL_STRINGS]
        string1
        string2

    Return (http_patterns, all_strings).
    Lines bắt đầu `#` hoặc trống → skip.
    """
    http: list[str] = []
    strings: list[str] = []
    section: str | None = None

    try:
        with open(filepath, encoding="utf-8", errors="ignore") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("[") and line.endswith("]"):
                    section = line[1:-1].strip().upper()
                    continue
                if section == "HTTP":
                    http.append(line)
                elif section == "ALL_STRINGS":
                    strings.append(line)
    except OSError as e:
        logger.warning("Failed to read AdsBlockList: %s", e)

    return http, strings


# ============================================================
# VALIDATION (blocklist_check tool)
# ============================================================
# Second-level labels that are not a registrable apex on their own (so
# "ads.example.co.uk" must not collapse to "co.uk"). Conservative on purpose.
_MULTI_TLD_SLD = {
    "co", "com", "net", "org", "gov", "edu", "ac", "or", "ne", "go", "gob",
}


def apex_of(host: str) -> str | None:
    """Return the registrable apex for a *simple* ``a.b.c`` host, else ``None``.

    Only collapses exactly-three-label hosts whose middle label is not a known
    second-level suffix, so ``ads.example.com`` -> ``example.com`` but
    ``x.example.co.uk`` is left alone (avoids over-blocking a whole ccTLD).
    """
    labels = host.split(".")
    if len(labels) != 3:
        return None
    if labels[1] in _MULTI_TLD_SLD:
        return None
    return f"{labels[1]}.{labels[2]}"


def _section_hosts(
    entries: list[str], include_apex: bool = False,
) -> list[str]:
    """Entries that survive the hosts hostname filter (deduped, ordered).

    When ``include_apex`` is True, the apex of each simple three-label host is
    emitted alongside it (e.g. ``ads.example.com`` **and** ``example.com``).
    Off by default to avoid over-blocking.
    """
    seen: set[str] = set()
    out: list[str] = []
    for raw in entries:
        d = raw.strip().lower().lstrip(".")
        if not d or d in seen or not _DOMAIN_RE.match(d):
            continue
        seen.add(d)
        out.append(d)
        if include_apex:
            apex = apex_of(d)
            if apex and apex not in seen and _DOMAIN_RE.match(apex):
                seen.add(apex)
                out.append(apex)
    return out


def validate_blocklist(filepath: str, include_apex: bool = False) -> dict:
    """
    Validate an LP-format AdsBlockList file.

    Returns a report dict with counts, ``errors`` (hard failures) and
    ``warnings`` (soft issues). ``ok`` is True when there are no errors.
    Pure and side-effect free — used by tools/scripts/blocklist_check.py.
    When ``include_apex`` is True, ``hosts`` counts the apex-collapsed set.
    """
    http, strings = parse_ads_blocklist(filepath)
    errors: list[str] = []
    warnings: list[str] = []

    if not http:
        errors.append("[HTTP] section is empty or missing")
    if not strings:
        warnings.append("[ALL_STRINGS] section is empty or missing")

    # Duplicates (case-insensitive) within each section.
    for name, entries in (("HTTP", http), ("ALL_STRINGS", strings)):
        seen: set[str] = set()
        dups: set[str] = set()
        for e in entries:
            key = e.lower()
            if key in seen:
                dups.add(e)
            seen.add(key)
        for d in sorted(dups):
            errors.append(f"duplicate in [{name}]: {d!r}")

    # Whitespace inside an entry breaks literal matching.
    for name, entries in (("HTTP", http), ("ALL_STRINGS", strings)):
        for e in entries:
            if any(c.isspace() for c in e):
                errors.append(f"whitespace in [{name}] entry: {e!r}")

    # Host-like [ALL_STRINGS] entries must be valid hostnames.
    for e in strings:
        if _HOSTLIKE_RE.match(e.lower()) and not _DOMAIN_RE.match(
            e.strip().lower().lstrip(".")
        ):
            warnings.append(
                f"[ALL_STRINGS] entry is host-like but not a valid "
                f"hostname (will be skipped by hosts): {e!r}"
            )

    hosts = _section_hosts([*http, *strings], include_apex=include_apex)
    return {
        "path": filepath,
        "http": len(http),
        "strings": len(strings),
        "hosts": len(hosts),
        "errors": errors,
        "warnings": warnings,
        "ok": not errors,
    }


# ============================================================
# PATCHER
# ============================================================
class AdsBlocklistPatcher(BasePatcher):
    def __init__(
        self,
        decompiled_path: str,
        blocklist_file: str | None = None,
        log_callback=print,
        file_cache=None,
    ):
        super().__init__(decompiled_path, log_callback, file_cache)

        if blocklist_file and os.path.exists(blocklist_file):
            # User-specified file → chỉ dùng file đó
            http_pats, strings = parse_ads_blocklist(blocklist_file)
            self.http_patterns = list(http_pats) or list(DEFAULT_BLOCKLIST)
            self.all_strings = strings
            self.log(
                f"[*] [AdsBlocklist] Custom file "
                f"({len(self.http_patterns)} HTTP + "
                f"{len(self.all_strings)} strings)"
            )
        else:
            # Auto-load từ assets/ (LP parity)
            http_pats, strings = self._load_lp_blocklists()
            if http_pats or strings:
                self.http_patterns = http_pats
                self.all_strings = strings
                self.log(
                    f"[*] [AdsBlocklist] LP-format loaded "
                    f"({len(http_pats)} HTTP + {len(strings)} strings)"
                )
            else:
                self.http_patterns = list(DEFAULT_BLOCKLIST)
                self.all_strings = []
                self.log(
                    f"[*] [AdsBlocklist] Default "
                    f"({len(self.http_patterns)} patterns)"
                )

    # ============================================================
    # LOAD LP BLOCKLISTS
    # ============================================================
    def _load_lp_blocklists(self) -> tuple[list[str], list[str]]:
        """
        Load LP-format blocklists từ assets/.
        Merge AdsBlockList.txt + AdsBlockList_user_edit.txt.

        Return (http_patterns, all_strings).
        """
        base = os.path.dirname(os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))
        ))
        assets_dir = os.path.join(base, "assets")

        http_patterns: list[str] = []
        all_strings: list[str] = []

        for fname in ("AdsBlockList.txt",
                      "AdsBlockList_user_edit.txt"):
            path = os.path.join(assets_dir, fname)
            if not os.path.exists(path):
                continue
            h, s = parse_ads_blocklist(path)
            http_patterns.extend(h)
            all_strings.extend(s)

        # Dedup (preserve order)
        http_patterns = list(dict.fromkeys(http_patterns))
        all_strings = list(dict.fromkeys(all_strings))

        return http_patterns, all_strings

    # ============================================================
    # REMOVE URLS
    # ============================================================
    def remove_ad_urls_from_smali(self) -> int:
        """
        Replace ad URLs với 127.0.0.1 loopback.
        Path prefilter: chỉ scan file có chứa `"http`.
        """
        self.log("[*] [AdsBlocklist] Removing ad URLs")

        # Prebuild patterns — escape domains, then group into alternations so
        # each file is regex-scanned once per chunk instead of once per domain.
        patterns = [
            r'"https?://[^"]*' + chunk + r'[^"]*"'
            for chunk in _chunk_alternation(
                [re.escape(domain) for domain in self.http_patterns]
            )
        ]

        replacement = '"http://127.0.0.1"'

        def _transform(content: str, filepath: str) -> str | None:
            original = content
            for pat in patterns:
                new, ok = safe_sub(
                    pat, replacement, content,
                    log_callback=self.log,
                )
                if ok and new != content:
                    content = new
            return content if content != original else None

        return self.patch_files(
            _transform,
            prefilter_keywords=('"http', '"https'),
            label="AdsBlocklist-URL",
        )

    # ============================================================
    # OFFLINE MODE
    # ============================================================
    def make_ads_offline(self) -> int:
        """
        Force network-check methods → return false.
        Path prefilter: chỉ scan file có chứa method name.
        """
        self.log("[*] [AdsBlocklist] Making ads offline")

        def _transform(content: str, filepath: str) -> str | None:
            original = content
            for regex in _OFFLINE_REGEX.values():
                for match in regex.finditer(content):
                    full = match.group(0)
                    # Skip method có annotation phức tạp
                    if ".annotation" in full.split(".end method")[0]:
                        continue
                    header = full.split("\n")[0]
                    replacement = (
                        f"{header}\n"
                        "    .locals 1\n"
                        "    const/4 v0, 0x0\n"
                        "    return v0\n"
                        ".end method"
                    )
                    content = content.replace(full, replacement)
                    break  # 1 method/loại/file
            return content if content != original else None

        return self.patch_files(
            _transform,
            prefilter_keywords=OFFLINE_METHODS,
            label="AdsBlocklist-Offline",
        )

    # ============================================================
    # REMOVE STRINGS (LP ALL_STRINGS section)
    # ============================================================
    def remove_ad_strings(self) -> int:
        """
        Remove exact string literals (LP ALL_STRINGS section).
        """
        if not self.all_strings:
            return 0
        self.log("[*] [AdsBlocklist] Removing ad strings")

        # Prebuild patterns — group exact literals into alternations (one
        # regex pass per chunk instead of one pass per string).
        string_patterns = [
            r'"' + chunk + r'"'
            for chunk in _chunk_alternation(
                [re.escape(s) for s in self.all_strings]
            )
        ]
        string_prefilter = tuple(self.all_strings)

        def _transform(content: str, filepath: str) -> str | None:
            original = content
            for pat in string_patterns:
                new, ok = safe_sub(
                    pat, '""', content,
                    log_callback=self.log,
                )
                if ok:
                    content = new
            return content if content != original else None

        return self.patch_files(
            _transform,
            prefilter_keywords=string_prefilter,
            label="AdsBlocklist-Strings",
        )

    # ============================================================
    # MAIN
    # ============================================================
    def patch(self) -> int:
        """Interface tương thích lazy_loader."""
        total = 0
        total += self.remove_ad_urls_from_smali()
        total += self.remove_ad_strings()
        total += self.make_ads_offline()
        return total
