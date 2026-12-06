"""
Ads reward-grant patcher — "zero-length rewarded ad, still grants the reward".

Goal (Lucky Patcher PC home-made / Beta): the user taps "watch an ad for X", no video is
shown (the ad effectively becomes length 0 / amount 0), yet the app's reward
path still runs and grants X. This is the *rewarded* counterpart to
``ads_init_bypass.py`` (which only makes ads disappear, granting nothing).

Three conservative, layered tiers — each is a typed smali rewrite that skips
abstract/native/annotated methods (rewriting those breaks apktool):

  Tier 2a — ready/available getters → ``true`` (safe, version-agnostic):
            ``isLoaded / isReady / isAdReady / IsAdReady /
            isRewardedVideoAvailable / isRewardedAdReady / hasRewardedAd ...``
            The app always believes a rewarded ad is ready (no network).

  Tier 2b — load/prepare methods → ``return-void`` (no-op):
            ``load / loadAd / LoadAd / loadRewarded* / cache* / prepare``.
            No ad is ever fetched (the "0" — nothing is rendered).

  Tier 1  — reward-fire (the actual payout). For a rewarded ``show*`` method
            that takes a reward-listener parameter, the body is replaced with
            one that synthesises a zero-amount reward and synchronously invokes
            the listener's reward callback, then returns. This is what makes
            the reward grant without a video.

            SAFETY: a fire template is only emitted when the listener is
            declared in the ``show`` signature *and* the reward type is a
            constructable class in the app (a ``.class`` — not a next-gen
            ``.interface`` — declaring the ``<init>(String,int)`` ctor we
            emit). This guarantees the generated invoke-direct resolves at
            recompile; next-gen interface reward types are skipped and the
            shaping tiers still apply, so the APK always recompiles.

  Tier 3  — app-level completion heuristic (best-effort). Within the ad-SDK
            packages only, force no-arg boolean "reward completed / verified /
            granted" predicates (``isRewarded / isCompleted / isVerified /
            hasRewarded ...``) to ``true``, for flows that gate the payout on a
            completion check rather than an availability check. Boolean-only and
            class-hint scoped, so app logic and non-boolean methods are untouched.

Limitations (documented, not hidden):
  - Server-side verification (AdMob SSV, RevenueCat, ironSource S2S) cannot be
    satisfied by a client-side static patch; those rewards will not grant.
  - Mediation adapters / R8 obfuscation reduce match rates (class-hint based).
  - Packed APKs (PairIP / Legu / 360) may no-op until unpacked.
"""
from __future__ import annotations

import logging
import re

from patcher.base import BasePatcher

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Tier 2a — boolean "ready / available" getters → return true
# (class-hint substring, method name)
# --------------------------------------------------------------------------- #
_READY_TARGETS: tuple[tuple[str, str], ...] = (
    # AdMob / Google Mobile Ads (RewardedAd / RewardedInterstitialAd)
    ("com/google/android/gms/ads", "isLoaded"),
    ("com/google/android/gms/ads", "isAdReady"),
    # Unity Ads (legacy) / Unity LevelPlay (services)
    ("com/unity3d/ads", "isLoaded"),
    ("com/unity3d/services/ads", "isReady"),
    ("com/unity3d/services/ads", "isAdReady"),
    # AppLovin / MAX
    ("com/applovin", "isAdReady"),
    ("com/applovin", "isRewardedAdReady"),
    ("com/applovin", "isReady"),
    # ironSource / LevelPlay
    ("com/ironsource", "isRewardedVideoAvailable"),
    ("com/ironsource", "isRewardedVideoReady"),
    # Vungle
    ("com/vungle", "isAdAvailable"),
    ("com/vungle", "isInitialized"),
    # Chartboost
    ("com/chartboost", "isRewarded"),
    ("com/chartboost", "hasRewardedAd"),
    # AdColony
    ("com/adcolony", "isAdReady"),
    # MoPub
    ("com/mopub", "hasAd"),
    # Pangle / ByteDance
    ("com/bytedance", "isReady"),
    ("com/bytedance", "isAdReady"),
    # Mintegral
    ("com/mintegral", "isReady"),
    # Amazon Ads
    ("com/amazon/device/ads", "isAdReady"),
    # InMobi
    ("com/inmobi", "isReady"),
    # StartApp
    ("com/startapp", "isReady"),
    # Meta / Facebook Audience Network
    ("com/facebook/ads", "isAdReady"),
    ("com/facebook/ads", "isReady"),
    # Xiaomi ads
    ("com/xiaomi/ad", "isReady"),
    ("com/xiaomi/ad", "isAdReady"),
    # Amazon extra
    ("com/amazon/device/ads", "isReady"),
    # Vungle extra
    ("com/vungle", "isReady"),
)

