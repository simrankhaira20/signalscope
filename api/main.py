"""Minimal FastAPI layer serving Gold tables as JSON. The frontend never
queries DuckDB directly — this is the only thing that does, per
docs/architecture.md's frontend/API boundary. Phase 1 scope: the
Ecosystem Overview slice only (totals, source distribution, recent
signals) — the other four pages' endpoints land in Phase 4.

One DuckDB connection is opened at startup and views are created once;
each request gets its own cursor (`con.cursor()`), which is DuckDB's
documented way to use one connection safely across the thread pool
FastAPI's sync endpoints run in. Opening a fresh `duckdb.connect()` per
request (the first version of this file did that) causes intermittent
connection failures under concurrent requests — confirmed by hitting
this from a real browser, not a hypothetical.
"""
from __future__ import annotations

from pathlib import Path

import duckdb
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

REPO_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = REPO_ROOT / "data" / "signalscope.duckdb"

app = FastAPI(title="SignalScope API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

_connection: duckdb.DuckDBPyConnection | None = None


@app.on_event("startup")
def _startup() -> None:
    # Initialized once, synchronously, before any request can arrive —
    # lazy per-request initialization raced under concurrency (two
    # threads both seeing `_connection is None` and both running
    # CREATE VIEW), producing a DuckDB write-write conflict.
    global _connection
    _connection = _init_connection()


def _init_connection() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(DB_PATH), read_only=False)
    con.execute(f"SET file_search_path='{REPO_ROOT}'")
    sql_path = REPO_ROOT / "database" / "schemas" / "duckdb_views.sql"
    # Strip comment lines before splitting on ";" — a leading "--" comment
    # line in front of a statement otherwise makes the whole statement
    # (comment + SQL) look comment-only and get silently skipped.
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


@app.get("/api/overview/totals")
def overview_totals():
    cur = get_cursor()
    row = cur.execute(
        "SELECT count(*) AS total_signals, count(DISTINCT source_id) AS source_count "
        "FROM signals"
    ).fetchone()
    return {"total_signals": row[0], "source_count": row[1]}


@app.get("/api/overview/source_distribution")
def source_distribution():
    cur = get_cursor()
    rows = cur.execute(
        "SELECT source_id, signal_count, share FROM gold_source_distribution "
        "ORDER BY signal_count DESC"
    ).fetchall()
    return [{"source_id": r[0], "signal_count": r[1], "share": r[2]} for r in rows]


@app.get("/api/overview/recent_signals")
def recent_signals(limit: int = 25):
    cur = get_cursor()
    rows = cur.execute(
        "SELECT signal_id, source_id, signal_type, title, url, author, published_at "
        "FROM signals WHERE is_primary = true "
        "ORDER BY discovered_at DESC LIMIT ?",
        [limit],
    ).fetchall()
    cols = ["signal_id", "source_id", "signal_type", "title", "url", "author", "published_at"]
    return [dict(zip(cols, r)) for r in rows]


@app.get("/api/overview/top_entities")
def top_entities(limit: int = 10):
    cur = get_cursor()
    rows = cur.execute(
        "SELECT entity_id, sum(signal_count) AS total_mentions "
        "FROM gold_entity_attention GROUP BY entity_id "
        "ORDER BY total_mentions DESC LIMIT ?",
        [limit],
    ).fetchall()
    return [{"entity_id": r[0], "total_mentions": r[1]} for r in rows]


@app.get("/api/health")
def health():
    return {"status": "ok"}
