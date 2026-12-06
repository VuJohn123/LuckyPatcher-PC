"""
Anti-analysis bypass — root / emulator / Frida-debug / cloner detection.

A dedicated, integrity-independent superset of the root/emulator/debug checks
that ``signature_integrity_patcher`` folds in. Every detector method is forced
to return ``false`` ("nothing found"):

  - Root:     ``isRooted``, ``detectRoot``, ``checkRoot``, ``hasRoot``,
              ``detectRootManagementApps``, ``checkForBinary``,
              ``detectPotentiallyDangerousApps``, ``isTestKeysBuild``,
              ``checkForSuBinary``, Magisk / Zygisk / Knox ...
  - Emulator: ``isEmulator``, ``detectEmulator``, ``checkEmulator``,
              ``isGoogleEmulator``, BlueStacks / Nox / LDPlayer / MuMu ...
  - Frida /   ``detectFrida``, ``isHooked``, ``checkFrida``, ``isXposed``,
    debug:    ``detectXposed``, ``isDebuggable``, ``isDebug``, ``detectDebug``,
              ``checkDebug``, ptrace / TracerPid / gadget ...
  - Cloner:   ``isVirtualApp``, ``isParallelSpace``, ``isCloneApp``,
              ``isDualApp``, ``isMultiAccount``, ``isInWorkProfile`` ...

The detector name catalogue lives in ``patcher.detector_patterns`` so it stays
in sync with ``signature_integrity_patcher``.

Conservative & idempotent (see ``smali_transforms``): abstract/native and
annotated methods are skipped; a second run patches 0 files.

Honest scope: this defeats *static* Java-layer detection only. Native
detection, Play Integrity / SafetyNet hardware attestation and server-side
checks are out of scope.
"""
from __future__ import annotations

import logging

from patcher.base import BasePatcher
from patcher.detector_patterns import (
    CLONER_DETECTORS,
    EMULATOR_DETECTORS,
    FRIDA_DETECTORS,
    ROOT_DETECTORS,
)
from patcher.smali_transforms import neutralize

logger = logging.getLogger(__name__)

# Re-exported for backward-compat with any external imports.
_ROOT_DETECTORS = ROOT_DETECTORS
_EMULATOR_DETECTORS = EMULATOR_DETECTORS
_FRIDA_DETECTORS = FRIDA_DETECTORS
_CLONER_DETECTORS = CLONER_DETECTORS

_DETECTORS: tuple[str, ...] = (
    _ROOT_DETECTORS + _EMULATOR_DETECTORS + _FRIDA_DETECTORS + _CLONER_DETECTORS
)


class AntiAnalysisPatcher(BasePatcher):
    """Force root / emulator / Frida-debug / cloner detectors to return false."""

    def __init__(
        self,
        decompiled_path: str,
        log_callback=print,
        file_cache=None,
        *,
        root: bool = True,
        emulator: bool = True,
        frida: bool = True,
        cloner: bool = True,
    ):
        super().__init__(decompiled_path, log_callback, file_cache)
        self.root = root
        self.emulator = emulator
        self.frida = frida
        self.cloner = cloner

    def patch(self) -> int:
        self._log_traced(
            "[*] [AntiAnalysis] Forcing root/emulator/debug/cloner detectors "
            f"false (root={self.root}, emulator={self.emulator}, "
            f"frida={self.frida}, cloner={self.cloner})"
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
        out: list[tuple[str | None, str, str]] = []
        if self.root:
            out.extend((None, name, "bool") for name in _ROOT_DETECTORS)
        if self.emulator:
            out.extend((None, name, "bool") for name in _EMULATOR_DETECTORS)
        if self.frida:
            out.extend((None, name, "bool") for name in _FRIDA_DETECTORS)
        if self.cloner:
            out.extend((None, name, "bool") for name in _CLONER_DETECTORS)
        return tuple(out)
