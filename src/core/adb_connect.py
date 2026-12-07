"""
ADB device-connect helpers — power the "Don't know how to connect?" wizard.

The installed-apps tab used to be a blank list on a fresh machine with no device
and no hint about *why* it was empty or *how* to fix it. These helpers back a
small connect wizard:

  * ``connect(ip_port)``        — ``adb connect host:port`` for wireless devices.
  * ``scan_common_ports(host)`` — fast TCP probe of the ports emulators / wireless
    debugging commonly listen on, so the user does not have to guess.
  * ``scan_subnet(...)``        — *optimized* concurrent scan of the whole local
    subnet (default /24) for open ADB ports, returning ``host:port`` strings.
  * ``parse_connect_command()`` / ``run_special()`` — run a cloud-provider connect
    command (e.g. an Appetize.io SSH tunnel) and then ``adb connect`` the target.
  * ``device_status()``         — a checklist of connection steps (USB debugging,
    authorized, visible to ``adb devices``) the UI ticks off with a green mark.

Everything degrades honestly: no adb, no device, or a closed port returns a
structured "not ready" result instead of raising.

NOTE ON SCOPE: the cloud path runs a *user-supplied* shell command (an SSH
tunnel, etc.) exactly as pasted — it is a local desktop convenience, equivalent
to typing the command into a terminal. We never fabricate credentials or bypass
any provider auth; the user must already have a valid session/command.
"""
from __future__ import annotations

import ipaddress
import logging
import re
import shutil
import socket
import subprocess
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# The adb *server* listens on 5037. It is NOT a device — we probe it only to tell
# the user adb is running, and never suggest connecting to it.
ADB_SERVER_PORT = 5037

# Ports commonly used by emulators and wireless ADB. 5555 is the canonical
# `adb connect` port; 5556-5558 are the next emulator instances; the rest cover
# Genymotion (62001/62025/62026), Appetize-style tunnels (6000/6001) and a few
# vendor defaults. 5037 is intentionally excluded (server, not a device).
COMMON_ADB_PORTS: tuple[int, ...] = (
    5555, 5556, 5557, 5558, 5565, 5575, 5585, 5601, 6000, 6001, 62001, 62025,
    62026,
)

_IP_PORT_RE = re.compile(r"^\s*([a-zA-Z0-9\.\-]+):(\d{1,5})\s*$")
_ADB_CONNECT_RE = re.compile(
    r"adb\s+connect\s+([a-zA-Z0-9\.\-]+:\d{1,5})", re.IGNORECASE
)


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


def adb_running() -> bool:
    """True if the local adb server (port 5037) is accepting connections."""
    return _probe("127.0.0.1", ADB_SERVER_PORT, 0.3)


def scan_common_ports(
    host: str = "127.0.0.1",
    ports: tuple[int, ...] = COMMON_ADB_PORTS,
    timeout: float = 0.35,
) -> list[int]:
    """Return the subset of ``ports`` on ``host`` that accept a TCP connection.

    ``ADB_SERVER_PORT`` (5037) is never returned — it is the adb server, not a
    device, so suggesting ``adb connect 127.0.0.1:5037`` would be wrong.
    """
    return [p for p in ports if p != ADB_SERVER_PORT and _probe(host, p, timeout)]


def local_ipv4_addresses() -> list[str]:
    """Best-effort list of this machine's non-loopback IPv4 addresses.

    Uses the UDP-connect routing trick (no packets are sent) plus a hostname
    lookup, so it works offline and never touches the network.
    """
    ips: set[str] = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))  # picks the outbound interface; no traffic
            ips.add(s.getsockname()[0])
        finally:
            s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    ips.discard("127.0.0.1")
    return sorted(ips)


def subnet_hosts(ip: str, prefix: int = 24) -> list[str]:
    """Return the usable host addresses of ``ip``'s subnet (default /24)."""
    try:
        net = ipaddress.ip_network(f"{ip}/{prefix}", strict=False)
    except ValueError:
        return []
    return [str(h) for h in net.hosts()]


def scan_subnet(
    ports: tuple[int, ...] = COMMON_ADB_PORTS,
    prefix: int = 24,
    timeout: float = 0.12,
    max_workers: int = 128,
    cancel_event=None,
) -> list[str]:
    """Optimized concurrent scan of the local subnet for open ADB ports.

    Scans every host in each local ``/prefix`` subnet across ``ports`` using a
    bounded thread pool, and returns a sorted list of ``host:port`` strings that
    accepted a TCP connection. The adb server port (5037) is excluded so the
    result only contains *connectable* device endpoints.

    ``cancel_event`` (optional ``threading.Event``) lets the caller abort early —
    the pool is torn down without waiting for the remaining probes.
    """
    targets: list[tuple[str, int]] = []
    seen: set[str] = set()
    for ip in local_ipv4_addresses():
        for host in subnet_hosts(ip, prefix):
            if host in seen:
                continue
            seen.add(host)
            for p in ports:
                if p != ADB_SERVER_PORT:
                    targets.append((host, p))
    if not targets:
        return []

    found: list[str] = []
    ex = ThreadPoolExecutor(max_workers=max_workers)
    try:
        # Submit probes in small batches instead of all at once. That way a
        # cancel stops promptly: we stop submitting new probes as soon as the
        # event is set and only the (bounded) in-flight batch needs to drain.
        batch = 64
        idx = 0
        futures: dict = {}
        while idx < len(targets) or futures:
            while len(futures) < min(batch, max_workers) and idx < len(targets):
                if cancel_event is not None and cancel_event.is_set():
                    break
                target = targets[idx]
                idx += 1
                futures[ex.submit(_probe, target[0], target[1], timeout)] = target
            if cancel_event is not None and cancel_event.is_set():
                break
            if not futures:
                break
            done, _ = wait(futures.keys(), return_when=FIRST_COMPLETED)
            for fut in done:
                target = futures.pop(fut, None)
                if target is None:
                    continue
                try:
                    if fut.result():
                        found.append(f"{target[0]}:{target[1]}")
                except OSError:
                    pass
            if cancel_event is not None and cancel_event.is_set():
                break
    finally:
        ex.shutdown(wait=False, cancel_futures=True)
    return sorted(found)


