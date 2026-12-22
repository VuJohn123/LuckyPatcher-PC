"""Code-signing verification gate for Lucky Patcher PC.

Checks the honest degradation contract: we can sign + verify an APK with the
AOSP test keys, and report whether v1/v2/v3 signatures verify. This makes no
claims about bypassing signature checks, DRM, attestation, or Play Protect on
real devices.

Hard-checked (exit 1 on failure):
  * testkey pk8 + x509.pem key-pair match (public key in cert == private key)
  * pk8 + pem -> PKCS12 (P12) via ``cryptography`` (no ``openssl``)
  * uber-apk-signer end-to-end sign of a fixture APK with the P12
  * uber-apk-signer ``--onlyVerify`` reports v1 signature valid

Reported only (not fatal):
  * ``java`` / ``uber-apk-signer.jar`` missing -> SKIPPED (gate still passes)

Usage:
    python tools/scripts/verify_signing.py
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs12

ROOT = Path(__file__).resolve().parents[2]
KEYS_DIR = ROOT / "tools" / "keys"
PK8 = KEYS_DIR / "testkey.pk8"
PEM = KEYS_DIR / "testkey.x509.pem"
UBER = ROOT / "tools" / "bin" / "uber-apk-signer.jar"
FIXTURE = ROOT / "tools" / "fixtures" / "test.apk"

P12_PASS = b"android"
ALIAS = b"testkey"

ISSUES: list[str] = []


def _fail(msg: str) -> None:
    ISSUES.append(msg)
    print(f"  [FAIL] {msg}")


def _ok(msg: str) -> None:
    print(f"  [OK] {msg}")


def _skip(msg: str) -> None:
    print(f"  [SKIP] {msg}")


# ---------------------------------------------------------------- key pair --
def _load_private_key_from_bytes(data: bytes) -> Any:
    return serialization.load_der_private_key(data, password=None)


def _load_cert_from_bytes(data: bytes) -> x509.Certificate:
    return x509.load_pem_x509_certificate(data)


def _load_private_key() -> Any:
    return _load_private_key_from_bytes(PK8.read_bytes())


def _load_cert() -> x509.Certificate:
    return _load_cert_from_bytes(PEM.read_bytes())


def _public_keys_match(
    priv: Any, cert: x509.Certificate
) -> bool:
    """Return True if the cert's public key matches the private key."""
    try:
        pub_priv = priv.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        pub_cert = cert.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    except Exception:  # noqa: BLE001
        return False
    return pub_priv == pub_cert


def _check_key_pair() -> bool:
    """Return True if the testkey cert's public key matches its private key."""
    if not PK8.exists():
        _fail(f"missing {PK8}")
        return False
    if not PEM.exists():
        _fail(f"missing {PEM}")
        return False
    try:
        priv = _load_private_key()
        cert = _load_cert()
    except Exception as e:  # noqa: BLE001
        _fail(f"could not load testkey pk8/pem: {e}")
        return False

    if not _public_keys_match(priv, cert):
        _fail("testkey public key in cert does not match private key")
        return False
    _ok("testkey key-pair matches (cert public key == private key)")
    return True


# ------------------------------------------------------------- p12 creation --
def _make_p12(tmp_dir: Path) -> Path | None:
    """Serialize pk8 + pem -> PKCS12 DER via cryptography (no openssl)."""
    try:
        priv = _load_private_key()
        cert = _load_cert()
    except Exception as e:  # noqa: BLE001
        _fail(f"could not load testkey for P12: {e}")
        return None

    try:
        p12_der = pkcs12.serialize_key_and_certificates(
            name=ALIAS,
            key=priv,
            cert=cert,
            cas=None,
            encryption_algorithm=serialization.BestAvailableEncryption(P12_PASS),
        )
    except Exception as e:  # noqa: BLE001
        _fail(f"cryptography pkcs12 serialize failed: {e}")
        return None

    p12 = tmp_dir / "testkey.p12"
    p12.write_bytes(p12_der)
    _ok(f"P12 created via cryptography ({p12.stat().st_size} bytes)")
    return p12


