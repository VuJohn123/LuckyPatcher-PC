"""Test unpacker/frida_backend.py — fake session, no hardware."""
from __future__ import annotations

import struct

from unpacker.base import FridaSession, is_valid_dex
from unpacker.frida_backend import FridaUnpacker


def make_dex(marker: bytes = b"ABCD") -> bytes:
    header = bytearray(0x70)
    header[0:8] = b"dex\n035\x00"
    body = marker
    struct.pack_into("<I", header, 0x20, 0x70 + len(body))
    struct.pack_into("<I", header, 0x24, 0x70)
    struct.pack_into("<I", header, 0x28, 0x12345678)
    return bytes(header) + body


class FakeSession:
    """Fake FridaSession yielding synthetic dex buffers."""

    def __init__(self, buffers, fail_open=False):
        self.buffers = buffers
        self.fail_open = fail_open
        self.opened = None
        self.closed = False

    def open(self, package, launch):
        if self.fail_open:
            raise RuntimeError("no device")
        self.opened = (package, launch)

    def collect(self, timeout_sec):
        return list(self.buffers)

    def close(self):
        self.closed = True


def make_backend(buffers, **kw):
    fail_open = kw.pop("fail_open", False)
    session = FakeSession(buffers, fail_open=fail_open)
    backend = FridaUnpacker(session_factory=lambda: session, **kw)
    return backend, session


class TestFridaUnpacker:
    def test_dump_valid(self):
        backend, session = make_backend([make_dex(b"ONE"), make_dex(b"TWO")])
        dumps = backend.dump("com.example")
        assert session.opened == ("com.example", "spawn")
        assert session.closed
        assert len(dumps) == 2
        assert all(is_valid_dex(d.data) for d in dumps)

    def test_dump_empty(self):
        backend, _ = make_backend([])
        assert backend.dump("com.example") == []

    def test_dump_filters_garbage(self):
        backend, _ = make_backend([b"garbage", make_dex(b"OK")])
        dumps = backend.dump("com.example")
        assert len(dumps) == 1

    def test_open_failure_propagates(self):
        backend, session = make_backend([make_dex()], fail_open=True)
        try:
            backend.dump("com.example")
            raise AssertionError("expected RuntimeError")
        except RuntimeError:
            pass
        # session still closed via finally
        assert session.closed

    def test_available_no_frida(self, monkeypatch):
        import builtins
        real_import = builtins.__import__

        def fake_import(name, *a, **k):
            if name == "frida":
                raise ImportError("no frida")
            return real_import(name, *a, **k)

        monkeypatch.setattr(builtins, "__import__", fake_import)
        backend = FridaUnpacker()
        ok, reason = backend.available()
        assert ok is False
        assert "frida" in reason.lower()

    def test_attach_requires_package(self):
        backend = FridaUnpacker(launch="attach")
        session = FakeSession([make_dex()])
        backend._session_factory = lambda: session
        # FakeSession doesn't enforce; real one does. Just ensure plumbing.
        dumps = backend.dump(None)
        assert session.opened == (None, "attach")
        assert len(dumps) == 1


class TestFridaSessionProtocol:
    def test_fake_satisfies_protocol(self):
        assert isinstance(FakeSession([]), FridaSession)
