"""entity_resolution — scheduled on Silver signals updating. Runs
exact/alias/RapidFuzz-fuzzy matching against the seed entity set and
writes signal_entities (processing/entity_resolution/resolve.py);
never runs before silver_normalization, by construction of the
Dataset dependency, not by a manually-ordered schedule time."""
from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from common import DEFAULT_ARGS, SILVER_ENTITIES_DATASET, SILVER_SIGNALS_DATASET


def _run() -> None:
    from processing.silver.pipeline import run_entity_resolution

    run_entity_resolution()


with DAG(
    dag_id="entity_resolution",
    description="Resolve signals to canonical entities (exact/alias/fuzzy)",
    schedule=[SILVER_SIGNALS_DATASET],
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["processing", "signalscope"],
) as dag:
    PythonOperator(
        task_id="resolve_entities",
        python_callable=_run,
        outlets=[SILVER_ENTITIES_DATASET],
    )
