from processing.analytics.growth import (
    MIN_MEANINGFUL_ABSOLUTE_CHANGE,
    MIN_RELIABLE_BASELINE,
    classify_growth,
)


def test_one_to_many_increase_from_tiny_baseline_is_low_baseline_not_rising():
    # The exact real-world case this module exists to fix: 52 vs 1 is
    # mathematically "+5100%" but must never be presented as a confident
    # trend -- the baseline (1) is far below MIN_RELIABLE_BASELINE.
    result = classify_growth(52, 1, "measured")
    assert result.category == "low_baseline"
    assert result.low_baseline is True
    assert result.momentum_pct == 5100.0
    assert result.absolute_change == 51
    assert "52 vs 1" in result.explanation


def test_zero_preceding_activity_is_insufficient_history_never_a_percentage():
    result = classify_growth(11, 0, "insufficient_history")
    assert result.category == "insufficient_history"
    assert result.momentum_pct is None
    assert "11" in result.explanation


def test_brand_new_entity_with_no_prior_window_is_early_signal():
    result = classify_growth(3, 0, "new_or_insufficient_history")
    assert result.category == "early_signal"
    assert result.momentum_pct is None


def test_single_day_spike_then_decline_is_declining_not_rising():
    # current period collapsed relative to preceding, against a reliable
    # baseline -- must read as declining, not get folded into "stable."
    result = classify_growth(current_period_count=12, preceding_period_count=40, momentum_status="measured")
    assert result.category == "declining"
    assert result.absolute_change == -28


def test_increase_sustained_across_two_consecutive_windows_is_sustained_growth():
    # preceding (20) > earlier (12): already rising before this window too,
    # and current (35) > preceding (20): still rising now.
    result = classify_growth(
        current_period_count=35, preceding_period_count=20, momentum_status="measured", earlier_period_count=12
    )
    assert result.category == "sustained_growth"


def test_one_off_increase_without_a_prior_rising_window_is_rising_not_sustained():
    # preceding (20) <= earlier (25): the window before this one was
    # actually higher, so this is a single bounce, not a persisting trend.
    result = classify_growth(
        current_period_count=35, preceding_period_count=20, momentum_status="measured", earlier_period_count=25
    )
    assert result.category == "rising"


def test_small_absolute_change_against_a_reliable_baseline_is_stable():
    result = classify_growth(current_period_count=42, preceding_period_count=40, momentum_status="measured")
    assert result.category == "stable"
    assert result.absolute_change == 2


def test_boundary_at_min_reliable_baseline_is_inclusive_of_reliability():
    # preceding exactly at the threshold must NOT be flagged low_baseline.
    result = classify_growth(
        current_period_count=MIN_RELIABLE_BASELINE + MIN_MEANINGFUL_ABSOLUTE_CHANGE,
        preceding_period_count=MIN_RELIABLE_BASELINE,
        momentum_status="measured",
    )
    assert result.low_baseline is False
    assert result.category in ("rising", "sustained_growth")


def test_boundary_just_below_min_reliable_baseline_is_low_baseline():
    result = classify_growth(
        current_period_count=MIN_RELIABLE_BASELINE,
        preceding_period_count=MIN_RELIABLE_BASELINE - 1,
        momentum_status="measured",
    )
    assert result.low_baseline is True
    assert result.category == "low_baseline"


def test_explanation_always_includes_both_absolute_and_relative_change_when_measured():
    result = classify_growth(current_period_count=30, preceding_period_count=15, momentum_status="measured")
    assert "30" in result.explanation and "15" in result.explanation
    assert "%" in result.explanation
    assert result.momentum_pct is not None
    assert result.absolute_change is not None


def test_category_label_is_human_readable_for_every_category():
    from processing.analytics.growth import CATEGORY_LABELS

    for category, label in CATEGORY_LABELS.items():
        assert label and label[0].isupper()
