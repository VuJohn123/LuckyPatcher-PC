"""
Shared detector-name registry — single source of truth for anti-analysis names.

Several patchers need the same catalogue of detector method names (root, emulator,
Frida/debug, and VirtualApp / parallel-space / cloner detection). Keeping the
tuples here means ``anti_analysis_patcher`` and ``signature_integrity_patcher``
never drift apart when a new detector name is discovered.

All names are matched case-insensitively / as whole method names by the
consumers (see ``smali_transforms.method_pattern``). They are *hints*, not
guarantees — static, client-side detection defeat only.
"""
from __future__ import annotations

# Root / Magisk / Zygisk / Knox detection.
ROOT_DETECTORS: tuple[str, ...] = (
    # RootBeer full method set + common custom names.
    "isRooted",
    "isRootedWithBusyBoxCheck",
    "isRootedWithoutBusyBoxCheck",
    "detectRoot",
    "checkRoot",
    "isRoot",
    "hasRoot",
    "detectRootManagementApps",
    "detectPotentiallyDangerousApps",
    "detectRootCloakingApps",
    "detectRootCloaking",
    "detectTestKeys",
    "checkForBinary",
    "checkForBusyBoxBinary",
    "checkForSuBinary",
    "checkSuExists",
    "checkForRWPaths",
    "checkForRWSystem",
    "checkForDangerousProps",
    "checkForMagiskBinary",
    "checkForRootNative",
    "isTestKeysBuild",
    "isRootedDevice",
    # Magisk / Zygisk / Samsung Knox.
    "detectMagisk",
    "checkForMagiskHide",
    "isMagiskHideEnabled",
    "checkForZygisk",
    "detectZygisk",
    "checkForKnox",
    "isKnoxPresent",
    "isSamsungKnoxPresent",
)

# Emulator / virtual-device detection.
EMULATOR_DETECTORS: tuple[str, ...] = (
    "isEmulator",
    "detectEmulator",
    "checkEmulator",
    "isGoogleEmulator",
    "isEmulated",
    "isRunningOnEmulator",
    "simpleCheckEmulator",
    "checkGenymotion",
    "checkGoogleSDK",
    "checkGeneric",
    # Device-specific.
    "isEmulatorDevice",
    "checkForEmulator",
    "isVirtualDevice",
    "isBlueStacks",
    "isNoxPlayer",
    "isLdPlayer",
    "isMumu",
    "isGenymotion",
)

# Frida / hooking / debugger detection.
FRIDA_DETECTORS: tuple[str, ...] = (
    "detectFrida",
    "isHooked",
    "checkFrida",
    "isXposed",
    "detectXposed",
    "isDebuggable",
    "isDebug",
    "detectDebug",
    "checkDebug",
    # Server / gadget / ptrace.
    "detectFridaServer",
    "isFridaRunning",
    "checkForFrida",
    "detectGadget",
    "isInjectorPresent",
    "checkPtrace",
    "detectTracerPid",
    "isTracerPid",
    "checkTracerPid",
    "isBeingDebugged",
)

# VirtualApp / parallel-space / cloner / multi-account detection.
CLONER_DETECTORS: tuple[str, ...] = (
    "isVirtualApp",
    "isInVirtualEnvironment",
    "detectVirtualApp",
    "checkVirtualApp",
    "isParallelSpace",
    "isParallelApp",
    "isCloneApp",
    "detectClone",
    "isAppClone",
    "isDualApp",
    "isMultiAccount",
    "checkMultiInstance",
    "detectParallel",
    "isInWorkProfile",
    "isMultiuser",
    "isInjectedEnvironment",
)

# Aggregate (used for prefilter keyword lists).
ALL_DETECTORS: tuple[str, ...] = (
    ROOT_DETECTORS + EMULATOR_DETECTORS + FRIDA_DETECTORS + CLONER_DETECTORS
)
