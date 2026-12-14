# SignalScope — Implementation Plan

## Status: Phases 0-5 shipped; a few originally-scoped items descoped

7 connectors ingesting live data, full entity resolution (exact/alias/fuzzy
+ confidence scoring) + topic classification + relationships, 11 Airflow
DAGs registered and validated with `airflow dags test` (real task
execution, not just DAG parsing — including one DAG run hitting a genuine
GDELT 429 rate limit and the rest of the pipeline continuing unaffected),
all 5 frontend pages wired to a shared global filter state, 53 passing
tests (including integration/idempotency tests against real ingested
data, and a hand-labeled entity-resolution eval set with measured
precision/recall — `tests/test_entity_resolution_eval.py`), and a working
Docker Compose stack (`docker compose up --build api frontend`, verified
end-to-end against real data). See the top-level
[README.md](../README.md) for how to run each piece.

Explicitly **not** built, rather than silently skipped — each phase
section below says so inline:
- Embedding-similarity entity matching (only exact/alias/fuzzy; see Phase 2).
- A manual-review UI for "candidate" (pending) entity matches — the data
  exists (`match_method == "candidate"`) but there's no dedicated review
  screen, only API/data access to it.
- Postgres-backed checkpoints — checkpoints remain the Phase 1 file-based
  JSON approach (see Phase 6 for the one thing that *was* added here:
  real historical backfill, which turned out not to need Postgres).
- A formal query-latency/throughput benchmark report.

## Phase 6 — added post-launch: real historical backfill
Investigating a real user-visible anomaly (the Trend Explorer's chart
skewed almost entirely into the last few days) found the actual cause:
`fetch_since()` on every connector only ever returns "whatever's live
right now," and Bronze only ever had two real ingestion runs on two
real calendar days — there was never continuous or historical ingestion,
so the dataset had almost no real temporal depth to show. Three of the
seven sources' APIs genuinely support date-ranged historical queries
(arXiv, OpenAlex, GDELT); the other four structurally don't (GitHub/HF
only expose "sorted by newest," Hacker News has no search endpoint at
all) and so have nothing to backfill. Added `fetch_range(start, end)` to
those three connectors and `scripts/run_backfill.py`, which fetches real
month-by-month windows, independent of and non-interfering with the live
`fetch_since` checkpoint, checkpointed per-source so it's safe to re-run.
Run for real against the live APIs: **arXiv and OpenAlex backfill
succeeded in full** (12 months each, 180 real historical records each).
**GDELT's did not** — every one of 10 consecutive historical windows
returned a persistent HTTP 429 that outlasted the existing 4-retry
backoff, evidently a cumulative-volume throttle beyond the documented
per-request 5s spacing (this session had already made a lot of GDELT
requests that day). Documented as a real, verified API quirk in
`source_contracts.md` rather than silently retried into a working state
— `scripts/run_backfill.py` is safe to re-run later to pick up GDELT's
remaining 12 months once that throttle clears.

## Phase 0 — done
Repo scaffolded at `~/signalscope` as its own git repo. Six API contracts verified live (not from docs alone) — see `source_contracts.md`. Two real blockers surfaced: GitHub's 60 req/hr unauthenticated ceiling (needs `GITHUB_TOKEN`), Bluesky's `searchPosts` returning 403 from this network while `getProfile`/`getAuthorFeed` work (Bluesky deferred to Phase 2 per the original plan anyway, so not blocking).