# --------------------------------------------------------------------------- #
# Tier 2b — void load/prepare methods → no-op (return-void)
# --------------------------------------------------------------------------- #
_LOAD_TARGETS: tuple[tuple[str, str], ...] = (
    ("com/google/android/gms/ads", "loadAd"),
    ("com/facebook/ads", "loadAd"),
    ("com/unity3d/ads", "load"),
    ("com/unity3d/services/ads", "load"),
    ("com/applovin", "loadRewardedAd"),
    ("com/applovin", "loadInterstitial"),
    ("com/ironsource", "loadRewardedVideo"),
    ("com/ironsource", "loadInterstitial"),
    ("com/vungle", "loadAd"),
    ("com/chartboost", "cacheRewarded"),
    ("com/chartboost", "cacheInterstitial"),
    ("com/adcolony", "loadRewardedVideo"),
    ("com/mopub", "loadAd"),
    ("com/bytedance", "loadRewardedAd"),
    ("com/bytedance", "loadInterstitial"),
    ("com/mintegral", "loadRewardedVideo"),
    ("com/amazon/device/ads", "loadAd"),
    ("com/inmobi", "loadRewardedAd"),
    ("com/startapp", "loadAd"),
    ("com/facebook/ads", "loadRewardedAd"),
    ("com/xiaomi/ad", "loadRewardedAd"),
    ("com/amazon/device/ads", "loadRewardedAd"),
)

# --------------------------------------------------------------------------- #
# Tier 1 — reward-fire templates
#
# Each template synthesises a zero-amount reward object and synchronously invokes
# the app's own reward-listener callback (the payout path), then returns — no ad
# is rendered. The framework is *self-validating* and *signature-aware*:
#
#   * The listener register is derived from the real ``show(...)`` signature
#     (static vs. instance, and the listener's parameter position) — never
#     hardcoded, so overloads and static factories resolve correctly.
#   * A template only fires when the listener interface actually declares the
#     reward method with the exact signature we emit, AND the reward type is a
#     constructable ``.class`` (not a next-gen ``.interface``) declaring the
#     constructor we emit. Anything else is skipped, so the APK always
#     recompiles and never crashes on a mismatched invoke.
#
# ``reward_args`` describes the reward-method arguments: ``{"from":"reward"}``
# is the synthesised object (v0); ``{"from":"param","index":N}`` forwards the
# show method's declared parameter N (e.g. the MaxAd) through unchanged.
# --------------------------------------------------------------------------- #
_FIRE_TARGETS: tuple[dict, ...] = (
    {
        "hint": "com/google/android/gms/ads/rewarded",
        "method": "show",
        "listener": "com/google/android/gms/ads/OnUserEarnedRewardListener",
        "reward_method": "onUserEarnedReward",
        "reward_type": "com/google/android/gms/ads/reward/RewardItem",
        "reward_ctor": "(Ljava/lang/String;I)V",
        "reward_args": ({"from": "reward"},),
    },
    {
        "hint": "com/google/android/gms/ads/reward",
        "method": "show",
        "listener": "com/google/android/gms/ads/reward/RewardedVideoAdListener",
        "reward_method": "onRewarded",
        "reward_type": "com/google/android/gms/ads/reward/RewardItem",
        "reward_ctor": "(Ljava/lang/String;I)V",
        "reward_args": ({"from": "reward"},),
    },
    {
        # AppLovin MAX: static show(MaxAd, Activity, MaxRewardedAdListener);
        # onRewardedAdReceivedReward(MaxAd, MaxReward) — forward the MaxAd.
        "hint": "com/applovin/mediation/ads",
        "method": "show",
        "listener": "com/applovin/mediation/ads/MaxRewardedAdListener",
        "reward_method": "onRewardedAdReceivedReward",
        "reward_type": "com/applovin/mediation/ads/MaxReward",
        "reward_ctor": "(Ljava/lang/String;I)V",
        "reward_args": ({"from": "param", "index": 0}, {"from": "reward"}),
    },
)

