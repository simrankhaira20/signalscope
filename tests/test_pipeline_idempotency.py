"""Integration + idempotency test against the real Bronze data already on
disk (not a fixture) — consistent with this project's rule of never
faking pipeline results. run_normalization() fully rebuilds signals.parquet
from Bronze on every call (by design — see processing/silver/pipeline.py),
so re-running it twice must produce the identical signal count. The
metrics snapshot table is append-and-dedup instead, keyed on
(source_id, source_item_id, captured_at, metric_name); since captured_at
is the Bronze record's own fetched_at (not re-derived at normalize time),
running normalization twice on unchanged Bronze data must not create
duplicate snapshot rows either.

Skipped if no Bronze data has been ingested yet, since there's nothing
real to assert idempotency against.
"""
from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
BRONZE_ROOT = REPO_ROOT / "data" / "bronze"

pytestmark = pytest.mark.skipif(
    not BRONZE_ROOT.exists() or not any(BRONZE_ROOT.iterdir()),
    reason="no ingested Bronze data on disk — run scripts/run_ingestion.py first",
)


def test_run_normalization_is_idempotent_on_unchanged_bronze():
    from processing.silver.pipeline import SILVER_ROOT, run_normalization

    first = run_normalization()
    first_metrics = pd_read(SILVER_ROOT / "signal_metrics_snapshots.parquet")

    second = run_normalization()
    second_metrics = pd_read(SILVER_ROOT / "signal_metrics_snapshots.parquet")

    assert len(first) == len(second)
    assert set(first["signal_id"]) == set(second["signal_id"])
    # The append+drop_duplicates step must not double-count snapshots
    # when re-run against the same Bronze records.
    assert len(first_metrics) == len(second_metrics)


def test_full_silver_and_gold_pipeline_produces_consistent_non_empty_tables():
    from processing.gold.build_gold import run_gold_analytics
    from processing.silver.pipeline import (
        load_all_silver,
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

    silver = load_all_silver()
    assert len(silver["signals"]) > 0
    # Every signal_entities link must point at a real signal and a real
    # seed entity — a dangling foreign key would mean Gold aggregation
    # is silently dropping or misattributing attention.
    entity_ids = set(silver["entities"]["entity_id"])
    signal_ids = set(silver["signals"]["signal_id"])
    for row in silver["signal_entities"].to_dict("records"):
        assert row["signal_id"] in signal_ids
        assert row["entity_id"] in entity_ids


def pd_read(path: Path):
    import pandas as pd

    return pd.read_parquet(path) if path.exists() else pd.DataFrame()
