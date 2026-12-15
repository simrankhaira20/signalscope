"""Regression tests for the UI/UX data-trust pass: Ecosystem Overview,
Signal Explorer, and Data Quality previously showed three different
"signal count" numbers (847 / 841 / 821) with no explanation. Investigating
against the real running app found two distinct, real causes:

1. /api/overview/totals counted every row (duplicate-group members
   included) while labeling it "canonical" -- a real mislabeling bug,
   not just a missing tooltip. Fixed by returning both total_signals
   (all rows) and canonical_signals (is_primary = true) explicitly.
2. The Data Quality snapshot is a point-in-time report from the last
   data_quality_checks run, not a live query -- verified by comparing
   its signals_per_source against the live /api/overview/source_distribution
   and finding it stale by exactly the rows ingested since. That's a
   presentation problem (no run_at shown), not an API bug, so it's
   covered by the frontend changes, not here.

Also covers two more findings from the same pass: entity-relationship
evidence was double-counted when the same evidence signal appeared as
both (A, B) and (B, A) in the raw table, and /api/operations/summary
previously had only "latest run per source" (any outcome), which makes
a long-failing source look identical to a healthy one until you read
every row of history.
"""
from __future__ import annotations

import json

import duckdb
import pytest
from fastapi.testclient import TestClient

import api.main as api_main


@pytest.fixture
def client(monkeypatch, tmp_path):
    con = duckdb.connect(":memory:")
    con.execute(
        "CREATE TABLE signals (signal_id VARCHAR, source_id VARCHAR, signal_type VARCHAR, title VARCHAR, "
        "description VARCHAR, url VARCHAR, author VARCHAR, published_at VARCHAR, discovered_at VARCHAR, "
        "is_primary BOOLEAN, duplicate_group_id VARCHAR, content_hash VARCHAR)"
    )
    con.execute(
        "INSERT INTO signals VALUES "
        "('s1','gdelt','news','Title 1','d1','u1','a1','2026-12-01T00:00:00Z','2026-12-01T00:00:00Z',true,NULL,'h1'),"
        "('s2','arxiv','paper','Title 2','d2','u2','a2','2026-12-02T00:00:00Z','2026-12-02T00:00:00Z',true,NULL,'h2'),"
        "('s3','arxiv','paper','Title 2 dup','d2','u2','a2','2026-12-02T00:00:00Z','2026-12-02T00:00:00Z',false,'g1','h2')"
    )
    con.execute("CREATE TABLE entities (entity_id VARCHAR, canonical_name VARCHAR, entity_type VARCHAR)")
    con.execute(
        "INSERT INTO entities VALUES "
        "('org-a','Org A','organization'),('org-b','Org B','organization'),('model-c','Model C','model')"
    )
    con.execute("CREATE TABLE gold_entity_attention (published_date DATE, entity_id VARCHAR, signal_count INTEGER)")
    con.execute(
        "CREATE TABLE gold_entity_momentum (entity_id VARCHAR, current_period_count INTEGER, "
        "preceding_period_count INTEGER, momentum_pct DOUBLE, momentum_status VARCHAR, entity_anchor_date DATE, "
        "growth_category VARCHAR, growth_label VARCHAR, growth_explanation VARCHAR, low_baseline BOOLEAN)"
    )
    con.execute(
        "INSERT INTO gold_entity_momentum VALUES "
        "('org-a', 5, 2, 150.0, 'measured', DATE '2026-12-10', "
        "'low_baseline', 'Low baseline', '5 vs 2 signals (+3, +150.0%) -- preceding count too small.', true)"
    )
    con.execute("CREATE TABLE signal_entities (signal_id VARCHAR, entity_id VARCHAR, confidence DOUBLE, match_method VARCHAR)")
    con.execute("CREATE TABLE signal_relationships (from_entity_id VARCHAR, to_entity_id VARCHAR, "
                "relationship_type VARCHAR, evidence_signal_id VARCHAR, confidence DOUBLE)")
    con.execute(
        "INSERT INTO signal_relationships VALUES "
        # same evidence signal recorded both directions -- must collapse to one
        "('org-a','org-b','related_signal','s1',1.0),"
        "('org-b','org-a','related_signal','s1',1.0),"
        "('org-a','org-b','related_signal','s2',0.9),"
        # a documented fact with no evidence signal (seed_relationships.json style)
        "('org-a','model-c','org_produces_model',NULL,1.0)"
    )

    operations_root = tmp_path / "operations"
    operations_root.mkdir()
    runs = [
        {"source_id": "gdelt", "status": "success", "records_fetched": 10, "latency_seconds": 1.0, "logged_at": "2026-12-01T00:00:00Z"},
        {"source_id": "gdelt", "status": "failed", "records_fetched": 0, "error": "429", "latency_seconds": 1.0, "logged_at": "2026-12-05T00:00:00Z"},
    ]
    (operations_root / "pipeline_runs.jsonl").write_text("\n".join(json.dumps(r) for r in runs))

    monkeypatch.setattr(api_main, "_init_connection", lambda: con)
    monkeypatch.setattr(api_main, "OPERATIONS_ROOT", operations_root)
    with TestClient(api_main.app) as c:
        yield c


def test_overview_totals_distinguishes_all_rows_from_canonical(client):
    resp = client.get("/api/overview/totals")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_signals"] == 3
    assert body["canonical_signals"] == 2
    assert body["duplicate_count"] == 1


def test_entity_relationship_evidence_is_deduplicated_across_direction(client):
    resp = client.get("/api/entities/org-a")
    assert resp.status_code == 200
    rels = {r["other_entity_id"]: r for r in resp.json()["relationships"]}
    # s1 appeared as both (org-a, org-b) and (org-b, org-a); s2 only once --
    # a correct implementation reports 2 distinct supporting signals, not 3.
    assert rels["org-b"]["supporting_signal_count"] == 2
    assert sorted(rels["org-b"]["evidence_signal_ids"]) == ["s1", "s2"]
    assert rels["org-b"]["basis"] == "inferred_cooccurrence"


def test_documented_fact_relationship_is_tagged_distinctly_from_inferred(client):
    resp = client.get("/api/entities/org-a")
    rels = {r["other_entity_id"]: r for r in resp.json()["relationships"]}
    assert rels["model-c"]["basis"] == "documented_fact"
    assert rels["model-c"]["relationship_type"] == "org_produces_model"
    assert rels["model-c"]["supporting_signal_count"] == 0


def test_entity_momentum_exposes_its_own_anchor_date(client):
    resp = client.get("/api/entities/org-a")
    assert resp.json()["momentum"]["entity_anchor_date"] == "2026-12-10"

    resp2 = client.get("/api/trends/momentum")
    row = next(r for r in resp2.json() if r["entity_id"] == "org-a")
    assert row["entity_anchor_date"] == "2026-12-10"


def test_operations_summary_distinguishes_latest_attempt_from_latest_success(client):
    resp = client.get("/api/operations/summary")
    body = resp.json()
    assert body["latest_run_per_source"]["gdelt"]["status"] == "failed"
    assert body["latest_success_per_source"]["gdelt"]["status"] == "success"
    assert body["latest_success_per_source"]["gdelt"]["logged_at"] == "2026-12-01T00:00:00Z"
