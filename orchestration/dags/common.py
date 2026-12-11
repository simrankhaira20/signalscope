"""Shared constants for the SignalScope DAGs — repo path on sys.path so
DAG tasks can import the same ingestion/processing code the standalone
scripts use, and the Dataset objects that express real cross-DAG
dependencies (Airflow schedules a downstream DAG when its Datasets are
updated, instead of a brittle ExternalTaskSensor chain).
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from airflow.datasets import Dataset

DEFAULT_ARGS = {
    "retries": 3,
    "retry_exponential_backoff": True,
    "retry_delay_sec": 30,
}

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
