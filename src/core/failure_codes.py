"""LP-style N1–N4 failure-code diagnostics.

Lucky Patcher users recognise a small set of failure codes when a patch or
install goes wrong. This module maps a raw exception/message onto that taxonomy
so Lucky Patcher PC's log speaks the same language:

    N1  Signature / verification failure
    N2  Permission denied / no root
    N3  Unsupported APK format (split / AAB / arch)
    N4  File-system / SELinux / mount problem

Classification is heuristic and conservative: it returns ``None`` when nothing
matches, so the caller can fall back to the raw message. It never raises.
"""
from __future__ import annotations

from dataclasses import dataclass

# Ordered (code, title, hint, keywords). First match wins; order matters so the
# more specific N4 (mount/SELinux) is checked before the broader N2 (permission).
_RULES: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "N1",
        "Signature / verification failure",
        "Remove signature verification, resign the APK, or use a valid key.",
        (
            "signature", "signing", "certificate", "cert ", "digest",
            "checksum", "verify", "verification", "checksignature",
            "signatures", "message digest", "sha1", "sha256", "tamper",
        ),
    ),
    (
        "N4",
        "File-system / SELinux / mount problem",
        "Remount /system read-write or use a systemless (Magisk) method; "
        "setenforce 0 only for testing.",
        (
            "selinux", "setenforce", "read-only", "readonly", "erofs",
            "mount", "remount", "filesystem", "file system", "no space",
            "enospc",
        ),
    ),
    (
        "N3",
        "Unsupported APK format",
        "Rebuild a universal APK or convert split/AAB with bundletool.",
        (
            "unsupported", "split apk", "splits", "aab", "androidbundle",
            "bundletool", "not a zip", "badzipfile", "bad zip",
            "apktool", "decode", "recompile", "invalid apk", "corrupt",
        ),
    ),
    (
        "N2",
        "Permission denied / no root",
        "Verify root access and grant it to Lucky Patcher PC; check file permissions.",
        (
            "permission denied", "operation not permitted", "eacces",
            "access denied", "must be root", "require root", "requires root",
            "not root", "no root", "root access", "su not found",
            "superuser", "forbidden",
        ),
    ),
)


@dataclass(frozen=True)
class FailureCode:
    """A classified failure. ``code`` is None when nothing matched."""

    code: str | None
    title: str
    hint: str

    def __bool__(self) -> bool:
        return self.code is not None


def classify_failure(error: object) -> FailureCode:
    """Map an exception or message to an LP failure code (never raises)."""
    text = _as_text(error).lower()
    if not text:
        return FailureCode(None, "", "")
    for code, title, hint, keywords in _RULES:
        if any(kw in text for kw in keywords):
            return FailureCode(code, title, hint)
    return FailureCode(None, "", "")


def format_failure(error: object) -> str:
    """Return a log-friendly suffix like `` [N1] <hint>`` or ``""``."""
    fc = classify_failure(error)
    if not fc:
        return ""
    return f" [{fc.code}] {fc.hint}"


def _as_text(error: object) -> str:
    if isinstance(error, BaseException):
        return f"{type(error).__name__}: {error}"
    return str(error)
