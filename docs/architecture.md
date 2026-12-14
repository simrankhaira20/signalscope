# SignalScope — Architecture

> This is the original design doc, written before Phase 1. Three things
> below didn't make it into the shipped system — see
> [implementation_plan.md](implementation_plan.md)'s Status section for
> why: **Postgres** (schema exists in `database/schemas/postgres_schema.sql`
> and is still in `docker-compose.yml`, but entity resolution and Gold
> generation run entirely against DuckDB/Parquet — Postgres is never
> written to or read from by the running pipeline), **embedding-similarity
> matching** (entity resolution stops at exact/alias/fuzzy), and an
> **LLM-based resolution fallback** (never built). Everything else here
> reflects what actually runs; see the top-level [README.md](../README.md)
> for the as-built architecture in one place.

## Stack (fixed; any addition beyond this list needs a stated reason)
Python (ingestion/transforms) · Apache Airflow (orchestration) · Parquet + JSON (Bronze/Silver/Gold) · DuckDB (analytical serving) · RapidFuzz (fuzzy matching) · lightweight keyword-based NLP for topic classification · React + TypeScript frontend · Plotly · pytest · Docker Compose.

Explicitly excluded: Spark, Kafka, Kubernetes, a graph database, microservices.

## Layered data flow
```
[7 API connectors] -> Bronze (raw, immutable, replayable)
                    -> Silver (canonical, deduped, entity-resolved, classified)
                    -> Gold (pre-aggregated analytical tables)
                    -> API layer (reads Gold + a few Silver lookups)
                    -> React frontend (5 pages, 1 shared filter state)
```
Airflow DAGs drive every arrow above. Nothing in the frontend queries Bronze or does ad hoc aggregation — Gold tables are the only thing the API layer serves for charts, by design (`gold_*` is a contract, not a cache).

## Why Bronze/Silver/Gold instead of a single pipeline
- **Bronze** preserves exactly what each API returned, timestamped and partitioned by source + ingestion date, so entity-resolution or classification bugs can be fixed by replaying Silver from Bronze without re-hitting rate-limited APIs. Never overwritten.
- **Silver** is where dedup, canonicalization, and entity resolution happen once, centrally, instead of being re-derived per analytical query.
- **Gold** exists because every chart on 5 pages needs fast, consistent aggregates; computing attention-share or momentum from raw Silver rows on every page load would duplicate logic five times and drift.

## Why DuckDB (not Postgres, as originally planned)
- **DuckDB** reads Parquet (Bronze/Silver/Gold) directly and is fast for the analytical, scan-heavy queries the frontend needs (daily rollups, entity timelines) — no server process, embedded in the API layer.
- The plan below called for Postgres to hold entity master records, aliases, relationships, and operational metadata with real constraints and concurrent writes. As built, that data lives in Silver/Gold Parquet instead (`entities`, `signal_entities`, `signal_relationships` tables) — one storage layer end to end, at the cost of the write-concurrency guarantees Postgres would have given. `database/schemas/postgres_schema.sql` documents the schema this would have used.

## Why Airflow (not cron or a simple scheduler)
Seven independent, differently-rate-limited sources each need incremental checkpoints, retries with backoff, and failure isolation (GDELT's 5s throttle must never block GitHub ingestion). Airflow's DAG dependency model expresses "silver_normalization waits on all ingestion DAGs but entity_resolution can start once any one lands" directly, and gives real retry/backfill/execution-history semantics that `docs/product_spec.md`'s Data Operations page reports on verbatim — Airflow's own run metadata *is* the "real pipeline execution data" that page needs, not a separately maintained metrics table.

## Connector isolation
Every connector implements one `Connector` interface (`ingestion/common/base.py`): `fetch_since(checkpoint) -> list[RawRecord]`, `write_bronze(records)`. Rate-limit/backoff/retry logic lives once in `ingestion/common/`, not duplicated per source. A dead or misconfigured source (e.g., Bluesky without an app password, GitHub without a token) raises a typed, caught exception that marks that DAG run failed **without** raising in the DAGs for other sources — verified by the fact that GitHub's unauthenticated 60 req/hr ceiling and Bluesky's search 403 (see `source_contracts.md`) are both real, current blockers this architecture has to tolerate from day one, not hypothetical edge cases.

## Entity resolution placement
Runs as a Silver-stage DAG (`entity_resolution`) after `silver_normalization`, before `topic_classification` and `gold_analytics`. Pipeline: canonical-id exact match → alias-table match → RapidFuzz normalized fuzzy match → confidence score (embedding similarity was planned here but not built — see the note at the top of this doc). Below a confidence threshold, a signal is linked to an entity as "candidate" (stored in Silver's `signal_entities` table, queryable but with no dedicated review screen) rather than auto-merged — this is a correctness requirement from the spec (OpenAI/ChatGPT/GPT-4.1 must stay distinct), not a performance optimization.

## Frontend/API boundary
A thin API layer (FastAPI, inside `api/`) exposes Gold tables and a handful of Silver lookups (entity search, signal detail) as JSON; the React frontend holds all five pages' shared filter state and never talks to DuckDB/Postgres directly.
