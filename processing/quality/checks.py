"""Data-quality checks over Silver/Gold — real measurements, appended to
a history file so the Data Operations page can show quality trends
across runs, not just a single snapshot. Every number here is computed
from the actual Parquet files on disk at run time; nothing is a fixed
target value pretending to be a measurement.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from processing.silver.pipeline import load_all_silver

QUALITY_ROOT = REPO_ROOT / "data" / "quality"
REQUIRED_FIELDS = ["signal_id", "source_id", "source_item_id", "signal_type", "title", "discovered_at"]


def run_data_quality_checks() -> dict:
    silver = load_all_silver()
    signals = silver["signals"]
    links = silver["signal_entities"]

    checks: dict = {"run_at": datetime.now(timezone.utc).isoformat()}
    checks["total_signals"] = int(len(signals))

    if signals.empty:
        checks["status"] = "no_data"
        _append_report(checks)
        return checks

    checks["duplicate_signal_id_count"] = int(signals["signal_id"].duplicated().sum())
    checks["null_url_rate"] = round(float(signals["url"].isna().mean()), 4)
    checks["null_published_at_rate"] = round(float(signals["published_at"].isna().mean()), 4)

    # format="ISO8601" is required, not optional: published_at mixes
    # date-only strings (openalex) with full ISO datetimes (every other
    # source). Without an explicit format, pandas infers one format from
    # the first value and silently coerces every non-matching row to NaT
    # instead of parsing it -- verified against this project's actual
    # data, this previously dropped ~half of all rows (every openalex,
    # huggingface, and bluesky record) to NaT, which also meant a
    # future-dated record from any of those sources went undetected here.
    published = pd.to_datetime(signals["published_at"], utc=True, errors="coerce", format="ISO8601")
    checks["future_published_at_count"] = int((published > pd.Timestamp.now(tz="UTC")).sum())

    missing_required = {
        field: int(signals[field].isna().sum()) for field in REQUIRED_FIELDS if field in signals.columns
    }
    checks["missing_required_field_counts"] = missing_required
    checks["schema_check_passed"] = (
        checks["duplicate_signal_id_count"] == 0
        and checks["future_published_at_count"] == 0
        and all(v == 0 for v in missing_required.values())
    )

    checks["signals_per_source"] = signals.groupby("source_id").size().to_dict()

    if not links.empty:
        confirmed = links[links["match_method"] != "candidate"]
        signals_with_entity = confirmed["signal_id"].nunique()
        checks["entity_resolution_coverage"] = round(signals_with_entity / len(signals), 4)
        checks["candidate_match_rate"] = round(
            (links["match_method"] == "candidate").mean(), 4
        ) if len(links) else 0.0
        checks["match_method_counts"] = links["match_method"].value_counts().to_dict()
    else:
        checks["entity_resolution_coverage"] = 0.0
        checks["candidate_match_rate"] = 0.0
        checks["match_method_counts"] = {}

    discovered = pd.to_datetime(signals["discovered_at"], utc=True, errors="coerce", format="ISO8601")
    latest_discovered = discovered.max()
    if pd.notna(latest_discovered):
        freshness_seconds = (datetime.now(timezone.utc) - latest_discovered.to_pydatetime()).total_seconds()
        checks["freshness_seconds"] = round(freshness_seconds, 1)
    else:
        checks["freshness_seconds"] = None

    checks["status"] = "ok" if checks["schema_check_passed"] else "schema_check_failed"
    _append_report(checks)
    return checks


def _append_report(checks: dict) -> None:
    QUALITY_ROOT.mkdir(parents=True, exist_ok=True)
    (QUALITY_ROOT / "latest_report.json").write_text(json.dumps(checks, indent=2, default=str))
    with (QUALITY_ROOT / "history.jsonl").open("a") as f:
        f.write(json.dumps(checks, default=str) + "\n")


if __name__ == "__main__":
    result = run_data_quality_checks()
    print(json.dumps(result, indent=2, default=str))
