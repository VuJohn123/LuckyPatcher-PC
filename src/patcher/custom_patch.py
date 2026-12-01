"""
Custom patch parser + applier — hỗ trợ .txt và .lpzip.

v4 (LP parity + extended mask):
  - Mask syntax mở rộng:
      **       → `\\S+`  (một operand không space)
      *        → `[^,}\\s]+`  (một operand, không vượt dấu phẩy/ngoặc)
      ?        → `\\S*`  (zero hoặc một operand)
      <reg>    → `[vp]\\d+`  (bất kỳ register nào)
      <label>  → `:\\w+`  (bất kỳ label)
      <any>    → `.*?`  (bất kỳ - non-greedy)
  - Support LP pattern format: `**` đầu pattern = wildcard prefix.
  - ReDoS-safe qua core.regex_safe.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
import zipfile

from core.regex_safe import is_safe_pattern, safe_search, safe_sub
from core.smali_utils import get_all_smali_files

logger = logging.getLogger(__name__)

_MAX_CONTENT_MB = 50
_MAX_PATH_LEN = 250


# ============================================================
# MASK SYNTAX
# ============================================================
_MASK_MAP = (
    # Order matters — longest markers first
    ("**", r"\S+"),         # one non-space token
    ("<reg>", r"[vp]\d+"),  # v0..v31, p0..p31
    ("<label>", r":\w+"),   # :cond_0, :goto_1, etc.
    ("<any>", r".*?"),      # any non-greedy
    ("*", r"[^,}\s]+"),     # one token, no comma/brace/space
    ("?", r"\S*"),          # zero or one token
)


def _has_mask(pattern: str) -> bool:
    return any(m in pattern for m, _ in _MASK_MAP)


def _apply_mask(pattern: str) -> str:
    """
    Convert LP mask syntax → regex.

    Escapes literal chars first, then replaces markers (which after
    escape are still recognizable because we scan for marker text
    BEFORE escaping — must do it carefully).

    Approach:
      1. Split pattern by markers, keeping order.
      2. Escape literal segments.
      3. Join with regex fragments.
    """
    # Find all marker positions
    markers = []
    i = 0
    while i < len(pattern):
        matched = False
        for marker, regex in _MASK_MAP:
            if pattern.startswith(marker, i):
                markers.append((i, marker, regex))
                i += len(marker)
                matched = True
                break
        if not matched:
            i += 1

    if not markers:
        return re.escape(pattern)

    # Build escaped chunks + regex chunks
    parts: list[str] = []
    last_end = 0
    for pos, marker, regex in markers:
        if pos > last_end:
            parts.append(re.escape(pattern[last_end:pos]))
        parts.append(regex)
        last_end = pos + len(marker)
    if last_end < len(pattern):
        parts.append(re.escape(pattern[last_end:]))

    return "".join(parts)


# ============================================================
# PARSER
# ============================================================
class CustomPatchParser:
    def __init__(self, patch_file_path: str):
        self.path = patch_file_path

    def parse(self) -> list[dict]:
        if self.path.endswith(".lpzip"):
            return self._parse_lpzip()
        return self._parse_txt()

    def _parse_txt(self) -> list[dict]:
        instructions: list[dict] = []
        current_target = None
        current_ops: list[dict] = []

        try:
            with open(self.path, encoding="utf-8") as f:
                lines = f.readlines()
        except OSError as e:
            logger.error("Failed to read patch: %s", e)
            return []

        for raw in lines:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue

            if line.startswith("[") and "]" in line:
                if current_target:
                    instructions.append({
                        "target_file": current_target,
                        "operations": current_ops,
                    })
                current_target = line[1:line.index("]")].strip()
                current_ops = []
                rest = line[line.index("]") + 1:].strip()
                if "->" in rest:
                    pat, rep = rest.split("->", 1)
                    current_ops.append(self._make_op(pat, rep))
            elif "->" in line:
                pat, rep = line.split("->", 1)
                current_ops.append(self._make_op(pat, rep))

        if current_target:
            instructions.append({
                "target_file": current_target,
                "operations": current_ops,
            })

        return instructions

    def _make_op(self, pattern: str, replacement: str) -> dict:
        pattern = pattern.strip()
        replacement = replacement.strip()
        return {
            "type": "replace",
            "pattern": pattern,
            "replacement": replacement,
            "masked": _has_mask(pattern),
        }

    def _parse_lpzip(self) -> list[dict]:
        tmpdir = tempfile.mkdtemp()
        try:
            with zipfile.ZipFile(self.path, "r") as z:
                txts = [n for n in z.namelist() if n.endswith(".txt")]
                if not txts:
                    return []
                content = z.read(txts[0]).decode(
                    "utf-8", errors="ignore"
                )
            tmp_txt = os.path.join(tmpdir, "patch.txt")
            with open(tmp_txt, "w", encoding="utf-8") as f:
                f.write(content)
            self.path = tmp_txt
            return self._parse_txt()
        except (zipfile.BadZipFile, OSError) as e:
            logger.error("lpzip parse failed: %s", e)
            return []
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


# ============================================================
# APPLIER
# ============================================================
class CustomPatchApplier:
    def __init__(self, decompiled_path: str, log_callback=print,
                 file_cache=None):
        self.decompiled_path = decompiled_path
        self.log = log_callback
        self.file_cache = file_cache

    def _read(self, path: str) -> str:
        if self.file_cache:
            return self.file_cache.read(path)
        with open(path, encoding="utf-8", errors="ignore") as f:
            return f.read()

    def _write(self, path: str, content: str) -> None:
        if self.file_cache:
            self.file_cache.write(path, content)
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)

    def _read_bytes(self, path: str) -> bytes:
        with open(path, "rb") as f:
            return f.read()

    def _write_bytes(self, path: str, content: bytes) -> None:
        with open(path, "wb") as f:
            f.write(content)

    def _apply_binary(
        self, data: bytes, pattern: str, replacement: str, masked: bool,
    ) -> tuple[bytes, bool]:
        """Masked/literal byte search→replace for native libs (.so).

        Mirrors the text path's regex semantics (non-masked patterns are
        treated as regex, like ``safe_sub``), but on raw bytes. Latin-1 is
        tried first so each char maps to exactly one byte; falls back to
        UTF-8 for non-latin1 text. Returns (new_data, changed).
        """
        is_safe, reason = is_safe_pattern(pattern)
        if not is_safe:
            self.log(f"[!] [RegexSafe] Reject: {reason}")
            return data, False

        regex_str = _apply_mask(pattern) if masked else pattern
        try:
            rx = regex_str.encode("latin-1")
            rep = replacement.encode("latin-1")
        except UnicodeEncodeError:
            rx = regex_str.encode("utf-8")
            rep = replacement.encode("utf-8")

        try:
            new_data, n = re.subn(rx, rep, data, flags=re.DOTALL)
        except re.error as e:
            self.log(f"[!] [CustomPatch] Binary regex error: {e}")
            return data, False
        if n == 0:
            return data, False
        return new_data, True

    def apply(self, instructions: list[dict]) -> int:
        patched = 0
        rejected = 0
        masked_used = 0
        max_bytes = _MAX_CONTENT_MB * 1024 * 1024

        for instr in instructions:
            target = instr.get("target_file", "")
            matched = self._find_files(target)
            if not matched:
                self.log(f"[!] [CustomPatch] Not found: {target}")
                continue

            for path in matched:
                try:
                    size = os.path.getsize(path)
                    if size > max_bytes:
                        continue
                except OSError:
                    continue

                if path.lower().endswith(".so"):
                    patched += self._apply_binary_file(path, instr, max_bytes)
                    continue

                content = self._read(path)
                original = content

                for op in instr.get("operations", []):
                    if op.get("type") != "replace":
                        continue

                    pattern = op.get("pattern", "")
                    replacement = op.get("replacement", "")
                    masked = op.get("masked", False)

                    if not pattern:
                        continue

                    if masked:
                        pattern = _apply_mask(pattern)
                        masked_used += 1

                    new_content, ok = safe_sub(
                        pattern, replacement, content,
                        flags=re.DOTALL,
                        log_callback=self.log,
                    )
                    if not ok:
                        rejected += 1
                        continue
                    content = new_content

                if content != original:
                    self._write(path, content)
                    patched += 1

        if rejected:
            self.log(
                f"[i] [CustomPatch] {rejected} pattern(s) rejected"
            )
        if masked_used:
            self.log(
                f"[i] [CustomPatch] Used mask in {masked_used} ops"
            )
        return patched

    def _apply_binary_file(
        self, path: str, instr: dict, max_bytes: int,
    ) -> int:
        """Apply one instruction to a native lib; returns 1 if patched."""
        original = self._read_bytes(path)
        content = original
        for op in instr.get("operations", []):
            if op.get("type") != "replace":
                continue
            pattern = op.get("pattern", "")
            replacement = op.get("replacement", "")
            masked = op.get("masked", False)
            if not pattern:
                continue
            content, ok = self._apply_binary(
                content, pattern, replacement, masked,
            )
            if not ok:
                self.log(f"[i] [CustomPatch] binary pattern not found: {path}")
        if content != original and len(content) <= max_bytes:
            self._write_bytes(path, content)
            return 1
        return 0

    def _find_files(self, pattern: str) -> list[str]:
        if not is_safe_pattern(pattern)[0]:
            self.log(
                "[!] [CustomPatch] target pattern rejected"
            )
            return []

        matched = []
        try:
            candidates = list(get_all_smali_files(self.decompiled_path))
            candidates.extend(self._get_patchable_files())
            for filepath in candidates:
                if len(filepath) > _MAX_PATH_LEN:
                    continue
                rel = os.path.relpath(
                    filepath, self.decompiled_path,
                ).replace("\\", "/")
                if safe_search(pattern, rel):
                    matched.append(filepath)
        except Exception as e:
            logger.warning("find_files failed: %s", e)
        return matched

    def _get_patchable_files(self) -> list[str]:
        """Non-smali targets the text engine can patch: manifest + native libs.

        A ``lib/<abi>/libX.so`` target fans out across every ABI present
        because each ``lib/*/libX.so`` relpath is matched independently.
        """
        out: list[str] = []
        try:
            for root, _dirs, files in os.walk(self.decompiled_path):
                for name in files:
                    full = os.path.join(root, name)
                    rel = os.path.relpath(
                        full, self.decompiled_path,
                    ).replace("\\", "/")
                    if rel == "AndroidManifest.xml" or (
                        rel.startswith("lib/") and name.endswith(".so")
                    ):
                        out.append(full)
        except Exception as e:
            logger.warning("get_patchable_files failed: %s", e)
        return out

    def patch(self) -> int:
        patch_file = os.environ.get("LP_CUSTOM_PATCH")
        if not patch_file or not os.path.exists(patch_file):
            return 0
        instructions = CustomPatchParser(patch_file).parse()
        return self.apply(instructions)
