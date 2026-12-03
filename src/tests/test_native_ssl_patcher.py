"""Test NativeSSLUnpinPatcher — research stub is a safe no-op."""
import os
import tempfile

from patcher.native_ssl_patcher import NativeSSLUnpinPatcher


def test_stub_returns_zero():
    with tempfile.TemporaryDirectory() as tmp:
        p = NativeSSLUnpinPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() == 0


def test_finds_native_libs_but_does_not_edit():
    with tempfile.TemporaryDirectory() as tmp:
        lib = os.path.join(tmp, "lib", "arm64-v8a")
        os.makedirs(lib)
        so = os.path.join(lib, "libssl.so")
        with open(so, "wb") as f:
            f.write(b"\x7fELF original")
        p = NativeSSLUnpinPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() == 0
        with open(so, "rb") as f:
            assert f.read() == b"\x7fELF original"
