"""Silver-stage pipeline functions, factored out of the old monolithic
build_gold.py so each stage (normalize, entity-resolve, classify) can be
one Airflow task with its own dependency edges (orchestration/dags/),
not just one big script. Each function reads what it needs from Parquet
on disk and writes its own output — intentionally re-reading rather
than passing Python objects between tasks, since that's how these would
actually communicate across separate Airflow task instances.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import sys
import tempfile
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from processing.classification.topics import classify_signals
from processing.deduplication.dedup import assign_duplicate_groups
from processing.entity_resolution.relationships import build_relationships
from processing.entity_resolution.resolve import load_seed_entities, resolve_signal_entities
from processing.silver.metrics import extract_metrics
from processing.silver.normalize import normalize_record

BRONZE_ROOT = REPO_ROOT / "data" / "bronze"
SILVER_ROOT = REPO_ROOT / "data" / "silver"


def _atomic_write_parquet(df: pd.DataFrame, path: Path) -> None:
    """Write via a temp file + os.replace() in the same directory, so a
    reader of `path` (another Silver/Gold stage) always sees either the
    complete old file or the complete new one -- never a torn write from
    a crash or a concurrent reader catching it mid-write. Mirrors the
    same pattern already used for Bronze/checkpoint files in
    ingestion/common/base.py."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        os.close(fd)
        df.to_parquet(tmp_path, index=False)
        os.replace(tmp_path, path)
    except Exception:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp_path)
        raise


