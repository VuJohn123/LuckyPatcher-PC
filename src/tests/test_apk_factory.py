"""Synthetic large-APK factory tests (W5).

Exercises :mod:`tools.scripts._apk_factory` (controllable-size synthetic APKs)
plus the large-APK handling paths:

  * ``core.workload_profiler`` classification & strategy for size classes
  * ``core.cache_manager.decide_cache_format`` archive threshold
  * memory stays bounded when profiling a larger factory APK (tracemalloc)

All APKs live in ``tmp_path`` (nothing committed). These are unsigned
synthetic fixtures only.
"""
from __future__ import annotations

import sys
import tracemalloc
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(_ROOT / "src"), str(_ROOT / "tools" / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from _apk_factory import make_apk, make_large_apk  # noqa: E402

from core.cache_manager import decide_cache_format  # noqa: E402
from core.workload_profiler import (  # noqa: E402
    SizeClass,
    Strategy,
    WorkloadType,
    _choose_strategy,
    profile_apk,
)


# ===================================================================
# Factory correctness
# ===================================================================
def test_make_apk_basic(tmp_path):
    apk = tmp_path / "app.apk"
    make_apk(apk, dex_count=2, seed=1)
    assert apk.exists()
    with __import__("zipfile").ZipFile(apk) as z:
        names = set(z.namelist())
    assert "AndroidManifest.xml" in names
    assert "classes.dex" in names
    assert "classes2.dex" in names


def test_make_apk_dex_count(tmp_path):
    apk = tmp_path / "app.apk"
    make_apk(apk, dex_count=4, seed=2)
    with __import__("zipfile").ZipFile(apk) as z:
        dex_names = [n for n in z.namelist() if n.endswith(".dex")]
    assert len(dex_names) == 4


def test_make_apk_size_target(tmp_path):
    apk = tmp_path / "big.apk"
    make_apk(apk, size_mb=10, seed=3)
    actual_mb = apk.stat().st_size / (1024 * 1024)
    assert actual_mb >= 10, f"APK undershot target: {actual_mb:.2f} MiB"
    # Not wildly overshot (one correction pass).
    assert actual_mb < 15, f"APK wildly overshot: {actual_mb:.2f} MiB"


def test_make_apk_deterministic(tmp_path):
    a = tmp_path / "a.apk"
    b = tmp_path / "b.apk"
    make_apk(a, size_mb=5, seed=42)
    make_apk(b, size_mb=5, seed=42)
    assert a.read_bytes() == b.read_bytes()


def test_make_apk_seed_differs(tmp_path):
    a = tmp_path / "a.apk"
    b = tmp_path / "b.apk"
    make_apk(a, size_mb=5, seed=1)
    make_apk(b, size_mb=5, seed=2)
    assert a.read_bytes() != b.read_bytes()


# ===================================================================
# workload_profiler on factory APKs (large-APK handling)
# ===================================================================
def test_profile_apk_factory_returns_profile(tmp_path):
    apk = tmp_path / "app.apk"
    make_apk(apk, size_mb=1, dex_count=1, seed=5)
    prof = profile_apk(str(apk))
    assert prof.size_mb > 0
    assert prof.dex_count == 1
    assert prof.size_class in SizeClass
    assert prof.strategy in Strategy


def test_profile_apk_ram_scales_with_size(tmp_path):
    small = tmp_path / "small.apk"
    big = tmp_path / "big.apk"
    make_apk(small, size_mb=5, dex_count=1, seed=6)
    make_apk(big, size_mb=40, dex_count=1, seed=6)
    p_small = profile_apk(str(small))
    p_big = profile_apk(str(big))
    assert p_big.size_mb > p_small.size_mb
    assert p_big.est_peak_ram_mb >= p_small.est_peak_ram_mb


def test_large_apk_profiling_memory_bounded(tmp_path):
    """Profiling a ~40 MB APK must not allocate unbounded traced memory."""
    apk = tmp_path / "large.apk"
    make_large_apk(apk, size_mb=100, seed=8)

    tracemalloc.start()
    prof = profile_apk(str(apk))
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    peak_mb = peak / (1024 * 1024)
    assert prof.size_class == SizeClass.MEDIUM  # 40 MB -> MEDIUM (<200)
    # Profiling only reads the ZIP central directory -> tiny traced memory.
    assert peak_mb < 50, f"traced memory unbounded: {peak_mb:.2f} MB"
    assert prof.est_peak_ram_mb > 0


# ===================================================================
# Strategy mapping for size classes (large-APK handling)
# ===================================================================
def test_choose_strategy_large_is_careful():
    assert (
        _choose_strategy(SizeClass.LARGE, WorkloadType.CASUAL_APP, 1, False)
        == Strategy.CAREFUL
    )


def test_choose_strategy_huge_massive_is_paranoid():
    for cls in (SizeClass.HUGE, SizeClass.MASSIVE):
        assert (
            _choose_strategy(cls, WorkloadType.CASUAL_APP, 1, False)
            == Strategy.PARANOID
        )


# ===================================================================
# cache_manager.archive threshold for large file counts
# ===================================================================
def test_decide_cache_format_many_files_is_archive(tmp_path):
    many = tmp_path / "many"
    many.mkdir()
    for i in range(3001):
        (many / f"f{i}.txt").write_bytes(b"x")
    assert decide_cache_format(str(many)) == "archive"


def test_decide_cache_format_few_files_is_raw(tmp_path):
    few = tmp_path / "few"
    few.mkdir()
    for i in range(10):
        (few / f"f{i}.txt").write_bytes(b"x")
    assert decide_cache_format(str(few)) == "raw"
