"""github_ingestion — GitHub REST connector. Verified in Phase 0 that
unauthenticated requests are capped at 60/hr; GITHUB_TOKEN raises that
to 5,000/hr (docs/source_contracts.md) — an hourly schedule is safe
either way, but a tighter schedule would need the token."""
from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from common import BRONZE_DATASETS, DEFAULT_ARGS, run_connector


def _run() -> dict:
    from ingestion.connectors.github import GitHubConnector

    return run_connector(GitHubConnector())


with DAG(
    dag_id="github_ingestion",
    description="Ingest AI-related repo activity from the GitHub REST API",
    schedule="@hourly",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["ingestion", "signalscope"],
) as dag:
    PythonOperator(
        task_id="fetch_github",
        python_callable=_run,
        outlets=[BRONZE_DATASETS["github"]],
    )
