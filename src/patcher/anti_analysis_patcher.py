"""
Anti-analysis bypass — root / emulator / Frida-debug detection.

A dedicated, integrity-independent superset of the root/emulator/debug checks
that ``signature_integrity_patcher`` folds in. Every detector method is forced
to return ``false`` ("nothing found"):

  - Root:     ``isRooted``, ``detectRoot``, ``checkRoot``, ``hasRoot``,
              ``detectRootManagementApps``, ``checkForBinary``,
              ``detectPotentiallyDangerousApps``, ``isTestKeysBuild``,
              ``checkForSuBinary`` ...
  - Emulator: ``isEmulator``, ``detectEmulator``, ``checkEmulator``,
              ``isGoogleEmulator`` ...
  - Frida /   ``detectFrida``, ``isHooked``, ``checkFrida``, ``isXposed``,
    debug:    ``detectXposed``, ``isDebuggable``, ``isDebug``, ``detectDebug``,
              ``checkDebug`` ...

Conservative & idempotent (see ``smali_transforms``): abstract/native and
annotated methods are skipped; a second run patches 0 files.

Honest scope: this defeats *static* Java-layer detection only. Native
detection, Play Integrity / SafetyNet hardware attestation and server-side
checks are out of scope.
"""
from __future__ import annotations

import logging

from patcher.base import BasePatcher
from patcher.smali_transforms import neutralize

logger = logging.getLogger(__name__)

# Detector method names -> forced ``false``.
_DETECTORS: tuple[str, ...] = (
    # Root
    "isRooted",
    "detectRoot",
    "checkRoot",
    "isRoot",
    "hasRoot",
    "detectRootManagementApps",
    "checkForBinary",
    "detectPotentiallyDangerousApps",
    "isTestKeysBuild",
    "checkForSuBinary",
    "isRootedDevice",
    # Emulator
    "isEmulator",
    "detectEmulator",
    "checkEmulator",
    "isGoogleEmulator",
    "isEmulated",
    # Frida / Xposed / debug
    "detectFrida",
    "isHooked",
    "checkFrida",
    "isXposed",
    "detectXposed",
    "isDebuggable",
    "isDebug",
    "detectDebug",
    "checkDebug",
)

_TARGETS: tuple[tuple[str | None, str, str], ...] = tuple(
    (None, name, "bool") for name in _DETECTORS
)


class AntiAnalysisPatcher(BasePatcher):
    """Force root / emulator / Frida-debug detectors to return false."""

    def __init__(
        self,
        decompiled_path: str,
        log_callback=print,
        file_cache=None,
        *,
        root: bool = True,
        emulator: bool = True,
        frida: bool = True,
    ):
        super().__init__(decompiled_path, log_callback, file_cache)
        self.root = root
        self.emulator = emulator
        self.frida = frida

    def patch(self) -> int:
        self._log_traced(
            "[*] [AntiAnalysis] Forcing root/emulator/debug detectors false "
            f"(root={self.root}, emulator={self.emulator}, frida={self.frida})"
        )
        targets = self._active_targets()

        def _transform(content: str, filepath: str) -> str | None:
            norm = filepath.replace("\\", "/")
            new_content, n = neutralize(content, targets, norm)
            return new_content if n else None

        return self.patch_files(
            _transform,
            prefilter_keywords=_DETECTORS,
            label="AntiAnalysis",
        )

    def _active_targets(self) -> tuple[tuple[str | None, str, str], ...]:
        root_names = set(_DETECTORS[:11])
        emu_names = set(_DETECTORS[11:15])
        frida_names = set(_DETECTORS[15:])
        out: list[tuple[str | None, str, str]] = []
        for name in _DETECTORS:
            if name in root_names and not self.root:
                continue
            if name in emu_names and not self.emulator:
                continue
            if name in frida_names and not self.frida:
                continue
            out.append((None, name, "bool"))
        return tuple(out)
