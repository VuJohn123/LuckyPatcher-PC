"""
Repack / signing-scheme integrity check.

Detects which Android APK Signature Scheme versions are present (v1 JAR, v2/v3
APK Signing Block) and whether the certificate looks like the AOSP test key
(the default Lucky Patcher PC re-sign key). This complements the packer checks: a v1-only
or testkey-signed APK is a strong repack / mod indicator, and the absence of a
v2/v3 block means signature-level integrity checks in the app are weaker.

Pure stdlib — no cryptography dependency. It reads the APK Signing Block magic
("APK Sig Block 42") that sits between the ZIP entries and the Central
Directory, and the v1 META-INF signature files.

The signing block lives at the *end* of the file (just before the central
directory), so we read the tail — not the head — to stay correct for large
APKs whose signing block lies far past the first few megabytes.
"""
from __future__ import annotations

import os
import struct
import zipfile

# APK Signing Block magic (16 bytes) at the end of the block.
_APK_SIG_MAGIC = b"APK Sig Block 42"
# v2/v3 block IDs.
_ID_V2 = 0x7109871A
_ID_V3 = 0xF05368C0
# AOSP test key certificate subject marker (common in re-signed/modded APKs).
_TESTKEY_MARKERS = (b"Test Key", b"testkey", b"AOSP")
# How many trailing bytes to inspect for the signing block. The block plus the
# central directory sit at the tail; 32 MB comfortably covers real APKs while
# keeping memory bounded.
_TAIL_BYTES = 32 * 1024 * 1024


def _find_signing_block(data: bytes) -> dict:
    """Locate the APK Signing Block and return which scheme IDs are present."""
    result = {"v2": False, "v3": False}
    idx = data.rfind(_APK_SIG_MAGIC)
    if idx < 0:
        return result
    # The magic is followed by the 8-byte little-endian block size, then the
    # block. The 16-byte magic sits at the very end of the block.
    size_off = idx - 8
    if size_off < 0:
        return result
    try:
        (block_size,) = struct.unpack_from("<Q", data, size_off)
    except struct.error:
        return result
    # block_size counts everything after the leading size field:
    # pairs + trailing size(8) + magic(16). The ID-value pairs therefore live
    # between the leading size field and the trailing size field at size_off.
    pairs_len = block_size - 8 - 16
    if pairs_len < 0:
        return result
    pairs_start = size_off - pairs_len
    if pairs_start < 0:
        return result
    block = data[pairs_start:size_off]
    # Walk the ID-value pairs: uint64 length + uint32 id + value.
    pos = 0
    n = len(block)
    while pos + 12 <= n:
        (pair_len,) = struct.unpack_from("<Q", block, pos)
        if pair_len < 4 or pos + 8 + pair_len > n:
            break
        (pair_id,) = struct.unpack_from("<I", block, pos + 8)
        if pair_id == _ID_V2:
            result["v2"] = True
        elif pair_id == _ID_V3:
            result["v3"] = True
        pos += 8 + pair_len
    return result


def check_integrity(
    apk_path: str,
    findings: list[dict],
    available_patches: list[str],
) -> dict | None:
    """Append a finding describing the APK's signing/repack posture."""
    try:
        size = os.path.getsize(apk_path)
        with open(apk_path, "rb") as f:
            if size > _TAIL_BYTES:
                f.seek(size - _TAIL_BYTES)
            tail = f.read(_TAIL_BYTES)
    except OSError:
        return None

    block = _find_signing_block(tail)
    has_v2 = block["v2"]
    has_v3 = block["v3"]

    # v1 JAR signature files.
    has_v1 = False
    testkey = False
    try:
        with zipfile.ZipFile(apk_path) as z:
            for name in z.namelist():
                upper = name.upper()
                if upper.startswith("META-INF/") and upper.endswith(
                    (".RSA", ".DSA", ".EC")
                ):
                    has_v1 = True
                if name.startswith("META-INF/") and name.endswith(".RSA"):
                    try:
                        if any(m in z.read(name) for m in _TESTKEY_MARKERS):
                            testkey = True
                    except Exception:
                        pass
    except Exception:
        pass

    scheme = []
    if has_v1:
        scheme.append("v1")
    if has_v2:
        scheme.append("v2")
    if has_v3:
        scheme.append("v3")

    summary = {
        "v1": has_v1,
        "v2": has_v2,
        "v3": has_v3,
        "testkey": testkey,
        "scheme": scheme,
    }

    # Only surface a finding when there's something notable: testkey signature
    # (repack/mod indicator) or v1-only (no v2/v3 integrity).
    notable = testkey or (has_v1 and not has_v2 and not has_v3)
    if not notable:
        return summary

    if testkey:
        findings.append({
            "type": "repack_testkey",
            "color": "yellow",
            "title": "Test-key Signature",
            "description": (
                "APK is signed with the AOSP test key — typical of a "
                "re-signed or modded build."
            ),
            "details": [("scheme", "+".join(scheme) or "none")],
            "action": None,
        })
    elif has_v1 and not has_v2 and not has_v3:
        findings.append({
            "type": "repack_v1_only",
            "color": "yellow",
            "title": "v1-only Signature",
            "description": (
                "APK has only a v1 (JAR) signature — no v2/v3 APK Signing "
                "Block. Signature-level integrity checks are weaker."
            ),
            "details": ["scheme: v1"],
            "action": None,
        })

    return summary
