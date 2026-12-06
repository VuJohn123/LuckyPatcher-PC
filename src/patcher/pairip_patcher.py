"""
PairIP bypass patcher — static (Java + manifest) tier.

Google Play's *Automatic Integrity Protection* (PairIP) is now the dominant
"license / integrity" mechanism on Play-distributed apps. It is **not** classic
LVL. The well-documented static bypass has two parts:

  Manifest (AndroidManifest.xml):
    - remove  <activity  android:name="com.pairip.licensecheck.LicenseActivity">
    - remove  <provider  android:name="com.pairip.licensecheck.LicenseContentProvider">
              (the authority is "<pkg>.com.pairip.licensecheck.LicenseContentProvider")
    - remove  <uses-permission android:name="com.android.vending.CHECK_LICENSE">

  Smali:
    - com.pairip.licensecheck.LicenseContentProvider.onCreate()Z  -> return true
      (the provider must report success or the app crashes on launch)
    - com.pairip.licensecheck.LicenseClient.checkLicense(...)V   -> return-void
      (neutralize the async license check; it reports via a listener callback)

Honest limit (documented in the UI tooltip + docs): this is the *static* tier
only. The advanced PairIP variant ships a native VM in ``libpairipcore.so``
plus a ``com.pairip.SignatureCheck`` that are **out of scope** for static smali
— same line we draw for native SSL unpinning. No server-side attestation is
touched (PairIP's Play-side checks remain authoritative).

Conservative & idempotent: methods are rewritten through the shared
``smali_transforms`` helper (abstract/native skipped, ``.annotation`` skipped,
already-neutral blocks left untouched), and the manifest is only rewritten when
something actually changed. A second run patches 0 files.
"""
from __future__ import annotations

import logging
import os
import re

from patcher.base import BasePatcher
from patcher.smali_transforms import neutralize_typed

logger = logging.getLogger(__name__)

# Package that PairIP injects into every protected app.
_PAIRIP_PKG = "com/pairip"

# Manifest components / permissions to strip.
_PAIRIP_ACTIVITY = "com.pairip.licensecheck.LicenseActivity"
_PAIRIP_PROVIDER = "com.pairip.licensecheck.LicenseContentProvider"
_PAIRIP_PERMISSION = "com.android.vending.CHECK_LICENSE"

# Smali targets: (class-hint, method, return-type filter, early-return kind).
#   - LicenseContentProvider.onCreate()Z  -> true
#   - LicenseClient.checkLicense(...)V    -> void (async; reports via listener)
_PAIRIP_SMALI_TARGETS: tuple[
    tuple[str | None, str, str | None, str], ...
] = (
    ("com/pairip/licensecheck", "onCreate", "Z", "true"),
    ("com/pairip/licensecheck", "checkLicense", "V", "void"),
    ("com/pairip/licensecheck", "checkLicense", "Z", "true"),
    ("com/pairip/licensecheck", "attachBaseContext", "V", "void"),
    ("com/pairip/pip", "onCreate", "Z", "true"),
    ("com/pairip/zip", "onCreate", "Z", "true"),
    ("com/pairip/BuildConfig", "onCreate", "Z", "true"),
)

# Path prefilter for the smali pass.
_PAIRIP_PATH_HINTS = ("pairip",)


def _remove_manifest_element(xml: str, tag: str, name: str) -> str:
    """Remove every ``<tag ... android:name="name" ...>`` element from *xml*.

    Handles both the self-closing form (``<tag .../>``) and the paired form
    (``<tag ...>...</tag>``), so providers/activities with nested children are
    removed whole. Idempotent: returns *xml* unchanged when nothing matches.
    """
    # Paired form first (self-closing never matches this and vice-versa).
    paired = re.compile(
        r"<" + tag + r"\b[^>]*android:name=\"" + re.escape(name)
        + r"\"[^>]*>.*?</" + tag + r">",
        re.DOTALL,
    )
    xml = paired.sub("", xml)
    self_closing = re.compile(
        r"<" + tag + r"\b[^>]*android:name=\"" + re.escape(name)
        + r"\"[^>]*/>",
        re.DOTALL,
    )
    xml = self_closing.sub("", xml)
    return xml


class PairIPPatcher(BasePatcher):
    """Static PairIP (Google Automatic Integrity Protection) bypass."""

    def __init__(self, decompiled_path, log_callback=print, file_cache=None):
        super().__init__(decompiled_path, log_callback, file_cache)
        self.manifest_path = os.path.join(
            decompiled_path, "AndroidManifest.xml"
        )

    # ============================================================
    # MANIFEST PASS
    # ============================================================
    def _patch_manifest(self) -> int:
        try:
            content = self._read(self.manifest_path)
        except OSError:
            return 0
        original = content
        content = _remove_manifest_element(
            content, "activity", _PAIRIP_ACTIVITY
        )
        content = _remove_manifest_element(
            content, "provider", _PAIRIP_PROVIDER
        )
        # Some apps declare the provider with the package-prefixed authority
        # but a short android:name; catch the ".LicenseContentProvider" suffix.
        if _PAIRIP_PROVIDER not in original:
            content = re.sub(
                r"<provider\b[^>]*android:name=\"[^\"]*\.com\.pairip\."
                r"licensecheck\.LicenseContentProvider\"[^>]*/>",
                "",
                content,
                flags=re.DOTALL,
            )
        content = re.sub(
            r"<uses-permission\b[^>]*android:name=\""
            + re.escape(_PAIRIP_PERMISSION)
            + r"\"[^>]*/>",
            "",
            content,
            flags=re.DOTALL,
        )
        if content != original:
            self._write(self.manifest_path, content)
            self._log_traced(
                "[✔] [PairIP] Manifest: removed PairIP components/permission"
            )
            return 1
        return 0

    # ============================================================
    # SMALI PASS
    # ============================================================
    def _patch_smali(self) -> int:
        def _transform(content: str, filepath: str) -> str | None:
            norm = filepath.replace("\\", "/")
            new_content, changed = neutralize_typed(
                content, _PAIRIP_SMALI_TARGETS, norm
            )
            return new_content if changed else None

        return self.patch_files(
            _transform,
            prefilter_keywords=("pairip",),
            path_hints=_PAIRIP_PATH_HINTS,
            label="PairIP",
        )

    # ============================================================
    # INTERFACE
    # ============================================================
    def patch(self) -> int:
        self.log(
            "[*] [PairIP] Static bypass "
            "(manifest + LicenseContentProvider/LicenseClient)"
        )
        total = 0
        total += self._patch_manifest()
        total += self._patch_smali()

        # Experimental native tier — opt in via LP_PAIRIP_NATIVE=1. No-op and
        # silent otherwise, so normal builds are unaffected.
        try:
            from patcher.pairip_native_patcher import PairIPNativePatcher

            total += PairIPNativePatcher(
                self.decompiled_path, log_callback=self.log
            ).patch()
        except Exception as e:  # never break the static result
            logger.debug("Native PairIP tier skipped: %s", e)

        return total
