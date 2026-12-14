"""Pure-logic tests for the backfill window/checkpoint bookkeeping in
scripts/run_backfill.py — no network calls (fetch_range against the
real arXiv/OpenAlex/GDELT APIs is exercised by actually running the
script, consistent with this project's connectors having no HTTP-mocked
unit tests elsewhere; see tests/test_connector_base.py)."""
from __future__ import annotations

import sys
from datetime import date, datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import scripts.run_backfill as run_backfill


def test_month_windows_are_complete_calendar_months_before_today(monkeypatch):
    class _FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 15, tzinfo=timezone.utc)

    monkeypatch.setattr(run_backfill, "datetime", _FixedDatetime)

    windows = run_backfill._month_windows(3)

    assert windows == [
        ("2026-09-01", "2026-09-30"),
        ("2026-10-01", "2026-10-31"),
        ("2026-11-01", "2026-11-30"),
    ]
    # The current, still-in-progress month must never be included.
    assert all(end < date(2026, 12, 1).isoformat() for _, end in windows)


def test_month_windows_cross_a_year_boundary(monkeypatch):
    class _FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 2, 10, tzinfo=timezone.utc)

    monkeypatch.setattr(run_backfill, "datetime", _FixedDatetime)

    windows = run_backfill._month_windows(2)

    assert windows == [
        ("2025-12-01", "2025-12-31"),
        ("2026-01-01", "2026-01-31"),
    ]


def test_done_months_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(run_backfill, "CHECKPOINT_ROOT", tmp_path)

    assert run_backfill._read_done_months("arxiv") == set()

    run_backfill._mark_month_done("arxiv", "2026-01-01")
    run_backfill._mark_month_done("arxiv", "2026-02-01")

    assert run_backfill._read_done_months("arxiv") == {"2026-01-01", "2026-02-01"}
    # A different source's checkpoint is independent.
    assert run_backfill._read_done_months("gdelt") == set()