# public/private/protected/static/final/synthetic/bridge modifiers before name.
_MODS = r"(?:(?:public|private|protected|static|final|synthetic|bridge)\s+)+"


def _method_regex(method: str) -> re.Pattern:
    """Match a whole method definition by name (any signature)."""
    return re.compile(
        r"\.method\s+" + _MODS + re.escape(method)
        + r"\([^)]*\)[^\n]*\n"
        r".*?"
        r"\.end\s+method",
        re.DOTALL,
    )


def _show_regex(method: str, listener: str) -> re.Pattern:
    """Match a ``show`` overload whose signature declares ``listener``."""
    return re.compile(
        r"\.method\s+" + _MODS + re.escape(method)
        + r"\([^)]*" + re.escape(listener) + r"[^)]*\)[^\n]*\n"
        r".*?"
        r"\.end\s+method",
        re.DOTALL,
    )


def _bool_regex(method: str) -> re.Pattern:
    """Match a no-arg boolean method ``name()Z`` (any modifiers)."""
    return re.compile(
        r"\.method\s+" + _MODS + re.escape(method)
        + r"\(\)Z[^\n]*\n"
        r".*?"
        r"\.end\s+method",
        re.DOTALL,
    )


# --------------------------------------------------------------------------- #
# Tier 3 — app-level completion heuristic (best-effort).
# Within the ad-SDK packages only, force no-arg boolean "reward completed /
# verified / granted" predicates to ``true`` so flows that gate the payout on a
# completion check (rather than an availability check) still grant. Boolean-only
# and class-hint scoped, so it never touches app logic or non-boolean methods.
# --------------------------------------------------------------------------- #
_COMPLETION_NAMES: tuple[str, ...] = (
    "isRewarded", "isRewardGranted", "isCompleted", "isComplete",
    "isVerified", "hasRewarded",
)

_COMPLETION_HINTS: tuple[str, ...] = (
    "gms/ads", "unity3d", "applovin", "ironsource", "vungle",
    "chartboost", "adcolony", "mopub", "bytedance", "mintegral",
    "amazon/device/ads", "inmobi", "startapp", "facebook/ads",
)


def _split_params(sig: str) -> list[str]:
    """Split a smali method-signature ``(...)`` into parameter descriptors."""
    inner = sig[1:-1]
    params: list[str] = []
    i = 0
    while i < len(inner):
        start = i
        while i < len(inner) and inner[i] == "[":
            i += 1
        if i < len(inner) and inner[i] == "L":
            i = inner.index(";", i) + 1
        else:
            i += 1
        params.append(inner[start:i])
    return params


def _param_register(index: int, is_static: bool) -> str:
    """Register of declared parameter ``index`` (0-based) for a method."""
    return f"p{index if is_static else index + 1}"


def _early_true() -> str:
    return "    .locals 1\n    const/4 v0, 0x1\n    return v0\n"


def _early_void() -> str:
    return "    .locals 0\n    return-void\n"


def _fire_body(reward_type: str, reward_ctor: str, listener: str,
               reward_method: str, invoke_args: str,
               method_sig: str) -> str:
    """Build a smali body that fires the reward listener with amount 0."""
    return (
        "    .locals 2\n"
        '    const-string v0, ""\n'
        "    const/4 v1, 0x0\n"
        f"    invoke-direct {{v0, v1}}, L{reward_type};-><init>{reward_ctor}\n"
        f"    invoke-interface {{{invoke_args}}}, "
        f"L{listener};->{reward_method}{method_sig}\n"
        "    return-void\n"
    )


