"""
Pipeline executor — ThreadPool (I/O bound, không cần spawn).

v3 (2026) — trace_id propagation:
  - `submit_with_context` cho ThreadPool → worker thread kế thừa
    trace_id từ main thread (contextvars.copy_context).
  - Log header emit `[tid:xxx]` prefix.
  - Per-mode timing giữ nguyên.

v2 fixes:
  - Adaptive strategy (fast/balanced/careful/paranoid).
  - Per-mode timing metric.
"""
from __future__ import annotations

import contextlib
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from core.lazy_loader import get_patcher_class
from core.mode_registry import get_mode_group
from core.trace_context import (
    get_trace_id,
    prefix_with_trace,
    submit_with_context,
)

logger = logging.getLogger(__name__)

# Module-level state (giữ backward compat với caller cũ)
file_cache = None
_strategy = "balanced"
# Auto-generated AIDL proxy dir (from main._generate_aidl_proxy_if_needed).
# Consumed by the ``aidl_proxy`` mode so the generated BillingService proxy is
# actually injected into the target app (previously it was orphaned on disk).
_aidl_proxy_dir: str | None = None


def set_file_cache(cache):
    global file_cache
    file_cache = cache


def get_file_cache():
    """Return the active FileContentCache (or None when unset)."""
    return file_cache


def set_aidl_proxy_dir(path: str | None) -> None:
    """Register the auto-generated AIDL proxy source dir for ``aidl_proxy``."""
    global _aidl_proxy_dir
    _aidl_proxy_dir = path or None


def get_aidl_proxy_dir() -> str | None:
    """Return the active AIDL proxy source dir (or None when unset)."""
    return _aidl_proxy_dir


def set_strategy(strategy: str) -> None:
    """Set runtime strategy — ảnh hưởng patcher behavior."""
    global _strategy
    _strategy = strategy or "balanced"
    # Bridge sang env var cho patchers đọc (loose coupling)
    os.environ["LP_STRATEGY"] = _strategy
    if _strategy in ("careful", "paranoid"):
        os.environ["LP_IAP_FULL_SCAN"] = "1"
        logger.info(
            "Strategy=%s → forcing FULL scan for IAPSmali", _strategy
        )


def get_strategy() -> str:
    return _strategy


