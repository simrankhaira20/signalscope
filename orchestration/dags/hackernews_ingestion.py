"""hackernews_ingestion — Hacker News Firebase connector."""
from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from common import BRONZE_DATASETS, DEFAULT_ARGS, run_connector


def _run() -> dict:
    from ingestion.connectors.hackernews import HackerNewsConnector

    return run_connector(HackerNewsConnector())


with DAG(
    dag_id="hackernews_ingestion",
    description="Ingest AI-related discussions from the Hacker News Firebase API",
    schedule="@hourly",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["ingestion", "signalscope"],
) as dag:
    PythonOperator(
        task_id="fetch_hackernews",
        python_callable=_run,
        outlets=[BRONZE_DATASETS["hackernews"]],
    )
