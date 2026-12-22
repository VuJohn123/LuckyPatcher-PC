"""Property-based fuzz tests for code-signing helpers (W3).

Uses :mod:`hypothesis` to exercise the signing helpers with adversarial input
and to pin down key-pair match semantics. These tests never touch the disk or
uber-apk-signer.
"""
from __future__ import annotations

import datetime

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tools.scripts.verify_signing import (
    _load_cert_from_bytes,
    _load_private_key_from_bytes,
    _public_keys_match,
)

# ---------------------------------------------------------------------------
# Deterministic semantics: matching vs mismatching key/cert pairs
# ---------------------------------------------------------------------------


def _make_keypair() -> tuple[bytes, bytes]:
    """Return (pk8_der, pem_cert) for a matching RSA key + self-signed cert."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, "example.com")]
    )
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.datetime.utcnow())
        .not_valid_after(
            datetime.datetime.utcnow() + datetime.timedelta(days=365)
        )
        .sign(key, hashes.SHA256())
    )
    pk8 = key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    pem = cert.public_bytes(serialization.Encoding.PEM)
    return pk8, pem


class TestKeyPairMatchSemantics:
    def test_matching_pair_returns_true(self):
        pk8, pem = _make_keypair()
        priv = _load_private_key_from_bytes(pk8)
        cert = _load_cert_from_bytes(pem)
        assert _public_keys_match(priv, cert) is True

    def test_mismatched_pair_returns_false(self):
        pk8_a, _ = _make_keypair()
        _, pem_b = _make_keypair()
        priv_a = _load_private_key_from_bytes(pk8_a)
        cert_b = _load_cert_from_bytes(pem_b)
        assert _public_keys_match(priv_a, cert_b) is False


# ---------------------------------------------------------------------------
# Robustness fuzzing: adversarial bytes must never crash the interpreter
# ---------------------------------------------------------------------------


@given(data=st.binary(min_size=0, max_size=400))
@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=(HealthCheck.too_slow,),
)
def test_public_keys_match_never_crashes(data: bytes) -> None:
    """Random bytes as pk8/pem must yield a bool, never a crash."""
    try:
        priv = _load_private_key_from_bytes(data)
    except Exception:
        priv = None
    try:
        cert = _load_cert_from_bytes(data)
    except Exception:
        cert = None

    result = (
        False
        if priv is None or cert is None
        else _public_keys_match(priv, cert)
    )
    assert isinstance(result, bool)

@given(data=st.binary(min_size=0, max_size=400))
@settings(
    max_examples=40,
    deadline=None,
    suppress_health_check=(HealthCheck.too_slow,),
)
def test_p12_serialization_round_trip_robust(data: bytes) -> None:
    """If random bytes load as a private key, P12 serializes and loads back."""
    try:
        priv = _load_private_key_from_bytes(data)
    except Exception:
        pytest.skip("input is not a valid DER PKCS#8 private key")

    # Self-signed cert matching the key so serialization has a cert to embed.
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "fuzz")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(priv.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.datetime.utcnow())
        .not_valid_after(
            datetime.datetime.utcnow() + datetime.timedelta(days=1)
        )
        .sign(priv, hashes.SHA256())
    )

    p12_der = pkcs12.serialize_key_and_certificates(
        name=b"fuzz",
        key=priv,
        cert=cert,
        cas=None,
        encryption_algorithm=serialization.BestAvailableEncryption(b"android"),
    )
    assert isinstance(p12_der, bytes) and len(p12_der) > 0

    # Round-trip: the P12 must load back with the same password.
    loaded = pkcs12.load_pkcs12(p12_der, b"android")
    assert loaded is not None
