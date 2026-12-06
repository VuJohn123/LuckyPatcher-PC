"""
Lucky Patcher PC — Entry point chính.

Fix G1: enable decompile cache (force=False).
Fix G2: auto-fallback no_res=False khi recompile fail.
Fix G7: watermark SAU file_cache.flush() để không bị ads patch ghi đè.

v2 fixes:
  - SafetyGuard: dùng on_mute callback, hỗ trợ safety.enabled flag
  - --no-safety CLI flag
  - Windows console UTF-8 reconfigure (fix cp1252 UnicodeEncodeError)
  - Silence androguard (loguru) — giảm noise log

v3 fixes:
  - Log App name + Package name (dễ đọc hơn)
  - Output folder theo package name (workspace/output/<pkg>/)
  - Cảnh báo packer không patchable (PairIP, 360, Tencent, ...)

v3.1 fixes (test regression):
  - _sanitize_folder_name: type-check isinstance(str) — fix MagicMock
  - summary.get() trả MagicMock trong test → coerce về str

v3.2 fixes (adaptive integration):
  - Resolve strategy từ workload_classes (fast/balanced/careful/paranoid)
  - Stage-level metrics: decompile / patch / recompile / sign / install
  - _StageTimer context manager

v3.3 fixes (trace_id integration):
  - Correlation ID xuyên pipeline qua contextvars
  - `trace_context()` wrap toàn bộ run_pipeline
  - Metrics + patch_history entries include `trace_id`
  - Thread pool tasks propagate qua `submit_with_context`

v3.4 fixes (output naming + cleanup):
  - Rename final APK → {package}.{Patch1}.{Patch2}.apk
  - Cleanup intermediate files (patched.apk, -aligned-debugSigned.apk)
  - Progress bar cho apktool recompile (parse stdout)

v3.5 fixes (AIDL proxy auto-generate):
  - Mode `iap:proxy` → auto-generate AIDL proxy package
  - Output: workspace/aidl_proxy/<pkg>/

v3.6 fixes (Hex pattern integration):
  - `--hex-patch <file>` CLI flag → apply LP-format hex patches
    sau recompile, trước sign
  - Auto-detect: nếu file patch có extension .hexpatch / .lppatch
"""
from __future__ import annotations

import argparse
import contextlib
import gc
import logging
import os
import re
import shutil
import sys
import time
import traceback
from pathlib import Path

from core.config import load_config
from core.output_namer import build_output_filename
from core.pipeline_helpers import normalize_input, setup_logging
from core.trace_context import (
    get_trace_id,
    trace_context,
)

logger = logging.getLogger(__name__)


# =============================================================
# UTILITIES: UTF-8 + LOG SILENCE
# =============================================================
def _ensure_utf8_console() -> None:
    """Windows cmd.exe cp1252 → UTF-8."""
    if sys.platform != "win32":
        return
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            continue
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        with contextlib.suppress(Exception):
            reconfigure(encoding="utf-8", errors="replace")


def _silence_androguard() -> None:
    """Silence androguard logs (loguru + stdlib fallback)."""
    if os.environ.get("LP_ANDROGUARD_LOG", "").strip().lower() in (
        "1", "true", "yes", "on"
    ):
        return

    try:
        from loguru import logger as _loguru
        _loguru.disable("androguard")
    except ImportError:
        pass
    except Exception:
        pass

    for name in list(logging.root.manager.loggerDict.keys()):
        if name == "androguard" or name.startswith("androguard."):
            lg = logging.getLogger(name)
            lg.setLevel(logging.CRITICAL)
            lg.propagate = False
            lg.disabled = True

    _ag = logging.getLogger("androguard")
    _ag.setLevel(logging.CRITICAL)
    _ag.propagate = False


def _silence_noisy_libs() -> None:
    for noisy, level in (
        ("urllib3", logging.WARNING),
        ("requests", logging.WARNING),
        ("asyncio", logging.WARNING),
        ("PIL", logging.WARNING),
        ("matplotlib", logging.WARNING),
    ):
        logging.getLogger(noisy).setLevel(level)


def _setup_environment() -> None:
    _ensure_utf8_console()
    _silence_androguard()
    _silence_noisy_libs()


_setup_environment()


# =============================================================
# HELPERS
# =============================================================
_FOLDER_NAME_RE = re.compile(r"[^\w.\-]")


def _sanitize_folder_name(s) -> str:
    """Sanitize tên folder. Non-str → 'unknown'."""
    if not isinstance(s, str) or not s:
        return "unknown"
    cleaned = _FOLDER_NAME_RE.sub("_", s).strip("._")
    return cleaned[:100] or "unknown"


def _coerce_str(v) -> str:
    return v if isinstance(v, str) else ""


def _emit_step(signals, name: str, pct: int, log_callback) -> None:
    if signals:
        with contextlib.suppress(Exception):
            signals.step.emit(name, pct)
    log_callback(f"[*] [{pct:3d}%] {name}")


def _cleanup_intermediates(
    output_dir: str,
    keep: str,
    log_callback=print,
) -> None:
    """Xóa intermediate APK files sau sign + rename."""
    try:
        keep_abs = os.path.abspath(keep)
        removed_count = 0
        for name in os.listdir(output_dir):
            if not (name.endswith(".apk") or name.endswith(".apk.tmp")):
                continue
            full = os.path.join(output_dir, name)
            if os.path.abspath(full) == keep_abs:
                continue
            try:
                os.remove(full)
                log_callback(f"[i] [Cleanup] Removed {name}")
                removed_count += 1
            except OSError as e:
                logger.debug("Cleanup skip %s: %s", full, e)
        if removed_count == 0:
            logger.debug("Cleanup: no intermediates to remove")
    except OSError as e:
        logger.debug("Cleanup listdir failed: %s", e)