def _rewrite(content: str, regex: re.Pattern, body: str,
             skip_abstract_native: bool = True) -> tuple[str, int]:
    """Replace the first whole-method match with ``head + body + .end method``."""
    count = 0
    for match in regex.finditer(content):
        full = match.group(0)
        head = full.split("\n", 1)[0]
        if skip_abstract_native and (" abstract" in head or " native" in head):
            continue
        if ".annotation" in full.split(".end method")[0]:
            continue
        replacement = head + "\n" + body + ".end method"
        content = content.replace(full, replacement, 1)
        count += 1
        break  # one rewrite per (file, target)
    return content, count


class AdsRewardPatcher(BasePatcher):
    """Grant rewarded payouts without rendering an ad (zero-length reward)."""

    def patch(self) -> int:
        total = 0
        total += self._fire()
        total += self._shape_ready()
        total += self._shape_load()
        total += self._shape_completion()
        return total

    # ---- Tier 1: reward-fire -------------------------------------------- #
    def _fire(self) -> int:
        self.log("[*] [AdsReward] Tier1: firing reward listeners (zero-ad)")
        hints = tuple(dict.fromkeys(t["hint"] for t in _FIRE_TARGETS))
        path_hints = tuple(h.replace("/", "_") for h in hints) + (
            "gms/ads/rewarded", "gms/ads/reward", "applovin/mediation/ads",
        )

        # Index app smali files by type descriptor (path → file).
        try:
            from core.smali_utils import get_all_smali_files

            all_files = [
                p.replace("\\", "/")
                for p in get_all_smali_files(self.decompiled_path)
            ]
        except Exception:  # noqa: BLE001
            all_files = []

        def _find_type_file(desc: str) -> str | None:
            rel = desc + ".smali"
            for p in all_files:
                if p == rel or p.endswith("/" + rel):
                    return p
            return None

        _src_cache: dict[str, str] = {}

        def _read_type(desc: str) -> str:
            if desc in _src_cache:
                return _src_cache[desc]
            path = _find_type_file(desc)
            src = ""
            if path:
                try:
                    with open(path, encoding="utf-8", errors="ignore") as fh:
                        src = fh.read()
                except OSError:
                    src = ""
            _src_cache[desc] = src
            return src

        def _reward_constructable(t: dict) -> bool:
            src = _read_type(t["reward_type"])
            if not src or not src.split("\n", 1)[0].startswith(".class"):
                return False
            return re.search(
                r"\.method[^\n]*<init>" + re.escape(t["reward_ctor"]), src
            ) is not None

        def _listener_declares(t: dict, method_sig: str) -> bool:
            src = _read_type(t["listener"])
            needle = re.escape(t["reward_method"] + method_sig)
            return re.search(r"\.method[^\n]*" + needle, src) is not None

        def _build(t: dict, content: str) -> tuple[str, int]:
            """Rewrite the first matching show() with a reward-fire body."""
            regex = _show_regex(t["method"], t["listener"])
            for match in regex.finditer(content):
                full = match.group(0)
                head = full.split("\n", 1)[0]
                if " abstract" in head or " native" in head:
                    continue
                if ".annotation" in full.split(".end method")[0]:
                    continue
                sig_match = re.search(r"\([^)]*\)", head)
                if not sig_match:
                    continue
                params = _split_params(sig_match.group(0))
                is_static = " static" in head
                listener_desc = f"L{t['listener']};"
                if listener_desc not in params:
                    continue
                listener_idx = params.index(listener_desc)
                listener_reg = _param_register(listener_idx, is_static)

                arg_regs: list[str] = []
                arg_descs: list[str] = []
                ok = True
                for spec in t["reward_args"]:
                    if spec["from"] == "reward":
                        arg_regs.append("v0")
                        arg_descs.append(f"L{t['reward_type']};")
                    else:
                        idx = spec["index"]
                        if idx >= len(params):
                            ok = False
                            break
                        arg_regs.append(_param_register(idx, is_static))
                        arg_descs.append(params[idx])
                if not ok:
                    continue

                method_sig = "(" + "".join(arg_descs) + ")V"
                # Self-validate: the listener must declare this exact method and
                # the reward type must be constructable, else skip (no recompile
                # break, no runtime crash on a mismatched invoke).
                if not _listener_declares(t, method_sig):
                    continue
                if not _reward_constructable(t):
                    continue

                invoke_args = ", ".join([listener_reg, *arg_regs])
                body = _fire_body(
                    t["reward_type"], t["reward_ctor"], t["listener"],
                    t["reward_method"], invoke_args, method_sig,
                )
                replacement = head + "\n" + body + ".end method"
                return content.replace(full, replacement, 1), 1
            return content, 0

        def _transform(content: str, filepath: str) -> str | None:
            norm = filepath.replace("\\", "/")
            original = content
            for t in _FIRE_TARGETS:
                hint = t["hint"]
                token = hint.split("/")[-1]
                if hint not in norm and token not in norm:
                    continue
                if (f"L{t['listener']};") not in content:
                    continue
                content, n = _build(t, content)
                if n:
                    break
            return content if content != original else None

        return self.patch_files(
            _transform, path_hints=path_hints, label="AdsReward-Fire",
        )

    # ---- Tier 2a: ready/available → true -------------------------------- #
    def _shape_ready(self) -> int:
        self.log("[*] [AdsReward] Tier2a: forcing ready/available → true")
        return self._shape(
            [(h, m, _early_true()) for h, m in _READY_TARGETS],
            label="AdsReward-Ready",
        )

    # ---- Tier 2b: load/prepare → no-op ---------------------------------- #
    def _shape_load(self) -> int:
        self.log("[*] [AdsReward] Tier2b: neutralising load/prepare (no-op)")
        return self._shape(
            [(h, m, _early_void()) for h, m in _LOAD_TARGETS],
            label="AdsReward-Load",
        )

    # ---- Tier 3: app-level completion heuristic ------------------------- #
    def _shape_completion(self) -> int:
        self.log("[*] [AdsReward] Tier3: forcing completion flags → true")
        path_hints = tuple(h.replace("/", "_") for h in _COMPLETION_HINTS)
        compiled = [(name, _bool_regex(name)) for name in _COMPLETION_NAMES]

        def _transform(content: str, filepath: str) -> str | None:
            norm = filepath.replace("\\", "/")
            if not any(h in norm or h.replace("/", "_") in norm
                       for h in _COMPLETION_HINTS):
                return None
            original = content
            for _name, regex in compiled:
                content, n = _rewrite(content, regex, _early_true())
                if n:
                    break
            return content if content != original else None

        return self.patch_files(
            _transform, path_hints=path_hints, label="AdsReward-Complete",
        )

    def _shape(self, targets: list[tuple[str, str, str]], label: str) -> int:
        hints = tuple(dict.fromkeys(h for h, _, _ in targets))
        path_hints = tuple(h.replace("/", "_") for h in hints) + (
            "gms/ads", "facebook/ads", "unity3d", "applovin", "ironsource",
            "vungle", "chartboost", "adcolony", "mopub", "bytedance",
            "mintegral", "amazon/device/ads", "inmobi", "startapp",
        )
        compiled = [(h, m, _method_regex(m), body)
                    for h, m, body in targets]

        def _transform(content: str, filepath: str) -> str | None:
            norm = filepath.replace("\\", "/")
            original = content
            for hint, _method, regex, body in compiled:
                token = hint.split("/")[-1]
                if hint not in norm and token not in norm:
                    continue
                content, n = _rewrite(content, regex, body)
                if n:
                    break
            return content if content != original else None

        return self.patch_files(
            _transform, path_hints=path_hints, label=label,
        )
