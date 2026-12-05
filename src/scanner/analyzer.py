"""Phân tích sâu APK — trả về findings chi tiết.

v10 (2026):
  - PERF: shared structural `DexIndex` (string/type/method tables parsed
    once) thay cho ASCII sweep lặp lại. `analyze()` trên Test.apk:
    70.6s → 5.2s (13.6x).
  - FIX: root detection gán hit theo owner class; SDK-only probes
    (GameAnalytics/Firebase/Unity Ads/BidMachine) không còn báo "app
    checks root".
  - FIX: license detection yêu cầu bằng chứng thật (tên mạnh hoặc method
    check thật) → `Lcom/adjust/sdk/LicenseData;` không còn false positive.

v9 (2026):
  - FIX: cache restore path không set `self.packer_info`.
    → Reconstruct từ findings[type=='packer'] (không đổi API cache).
  - Cache version-aware (v9 bump invalidate cache cũ).

v8:
  - FAST path: ASCII regex cho security/license/iap/packer scan
    (~0.3s/dex) thay vì androguard DEX() (~5-8s/dex).
  - Shared `dex_names` cho root + LP.
  - Timing logs để debug performance.
"""
from __future__ import annotations

import logging
import time
import zipfile
from pathlib import Path

from androguard.core.apk import APK

from core.smali_utils import APKCache
from patcher.watermarker import Watermarker
from scanner.checks.ads_check import check_ads
from scanner.checks.iap_check import check_iap
from scanner.checks.integrity_check import check_integrity
from scanner.checks.integrity_limit_check import check_integrity_limit
from scanner.checks.license_check import (
    _LICENSE_METHOD_NAMES,
    check_license,
)
from scanner.checks.native_check import check_native
from scanner.checks.packer_check import check_packer_with_fallback
from scanner.checks.security_check import (
    _ROOT_METHOD_EXACT as ROOT_METHOD_EXACT,
)
from scanner.checks.security_check import (
    _ROOT_METHOD_PREFIXES as ROOT_METHOD_PREFIXES,
)
from scanner.checks.security_check import (
    _ROOT_STRING_MARKERS as ROOT_STRING_MARKERS,
)
from scanner.checks.security_check import (
    LP_STRING_MARKERS,
    check_lp_detection,
    check_root_detection,
)
from scanner.dex_index import DexIndex, build_dex_index

logger = logging.getLogger(__name__)

# Fallback used only if assets/dangerous_permissions.json is missing/corrupt.
_FALLBACK_DANGEROUS_PERMISSIONS: tuple[str, ...] = (
    "android.permission.READ_SMS",
    "android.permission.SEND_SMS",
    "android.permission.RECEIVE_SMS",
    "android.permission.READ_CONTACTS",
    "android.permission.ACCESS_FINE_LOCATION",
    "android.permission.CAMERA",
    "android.permission.RECORD_AUDIO",
    "android.permission.READ_PHONE_STATE",
    "android.permission.CALL_PHONE",
    "android.permission.WRITE_EXTERNAL_STORAGE",
    "android.permission.READ_EXTERNAL_STORAGE",
)

_dangerous_perms_cache: tuple[str, ...] | None = None


def _load_dangerous_permissions() -> tuple[str, ...]:
    """Load the dangerous-permission list from assets JSON (cached).

    Falls back to a built-in tuple if the data file is missing or malformed,
    so detection never breaks. The data file is the maintainable source of
    truth; edit assets/dangerous_permissions.json to extend coverage.
    """
    global _dangerous_perms_cache
    if _dangerous_perms_cache is not None:
        return _dangerous_perms_cache

    path = (
        Path(__file__).resolve().parent.parent.parent
        / "assets" / "dangerous_permissions.json"
    )
    perms: tuple[str, ...] = _FALLBACK_DANGEROUS_PERMISSIONS
    try:
        import json

        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        loaded = data.get("dangerous_permissions")
        if isinstance(loaded, list) and loaded:
            perms = tuple(str(p) for p in loaded)
    except (OSError, ValueError) as e:
        logger.debug("dangerous_permissions.json load failed: %s", e)

    _dangerous_perms_cache = perms
    return perms


