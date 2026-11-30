"""
Frida backend — real runtime dex dump via a connected device/emulator.

The backend wires the embedded agent (``frida_agent.js``) to a live process:

  * :class:`FridaDeviceSession` — the real :class:`~unpacker.base.FridaSession`
    implementation backed by the ``frida`` module. Spawns (``-f pkg``) or
    attaches by name, loads the agent, and reassembles the chunked dex
    buffers the agent streams back.
  * :class:`FridaUnpacker` — an :class:`~unpacker.base.UnpackerBackend` that
    checks availability (frida importable + a device reachable) and runs a
    dump, returning validated :class:`~unpacker.base.DexDump` objects.

The device interaction is isolated behind the ``FridaSession`` protocol so
tests can inject a fake session and exercise the collect/validate pipeline
with no hardware. ``frida`` is imported lazily; when it (or a device) is
missing the backend degrades honestly via ``available() -> (False, reason)``.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

from unpacker.base import (
    DexDump,
    FridaSession,
    UnpackerBackend,
    is_valid_dex,
)
from unpacker.dex_carve import collect_dumps

logger = logging.getLogger(__name__)

_AGENT_PATH = os.path.join(os.path.dirname(__file__), "frida_agent.js")


def _load_agent_source() -> str:
    with open(_AGENT_PATH, encoding="utf-8") as f:
        return f.read()


# ============================================================
# REAL DEVICE SESSION
# ============================================================
class FridaDeviceSession:
    """Real Frida session backed by the ``frida`` module."""

    def __init__(self, device_serial: str | None = None, log_callback=print):
        self.device_serial = device_serial
        self.log = log_callback
        self._frida: Any = None
        self._device: Any = None
        self._pid: int | None = None
        self._session: Any = None
        self._script: Any = None
        self._chunks: dict[int, bytearray] = {}
        self._order: list[int] = []
        self._lock = threading.Lock()
        self._done = threading.Event()

    # -- lifecycle --------------------------------------------------
    def open(self, package: str | None, launch: str) -> None:
        import frida  # lazy import; absent → available() reports False

        self._frida = frida
        self._device = self._resolve_device(frida)

        if launch == "attach":
            if not package:
                raise RuntimeError("attach launch requires a package name")
            self._session = self._device.attach(package)
            self.log(f"[*] [Unpack] Attached to {package}")
        else:
            if not package:
                raise RuntimeError("spawn launch requires a package name")
            self._pid = self._device.spawn([package])
            self._session = self._device.attach(self._pid)
            self.log(f"[*] [Unpack] Spawned {package} (pid {self._pid})")

        self._install_script()
        self._device.resume(self._pid) if self._pid is not None else None

    def _resolve_device(self, frida):
        if self.device_serial and self.device_serial != "auto":
            return frida.get_device(self.device_serial, timeout=5)
        # Prefer a USB device; fall back to the local/remote default.
        try:
            return frida.get_usb_device(timeout=5)
        except Exception:
            return frida.get_local_device()

    def _install_script(self) -> None:
        source = _load_agent_source()
        self._script = self._session.create_script(source)
        self._script.on("message", self._on_message)
        self._script.load()

    # -- message handling ------------------------------------------
    def _on_message(self, message, data) -> None:
        if message.get("type") != "send":
            if message.get("type") == "error":
                self.log(f"[!] [Unpack] agent error: {message.get('description')}")
            return
        payload = message.get("payload") or {}
        mtype = payload.get("type")
        if mtype == "log":
            self.log(f"[*] [Unpack:agent] {payload.get('msg')}")
        elif mtype == "dex_chunk":
            with self._lock:
                idx = payload.get("offset", 0)
                if idx not in self._chunks:
                    self._chunks[idx] = bytearray()
                    self._order.append(idx)
                if data:
                    self._chunks[idx].extend(data)
        elif mtype == "dex_done":
            self._done.set()

    # -- collection -------------------------------------------------
    def collect(self, timeout_sec: float) -> list[bytes]:
        # Give the agent time to finish scanning / dumping.
        deadline = time.monotonic() + timeout_sec
        while time.monotonic() < deadline:
            if self._done.is_set():
                break
            time.sleep(0.05)
        with self._lock:
            buffers = [bytes(self._chunks[i]) for i in self._order]
            self._chunks.clear()
            self._order.clear()
        self._done.clear()
        return buffers

    def close(self) -> None:
        for obj in (self._script, self._session):
            try:
                if obj is not None:
                    obj.unload() if obj is self._script else obj.detach()
            except Exception as e:  # pragma: no cover - defensive
                logger.debug("Frida close error: %s", e)
        self._script = None
        self._session = None


# ============================================================
# BACKEND
# ============================================================
class FridaUnpacker(UnpackerBackend):
    """Runtime dex dump backend using Frida."""

    name = "frida"

    def __init__(
        self,
        device_serial: str | None = None,
        *,
        launch: str = "spawn",
        collect_timeout: float = 30.0,
        session_factory=None,
        log_callback=print,
    ):
        self.device_serial = device_serial
        self.launch = launch
        self.collect_timeout = collect_timeout
        # Injectable seam: tests pass a fake FridaSession.
        self._session_factory = session_factory or self._default_session
        self.log = log_callback

    def _default_session(self) -> FridaSession:
        return FridaDeviceSession(self.device_serial, log_callback=self.log)

    def available(self) -> tuple[bool, str]:
        try:
            import frida  # noqa: F401
        except ImportError:
            return False, "frida module not installed (pip install frida-tools)"
        try:
            import frida as _frida

            if self.device_serial and self.device_serial != "auto":
                _frida.get_device(self.device_serial, timeout=5)
            else:
                try:
                    _frida.get_usb_device(timeout=5)
                except Exception:
                    _frida.get_local_device()
        except Exception as e:
            return False, f"no reachable frida device: {e}"
        return True, "frida available"

    def dump(self, package: str | None, *, log_callback=print) -> list[DexDump]:
        session = self._session_factory()
        try:
            session.open(package, self.launch)
            buffers = session.collect(self.collect_timeout)
        finally:
            try:
                session.close()
            except Exception as e:  # pragma: no cover - defensive
                logger.debug("session close failed: %s", e)

        if not buffers:
            return []

        dumps = collect_dumps(buffers)
        valid = [d for d in dumps if is_valid_dex(d.data)]
        log_callback(
            f"[*] [Unpack] collected {len(buffers)} buffer(s) → "
            f"{len(valid)} valid dex"
        )
        return valid


__all__ = [
    "FridaDeviceSession",
    "FridaUnpacker",
]
