"""
ADB device-connect helpers — power the "Don't know how to connect?" wizard.

The installed-apps tab used to be a blank list on a fresh machine with no device
and no hint about *why* it was empty or *how* to fix it. These helpers back a
small connect wizard:

  * ``connect(ip_port)``       — ``adb connect host:port`` for wireless devices.
  * ``scan_common_ports(host)`` — fast TCP probe of the ports emulators / wireless
    debugging commonly listen on, so the user does not have to guess.
  * ``device_status()``        — a checklist of connection steps (USB debugging,
    authorized, visible to ``adb devices``) the UI ticks off with a green mark.

Everything degrades honestly: no adb, no device, or a closed port returns a
structured "not ready" result instead of raising.
"""
from __future__ import annotations

import logging
import re
import shutil
import socket
import subprocess

logger = logging.getLogger(__name__)

# Ports commonly used by emulators and wireless ADB. 5555 is the canonical
# `adb connect` port; 5556-5558 are the next emulator instances; 5037 is the
# adb server itself (not a device, but probed so we can tell the user adb is up).
COMMON_ADB_PORTS: tuple[int, ...] = (5555, 5556, 5557, 5558, 5037)

_IP_PORT_RE = re.compile(r"^\s*([a-zA-Z0-9\.\-]+):(\d{1,5})\s*$")


def adb_available() -> bool:
    return shutil.which("adb") is not None


def parse_ip_port(text: str) -> tuple[str, int] | None:
    """Parse ``host:port`` → ``(host, port)`` or ``None`` if malformed."""
    m = _IP_PORT_RE.match(text or "")
    if not m:
        return None
    host, port = m.group(1), int(m.group(2))
    if not (0 < port < 65536):
        return None
    return host, port


def connect(ip_port: str, timeout: int = 12) -> tuple[bool, str]:
    """Run ``adb connect host:port``. Return ``(success, message)``.

    Never raises. ``success`` is True only when adb reports the device as
    ``connected`` (not ``cannot connect`` / ``failed``).
    """
    if not adb_available():
        return False, "adb not in PATH"
    parsed = parse_ip_port(ip_port)
    if not parsed:
        return False, f"invalid address: {ip_port!r} (expected host:port)"
    host, port = parsed
    try:
        proc = subprocess.run(
            ["adb", "connect", f"{host}:{port}"],
            capture_output=True, text=True, timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)
    out = ((proc.stdout or "") + (proc.stderr or "")).strip()
    ok = proc.returncode == 0 and "connected to" in out.lower()
    return ok, out or ("connected" if ok else "failed")


def _probe(host: str, port: int, timeout: float) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def scan_common_ports(
    host: str = "127.0.0.1",
    ports: tuple[int, ...] = COMMON_ADB_PORTS,
    timeout: float = 0.35,
) -> list[int]:
    """Return the subset of ``ports`` on ``host`` that accept a TCP connection."""
    return [p for p in ports if _probe(host, p, timeout)]


def device_status() -> dict[str, object]:
    """Checklist backing the wizard's green-tick list.

    Returns a dict with booleans the UI renders as ticks:
      * ``adb_available``     — adb is installed / on PATH.
      * ``device_connected``  — at least one device is authorized & visible.
      * ``devices``           — the list of connected device serials.
    """
    available = adb_available()
    devices: list[str] = []
    if available:
        try:
            proc = subprocess.run(
                ["adb", "devices"], capture_output=True, text=True, timeout=10,
            )
            devices = [
                ln.split()[0]
                for ln in proc.stdout.strip().splitlines()[1:]
                if ln.strip() and "\tdevice" in ln
            ]
        except (OSError, subprocess.SubprocessError):
            devices = []
    return {
        "adb_available": available,
        "device_connected": bool(devices),
        "devices": devices,
    }


__all__ = [
    "COMMON_ADB_PORTS",
    "adb_available",
    "parse_ip_port",
    "connect",
    "scan_common_ports",
    "device_status",
]
