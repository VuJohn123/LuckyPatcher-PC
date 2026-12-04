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

  - ``void``        -> ``.locals 0`` / ``return-void``
  - ``object``      -> ``const/4 v0, 0x0`` / ``return-object v0`` (null)
  - ``bool``        -> ``const/4 v0, 0x0`` / ``return v0`` (false)
  - ``int``         -> ``const/4 v0, 0x0`` / ``return v0`` (0)
  - ``true``        -> ``const/4 v0, 0x1`` / ``return v0`` (true)
  - ``chain``       -> ``return-object p0`` (static) / ``p1`` (instance), so a
    certificate-chain check returns its input chain unchanged
  - ``empty_array`` -> a zero-length ``X509Certificate[]`` (for
    ``getAcceptedIssuers``)
"""
from __future__ import annotations

import re

# public/private/protected/static/final/... modifiers before the method name.
_MODS = (
    r"(?:(?:public|private|protected|static|final|synthetic|bridge|"
    r"declared-synchronized)\s+)+"
)


def method_pattern(method: str, ret: str | None = None) -> re.Pattern:
    """Match a whole method definition by name (any signature).

    When ``ret`` is given (a smali return-type descriptor such as ``"V"``,
    ``"Z"``, ``"[Ljava/security/cert/X509Certificate;"``), only overloads with
    that exact return type match — this lets callers target one overload of a
    multi-overload method (e.g. the ``void`` vs ``List`` ``checkServerTrusted``)
    without touching the others.
    """
    pattern = (
        r"\.method\s+" + _MODS + re.escape(method)
        + r"\([^)]*\)[ \t]*"
    )
    if ret is not None:
        pattern += re.escape(ret)
    pattern += r"[^\n]*\n.*?\.end\s+method"
    return re.compile(pattern, re.DOTALL)


def early_return(kind: str, head: str = "") -> str:
    """Return the smali body that forces an early return of ``kind``.

    ``head`` is the method signature line; it is used only for ``"chain"`` to
    pick the right parameter register (``p0`` for a static method, ``p1`` for an
    instance method whose first real argument is the certificate chain).
    """
    if kind == "object":
        return "    .locals 1\n    const/4 v0, 0x0\n    return-object v0\n"
    if kind == "bool":
        return "    .locals 1\n    const/4 v0, 0x0\n    return v0\n"
    if kind == "int":
        return "    .locals 1\n    const/4 v0, 0x0\n    return v0\n"
    if kind == "true":
        return "    .locals 1\n    const/4 v0, 0x1\n    return v0\n"
    if kind == "chain":
        reg = "p0" if " static" in head else "p1"
        return f"    .locals 0\n    return-object {reg}\n"
    if kind == "empty_array":
        return (
            "    .locals 1\n"
            "    const/4 v0, 0x0\n"
            "    new-array v0, v0, "
            "Ljava/security/cert/X509Certificate;\n"
            "    return-object v0\n"
        )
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
    typed = tuple((h, m, None, k) for (h, m, k) in targets)
    return neutralize_typed(content, typed, norm_path)


def neutralize_typed(
    content: str,
    targets: tuple[tuple[str | None, str, str | None, str], ...],
    norm_path: str = "",
) -> tuple[str, int]:
    """Like :func:`neutralize` but with a per-target return-type filter.

    Each target is ``(class_hint, method_name, ret_filter, return_kind)``.
    ``ret_filter`` (a smali return descriptor or ``None``) restricts the match
    to one overload, so a method that returns different types across overloads
    (e.g. ``checkServerTrusted`` void vs ``List``) can be handled precisely.
    """
    changed = 0
    for hint, method, ret, kind in targets:
        if hint and hint not in norm_path:
            continue
        pattern = method_pattern(method, ret)
        counter = [0]

        def _repl(
            m: re.Match, _kind=kind, _c=counter,
        ) -> str:
            full = m.group(0)
            head = full.split("\n", 1)[0]
            if " abstract" in head or " native" in head:
                return full
            if ".annotation" in full:
                return full
            if block_is_neutral(full):
                return full
            _c[0] += 1
            return head + "\n" + early_return(_kind, head) + ".end method"

        content = pattern.sub(_repl, content)
        changed += counter[0]
    return content, changed
