# SignalScope — Implementation Plan

## Phase 0 — done (this round)
Repo scaffolded at `~/signalscope` as its own git repo. Six API contracts verified live (not from docs alone) — see `source_contracts.md`. Two real blockers surfaced: GitHub's 60 req/hr unauthenticated ceiling (needs `GITHUB_TOKEN`), Bluesky's `searchPosts` returning 403 from this network while `getProfile`/`getAuthorFeed` work (Bluesky deferred to Phase 2 per the original plan anyway, so not blocking).

## Phase 1 — working vertical slice (next, real data required)
1. `ingestion/common/base.py` — `Connector` protocol, checkpoint file helpers (`ingestion/checkpoints/`), shared HTTP/backoff utility.
2. Four connectors: `gdelt.py` (5s throttle), `huggingface.py`, `github.py` (token-aware), `hackernews.py`. Each writes raw JSON to `data/bronze/{source}/{date}/*.json` and returns typed records.
3. `processing/silver/normalize.py` — maps each source's raw shape to the canonical `signals` row; `processing/deduplication/` — content-hash + near-duplicate check.
4. `processing/entity_resolution/` — seed a small manual alias table (OpenAI, Hugging Face, Meta, Google DeepMind, Anthropic + their flagship models) and run exact/alias/fuzzy matching (RapidFuzz) against it; embedding similarity deferred to Phase 2 unless trivially available.
5. `processing/gold/` — generate `gold_signal_daily`, `gold_source_distribution`, `gold_entity_attention` from whatever real volume Phase 1 ingestion produces.
6. `database/schemas/` — DuckDB view definitions over Gold Parquet; Postgres schema for `entities`/`entity_aliases`/`signal_entities`.
7. Minimal FastAPI (`api/`) serving Gold tables as JSON.
8. Minimal React+TS frontend — one page (Ecosystem Overview slice: totals, source distribution, recent signals) rendering the real numbers from step 7. Not all 5 pages yet — that's Phase 4.
9. Acceptance check: run the four connectors for real, show non-zero Bronze→Silver→Gold row counts and a screenshot of the running frontend showing those real numbers. No step in this phase ships with fixture/hardcoded data.

## Phase 2
Add OpenAlex + arXiv connectors (both verified working, no auth). Add Bluesky connector against `getAuthorFeed` for a curated account list, with `searchPosts` behind an authenticated-session code path to test once app-password creds are available — documented as untested until then, never silently faked. Expand entity resolution with embedding similarity + confidence scoring UI (manual-review queue). Full topic taxonomy classifier. All entity-relationship types from the data model. `signal_metrics_snapshots` time series running long enough to compute real momentum.

## Phase 3
Convert the Phase 1 scripts into real Airflow DAGs per the 11 named in the task (`news_ingestion` … `data_quality_checks`), with Postgres-backed checkpoints, exponential backoff, retries, backfill support, and failure isolation verified by an actual test (kill one connector, confirm the others' DAGs still succeed).

## Phase 4
All five frontend pages, shared global filter state, cross-filtering, loading/empty/error states, editorial-tech visual pass.

## Phase 5
Full pytest suite (connector/parsing/schema/dedup/entity-resolution/metric/incremental/idempotency/backfill/integration/DAG-validation tests), a small hand-labeled entity-matching eval set with measured (not estimated) precision/recall, measured ingestion volume/duration/query latency/freshness/data-quality failure rates, Docker Compose, polished README with real screenshots.

## Immediate next action
Begin Phase 1, step 1-2: shared connector interface + the four Phase-1 connectors, run them for real against live APIs, confirm non-zero Bronze output before writing any Silver/Gold/frontend code.