def _generate_aidl_proxy_if_needed(
    mapped_modes: list[str],
    base_dir: Path,
    pkg_folder: str,
    log_callback=print,
) -> str | None:
    """Auto-generate AIDL proxy nếu mode iap:proxy."""
    if "iap_proxy" not in mapped_modes:
        return None

    try:
        from patcher.aidl_proxy_generator import generate_aidl_proxy
        # ``pkg_folder`` can be empty when the package name is missing and the
        # APK stem sanitises to nothing; joining an empty segment is legal but
        # produces a confusing "aidl_proxy/" path. Fall back to a stable name.
        safe_folder = pkg_folder or "app"
        proxy_dir = str(base_dir / "aidl_proxy" / safe_folder)
        log_callback(f"[*] [AIDLProxy] Auto-generating → {proxy_dir}")
        result = generate_aidl_proxy(proxy_dir, log_callback=log_callback)
        if result is None or not result.is_valid:
            errs = getattr(result, "errors", ["unknown"])
            log_callback(f"[!] [AIDLProxy] Failed: {errs}")
            return None
        log_callback(
            f"[✔] [AIDLProxy] Generated "
            f"({len(result.smali_files)} smali)"
        )
        return proxy_dir
    except ImportError as e:
        log_callback(f"[i] [AIDLProxy] Module missing ({e})")
        return None
    except Exception as e:
        logger.warning("AIDL proxy generation failed: %s", e)
        return None


def _apply_hex_patch_if_needed(
    hex_patch_file: str | None,
    apk_path: str,
    log_callback=print,
) -> int:
    """
    Apply LP-format hex patches lên APK (post-recompile, pre-sign).

    Returns: number of ops applied (0 if skipped or no file).
    """
    if not hex_patch_file:
        return 0
    if not os.path.exists(hex_patch_file):
        log_callback(
            f"[!] [HexPatcher] Patch file does not exist: "
            f"{hex_patch_file}"
        )
        return 0

    try:
        from patcher.hex_pattern_patcher import apply_hex_patches
    except ImportError as e:
        log_callback(f"[i] [HexPatcher] Module missing ({e})")
        return 0

    log_callback(f"[*] [HexPatcher] Applying {hex_patch_file}")
    try:
        result = apply_hex_patches(
            apk_path=apk_path,
            patch_file=hex_patch_file,
            log_callback=log_callback,
        )
        return result.applied
    except Exception as e:
        logger.warning("Hex patch apply failed: %s", e)
        log_callback(f"[!] [HexPatcher] Error: {e}")
        return 0


def _record_metric(
    apk_path: str, mode: str, success: bool, duration: float,
    patches: int = 0, error: str = "",
) -> None:
    try:
        from core.metrics import PatchMetrics, get_metrics
        get_metrics().record(PatchMetrics(
            apk_name=os.path.basename(apk_path) if apk_path else "",
            mode=mode, success=success, duration_sec=duration,
            patches_applied=patches, error=error[:500],
            stage="pipeline", trace_id=get_trace_id(),
        ))
    except Exception:
        pass


def _record_metric_stage(
    apk_path: str, mode: str, stage: str, duration: float,
    success: bool = True, error: str = "",
) -> None:
    try:
        from core.metrics import get_metrics
        get_metrics().record_stage(
            apk_name=os.path.basename(apk_path) if apk_path else "",
            mode=mode, stage=stage, duration_sec=duration,
            success=success, error=error[:500] if error else "",
            trace_id=get_trace_id(),
        )
    except Exception:
        pass


class _StageTimer:
    def __init__(self, apk_path: str, mode: str, stage: str,
                 log_callback=None):
        self.apk_path = apk_path
        self.mode = mode
        self.stage = stage
        self.log = log_callback
        self.t0 = 0.0

    def __enter__(self):
        self.t0 = time.monotonic()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        dt = time.monotonic() - self.t0
        success = exc_type is None
        err = str(exc_val) if exc_val else ""
        _record_metric_stage(
            self.apk_path, self.mode, self.stage, dt, success, err,
        )
        if self.log and not success:
            self.log(
                f"[!] [Stage:{self.stage}] failed after {dt:.1f}s: "
                f"{err[:200]}"
            )
        return False


# =============================================================
# STRATEGY RESOLUTION
# =============================================================
_DEFAULT_STRATEGY_BY_SIZE = {
    "tiny": "fast", "small": "fast", "medium": "balanced",
    "large": "careful", "huge": "careful", "massive": "paranoid",
}
_SIZE_ORDER = ("tiny", "small", "medium", "large", "huge", "massive")


def _resolve_strategy(config: dict, apk_path: str) -> tuple[str, str]:
    try:
        size_mb = os.path.getsize(apk_path) / 1024 / 1024
    except OSError:
        return "balanced", "unknown"

    classes = (
        config.get("auto_tune", {}).get("workload_classes", {})
    ) or {}

    for name in _SIZE_ORDER:
        cls = classes.get(name) or {}
        max_mb = cls.get("max_size_mb", 99999)
        if size_mb <= max_mb:
            strategy = cls.get(
                "strategy",
                _DEFAULT_STRATEGY_BY_SIZE.get(name, "balanced"),
            )
            return strategy, name
    return "balanced", "massive"


def _apply_strategy(config: dict, apk_path: str, log_callback) -> str:
    strategy, size_class = _resolve_strategy(config, apk_path)
    try:
        from core.pipeline_executor import set_strategy
        set_strategy(strategy)
    except Exception as e:
        log_callback(f"[i] [Strategy] set_strategy failed: {e}")
    log_callback(f"[*] [Strategy] {strategy} (size_class={size_class})")
    return strategy


