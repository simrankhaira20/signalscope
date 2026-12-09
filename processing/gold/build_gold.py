"""Bronze -> Silver -> Gold pipeline for the Phase 1 vertical slice.

Reads every Bronze JSON file written by the four connectors, normalizes
to the canonical Signal schema, dedups, resolves entities against the
seed set, and writes Silver + Gold tables as Parquet so DuckDB can serve
them directly. This is a script, not a DAG, for Phase 1 — Phase 3
converts this logic into real Airflow tasks (docs/implementation_plan.md).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from processing.deduplication.dedup import assign_duplicate_groups
from processing.entity_resolution.resolve import resolve_signal_entities
from processing.silver.normalize import normalize_record

BRONZE_ROOT = REPO_ROOT / "data" / "bronze"
SILVER_ROOT = REPO_ROOT / "data" / "silver"
GOLD_ROOT = REPO_ROOT / "data" / "gold"


def load_bronze_records() -> list[dict]:
    records = []
    if not BRONZE_ROOT.exists():
        return records
    for source_dir in BRONZE_ROOT.iterdir():
        if not source_dir.is_dir():
            continue
        for json_path in source_dir.rglob("*.json"):
            batch = json.loads(json_path.read_text())
            for record in batch:
                record["_bronze_path"] = str(json_path.relative_to(REPO_ROOT))
                records.append(record)
    return records


def build_silver() -> pd.DataFrame:
    bronze_records = load_bronze_records()
    signals = [normalize_record(r["source_id"], r) for r in bronze_records]
    signals = assign_duplicate_groups(signals)
    df = pd.DataFrame(signals)
    SILVER_ROOT.mkdir(parents=True, exist_ok=True)
    df.to_parquet(SILVER_ROOT / "signals.parquet", index=False)

    links = resolve_signal_entities(signals)
    links_df = pd.DataFrame(links) if links else pd.DataFrame(
        columns=["signal_id", "entity_id", "confidence", "match_method"]
    )
    links_df.to_parquet(SILVER_ROOT / "signal_entities.parquet", index=False)
    return df


def build_gold(signals_df: pd.DataFrame) -> None:
    GOLD_ROOT.mkdir(parents=True, exist_ok=True)
    if signals_df.empty:
        for name in ("gold_signal_daily", "gold_source_distribution", "gold_entity_attention"):
            pd.DataFrame().to_parquet(GOLD_ROOT / f"{name}.parquet", index=False)
        return

    df = signals_df.copy()
    df["published_date"] = pd.to_datetime(df["published_at"], utc=True, errors="coerce").dt.date

    daily = (
        df.dropna(subset=["published_date"])
        .groupby(["published_date", "source_id", "signal_type"])
        .size()
        .reset_index(name="signal_count")
    )
    daily.to_parquet(GOLD_ROOT / "gold_signal_daily.parquet", index=False)

    source_dist = df.groupby("source_id").size().reset_index(name="signal_count")
    source_dist["share"] = source_dist["signal_count"] / source_dist["signal_count"].sum()
    source_dist.to_parquet(GOLD_ROOT / "gold_source_distribution.parquet", index=False)

    links_path = SILVER_ROOT / "signal_entities.parquet"
    if links_path.exists():
        links_df = pd.read_parquet(links_path)
        if not links_df.empty:
            # "candidate" links are below the fuzzy-accept threshold and
            # are queued for manual review (docs/data_model.md) — they
            # must never count toward attention/momentum as if confirmed.
            confirmed = links_df[links_df["match_method"] != "candidate"]
            merged = confirmed.merge(df[["signal_id", "published_date"]], on="signal_id", how="left")
            entity_attention = (
                merged.dropna(subset=["published_date"])
                .groupby(["published_date", "entity_id"])
                .size()
                .reset_index(name="signal_count")
            )
            entity_attention.to_parquet(GOLD_ROOT / "gold_entity_attention.parquet", index=False)
        else:
            pd.DataFrame(columns=["published_date", "entity_id", "signal_count"]).to_parquet(
                GOLD_ROOT / "gold_entity_attention.parquet", index=False
            )


def main() -> None:
    signals_df = build_silver()
    build_gold(signals_df)
    print(f"Silver signals: {len(signals_df)} rows")
    for path in sorted(GOLD_ROOT.glob("*.parquet")):
        print(f"Gold {path.name}: {len(pd.read_parquet(path))} rows")


if __name__ == "__main__":
    main()