# --------------------------------------------------------------------------- #
# Cloud / special connections (Appetize.io, Genymotion Cloud, Corellium, ...)
# --------------------------------------------------------------------------- #
@dataclass
class SpecialConnection:
    """A parsed provider connect command.

    ``command`` is the setup step (e.g. an ``ssh -L`` tunnel) to run first, and
    ``target`` is the ``host:port`` to hand to ``adb connect`` afterwards (may be
    empty if the command already ends with its own ``adb connect``).
    """

    kind: str
    command: str
    target: str


@dataclass(frozen=True)
class ConnectionTemplate:
    """A ready-to-edit provider command plus an i18n hint key.

    ``hint_key`` resolves (via ``t()``) to a short "where to get this" line
    shown under the picker in the dialog.
    """

    command: str
    hint_key: str


# Ready-to-edit templates keyed by a stable id (the UI shows brand names; only
# "custom" needs a translated label). Commands are verified against each
# provider's own docs (see KNOW.md references).
CONNECTION_TEMPLATES: dict[str, ConnectionTemplate] = {
    "appetize": ConnectionTemplate(
        "ssh -fN -o StrictHostKeyChecking=no -oHostKeyAlgorithms=+ssh-rsa "
        "-p 2200 <user>@<device>.appetize.io -L6000:localhost:5601 "
        "&& adb connect localhost:6000",
        "device_connect.hint_appetize",
    ),
    "genymotion": ConnectionTemplate(
        "adb connect <public-ip>:5555",
        "device_connect.hint_genymotion",
    ),
    "corellium": ConnectionTemplate(
        "adb connect localhost:5001",
        "device_connect.hint_corellium",
    ),
    "browserstack": ConnectionTemplate(
        "adb connect localhost:<adb-port>",
        "device_connect.hint_browserstack",
    ),
    "saucelabs": ConnectionTemplate(
        "access-api-connect <session-id> && adb connect localhost:7001",
        "device_connect.hint_saucelabs",
    ),
    "awsdevicefarm": ConnectionTemplate(
        "devicefarm-connect bridge start && "
        "devicefarm-connect device add --session-arn <session-arn> && adb devices",
        "device_connect.hint_aws",
    ),
    "samsung": ConnectionTemplate(
        "adb connect localhost:<port>",
        "device_connect.hint_samsung",
    ),
    "custom": ConnectionTemplate("", "device_connect.hint_custom"),
}


def classify_special(text: str) -> str:
    low = (text or "").lower()
    if "appetize" in low:
        return "appetize"
    if "genymotion" in low:
        return "genymotion"
    if "corellium" in low:
        return "corellium"
    if "browserstack" in low:
        return "browserstack"
    if "saucelabs" in low:
        return "saucelabs"
    return "custom"


def parse_connect_command(text: str) -> SpecialConnection | None:
    """Parse a pasted provider command into a :class:`SpecialConnection`.

    Extracts the trailing ``adb connect host:port`` (if any) as ``target`` and
    treats everything before it (up to ``&&`` / ``;``) as the setup ``command``.
    Returns ``None`` for empty / non-command input.
    """
    text = (text or "").strip()
    if not text:
        return None
    m = _ADB_CONNECT_RE.search(text)
    target = m.group(1) if m else ""
    head = text[: m.start()] if m else text
    command = re.split(r"&&|;", head, maxsplit=1)[0].strip()
    if not command and not target:
        return None
    return SpecialConnection(kind=classify_special(text), command=command, target=target)


def run_special(conn: SpecialConnection, timeout: int = 60) -> tuple[bool, str]:
    """Run the setup command (if any) then ``adb connect`` the target.

    Never raises. Returns ``(success, message)`` where ``message`` includes any
    setup-command output for transparency.
    """
    if not adb_available():
        return False, "adb not in PATH"

    setup_out = ""
    if conn.command:
        try:
            proc = subprocess.run(
                conn.command, shell=True, capture_output=True, text=True,
                timeout=timeout,
            )
        except (OSError, subprocess.SubprocessError) as e:
            return False, str(e)
        setup_out = ((proc.stdout or "") + (proc.stderr or "")).strip()
        if proc.returncode != 0:
            return False, setup_out or f"setup command failed (exit {proc.returncode})"

    if not conn.target:
        msg = "Setup done. Run `adb devices` to confirm."
        return True, (setup_out + "\n" + msg) if setup_out else msg

    ok, msg = connect(conn.target)
    return ok, (setup_out + "\n" + msg) if setup_out else msg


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
    "ADB_SERVER_PORT",
    "COMMON_ADB_PORTS",
    "CONNECTION_TEMPLATES",
    "SpecialConnection",
    "adb_available",
    "adb_running",
    "parse_ip_port",
    "connect",
    "scan_common_ports",
    "local_ipv4_addresses",
    "subnet_hosts",
    "scan_subnet",
    "classify_special",
    "parse_connect_command",
    "run_special",
    "device_status",
]
