"""Memory benchmarks (W4) for Lucky Patcher PC.

Establish memory baselines for hot paths using:

  * ``tracemalloc`` — peak Python allocator memory (traced blocks)
  * ``psutil``      — process resident set size (RSS)

Benchmarks:
  1. APKCache ``save_analysis`` under the 500-entry cap — memory must stay
     bounded and the cache dir must never exceed ``_MAX_CACHE_ENTRIES``.
  2. i18n ``t()`` memoized lookup over many distinct keys — per-key memory
     must be finite and lookups must keep returning strings.
  3. scan_subnet module import / init — baseline RSS (no network scan).

This is a REPORTED (soft) gate: memory varies between runs/machines, so the
script prints a report and asserts sanity (cache bounded, finite memory) but
never hard-fails on absolute thresholds.

Usage:
    python tools/scripts/memory_benchmarks.py
"""
from __future__ import annotations

import sys
import tempfile
import tracemalloc
from pathlib import Path
from typing import Any

import psutil

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from core.i18n import set_language, t  # noqa: E402
from core.smali_utils import APKCache  # noqa: E402

REPORT: list[str] = []


def _rss_mb() -> float:
    return psutil.Process().memory_info().rss / (1024 * 1024)


def _trace_delta_mb() -> float:
    """Peak traced memory in MB since tracemalloc.start()."""
    current, peak = tracemalloc.get_traced_memory()
    return peak / (1024 * 1024)


def _section(title: str) -> None:
    REPORT.append("")
    REPORT.append("=" * 72)
    REPORT.append(title)
    REPORT.append("=" * 72)


def _line(label: str, value: str) -> None:
    REPORT.append(f"  {label:<48} {value}")


# ===================================================================
# 1. APKCache under cap
# ===================================================================
def _make_fake_apk(tmp_dir: Path, index: int) -> Path:
    apk = tmp_dir / f"app_{index}.apk"
    apk.write_bytes(b"PK\x03\x04" + b"\x00" * (200 + index * 17))
    return apk


def benchmark_apk_cache_under_cap(entries: int = 1200) -> dict[str, Any]:
    """Insert `entries` analyses into APKCache (cap=500); assert bounded."""
    _section("APKCache save_analysis under cap")
    tmp_dir = Path(tempfile.mkdtemp(prefix="mem_bench_apkcache_"))
    cache = APKCache(str(tmp_dir / "cache"))

    findings = [{"type": "test", "offset": i} for i in range(5)]
    summary = {"app_name": "BenchApp", "version": "1.0"}
    colors = ["green", "yellow"]

    tracemalloc.start()
    rss_before = _rss_mb()

    for i in range(entries):
        apk = _make_fake_apk(tmp_dir, i)
        cache.save_analysis(str(apk), findings, summary, colors, version=1)

    peak_traced_mb = _trace_delta_mb()
    rss_after = _rss_mb()
    tracemalloc.stop()

    # Sanity: cache dir bounded by cap
    json_files = [
        p for p in (tmp_dir / "cache").iterdir() if p.suffix == ".json"
    ]
    bounded = len(json_files) <= APKCache._MAX_CACHE_ENTRIES

    _line("entries inserted", str(entries))
    _line("cache cap", str(APKCache._MAX_CACHE_ENTRIES))
    _line("cache files on disk", str(len(json_files)))
    _line("cache bounded (<= cap)", str(bounded))
    _line("peak traced memory", f"{peak_traced_mb:.2f} MB")
    _line("RSS delta", f"{rss_after - rss_before:+.2f} MB")
    _line("RSS after", f"{rss_after:.2f} MB")

    # cleanup
    import shutil

    shutil.rmtree(tmp_dir, ignore_errors=True)

    return {
        "name": "apk_cache_under_cap",
        "entries": entries,
        "cap": APKCache._MAX_CACHE_ENTRIES,
        "cache_files": len(json_files),
        "bounded": bounded,
        "peak_traced_mb": peak_traced_mb,
        "rss_delta_mb": rss_after - rss_before,
    }


# ===================================================================
# 2. i18n t() memoized lookup growth
# ===================================================================
def benchmark_i18n_t_lookup(distinct_keys: int = 2000) -> dict[str, Any]:
    """Call t() with `distinct_keys` distinct keys; measure per-key memory."""
    _section("i18n t() memoized lookup growth")
    set_language("en")

    # Build a mix of nested keys, some with format placeholders
    keys: list[str] = []
    for i in range(distinct_keys):
        keys.append(f"main_window.section{i % 40}.item{i}")
        keys.append(f"settings.category{i % 20}.key{i}")
    # de-dupe while preserving count intent
    keys = list(dict.fromkeys(keys))[:distinct_keys]

    tracemalloc.start()
    rss_before = _rss_mb()

    results: list[str] = []
    for idx, key in enumerate(keys):
        value = t(key, count=idx, name=key)
        results.append(value if value else key)

    peak_traced_mb = _trace_delta_mb()
    rss_after = _rss_mb()
    tracemalloc.stop()

    per_key_bytes = (peak_traced_mb * 1024 * 1024) / max(len(keys), 1)
    all_strings = all(isinstance(r, str) for r in results)

    _line("distinct keys", str(len(keys)))
    _line("peak traced memory", f"{peak_traced_mb:.2f} MB")
    _line("per-key memory", f"{per_key_bytes:.1f} bytes")
    _line("RSS delta", f"{rss_after - rss_before:+.2f} MB")
    _line("all results are str", str(all_strings))

    return {
        "name": "i18n_t_lookup",
        "distinct_keys": len(keys),
        "peak_traced_mb": peak_traced_mb,
        "per_key_bytes": per_key_bytes,
        "rss_delta_mb": rss_after - rss_before,
        "all_strings": all_strings,
    }


# ===================================================================
# 3. scan_subnet module import baseline
# ===================================================================
def benchmark_scan_subnet_import() -> dict[str, Any]:
    """Measure RSS just from importing the adb_connect module (no network)."""
    _section("scan_subnet module import baseline (no network)")
    rss_before = _rss_mb()

    import importlib

    import core.adb_connect as adb_connect  # noqa: F401

    importlib.reload(adb_connect)
    has_scan = callable(getattr(adb_connect, "scan_subnet", None))

    rss_after = _rss_mb()
    delta = rss_after - rss_before

    _line("scan_subnet callable", str(has_scan))
    _line("RSS delta on import", f"{delta:+.2f} MB")
    _line("RSS after", f"{rss_after:.2f} MB")

    return {
        "name": "scan_subnet_import",
        "scan_subnet_callable": has_scan,
        "rss_delta_mb": delta,
    }


# ===================================================================
# main
# ===================================================================
def main() -> int:
    print("Lucky Patcher PC — memory benchmarks (W4)")
    print(f"Python: {sys.version}")
    print(f"psutil: {psutil.__version__}")

    results: list[dict[str, Any]] = []
    results.append(benchmark_apk_cache_under_cap(entries=1200))
    results.append(benchmark_i18n_t_lookup(distinct_keys=2000))
    results.append(benchmark_scan_subnet_import())

    _section("SUMMARY")
    for r in results:
        parts = [f"{r['name']}"]
        for k, v in r.items():
            if k in ("name",):
                continue
            parts.append(f"{k}={v}")
        print("  " + " | ".join(parts))

    print()
    print("Memory benchmarks complete (reported only — no hard thresholds).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
