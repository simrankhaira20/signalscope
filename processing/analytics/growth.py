"""Baseline-aware growth classification for entity and topic momentum.

processing/gold/build_gold.py computes a mathematically correct
percentage change between two adjacent 7-day windows. That number alone
is misleading when the preceding window is tiny: a swing from 1 signal
to 52 is "+5100%" and a swing from 9 to 10 is "+11%", even though the
first is weaker evidence of a real trend, not stronger. This module
turns the raw current/preceding counts into a conservative category
that says what the number can and can't support, so neither the API nor
the frontend has to re-derive (or inconsistently re-derive) that
judgment.

Thresholds are deliberately NOT tuned to flatter today's dashboard. They
were set by inspecting this project's actual gold_entity_momentum
output (see tests/test_growth_classification.py and the audit in the
UI/UX session that added this module): across every entity/topic with a
"measured" status in the live corpus, the largest observed preceding-
period count was 4. MIN_RELIABLE_BASELINE is set to 10 -- comfortably
above every baseline this corpus currently produces -- specifically so
it does NOT retroactively validate any of today's numbers; it will only
start calling a baseline "reliable" once real data volume grows past
what exists right now. That is a feature, not an oversight: a threshold
chosen to make today's entities look "reliable" would defeat the point
of this module.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

# A preceding-period count below this is too small for a percentage
# computed against it to mean much -- a one-signal swing against a
# baseline of 1-4 (the entire observed range of "measured" baselines in
# this corpus today) produces triple- and quadruple-digit percentages
# that are arithmetically correct and analytically close to noise.
MIN_RELIABLE_BASELINE = 10

# An absolute swing smaller than this, even against a reliable baseline,
# is treated as noise rather than a trend -- e.g. 40 -> 43 is "+7.5%"
# but only 3 more signals, well within plausible day-to-day variance
# for a corpus this size.
MIN_MEANINGFUL_ABSOLUTE_CHANGE = 5

CATEGORY_LABELS = {
    "insufficient_history": "Insufficient history",
    "early_signal": "Early signal",
    "low_baseline": "Low baseline",
    "stable": "Stable",
    "rising": "Rising",
    "sustained_growth": "Sustained growth",
    "declining": "Declining",
}


@dataclass
class GrowthAssessment:
    category: str
    category_label: str
    low_baseline: bool
    absolute_change: int | None
    momentum_pct: float | None
    explanation: str

    def to_dict(self) -> dict:
        return asdict(self)


def _explain(
    category: str,
    current: int,
    preceding: int,
    pct: float | None,
    absolute_change: int | None,
) -> str:
    if category == "early_signal":
        return (
            f"{current} signal{'s' if current != 1 else ''} in the most recent window — this entity/topic has "
            "no comparable prior window yet, so there is nothing to compare against."
        )
    if category == "insufficient_history":
        return (
            f"{current} vs {preceding} signals — the preceding window had no activity, so a percentage change "
            "can't be computed. This does not necessarily mean growth; it may mean the preceding window was quiet."
        )
    sign = "+" if (absolute_change or 0) >= 0 else ""
    base = f"{current} vs {preceding} signals ({sign}{absolute_change}, {sign}{pct}%)"
    if category == "low_baseline":
        return f"{base} — the preceding count is too small ({preceding} < {MIN_RELIABLE_BASELINE}) for this percentage to be reliable."
    if category == "stable":
        return f"{base} — change is within normal variance for this volume."
    if category == "rising":
        return f"{base} — a meaningful increase against a reliable baseline."
    if category == "sustained_growth":
        return f"{base} — the increase has persisted across two consecutive comparison windows."
    if category == "declining":
        return f"{base} — a meaningful decrease against a reliable baseline."
    return base


def classify_growth(
    current_period_count: int,
    preceding_period_count: int,
    momentum_status: str,
    earlier_period_count: int | None = None,
) -> GrowthAssessment:
    """momentum_status is whatever build_gold.py already computed:
    "measured" | "insufficient_history" | "new_or_insufficient_history".
    earlier_period_count, if given, is the count for the comparison
    window immediately before `preceding` (i.e. one more period back) --
    used only to tell a one-off increase apart from one that has already
    persisted across two consecutive windows.
    """
    if momentum_status == "new_or_insufficient_history":
        category = "early_signal"
        return GrowthAssessment(
            category=category,
            category_label=CATEGORY_LABELS[category],
            low_baseline=False,
            absolute_change=None,
            momentum_pct=None,
            explanation=_explain(category, current_period_count, preceding_period_count, None, None),
        )
    if momentum_status == "insufficient_history":
        category = "insufficient_history"
        return GrowthAssessment(
            category=category,
            category_label=CATEGORY_LABELS[category],
            low_baseline=False,
            absolute_change=None,
            momentum_pct=None,
            explanation=_explain(category, current_period_count, preceding_period_count, None, None),
        )

    # momentum_status == "measured" implies preceding_period_count > 0
    # (build_gold.py only sets "measured" in that case), so this division
    # is always safe here -- never used as a general-purpose formula.
    absolute_change = current_period_count - preceding_period_count
    pct = round(absolute_change / preceding_period_count * 100, 1)
    low_baseline = preceding_period_count < MIN_RELIABLE_BASELINE

    if low_baseline:
        category = "low_baseline"
    elif abs(absolute_change) < MIN_MEANINGFUL_ABSOLUTE_CHANGE:
        category = "stable"
    elif absolute_change > 0:
        already_rising = earlier_period_count is not None and preceding_period_count > earlier_period_count
        category = "sustained_growth" if already_rising else "rising"
    else:
        category = "declining"

    return GrowthAssessment(
        category=category,
        category_label=CATEGORY_LABELS[category],
        low_baseline=low_baseline,
        absolute_change=absolute_change,
        momentum_pct=pct,
        explanation=_explain(category, current_period_count, preceding_period_count, pct, absolute_change),
    )
