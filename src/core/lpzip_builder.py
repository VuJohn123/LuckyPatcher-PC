"""
Lucky Patcher PC custom-patch builder — author `.txt` / `.lpzip` patches in-app.

LP's custom-patch format (both the plain `.txt` and the zipped `.lpzip`
container) is a sequence of target-file sections, each holding one or more
`search -> replace` operations:

    [classes.dex]
    const/4 v0, 0x0 -> const/4 v0, 0x1
    invoke-...->{...}->... ->

    [AndroidManifest.xml]
    android:debuggable="true" -> android:debuggable="false"

Masks (LP syntax) are supported in the search field: `**` `*` `?` `<reg>`
`<label>` `<any>` — see patcher/custom_patch.py for the exact semantics.

This module is the single source of truth for *writing* patches so the UI and
any future CLI share one serializer. The reader side is
`patcher.custom_patch.CustomPatchParser`.
"""
from __future__ import annotations

import json
import logging
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

# Masks understood by the applier — re-exported for UI validation hints.
SUPPORTED_MASKS = ("**", "*", "?", "<reg>", "<label>", "<any>")


@dataclass
class PatchOperation:
    """A single search → replace operation within a target file."""

    search: str
    replace: str = ""

    def is_valid(self) -> bool:
        return bool(self.search.strip())


@dataclass
class PatchSection:
    """All operations that apply to one target file."""

    target_file: str
    operations: list[PatchOperation] = field(default_factory=list)

    def is_valid(self) -> bool:
        return bool(self.target_file.strip()) and any(
            op.is_valid() for op in self.operations
        )


@dataclass
class CustomPatch:
    """A complete custom patch (one or more sections)."""

    name: str
    sections: list[PatchSection] = field(default_factory=list)
    description: str = ""

    def is_valid(self) -> bool:
        return bool(self.name.strip()) and any(
            s.is_valid() for s in self.sections
        )

    def operation_count(self) -> int:
        return sum(len(s.operations) for s in self.sections if s.is_valid())


def _escape_newlines(text: str) -> str:
    """Keep the format single-line-per-op; encode embedded newlines."""
    return text.replace("\r\n", "\n").replace("\n", "\\n")


def serialize_txt(patch: CustomPatch) -> str:
    """Serialize a CustomPatch to LP `.txt` format."""
    lines: list[str] = [f"# {patch.name}"]
    if patch.description:
        lines.append(f"# {patch.description}")
    for section in patch.sections:
        if not section.is_valid():
            continue
        lines.append("")
        lines.append(f"[{section.target_file.strip()}]")
        for op in section.operations:
            if not op.is_valid():
                continue
            lines.append(
                f"{_escape_newlines(op.search.strip())} "
                f"-> {_escape_newlines(op.replace.strip())}"
            )
    return "\n".join(lines) + "\n"


def write_txt(patch: CustomPatch, output_path: str) -> bool:
    """Write a CustomPatch as a `.txt` file. Return True on success."""
    try:
        Path(output_path).write_text(
            serialize_txt(patch), encoding="utf-8"
        )
        return True
    except OSError as e:
        logger.warning("write_txt failed: %s", e)
        return False


def write_lpzip(
    patch: CustomPatch,
    output_path: str,
    *,
    metadata: dict | None = None,
) -> bool:
    """Write a CustomPatch as a `.lpzip` archive (patches/<name>.txt)."""
    if not patch.is_valid():
        return False
    meta = metadata or {
        "name": patch.name,
        "description": patch.description,
        "version": "1.0",
        "created_by": "Lucky Patcher PC",
        "patch_count": 1,
    }
    # LP archive layout: patches/<name>.txt + metadata.json.
    safe_name = _safe_patch_name(patch.name)
    try:
        with zipfile.ZipFile(
            output_path, "w", zipfile.ZIP_DEFLATED
        ) as zf:
            zf.writestr(
                f"patches/{safe_name}.txt", serialize_txt(patch)
            )
            zf.writestr(
                "metadata.json",
                json.dumps(meta, ensure_ascii=False, indent=2),
            )
        return True
    except (OSError, zipfile.BadZipFile) as e:
        logger.warning("write_lpzip failed: %s", e)
        return False


def _safe_patch_name(name: str) -> str:
    """Strip characters unsafe for a filename/zip entry."""
    keep = []
    for ch in name.strip():
        if ch.isalnum() or ch in ("-", "_", " "):
            keep.append(ch)
        else:
            keep.append("_")
    cleaned = "".join(keep).strip().replace(" ", "_")
    return cleaned or "custom_patch"


def build_from_sections(
    name: str,
    sections: list[tuple[str, list[tuple[str, str]]]],
    description: str = "",
) -> CustomPatch:
    """Convenience constructor from plain tuples (for UI/CLI callers)."""
    built = [
        PatchSection(
            target_file=target,
            operations=[
                PatchOperation(search=s, replace=r) for s, r in ops
            ],
        )
        for target, ops in sections
    ]
    return CustomPatch(
        name=name, sections=built, description=description
    )