def _apply_packer_bypass(
    decompiled_dir: str,
    bypass: dict,
    log_callback,
) -> int:
    """Apply the fusion layer's BypassStrategy to the decompiled tree."""
    try:
        from patcher.packer_bypass import PackerBypassPatcher

        patcher = PackerBypassPatcher(
            decompiled_dir,
            log_callback=log_callback,
            strategy=bypass.get("strategy", "dex_plaintext"),
            shell_application=bypass.get("shell_application"),
            real_application=bypass.get("real_application"),
        )
        return patcher.patch()
    except Exception as e:
        logger.warning("Packer bypass failed: %s", e)
        log_callback(f"[!] [Bypass] {e}")
        return 0


def _try_unpack(
    apk_path: str,
    package_name: str,
    config: dict,
    unpack_enabled: bool | None,
    unpack_device: str | None,
    log_callback,
) -> str:
    """Attempt a runtime unpack when the payload is encrypted.

    Returns the (possibly repacked) APK path to continue with. On any failure
    or when disabled, returns the original ``apk_path`` unchanged — the
    caller keeps the honest UNPACK_REQUIRED behaviour downstream.
    """
    if unpack_enabled is False:
        return apk_path

    unpack_cfg = config.get("unpacker", {}) if isinstance(config, dict) else {}
    if unpack_enabled is None and not unpack_cfg.get("enabled", True):
        return apk_path

    try:
        from unpacker import UnpackConfig, unpack_apk
    except ImportError as e:
        log_callback(f"[i] [Unpack] module unavailable ({e})")
        return apk_path

    cfg = UnpackConfig.from_config_dict(unpack_cfg)
    if unpack_device:
        cfg.device = unpack_device
    if package_name:
        cfg.package = package_name

    try:
        result = unpack_apk(
            apk_path, package=package_name or cfg.package,
            config=cfg, log_callback=log_callback,
        )
    except Exception as e:
        log_callback(f"[!] [Unpack] error: {e}")
        logger.warning("Unpack failed: %s", e)
        return apk_path

    if result.success and result.repacked_apk:
        log_callback(
            f"[✔] [Unpack] recovered {result.dex_count} dex "
            f"({result.strategy_used}) — continuing on repacked APK"
        )
        return result.repacked_apk

    log_callback(
        f"[i] [Unpack] not applied: {result.error or 'no dex recovered'} "
        f"— keeping original APK"
    )
    return apk_path


# =============================================================
# SAFETY GUARD
# =============================================================
def _build_safety_guard(config: dict, log_callback, signals=None):
    from core.safety_guard import GuardLimits, SafetyGuard

    safety_cfg = config.get("auto_tune", {}).get("safety", {})

    # Reasons that must hard-abort in CLI mode (default: ram). Accept a single
    # string for convenience; an explicitly empty list disables hard abort.
    raw_abort_reasons = safety_cfg.get("cli_abort_reasons", ("ram",))
    cli_abort_reasons: tuple[str, ...]
    if isinstance(raw_abort_reasons, str):
        cli_abort_reasons = (raw_abort_reasons.strip().lower(),)
    elif isinstance(raw_abort_reasons, (list, tuple)):
        cli_abort_reasons = tuple(
            str(r).strip().lower() for r in raw_abort_reasons if str(r).strip()
        )
    else:
        cli_abort_reasons = ("ram",)

    limits = GuardLimits(
        max_ram_pct=safety_cfg.get("throttle_ram_pct", 85.0),
        max_cpu_pct=safety_cfg.get("throttle_cpu_pct", 98.0),
        min_disk_free_pct=safety_cfg.get("reserve_disk_pct", 10.0),
        max_temp_celsius=safety_cfg.get("throttle_temp_celsius", 85.0),
        check_interval_sec=safety_cfg.get("check_interval_sec", 5.0),
        cpu_measurement=safety_cfg.get("cpu_measurement", "external"),
        enabled=safety_cfg.get("enabled", True),
        reset_after_ok_checks=int(
            safety_cfg.get("reset_after_ok_checks", 3)
        ),
        cli_mode_action=safety_cfg.get("cli_mode_action", "mute"),
        cli_abort_reasons=cli_abort_reasons,
    )

    if limits.max_cpu_pct < 95:
        log_callback(
            f"[!] [Safety] throttle_cpu_pct={limits.max_cpu_pct} <95 — "
            f"prone to false positives on Windows (Defender scans APK). "
            f"Recommended >=98 + Defender exclusion."
        )

    log_callback(
        f"[i] [Safety] Limits: CPU>{limits.max_cpu_pct}%, "
        f"RAM>{limits.max_ram_pct}%, Disk<{limits.min_disk_free_pct}%, "
        f"interval={limits.check_interval_sec}s, "
        f"reset_ok={limits.reset_after_ok_checks}, "
        f"cli={limits.cli_mode_action}, "
        f"abort_on={','.join(limits.cli_abort_reasons) or '-'}, "
        f"enabled={limits.enabled}"
    )

    prompt_after_n = int(safety_cfg.get("prompt_after_n_violations", 5))
    threshold_raise = float(safety_cfg.get("threshold_raise_pct", 5.0))
    prompt_timeout = float(safety_cfg.get("prompt_timeout_sec", 60.0))

    state = {"throttled": False, "throttle_factor": 1.0, "last_reason": ""}

    def _on_violation(reason: str, details: dict) -> None:
        backoff = safety_cfg.get("backoff_factor", 0.5)
        state["throttled"] = True
        state["throttle_factor"] = backoff
        state["last_reason"] = reason
        log_callback(
            f"[!] [Safety] {reason.upper()} exceeded threshold "
            f"→ throttling down to {backoff*100:.0f}%"
        )

    def _on_mute(reason: str) -> None:
        state["throttled"] = False
        state["throttle_factor"] = 1.0
        state["last_reason"] = ""
        log_callback(
            f"[i] [Safety] Reset throttle — using full resources "
            f"({reason} muted)"
        )

    def _on_prompt(reason: str, details: dict, count: int) -> bool:
        if signals is None:
            log_callback(
                f"[!] [Safety] No GUI — auto-continue "
                f"(violation #{count})"
            )
            return True

        import threading
        event = threading.Event()
        result = {"continue": True}

        def _set_result(user_continue: bool) -> None:
            result["continue"] = user_continue
            event.set()

        try:
            signals.safety_prompt.emit(reason, details, count, _set_result)
        except Exception as e:
            log_callback(f"[!] [Safety] Failed to emit prompt: {e}")
            return True

        if not event.wait(timeout=prompt_timeout):
            log_callback(
                f"[!] [Safety] No response after "
                f"{prompt_timeout:.0f}s → auto-continue"
            )
            return True
        return result["continue"]

    guard = SafetyGuard(
        limits=limits,
        on_violation=_on_violation,
        on_prompt=_on_prompt if signals is not None else None,
        on_mute=_on_mute,
        prompt_after_n_violations=prompt_after_n,
        threshold_raise_pct=threshold_raise,
        log_callback=log_callback,
    )
    return guard, state