## Phase 1 — done (working vertical slice)
1. `ingestion/common/base.py` — `Connector` protocol, checkpoint file helpers (`ingestion/checkpoints/`), shared HTTP/backoff utility.
2. Four connectors: `gdelt.py` (5s throttle), `huggingface.py`, `github.py` (token-aware), `hackernews.py`. Each writes raw JSON to `data/bronze/{source}/{date}/*.json` and returns typed records.
3. `processing/silver/normalize.py` — maps each source's raw shape to the canonical `signals` row; `processing/deduplication/` — content-hash + near-duplicate check.
4. `processing/entity_resolution/` — seed a small manual alias table (OpenAI, Hugging Face, Meta, Google DeepMind, Anthropic + their flagship models) and run exact/alias/fuzzy matching (RapidFuzz) against it; embedding similarity deferred to Phase 2 unless trivially available.
5. `processing/gold/` — generate `gold_signal_daily`, `gold_source_distribution`, `gold_entity_attention` from whatever real volume Phase 1 ingestion produces.
6. `database/schemas/` — DuckDB view definitions over Gold Parquet; Postgres schema for `entities`/`entity_aliases`/`signal_entities`.
7. Minimal FastAPI (`api/`) serving Gold tables as JSON.
8. Minimal React+TS frontend — one page (Ecosystem Overview slice: totals, source distribution, recent signals) rendering the real numbers from step 7. Not all 5 pages yet — that's Phase 4.
9. Acceptance check: run the four connectors for real, show non-zero Bronze→Silver→Gold row counts and a screenshot of the running frontend showing those real numbers. No step in this phase ships with fixture/hardcoded data.

## Phase 2 — done, with scope cut on embedding similarity + review UI
Added OpenAlex + arXiv connectors (both verified working, no auth). Added Bluesky connector against `getAuthorFeed` for a curated account list — `searchPosts` stays documented as blocked (403, unauthenticated) rather than built against a guessed auth flow. Expanded entity resolution with confidence-scored exact/alias/fuzzy matching (RapidFuzz) and a `candidate` status for low-confidence matches; **embedding similarity and a manual-review UI for candidates were not built** — candidates are stored and excluded from Gold/relationship evidence, but reviewing them today means querying the data directly, not using a screen built for it. Full 14-topic taxonomy classifier shipped. All entity-relationship types from the data model shipped (seeded facts + derived co-occurrence). `signal_metrics_snapshots` accumulates across runs; momentum reports `insufficient_history` honestly where the window is still too short rather than fabricating a delta.

## Phase 3 — done, with scope cut on Postgres checkpoints + formal backfill
Converted the Phase 1 scripts into real Airflow DAGs per the 11 named in the task (`news_ingestion` … `data_quality_checks`), registered with zero import errors and run via `airflow dags test` (real task execution). Dataset-based scheduling expresses the real cross-DAG dependencies. Failure isolation was verified by an actual event, not a staged one: a live run hit GDELT's 429 rate limit mid-session, and the other 6 source DAGs plus the downstream Silver/Gold/quality DAGs all completed successfully regardless — logged in `data/operations/pipeline_runs.jsonl`. **Checkpoints remain file-based JSON (not Postgres-backed), and backfill wasn't separately exercised beyond Airflow's own `catchup`/`dags backfill` mechanics.**

## Phase 4 — done
All five frontend pages built: Ecosystem Overview, Trend Explorer, Entity Explorer, Signal Explorer, Data Operations — sharing one global filter bar (source/type/date) via React context, with the Overview and Signal Explorer feeds genuinely re-querying on filter change (not just displaying the control). Loading/empty/error states on every page. Editorial-tech visual pass carried over from Phase 1's design system.

## Phase 5 — done, with scope cut on formal latency benchmarking
53 pytest tests: connector/parsing/schema, dedup, entity resolution, topic classification, relationships, metrics, Airflow DAG integrity (`airflow.models.DagBag` import-error + structure checks), and integration/idempotency tests run against real ingested Bronze/Silver data rather than fixtures — including regression tests for two real bugs this phase found (a DuckDB cursor-description staleness bug in `api/main.py`, and a signal-identity bug where re-normalizing Bronze reassigned random UUIDs to already-seen signals, both caught by actually exercising the system rather than by inspection). A hand-labeled entity-resolution eval set with measured precision/recall lives in `tests/test_entity_resolution_eval.py`. Data-quality checks measure real freshness/null-rate/match-method-distribution figures, logged to `data/quality/`. Docker Compose (`api` + `frontend`) was built and run end-to-end against real data, not just written. **A formal ingestion-volume/query-latency benchmark report was not produced.** README rewritten to match actual (not aspirational) status.
