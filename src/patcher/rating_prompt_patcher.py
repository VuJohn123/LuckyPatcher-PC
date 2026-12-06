"""
Rating-prompt disabler — suppress "rate us" / in-app review popups.

Neutralizes the show / request methods of common rating prompts and the
boolean "should I show it" gates:

  - void: ``showRateDialog``, ``showRatingDialog``, ``requestReview``,
    ``launchReview``, ``showRateApp``, ``promptForRating`` -> ``return-void``
  - bool: ``shouldShowRateDialog``, ``isRateDialogDue``, ``shouldPromptForRating``
    -> ``return false``

Conservative & idempotent (abstract/native/annotated methods skipped; second
run = 0). Pattern-based: unusual method names may not match.
"""
from __future__ import annotations

import logging

from patcher.base import BasePatcher
from patcher.smali_transforms import neutralize

logger = logging.getLogger(__name__)

# (class-hint, method, return-kind)
_TARGETS: tuple[tuple[str | None, str, str], ...] = (
    (None, "showRateDialog", "void"),
    (None, "showRatingDialog", "void"),
    (None, "showRateApp", "void"),
    (None, "showRateDialog", "void"),
    (None, "requestReview", "void"),
    (None, "launchReview", "void"),
    (None, "promptForRating", "void"),
    (None, "onRateButtonClick", "void"),
    (None, "showRate", "void"),
    (None, "shouldShowRateDialog", "bool"),
    (None, "isRateDialogDue", "bool"),
    (None, "shouldPromptForRating", "bool"),
    (None, "shouldShowRating", "bool"),
    # Appirater / RateThisApp style helpers
    ("com/dlewandowski/appirater", "showRateDialog", "void"),
    ("jp/co/mixi/ratethisapp", "showRateDialog", "void"),
    # Extra rating-gate names
    (None, "showReviewDialog", "void"),
    (None, "launchRateApp", "void"),
    (None, "maybeShowRateDialog", "void"),
    (None, "onRateNow", "void"),
    (None, "shouldShowNps", "bool"),
)

_KEYWORDS = (
    "showRateDialog",
    "showRatingDialog",
    "requestReview",
    "launchReview",
    "shouldShowRateDialog",
    "isRateDialogDue",
    "promptForRating",
    "onRateButtonClick",
    "shouldShowRating",
    "RateThisApp",
    "Appirater",
    "showReviewDialog",
    "launchRateApp",
    "maybeShowRateDialog",
    "onRateNow",
    "shouldShowNps",
)


class RatingPromptPatcher(BasePatcher):
    """Suppress in-app rating / review prompts (idempotent)."""

    def patch(self) -> int:
        self._log_traced(
            "[*] [RatingPrompt] Suppressing in-app rating / review prompts"
        )

        def _transform(content: str, filepath: str) -> str | None:
            norm = filepath.replace("\\", "/")
            new_content, n = neutralize(content, _TARGETS, norm)
            return new_content if n else None

        return self.patch_files(
            _transform,
            prefilter_keywords=_KEYWORDS,
            label="RatingPrompt",
        )
