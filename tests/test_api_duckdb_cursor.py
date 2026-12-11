"""Regression test for a real bug found via browser testing: DuckDB's
cursor.description reflects only the most recently executed statement on
that cursor. api/main.py originally ran several queries on one shared
cursor inside entity_profile() and signal_detail(), then converted an
earlier result set to dicts using rows_to_dicts(cur, rows) — by then
cur.description belonged to a later query, so columns were silently
mislabeled with the wrong names (reproduced here, not merely asserted).

The fix: convert each result set to dicts immediately after its own
fetchall(), before any other query runs on that cursor (or cursor()
borrow a fresh cursor per query and convert right away, as
api/main.py's entity_profile/signal_detail now do).
"""
import duckdb

from api.main import rows_to_dicts


def test_shared_cursor_description_is_stale_after_a_later_query():
    con = duckdb.connect(":memory:")
    cur = con.cursor()

    rows_a = cur.execute("SELECT 'anthropic' AS entity_id, 'org_announces' AS relationship_type").fetchall()
    # A second query on the SAME cursor overwrites cur.description.
    cur.execute("SELECT 1 AS unrelated_column")

    mislabeled = rows_to_dicts(cur, rows_a)
    # This demonstrates the bug: columns from the first query now carry
    # the second query's column name.
    assert "unrelated_column" in mislabeled[0]
    assert "relationship_type" not in mislabeled[0]


def test_converting_immediately_after_fetchall_is_correct():
    con = duckdb.connect(":memory:")
    cur = con.cursor()

    rows_a = cur.execute("SELECT 'anthropic' AS entity_id, 'org_announces' AS relationship_type").fetchall()
    correct = rows_to_dicts(cur, rows_a)  # converted before any other query runs on cur
    assert correct == [{"entity_id": "anthropic", "relationship_type": "org_announces"}]


def test_fresh_cursor_per_query_is_safe_even_when_converted_later():
    con = duckdb.connect(":memory:")
    cur_a = con.cursor()
    cur_b = con.cursor()

    rows_a = cur_a.execute("SELECT 'anthropic' AS entity_id").fetchall()
    cur_b.execute("SELECT 1 AS unrelated_column")  # runs on a different cursor

    safe = rows_to_dicts(cur_a, rows_a)
    assert safe == [{"entity_id": "anthropic"}]