# ============================================================
# PROCESS ONE MODE
# ============================================================
def process_mode(mode_name, decompiled_dir, ad_activities,
                 apk_path, log_callback, limitations=None):
    global file_cache
    result = {'patched': False, 'label': '', 'report': None,
              'duration': 0.0, 'limitations': list(limitations or [])}
    # Report+Warn: surface unpatchable (server/native) limits up front, but
    # never gate the pipeline — every selected patch still runs.
    for lim in result['limitations']:
        with contextlib.suppress(Exception):
            log_callback(prefix_with_trace(f"[i] [limit] {lim}"))
    t0 = time.monotonic()
    try:
        patcher_cls = get_patcher_class(mode_name)
        if patcher_cls is None:
            # Fallback: các mode không cần patcher
            if mode_name == 'save_purchase':
                from patcher.iap_manager import IAPManager
                IAPManager().save_for_restore_enabled = True
                result['patched'] = True
                result['label'] = "Save purchase enabled"
            elif mode_name == 'auto_repeat':
                from patcher.iap_manager import IAPManager
                IAPManager().auto_repeat_enabled = True
                result['patched'] = True
                result['label'] = "Auto-repeat enabled"
            elif mode_name == 'clone':
                from patcher.app_cloner import AppCloner
                new_pkg = (
                    os.path.basename(apk_path).replace('.apk', '.clone')
                    if apk_path else 'cloned.app'
                )
                AppCloner(apk_path, new_pkg).clone()
                result['patched'] = True
                result['label'] = f"Cloned to {new_pkg}"
            elif mode_name == 'backup':
                import shutil
                backup_dir = os.path.join(
                    os.path.dirname(os.path.dirname(
                        os.path.abspath(__file__)
                    )),
                    'workspace', 'backups',
                )
                os.makedirs(backup_dir, exist_ok=True)
                shutil.copy2(
                    apk_path,
                    os.path.join(backup_dir, os.path.basename(apk_path)),
                )
                result['patched'] = True
                result['label'] = "Backup created"
            elif mode_name in ('modded_play', 'fake_pkg', 'install_dir', 'hosts_block'):
                # fake_pkg/install_dir/hosts_block load via lazy_loader; modded_play is N/A on PC (needs root) — degrade gracefully, never crash
                if mode_name == 'modded_play':
                    with contextlib.suppress(Exception):
                        log_callback("[i] [modded_play] Modded Play Store requires root — N/A on PC; use iap:dex/proxy instead")
                    result['patched'] = False
                    result['label'] = "Modded Play N/A on PC (use iap:dex)"
                else:
                    result['patched'] = False
                    result['label'] = f"Mode {mode_name} not loaded"
            result['duration'] = time.monotonic() - t0
            return result

        # Khởi tạo patcher với file_cache
        kwargs = {'file_cache': file_cache} if file_cache else {}
        # IAPBypass defaults to proxy mode; the UI/CLI distinction between
        # iap:dex ("Reassembly Dex") and iap:proxy must be honored.
        if mode_name == 'iap_dex':
            kwargs['mode'] = 'dex'
        elif mode_name == 'iap_proxy':
            kwargs['mode'] = 'proxy'
        # AIDLProxyPatcher needs the generated proxy source dir; without it the
        # patcher would raise (missing required arg) and the generated proxy
        # would never be injected. Fall back to "" (patcher no-ops gracefully).
        if mode_name == 'aidl_proxy':
            kwargs['proxy_source_dir'] = _aidl_proxy_dir or ""
        patcher = patcher_cls(
            decompiled_dir, log_callback=log_callback, **kwargs
        )

        # Gọi phương thức patch. IAPBypass defines both patch() and
        # execute_with_report(); prefer the report API so the per-mode
        # metrics survive into the pipeline summary.
        if mode_name == 'ads':
            cnt = patcher.remove_activities(ad_activities)
        elif mode_name in ('iap_dex', 'iap_proxy') and hasattr(
            patcher, 'execute_with_report'
        ):
            result['report'] = patcher.execute_with_report()
            cnt = result['report'].get('total_patched', 0)
        elif hasattr(patcher, 'patch'):
            cnt = patcher.patch()
        elif hasattr(patcher, 'patch_license_check'):
            cnt = patcher.patch_license_check()
        elif hasattr(patcher, 'execute_with_report'):
            result['report'] = patcher.execute_with_report()
            cnt = result['report'].get('total_patched', 0)
        else:
            cnt = 0

        if cnt > 0:
            result['patched'] = True
            result['label'] = (
                f"{mode_name} ({cnt} files)"
                if isinstance(cnt, int) else mode_name
            )
    except Exception as e:
        from core.failure_codes import format_failure

        log_callback(prefix_with_trace(
            f"[!] [{mode_name}] Error: {e}{format_failure(e)}"
        ))
        logger.exception("process_mode failed")
    finally:
        result['duration'] = time.monotonic() - t0
    return result


