"""
FLAG_SECURE stripper — allow screenshots / screen recording.

Banking, DRM and "secure" screens call ``Window.setFlags`` / ``addFlags``
with ``FLAG_SECURE`` (``0x2000``) to block capture. This patcher rewrites the
``0x2000`` literal that feeds such a call to ``0x0`` so the flag is never
applied:

  - ``addFlags(0x2000)``            -> ``addFlags(0x0)``   (no-op)
  - ``setFlags(0x2000, 0x2000)``    -> ``setFlags(0x0, 0)`` (no-op, mask 0)
  - ``setFlags(0x2000, mask)``      -> ``setFlags(0x0, mask)`` (clears the bit)

The rewrite is scoped to a ``const`` that is actually an argument of a
``Window.setFlags`` / ``addFlags`` invoke (look-back of a few lines), so an
unrelated ``0x2000`` constant is never touched. Idempotent: a second run
finds no ``0x2000`` to rewrite and patches 0 files.
"""
from __future__ import annotations

import logging
import re

from patcher.base import BasePatcher

logger = logging.getLogger(__name__)

# Window.setFlags(II)V / Window.addFlags(I)V invoke (list form only).
_INVOKE_RE = re.compile(
    r"invoke-\w+\s+\{(?P<regs>[^}]*)\}\s*,\s*Landroid/view/Window;->"
    r"(?:setFlags|addFlags)\([^)]*\)V"
)
_CONST_RE = re.compile(
    r"^(?P<indent>\s*)const(?:/16|/4)?\s+(?P<reg>[vp]\d+)\s*,\s*"
    r"(?P<val>0x[0-9a-fA-F]+)\s*$"
)
_LOOKBACK = 6


class FlagSecurePatcher(BasePatcher):
    """Rewrite FLAG_SECURE (0x2000) flags to 0x0 (idempotent)."""

    def patch(self) -> int:
        self._log_traced(
            "[*] [FlagSecure] Stripping FLAG_SECURE from Window flags"
        )

        def _transform(content: str, _filepath: str) -> str | None:
            new_content = self._strip(content)
            return new_content if new_content != content else None

        return self.patch_files(
            _transform,
            prefilter_keywords=("0x2000", "setFlags", "addFlags"),
            label="FlagSecure",
        )

    @classmethod
    def _strip(cls, content: str) -> str:
        lines = content.splitlines()
        out = list(lines)
        changed = 0
        for i, line in enumerate(lines):
            m = _INVOKE_RE.search(line)
            if not m:
                continue
            arg_regs = {
                r.strip() for r in m.group("regs").split(",") if r.strip()
            }
            # Walk back to find a FLAG_SECURE const feeding an arg register.
            for j in range(i - 1, max(-1, i - 1 - _LOOKBACK), -1):
                cm = _CONST_RE.match(lines[j])
                if not cm:
                    continue
                if cm.group("val").lower() != "0x2000":
                    continue
                if cm.group("reg") not in arg_regs:
                    continue
                indent = cm.group("indent")
                out[j] = f"{indent}const/16 {cm.group('reg')}, 0x0"
                changed += 1
                break  # one const per invoke
        if not changed:
            return content
        return "\n".join(out) + ("\n" if content.endswith("\n") else "")


# Backwards/alias-friendly name used by some call sites.
FlagSecureOffPatcher = FlagSecurePatcher
