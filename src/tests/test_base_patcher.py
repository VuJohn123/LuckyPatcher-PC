"""Test patcher/base.py — BasePatcher abstract + helpers."""

import pytest

from patcher.base import BasePatcher


class _ConcretePatcher(BasePatcher):
    """Concrete implementation để test abstract methods."""
    def patch(self) -> int:
        return 0


# ============================================================
# Abstract behavior
# ============================================================
def test_base_is_abstract():
    """Không instantiate trực tiếp được."""
    with pytest.raises(TypeError):
        BasePatcher("/tmp/test")  # type: ignore


def test_concrete_subclass_instantiable(tmp_path):
    p = _ConcretePatcher(str(tmp_path), log_callback=lambda *_: None)
    assert p.decompiled_path == str(tmp_path)
    assert callable(p.log)


def test_concrete_patch_returns_int(tmp_path):
    p = _ConcretePatcher(str(tmp_path))
    result = p.patch()
    assert isinstance(result, int)
    assert result >= 0


# ============================================================
# _read helper — không có cache
# ============================================================
def test_read_without_cache(tmp_path):
    f = tmp_path / "test.smali"
    f.write_text("content", encoding="utf-8")

    p = _ConcretePatcher(str(tmp_path))
    assert p._read(str(f)) == "content"


def test_read_missing_file_raises(tmp_path):
    p = _ConcretePatcher(str(tmp_path))
    with pytest.raises((OSError, FileNotFoundError)):
        p._read(str(tmp_path / "nonexistent.smali"))


# ============================================================
# _read helper — có cache
# ============================================================
def test_read_uses_cache(tmp_path):
    from unittest.mock import MagicMock
    cache = MagicMock()
    cache.read.return_value = "from-cache"

    p = _ConcretePatcher(str(tmp_path), file_cache=cache)
    result = p._read("/any/path.smali")
    assert result == "from-cache"
    cache.read.assert_called_once_with("/any/path.smali")


# ============================================================
# _write helper
# ============================================================
def test_write_without_cache(tmp_path):
    f = tmp_path / "test.smali"
    p = _ConcretePatcher(str(tmp_path))
    p._write(str(f), "new content")
    assert f.read_text(encoding="utf-8") == "new content"


def test_write_uses_cache(tmp_path):
    from unittest.mock import MagicMock
    cache = MagicMock()

    p = _ConcretePatcher(str(tmp_path), file_cache=cache)
    p._write("/any/path.smali", "content")
    cache.write.assert_called_once_with("/any/path.smali", "content")


def test_init_with_all_params(tmp_path):
    cache = object()
    p = _ConcretePatcher(
        str(tmp_path),
        log_callback=lambda *_: None,
        file_cache=cache,
    )
    assert p.file_cache is cache


# ============================================================
# patch_files — "matched N in M files" coverage log
# ============================================================
def _make_smali_tree(tmp_path, files: dict[str, str]) -> None:
    for rel, body in files.items():
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body, encoding="utf-8")


def test_patch_files_logs_matched_in_scanned(tmp_path):
    _make_smali_tree(tmp_path, {
        "smali/A.smali": 'const-string v0, "needle"',
        "smali/B.smali": 'const-string v0, "other"',
    })
    logs: list[str] = []
    p = _ConcretePatcher(str(tmp_path), log_callback=logs.append)

    def _t(content: str, filepath: str) -> str | None:
        return content.replace("needle", "DONE")

    patched = p.patch_files(
        _t, prefilter_keywords=("needle",), label="Cov", show_progress=False,
    )
    assert patched == 1
    joined = "\n".join(logs)
    # 1 patched, 1 matched (only A had the keyword), 2 scanned total.
    assert "Patched 1/1 matched in 2 files" in joined


def test_patch_files_matched_zero_signals_obfuscation(tmp_path):
    _make_smali_tree(tmp_path, {
        "smali/A.smali": 'const-string v0, "unrelated"',
    })
    logs: list[str] = []
    p = _ConcretePatcher(str(tmp_path), log_callback=logs.append)
    patched = p.patch_files(
        lambda c, f: c, prefilter_keywords=("needle",),
        label="Cov", show_progress=False,
    )
    assert patched == 0
    # matched == 0 with scanned == 1 → the version-aware "changed/obfuscated"
    # signal, distinct from a silent no-op on readable code.
    joined = "\n".join(logs)
    assert "Patched 0/0 matched in 1 files" in joined
    assert "target not found" in joined
