"""Regression test for a real, high-impact bug found by inspection (not
yet seen through the UI, unlike the future-dates bug in
test_build_gold_future_dates.py): pd.to_datetime(df["published_at"],
utc=True, errors="coerce") with no explicit format= silently coerced
~half of all real rows to NaT. published_at mixes date-only strings
(openalex: "2026-04-30") with full ISO datetimes (every other source:
"2026-12-07T21:23:08.000Z") — pandas infers one format from the first
value and applies it to the whole column, silently dropping every row
whose format doesn't match that guess instead of parsing it per-element.

Verified directly against data/silver/signals.parquet during this
session: 418 of 827 rows (every openalex, huggingface, and bluesky
record) became NaT without format="ISO8601", and 0 did with it.

This test reproduces the same mixed-format shape without touching real
on-disk data, by monkeypatching load_all_silver() and GOLD_ROOT.
"""
from __future__ import annotations

import pandas as pd
import pytest


@pytest.fixture
def mixed_format_silver(monkeypatch, tmp_path):
    import processing.gold.build_gold as build_gold_module

    signals = pd.DataFrame(
        [
            # date-only, like real openalex rows
            {"signal_id": "s1", "source_id": "openalex", "signal_type": "paper", "published_at": "2026-04-30", "url": "u1", "is_primary": True},
            # full ISO datetime, like every other real source
            {"signal_id": "s2", "source_id": "hackernews", "signal_type": "discussion", "published_at": "2026-12-09T21:23:08.000Z", "url": "u2", "is_primary": True},
            {"signal_id": "s3", "source_id": "huggingface", "signal_type": "model", "published_at": "2026-05-15", "url": "u3", "is_primary": True},
        ]
    )
    empty_links = pd.DataFrame(columns=["signal_id", "entity_id", "confidence", "match_method"])
    empty_topics = pd.DataFrame(columns=["signal_id", "topic", "confidence"])
    empty_metrics = pd.DataFrame(columns=["signal_id", "source_id", "source_item_id", "captured_at", "metric_name", "metric_value"])

    def fake_load_all_silver():
        return {
            "signals": signals,
            "signal_entities": empty_links,
            "signal_topics": empty_topics,
            "signal_relationships": pd.DataFrame(),
            "entities": pd.DataFrame(),
            "signal_metrics_snapshots": empty_metrics,
        }

    monkeypatch.setattr(build_gold_module, "load_all_silver", fake_load_all_silver)
    monkeypatch.setattr(build_gold_module, "GOLD_ROOT", tmp_path)
    return build_gold_module


def test_mixed_published_at_formats_are_not_silently_dropped(mixed_format_silver):
    mixed_format_silver.run_gold_analytics()
    daily = pd.read_parquet(mixed_format_silver.GOLD_ROOT / "gold_signal_daily.parquet")
    # All three sources have a real published_date and must contribute --
    # the bug this guards against made the date-only ones vanish entirely.
    assert set(daily["source_id"]) == {"openalex", "hackernews", "huggingface"}
    assert daily["signal_count"].sum() == 3
