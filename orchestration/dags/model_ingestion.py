"""model_ingestion — Hugging Face Hub connector."""
from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from common import BRONZE_DATASETS, DEFAULT_ARGS, run_connector


def _run() -> dict:
    from ingestion.connectors.huggingface import HuggingFaceConnector

    return run_connector(HuggingFaceConnector())


with DAG(
    dag_id="model_ingestion",
    description="Ingest model releases from the Hugging Face Hub API",
    schedule="@hourly",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["ingestion", "signalscope"],
) as dag:
    PythonOperator(
        task_id="fetch_huggingface",
        python_callable=_run,
        outlets=[BRONZE_DATASETS["huggingface"]],
    )
