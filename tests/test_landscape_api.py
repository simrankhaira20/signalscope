"""Tests for the entity/topic landscape endpoints added to replace the
plain entity list/table with an interactive visualization (Phase 3 of
the UI/UX product-experience pass). Covers: node counts respect the
same is_primary/confirmed-match rules as the rest of the product,
relationship-pair aggregation is symmetric and dedups evidence across
direction, and topic-entity co-occurrence is a real join, not invented.
"""
from __future__ import annotations

import duckdb
import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from api.main import _aggregate_relationship_pairs


def test_relationship_pairs_aggregate_symmetrically_regardless_of_direction():
    raw = [
        {
            "from_entity_id": "org-a",
            "from_name": "Org A",
            "to_entity_id": "org-b",
            "to_name": "Org B",
            "relationship_type": "related_signal",
            "evidence_signal_id": "s1",
            "confidence": 1.0,
        },
        {
            "from_entity_id": "org-b",
            "from_name": "Org B",
            "to_entity_id": "org-a",
            "to_name": "Org A",
            "relationship_type": "related_signal",
            "evidence_signal_id": "s2",
            "confidence": 1.0,
        },
    ]
    edges = _aggregate_relationship_pairs(raw)
    assert len(edges) == 1
    assert edges[0]["supporting_signal_count"] == 2
    assert {edges[0]["entity_id_a"], edges[0]["entity_id_b"]} == {"org-a", "org-b"}


def test_relationship_pairs_dedup_the_same_evidence_seen_from_both_directions():
    raw = [
        {
            "from_entity_id": "org-a",
            "from_name": "Org A",
            "to_entity_id": "org-b",
            "to_name": "Org B",
            "relationship_type": "related_signal",
            "evidence_signal_id": "s1",
            "confidence": 1.0,
        },
        {
            "from_entity_id": "org-b",
            "from_name": "Org B",
            "to_entity_id": "org-a",
            "to_name": "Org A",
            "relationship_type": "related_signal",
            "evidence_signal_id": "s1",
            "confidence": 1.0,
        },
    ]
    edges = _aggregate_relationship_pairs(raw)
    assert len(edges) == 1
    assert edges[0]["supporting_signal_count"] == 1


def test_documented_fact_relationship_type_is_tagged_distinctly():
    raw = [
        {
            "from_entity_id": "org-a",
            "from_name": "Org A",
            "to_entity_id": "model-b",
            "to_name": "Model B",
            "relationship_type": "org_produces_model",
            "evidence_signal_id": None,
            "confidence": 1.0,
        }
    ]
    edges = _aggregate_relationship_pairs(raw)
    assert edges[0]["basis"] == "documented_fact"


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
        "('s1','gdelt','news','T1','d','u1','a','2026-12-01T00:00:00Z','2026-12-01T00:00:00Z',true,NULL,'h1'),"
        "('s2','arxiv','paper','T2','d','u2','a','2026-12-02T00:00:00Z','2026-12-02T00:00:00Z',true,NULL,'h2'),"
        # non-primary duplicate of s1 -- must not inflate landscape counts
        "('s3','hackernews','discussion','T1 dup','d','u1','a','2026-12-01T00:00:00Z','2026-12-01T00:00:00Z',false,'g1','h1')"
    )
    con.execute("CREATE TABLE entities (entity_id VARCHAR, canonical_name VARCHAR, entity_type VARCHAR)")
    con.execute("INSERT INTO entities VALUES ('org-a','Org A','organization')")
    con.execute("CREATE TABLE signal_entities (signal_id VARCHAR, entity_id VARCHAR, confidence DOUBLE, match_method VARCHAR)")
    con.execute(
        "INSERT INTO signal_entities VALUES "
        "('s1','org-a',1.0,'alias'),('s3','org-a',1.0,'alias')"  # s3 is a duplicate of s1
    )
    con.execute("CREATE TABLE signal_topics (signal_id VARCHAR, topic VARCHAR, confidence DOUBLE)")
    con.execute("INSERT INTO signal_topics VALUES ('s1','LLMs',1.0),('s2','LLMs',1.0)")
    con.execute(
        "CREATE TABLE signal_relationships (from_entity_id VARCHAR, to_entity_id VARCHAR, "
        "relationship_type VARCHAR, evidence_signal_id VARCHAR, confidence DOUBLE)"
    )

    monkeypatch.setattr(api_main, "_connection", con)
    return TestClient(api_main.app)


def test_landscape_nodes_excludes_duplicate_group_members(client):
    resp = client.get("/api/landscape/nodes")
    assert resp.status_code == 200
    entities = resp.json()["entities"]
    org_a = next(e for e in entities if e["entity_id"] == "org-a")
    # Without the is_primary filter this would be 2 (s1 and its dup s3).
    assert org_a["signal_count"] == 1


def test_landscape_nodes_min_mentions_filters_low_volume_entities(client):
    resp = client.get("/api/landscape/nodes?min_mentions=2")
    assert resp.status_code == 200
    assert resp.json()["entities"] == []


def test_landscape_topic_entities_is_a_real_cooccurrence_join(client):
    resp = client.get("/api/landscape/topic_entities?topic=LLMs")
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1
    assert rows[0]["entity_id"] == "org-a"
    assert rows[0]["co_occurrence_count"] == 1


def test_source_entity_edges_excludes_duplicate_group_members(client):
    resp = client.get("/api/landscape/source_entity_edges")
    assert resp.status_code == 200
    body = resp.json()
    # s3 (hackernews) is a non-primary duplicate of s1 (gdelt) and links
    # to the same entity -- it must not appear as its own edge, and
    # hackernews (zero primary signals) must not appear as a source node.
    assert {s["source_id"] for s in body["sources"]} == {"gdelt", "arxiv"}
    gdelt_edges = [e for e in body["edges"] if e["source_id"] == "gdelt" and e["entity_id"] == "org-a"]
    assert len(gdelt_edges) == 1
    assert gdelt_edges[0]["signal_count"] == 1
    assert not any(e["source_id"] == "hackernews" for e in body["edges"])


def test_source_entity_edges_min_mentions_filters_low_volume_edges(client):
    resp = client.get("/api/landscape/source_entity_edges?min_mentions=2")
    assert resp.status_code == 200
    assert resp.json()["edges"] == []
