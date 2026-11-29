"""Test core/lpzip_builder.py — custom-patch authoring + round-trip."""
from __future__ import annotations

import zipfile

from core.lpzip_builder import (
    CustomPatch,
    PatchOperation,
    PatchSection,
    build_from_sections,
    serialize_txt,
    write_lpzip,
    write_txt,
)
from patcher.custom_patch import CustomPatchParser


def test_serialize_txt_basic():
    patch = build_from_sections(
        "My Patch",
        [("classes.dex", [("const/4 v0, 0x0", "const/4 v0, 0x1")])],
        description="demo",
    )
    txt = serialize_txt(patch)
    assert "# My Patch" in txt
    assert "# demo" in txt
    assert "[classes.dex]" in txt
    assert "const/4 v0, 0x0 -> const/4 v0, 0x1" in txt


def test_write_txt_roundtrip(tmp_path):
    patch = build_from_sections(
        "RT",
        [
            ("classes.dex", [("a", "b"), ("c", "d")]),
            ("AndroidManifest.xml", [("android:debuggable=\"true\"",
                                      "android:debuggable=\"false\"")]),
        ],
    )
    out = tmp_path / "rt.txt"
    assert write_txt(patch, str(out)) is True
    parsed = CustomPatchParser(str(out)).parse()
    assert len(parsed) == 2
    assert parsed[0]["target_file"] == "classes.dex"
    assert len(parsed[0]["operations"]) == 2
    assert parsed[0]["operations"][0]["pattern"] == "a"
    assert parsed[0]["operations"][0]["replacement"] == "b"


def test_write_lpzip_roundtrip(tmp_path):
    patch = build_from_sections(
        "Zip Patch",
        [("classes.dex", [("search", "replace")])],
    )
    out = tmp_path / "p.lpzip"
    assert write_lpzip(patch, str(out)) is True
    # Archive layout: patches/<name>.txt + metadata.json.
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        assert any(n.startswith("patches/") and n.endswith(".txt")
                   for n in names)
        assert "metadata.json" in names
    # Reader side parses it.
    parsed = CustomPatchParser(str(out)).parse()
    assert len(parsed) == 1
    assert parsed[0]["operations"][0]["pattern"] == "search"


def test_invalid_patch_rejected():
    empty = CustomPatch(name="", sections=[])
    assert empty.is_valid() is False
    assert write_lpzip(empty, "x.lpzip") is False


def test_empty_operations_skipped():
    patch = CustomPatch(
        name="P",
        sections=[
            PatchSection(
                target_file="classes.dex",
                operations=[
                    PatchOperation(search="", replace="x"),  # invalid
                    PatchOperation(search="real", replace="y"),
                ],
            ),
        ],
    )
    txt = serialize_txt(patch)
    assert "real -> y" in txt
    # The invalid (empty search) op must not be serialized.
    assert "-> x" not in txt.replace("real -> y", "")


def test_safe_patch_name_sanitized(tmp_path):
    patch = build_from_sections(
        "Weird/Name:With*Chars",
        [("classes.dex", [("a", "b")])],
    )
    out = tmp_path / "p.lpzip"
    assert write_lpzip(patch, str(out)) is True
    with zipfile.ZipFile(out) as z:
        txt_names = [n for n in z.namelist() if n.endswith(".txt")]
        assert len(txt_names) == 1
        # No path separators or unsafe chars in the entry name.
        entry = txt_names[0]
        assert entry.startswith("patches/")
        assert "/" not in entry[len("patches/"):]
        assert ":" not in entry and "*" not in entry


def test_operation_count():
    patch = build_from_sections(
        "Count",
        [
            ("a.dex", [("1", "2"), ("3", "4")]),
            ("b.dex", [("5", "6")]),
        ],
    )
    assert patch.operation_count() == 3
