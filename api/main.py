"""FastAPI layer serving Silver/Gold over DuckDB. The frontend never
queries DuckDB directly — this is the only thing that does, per
docs/architecture.md's frontend/API boundary. Covers all five frontend
pages: Ecosystem Overview, Trend Explorer, Entity Explorer, Signal
Explorer, Data Operations.

One DuckDB connection is opened at startup and views are created once;
each request gets its own cursor (`con.cursor()`) — opening a fresh
`duckdb.connect()` per request caused intermittent write-write conflicts
under concurrent requests, confirmed against a real running frontend
during Phase 1 verification (see git history / docs/source_contracts.md
for the story — this comment is the fix, not a hypothetical concern).
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from processing.entity_resolution.resolve import load_seed_entities

DB_PATH = REPO_ROOT / "data" / "signalscope.duckdb"
OPERATIONS_ROOT = REPO_ROOT / "data" / "operations"
QUALITY_ROOT = REPO_ROOT / "data" / "quality"
GOLD_ROOT = REPO_ROOT / "data" / "gold"

# A single "top N" / pagination ceiling, applied consistently below via
# Query(..., le=MAX_LIMIT) -- without it, limit=999999999 returned 200
# with the whole table in one response (verified against the real
# running API: /api/signals?limit=999999999), and limit=-1 fell straight
# through to DuckDB as a 500 (verified: /api/signals?limit=-1&offset=-5).
# FastAPI/pydantic validates these before a handler ever runs, so an
# out-of-range value now gets a clean 422 instead of either of those.
MAX_LIMIT = 500

_START_TIME = time.monotonic()

# SignalScope's CORS origins default to the local dev frontend ports;
# override with a comma-separated list via env var for any other
# deployment (e.g. CORS_ALLOW_ORIGINS="https://app.example.com").
_default_origins = "http://localhost:5173,http://localhost:3000"
ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("CORS_ALLOW_ORIGINS", _default_origins).split(",") if o.strip()]

app = FastAPI(title="SignalScope API", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET"],
    allow_headers=["*"],
)


def _validate_date_param(value: str | None, param_name: str) -> str | None:
    """date_from/date_to used to go straight into a SQL comparison with
    no validation: against a DATE-typed Gold column this raised an
    unhandled 500 (verified: /api/trends/topics?date_from=garbage), and
    against signals.published_at (stored as text) it silently matched
    nothing and returned 200 with an empty result -- a typo looked
    identical to "no data for that range." Both become a clean 400."""
    if value is None:
        return None
    try:
        date.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{param_name} must be an ISO date (YYYY-MM-DD), got {value!r}")
    return value

_connection: duckdb.DuckDBPyConnection | None = None


@app.on_event("startup")
def _startup() -> None:
    global _connection
    _connection = _init_connection()


def _init_connection() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(DB_PATH), read_only=False)
    con.execute(f"SET file_search_path='{REPO_ROOT}'")
    sql_path = REPO_ROOT / "database" / "schemas" / "duckdb_views.sql"
    lines = [
        line for line in sql_path.read_text().splitlines() if not line.strip().startswith("--")
    ]
    for stmt in "\n".join(lines).split(";"):
        stmt = stmt.strip()
        if stmt:
            con.execute(stmt)
    return con


def get_cursor() -> duckdb.DuckDBPyConnection:
    assert _connection is not None, "startup event did not run"
    return _connection.cursor()


def rows_to_dicts(cur, rows) -> list[dict[str, Any]]:
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in rows]


# ---------------------------------------------------------------------------
# Shared filters (docs/product_spec.md: one global filter state across pages)
# ---------------------------------------------------------------------------


@app.get("/api/filters/options")
def filter_options():
    cur = get_cursor()
    sources = [r[0] for r in cur.execute("SELECT DISTINCT source_id FROM signals ORDER BY 1").fetchall()]
    signal_types = [r[0] for r in cur.execute("SELECT DISTINCT signal_type FROM signals ORDER BY 1").fetchall()]
    topics = [r[0] for r in cur.execute("SELECT DISTINCT topic FROM signal_topics ORDER BY 1").fetchall()]
    entity_types = [r[0] for r in cur.execute("SELECT DISTINCT entity_type FROM entities ORDER BY 1").fetchall()]
    date_range = cur.execute(
        "SELECT min(published_at), max(published_at) FROM signals WHERE published_at IS NOT NULL"
    ).fetchone()
    return {
        "sources": sources,
        "signal_types": signal_types,
        "topics": topics,
        "entity_types": entity_types,
        "date_min": date_range[0],
        "date_max": date_range[1],
    }


# ---------------------------------------------------------------------------
# Ecosystem Overview
# ---------------------------------------------------------------------------


@app.get("/api/overview/totals")
def overview_totals():
    # "Signal count" has two legitimate meanings that previously collided
    # under one name: every ingested record (duplicate-group members
    # included) vs. the deduplicated/canonical set (is_primary = true,
    # the same filter Signal Explorer applies by default). Returning both,
    # explicitly named, lets the frontend show one accurate primary number
    # instead of two pages silently disagreeing on what "total" means.
    cur = get_cursor()
    row = cur.execute(
        "SELECT count(*) AS all_signals, "
        "count(*) FILTER (WHERE is_primary) AS canonical_signals, "
        "count(DISTINCT source_id) AS source_count FROM signals"
    ).fetchone()
    return {
        "total_signals": row[0],
        "canonical_signals": row[1],
        "duplicate_count": row[0] - row[1],
        "source_count": row[2],
    }


@app.get("/api/overview/source_distribution")
def source_distribution():
    cur = get_cursor()
    rows = cur.execute(
        "SELECT source_id, signal_count, share FROM gold_source_distribution ORDER BY signal_count DESC"
    ).fetchall()
    return [{"source_id": r[0], "signal_count": r[1], "share": r[2]} for r in rows]


@app.get("/api/overview/recent_signals")
def recent_signals(limit: int = Query(default=25, ge=1, le=MAX_LIMIT)):
    cur = get_cursor()
    rows = cur.execute(
        "SELECT signal_id, source_id, signal_type, title, url, author, published_at "
        "FROM signals WHERE is_primary = true ORDER BY discovered_at DESC LIMIT ?",
        [limit],
    ).fetchall()
    cols = ["signal_id", "source_id", "signal_type", "title", "url", "author", "published_at"]
    return [dict(zip(cols, r)) for r in rows]


@app.get("/api/overview/top_entities")
def top_entities(limit: int = Query(default=10, ge=1, le=MAX_LIMIT)):
    cur = get_cursor()
    rows = cur.execute(
        "SELECT ea.entity_id, e.canonical_name, e.entity_type, sum(ea.signal_count) AS total_mentions "
        "FROM gold_entity_attention ea JOIN entities e ON e.entity_id = ea.entity_id "
        "GROUP BY ea.entity_id, e.canonical_name, e.entity_type ORDER BY total_mentions DESC LIMIT ?",
        [limit],
    ).fetchall()
    return rows_to_dicts(cur, rows)


@app.get("/api/overview/trending_topics")
def trending_topics(limit: int = Query(default=8, ge=1, le=MAX_LIMIT)):
    cur = get_cursor()
    rows = cur.execute(
        "SELECT topic, sum(signal_count) AS total FROM gold_topic_trends "
        "GROUP BY topic ORDER BY total DESC LIMIT ?",
        [limit],
    ).fetchall()
    return [{"topic": r[0], "signal_count": r[1]} for r in rows]


# ---------------------------------------------------------------------------
# Trend Explorer
# ---------------------------------------------------------------------------


@app.get("/api/trends/topics")
def topic_trends(topic: str | None = None, date_from: str | None = None):
    date_from = _validate_date_param(date_from, "date_from")
    cur = get_cursor()
    conditions = []
    params: list[str] = []
    if topic:
        conditions.append("topic = ?")
        params.append(topic)
    if date_from:
        conditions.append("published_date >= ?")
        params.append(date_from)
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = cur.execute(
        f"SELECT published_date, topic, signal_count FROM gold_topic_trends {where} ORDER BY published_date",
        params,
    ).fetchall()
    return [{"published_date": str(r[0]), "topic": r[1], "signal_count": r[2]} for r in rows]


@app.get("/api/trends/momentum")
def entity_momentum(limit: int = Query(default=20, ge=1, le=MAX_LIMIT)):
    cur = get_cursor()
    rows = cur.execute(
        "SELECT m.entity_id, e.canonical_name, e.entity_type, m.current_period_count, "
        "m.preceding_period_count, m.momentum_pct, m.momentum_status, m.entity_anchor_date "
        "FROM gold_entity_momentum m JOIN entities e ON e.entity_id = m.entity_id "
        "ORDER BY m.current_period_count DESC LIMIT ?",
        [limit],
    ).fetchall()
    rows = rows_to_dicts(cur, rows)
    for r in rows:
        r["entity_anchor_date"] = str(r["entity_anchor_date"]) if r["entity_anchor_date"] is not None else None
    return rows


@app.get("/api/trends/cross_source")
def cross_source_signals(limit: int = Query(default=20, ge=1, le=MAX_LIMIT)):
    cur = get_cursor()
    rows = cur.execute(
        "SELECT cs.entity_id, e.canonical_name, cs.published_date, cs.source_count, cs.sources "
        "FROM gold_cross_source_signals cs JOIN entities e ON e.entity_id = cs.entity_id "
        "ORDER BY cs.published_date DESC, cs.source_count DESC LIMIT ?",
        [limit],
    ).fetchall()
    return rows_to_dicts(cur, rows)


@app.get("/api/entities/compare")
def compare_entities(ids: str = Query(..., description="comma-separated entity_ids")):
    entity_ids = [e.strip() for e in ids.split(",") if e.strip()]
    if not entity_ids:
        return []
    cur = get_cursor()
    placeholders = ",".join(["?"] * len(entity_ids))
    rows = cur.execute(
        f"SELECT published_date, entity_id, signal_count FROM gold_entity_attention "
        f"WHERE entity_id IN ({placeholders}) ORDER BY published_date",
        entity_ids,
    ).fetchall()
    return [{"published_date": str(r[0]), "entity_id": r[1], "signal_count": r[2]} for r in rows]


# ---------------------------------------------------------------------------
# Entity Explorer
# ---------------------------------------------------------------------------


@app.get("/api/entities/search")
def search_entities(q: str = "", limit: int = Query(default=20, ge=1, le=MAX_LIMIT)):
    cur = get_cursor()
    rows = cur.execute(
        "SELECT entity_id, canonical_name, entity_type FROM entities "
        "WHERE lower(canonical_name) LIKE lower(?) ORDER BY canonical_name LIMIT ?",
        [f"%{q}%", limit],
    ).fetchall()
    return rows_to_dicts(cur, rows)


_SEED_ENTITIES_BY_ID = {e["entity_id"]: e for e in load_seed_entities()}


@app.get("/api/entities/{entity_id}")
def entity_profile(entity_id: str):
    cur = get_cursor()
    entity_row = cur.execute(
        "SELECT entity_id, canonical_name, entity_type FROM entities WHERE entity_id = ?", [entity_id]
    ).fetchone()
    if entity_row is None:
        raise HTTPException(status_code=404, detail=f"Unknown entity_id {entity_id!r}")

    aliases = _SEED_ENTITIES_BY_ID.get(entity_id, {}).get("aliases", [])

    timeline = cur.execute(
        "SELECT published_date, signal_count FROM gold_entity_attention WHERE entity_id = ? ORDER BY published_date",
        [entity_id],
    ).fetchall()

    momentum = cur.execute(
        "SELECT current_period_count, preceding_period_count, momentum_pct, momentum_status, entity_anchor_date "
        "FROM gold_entity_momentum WHERE entity_id = ?",
        [entity_id],
    ).fetchone()

    source_dist = cur.execute(
        "SELECT s.source_id, count(*) AS signal_count FROM signal_entities se "
        "JOIN signals s ON s.signal_id = se.signal_id "
        "WHERE se.entity_id = ? AND se.match_method != 'candidate' GROUP BY s.source_id ORDER BY signal_count DESC",
        [entity_id],
    ).fetchall()

    # Each result is converted to dicts immediately via its own cursor's
    # description, right after fetchall — DuckDB's cursor.description
    # reflects only the most recently executed statement on that cursor,
    # so reusing one cursor across queries and converting later (after a
    # subsequent query has run) silently mislabels every column. Found by
    # a real browser click on an entity profile, not by inspection.
    relationships_cur = get_cursor()
    raw_relationships = relationships_cur.execute(
        "SELECT r.from_entity_id, ef.canonical_name AS from_name, r.to_entity_id, et.canonical_name AS to_name, "
        "r.relationship_type, r.evidence_signal_id, r.confidence "
        "FROM signal_relationships r "
        "JOIN entities ef ON ef.entity_id = r.from_entity_id "
        "JOIN entities et ON et.entity_id = r.to_entity_id "
        "WHERE r.from_entity_id = ? OR r.to_entity_id = ?",
        [entity_id, entity_id],
    ).fetchall()
    raw_relationships = rows_to_dicts(relationships_cur, raw_relationships)

    # The raw table has one row per (entity pair, evidence signal) --
    # the same two entities co-occurring in 10 signals is 10 rows. The
    # profile page shouldn't show 10 near-identical lines for one real
    # relationship, so group by (other entity, relationship_type) and
    # let the count and evidence list speak to how well-supported it is.
    # "org_produces_model"/"org_produces_product" come from
    # seed_relationships.json (a curated fact, no evidence_signal_id);
    # everything else is inferred from actual co-occurring signals --
    # tagged here so the UI can tell a documented fact apart from an
    # inferred pattern instead of presenting both the same way.
    DOCUMENTED_FACT_TYPES = {"org_produces_model", "org_produces_product"}
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for r in raw_relationships:
        is_outgoing = r["from_entity_id"] == entity_id
        other_id = r["to_entity_id"] if is_outgoing else r["from_entity_id"]
        other_name = r["to_name"] if is_outgoing else r["from_name"]
        key = (other_id, r["relationship_type"])
        bucket = grouped.setdefault(
            key,
            {
                "other_entity_id": other_id,
                "other_name": other_name,
                "relationship_type": r["relationship_type"],
                "basis": "documented_fact" if r["relationship_type"] in DOCUMENTED_FACT_TYPES else "inferred_cooccurrence",
                "evidence_signal_ids": set(),
                "max_confidence": 0.0,
            },
        )
        if r["evidence_signal_id"]:
            # A set, not a list: the same evidence signal can appear as
            # both (A, B) and (B, A) in the raw table depending on entity
            # iteration order within that signal, which would otherwise
            # double-count one piece of evidence as two supporting signals.
            bucket["evidence_signal_ids"].add(r["evidence_signal_id"])
        bucket["max_confidence"] = max(bucket["max_confidence"], r["confidence"])

    relationships = sorted(
        (
            {**b, "evidence_signal_ids": sorted(b["evidence_signal_ids"]), "supporting_signal_count": len(b["evidence_signal_ids"])}
            for b in grouped.values()
        ),
        key=lambda b: (b["basis"] != "documented_fact", -b["supporting_signal_count"]),
    )[:50]

    related_signals_cur = get_cursor()
    related_signals = related_signals_cur.execute(
        "SELECT s.signal_id, s.source_id, s.signal_type, s.title, s.url, s.author, s.published_at, se.confidence, se.match_method "
        "FROM signal_entities se JOIN signals s ON s.signal_id = se.signal_id "
        "WHERE se.entity_id = ? AND se.match_method != 'candidate' AND s.is_primary = true "
        "ORDER BY s.discovered_at DESC LIMIT 25",
        [entity_id],
    ).fetchall()
    related_signals = rows_to_dicts(related_signals_cur, related_signals)

    return {
        "entity_id": entity_row[0],
        "canonical_name": entity_row[1],
        "entity_type": entity_row[2],
        "aliases": aliases,
        "timeline": [{"published_date": str(r[0]), "signal_count": r[1]} for r in timeline],
        "momentum": (
            {
                "current_period_count": momentum[0],
                "preceding_period_count": momentum[1],
                "momentum_pct": momentum[2],
                "momentum_status": momentum[3],
                "entity_anchor_date": str(momentum[4]) if momentum[4] is not None else None,
            }
            if momentum
            else None
        ),
        "source_distribution": [{"source_id": r[0], "signal_count": r[1]} for r in source_dist],
        "relationships": relationships,
        "related_signals": related_signals,
    }


# ---------------------------------------------------------------------------
# Signal Explorer
# ---------------------------------------------------------------------------


@app.get("/api/signals")
def list_signals(
    source: str | None = None,
    signal_type: str | None = None,
    topic: str | None = None,
    entity_id: str | None = None,
    q: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    primary_only: bool = True,
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
):
    date_from = _validate_date_param(date_from, "date_from")
    date_to = _validate_date_param(date_to, "date_to")
    cur = get_cursor()
    where = ["1=1"]
    params: list[Any] = []

    if primary_only:
        where.append("s.is_primary = true")
    if source:
        where.append("s.source_id = ?")
        params.append(source)
    if signal_type:
        where.append("s.signal_type = ?")
        params.append(signal_type)
    if q:
        where.append("lower(s.title) LIKE lower(?)")
        params.append(f"%{q}%")
    if date_from:
        where.append("s.published_at >= ?")
        params.append(date_from)
    if date_to:
        where.append("s.published_at <= ?")
        params.append(date_to)

    joins = ""
    if topic:
        joins += " JOIN signal_topics st ON st.signal_id = s.signal_id"
        where.append("st.topic = ?")
        params.append(topic)
    if entity_id:
        joins += " JOIN signal_entities se2 ON se2.signal_id = s.signal_id"
        where.append("se2.entity_id = ? AND se2.match_method != 'candidate'")
        params.append(entity_id)

    where_clause = " AND ".join(where)
    total = cur.execute(
        f"SELECT count(DISTINCT s.signal_id) FROM signals s{joins} WHERE {where_clause}", params
    ).fetchone()[0]

    rows = cur.execute(
        f"SELECT DISTINCT s.signal_id, s.source_id, s.signal_type, s.title, s.description, s.url, "
        f"s.author, s.published_at, s.discovered_at, s.duplicate_group_id, s.content_hash "
        f"FROM signals s{joins} WHERE {where_clause} "
        f"ORDER BY s.discovered_at DESC LIMIT ? OFFSET ?",
        params + [limit, offset],
    ).fetchall()
    signals = rows_to_dicts(cur, rows)

    # Duplicate-group sizes, for the "N duplicates" indicator Signal
    # Explorer needs without ever deleting the underlying rows.
    group_ids = [s["duplicate_group_id"] for s in signals if s["duplicate_group_id"]]
    dup_counts: dict[str, int] = {}
    if group_ids:
        placeholders = ",".join(["?"] * len(group_ids))
        dup_rows = cur.execute(
            f"SELECT duplicate_group_id, count(*) FROM signals WHERE duplicate_group_id IN ({placeholders}) "
            f"GROUP BY duplicate_group_id",
            group_ids,
        ).fetchall()
        dup_counts = dict(dup_rows)
    for s in signals:
        s["duplicate_count"] = dup_counts.get(s["duplicate_group_id"], 1)

    return {"total": total, "limit": limit, "offset": offset, "signals": signals}


@app.get("/api/signals/{signal_id}")
def signal_detail(signal_id: str):
    cur = get_cursor()
    row = cur.execute("SELECT * FROM signals WHERE signal_id = ?", [signal_id]).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Unknown signal_id {signal_id!r}")
    signal = rows_to_dicts(cur, [row])[0]

    topics = cur.execute("SELECT topic, confidence FROM signal_topics WHERE signal_id = ?", [signal_id]).fetchall()

    entities_cur = get_cursor()
    entities = entities_cur.execute(
        "SELECT se.entity_id, e.canonical_name, e.entity_type, se.confidence, se.match_method "
        "FROM signal_entities se JOIN entities e ON e.entity_id = se.entity_id WHERE se.signal_id = ?",
        [signal_id],
    ).fetchall()
    entities = rows_to_dicts(entities_cur, entities)

    duplicates = cur.execute(
        "SELECT signal_id, source_id, discovered_at FROM signals WHERE duplicate_group_id = ? AND signal_id != ?",
        [signal["duplicate_group_id"], signal_id],
    ).fetchall()

    return {
        **signal,
        "topics": [{"topic": r[0], "confidence": r[1]} for r in topics],
        "entities": entities,
        "duplicate_siblings": [{"signal_id": r[0], "source_id": r[1], "discovered_at": str(r[2])} for r in duplicates],
    }


# ---------------------------------------------------------------------------
# Data Operations — real pipeline execution data only
# ---------------------------------------------------------------------------


def _read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


@app.get("/api/operations/runs")
def pipeline_runs(limit: int = Query(default=100, ge=1, le=MAX_LIMIT)):
    runs = _read_jsonl(OPERATIONS_ROOT / "pipeline_runs.jsonl")
    runs.sort(key=lambda r: r.get("logged_at", ""), reverse=True)
    return runs[:limit]


@app.get("/api/operations/summary")
def operations_summary():
    # latest_run_per_source is the latest *attempt* regardless of outcome
    # -- the Data Operations page previously only had this, so a source
    # that's been failing for days looked identical to one that just ran
    # cleanly a minute ago (both just show "latest run"). latest_success_
    # per_source is the same reduction filtered to status == "success",
    # so a failing source can still show when it last actually worked.
    runs = _read_jsonl(OPERATIONS_ROOT / "pipeline_runs.jsonl")
    by_source: dict[str, dict] = {}
    by_source_success: dict[str, dict] = {}
    for run in runs:
        source_id = run.get("source_id")
        if not source_id:
            continue
        existing = by_source.get(source_id)
        if existing is None or run.get("logged_at", "") > existing.get("logged_at", ""):
            by_source[source_id] = run
        if run.get("status") == "success":
            existing_success = by_source_success.get(source_id)
            if existing_success is None or run.get("logged_at", "") > existing_success.get("logged_at", ""):
                by_source_success[source_id] = run
    return {
        "total_runs_logged": len(runs),
        "latest_run_per_source": by_source,
        "latest_success_per_source": by_source_success,
        "failure_count": sum(1 for r in runs if r.get("status") == "failed"),
        "success_count": sum(1 for r in runs if r.get("status") == "success"),
    }


@app.get("/api/operations/quality")
def quality_history(limit: int = Query(default=50, ge=1, le=MAX_LIMIT)):
    history = _read_jsonl(QUALITY_ROOT / "history.jsonl")
    history.sort(key=lambda r: r.get("run_at", ""), reverse=True)
    latest_path = QUALITY_ROOT / "latest_report.json"
    latest = json.loads(latest_path.read_text()) if latest_path.exists() else None
    return {"latest": latest, "history": history[:limit]}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/health/live")
def health_live():
    """Liveness: is the process itself up and able to respond at all --
    no DB or filesystem access, so this can't report "down" just because
    a dependency is slow, only because the process genuinely can't
    respond."""
    return {"status": "ok", "uptime_seconds": round(time.monotonic() - _START_TIME, 1)}


@app.get("/api/health/ready")
def health_ready():
    """Readiness: can this instance actually serve a real request right
    now -- DB connection open and a representative view query succeeds.
    Distinct from liveness: a process can be alive but not ready (DB
    still initializing, or the startup event hasn't run)."""
    if _connection is None:
        raise HTTPException(status_code=503, detail="DB connection not initialized")
    try:
        get_cursor().execute("SELECT count(*) FROM signals").fetchone()
    except Exception as exc:  # noqa: BLE001 - readiness probe: report, don't crash
        raise HTTPException(status_code=503, detail=f"DB not ready: {exc}") from exc
    return {"status": "ok"}


@app.get("/api/health/freshness")
def health_freshness():
    """How stale each source's data is, from the same
    gold_source_freshness table the Data Operations page reads --
    answers "is this instance up" and "is the data it's serving current"
    as two different questions, since a perfectly healthy API can still
    be serving days-old data if ingestion has stalled."""
    path = GOLD_ROOT / "gold_source_freshness.parquet"
    if not path.exists():
        return {"sources": [], "checked_at": datetime.now(timezone.utc).isoformat()}
    freshness = pd.read_parquet(path)
    sources = [
        {
            "source_id": row["source_id"],
            "latest_published_date": str(row["latest_published_date"]),
            "days_stale": int(row["days_stale"]),
        }
        for _, row in freshness.iterrows()
    ]
    return {"sources": sources, "checked_at": datetime.now(timezone.utc).isoformat()}
