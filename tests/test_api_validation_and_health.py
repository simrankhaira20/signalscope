"""Regression tests for real bugs found by probing the actual running
API (not hypothesized): /api/signals?limit=-1&offset=-5 returned a raw
500 (Internal Server Error) straight from DuckDB; /api/signals?limit=999999999
returned 200 with no bound at all; /api/trends/topics?date_from=garbage
raised an unhandled 500 (gold_topic_trends.published_date is a real DATE
column, so DuckDB can't implicitly cast "garbage"); /api/signals?date_from=not-a-date
instead returned 200 with an empty result (signals.published_at is
VARCHAR, so the comparison just silently matched nothing) -- a typo
looked identical to "no data for that range." All four are now a clean,
predictable 422 (FastAPI's own Query validation) or 400 (explicit date
validation) instead.

Builds a minimal in-memory DuckDB schema and monkeypatches
api.main._init_connection so the real api.main:app runs against it --
no dependency on the real on-disk signalscope.duckdb file (which a dev
server may already hold open) and no network calls.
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
        "CREATE TABLE signals (signal_id VARCHAR, source_id VARCHAR, signal_type VARCHAR, title VARCHAR, "
        "description VARCHAR, url VARCHAR, author VARCHAR, published_at VARCHAR, discovered_at VARCHAR, "
        "is_primary BOOLEAN, duplicate_group_id VARCHAR, content_hash VARCHAR)"
    )
    con.execute(
        "INSERT INTO signals VALUES "
        "('s1','gdelt','news','Title 1','d1','u1','a1','2026-12-01T00:00:00Z','2026-12-01T00:00:00Z',true,NULL,'h1'),"
        "('s2','arxiv','paper','Title 2','d2','u2','a2','2026-12-02T00:00:00Z','2026-12-02T00:00:00Z',true,NULL,'h2')"
    )
    con.execute("CREATE TABLE gold_topic_trends (published_date DATE, topic VARCHAR, signal_count INTEGER)")
    con.execute("INSERT INTO gold_topic_trends VALUES (DATE '2026-12-01', 'LLMs', 3)")
    con.execute("CREATE TABLE entities (entity_id VARCHAR, canonical_name VARCHAR, entity_type VARCHAR)")
    con.execute("CREATE TABLE gold_entity_attention (published_date DATE, entity_id VARCHAR, signal_count INTEGER)")
    con.execute("CREATE TABLE gold_entity_momentum (entity_id VARCHAR, current_period_count INTEGER, "
                "preceding_period_count INTEGER, momentum_pct DOUBLE, momentum_status VARCHAR, entity_anchor_date DATE, "
                "growth_category VARCHAR, growth_label VARCHAR, growth_explanation VARCHAR, low_baseline BOOLEAN)")
    con.execute("CREATE TABLE gold_topic_momentum (topic VARCHAR, current_period_count INTEGER, "
                "preceding_period_count INTEGER, momentum_pct DOUBLE, momentum_status VARCHAR, topic_anchor_date DATE, "
                "growth_category VARCHAR, growth_label VARCHAR, growth_explanation VARCHAR, low_baseline BOOLEAN)")
    con.execute("CREATE TABLE gold_source_distribution (source_id VARCHAR, signal_count INTEGER, share DOUBLE)")
    con.execute("CREATE TABLE gold_cross_source_signals (entity_id VARCHAR, published_date DATE, "
                "source_count INTEGER, sources VARCHAR)")
    con.execute("CREATE TABLE signal_entities (signal_id VARCHAR, entity_id VARCHAR, confidence DOUBLE, match_method VARCHAR)")
    con.execute("CREATE TABLE signal_topics (signal_id VARCHAR, topic VARCHAR, confidence DOUBLE)")
    con.execute("CREATE TABLE signal_relationships (from_entity_id VARCHAR, to_entity_id VARCHAR, "
                "relationship_type VARCHAR, evidence_signal_id VARCHAR, confidence DOUBLE)")

    monkeypatch.setattr(api_main, "_init_connection", lambda: con)
    with TestClient(api_main.app) as c:
        yield c


def test_negative_limit_is_a_clean_422_not_a_500(client):
    resp = client.get("/api/signals", params={"limit": -1, "offset": -5})
    assert resp.status_code == 422


def test_absurdly_large_limit_is_rejected(client):
    resp = client.get("/api/signals", params={"limit": 999999999})
    assert resp.status_code == 422


def test_limit_within_bounds_still_works(client):
    resp = client.get("/api/signals", params={"limit": 10})
    assert resp.status_code == 200
    assert resp.json()["total"] == 2


def test_malformed_date_on_a_date_typed_gold_column_is_a_400_not_a_500(client):
    resp = client.get("/api/trends/topics", params={"date_from": "garbage"})
    assert resp.status_code == 400


def test_malformed_date_on_signals_no_longer_silently_returns_empty(client):
    resp = client.get("/api/signals", params={"date_from": "not-a-date"})
    assert resp.status_code == 400


def test_valid_iso_date_still_works(client):
    resp = client.get("/api/signals", params={"date_from": "2026-01-01"})
    assert resp.status_code == 200


def test_health_live_reports_ok_without_touching_the_db(client):
    resp = client.get("/api/health/live")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_health_ready_reports_ok_when_db_is_reachable(client):
    resp = client.get("/api/health/ready")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_health_freshness_reports_empty_when_no_gold_freshness_file(client, tmp_path, monkeypatch):
    monkeypatch.setattr(api_main, "GOLD_ROOT", tmp_path)
    resp = client.get("/api/health/freshness")
    assert resp.status_code == 200
    assert resp.json()["sources"] == []


def test_cors_allowed_origins_default_to_local_dev_ports(monkeypatch):
    monkeypatch.delenv("CORS_ALLOW_ORIGINS", raising=False)
    import importlib

    reloaded = importlib.reload(api_main)
    assert "http://localhost:5173" in reloaded.ALLOWED_ORIGINS
    importlib.reload(api_main)  # restore a clean module for later tests in this process
