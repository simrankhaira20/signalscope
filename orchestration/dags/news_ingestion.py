"""news_ingestion — GDELT connector. Independent of every other source;
a GDELT failure (seen for real in Phase 2 testing — a 429 after too many
requests) must never block the other five ingestion DAGs."""
from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from common import BRONZE_DATASETS, DEFAULT_ARGS, run_connector


def _run() -> dict:
    from ingestion.connectors.gdelt import GdeltConnector

    return run_connector(GdeltConnector())


with DAG(
    dag_id="news_ingestion",
    description="Ingest AI-related news from GDELT DOC 2.0 API",
    schedule="@hourly",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["ingestion", "signalscope"],
) as dag:
    PythonOperator(
        task_id="fetch_gdelt",
        python_callable=_run,
        outlets=[BRONZE_DATASETS["gdelt"]],
    )
