"""
Shared smali method-rewriting helpers for the newer patch modes.

These helpers concentrate the "neutralize a method body with an early
return" logic that several patchers need (SSL pinning, anti-analysis,
tracker blocking, force-update / rating-prompt suppression). Keeping it in
one place means every mode is idempotent and conservative in exactly the
same way:

  - abstract / native methods are never rewritten (rewriting breaks apktool);
  - methods carrying ``.annotation`` blocks are skipped (usually overrides);
  - an already-neutral method (only ``.locals``/``directives`` + a single
    ``return``) is left untouched, so a second run patches 0 files;
  - only the method body is replaced — the signature line is preserved.

Return kinds map to the smali early-return sequence:

  - ``void``   -> ``.locals 0`` / ``return-void``
  - ``object`` -> ``const/4 v0, 0x0`` / ``return-object v0``
  - ``bool``   -> ``const/4 v0, 0x0`` / ``return v0`` (false)
  - ``int``    -> ``const/4 v0, 0x0`` / ``return v0`` (0)
"""
from __future__ import annotations

import re

# public/private/protected/static/final/... modifiers before the method name.
_MODS = (
    r"(?:(?:public|private|protected|static|final|synthetic|bridge|"
    r"declared-synchronized)\s+)+"
)


def method_pattern(method: str) -> re.Pattern:
    """Match a whole method definition by name (any signature)."""
    return re.compile(
        r"\.method\s+" + _MODS + re.escape(method)
        + r"\([^)]*\)[^\n]*\n"
        r".*?"
        r"\.end\s+method",
        re.DOTALL,
    )


def early_return(kind: str) -> str:
    """Return the smali body that forces an early return of ``kind``."""
    if kind == "object":
        return "    .locals 1\n    const/4 v0, 0x0\n    return-object v0\n"
    if kind in ("bool", "int"):
        return "    .locals 1\n    const/4 v0, 0x0\n    return v0\n"
    return "    .locals 0\n    return-void\n"


def block_is_neutral(full: str) -> bool:
    """True when a method body is already an early return (idempotency).

    A neutral block has a ``return*`` instruction and no real opcode lines —
    only directives (``.locals``, ``.param``, ``.line`` ...) are allowed.
    """
    lines = full.splitlines()
    has_return = False
    for raw in lines[1:]:
        s = raw.strip()
        if not s:
            continue
        if s.startswith("."):
            continue
        if s.startswith("return"):
            has_return = True
            continue
        return False
    return has_return


def neutralize(
    content: str,
    targets: tuple[tuple[str | None, str, str], ...],
    norm_path: str = "",
) -> tuple[str, int]:
    """Neutralize every method named in ``targets`` within ``content``.

    ``targets`` is a tuple of ``(class_hint, method_name, return_kind)``.
    When ``class_hint`` is set, the target only applies if the hint appears
    in ``norm_path`` (a forward-slash normalized file path) — this scopes
    generic method names (``check``, ``verify`` ...) to the right class.

    Returns ``(new_content, rewrite_count)``.
    """
    changed = 0
    for hint, method, kind in targets:
        if hint and hint not in norm_path:
            continue
        pattern = method_pattern(method)
        counter = [0]

        def _repl(m: re.Match, _kind=kind, _c=counter) -> str:
            full = m.group(0)
            head = full.split("\n", 1)[0]
            if " abstract" in head or " native" in head:
                return full
            if ".annotation" in full:
                return full
            if block_is_neutral(full):
                return full
            _c[0] += 1
            return head + "\n" + early_return(_kind) + ".end method"

        content = pattern.sub(_repl, content)
        changed += counter[0]
    return content, changed