def _check_safety_abort(guard, log_callback) -> None:
    if guard is not None and getattr(guard, "abort_flag", False):
        log_callback(
            "[!] Pipeline aborted by SafetyGuard "
            "(RAM pressure or user request)"
        )
        raise RuntimeError("Pipeline aborted by SafetyGuard")


# =============================================================
# MAIN PIPELINE
# =============================================================
def run_pipeline(
    apk_path: str,
    mode: str = "all",
    log_callback=print,
    *,
    key_type: str = "testkey",
    forced_package_id: int | None = None,
    fast_mode: bool | None = None,
    use_gda: bool | None = None,
    apktool_jobs: int | None = None,
    apktool_memory: str | None = None,
    keep_workspace: bool | None = None,
    clone_package: str | None = None,
    hex_patch_file: str | None = None,
    signals=None,
    force_reanalyze: bool = False,
    config: dict | None = None,
    unpack_enabled: bool | None = None,
    unpack_device: str | None = None,
    **kwargs,
) -> tuple[bool, str | None, dict]:
    """
    Pipeline chính. Wrap body trong trace_context để mọi log/metric/
    history trong cùng 1 run có chung trace_id.

    v3.6: `hex_patch_file` — LP-format hex patch file, apply sau
    recompile và trước sign.
    """
    _setup_environment()

    if config is None:
        config = load_config(apk_path=apk_path, mode=mode)

    logger_inst = setup_logging(config)
    _log = log_callback

    with trace_context() as trace_id:
        return _run_pipeline_body(
            apk_path=apk_path,
            mode=mode,
            _log=_log,
            logger=logger_inst,
            key_type=key_type,
            forced_package_id=forced_package_id,
            fast_mode=fast_mode,
            use_gda=use_gda,
            apktool_jobs=apktool_jobs,
            apktool_memory=apktool_memory,
            keep_workspace=keep_workspace,
            clone_package=clone_package,
            hex_patch_file=hex_patch_file,
            signals=signals,
            force_reanalyze=force_reanalyze,
            config=config,
            trace_id=trace_id,
            unpack_enabled=unpack_enabled,
            unpack_device=unpack_device,
        )


