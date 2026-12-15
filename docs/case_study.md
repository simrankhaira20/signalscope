# Case study: SignalScope

**An AI-ecosystem intelligence platform built on a real seven-source
ingestion pipeline — and a second pass, after the dashboard worked,
specifically to stop it from lying with correct math.**

Repo: this one · Full design writeup: [docs/](.) ·
Run it locally: [README.md](../README.md#running-it-locally)

![Ecosystem Overview — hero stats and "What Changed Recently" cards computed off real Gold tables](screenshots/01_ecosystem_overview.jpg)

---

## The problem

Most "aggregator dashboard" portfolio projects stop at "does it render."
Pick an API, pull some records, put a chart on a page, done. That proves
you can call `fetch()` — it doesn't prove the numbers on the page mean
what they claim to mean, and it doesn't survive someone actually clicking
around and asking "wait, is that real?"

I set out to build something that answers three questions an interviewer,
a client, or a skeptical user would actually ask:

1. **Is this live data, or a fixture?** Every chart in SignalScope reads
   off Gold-layer Parquet built from a real pipeline run against seven
   live public APIs — nothing in the frontend is hardcoded, including the
   failure states.
2. **Do the numbers mean what they say?** A percentage computed correctly
   can still be a lie if the context that would make it trustworthy is
   missing. This became the project's hardest and most interesting
   problem, and it's the subject of most of this case study.
3. **What happens when a source breaks?** Real public APIs rate-limit,
   return malformed data, and go down. SignalScope was built to isolate
   failures per-source and show them honestly instead of hiding them.

## My role

Solo — all seven source connectors, the Bronze/Silver/Gold pipeline,
entity resolution and topic classification, the 11-DAG Airflow
orchestration, the FastAPI + DuckDB serving layer, the five-page React
frontend, the growth-classification system described below, the
dependency-free force-directed graph visualization, and all 132 tests,
end to end.

## Approach

**Architecture.** Seven connectors (GDELT, Hugging Face, GitHub, Hacker
News, OpenAlex, arXiv, Bluesky) land raw JSON in Bronze, get normalized
into a canonical `Signal` schema and content-hash deduplicated in Silver
(stable `uuid5` IDs so re-running normalization never reshuffles
identity), then get entity-resolved, topic-classified, and
relationship-derived into pre-aggregated Gold tables — the only thing the
API ever serves to the frontend for a chart. Apache Airflow drives
everything from Bronze onward with Dataset-based scheduling, so
`gold_analytics` fires when both `entity_resolution` and
`topic_classification` genuinely finish, not on a fixed clock. Full
rationale for every one of these choices — including why Airflow and not
cron, and why DuckDB reading Parquet directly instead of a database
server — is in [docs/architecture.md](architecture.md).

**Entity resolution, honestly scoped.** Exact ID and alias match first,
then RapidFuzz fuzzy matching, with every match scored and a
`match_method` recorded per link. Low-confidence "candidate" matches are
*kept*, never silently deleted, but excluded from every Gold aggregate
and from relationship evidence — so a fuzzy false positive can't quietly
inflate an entity's attention count. Measured against a 25-case
hand-labeled eval set: **1.000 precision, 1.000 recall**
(`tests/test_entity_resolution_eval.py`) — a number worth stating exactly
because it's small enough to be honest about rather than round up.

**The real problem: momentum percentages that are technically correct
and substantively misleading.** Early in the project, the Ecosystem
Overview's "what changed recently" panel surfaced a real finding from the
real corpus: "AI Agents" mentions went from 1 to 52 signals,
period-over-period — a mathematically correct **+5100%**. That number is
true and it is also a bad headline: a swing from 1 to 52 is weaker
evidence of a real trend than a swing from 40 to 50 ("+25%"), because a
preceding count of 1 is noise, not a baseline. Fixing the arithmetic
wouldn't have helped — the arithmetic was already right. The fix had to
be a classification layer on top of it.

`processing/analytics/growth.py` now assigns every momentum row one of
seven categories: `insufficient_history`, `early_signal`, `low_baseline`
(preceding count under `MIN_RELIABLE_BASELINE=10` — set above the largest
preceding-period count ever actually observed in this corpus, so it only
relaxes as real volume grows, never to flatter today's numbers),
`stable`, `rising`, `sustained_growth`, and `declining`. The UI is
required to show the category and the raw counts next to any percentage —
never the percentage alone. "AI Agents" now reads **"52 vs 1 signals
(+51, +5100.0%) — the preceding count is too small (1 < 10) for this
percentage to be reliable,"** labeled `low_baseline`, right in the same
card it used to overclaim in:

![The honest version of the AI Agents spike — Low Baseline badge, raw counts, and an explicit reliability caveat next to the percentage](screenshots/08_growth_categories.jpg)

Spike diagnostics (`/api/analytics/growth_diagnostics`) go one level
further for any individual momentum number: source contribution within
the window, whether one source dominates (≥70% threshold), whether volume
concentrated on a single day (≥60%), a heuristic "backfill-timing
signature" (signals *discovered* in a tight burst but *published* across
many different real dates — a sign of a backfill run, not a real
simultaneous event), and real sample signals a user can click into. This
deliberately does **not** compute a rolling-baseline or
median-absolute-deviation anomaly score — this corpus's dense daily
history spans at most a couple of weeks, nowhere near enough comparable
windows for a statistical test to be a real signal instead of noise
dressed up as one. Reporting concrete, inspectable factors instead of a
confident-looking but unsupportable statistic was the harder and more
honest call.

**Making relationships and sources visually legible.** The product
originally surfaced entity relationships as a flat signal-matching table —
functionally correct, but it didn't show the shape of the ecosystem. I
replaced it with an interactive landscape
(`frontend/src/components/EntityLandscape.tsx`) with three modes, built
on a small dependency-free force-directed layout
(`frontend/src/lib/forceLayout.ts`) rather than pulling in a graph-viz
library for what's currently ~45 nodes and ~130 edges:

- **Landscape** — entity/topic volume by node size and type color.
- **Relationship Network** — solid edges are curated facts (OpenAI →
  GPT-4), dashed edges are inferred from co-occurring signals, deliberately
  never presented as ownership or authorship.
- **Source Coverage** — a bipartite source↔entity graph, added after
  reviewing a reference screenshot of a graph-database UI and confirming
  which entities each of the seven sources actually mentions, edge weight
  = confirmed signal count.

![Relationship Network — solid lines are documented facts, dashed lines are inferred co-occurrence](screenshots/06_relationship_network.jpg)
![Source Coverage — a bipartite graph of which sources actually mention which entities](screenshots/07_source_coverage.jpg)

The force simulation runs O(n²) repulsion + spring attraction on edges +
a centering force, then a dedicated 40-pass collision-resolution step
*after* the simulation settles, to directly separate any circles still
overlapping regardless of how the physics converged — the first version,
without that pass, piled large nodes up in the canvas corners with
unreadable overlapping labels.

## Real problems caught by testing against real data

None of these were anticipated in a design doc — all six surfaced by
actually running the pipeline and API against live data and checking the
output, not by inspection:

**1. A DuckDB cursor-description staleness bug.** A shared cursor reused
across sequential queries in `api/main.py` returned column metadata from
an earlier query, silently mislabeling result columns. Fixed by using a
fresh `cursor()` per query; regression test in
`tests/test_api_duckdb_cursor.py`.

**2. A signal-identity bug.** Re-normalizing Bronze into Silver was
reassigning random IDs to signals the pipeline had already seen,
duplicating work downstream and breaking idempotency. Fixed by deriving
`signal_id` as a stable `uuid5` over `source_id` + `source_item_id`, so
re-running normalization never reshuffles identity.

**3. An OpenAlex future-dated-paper bug.** OpenAlex's cover date for
forthcoming issues can land months in the future. Unbounded, this
silently zeroed out every entity's momentum calculation by making "now"
look like it had no recent history. Fixed by bounding queries to
`to_publication_date:<today>`.

**4. A `pd.to_datetime` format-inference bug.** Pandas' automatic date
format inference silently dropped roughly half of the real rows out of
every Gold table when the underlying date strings mixed formats across
source batches. Fixed by pinning an explicit format per source rather
than trusting inference.

**5. A secrets-redaction bug.** A failed OpenAlex request could leak its
API key into the Data Operations page's logged error message. Fixed by
redacting credential-bearing URL parameters before any error is logged or
displayed.

**6. A duplicate-signal inflation bug in Gold.** `gold_source_distribution`
summed to 847 when the real canonical count was 841 — Gold aggregation
wasn't filtering out non-primary rows from the dedup-group table before
summing, so a handful of duplicate-group members got counted twice.
Fixed with `df = df[df["is_primary"]].copy()` at the top of every Gold
aggregation function, documented in-line with the real numbers that
exposed it; regression test in
`tests/test_build_gold_excludes_duplicates.py`.

## Results

- **841 canonical signals** ingested from **7 live public APIs**, with
  duplicates genuinely collapsed (847 raw → 841 canonical), not a static
  sample
- **132 pytest tests, 1 skipped** — connectors, dedup, entity resolution
  (1.000 precision/recall on a hand-labeled eval set), topic
  classification, relationships, growth classification, growth
  diagnostics, the landscape/source-coverage API, Gold duplicate
  exclusion, 11-DAG Airflow integrity, and API validation/health —
  several run against real on-disk data, not fixtures
- **Six real bugs found and fixed by exercising the system**, each with a
  regression test, documented above rather than hidden
- **A momentum number that used to overclaim now explains its own
  limits** — every growth percentage ships with a category and the raw
  counts it was computed from, and a one-click diagnostics panel showing
  exactly what's behind a spike
- **An interactive, dependency-free relationship graph** across three
  modes (volume, documented-fact/co-occurrence network, source coverage),
  verified live for correct node/edge rendering and click-through to real
  evidence signals, not just type-checked

## What's left

A formal ingestion-volume/query-latency benchmark report was never
produced — this is a single-machine-scale pipeline by design, and the
honest answer is that it hasn't been load-tested, not that it's fast.
Embedding-similarity entity matching, a manual-review UI for
low-confidence matches, and Postgres-backed checkpoints were explicitly
descoped (DuckDB-over-Parquet already does everything the project needs).
GDELT's historical backfill run hit a persistent rate limit and hasn't
completed — see [docs/source_contracts.md](source_contracts.md). The full,
explicit list of what was built vs. descoped and why is in
[docs/implementation_plan.md](implementation_plan.md)'s Status section.

## Full technical detail

- [docs/architecture.md](architecture.md) — data flow, layer
  responsibilities, the Airflow and DuckDB decisions in full
- [docs/data_model.md](data_model.md) — exact metric definitions
  (including growth category and growth diagnostics), Gold table list,
  entity/topic landscape definition
- [docs/source_contracts.md](source_contracts.md) — every live API quirk
  found for all seven sources, with the exact failing requests
- [docs/implementation_plan.md](implementation_plan.md) — phase-by-phase
  build log and the complete descope list
- [docs/product_spec.md](product_spec.md) — audience, scope, and the
  explicit distinction between attention/visibility and adoption/quality
