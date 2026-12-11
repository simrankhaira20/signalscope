"""gold_analytics — scheduled on BOTH entity_resolution's and
topic_classification's Datasets updating (Airflow Dataset scheduling
with a list is AND-semantics: this DAG waits for both upstream stages,
not just whichever finishes first). Derives entity relationships (which
need confirmed entity links) and then builds every gold_* table that
the frontend reads from."""
from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from common import DEFAULT_ARGS, GOLD_DATASET, SILVER_ENTITIES_DATASET, SILVER_TOPICS_DATASET


def _run_relationships() -> None:
    from processing.silver.pipeline import run_relationship_derivation

    run_relationship_derivation()


def _run_gold() -> None:
    from processing.gold.build_gold import run_gold_analytics

    run_gold_analytics()


with DAG(
    dag_id="gold_analytics",
    description="Derive entity relationships and build all Gold analytical tables",
    schedule=[SILVER_ENTITIES_DATASET, SILVER_TOPICS_DATASET],
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["processing", "signalscope"],
) as dag:
    derive_relationships = PythonOperator(task_id="derive_relationships", python_callable=_run_relationships)
    build_gold = PythonOperator(task_id="build_gold_tables", python_callable=_run_gold, outlets=[GOLD_DATASET])
    derive_relationships >> build_gold
