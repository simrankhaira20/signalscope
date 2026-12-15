"""Regression test for a real bug found during the Phase 6 "validate all
displayed numbers" audit: run_gold_analytics() aggregated the full
signals table (duplicate-group members included) into every Gold table
-- daily volume, source distribution, entity/topic attention, momentum
-- while the rest of the product (/api/overview/totals,
/api/overview/recent_signals, /api/signals, Signal Explorer) already
treats is_primary=true as the canonical signal set. A duplicate signal
with a confirmed entity/topic link silently inflated that entity's or
topic's attention count with no corresponding increase in the canonical
total shown elsewhere on the page.

Verified against real data before the fix: gold_source_distribution
summed to 847 (all rows) instead of 841 (canonical), and a duplicated
"Microsoft CEO..." story inflated Microsoft's entity-attention count by
its repost copies.
"""
from __future__ import annotations

import pandas as pd
import pytest


@pytest.fixture
def silver_with_a_duplicate_group(monkeypatch, tmp_path):
    import processing.gold.build_gold as build_gold_module

    signals = pd.DataFrame(
        [
            {
                "signal_id": "primary-1",
                "source_id": "gdelt",
                "signal_type": "news",
                "published_at": "2026-12-10T00:00:00Z",
                "url": "u1",
                "is_primary": True,
                "duplicate_group_id": None,
            },
            # Two reposts of the same story, correctly marked non-primary
            # by dedup, but each with its own confirmed entity link (a
            # real shape: entity resolution runs over every Silver row,
            # not just primary ones).
            {
                "signal_id": "dup-1",
                "source_id": "hackernews",
                "signal_type": "discussion",
                "published_at": "2026-12-10T01:00:00Z",
                "url": "u1",
                "is_primary": False,
                "duplicate_group_id": "g1",
            },
            {
                "signal_id": "dup-2",
                "source_id": "bluesky",
                "signal_type": "social_post",
                "published_at": "2026-12-10T02:00:00Z",
                "url": "u1",
                "is_primary": False,
                "duplicate_group_id": "g1",
            },
        ]
    )
    links = pd.DataFrame(
        [
            {"signal_id": "primary-1", "entity_id": "org-microsoft", "confidence": 1.0, "match_method": "alias"},
            {"signal_id": "dup-1", "entity_id": "org-microsoft", "confidence": 1.0, "match_method": "alias"},
            {"signal_id": "dup-2", "entity_id": "org-microsoft", "confidence": 1.0, "match_method": "alias"},
        ]
    )
    empty_topics = pd.DataFrame(columns=["signal_id", "topic", "confidence"])
    empty_metrics = pd.DataFrame(
        columns=["signal_id", "source_id", "source_item_id", "captured_at", "metric_name", "metric_value"]
    )

    def fake_load_all_silver():
        return {
            "signals": signals,
            "signal_entities": links,
            "signal_topics": empty_topics,
            "signal_relationships": pd.DataFrame(),
            "entities": pd.DataFrame(),
            "signal_metrics_snapshots": empty_metrics,
        }

    monkeypatch.setattr(build_gold_module, "load_all_silver", fake_load_all_silver)
    monkeypatch.setattr(build_gold_module, "GOLD_ROOT", tmp_path)
    return build_gold_module


def test_source_distribution_excludes_duplicate_group_members(silver_with_a_duplicate_group):
    silver_with_a_duplicate_group.run_gold_analytics()
    dist = pd.read_parquet(silver_with_a_duplicate_group.GOLD_ROOT / "gold_source_distribution.parquet")
    # Only the primary row (gdelt) should be counted -- the two reposts
    # (hackernews, bluesky) are duplicates of the same underlying story.
    assert dist["signal_count"].sum() == 1
    assert set(dist["source_id"]) == {"gdelt"}


def test_entity_attention_excludes_duplicate_group_members(silver_with_a_duplicate_group):
    silver_with_a_duplicate_group.run_gold_analytics()
    attention = pd.read_parquet(silver_with_a_duplicate_group.GOLD_ROOT / "gold_entity_attention.parquet")
    microsoft = attention[attention["entity_id"] == "org-microsoft"]
    # Without the fix this would be 3 (one per duplicate-group member).
    assert microsoft["signal_count"].sum() == 1


def test_signal_daily_excludes_duplicate_group_members(silver_with_a_duplicate_group):
    silver_with_a_duplicate_group.run_gold_analytics()
    daily = pd.read_parquet(silver_with_a_duplicate_group.GOLD_ROOT / "gold_signal_daily.parquet")
    assert daily["signal_count"].sum() == 1


@pytest.fixture
def silver_with_a_duplicate_group_and_topic_links(monkeypatch, tmp_path):
    # Same repost group as above, but this time the same story also has
    # a confirmed topic classification on every copy -- the
    # "repeated-content-caused topic spike" scenario: one real story,
    # reposted across sources, should not look like three independent
    # pieces of evidence that a topic is spiking.
    import processing.gold.build_gold as build_gold_module

    signals = pd.DataFrame(
        [
            {
                "signal_id": "primary-1",
                "source_id": "gdelt",
                "signal_type": "news",
                "published_at": "2026-12-10T00:00:00Z",
                "url": "u1",
                "is_primary": True,
                "duplicate_group_id": None,
            },
            {
                "signal_id": "dup-1",
                "source_id": "hackernews",
                "signal_type": "discussion",
                "published_at": "2026-12-10T01:00:00Z",
                "url": "u1",
                "is_primary": False,
                "duplicate_group_id": "g1",
            },
            {
                "signal_id": "dup-2",
                "source_id": "bluesky",
                "signal_type": "social_post",
                "published_at": "2026-12-10T02:00:00Z",
                "url": "u1",
                "is_primary": False,
                "duplicate_group_id": "g1",
            },
        ]
    )
    topics = pd.DataFrame(
        [
            {"signal_id": "primary-1", "topic": "AI Safety", "confidence": 1.0},
            {"signal_id": "dup-1", "topic": "AI Safety", "confidence": 1.0},
            {"signal_id": "dup-2", "topic": "AI Safety", "confidence": 1.0},
        ]
    )
    empty_links = pd.DataFrame(columns=["signal_id", "entity_id", "confidence", "match_method"])
    empty_metrics = pd.DataFrame(
        columns=["signal_id", "source_id", "source_item_id", "captured_at", "metric_name", "metric_value"]
    )

    def fake_load_all_silver():
        return {
            "signals": signals,
            "signal_entities": empty_links,
            "signal_topics": topics,
            "signal_relationships": pd.DataFrame(),
            "entities": pd.DataFrame(),
            "signal_metrics_snapshots": empty_metrics,
        }

    monkeypatch.setattr(build_gold_module, "load_all_silver", fake_load_all_silver)
    monkeypatch.setattr(build_gold_module, "GOLD_ROOT", tmp_path)
    return build_gold_module


def test_topic_trends_excludes_duplicate_group_members(silver_with_a_duplicate_group_and_topic_links):
    silver_with_a_duplicate_group_and_topic_links.run_gold_analytics()
    trends = pd.read_parquet(silver_with_a_duplicate_group_and_topic_links.GOLD_ROOT / "gold_topic_trends.parquet")
    ai_safety = trends[trends["topic"] == "AI Safety"]
    # Without the fix this would be 3 -- one repost being counted as
    # three separate pieces of evidence that the topic is trending.
    assert ai_safety["signal_count"].sum() == 1
