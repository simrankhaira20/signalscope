"""research_ingestion — OpenAlex and arXiv connectors, as two
independent tasks in one DAG since they're the same "research" source
family but genuinely separate APIs with separate failure modes
(verified in Phase 2: arXiv needs https://export.arxiv.org specifically,
OpenAlex shares a per-IP budget without a key)."""
from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from common import BRONZE_DATASETS, DEFAULT_ARGS, run_connector


def _run_openalex() -> dict:
    from ingestion.connectors.openalex import OpenAlexConnector

    return run_connector(OpenAlexConnector())


def _run_arxiv() -> dict:
    from ingestion.connectors.arxiv import ArxivConnector

    return run_connector(ArxivConnector())


with DAG(
    dag_id="research_ingestion",
    description="Ingest AI research papers from OpenAlex and arXiv",
    schedule="@hourly",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["ingestion", "signalscope"],
) as dag:
    PythonOperator(
        task_id="fetch_openalex",
        python_callable=_run_openalex,
        outlets=[BRONZE_DATASETS["openalex"]],
    )
    PythonOperator(
        task_id="fetch_arxiv",
        python_callable=_run_arxiv,
        outlets=[BRONZE_DATASETS["arxiv"]],
    )
