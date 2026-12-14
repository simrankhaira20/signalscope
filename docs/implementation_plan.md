# SignalScope — Implementation Plan

## Status: Phases 0-7 shipped; a few originally-scoped items descoped

7 connectors ingesting live data, full entity resolution (exact/alias/fuzzy
+ confidence scoring) + topic classification + relationships, 11 Airflow
DAGs registered and validated with `airflow dags test` (real task
execution, not just DAG parsing — including one DAG run hitting a genuine
GDELT 429 rate limit and the rest of the pipeline continuing unaffected),
all 5 frontend pages wired to a shared global filter state, 102 passing
tests (including integration/idempotency tests against real ingested
data, and a hand-labeled entity-resolution eval set with measured
precision/recall — `tests/test_entity_resolution_eval.py`), and a working
Docker Compose stack (`docker compose up --build api frontend`, verified
end-to-end against real data). See the top-level
[README.md](../README.md) for how to run each piece. Phase 7 (below) is a
reliability/correctness pass on top of this — several of the test and
behavior details above reflect its fixes, not the original Phase 0-5 build.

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

## Phase 7 — reliability & correctness pass
A structured review for genuine correctness bugs across the stack, not a rewrite. Confirmed real, fixed, and tested:
- **Airflow silently reported failed ingestion as successful**: all 7 ingestion DAGs returned `Connector.run()`'s dict directly; a PythonOperator only fails on a raised exception, so a `{"status": "failed"}` return looked like success. Fixed with a `run_connector()` wrapper (`orchestration/dags/common.py`) that raises on failure. Also found `DEFAULT_ARGS["retry_delay_sec"]` wasn't a real Airflow parameter — silently discarded, so every task retried on the 5-minute framework default instead of the intended 30s.
- **Entity resolution was non-deterministic across process restarts**: candidate-phrase ordering came from Python `set` iteration (hash-seed-randomized), so the same input could resolve differently run to run. Also found real false positives in the live seed set ("beta"/"zeta"/"mega" vs. "meta", "grow" vs. "grok" — generic 4-letter words scoring exactly the candidate threshold from edit distance alone). Fixed with deterministic ordering, collect-best-before-deciding, and a length-aware threshold.
- **Relationship inference asserted ownership from mere co-occurrence**: a GitHub repo mentioning any model and any org together was recorded as `model_has_repo`, regardless of whether that org actually produced that model. Now gated on `seed_relationships.json`'s known producer facts; everything else (including all news/HN co-occurrence, which can never establish who announced what) is the neutral `related_signal`.
- **A major, previously-invisible Gold data-loss bug**: `pd.to_datetime(df["published_at"], utc=True, errors="coerce")` with no explicit `format=` silently dropped **~50% of all real rows** (every OpenAlex, Hugging Face, and Bluesky record) to NaT — pandas infers one format from the first value and coerces every differently-formatted row instead of parsing it. Fixed with `format="ISO8601"`. Rebuilt real Gold data to confirm: OpenAlex alone went from invisible to 180 rows.
- **Momentum conflated source staleness with declining attention**: anchored to one shared cross-source `max_date`, so an entity whose signals live mostly in a less-frequently-refreshed source would show a false collapse. Now anchored per-entity to that entity's own latest signal; added `gold_source_freshness` to surface per-source staleness directly.
- **Non-atomic Silver/Gold writes and a real lost-update race**: every Parquet write was a direct (non-atomic) write; the metrics-snapshot accumulation is read-modify-write, a genuine lost-update risk if two runs overlap (a real scenario here — manual re-runs alongside Airflow). Fixed with an atomic-write helper (temp file + `os.replace`) and a file lock around the one accumulating write.
- **Unvalidated API input**: `limit=-1` raised a raw 500; `limit=999999999` returned the whole table; a malformed `date_from` either 500'd (DATE-typed Gold columns) or silently returned zero results (VARCHAR `signals.published_at`) — a typo looked identical to "no data." Fixed with FastAPI `Query` bounds and explicit date validation; added `/api/health/live`, `/ready`, `/freshness`; CORS origins now configurable via env var.
- **Frontend stale-response race**: `SignalExplorer`'s free-text search fired one request per keystroke with no cancellation — an older, slower response could overwrite a newer one. Fixed with `AbortController` (matching a pattern `Overview.tsx` already used but the other pages hadn't adopted); unified all of `api.ts` on one `URLSearchParams`-based query builder; removed the silent `localhost` fallback for `VITE_API_BASE` in production builds.
- **A real secrets leak**: `OpenAlexConnector` passes its API key as a URL query param (no header-based auth option); a network-level failure embeds the full request URL — key included — in `requests`' own exception message, which flows into `data/operations/pipeline_runs.jsonl` and is served verbatim to the Data Operations page. Fixed with redaction at the shared HTTP retry helper. Also found `docker-compose.yml`'s Postgres service defaulted to a hardcoded weak password whenever `.env` didn't set one; now fails loudly instead.

Reviewed and found already correct, not changed: exact-alias-match precedence over fuzzy, candidate/confirmed match_method separation, entity-type distinctness in co-occurrence, the DuckDB per-request-cursor pattern (Phase 1).

Not fixed, flagged instead: Postgres (`docker-compose.yml`, `requirements.txt`'s `psycopg2-binary`) is genuinely unused by any running code — kept as-is rather than removed unilaterally, since that's a more consequential call than a bug fix. Per the user's explicit instruction for this pass, nothing above was committed as part of doing the work.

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
