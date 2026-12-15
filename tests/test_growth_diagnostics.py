"""Regression tests for the growth-diagnostics endpoint
(api/main.py's _growth_diagnostics / /api/analytics/growth_diagnostics),
covering the spike-validation scenarios the product spec calls out by
name: a single source dominating a spike, a spike caused by duplicate/
repeated content, mixed source publication frequencies, and a source
outage followed by recovery. Each test builds the minimal real signal
rows the diagnostics are computed from and checks the returned factors
match -- nothing here is a statistical estimate, so there's no
tolerance/threshold math to get subtly wrong, just counts.
"""
from __future__ import annotations

import duckdb
import pytest
from fastapi.testclient import TestClient

import api.main as api_main


@pytest.fixture
def client(monkeypatch):
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE gold_entity_momentum (entity_id VARCHAR, current_period_count INTEGER, "
        "preceding_period_count INTEGER, momentum_pct DOUBLE, momentum_status VARCHAR, entity_anchor_date DATE, "
        "growth_category VARCHAR, growth_label VARCHAR, growth_explanation VARCHAR, low_baseline BOOLEAN)"
    )
    con.execute(
        "INSERT INTO gold_entity_momentum VALUES "
        "('ent-dominant', 10, 2, 400.0, 'measured', '2026-12-14', 'low_baseline', 'Low baseline', 'x', true),"
        "('ent-duplicate', 5, 2, 150.0, 'measured', '2026-12-14', 'low_baseline', 'Low baseline', 'x', true),"
        "('ent-mixed', 10, 2, 400.0, 'measured', '2026-12-14', 'low_baseline', 'Low baseline', 'x', true),"
        "('ent-recovery', 12, 1, 1100.0, 'measured', '2026-12-14', 'low_baseline', 'Low baseline', 'x', true)"
    )
    con.execute("CREATE TABLE gold_topic_momentum (topic VARCHAR, current_period_count INTEGER)")

    con.execute(
        "CREATE TABLE signals (signal_id VARCHAR, source_id VARCHAR, title VARCHAR, url VARCHAR, "
        "published_at TIMESTAMP, discovered_at VARCHAR, is_primary BOOLEAN)"
    )
    con.execute("CREATE TABLE signal_entities (signal_id VARCHAR, entity_id VARCHAR, match_method VARCHAR)")

    # ent-dominant: 8 of 10 signals (80%) from github in the current
    # 7-day window (2026-12-08 .. 2026-12-14) -- above the 0.7 threshold.
    for i in range(8):
        sid = f"dom-gh-{i}"
        con.execute(
            "INSERT INTO signals VALUES (?, 'github', 't', 'u', ?, ?, true)",
            [sid, f"2026-12-{10 + i % 4:02d}T00:00:00", f"2026-12-{10 + i % 4:02d}T00:05:00Z"],
        )
        con.execute("INSERT INTO signal_entities VALUES (?, 'ent-dominant', 'alias')", [sid])
    for i in range(2):
        sid = f"dom-arxiv-{i}"
        con.execute(
            "INSERT INTO signals VALUES (?, 'arxiv', 't', 'u', ?, ?, true)",
            [sid, f"2026-12-1{i}T00:00:00", f"2026-12-1{i}T00:05:00Z"],
        )
        con.execute("INSERT INTO signal_entities VALUES (?, 'ent-dominant', 'alias')", [sid])

    # ent-duplicate: 5 primary signals + 3 non-primary duplicate-group
    # members of the same repost -- the spike should be explainable by
    # "this many of the current window's raw rows are duplicates of each
    # other," not counted as 8 independent confirmations.
    for i in range(5):
        sid = f"dup-primary-{i}"
        con.execute(
            "INSERT INTO signals VALUES (?, 'hackernews', 't', 'u', ?, ?, true)",
            [sid, f"2026-12-1{i}T00:00:00", f"2026-12-1{i}T00:05:00Z"],
        )
        con.execute("INSERT INTO signal_entities VALUES (?, 'ent-duplicate', 'alias')", [sid])
    for i in range(3):
        sid = f"dup-copy-{i}"
        con.execute(
            "INSERT INTO signals VALUES (?, 'bluesky', 't dup', 'u', ?, ?, false)",
            [sid, "2026-12-12T00:00:00", "2026-12-12T00:05:00Z"],
        )
        con.execute("INSERT INTO signal_entities VALUES (?, 'ent-duplicate', 'alias')", [sid])

    # ent-mixed: three sources with deliberately uneven counts (5/3/2),
    # none individually at or above the 0.7 dominant-source threshold --
    # arxiv publishes in weekly batches, hackernews daily, so the raw
    # counts differ by cadence alone, not because one source is spiking.
    for src, count in [("arxiv", 5), ("hackernews", 3), ("gdelt", 2)]:
        for i in range(count):
            sid = f"mixed-{src}-{i}"
            con.execute(
                "INSERT INTO signals VALUES (?, ?, 't', 'u', ?, ?, true)",
                [sid, src, f"2026-12-1{i % 5}T00:00:00", f"2026-12-1{i % 5}T0{i}:00:00Z"],
            )
            con.execute("INSERT INTO signal_entities VALUES (?, 'ent-mixed', 'alias')", [sid])

    # ent-recovery: a source outage (just 1 signal) 20+ days before the
    # anchor, then a real recovery inside the current 7-day window. The
    # diagnostics must only reflect the current window, not quietly pull
    # in the old pre-outage signal.
    con.execute(
        "INSERT INTO signals VALUES ('rec-old', 'gdelt', 'before the outage', 'u', '2026-11-10T00:00:00', "
        "'2026-11-10T00:05:00Z', true)"
    )
    con.execute("INSERT INTO signal_entities VALUES ('rec-old', 'ent-recovery', 'alias')")
    for i in range(12):
        sid = f"rec-new-{i}"
        con.execute(
            "INSERT INTO signals VALUES (?, 'gdelt', 't', 'u', ?, ?, true)",
            [sid, f"2026-12-{9 + i % 5:02d}T00:00:00", f"2026-12-{9 + i % 5:02d}T00:05:00Z"],
        )
        con.execute("INSERT INTO signal_entities VALUES (?, 'ent-recovery', 'alias')", [sid])

    monkeypatch.setattr(api_main, "_connection", con)
    return TestClient(api_main.app)


