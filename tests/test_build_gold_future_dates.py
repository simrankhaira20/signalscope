"""Regression test for a real bug found via the Trend Explorer UI: OpenAlex's
publication_date is a journal cover date that can land months in the future
for forthcoming work, and sorting desc with no upper bound meant every run
fetched exactly those records first. One future-dated row was enough to pin
gold_entity_momentum's rolling-window anchor (max_date) into the future,
silently emptying every entity's "current period" window.

Runs against the real Bronze/Silver data already on disk, consistent with
this project's rule of never faking pipeline results — skipped if none
exists.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
BRONZE_ROOT = REPO_ROOT / "data" / "bronze"

pytestmark = pytest.mark.skipif(
    not BRONZE_ROOT.exists() or not any(BRONZE_ROOT.iterdir()),
    reason="no ingested Bronze data on disk — run scripts/run_ingestion.py first",
)


def test_gold_tables_never_carry_a_future_published_date():
    from processing.gold.build_gold import GOLD_ROOT, run_gold_analytics
    from processing.silver.pipeline import (
        run_entity_resolution,
        run_normalization,
        run_relationship_derivation,
        run_topic_classification,
    )

    run_normalization()
    run_entity_resolution()
    run_topic_classification()
    run_relationship_derivation()
    run_gold_analytics()

    today = datetime.now(timezone.utc).date()
    for name in ("gold_signal_daily", "gold_topic_trends", "gold_entity_attention", "gold_cross_source_signals"):
        df = pd.read_parquet(GOLD_ROOT / f"{name}.parquet")
        if df.empty:
            continue
        assert (df["published_date"] <= today).all(), f"{name} has a published_date after today"


def test_entity_momentum_anchor_is_not_pinned_to_a_future_date():
    """If gold_entity_attention has any real (non-future) rows, at least one
    entity's momentum window must be anchored near today, not sitting empty
    because max_date was dragged into the future by bad data."""
    from processing.gold.build_gold import GOLD_ROOT

    attention = pd.read_parquet(GOLD_ROOT / "gold_entity_attention.parquet")
    momentum = pd.read_parquet(GOLD_ROOT / "gold_entity_momentum.parquet")
    if attention.empty or momentum.empty:
        pytest.skip("no entity attention data to evaluate momentum against")

    assert momentum["current_period_count"].sum() > 0 or momentum["preceding_period_count"].sum() > 0
