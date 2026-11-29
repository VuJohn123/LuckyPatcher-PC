"""Test scanner/checks/integrity_check.py — repack/signing-scheme detection."""
from __future__ import annotations

import struct
import zipfile

from scanner.checks.integrity_check import check_integrity


def _signing_block(ids: list[int]) -> bytes:
    """Build an APK Signing Block with the given scheme IDs."""
    pairs = b""
    for pair_id in ids:
        value = b"\x00" * 8  # minimal value payload
        pair = struct.pack("<I", pair_id) + value
        pairs += struct.pack("<Q", len(pair)) + pair
    # block = pairs + size(uint64) + magic(16)
    size = len(pairs) + 8 + 16
    return pairs + struct.pack("<Q", size) + b"APK Sig Block 42"


def _make_apk(path, *, scheme_ids=None, meta_inf=None):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("classes.dex", b"dex\n035\x00")
        if scheme_ids is not None:
            # Insert signing block before central directory by writing it as a
            # stored entry is not enough; we append raw after entries.
            pass
        for name, data in (meta_inf or {}).items():
            z.writestr(name, data)
    if scheme_ids is not None:
        with open(path, "ab") as f:
            f.write(_signing_block(scheme_ids))


def test_no_signature_no_finding(tmp_path):
    apk = tmp_path / "a.apk"
    _make_apk(apk)
    findings: list[dict] = []
    summary = check_integrity(str(apk), findings, [])
    # Unsigned → not notable per our rules.
    assert summary is not None
    assert summary["scheme"] == []
    assert findings == []


def test_v1_only_is_notable(tmp_path):
    apk = tmp_path / "a.apk"
    _make_apk(apk, meta_inf={"META-INF/CERT.RSA": b"fake"})
    findings: list[dict] = []
    summary = check_integrity(str(apk), findings, [])
    assert summary is not None
    assert summary["v1"] is True
    assert any(f["type"] == "repack_v1_only" for f in findings)


def test_v2_present_not_notable(tmp_path):
    apk = tmp_path / "a.apk"
    _make_apk(apk, scheme_ids=[0x7109871A],
              meta_inf={"META-INF/CERT.RSA": b"fake"})
    findings: list[dict] = []
    summary = check_integrity(str(apk), findings, [])
    assert summary is not None
    assert summary["v2"] is True
    # v1 + v2, no testkey → not notable.
    assert findings == []


def test_testkey_detected(tmp_path):
    apk = tmp_path / "a.apk"
    _make_apk(
        apk, scheme_ids=[0x7109871A],
        meta_inf={"META-INF/CERT.RSA": b"...CN=Test Key..."},
    )
    findings: list[dict] = []
    summary = check_integrity(str(apk), findings, [])
    assert summary is not None
    assert summary["testkey"] is True
    assert any(f["type"] == "repack_testkey" for f in findings)


def test_v3_detected(tmp_path):
    apk = tmp_path / "a.apk"
    _make_apk(apk, scheme_ids=[0xF05368C0])
    summary = check_integrity(str(apk), [], [])
    assert summary is not None
    assert summary["v3"] is True


def test_missing_file_graceful(tmp_path):
    assert check_integrity(str(tmp_path / "nope.apk"), [], []) is None


def test_signing_block_beyond_head_window(tmp_path, monkeypatch):
    """Regression: signing block sits at the tail, past the old 64 MB head read.

    Build [2 MB padding][valid zip][signing block] so the block is at the very
    end. With a small tail window the block is found; the leading padding is
    never read. This proves tail-reading (not head-reading) is used.
    """
    import io

    from scanner.checks import integrity_check

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("classes.dex", b"dex\n035\x00")
    zip_bytes = buf.getvalue()

    apk = tmp_path / "big.apk"
    with open(apk, "wb") as f:
        f.write(b"\x00" * (2 * 1024 * 1024))  # leading padding
        f.write(zip_bytes)
        f.write(_signing_block([0x7109871A]))  # block at the tail

    monkeypatch.setattr(integrity_check, "_TAIL_BYTES", 64 * 1024)
    summary = check_integrity(str(apk), [], [])
    assert summary is not None
    assert summary["v2"] is True


def test_block_outside_tail_window_not_found(tmp_path, monkeypatch):
    """If the block lies before the tail window, it is not detected."""
    from scanner.checks import integrity_check

    apk = tmp_path / "a.apk"
    # Signing block first, then 1 MB of trailing padding pushes it out of a
    # tiny tail window.
    with open(apk, "wb") as f:
        f.write(_signing_block([0x7109871A]))
        f.write(b"\x00" * (1024 * 1024))
    monkeypatch.setattr(integrity_check, "_TAIL_BYTES", 64 * 1024)
    summary = check_integrity(str(apk), [], [])
    assert summary is not None
    assert summary["v2"] is False
