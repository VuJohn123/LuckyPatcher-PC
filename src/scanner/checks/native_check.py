"""
Native library (.so) triage — the scanner's biggest blind spot closed.

The rest of the scanner only ever matched `.so` *filenames* against packer
lists. This check actually opens each `lib/<abi>/*.so`, parses the ELF header
(class, machine, endianness) and scans the dynamic-string / raw byte region for
native indicators:

  - native root detection  (su, magisk, rootbeer, /system/xbin/su, ...)
  - native packers / VMs   (pairip, libjiagu, libshell, dexprotector, ...)
  - native DRM / license    (widevine, playready, license, verify)
  - JNI bridge symbols      (JNI_OnLoad, RegisterNatives)

Pure stdlib (struct + re) — no capstone/objdump dependency. It does NOT
disassemble code; it triages and surfaces evidence so the UI/patcher can react.
"""
from __future__ import annotations

import re
import struct
import zipfile

# ---- ELF machine → arch name (EM_* values) ----
_ELF_MACHINES = {
    0x28: "arm",        # ARM
    0xB7: "aarch64",    # AArch64
    0x03: "x86",        # i386
    0x3E: "x86_64",     # AMD64
    0x08: "mips",       # MIPS
}

# ---- Native string markers (case-insensitive substrings) ----
_ROOT_MARKERS = (
    "magisk", "rootbeer", "supersu", "busybox",
    "/system/bin/su", "/system/xbin/su", "/sbin/su",
    "test-keys", "daemonsu",
)
_PACKER_MARKERS = (
    "pairip", "libjiagu", "libshell", "libprotect", "dexprotector",
    "libmobisec", "libtup", "libnsecu", "libkwscmm", "libapktoolplus",
    "libsecexe", "libsecmain.so", "libDexHelper", "libbaiduprotect",
    "libnesec", "libtprt", "libtersafe", "libapssec",
)
_DRM_MARKERS = (
    "widevine", "playready", "libdrm", "license", "verifylicense",
    "android.hardware.drm",
)
_JNI_MARKERS = ("jni_onload", "registernatives", "jnienv")

# Printable ASCII run: 4+ bytes (symbols/strings are >=4 chars meaningfully).
_STR_RE = re.compile(rb"[\x20-\x7e]{4,}")


def _parse_elf(data: bytes) -> dict | None:
    """Parse ELF header. Return {cls, machine, arch, endian} or None."""
    if len(data) < 20 or data[:4] != b"\x7fELF":
        return None
    ei_class = data[4]  # 1=32-bit, 2=64-bit
    ei_data = data[5]   # 1=little, 2=big
    endian = "<" if ei_data == 1 else ">"
    cls = "64-bit" if ei_class == 2 else "32-bit"
    # e_machine is at offset 18 (2 bytes) for both ELF32/ELF64.
    try:
        (machine,) = struct.unpack_from(endian + "H", data, 18)
    except struct.error:
        return None
    return {
        "class": cls,
        "machine": machine,
        "arch": _ELF_MACHINES.get(machine, f"0x{machine:x}"),
        "endian": "LE" if ei_data == 1 else "BE",
    }


def _scan_strings(data: bytes) -> set[str]:
    """Extract printable ASCII runs, lower-cased, for marker matching."""
    return {m.group().decode("ascii", "ignore").lower() for m in _STR_RE.finditer(data)}


def _match_markers(strings: set[str], markers: tuple[str, ...]) -> list[str]:
    hits: list[str] = []
    for s in strings:
        for mk in markers:
            if mk in s and mk not in hits:
                hits.append(mk)
    return hits


def check_native(
    apk_path: str,
    findings: list[dict],
    available_patches: list[str],
    *,
    max_libs: int = 40,
) -> dict | None:
    """Scan native libs in the APK and append a finding if evidence exists.

    Returns a summary dict (or None if no native libs / nothing found).
    """
    libs: list[tuple[str, bytes]] = []
    try:
        with zipfile.ZipFile(apk_path, "r") as z:
            for name in z.namelist():
                if not name.endswith(".so"):
                    continue
                if not (name.startswith("lib/") or "/lib/" in name):
                    continue
                try:
                    libs.append((name, z.read(name)))
                except Exception:
                    continue
                if len(libs) >= max_libs:
                    break
    except Exception:
        return None

    if not libs:
        return None

    arches: set[str] = set()
    root_hits: set[str] = set()
    packer_hits: set[str] = set()
    drm_hits: set[str] = set()
    jni_hits: set[str] = set()
    native_lib_names: set[str] = set()

    for name, data in libs:
        native_lib_names.add(name.rsplit("/", 1)[-1])
        elf = _parse_elf(data)
        if elf:
            arches.add(elf["arch"])
        strings = _scan_strings(data)
        root_hits.update(_match_markers(strings, _ROOT_MARKERS))
        packer_hits.update(_match_markers(strings, _PACKER_MARKERS))
        drm_hits.update(_match_markers(strings, _DRM_MARKERS))
        jni_hits.update(_match_markers(strings, _JNI_MARKERS))

    summary = {
        "lib_count": len(libs),
        "arches": sorted(arches),
        "root": sorted(root_hits),
        "packer": sorted(packer_hits),
        "drm": sorted(drm_hits),
        "jni": sorted(jni_hits),
        "libs": sorted(native_lib_names),
    }

    # Native root detection → red finding (app-level risk).
    if root_hits:
        findings.append({
            "type": "native_root",
            "color": "red",
            "title": "Native Root Detection",
            "description": (
                "Native libraries contain root-detection markers: "
                + ", ".join(sorted(root_hits))
            ),
            "details": sorted(root_hits),
            "action": None,
        })

    # Native DRM / license enforcement.
    if drm_hits:
        findings.append({
            "type": "native_drm",
            "color": "orange",
            "title": "Native DRM / License",
            "description": (
                "Native DRM/license markers present: "
                + ", ".join(sorted(drm_hits))
                + " — license bypass may not apply to native checks."
            ),
            "details": sorted(drm_hits),
            "action": None,
        })

    # Native packer/VM shell detected inside .so (complements dex packer check).
    if packer_hits:
        findings.append({
            "type": "native_packer",
            "color": "red",
            "title": "Native Packer / VM",
            "description": (
                "Native packer/VM markers in libraries: "
                + ", ".join(sorted(packer_hits))
            ),
            "details": sorted(packer_hits),
            "action": None,
        })

    return summary
