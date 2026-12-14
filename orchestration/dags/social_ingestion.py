"""social_ingestion — Bluesky connector. Uses getAuthorFeed over a
curated account list rather than searchPosts, which returned 403 from a
CDN WAF unauthenticated in every Phase 0/2 test (docs/source_contracts.md).
A dead or unreachable handle in the curated list is isolated inside the
connector itself, not just at the DAG level."""
from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from common import BRONZE_DATASETS, DEFAULT_ARGS, run_connector


def _run() -> dict:
    from ingestion.connectors.bluesky import BlueskyConnector

    return run_connector(BlueskyConnector())


with DAG(
    dag_id="social_ingestion",
    description="Ingest AI-related posts from a curated Bluesky account list",
    schedule="@hourly",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["ingestion", "signalscope"],
) as dag:
    PythonOperator(
        task_id="fetch_bluesky",
        python_callable=_run,
        outlets=[BRONZE_DATASETS["bluesky"]],
    )
