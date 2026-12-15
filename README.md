# SignalScope

> From scattered signals to ecosystem intelligence.

SignalScope watches the public AI ecosystem — news, model releases, code
repos, developer discussion, research papers, and social posts — and
turns that noise into one connected picture: what's being talked about,
which organizations and products are mentioned together, and whether
attention to a given entity is rising or falling. Every number in the
product comes from a real pipeline run against live public APIs; nothing
in `data/` or the frontend is a hardcoded sample, and a metric without
enough history to support a claim reports `insufficient_history` honestly
instead of a fabricated delta (see [docs/data_model.md](docs/data_model.md)).

**[Read the full case study →](docs/case_study.md)** for the project
narrative — the problem, the design decisions, real bugs caught by
testing against real data, and honest results. A ~3-minute
[screen-recording voiceover script](docs/video_script.md) is also
available for a walkthrough recording.

See [docs/product_spec.md](docs/product_spec.md), [docs/architecture.md](docs/architecture.md),
[docs/data_model.md](docs/data_model.md), [docs/source_contracts.md](docs/source_contracts.md),
and [docs/implementation_plan.md](docs/implementation_plan.md) for the full design
writeup, including the real, live-verified API quirks each connector had
to work around, and exactly what was descoped and why.

## Screenshots

All below are live screenshots of the running app against a real
pipeline run (841 canonical signals across 7 sources) — not mockups.

| | |
|---|---|
| ![Ecosystem Overview](docs/screenshots/01_ecosystem_overview.jpg) Ecosystem Overview | ![Trend Explorer](docs/screenshots/02_trend_explorer.jpg) Trend Explorer |
| ![Entity Explorer](docs/screenshots/03_entity_explorer.jpg) Entity Explorer | ![Signal Explorer](docs/screenshots/04_signal_explorer.jpg) Signal Explorer |
| ![Data Operations](docs/screenshots/05_data_operations.jpg) Data Operations — note the real GDELT 429 failure, isolated from the other 6 sources | ![Growth categories](docs/screenshots/08_growth_categories.jpg) "AI Agents" is a real 52-vs-1-signal, +5100% swing — correctly labeled `low_baseline`, not presented as a trend |
| ![Relationship Network](docs/screenshots/06_relationship_network.jpg) Entity Landscape — Relationship Network (solid = documented fact, dashed = inferred co-occurrence) | ![Source Coverage](docs/screenshots/07_source_coverage.jpg) Entity Landscape — Source Coverage (bipartite source↔entity graph, edge = confirmed mention) |

## Architecture

```
┌──────────────────────────── 7 source connectors ────────────────────────────┐
│  GDELT · Hugging Face · GitHub · Hacker News · OpenAlex · arXiv · Bluesky   │
└───────────────────────────────────┬──────────────────────────────────────────┘
                                     │  raw JSON, one record per API hit
                                     ▼
                      BRONZE   data/bronze/{source}/{date}/*.json
                      immutable, never overwritten, replayable
                                     │
                       normalize → canonical Signal rows
                       content-hash dedup → stable signal_id (uuid5)
                                     ▼
                      SILVER   data/silver/*.parquet
                      signals · signal_entities · signal_topics ·
                      signal_relationships · entities · metrics_snapshots
                                     │
          entity resolution (exact → alias → fuzzy, confidence-scored)
          topic classification (14-topic controlled taxonomy)
          relationship derivation (seeded facts + co-occurrence)
                                     ▼
                      GOLD     data/gold/*.parquet
                      pre-aggregated analytical tables — the only thing
                      the API serves to the frontend for charts
                                     │
                                     ▼
                      FastAPI (api/main.py) — DuckDB reads Parquet directly
                                     │  JSON over HTTP
                                     ▼
                      React + TypeScript frontend, 5 pages,
                      one shared global filter (source/type/topic/date)
```

Apache Airflow (`orchestration/dags/`, 11 DAGs) drives every arrow from
Bronze onward, with Dataset-based scheduling so downstream DAGs trigger
on real upstream completion rather than a fixed clock — see "Running
Airflow" below. A full design rationale (why Bronze/Silver/Gold instead
of one pipeline, why DuckDB, why Airflow over cron) is in
[docs/architecture.md](docs/architecture.md).

