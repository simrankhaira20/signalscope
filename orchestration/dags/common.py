"""Shared constants for the SignalScope DAGs — repo path on sys.path so
DAG tasks can import the same ingestion/processing code the standalone
scripts use, and the Dataset objects that express real cross-DAG
dependencies (Airflow schedules a downstream DAG when its Datasets are
updated, instead of a brittle ExternalTaskSensor chain).
"""
from __future__ import annotations

import sys
from datetime import timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from airflow.datasets import Dataset

DEFAULT_ARGS = {
    "retries": 3,
    "retry_exponential_backoff": True,
    # NOTE: this used to be "retry_delay_sec": 30 -- not a real
    # BaseOperator parameter. Airflow's default_args merging silently
    # discards unrecognized keys rather than raising, so every task was
    # actually retrying on the framework default (5 minutes), 10x the
    # intended delay, with no error ever surfaced. `retry_delay` is the
    # real parameter and takes a timedelta.
    "retry_delay": timedelta(seconds=30),
}


def run_connector(connector: Any) -> dict:
    """Run a Connector and raise if it failed, so Airflow actually marks
    the task failed. Connector.run() deliberately never raises (that's
    what gives failure isolation between sibling connectors within one
    process — see ingestion/common/base.py) but that means its "failed"
    status dict looks like a normal return value to a PythonOperator,
    which only fails a task when the callable raises. Every ingestion
    DAG's _run() must go through this wrapper instead of returning
    connector.run()'s dict directly, or a real connector failure is
    silently reported as a successful task run."""
    result = connector.run()
    if result.get("status") != "success":
        raise RuntimeError(
            f"{result.get('source_id', connector.source_id)} ingestion failed "
            f"at stage={result.get('stage', 'unknown')}: {result.get('error')}"
        )
    return result

BRONZE_DATASETS = {
    "gdelt": Dataset("signalscope://bronze/gdelt"),
    "huggingface": Dataset("signalscope://bronze/huggingface"),
    "github": Dataset("signalscope://bronze/github"),
    "hackernews": Dataset("signalscope://bronze/hackernews"),
    "openalex": Dataset("signalscope://bronze/openalex"),
    "arxiv": Dataset("signalscope://bronze/arxiv"),
    "bluesky": Dataset("signalscope://bronze/bluesky"),
}
SILVER_SIGNALS_DATASET = Dataset("signalscope://silver/signals")
SILVER_ENTITIES_DATASET = Dataset("signalscope://silver/signal_entities")
SILVER_TOPICS_DATASET = Dataset("signalscope://silver/signal_topics")
GOLD_DATASET = Dataset("signalscope://gold/tables")
