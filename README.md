# SignalScope

> From scattered signals to ecosystem intelligence.

A multi-source intelligence platform that collects fragmented AI-ecosystem
information (news, model releases, repos, discussions, research papers,
social posts), normalizes it into one canonical data model, resolves
entities across sources, classifies it against a controlled topic
taxonomy, derives entity relationships, and surfaces attention/momentum
analytics — orchestrated end-to-end by Apache Airflow. Every number in
the product comes from a real pipeline run against live public APIs;
nothing in `data/` or the frontend is a hardcoded sample, and metrics
that don't have enough history to support a claim report
`insufficient_history` honestly instead of a fabricated delta (see
`docs/data_model.md`).

See [docs/product_spec.md](docs/product_spec.md), [docs/architecture.md](docs/architecture.md),
[docs/data_model.md](docs/data_model.md), [docs/source_contracts.md](docs/source_contracts.md),
and [docs/implementation_plan.md](docs/implementation_plan.md) for the full design writeup,
including the real, live-verified API quirks each connector had to work around.

## Screenshots

All five below are live screenshots of the running app against a real
pipeline run (461 signals across 7 sources) — not mockups.

| | |
|---|---|
| ![Ecosystem Overview](docs/screenshots/01_ecosystem_overview.jpg) Ecosystem Overview | ![Trend Explorer](docs/screenshots/02_trend_explorer.jpg) Trend Explorer |
| ![Entity Explorer](docs/screenshots/03_entity_explorer.jpg) Entity Explorer | ![Signal Explorer](docs/screenshots/04_signal_explorer.jpg) Signal Explorer |
| ![Data Operations](docs/screenshots/05_data_operations.jpg) Data Operations — note the real GDELT 429 failure, isolated from the other 6 sources | |

## What's here

- **7 source connectors**, each isolated so one failing never blocks the rest:
  GDELT (news), Hugging Face (models), GitHub (repos), Hacker News
  (discussions), OpenAlex + arXiv (research), Bluesky (social, via
  `getAuthorFeed` for a curated account list — `searchPosts` returns 403
  unauthenticated, documented in `source_contracts.md` rather than
  silently worked around).
- **Bronze → Silver → Gold** pipeline: raw JSON → canonical, deduplicated
  `Signal` rows with stable, content-addressed IDs → entity-resolved,
  topic-classified, relationship-derived analytics tables.
- **Entity resolution**: exact/alias match → RapidFuzz fuzzy match →
  confidence-scored candidate queue. Low-confidence "candidate" matches
  are kept (never deleted) but excluded from Gold aggregation and from
  relationship evidence, so a fuzzy false positive can't quietly inflate
  an entity's attention count.
- **14-topic controlled taxonomy**, keyword-classified, multi-label.
- **Entity relationships**: seeded known facts (OpenAI → GPT-4, Anthropic
  → Claude, …) plus co-occurrence relationships derived per-source
  (`model_has_repo`, `model_has_paper`, `org_announces`, `related_signal`).
- **Apache Airflow**, 11 DAGs (`news_ingestion` … `data_quality_checks`),
  wired with Dataset-based scheduling so downstream DAGs trigger on real
  upstream completion rather than a fixed clock. Runs locally against
  SQLite + `SequentialExecutor` — see "Running Airflow" below.
- **FastAPI + DuckDB** serving Gold/Silver Parquet as JSON, one DuckDB
  connection per process with a `cursor()` per request (a shared
  connection per-request caused real write-write conflicts under
  concurrent load — see `docs/source_contracts.md`).
- **React + TypeScript** frontend, five pages sharing one global filter
  bar: Ecosystem Overview, Trend Explorer, Entity Explorer, Signal
  Explorer, Data Operations.
- **53 pytest tests**: connector/parsing/schema, dedup, entity resolution,
  topic classification, relationships, metrics, Airflow DAG integrity,
  and integration/idempotency tests run against real ingested data (not
  fixtures) — including regression tests for two real bugs this build
  found and fixed (a DuckDB cursor-description staleness bug in the API,
  and a signal-identity bug where re-normalizing Bronze reassigned random
  IDs to already-seen signals).

## Running it locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # GITHUB_TOKEN raises GitHub's 60/hr unauthenticated cap — see comments in the file
```

1. **Ingest** (hits live APIs, writes Bronze JSON, logs run metadata to
   `data/operations/pipeline_runs.jsonl` for the Data Operations page):
   ```bash
   python scripts/run_ingestion.py
   ```
2. **Build Silver + Gold** (normalize, dedupe, resolve entities, classify
   topics, derive relationships, aggregate):
   ```bash
   python -m processing.gold.build_gold
   ```
3. **Run data quality checks** (writes `data/quality/latest_report.json`):
   ```bash
   python -c "from processing.quality.checks import run_data_quality_checks; run_data_quality_checks()"
   ```
4. **Serve the API**:
   ```bash
   uvicorn api.main:app --reload
   ```
5. **Run the frontend**:
   ```bash
   cd frontend && npm install && npm run dev
   ```

## Running Airflow

The 11 DAGs run locally against SQLite + `SequentialExecutor` — no
Postgres or Celery needed, consistent with this project's "no
Kubernetes/microservices" constraint:

```bash
source scripts/airflow_env.sh
airflow db migrate
airflow dags test news_ingestion $(date +%F)        # or any of the other 10 DAG ids
```

Dataset-based scheduling means `silver_normalization` fires when any
ingestion DAG's Bronze dataset updates, `entity_resolution` and
`topic_classification` both fire off Silver's `signals` dataset, and
`gold_analytics` waits for both of those before building Gold tables —
run `airflow scheduler` to see this happen automatically instead of
triggering each DAG by hand.

## Docker Compose

```bash
docker compose up --build api frontend
```

Builds and runs the API (port 8000) and frontend (port 5173) against
whatever's already in `./data` on the host (bind-mounted, not baked into
the image). Airflow isn't containerized here — it already runs locally
via `scripts/airflow_env.sh` above, and bundling `apache-airflow`'s
dependency footprint into this compose file would force a multi-GB image
rebuild just to demonstrate scheduling that already works. The `postgres`
service is defined for `database/schemas/postgres_schema.sql` but isn't
required for the pipeline or frontend to run, since both use local
Parquet/DuckDB.

## Tests

```bash
pytest
```

## What this is not

Not a tutorial dashboard with sample data, and not a claim that signal
volume/attention metrics measure adoption, revenue, or quality — see
`docs/data_model.md` for exact metric definitions and their limits.