**Tech stack**: Python (ingestion + transforms) · Apache Airflow
(orchestration) · Parquet + JSON (Bronze/Silver/Gold) · DuckDB
(analytical serving, embedded — no server process) · RapidFuzz (fuzzy
entity matching) · FastAPI (API layer) · React + TypeScript + React
Router + Plotly (frontend) · pytest · Docker Compose. Deliberately
excluded: Spark, Kafka, Kubernetes, a graph database, microservices —
this is a single-machine-scale pipeline by design, not a distributed
systems demo.

## Data sources

Each connector implements one shared `Connector` interface
(`ingestion/common/base.py`) and is isolated from the others — one
source rate-limiting or failing never blocks the rest, which the
Data Operations page proves with a real, non-staged GDELT 429 captured
mid-build (see screenshot above).

| Source | Signal type | Endpoint | Auth | Notes |
|---|---|---|---|---|
| **GDELT** | news | DOC 2.0 API (`api.gdeltproject.org`) | none | Throttled client-side to 1 req/5s — the API returns a plain-text notice, not JSON, if hit faster |
| **Hugging Face** | model | Hub API (`/api/models`) | optional `HF_TOKEN` | Incremental via `lastModified` cursor, sorted descending |
| **GitHub** | repo | REST search API | optional `GITHUB_TOKEN` | Unauthenticated calls are capped at 60 req/hr (vs. 5,000/hr with a token) — runs degraded without one rather than blocking the other connectors |
| **Hacker News** | discussion | Firebase API (`hacker-news.firebaseio.com`) | none | No search endpoint exists, so it pulls recent story IDs and filters client-side by an AI-keyword pattern; checkpointed on the max HN item ID seen |
| **OpenAlex** | paper | `/works` | none (optional key raises the shared budget) | Bounded to `to_publication_date:<today>` — OpenAlex's cover date can otherwise land months in the future for forthcoming issues, which was a real bug this build found and fixed (see commit history) |
| **arXiv** | paper | Atom/XML API (`export.arxiv.org`) | none | Must use `https://export.arxiv.org`, not the plain `http://` form, which returned an empty body during live testing |
| **Bluesky** | social_post | AT Protocol public API | optional app password | `searchPosts` returns 403 unauthenticated from this network; rather than guess around it, this connector pulls `getAuthorFeed` for a curated list of real, verified-reachable AI-ecosystem accounts |

Every one of these quirks was found by actually calling the live API during
development, not inferred from docs — the full list, with the exact
failing requests, is in [docs/source_contracts.md](docs/source_contracts.md).

## What's here

- **Bronze → Silver → Gold** pipeline: raw JSON → canonical, deduplicated
  `Signal` rows with stable, content-addressed IDs (`uuid5` over
  `source_id` + `source_item_id`, so re-running normalization never
  reshuffles identity) → entity-resolved, topic-classified,
  relationship-derived analytics tables.
- **Real historical backfill** (`scripts/run_backfill.py`) for the three
  sources whose APIs support date-ranged historical queries (arXiv,
  OpenAlex, GDELT) — see "Backfilling historical data" below. The other
  four sources have no historical query capability to backfill from.
- **Entity resolution**: exact/alias match → RapidFuzz fuzzy match →
  confidence-scored candidate queue. Low-confidence "candidate" matches
  are kept (never deleted) but excluded from Gold aggregation and from
  relationship evidence, so a fuzzy false positive can't quietly inflate
  an entity's attention count. Measured 1.000 precision / 1.000 recall
  against a 25-case hand-labeled eval set (`tests/test_entity_resolution_eval.py`).
- **14-topic controlled taxonomy** (LLMs, AI Agents, Multimodal AI,
  Generative AI, AI Infrastructure, Model Training, Inference, AI Coding
  Tools, Robotics, Computer Vision, AI Safety, AI Regulation, Open Source
  AI, AI Research), keyword-classified, multi-label — a signal can match
  zero, one, or several topics.
- **Entity relationships**: seeded known facts (OpenAI → GPT-4, Anthropic
  → Claude, …) plus co-occurrence relationships derived per-source
  (`model_has_repo`, `model_has_paper` only when the org/model pair is an
  independently confirmed producer relationship, else `related_signal`).