@contextlib.contextmanager
def _exclusive_lock(lock_path: Path):
    """POSIX advisory file lock (consistent with this project's
    Airflow/Linux/Mac-only deployment target -- Airflow itself has no
    native Windows support). Guards the metrics snapshot's
    read-modify-write below: without it, two overlapping
    run_normalization() calls (e.g. a manual re-run racing a scheduled
    Airflow task -- a realistic scenario in this project, since manual
    re-runs are a documented, routine operation) could each read the
    same prior snapshot, then each write back a version missing the
    other's new rows -- a lost update, not just a torn file."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def load_bronze_records(source_id: str | None = None) -> list[dict]:
    records = []
    if not BRONZE_ROOT.exists():
        return records
    source_dirs = [BRONZE_ROOT / source_id] if source_id else list(BRONZE_ROOT.iterdir())
    for source_dir in source_dirs:
        if not source_dir.is_dir():
            continue
        for json_path in source_dir.rglob("*.json"):
            batch = json.loads(json_path.read_text())
            for record in batch:
                record["_bronze_path"] = str(json_path.relative_to(REPO_ROOT))
                records.append(record)
    return records


def _collapse_repeat_observations(signals: list[dict], bronze_records: list[dict]) -> tuple[list[dict], list[dict]]:
    """A connector can legitimately re-fetch the same (source_id,
    source_item_id) across separate ingestion runs (e.g. a model's
    metadata still falls within the fetch window on the next run). Since
    signal_id is now derived deterministically from that pair (see
    normalize.py — it used to be a fresh uuid4() per call, which hid this
    entirely), re-normalizing all of Bronze would otherwise produce
    multiple signals.parquet rows sharing one signal_id, violating its
    role as a primary key downstream (set_index("signal_id") in
    run_relationship_derivation requires uniqueness). Keep only the
    latest observation per signal_id, paired with its matching bronze
    record so metric extraction stays aligned."""
    latest_index: dict[str, int] = {}
    for i, signal in enumerate(signals):
        sid = signal["signal_id"]
        if sid not in latest_index or signal["discovered_at"] > signals[latest_index[sid]]["discovered_at"]:
            latest_index[sid] = i
    kept_indices = sorted(latest_index.values())
    return [signals[i] for i in kept_indices], [bronze_records[i] for i in kept_indices]


def run_normalization() -> pd.DataFrame:
    """Bronze -> canonical Signal rows -> dedup -> signals.parquet."""
    SILVER_ROOT.mkdir(parents=True, exist_ok=True)
    bronze_records = load_bronze_records()
    signals = [normalize_record(r["source_id"], r) for r in bronze_records]
    signals, bronze_records = _collapse_repeat_observations(signals, bronze_records)
    signals = assign_duplicate_groups(signals)
    signals_df = pd.DataFrame(signals)
    _atomic_write_parquet(signals_df, SILVER_ROOT / "signals.parquet")

    # Metric snapshots are extracted alongside normalization (same Bronze
    # payload is already in hand) and accumulate across runs.
    payload_by_signal_id = {s["signal_id"]: r["payload"] for r, s in zip(bronze_records, signals)}
    metric_rows = []
    for signal in signals:
        metric_rows.extend(extract_metrics(signal, payload_by_signal_id[signal["signal_id"]]))
    new_metrics_df = pd.DataFrame(
        metric_rows,
        columns=["signal_id", "source_id", "source_item_id", "captured_at", "metric_name", "metric_value"],
    )
    metrics_path = SILVER_ROOT / "signal_metrics_snapshots.parquet"
    # Locked: this is read-modify-write (accumulate onto the existing
    # file), unlike every other write in this module which fully
    # replaces its output -- see _exclusive_lock's docstring.
    with _exclusive_lock(SILVER_ROOT / ".signal_metrics_snapshots.lock"):
        if metrics_path.exists():
            existing = pd.read_parquet(metrics_path)
            combined = pd.concat([existing, new_metrics_df], ignore_index=True).drop_duplicates(
                subset=["source_id", "source_item_id", "captured_at", "metric_name"]
            )
        else:
            combined = new_metrics_df
        _atomic_write_parquet(combined, metrics_path)
    return signals_df


def _read_signals() -> pd.DataFrame:
    path = SILVER_ROOT / "signals.parquet"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing — run_normalization() must run first")
    return pd.read_parquet(path)


def run_entity_resolution() -> pd.DataFrame:
    """signals.parquet -> signal_entities.parquet (exact/alias/fuzzy)."""
    signals_df = _read_signals()
    signals = signals_df.to_dict("records")
    links = resolve_signal_entities(signals)
    links_df = (
        pd.DataFrame(links)
        if links
        else pd.DataFrame(columns=["signal_id", "entity_id", "confidence", "match_method"])
    )
    _atomic_write_parquet(links_df, SILVER_ROOT / "signal_entities.parquet")

    entities = load_seed_entities()
    entities_df = pd.DataFrame(
        [{"entity_id": e["entity_id"], "entity_type": e["entity_type"], "canonical_name": e["canonical_name"]} for e in entities]
    )
    _atomic_write_parquet(entities_df, SILVER_ROOT / "entities.parquet")
    return links_df


def run_topic_classification() -> pd.DataFrame:
    """signals.parquet -> signal_topics.parquet (controlled taxonomy)."""
    signals_df = _read_signals()
    topic_rows = classify_signals(signals_df.to_dict("records"))
    topics_df = (
        pd.DataFrame(topic_rows)
        if topic_rows
        else pd.DataFrame(columns=["signal_id", "topic", "confidence"])
    )
    _atomic_write_parquet(topics_df, SILVER_ROOT / "signal_topics.parquet")
    return topics_df


def run_relationship_derivation() -> pd.DataFrame:
    """signals.parquet + signal_entities.parquet -> signal_relationships.parquet.
    Depends on entity_resolution's output, not topic_classification's."""
    signals_df = _read_signals()
    links_path = SILVER_ROOT / "signal_entities.parquet"
    links_df = pd.read_parquet(links_path) if links_path.exists() else pd.DataFrame()
    entities = load_seed_entities()
    entities_by_id = {e["entity_id"]: e for e in entities}
    signals_by_id = signals_df.set_index("signal_id").to_dict("index")
    for sid, row in signals_by_id.items():
        row["signal_id"] = sid

    relationships = build_relationships(links_df.to_dict("records"), signals_by_id, entities_by_id)
    relationships_df = (
        pd.DataFrame(relationships)
        if relationships
        else pd.DataFrame(columns=["from_entity_id", "to_entity_id", "relationship_type", "evidence_signal_id", "confidence"])
    )
    _atomic_write_parquet(relationships_df, SILVER_ROOT / "signal_relationships.parquet")
    return relationships_df


def load_all_silver() -> dict[str, pd.DataFrame]:
    tables = {}
    for name in ["signals", "signal_entities", "signal_topics", "signal_relationships", "entities", "signal_metrics_snapshots"]:
        path = SILVER_ROOT / f"{name}.parquet"
        tables[name] = pd.read_parquet(path) if path.exists() else pd.DataFrame()
    return tables
