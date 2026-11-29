"""Test core/failure_codes.py — LP-style N1–N4 failure classification."""
from __future__ import annotations

from core.failure_codes import (
    FailureCode,
    classify_failure,
    format_failure,
)


def test_n1_signature():
    fc = classify_failure("java.lang.SecurityException: signature mismatch")
    assert fc.code == "N1"
    assert "sign" in fc.hint.lower() or "resign" in fc.hint.lower()


def test_n1_certificate():
    fc = classify_failure("Certificate verification failed")
    assert fc.code == "N1"


def test_n2_permission():
    fc = classify_failure("PermissionError: [Errno 13] Permission denied")
    assert fc.code == "N2"


def test_n2_root():
    fc = classify_failure("Operation not permitted: requires root")
    assert fc.code == "N2"


def test_n3_format():
    fc = classify_failure("BadZipFile: File is not a zip file")
    assert fc.code == "N3"


def test_n3_split():
    fc = classify_failure("Unsupported split APK bundle")
    assert fc.code == "N3"


def test_n4_selinux():
    fc = classify_failure("setenforce: SELinux prevents write to /system")
    assert fc.code == "N4"


def test_n4_mount():
    fc = classify_failure("EROFS: read-only file system, cannot remount")
    assert fc.code == "N4"


def test_n4_precedes_n2():
    # "mount" + "permission" both present -> N4 (more specific) wins.
    fc = classify_failure("mount permission denied on /system")
    assert fc.code == "N4"


def test_unknown_returns_none():
    fc = classify_failure("something totally unrelated happened")
    assert fc.code is None
    assert bool(fc) is False


def test_empty_returns_none():
    assert classify_failure("").code is None


def test_exception_object():
    fc = classify_failure(ValueError("signature check failed"))
    assert fc.code == "N1"


def test_format_failure_suffix():
    s = format_failure("Permission denied")
    assert s.startswith(" [N2]")
    assert s.strip() != ""


def test_format_failure_empty_when_unknown():
    assert format_failure("benign message") == ""


def test_failurecode_bool():
    assert bool(FailureCode("N1", "t", "h")) is True
    assert bool(FailureCode(None, "", "")) is False