def test_single_source_dominated_spike_flags_the_dominant_source(client):
    resp = client.get("/api/analytics/growth_diagnostics?entity_id=ent-dominant")
    assert resp.status_code == 200
    body = resp.json()
    assert body["dominant_source"] == "github"
    github_row = next(s for s in body["source_contribution"] if s["source_id"] == "github")
    assert github_row["share"] == 0.8


def test_duplicate_caused_spike_excludes_duplicates_from_the_count(client):
    resp = client.get("/api/analytics/growth_diagnostics?entity_id=ent-duplicate")
    assert resp.status_code == 200
    body = resp.json()
    assert body["duplicate_signal_count"] == 3
    assert sum(s["signal_count"] for s in body["source_contribution"]) == 5


def test_mixed_source_frequencies_do_not_falsely_flag_a_dominant_source(client):
    resp = client.get("/api/analytics/growth_diagnostics?entity_id=ent-mixed")
    assert resp.status_code == 200
    body = resp.json()
    assert body["dominant_source"] is None
    shares = {s["source_id"]: s["share"] for s in body["source_contribution"]}
    assert shares == {"arxiv": 0.5, "hackernews": 0.3, "gdelt": 0.2}


def test_outage_then_recovery_only_reflects_the_current_window(client):
    resp = client.get("/api/analytics/growth_diagnostics?entity_id=ent-recovery")
    assert resp.status_code == 200
    body = resp.json()
    assert body["current_period_count"] == 12
    sample_ids = {s["signal_id"] for s in body["sample_signals"]}
    assert "rec-old" not in sample_ids
    assert body["sufficient_evidence"] is True
