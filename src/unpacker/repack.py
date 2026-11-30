"""
Repack — rebuild an APK with recovered plaintext dex files.

Given the original (packed) APK and a list of recovered :class:`DexDump`
objects, produce a new APK that replaces ``classes.dex`` .. ``classesN.dex``
with the decrypted bytecode. The repacked APK re-enters the normal pipeline
(decompile → patch → recompile → sign) and every existing patcher works on
real, readable smali.

This module is pure Python (zipfile only) and fully testable with no device.

Strategy:
  * Drop every existing ``classes*.dex`` from the original archive.
  * Write the recovered dexes back as ``classes.dex``, ``classes2.dex``, ...
    in the order they were collected.
  * Copy every other entry verbatim (preserving compression type), skipping
    the old META-INF signature files (they no longer match the new dex and
    the APK is re-signed downstream anyway).
"""
from __future__ import annotations

import contextlib
import logging
import os
import zipfile

from unpacker.base import DexDump, is_valid_dex

logger = logging.getLogger(__name__)

# Matches classes.dex, classes2.dex, classes3.dex, ...
_DEX_NAME = "classes"
_DEX_NAME_SUFFIX = ".dex"


def _is_dex_entry(name: str) -> bool:
    if not name.endswith(_DEX_NAME_SUFFIX):
        return False
    stem = name[: -len(_DEX_NAME_SUFFIX)]
    if stem == _DEX_NAME:
        return True
    return stem.startswith(_DEX_NAME) and stem[len(_DEX_NAME):].isdigit()


def _is_signature_entry(name: str) -> bool:
    upper = name.upper()
    if not upper.startswith("META-INF/"):
        return False
    return upper.endswith((".RSA", ".DSA", ".EC", ".SF", ".MF"))


def _dex_output_name(index: int) -> str:
    # index 0 -> classes.dex, 1 -> classes2.dex, ...
    return "classes.dex" if index == 0 else f"classes{index + 1}.dex"


def repack_apk(
    original_apk: str,
    dumps: list[DexDump],
    output_apk: str,
    *,
    log_callback=print,
) -> str:
    """Write ``output_apk`` = original APK with dex replaced by ``dumps``.

    Returns the output path. Raises ``ValueError`` when there is no valid
    dex to write (so the caller can degrade honestly instead of shipping a
    broken APK).
    """
    valid = [d for d in dumps if is_valid_dex(d.data)]
    if not valid:
        raise ValueError("repack: no valid dex dumps to write")

    if not os.path.exists(original_apk):
        raise FileNotFoundError(f"repack: original APK not found: {original_apk}")

    out_dir = os.path.dirname(os.path.abspath(output_apk))
    os.makedirs(out_dir, exist_ok=True)

    tmp_out = output_apk + ".tmp"
    kept = 0
    dropped_dex = 0
    dropped_sig = 0

    try:
        with zipfile.ZipFile(original_apk, "r") as zin, \
                zipfile.ZipFile(tmp_out, "w") as zout:
            for item in zin.infolist():
                name = item.filename
                if _is_dex_entry(name):
                    dropped_dex += 1
                    continue
                if _is_signature_entry(name):
                    dropped_sig += 1
                    continue
                data = zin.read(name)
                # Preserve the original compression type per entry.
                zout.writestr(item, data)
                kept += 1

            for i, dump in enumerate(valid):
                zout.writestr(_dex_output_name(i), dump.data)

        os.replace(tmp_out, output_apk)
    except Exception:
        if os.path.exists(tmp_out):
            with contextlib.suppress(OSError):
                os.remove(tmp_out)
        raise

    log_callback(
        f"[✔] [Repack] {output_apk}: wrote {len(valid)} dex, "
        f"kept {kept} entries, dropped {dropped_dex} old dex, "
        f"{dropped_sig} signature file(s)"
    )
    return output_apk


__all__ = [
    "repack_apk",
]