- **Baseline-aware growth categories** (`processing/analytics/growth.py`):
  a mathematically correct momentum percentage is still misleading when
  the prior count is tiny — a swing from 1 to 52 signals is "+5100%" and
  weaker evidence of a real trend than 40→50 ("+25%"). Every momentum row
  is classified into `insufficient_history`, `early_signal`,
  `low_baseline`, `stable`, `rising`, `sustained_growth`, or `declining`,
  with `MIN_RELIABLE_BASELINE=10` set above every baseline actually
  observed in this corpus — so it only relaxes as real volume grows, never
  to flatter today's numbers. The UI always shows the category and raw
  counts next to any percentage, never the percentage alone (see the
  "AI Agents" screenshot above). Spike diagnostics
  (`/api/analytics/growth_diagnostics`) go one level deeper — source
  concentration, single-day concentration, a backfill-timing signature,
  and real sample signals — deliberately not a statistical anomaly score,
  since this corpus's history is too short for one to mean anything.
- **Entity/topic landscape** (`frontend/src/components/EntityLandscape.tsx`,
  `frontend/src/lib/forceLayout.ts`): an interactive visualization
  replacing a plain entity list, with three modes — Landscape (volume by
  node size/color), Relationship Network (documented facts vs. inferred
  co-occurrence, see screenshot above), and Source Coverage (a bipartite
  source↔entity graph from confirmed mentions, also above). Layout is a
  small dependency-free force simulation (~45 nodes, ~130 edges at this
  scale doesn't justify a graph-viz library), with a dedicated
  collision-resolution pass guaranteeing no node overlap. A table view is
  always available as a non-visual alternative.
- **Apache Airflow**, 11 DAGs (`news_ingestion`, `model_ingestion`,
  `github_ingestion`, `hackernews_ingestion`, `research_ingestion`,
  `social_ingestion`, `silver_normalization`, `entity_resolution`,
  `topic_classification`, `gold_analytics`, `data_quality_checks`),
  wired with Dataset-based scheduling so downstream DAGs trigger on real
  upstream completion rather than a fixed clock. Runs locally against
  SQLite + `SequentialExecutor` — see "Running Airflow" below.
- **FastAPI + DuckDB** serving Gold/Silver Parquet as JSON (24+ endpoints
  across filters, overview, trends, entities, signals, operations, and
  landscape — see `api/main.py`), one DuckDB connection per process with a
  fresh `cursor()` per query (a shared cursor across sequential queries
  caused a real column-mislabeling bug this build found and fixed — see
  `tests/test_api_duckdb_cursor.py`).
- **Trend Explorer trust fixes**: a 7-day rolling-average overlay computed
  only over days with real corpus coverage (never zero-filled into the
  average), and a true-zero-vs-missing-data distinction — a topic's real
  zero-mention day plots as `0`, but a day the corpus itself has no
  coverage for plots as an explicit gap, instead of Plotly silently
  drawing a straight line connecting two distant sparse points as if nothing
  happened in between (`/api/trends/daily_coverage`,
  `densifyAgainstCoverage()` in `TrendExplorer.tsx`).
- **React + TypeScript** frontend, five pages sharing one global filter
  bar: Ecosystem Overview, Trend Explorer, Entity Explorer, Signal
  Explorer, Data Operations.
- **132 pytest tests** (1 skipped): connector/parsing/schema, dedup,
  entity resolution, topic classification, relationships, metrics, growth
  classification, growth diagnostics, landscape/source-coverage API, Gold
  duplicate-exclusion, Airflow DAG integrity, API validation/health, and
  integration/idempotency tests run against real ingested data (not
  fixtures) — including regression tests for real bugs found and fixed by
  actually exercising the system: a DuckDB cursor-description staleness
  bug in the API, a signal-identity bug where re-normalizing Bronze
  reassigned random IDs to already-seen signals, an OpenAlex
  future-dated-paper bug that silently zeroed out every entity's momentum
  calculation, a `pd.to_datetime` format-inference bug that silently
  dropped ~50% of real rows from every Gold table, a secrets-redaction bug
  where a failed OpenAlex request could leak its API key into the Data
  Operations page, and a duplicate-signal inflation bug where `gold_source_distribution`
  summed to 847 instead of 841 because Gold aggregation wasn't filtering
  out non-primary duplicate rows.

## Project structure

```
ingestion/connectors/    one file per source (gdelt.py, github.py, …)
ingestion/common/        shared Connector interface, HTTP backoff, checkpoints
processing/silver/       normalize.py (raw → canonical Signal), pipeline.py
processing/deduplication/ content-hash + duplicate-group assignment
processing/entity_resolution/ seed_entities.json, resolve.py, relationships.py
processing/classification/ topics.py — the 14-topic keyword classifier
processing/gold/         build_gold.py — Silver → aggregated Gold tables
processing/analytics/    growth.py — baseline-aware growth classification
processing/quality/      checks.py — real measured data-quality metrics
orchestration/dags/      the 11 Airflow DAGs
database/schemas/        DuckDB views over Gold/Silver Parquet
api/main.py               FastAPI app, 24+ endpoints
frontend/src/pages/       the 5 pages
frontend/src/components/  EntityLandscape, GrowthBadge, GrowthDiagnostics,
                          SignalDetailPanel, and other shared components
frontend/src/lib/         forceLayout.ts (dependency-free force simulation),
                          colors.ts, format.ts
frontend/src/context/     FilterContext — the shared global filter state
tests/                    132 tests (1 skipped), several run against real
                          on-disk data
docs/                     product spec, architecture, data model, source
                          contracts, implementation plan/status
```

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
   CORS origins default to the local dev frontend ports; override with
   `CORS_ALLOW_ORIGINS` (comma-separated) for any other deployment.
5. **Run the frontend**:
   ```bash
   cd frontend && npm install && npm run dev
   ```
   In dev mode this defaults to `http://localhost:8000`. For a production
   build, `VITE_API_BASE` must be set explicitly (e.g. in `.env.production`
   or the build environment) — there's no production fallback, so a build
   with it unset fails loudly in the browser console rather than silently
   calling `localhost` from someone else's machine.

## Backfilling historical data

`scripts/run_ingestion.py` is purely incremental — every connector's
`fetch_since()` returns whatever's most recent, so without this, the
dataset's whole historical depth is just whatever a handful of
point-in-time runs happened to catch. Three of the seven sources'
APIs genuinely support date-ranged historical queries (arXiv, OpenAlex,
GDELT); the other four structurally don't (GitHub/Hugging Face only
expose "sorted by newest," Hacker News has no search endpoint at all).