# ============================================================
# EXECUTE ALL MODES
# ============================================================
def execute_modes(mapped_modes, decompiled_dir, ad_activities,
                  apk_path, log_callback, signals=None,
                  strategy: str | None = None, limitations=None):
    """
    Run all modes. strategy optional — nếu None dùng _strategy global.

    v3: parallel worker threads propagate trace_id qua
    `submit_with_context` → log từ patcher có prefix [tid:xxx].

    limitations: server/native checks that client patching cannot satisfy.
    Surfaced once as a non-blocking Report+Warn — never gates the pipeline.
    """
    if strategy is not None:
        set_strategy(strategy)

    limitations = list(limitations or [])
    if limitations:
        log_callback(prefix_with_trace(
            f"[i] [limit] {len(limitations)} unpatchable check(s) "
            f"will remain authoritative (continuing):"
        ))
        for lim in limitations:
            log_callback(prefix_with_trace(f"[i] [limit] - {lim}"))

    # Patch-conflict analysis (LP-GUI-researched rules). Advisory only — the
    # selected patches still all run; a conflict never gates the pipeline.
    try:
        from core.patch_conflict_detector import analyze_mode_selection

        conflicts = analyze_mode_selection(list(mapped_modes))
        if conflicts:
            hard = sum(1 for c in conflicts if c.severity == "hard")
            log_callback(prefix_with_trace(
                f"[i] [conflict] {len(conflicts)} potential patch conflict(s) "
                f"({hard} hard) — reviewing, continuing anyway:"
            ))
            for c in conflicts:
                tag = "HARD" if c.severity == "hard" else "SOFT"
                log_callback(prefix_with_trace(
                    f"[i] [conflict] [{tag}] {c.message}"
                ))
    except Exception as e:  # never break the pipeline over advisory checks
        logger.debug("Conflict analysis skipped: %s", e)

    patches_applied = []
    patch_reports = {}
    total_modes = len(mapped_modes)
    completed = 0

    parallel_modes, sequential_modes = _classify_modes(mapped_modes)

    if parallel_modes:
        max_workers = min(os.cpu_count() or 4, len(parallel_modes))
        log_callback(prefix_with_trace(
            f"[*] [Executor] Parallel modes: {parallel_modes} "
            f"(workers={max_workers}, strategy={_strategy}, "
            f"trace={get_trace_id()})"
        ))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # submit_with_context copy contextvars từ caller thread
            # → worker kế thừa trace_id.
            futures = {
                submit_with_context(
                    executor,
                    process_mode, m, decompiled_dir, ad_activities,
                    apk_path, log_callback, limitations,
                ): m
                for m in parallel_modes
            }
            for future in as_completed(futures):
                mode_name = futures[future]
                try:
                    result = future.result()
                    if result['patched']:
                        patches_applied.append(result['label'])
                    if result.get('report'):
                        patch_reports[mode_name] = result['report']
                    log_callback(prefix_with_trace(
                        f"[i] [Executor] {mode_name} done "
                        f"({result['duration']:.1f}s)"
                    ))
                    completed += 1
                    if signals:
                        signals.progress.emit(completed, total_modes)
                        signals.status.emit(f"Done: {mode_name}")
                except Exception as e:
                    from core.failure_codes import format_failure

                    log_callback(prefix_with_trace(
                        f"[!] [{mode_name}] Failed: {e}{format_failure(e)}"
                    ))
                    completed += 1

    for m in sequential_modes:
        try:
            result = process_mode(
                m, decompiled_dir, ad_activities, apk_path, log_callback,
                limitations,
            )
            if result['patched']:
                patches_applied.append(result['label'])
            if result.get('report'):
                patch_reports[m] = result['report']
            log_callback(prefix_with_trace(
                f"[i] [Executor] {m} done ({result['duration']:.1f}s)"
            ))
            completed += 1
            if signals:
                signals.progress.emit(completed, total_modes)
                signals.status.emit(f"Done: {m}")
        except Exception as e:
            from core.failure_codes import format_failure

            log_callback(prefix_with_trace(
                f"[!] [{m}] Failed: {e}{format_failure(e)}"
            ))
            completed += 1

    return patches_applied, patch_reports


def _classify_modes(mapped_modes):
    parallel_modes = []
    sequential_modes = []
    used_groups = set()
    for m in mapped_modes:
        group = get_mode_group(m)
        if group and group not in used_groups:
            parallel_modes.append(m)
            used_groups.add(group)
        elif not group:
            parallel_modes.append(m)
        else:
            sequential_modes.append(m)
    return parallel_modes, sequential_modes
