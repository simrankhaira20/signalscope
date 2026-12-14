"""Shared connector interface, checkpointing, and HTTP retry helpers.

Every source connector implements Connector so that rate-limit handling,
retries, and Bronze persistence live here once instead of being
re-implemented per source. A failure in one connector must never raise
out of its own `run()` and affect another source's ingestion.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

# Secrets this project passes as URL query params (OpenAlex's api_key is
# the real, currently-used one -- OpenAlex's API has no header-based auth
# option) rather than in a header. A network-level failure's exception
# message embeds the full request URL verbatim, query string included
# (verified: requests.get(url, params={"api_key": "SECRET", ...}) against
# an unreachable host raises "...Max retries exceeded with url:
# /works?api_key=SECRET&...") -- and that message flows straight through
# Connector.run()'s "error" field into data/operations/pipeline_runs.jsonl,
# which the Data Operations page serves to the browser on every failed
# run. Scrubbed defensively for every *_TOKEN/*_KEY-style env var this
# project reads (ingestion/connectors/*.py), not just the one confirmed
# path, since a future connector could hit the same pattern.
_SECRET_QUERY_PARAM_RE = re.compile(
    r"(?i)([?&](?:api_key|token|password|app_password|secret|key)=)[^&\s]+"
)


def _redact_secrets(text: str) -> str:
    return _SECRET_QUERY_PARAM_RE.sub(r"\1***REDACTED***", text)

REPO_ROOT = Path(__file__).resolve().parents[2]
BRONZE_ROOT = REPO_ROOT / "data" / "bronze"
CHECKPOINT_ROOT = REPO_ROOT / "ingestion" / "checkpoints"


def _atomic_write_text(path: Path, content: str) -> None:
    """Write `content` to `path` such that a crash or kill mid-write can
    never leave a truncated/corrupt file at `path` — write to a sibling
    temp file in the same directory (so the final replace is same-
    filesystem, which is what makes it atomic on POSIX and Windows),
    flush + fsync it, then atomically replace the target. On any failure
    the original file (if any) is left exactly as it was."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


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
    try:
        return json.loads(path.read_text())
    except (json.JSONDecodeError, UnicodeDecodeError):
        # A checkpoint file should never actually be invalid JSON once
        # write_checkpoint's atomic replace is in place (see
        # _atomic_write_text), but treating a corrupt file (e.g. one
        # written before this fix, or edited externally) as "no
        # checkpoint yet" is strictly safer than letting it crash this
        # source's entire run — it costs one source a re-fetch of its
        # existing bounded page, not silent data loss or a hard crash
        # that blocks every other connector in the same ingestion run.
        return {}


def write_checkpoint(source_id: str, checkpoint: dict[str, Any]) -> None:
    path = CHECKPOINT_ROOT / f"{source_id}.json"
    _atomic_write_text(path, json.dumps(checkpoint, indent=2, default=str))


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
        raise ConnectorError(_redact_secrets(f"{url} -> HTTP {resp.status_code}: {resp.text[:300]}"))

    raise ConnectorError(_redact_secrets(f"Exhausted retries for {url}: {last_exc}"))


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
        source and ingestion date. Never overwrites a prior run's file,
        and never leaves a truncated/corrupt file at the final path if
        interrupted mid-write (see _atomic_write_text) — a half-written
        Bronze file would otherwise break load_bronze_records()'s
        json.loads() for every connector's data on the next full
        Silver rebuild, not just this source's."""
        date_partition = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        out_dir = BRONZE_ROOT / self.source_id / date_partition
        run_ts = datetime.now(timezone.utc).strftime("%H%M%S_%f")
        out_path = out_dir / f"{run_ts}.json"
        _atomic_write_text(out_path, json.dumps([r.__dict__ for r in records], indent=2, default=str))
        return out_path

    def run(self) -> dict[str, Any]:
        """Run one ingestion cycle. Isolates failures: returns a status
        dict instead of raising, so a DAG/orchestrator can mark this
        source's task failed without affecting sibling tasks. Every
        stage (fetch, Bronze persistence, checkpoint persistence) is
        isolated the same way, and the checkpoint is only ever advanced
        after Bronze has durably persisted the records it describes —
        a Bronze write failure must never be reported as success, and
        must never let the checkpoint skip past records that were
        fetched but not actually saved."""
        checkpoint = read_checkpoint(self.source_id)
        try:
            records = self.fetch_since(checkpoint)
        except Exception as exc:  # noqa: BLE001 - intentional isolation boundary
            return {
                "source_id": self.source_id,
                "status": "failed",
                "stage": "fetch",
                "error": str(exc),
                "records_fetched": 0,
            }

        try:
            bronze_path = self.write_bronze(records) if records else None
        except Exception as exc:  # noqa: BLE001 - intentional isolation boundary
            # Records were fetched but not durably persisted: do not
            # advance the checkpoint. A retry must be able to fetch and
            # persist them again.
            return {
                "source_id": self.source_id,
                "status": "failed",
                "stage": "bronze_write",
                "error": str(exc),
                "records_fetched": len(records),
            }

        try:
            new_checkpoint = self.next_checkpoint(checkpoint, records)
            write_checkpoint(self.source_id, new_checkpoint)
        except Exception as exc:  # noqa: BLE001 - intentional isolation boundary
            # Bronze IS durably persisted at this point, so no fetched
            # data is lost — only the checkpoint failed to advance. A
            # retry will re-fetch (and re-persist, as a separate Bronze
            # file) the same window; downstream dedup on signal_id /
            # content hash makes that safe rather than duplicating data.
            return {
                "source_id": self.source_id,
                "status": "failed",
                "stage": "checkpoint_write",
                "error": str(exc),
                "records_fetched": len(records),
                "bronze_path": str(bronze_path) if bronze_path else None,
            }

        return {
            "source_id": self.source_id,
            "status": "success",
            "records_fetched": len(records),
            "bronze_path": str(bronze_path) if bronze_path else None,
            "checkpoint": new_checkpoint,
        }