def _run_pipeline_body(
    *,
    apk_path: str,
    mode: str,
    _log,
    logger,
    key_type: str,
    forced_package_id: int | None,
    fast_mode: bool | None,
    use_gda: bool | None,
    apktool_jobs: int | None,
    apktool_memory: str | None,
    keep_workspace: bool | None,
    clone_package: str | None,
    hex_patch_file: str | None,
    signals,
    force_reanalyze: bool,
    config: dict,
    trace_id: str,
    unpack_enabled: bool | None,
    unpack_device: str | None,
) -> tuple[bool, str | None, dict]:
    """Body thực sự của pipeline — chạy trong trace_context."""
    t0 = time.monotonic()

    _log(f"[*] [tid:{trace_id}] ========== Lucky Patcher PC — Pipeline Start ==========")
    _log(f"[*] Input: {os.path.basename(apk_path)}")

    tune_info = config.get("_tune_result", {})
    if tune_info:
        _log(f"[*] Tune mode: {tune_info.get('mode', '?')}")

    # ---- BƯỚC 0: Normalize ----
    _emit_step(signals, "Normalizing input...", 2, _log)
    try:
        apk_path = normalize_input(apk_path, config, _log)
    except ValueError as e:
        _log(f"[!] Invalid input: {e}")
        logger.error("Input normalization failed: %s", e)
        _record_metric(apk_path, mode, False, time.monotonic() - t0,
                       error=str(e))
        if signals:
            with contextlib.suppress(Exception):
                signals.finished.emit(False, "")
        return False, None, {}

    _log(f"[*] Processing: {os.path.basename(apk_path)}")

    # ---- Parse modes ----
    modes = (
        mode[6:].split(",") if mode.startswith("multi:")
        else [m.strip() for m in mode.split(",") if m.strip()]
    )
    if not modes:
        _log("[!] No modes selected")
        _record_metric(apk_path, mode, False,
                       time.monotonic() - t0, error="No modes")
        if signals:
            with contextlib.suppress(Exception):
                signals.finished.emit(False, "")
        return False, None, {}

    from core.mode_registry import MODE_MAP
    from core.plugin_manager import PluginManager

    plugin_manager = PluginManager()
    all_modes = {**MODE_MAP, **plugin_manager.get_all_modes()}
    mapped_modes = [all_modes.get(m, m) for m in modes]
    _log(f"[*] Mapped modes: {mapped_modes}")

    if forced_package_id is not None and not (
        isinstance(forced_package_id, int)
        and 1 <= forced_package_id <= 127
    ):
        _log(f"[!] forced_package_id={forced_package_id} invalid")
        forced_package_id = None

    # ---- Resolve auto values ----
    pipe_cfg = config.get("pipeline", {})

    if apktool_jobs is None:
        v = pipe_cfg.get("apktool_jobs", "auto")
        apktool_jobs = (
            v if isinstance(v, int)
            else max(1, (os.cpu_count() or 4) - 1)
        )

    if apktool_memory is None:
        v = pipe_cfg.get("apktool_memory", "4096m")
        apktool_memory = v if isinstance(v, str) else "4096m"

    if fast_mode is None:
        fast_mode = pipe_cfg.get("fast_mode", False)
        fast_mode = fast_mode if isinstance(fast_mode, bool) else False

    if use_gda is None:
        use_gda = pipe_cfg.get("use_gda", False)
        use_gda = use_gda if isinstance(use_gda, bool) else False

    if keep_workspace is None:
        keep_workspace = pipe_cfg.get("keep_workspace", True)

    # ---- STRATEGY ----
    strategy = _apply_strategy(config, apk_path, _log)

    # ============================================================
    # ANALYZE
    # ============================================================
    _emit_step(signals, "Analyzing APK...", 10, _log)
    app_name = ""
    package_name = ""
    app_version = ""
    app_version_code = ""
    packer_bypass: dict | None = None
    limitations: list[str] = []
    with _StageTimer(apk_path, mode, "analyze", _log):
        try:
            from scanner.analyzer import AppDeepAnalyzer
            analyzer = AppDeepAnalyzer(apk_path)
            analyzer.analyze(force_reanalyze=force_reanalyze)
            summary = analyzer.get_summary() or {}

            app_name = _coerce_str(summary.get("app_name"))
            package_name = _coerce_str(summary.get("package"))
            app_version = _coerce_str(summary.get("version"))
            app_version_code = _coerce_str(summary.get("version_code"))

            if app_name:
                _log(f"[*] App: {app_name}")
            if package_name:
                _log(f"[*] Package: {package_name}")
            _log(f"[*] Analysis: {analyzer.get_colors()}")

            # Server/native checks that client patching cannot satisfy —
            # Report+Warn, surfaced up front but never blocking.
            limitations = list(getattr(analyzer, "limitations", []) or [])
            for lim in limitations:
                _log(f"[!] [limit] {lim}")

            packer = getattr(analyzer, "packer_info", None)
            if isinstance(packer, dict) and not packer.get("patchable", True):
                _log(
                    f"[!] Packer detected: {packer.get('name', '?')} "
                    f"({packer.get('confidence', '?')} confidence) — "
                    f"patching license/iap/ads may patch 0 files "
                    f"(silent fail)"
                )
                packer_strategy = packer.get("strategy")
                if packer_strategy:
                    _log(f"[!] Bypass strategy: {packer_strategy}")
                rationale = packer.get("rationale")
                if rationale:
                    _log(f"[i] {rationale}")
            elif isinstance(packer, dict) and packer.get("name"):
                packer_strategy = packer.get("strategy")
                if packer_strategy and packer_strategy != "dex_plaintext":
                    _log(
                        f"[*] Packer shell: {packer.get('name', '?')} — "
                        f"strategy {packer_strategy} (code still readable)"
                    )
            if isinstance(packer, dict):
                packer_bypass = {
                    "strategy": packer.get("strategy", "dex_plaintext"),
                    "shell_application": None,
                    "real_application": None,
                }
        except Exception as e:
            _log(f"[i] Analysis failed (continuing): {e}")
            logger.warning("Analysis failed: %s", e)

    # ============================================================
    # UNPACK (encrypted payload → runtime dex dump + repack)
    # ============================================================
    # Only meaningful when the fusion layer said the payload is encrypted.
    # On success we swap in the repacked (plaintext) APK and re-analyze so
    # downstream patching sees readable code; otherwise we keep the original
    # and let the packer_bypass UNPACK_REQUIRED path report honestly.
    _strategy = (packer_bypass or {}).get("strategy")
    if _strategy == "unpack_required":
        with _StageTimer(apk_path, mode, "unpack", _log):
            new_apk = _try_unpack(
                apk_path, package_name, config,
                unpack_enabled, unpack_device, _log,
            )
        if new_apk and new_apk != apk_path:
            apk_path = new_apk
            _log(f"[*] [Unpack] Switched to repacked APK: {apk_path}")
            # Re-analyze the now-plaintext APK so strategy/colors reflect it.
            with _StageTimer(apk_path, mode, "analyze", _log):
                try:
                    from scanner.analyzer import AppDeepAnalyzer
                    analyzer = AppDeepAnalyzer(apk_path)
                    analyzer.analyze(force_reanalyze=True)
                    summary = analyzer.get_summary() or {}
                    package_name = _coerce_str(
                        summary.get("package")
                    ) or package_name
                    packer = getattr(analyzer, "packer_info", None)
                    if isinstance(packer, dict):
                        packer_bypass = {
                            "strategy": packer.get(
                                "strategy", "dex_plaintext"
                            ),
                            "shell_application": None,
                            "real_application": None,
                        }
                    _log(
                        f"[✔] [Unpack] Re-analysis: strategy="
                        f"{(packer_bypass or {}).get('strategy')}"
                    )
                except Exception as e:
                    _log(f"[i] [Unpack] Re-analysis skipped: {e}")
                    logger.warning("Post-unpack re-analysis failed: %s", e)

    # ============================================================
    # WORKSPACE
    # ============================================================
    base_dir = Path(__file__).resolve().parent.parent / "workspace"
    decompiled_dir = str(base_dir / "decompiled")
    pkg_folder = _sanitize_folder_name(
        package_name or Path(apk_path).stem
    )
    output_dir = str(base_dir / "output" / pkg_folder)
    base_dir.mkdir(parents=True, exist_ok=True)
    os.makedirs(decompiled_dir, exist_ok=True)
    os.makedirs(output_dir, exist_ok=True)
    _log(f"[*] Output dir: {output_dir}")

    # AIDL proxy
    aidl_proxy_dir = _generate_aidl_proxy_if_needed(
        mapped_modes=mapped_modes, base_dir=base_dir,
        pkg_folder=pkg_folder, log_callback=_log,
    )
    if aidl_proxy_dir:
        _log(f"[*] AIDL proxy dir: {aidl_proxy_dir}")
        # Register it so the ``aidl_proxy`` mode actually injects the generated
        # BillingService proxy (previously the dir was generated but orphaned).
        # AIDLProxyPatcher copies proxy_source_dir's *contents* under
        # decompiled/smali, so point it at the generated ``smali`` subdir
        # (not the root, which would double-nest smali/ and drag in the
        # manifest/README).
        try:
            from core.pipeline_executor import set_aidl_proxy_dir

            proxy_src = os.path.join(aidl_proxy_dir, "smali")
            set_aidl_proxy_dir(
                proxy_src if os.path.isdir(proxy_src) else aidl_proxy_dir
            )
        except Exception as e:  # pragma: no cover - defensive
            logger.debug("set_aidl_proxy_dir failed: %s", e)

    # ---- SafetyGuard ----
    guard = None
    guard_state = None
    auto_tune_on = config.get("auto_tune", {}).get("enabled", True)
    safety_on = (
        config.get("auto_tune", {}).get("safety", {}).get("enabled", True)
    )

    if auto_tune_on and safety_on:
        try:
            guard, guard_state = _build_safety_guard(
                config, _log, signals=signals
            )
            guard.start()
        except Exception as e:
            logger.debug("SafetyGuard setup failed: %s", e)
            guard = None
    else:
        _log(
            f"[i] [Safety] Disabled "
            f"(auto_tune={auto_tune_on}, safety={safety_on})"
        )

    gc_was_enabled = gc.isenabled()
    if config.get("pipeline", {}).get("gc_control", True):
        gc.disable()

    try:
        from core.apk_utils import (
            SmaliAssemblyError,
            decompile_apk,
            recompile_apk,
            sign_apk,
        )
        from core.device_bridge import install_apk
        from core.patch_history import PatchHistory
        from core.pipeline_executor import execute_modes, set_file_cache
        from core.smali_utils import FileContentCache
        from patcher.watermarker import Watermarker

        # ---- GDA ----
        if use_gda:
            _check_safety_abort(guard, _log)
            _emit_step(signals, "Analyzing GDA...", 5, _log)
            with _StageTimer(apk_path, mode, "gda", _log):
                try:
                    from scanner.gda_analyzer import GDAAnalyzer
                    GDAAnalyzer().analyze(apk_path)
                except Exception as e:
                    _log(f"[i] [GDA] Skipped: {e}")
                    logger.warning("GDA pre-analysis failed: %s", e)

        # ============================================================
        # Decompile
        # ============================================================
        needs_resources = any(
            m in mapped_modes for m in
            ("change_perms", "resign", "ads", "ads_full_offline",
             "ads_offline", "ads_other",
             # Manifest editors must run with decoded resources.
             "debug_debuggable", "backup_enable", "net_cleartext",
             "strip_dangerous_perms")
        )
        use_no_res = not needs_resources

        _check_safety_abort(guard, _log)
        _emit_step(signals, "Decompiling APK...", 15, _log)

        effective_jobs = apktool_jobs
        if guard_state and guard_state["throttled"]:
            factor = guard_state.get("throttle_factor", 1.0)
            effective_jobs = max(1, int(apktool_jobs * factor))
            _log(
                f"[i] [Safety] Throttle → jobs {apktool_jobs} "
                f"→ {effective_jobs}"
            )

        # Build is a different workload from decode: smaling mixes CPU with
        # first-touch reads, so give it 2x CPU (verified faster: 301.9s ->
        # 242.9s mean on 4 cores). SafetyGuard throttling still applies.
        recompile_jobs = min(
            16, max(4, (os.cpu_count() or 4) * 2)
        )
        if guard_state and guard_state["throttled"]:
            recompile_jobs = max(
                1,
                int(
                    recompile_jobs
                    * guard_state.get("throttle_factor", 1.0)
                ),
            )

        with _StageTimer(apk_path, mode, "decompile", _log):
            decompile_apk(
                apk_path, decompiled_dir,
                force=False, no_res=use_no_res,
                jobs=effective_jobs, max_memory=apktool_memory,
                log_callback=_log,
            )
        _emit_step(signals, "Decompile xong", 40, _log)

        # ---- Packer bypass (act on the fusion strategy) ----
        if packer_bypass and packer_bypass.get("strategy") not in (
            None, "", "dex_plaintext",
        ):
            with _StageTimer(apk_path, mode, "packer_bypass", _log):
                _apply_packer_bypass(decompiled_dir, packer_bypass, _log)

        # ---- Patch ----
        _check_safety_abort(guard, _log)
        file_cache = FileContentCache(
            decompiled_dir, log_callback=_log,
        )
        set_file_cache(file_cache)

        ad_activities: list[str] = []
        try:
            from scanner.ad_scanner import AdScanner
            ad_activities, _ = AdScanner(apk_path).scan_manifest()
        except Exception as e:
            logger.warning("Ad scan failed: %s", e)

        _emit_step(
            signals,
            f"Patching {len(mapped_modes)} mode(s)...",
            45, _log,
        )
        with _StageTimer(apk_path, mode, "patch", _log):
            patches_applied, patch_reports = execute_modes(
                mapped_modes, decompiled_dir, ad_activities,
                apk_path, _log, signals,
                strategy=strategy,
                limitations=limitations,
            )

        _emit_step(signals, "Writing changes...", 65, _log)
        file_cache.flush(_log)

        # ---- Watermark SAU flush ----
        if patches_applied:
            _check_safety_abort(guard, _log)
            _emit_step(signals, "Adding watermark...", 70, _log)
            with _StageTimer(apk_path, mode, "watermark", _log):
                try:
                    from scanner.analyzer import _ANALYZER_CACHE_VERSION

                    Watermarker.add_watermark(
                        decompiled_dir, patches_applied, apk_path,
                        package=package_name or None,
                        version_code=app_version_code or None,
                        version_name=app_version or None,
                        analyzer_version=_ANALYZER_CACHE_VERSION,
                    )
                except Exception as e:
                    logger.warning("Watermark failed: %s", e)

        # ============================================================
        # Recompile
        # ============================================================
        _check_safety_abort(guard, _log)
        _emit_step(signals, "Recompiling APK...", 75, _log)
        patched_apk = os.path.join(output_dir, "patched.apk")

        with _StageTimer(apk_path, mode, "recompile", _log):
            try:
                recompile_apk(
                    decompiled_dir, patched_apk,
                    forced_package_id=forced_package_id,
                    log_callback=_log,
                    verify=True,
                    input_apk_for_delta=apk_path,
                    jobs=recompile_jobs,
                )
            except SmaliAssemblyError as smali_err:
                _log(f"[!] {smali_err}")
                _log(
                    "[!] Skipping resource retry: smali errors come from the "
                    "patcher, re-decompiling will not fix them"
                )
                raise
            except RuntimeError as recompile_err:
                if use_no_res:
                    _log(
                        f"[!] Recompile failed ({recompile_err}) — "
                        f"retrying with no_res=False"
                    )
                    _emit_step(
                        signals, "Retrying decompile with resources...",
                        60, _log,
                    )
                    with _StageTimer(
                        apk_path, mode, "decompile-retry", _log
                    ):
                        decompile_apk(
                            apk_path, decompiled_dir,
                            force=True, no_res=False,
                            jobs=effective_jobs,
                            max_memory=apktool_memory,
                            log_callback=_log,
                        )
                    file_cache = FileContentCache(
                        decompiled_dir, log_callback=_log
                    )
                    set_file_cache(file_cache)
                    patches_applied, patch_reports = execute_modes(
                        mapped_modes, decompiled_dir, ad_activities,
                        apk_path, _log, signals, strategy=strategy,
                        limitations=limitations,
                    )
                    file_cache.flush(_log)
                    recompile_apk(
                        decompiled_dir, patched_apk,
                        forced_package_id=forced_package_id,
                        log_callback=_log,
                        verify=True,
                        input_apk_for_delta=apk_path,
                        jobs=recompile_jobs,
                    )
                else:
                    raise

        _emit_step(signals, "Recompile xong", 86, _log)
        # RAM hard-abort (or user abort) can land while apktool is running;
        # never spend minutes signing an artifact we are about to discard.
        _check_safety_abort(guard, _log)

        # ============================================================
        # HEX PATCH — apply LP-format hex patches (post-recompile)
        # ============================================================
        if hex_patch_file:
            _check_safety_abort(guard, _log)
            _emit_step(signals, "Applying hex patches...", 88, _log)
            with _StageTimer(apk_path, mode, "hex_patch", _log):
                hex_ops = _apply_hex_patch_if_needed(
                    hex_patch_file=hex_patch_file,
                    apk_path=patched_apk,
                    log_callback=_log,
                )
            if hex_ops > 0:
                _log(f"[✔] [HexPatcher] Applied {hex_ops} op(s)")

        # ============================================================
        # Sign → Rename → Cleanup
        # ============================================================
        _emit_step(signals, "Signing APK...", 92, _log)
        with _StageTimer(apk_path, mode, "sign", _log):
            signed_apk = sign_apk(
                patched_apk, key_type=key_type, log_callback=_log
            )

        new_filename = build_output_filename(
            package_name=package_name,
            mapped_modes=mapped_modes,
            fallback_stem=Path(apk_path).stem,
        )
        final_apk = os.path.join(output_dir, new_filename)
        _log(f"[*] Renaming → {new_filename}")

        if os.path.abspath(signed_apk) != os.path.abspath(final_apk):
            if os.path.exists(final_apk):
                with contextlib.suppress(OSError):
                    os.remove(final_apk)
            os.replace(signed_apk, final_apk)

        _cleanup_intermediates(
            output_dir=output_dir, keep=final_apk,
            log_callback=_log,
        )

        # ---- ADB install ----
        _emit_step(signals, "Installing via ADB (optional)...", 96, _log)
        with _StageTimer(apk_path, mode, "install", _log):
            try:
                install_apk(final_apk)
                _log("[✔] [ADB] Installed on device")
            except Exception as e:
                _log(f"[i] [ADB] Install skipped: {e}")
                logger.info("ADB install skipped: %s", e)

        # ---- History ----
        _emit_step(signals, "Saving history...", 98, _log)
        try:
            PatchHistory().add_record(
                apk_path, mode, True, final_apk, patches_applied,
                trace_id=trace_id,
            )
        except Exception as e:
            logger.warning("History save failed: %s", e)

        # ---- Tổng kết ----
        elapsed = time.monotonic() - t0
        if patches_applied:
            summary = (
                f"{len(patches_applied)} mode(s) applied: "
                f"{', '.join(patches_applied)}"
            )
        else:
            summary = "no patches"

        _emit_step(
            signals, f"Completed in {elapsed:.1f}s", 100, _log
        )
        _log(f"[✔] Output: {final_apk}")
        _log(f"[✔] Done in {elapsed:.1f}s — {summary}")

        _record_metric(
            apk_path, mode, True, elapsed,
            patches=len(patches_applied),
        )

        if signals:
            with contextlib.suppress(Exception):
                signals.finished.emit(True, final_apk)

        return True, final_apk, patch_reports

    except RuntimeError as e:
        elapsed = time.monotonic() - t0
        if "aborted by user" in str(e):
            _log(f"[!] Pipeline stopped by user after {elapsed:.1f}s")
        else:
            _log(f"[!] Pipeline failed: {e}")
            logger.exception("Pipeline crashed")

        try:
            from core.patch_history import PatchHistory
            PatchHistory().add_record(
                apk_path, mode, False, "", [], trace_id=trace_id,
            )
        except Exception:
            pass

        _record_metric(apk_path, mode, False, elapsed, error=str(e))

        if signals:
            with contextlib.suppress(Exception):
                signals.finished.emit(False, "")

        return False, None, {}

    except Exception as e:
        elapsed = time.monotonic() - t0
        _log(f"[!] Pipeline failed: {e}")
        logger.exception("Pipeline crashed")
        traceback.print_exc()

        try:
            from core.patch_history import PatchHistory
            PatchHistory().add_record(
                apk_path, mode, False, "", [], trace_id=trace_id,
            )
        except Exception:
            pass

        _record_metric(apk_path, mode, False, elapsed, error=str(e))

        if signals:
            with contextlib.suppress(Exception):
                signals.finished.emit(False, "")

        return False, None, {}

    finally:
        if guard:
            with contextlib.suppress(Exception):
                guard.stop()

        if gc_was_enabled:
            gc.enable()
            _log("[*] [GC] Re-enabled")

        if not keep_workspace:
            shutil.rmtree(decompiled_dir, ignore_errors=True)
            _log("[*] Workspace cleaned")
        else:
            _log(f"[*] Workspace: {decompiled_dir}")


