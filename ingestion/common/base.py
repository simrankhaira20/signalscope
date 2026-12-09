"""Shared connector interface, checkpointing, and HTTP retry helpers.

Every source connector implements Connector so that rate-limit handling,
retries, and Bronze persistence live here once instead of being
re-implemented per source. A failure in one connector must never raise
out of its own `run()` and affect another source's ingestion.
"""
from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

REPO_ROOT = Path(__file__).resolve().parents[2]
BRONZE_ROOT = REPO_ROOT / "data" / "bronze"
CHECKPOINT_ROOT = REPO_ROOT / "ingestion" / "checkpoints"


@dataclass
class RawRecord:
    """One Bronze record: the source's payload plus ingestion provenance."""

    source_id: str
    source_item_id: str
    fetched_at: str
    payload: dict[str, Any]


class RateLimitError(Exception):
    """Raised when a source signals it should be retried after a delay."""


class ConnectorError(Exception):
    """Raised for non-retryable connector failures (bad config, auth, etc.)."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_checkpoint(source_id: str) -> dict[str, Any]:
    path = CHECKPOINT_ROOT / f"{source_id}.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def write_checkpoint(source_id: str, checkpoint: dict[str, Any]) -> None:
    CHECKPOINT_ROOT.mkdir(parents=True, exist_ok=True)
    path = CHECKPOINT_ROOT / f"{source_id}.json"
    path.write_text(json.dumps(checkpoint, indent=2, default=str))


def http_get_with_backoff(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    max_retries: int = 4,
    base_delay_seconds: float = 2.0,
    timeout_seconds: float = 20.0,
) -> requests.Response:
    """GET with exponential backoff on 429/5xx. Raises ConnectorError on
    exhaustion or a non-retryable client error."""
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            resp = requests.get(
                url, params=params, headers=headers, timeout=timeout_seconds
            )
        except requests.RequestException as exc:
            last_exc = exc
            time.sleep(base_delay_seconds * (2**attempt))
            continue

        if resp.status_code == 200:
            return resp
        if resp.status_code in (429, 500, 502, 503, 504):
            time.sleep(base_delay_seconds * (2**attempt))
            last_exc = ConnectorError(f"{url} -> HTTP {resp.status_code}")
            continue
        raise ConnectorError(f"{url} -> HTTP {resp.status_code}: {resp.text[:300]}")

    raise ConnectorError(f"Exhausted retries for {url}: {last_exc}")


class Connector(ABC):
    """Base class every source connector extends."""

    source_id: str

    @abstractmethod
    def fetch_since(self, checkpoint: dict[str, Any]) -> list[RawRecord]:
        """Fetch new/updated records since the given checkpoint."""

    @abstractmethod
    def next_checkpoint(
        self, checkpoint: dict[str, Any], records: list[RawRecord]
    ) -> dict[str, Any]:
        """Compute the checkpoint to persist after this run."""

    def write_bronze(self, records: list[RawRecord]) -> Path:
        """Persist raw records as one JSON file per run, partitioned by
        source and ingestion date. Never overwrites a prior run's file."""
        date_partition = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        out_dir = BRONZE_ROOT / self.source_id / date_partition
        out_dir.mkdir(parents=True, exist_ok=True)
        run_ts = datetime.now(timezone.utc).strftime("%H%M%S_%f")
        out_path = out_dir / f"{run_ts}.json"
        out_path.write_text(
            json.dumps([r.__dict__ for r in records], indent=2, default=str)
        )
        return out_path

    def run(self) -> dict[str, Any]:
        """Run one ingestion cycle. Isolates failures: returns a status
        dict instead of raising, so a DAG/orchestrator can mark this
        source's task failed without affecting sibling tasks."""
        checkpoint = read_checkpoint(self.source_id)
        try:
            records = self.fetch_since(checkpoint)
        except Exception as exc:  # noqa: BLE001 - intentional isolation boundary
            return {
                "source_id": self.source_id,
                "status": "failed",
                "error": str(exc),
                "records_fetched": 0,
            }

        bronze_path = self.write_bronze(records) if records else None
        new_checkpoint = self.next_checkpoint(checkpoint, records)
        write_checkpoint(self.source_id, new_checkpoint)
        return {
            "source_id": self.source_id,
            "status": "success",
            "records_fetched": len(records),
            "bronze_path": str(bronze_path) if bronze_path else None,
            "checkpoint": new_checkpoint,
        }