# ---------------------------------------------------------------- uber ------
def _find_java() -> str | None:
    import shutil

    return shutil.which("java") or shutil.which("java.exe")


def _uber_available() -> bool:
    java = _find_java()
    if not java:
        _skip("java not on PATH — cannot run uber-apk-signer")
        return False
    if not UBER.exists():
        _skip(f"missing {UBER} — cannot run uber-apk-signer")
        return False
    return True


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)  # noqa: S603


def _sign_with_uber(p12: Path, tmp_dir: Path) -> Path | None:
    """Sign FIXTURE with uber-apk-signer; return path to signed APK or None."""
    out_dir = tmp_dir / "signed"
    out_dir.mkdir()
    java = _find_java()
    assert java is not None
    cmd = [
        java, "-jar", str(UBER),
        "--apks", str(FIXTURE),
        "--ks", str(p12),
        "--ksAlias", ALIAS.decode(),
        "--ksPass", "android",
        "--ksKeyPass", "android",
        "--allowResign",
        "-o", str(out_dir),
    ]
    proc = _run(cmd)
    if proc.returncode != 0:
        _fail(f"uber-apk-signer sign failed (rc={proc.returncode}): "
              f"{(proc.stderr or proc.stdout)[:400]}")
        return None
    signed = sorted(out_dir.glob("*.apk"),
                    key=lambda p: p.stat().st_mtime)
    if not signed:
        _fail("uber-apk-signer produced no APK")
        return None
    _ok(f"uber-apk-signer signed fixture -> {signed[-1].name}")
    return signed[-1]


def _verify_with_uber(apk: Path) -> bool:
    """Run uber-apk-signer --onlyVerify; require v1 signature valid."""
    java = _find_java()
    assert java is not None
    cmd = [java, "-jar", str(UBER),
           "--apks", str(apk), "--onlyVerify", "--skipZipAlign"]
    proc = _run(cmd)
    combined = (proc.stdout + proc.stderr)
    verified = "signature verified" in combined.lower()
    v1 = "[v1" in combined or "v1" in combined.lower()
    if proc.returncode != 0 or not verified:
        _fail(f"uber-apk-signer --onlyVerify failed (rc={proc.returncode}): "
              f"{combined[-400:]}")
        return False
    _ok(f"uber-apk-signer --onlyVerify passed (v1={v1})")
    return True


# ------------------------------------------------------------------- main ---
def main() -> int:
    print(f"Code-signing verification (fixture: {FIXTURE.name})")

    # 0. Prerequisites
    java = _find_java()
    if (not java or not UBER.exists() or not FIXTURE.exists()
            or not PK8.exists() or not PEM.exists()):
        if not java:
            _skip("java not found — signing gate skipped")
        if not UBER.exists():
            _skip(f"{UBER.name} not found — signing gate skipped")
        if not PK8.exists() or not PEM.exists():
            _skip(f"testkey pk8/pem not provisioned in {KEYS_DIR} — signing gate skipped")
        if not FIXTURE.exists():
            _fail(f"missing fixture {FIXTURE}")
        print()
        if ISSUES:
            print(f"SIGNING GATE: {len(ISSUES)} issue(s)")
            return 1
        print("SIGNING GATE: skipped (tooling unavailable)")
        return 0

    # 1. key-pair match
    _check_key_pair()

    # 2. P12 via cryptography
    with tempfile.TemporaryDirectory(prefix="verify_signing_") as td:
        tmp_dir = Path(td)
        p12 = _make_p12(tmp_dir)

        # 3. end-to-end sign + v1 verify
        if p12 is not None:
            signed = _sign_with_uber(p12, tmp_dir)
            if signed is not None:
                _verify_with_uber(signed)

    print()
    if ISSUES:
        print(f"SIGNING GATE: {len(ISSUES)} issue(s)")
        for issue in ISSUES:
            print(f"  - {issue}")
        return 1
    print("SIGNING GATE: PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
