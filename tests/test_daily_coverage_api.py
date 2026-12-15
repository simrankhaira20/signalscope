"""Regression test for /api/trends/daily_coverage, added so Trend
Explorer can tell a real zero (the topic had no mentions on a day the
corpus was otherwise active) apart from a day the corpus has no
coverage for at all (e.g. before systematic backfill, or an outage) --
neither is visible from gold_topic_trends alone, which only has rows
for (date, topic) pairs with at least one classified signal.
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
        "CREATE TABLE gold_signal_daily (published_date DATE, source_id VARCHAR, signal_type VARCHAR, signal_count INTEGER)"
    )
    con.execute(
        "INSERT INTO gold_signal_daily VALUES "
        "('2026-01-05','gdelt','news',3),"
        "('2026-01-05','arxiv','paper',1),"  # same date, different source -- must dedup to one entry
        "('2026-03-20','github','repo',2),"
        "('2025-11-01','gdelt','news',1)"  # before date_from filter
    )
    monkeypatch.setattr(api_main, "_connection", con)
    return TestClient(api_main.app)


def test_daily_coverage_dedups_dates_across_sources(client):
    resp = client.get("/api/trends/daily_coverage")
    assert resp.status_code == 200
    dates = resp.json()
    assert dates == ["2025-11-01", "2026-01-05", "2026-03-20"]


def test_daily_coverage_respects_date_from(client):
    resp = client.get("/api/trends/daily_coverage?date_from=2026-01-01")
    assert resp.status_code == 200
    assert resp.json() == ["2026-01-05", "2026-03-20"]


def test_daily_coverage_shows_the_real_gap_between_sparse_months(client):
    resp = client.get("/api/trends/daily_coverage?date_from=2026-01-01")
    dates = resp.json()
    # The corpus has no coverage at all between these two dates -- a
    # topic with zero mentions in that gap is "no data," not "zero."
    assert "2026-01-05" in dates
    assert "2026-03-20" in dates
    assert "2026-02-01" not in dates