```bash
python scripts/run_backfill.py
```

Fetches real month-by-month windows (12 months back by default) for
those three sources, independent of and without disturbing each
connector's live `fetch_since` checkpoint. Safe to re-run — a per-source
checkpoint in `ingestion/checkpoints/{source}_backfill.json` tracks which
months are already done, so a second run only fetches whatever's still
missing. Re-run `python -m processing.gold.build_gold` afterward to fold
the new Bronze data into Silver/Gold. See `docs/implementation_plan.md`
Phase 6 for what this actually found when run for real (arXiv/OpenAlex
succeeded in full; GDELT hit a persistent rate limit).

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
Parquet/DuckDB — see the note at the top of `docs/architecture.md` for
why Postgres ended up unused rather than central as originally planned.

## Tests

```bash
pytest
```

## What this is not

Not a tutorial dashboard with sample data, and not a claim that signal
volume/attention metrics measure adoption, revenue, or quality — see
`docs/data_model.md` for exact metric definitions and their limits. Also
not built: embedding-similarity entity matching, a manual-review UI for
low-confidence entity matches, Postgres-backed checkpoints, and a formal
query-latency benchmark — see `docs/implementation_plan.md`'s Status
section for the complete, explicit list of what was descoped and why,
rather than silently left out. Historical backfill *was* added
(`scripts/run_backfill.py`, Phase 6) for the three sources whose APIs
support it — see "Backfilling historical data" below — but GDELT's own
backfill run hasn't completed yet (persistent rate limiting, documented
in `docs/source_contracts.md`).