# =============================================================
# CLI
# =============================================================
def main() -> int:
    _setup_environment()

    parser = argparse.ArgumentParser(
        prog="lp-pc-suite",
        description="Lucky Patcher PC — APK patcher (production-ready)",
    )
    parser.add_argument("apk", nargs="?")
    parser.add_argument("--mode", default="all")
    parser.add_argument("--config")
    parser.add_argument("--custom-patch")
    parser.add_argument(
        "--key-type",
        choices=["testkey", "platform", "media", "shared"],
        default="testkey",
    )
    parser.add_argument("--forced-package-id", type=int)
    parser.add_argument("--fast", action="store_true")
    parser.add_argument("--no-fast", action="store_true")
    parser.add_argument("--gda", action="store_true")
    parser.add_argument("--apktool-jobs", type=int)
    parser.add_argument("--apktool-memory")
    parser.add_argument("--clean", action="store_true")
    parser.add_argument("--clone-package")
    parser.add_argument("--force-reanalyze", action="store_true")
    parser.add_argument("--verbose", "-v", action="store_true")
    parser.add_argument(
        "--no-tune", action="store_true",
        help="Disable all auto_tune (including safety guard)",
    )
    parser.add_argument(
        "--no-safety", action="store_true",
        help="Disable SafetyGuard (auto_tune for jobs/memory is kept)",
    )
    parser.add_argument(
        "--trace-id",
        help="Override trace_id (default: auto-gen 8-char hex)",
    )
    parser.add_argument(
        "--hex-patch", dest="hex_patch_file", default=None,
        help=(
            "Path to an LP-format hex patch file. Applied after "
            "recompile, before signing. Supports `**`/`??` wildcards."
        ),
    )
    parser.add_argument(
        "--unpack", dest="unpack_enabled", action="store_true", default=None,
        help=(
            "Force a runtime unpack (Frida dex dump + repack) when the "
            "payload is encrypted (PairIP/Tencent/360). Requires a device."
        ),
    )
    parser.add_argument(
        "--no-unpack", dest="unpack_enabled", action="store_false",
        help="Disable automatic runtime unpacking.",
    )
    parser.add_argument(
        "--unpack-device", dest="unpack_device", default=None,
        help="ADB/Frida device serial to unpack on (default: auto).",
    )
    parser.add_argument(
        "--no-tool-download", action="store_true",
        help="Do not auto-download missing Java tools (apktool/smali/...).",
    )

    args = parser.parse_args()

    if not args.apk:
        parser.print_help()
        return 1

    if not args.no_tool_download:
        from core.tool_setup import ensure_tools, failed_tools

        result = ensure_tools(log=print)
        failed = failed_tools(result)
        if failed:
            print(
                "[!] Missing tools: " + ", ".join(failed),
                file=sys.stderr,
            )
            print(
                "[!] Run: python tools/scripts/fetch_tools.py",
                file=sys.stderr,
            )
            return 1

    if args.custom_patch:
        os.environ["LP_CUSTOM_PATCH"] = args.custom_patch

    if args.trace_id:
        os.environ["LP_TRACE_ID"] = args.trace_id

    config = load_config(args.config, apk_path=args.apk, mode=args.mode)

    if args.no_tune:
        config.setdefault("auto_tune", {})["enabled"] = False

    if args.no_safety:
        config.setdefault("auto_tune", {}) \
              .setdefault("safety", {})["enabled"] = False
        print("[i] SafetyGuard disabled via --no-safety")

    if args.verbose:
        config.setdefault("logging", {})["level"] = "DEBUG"

    fast_mode = None
    if args.fast:
        fast_mode = True
    elif args.no_fast:
        fast_mode = False

    use_gda = True if args.gda else None
    keep_workspace = False if args.clean else None

    ok, _, _ = run_pipeline(
        args.apk, mode=args.mode, key_type=args.key_type,
        forced_package_id=args.forced_package_id,
        fast_mode=fast_mode, use_gda=use_gda,
        apktool_jobs=args.apktool_jobs,
        apktool_memory=args.apktool_memory,
        keep_workspace=keep_workspace,
        clone_package=args.clone_package,
        hex_patch_file=args.hex_patch_file,
        force_reanalyze=args.force_reanalyze,
        config=config,
        unpack_enabled=args.unpack_enabled,
        unpack_device=args.unpack_device,
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