# ============================================================
# CACHE VERSION
# ============================================================
# Bump khi thay đổi logic detection → tự động invalidate cache cũ.
#
# Lịch sử:
#   v1 — base
#   v2 — fix root detection strict patterns
#   v3 — fix root detection confidence scoring
#   v4 — share dex strings cache (perf, đã revert)
#   v5 — security check iterate classes+methods (fix test contract)
#   v6 — fast path strings + share dex_names
#   v7 — ASCII regex fast path cho security_check
#   v8 — ASCII regex cho license/iap/packer (final perf fix)
#   v9 — fix cache path restore packer_info (reconstruct từ findings)
#   v10 — shared DexIndex + root/license false-positive fixes
#   v11 — license evidence requirement (adjust LicenseData, pairip label)
#   v12 — packer precision fusion (patchable theo dex readability)
# Dòng ~50
_ANALYZER_CACHE_VERSION = 18   # was 17 (maxed limit detection: SafetyNet/appupdate/asset + defense-in-depth)


class AppDeepAnalyzer:
    """Phân tích sâu APK — phát hiện license/ads/iap/root/LP/packer."""

    def __init__(self, apk_path: str, patches_dir: str | None = None):
        self.apk_path = apk_path
        self.apk = APK(apk_path)
        self.patches_dir = patches_dir or str(
            Path(apk_path).parent.parent / "patches"
        )
        self.findings: list[dict] = []
        self.available_patches: list[str] = []
        self.limitations: list[str] = []
        self._cache = APKCache()
        self.packer_info: dict | None = None
        self._dex_cache: list[tuple[str, bytes]] | None = None
        self._dex_index: DexIndex | None = None

    # ============================================================
    # PUBLIC — MAIN
    # ============================================================
    def analyze(self, force_reanalyze: bool = False) -> list[dict]:
        # Cache lookup with version
        if not force_reanalyze:
            cached = self._cache.get_cached_analysis(
                self.apk_path,
                min_version=_ANALYZER_CACHE_VERSION,
            )
            if cached:
                self.findings = cached.get("findings", [])
                self.available_patches = [
                    f["action"] for f in self.findings
                    if f.get("action")
                ]
                # Limitations are derived from limit_* findings so they
                # survive the cache round-trip without a dedicated field.
                self.limitations = [
                    f.get("description", "")
                    for f in self.findings
                    if str(f.get("type", "")).startswith("limit_")
                ]
                # FIX v9: restore packer_info từ findings (cache không
                # lưu attribute riêng). Nếu không có finding 'packer'
                # → None (khớp với full scan path khi clean).
                self.packer_info = self._reconstruct_packer_info(
                    self.findings
                )
                return self.findings

        t0 = time.monotonic()

        self._check_watermark()

        # One structural pass over the dex serves every check below.
        # Before this, each check re-read the zip and re-ran an ASCII sweep
        # over all dex bytes: packer alone re-scanned once per signature.
        t_idx = time.monotonic()
        dex_entries = self._get_all_dex_bytes()
        self._dex_index = build_dex_index(
            [(n, b) for n, b in dex_entries if b],
            method_exact=(
                set(ROOT_METHOD_EXACT) | set(_LICENSE_METHOD_NAMES)
            ),
            method_prefixes=ROOT_METHOD_PREFIXES,
            string_needles=ROOT_STRING_MARKERS + LP_STRING_MARKERS,
        )
        index = self._dex_index
        logger.debug(
            "[analyzer] dex index: %d classes, %d methods in %.2fs",
            len(index.classes),
            len(index.method_owners),
            time.monotonic() - t_idx,
        )

        # Packer check trước license/iap
        t_packer = time.monotonic()
        self.packer_info = check_packer_with_fallback(
            self.apk, self.apk_path, self._get_all_dex_bytes,
            self.findings, self.available_patches,
            index=self._dex_index,
        )
        # Precision fusion — refine "patchable" from real dex readability
        # (own-package classes + entropy windows + bytecode score) instead
        # of the coarse static signature flag. Reuses the shared index and
        # the memoised dex bytes, so it costs one entropy pass only.
        self._apply_packer_fusion()
        logger.debug(
            "[analyzer] packer: %.2fs", time.monotonic() - t_packer,
        )

        t_lic = time.monotonic()
        check_license(
            self.apk, self.apk_path, self._get_all_dex_bytes,
            self.findings, self.available_patches,
            index=self._dex_index,
        )
        logger.debug(
            "[analyzer] license: %.2fs", time.monotonic() - t_lic,
        )

        t_ads = time.monotonic()
        check_ads(self.apk, self.findings, self.available_patches)
        logger.debug(
            "[analyzer] ads: %.2fs", time.monotonic() - t_ads,
        )

        t_iap = time.monotonic()
        check_iap(
            self.apk, self._get_all_dex_bytes,
            self.findings, self.available_patches,
            index=self._dex_index,
        )
        logger.debug(
            "[analyzer] iap: %.2fs", time.monotonic() - t_iap,
        )

        t_misc = time.monotonic()
        self._check_custom_patch()
        self._check_system_app()
        self._check_dangerous_permissions()
        self._count_components()
        # Native .so triage — closes the biggest detection blind spot.
        try:
            check_native(
                self.apk_path, self.findings, self.available_patches
            )
        except Exception as e:
            logger.debug("Native check failed: %s", e)
        # Repack / signing-scheme integrity.
        try:
            check_integrity(
                self.apk_path, self.findings, self.available_patches
            )
        except Exception as e:
            logger.debug("Integrity check failed: %s", e)
        logger.debug(
            "[analyzer] misc: %.2fs", time.monotonic() - t_misc,
        )

        # === Security checks — share the same index ===
        t_root = time.monotonic()
        check_root_detection(
            self._get_all_dex_bytes, self.findings,
            index=self._dex_index,
        )
        logger.info(
            "[analyzer] Root check: %.3fs",
            time.monotonic() - t_root,
        )

        t_lp = time.monotonic()
        check_lp_detection(
            self._get_all_dex_bytes, self.findings,
            index=self._dex_index,
        )
        logger.info(
            "[analyzer] LP check: %.3fs", time.monotonic() - t_lp,
        )

        # Server-side / native integrity limits — non-blocking cautions.
        try:
            self.limitations = check_integrity_limit(
                self.apk, self.apk_path, self._get_all_dex_bytes,
                self.findings, self.available_patches,
                index=self._dex_index,
            )
        except Exception as e:
            logger.debug("Integrity-limit check failed: %s", e)

        logger.info(
            "[analyzer] Total analyze: %.2fs", time.monotonic() - t0,
        )

        # Save cache
        try:
            self._cache.save_analysis(
                self.apk_path, self.findings,
                self.get_summary(), self.get_colors(),
                version=_ANALYZER_CACHE_VERSION,
            )
        except Exception as e:
            logger.debug("Cache save failed: %s", e)

        return self.findings

    # ============================================================
    # INTERNAL — packer precision fusion
    # ============================================================
    def _apply_packer_fusion(self) -> None:
        """Refine `packer_info` from real dex readability.

        The static signature table flags a packer as "not patchable" purely
        from its name, even when the app's own dex is fully readable (a
        bundled PairIP integrity shell is the common case). The fusion layer
        fuses own-package class density, entropy windows and the bytecode
        score into a verdict plus a `BypassStrategy`, then rewrites the
        packer finding so the UI colour matches reality.
        """
        info = self.packer_info
        if not isinstance(info, dict) or not info.get("name"):
            return

        try:
            package = self.apk.get_package()
        except Exception:
            package = ""

        try:
            from scanner.checks.packer_fusion import assess_packability

            assessment = assess_packability(
                self.apk_path,
                info.get("name"),
                index=self._dex_index,
                package=package or None,
                dex_entries=self._get_all_dex_bytes(),
            )
        except Exception as e:
            logger.debug("Packer fusion failed: %s", e)
            return

        info["patchable"] = assessment.patchable
        info["confidence"] = assessment.confidence
        info["strategy"] = assessment.strategy.value
        info["rationale"] = assessment.rationale
        info["fusion"] = assessment.to_dict()

        self._rewrite_packer_finding(assessment)

    def _rewrite_packer_finding(self, assessment) -> None:
        """Apply a fused verdict to the existing packer finding."""
        for f in self.findings:
            if f.get("type") != "packer":
                continue

            f["color"] = "yellow" if assessment.patchable else "red"

            details = [
                d for d in (f.get("details") or [])
                if not (
                    isinstance(d, str)
                    and d.startswith(("Strategy: ", "Rationale: "))
                )
            ]
            details.append(f"Strategy: {assessment.strategy.value}")
            details.append(f"Rationale: {assessment.rationale}")
            f["details"] = details

            if assessment.patchable:
                f["description"] = (
                    "APK has a packer shell but app code is still readable "
                    "— patch license/iap/ads should apply. "
                    "See Strategy/Rationale for handling."
                )
            return

    # ============================================================
    # INTERNAL — cache packer reconstruction
    # ============================================================
    @staticmethod
    def _reconstruct_packer_info(
        findings: list[dict],
    ) -> dict | None:
        """
        Rebuild `packer_info` dict từ finding type=='packer'.

        Dùng cho cache restore path — cache lưu findings (đủ data),
        nhưng không lưu attribute `packer_info` riêng.

        Shape khớp với `check_packer_with_fallback` trả về:
            {name, confidence, patchable, evidence}
        Cộng thêm `strategy` / `rationale` khi finding có (fusion layer).

        Return None nếu không có finding 'packer' (APK clean).
        """
        for f in findings:
            if f.get("type") != "packer":
                continue

            title = f.get("title", "") or ""
            # check_packer format: "Packed: <name>"
            name = title
            if name.startswith("Packed: "):
                name = name[len("Packed: "):].strip()

            details = f.get("details", []) or []
            confidence = "unknown"
            evidence: list[str] = []
            strategy = ""
            rationale = ""
            for d in details:
                if isinstance(d, str) and d.startswith("Confidence: "):
                    confidence = d.split(": ", 1)[1].strip()
                elif isinstance(d, str) and d.startswith("Strategy: "):
                    strategy = d.split(": ", 1)[1].strip()
                elif isinstance(d, str) and d.startswith("Rationale: "):
                    rationale = d.split(": ", 1)[1].strip()
                elif isinstance(d, str) and d.startswith(
                    "Source: "
                ):
                    # Bytecode fallback marker — không phải evidence
                    continue
                else:
                    evidence.append(d)

            # Color mapping khớp với packer_check.py + fusion layer:
            #   yellow → patchable=True
            #   red    → patchable=False
            patchable = f.get("color") == "yellow"

            info = {
                "name": name,
                "confidence": confidence,
                "patchable": patchable,
                "evidence": evidence,
            }
            if strategy:
                info["strategy"] = strategy
            if rationale:
                info["rationale"] = rationale
            return info

        # Không có finding 'packer' → APK clean (khớp full scan path)
        return None

    # ============================================================
    # PUBLIC — summary / colors
    # ============================================================
    def get_colors(self, lp_mode: bool = False) -> list[str]:
        from core.color_scheme import remap_findings

        findings = remap_findings(self.findings, lp_mode)
        return list({
            f["color"] for f in findings if f.get("color")
        }) or ["white"]

    def get_summary(self) -> dict:
        try:
            package = self.apk.get_package()
        except Exception:
            package = ""
        try:
            app_name = self.apk.get_app_name()
        except Exception:
            app_name = (
                Path(self.apk_path).stem if self.apk_path else "Unknown"
            )
        try:
            version = self.apk.get_androidversion_name()
        except Exception:
            version = ""
        try:
            version_code = self.apk.get_androidversion_code()
        except Exception:
            version_code = ""
        try:
            size = Path(self.apk_path).stat().st_size
        except Exception:
            size = 0
        return {
            "app_name": app_name,
            "package": package,
            "version": version,
            "version_code": version_code,
            "apk_path": self.apk_path,
            "size": size,
        }

    # ============================================================
    # INTERNAL — dex bytes
    # ============================================================
    def _get_all_dex_bytes(self) -> list[tuple[str, bytes]]:
        """Read dex bytes from APK. Graceful on corrupt zip.

        Result is memoized: every check used to re-open the zip and re-read
        all 62 MB of dex, which cost ~1.3s per call. On the 84 MB PairIP
        APK that was six redundant reads per analysis.
        """
        if self._dex_cache is not None:
            return self._dex_cache

        dex_list: list[tuple[str, bytes]] = []
        try:
            with zipfile.ZipFile(self.apk_path, "r") as z:
                for name in z.namelist():
                    if not name.endswith(".dex"):
                        continue
                    try:
                        data = z.read(name)
                        if len(data) >= 2:
                            dex_list.append((name, data))
                    except Exception:
                        continue
        except Exception as e:
            logger.debug("Failed to open APK: %s", e)
        self._dex_cache = dex_list
        return dex_list

    # ============================================================
    # INTERNAL — individual checks
    # ============================================================
    def _check_watermark(self) -> None:
        marker = Watermarker.check_watermark(self.apk_path)
        if not marker:
            return
        import time as tm
        self.findings.append({
            "type": "watermark",
            "color": None,
            "title": "Lucky Patcher PC Patched",
            "description": (
                f"Patched on "
                f"{tm.strftime('%Y-%m-%d %H:%M', tm.localtime(marker['timestamp']))}"
            ),
            "details": marker.get("patches", []),
            "action": None,
        })

    def _check_custom_patch(self) -> None:
        patch_files: list[str] = []
        try:
            p = Path(self.patches_dir)
            if p.exists():
                for f in p.iterdir():
                    if f.suffix in (".txt", ".lpzip"):
                        patch_files.append(f.name)
        except Exception:
            pass
        if patch_files:
            self.findings.append({
                "type": "custom_patch",
                "color": "yellow",
                "title": "Custom Patch Available",
                "description": f"{len(patch_files)} patch(es) found",
                "details": patch_files,
                "action": "apply_custom_patch",
            })
            self.available_patches.append("custom")
        else:
            self.findings.append({
                "type": "no_custom_patch",
                "color": None,
                "title": "Custom Patch",
                "description": "Not available",
                "details": [],
                "action": None,
            })

    def _check_system_app(self) -> None:
        try:
            pkg = self.apk.get_package()
        except Exception:
            return
        if not pkg.startswith(("com.android.", "com.google.android.")):
            return
        try:
            recvs = self.apk.get_receivers()
            has_boot = any("BOOT_COMPLETED" in str(r) for r in recvs)
        except Exception:
            has_boot = False
        if has_boot:
            self.findings.append({
                "type": "system_boot",
                "color": "purple",
                "title": "System Startup App",
                "description": "Starts at boot time",
                "details": [],
                "action": None,
            })
        else:
            self.findings.append({
                "type": "system",
                "color": "orange",
                "title": "System Application",
                "description": "Pre-installed system app",
                "details": [],
                "action": None,
            })

    def _check_dangerous_permissions(self) -> None:
        dangerous = _load_dangerous_permissions()
        try:
            found = [
                p.split(".")[-1]
                for p in self.apk.get_permissions()
                if p in dangerous
            ]
        except Exception:
            found = []
        if found:
            self.findings.append({
                "type": "permissions",
                "color": None,
                "title": "Dangerous Permissions",
                "description": f"{len(found)} dangerous permission(s)",
                "details": found,
                "action": "manage_permissions",
            })

    def _count_components(self) -> None:
        try:
            acts = len(self.apk.get_activities())
            srv = len(self.apk.get_services())
            recv = len(self.apk.get_receivers())
            prov = len(self.apk.get_providers())
        except Exception:
            return
        self.findings.append({
            "type": "components",
            "color": None,
            "title": "App Components",
            "description": (
                f"Activities: {acts}, Services: {srv}, "
                f"Receivers: {recv}, Providers: {prov}"
            ),
            "details": [],
            "action": None,
        })
