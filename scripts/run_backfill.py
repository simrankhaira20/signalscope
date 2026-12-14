"""Historical backfill for the three sources whose APIs support real
date-ranged historical queries: arXiv, OpenAlex, GDELT. The other four
sources have no such capability and so have nothing to backfill —
GitHub/Hugging Face only expose "sorted by newest," and Hacker News has
no search/historical endpoint at all (see docs/source_contracts.md).

Without this, every one of those three connectors' incremental
fetch_since() always returns whatever is most recent, so the dataset's
whole historical depth is just whatever a handful of live, point-in-time
runs happened to catch (see the Trend Explorer "why is it so skewed to
the last few days" investigation in the git history around this file).

This fetches real historical articles/papers one calendar-month window
at a time, oldest-eligible-month first, writing them to Bronze exactly
like a normal ingestion run (via Connector.write_bronze) — same schema,
same dedup/entity-resolution/topic-classification downstream, nothing
fabricated. It does NOT touch each connector's live fetch_since()
checkpoint, so it can never cause an incremental run to skip real new
data.

Safe to re-run: ingestion/checkpoints/{source}_backfill.json tracks
which months have already been fetched, so running this again only
fetches whatever window wasn't covered yet (e.g. to extend the backfill
range, or catch a month that failed).
"""
from __future__ import annotations

import json
import sys
import time
from calendar import monthrange
from datetime import date, datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv

load_dotenv()

from ingestion.common.base import CHECKPOINT_ROOT
from ingestion.connectors.arxiv import ArxivConnector
from ingestion.connectors.gdelt import GdeltConnector
from ingestion.connectors.openalex import OpenAlexConnector

OPERATIONS_ROOT = REPO_ROOT / "data" / "operations"

# Real month-over-month history, oldest first. 12 months is enough to
# turn the Trend Explorer into a genuine year of data without hammering
# three free public APIs for an unbounded range.
BACKFILL_MONTHS = 12

CONNECTORS = {
    "arxiv": ArxivConnector(),
    "openalex": OpenAlexConnector(),
    "gdelt": GdeltConnector(),
}

# Courtesy delay between requests for sources with no documented
# mandated throttle (GDELT's own 5s throttle is handled inside the
# connector itself, per query, already).
COURTESY_DELAY_SECONDS = 1.0


def _month_windows(months: int) -> list[tuple[str, str]]:
    """[(first_day, last_day), ...] for the `months` calendar months
    before the current one, oldest first — e.g. called in Dec 2026 with
    months=3 gives Sep, Oct, Nov 2026 (not the current, still-in-progress
    month, so every window is a genuinely complete historical period)."""
    today = datetime.now(timezone.utc).date()
    windows = []
    year, month = today.year, today.month
    for _ in range(months):
        month -= 1
        if month == 0:
            month = 12
            year -= 1
        last_day = monthrange(year, month)[1]
        windows.append((date(year, month, 1).isoformat(), date(year, month, last_day).isoformat()))
    return list(reversed(windows))


def _backfill_checkpoint_path(source_id: str) -> Path:
    return CHECKPOINT_ROOT / f"{source_id}_backfill.json"


def _read_done_months(source_id: str) -> set[str]:
    path = _backfill_checkpoint_path(source_id)
    if not path.exists():
        return set()
    return set(json.loads(path.read_text()).get("done_months", []))


def _mark_month_done(source_id: str, month_start: str) -> None:
    path = _backfill_checkpoint_path(source_id)
    done = _read_done_months(source_id)
    done.add(month_start)
    CHECKPOINT_ROOT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"done_months": sorted(done), "last_run_at": datetime.now(timezone.utc).isoformat()}, indent=2))


def _log_run(entry: dict) -> None:
    OPERATIONS_ROOT.mkdir(parents=True, exist_ok=True)
    with (OPERATIONS_ROOT / "backfill_runs.jsonl").open("a") as f:
        f.write(json.dumps({**entry, "logged_at": datetime.now(timezone.utc).isoformat()}, default=str) + "\n")


def main() -> None:
    windows = _month_windows(BACKFILL_MONTHS)
    results = []
    for source_id, connector in CONNECTORS.items():
        done_months = _read_done_months(source_id)
        for start, end in windows:
            if start in done_months:
                continue
            print(f"[{source_id}] backfilling {start}..{end}", file=sys.stderr)
            t0 = time.monotonic()
            try:
                records = connector.fetch_range(start, end)
                bronze_path = connector.write_bronze(records) if records else None
                result = {
                    "source_id": source_id,
                    "window_start": start,
                    "window_end": end,
                    "status": "success",
                    "records_fetched": len(records),
                    "bronze_path": str(bronze_path) if bronze_path else None,
                }
                _mark_month_done(source_id, start)
            except Exception as exc:  # noqa: BLE001 - isolate one window's failure from the rest
                result = {
                    "source_id": source_id,
                    "window_start": start,
                    "window_end": end,
                    "status": "failed",
                    "error": str(exc),
                    "records_fetched": 0,
                }
            result["latency_seconds"] = round(time.monotonic() - t0, 3)
            _log_run(result)
            results.append(result)
            print(json.dumps(result, indent=2), file=sys.stderr)
            time.sleep(COURTESY_DELAY_SECONDS)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
