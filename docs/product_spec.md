# SignalScope — Product Spec

**Tagline:** From scattered signals to ecosystem intelligence.

## What it is
A multi-source intelligence platform that collects fragmented AI-ecosystem information — model releases, tech news, company announcements, research papers, GitHub activity, Hacker News discussions, public social posts — normalizes it into one data model, resolves entities across sources, and surfaces analytical insight into attention, momentum, and emergence. Not a tutorial project; every number shown comes from a real pipeline run, never a hardcoded sample.

## Audience
Developers, researchers, founders, investors, and AI-ecosystem enthusiasts who want a "Google Analytics for the AI ecosystem" view instead of manually tracking six different feeds.

## What it measures (and what it explicitly does not)
All metrics measure **attention / visibility / activity** across public sources. None of them measure adoption, revenue, product quality, or market success — that distinction is stated on every relevant chart, not just in docs. See `data_model.md` for exact metric definitions.

## Data sources (6 families)
GDELT (news), Hugging Face Hub (models), GitHub (repos), Hacker News (discussions), OpenAlex + arXiv (research), Bluesky (social). Contracts verified in `source_contracts.md`. No X/Reddit dependency, no indiscriminate scraping, source URLs and attribution preserved everywhere, credentials via env vars only.

## Five pages (Phase 4)
1. **Ecosystem Overview** — totals, trending topics, most-discussed models/companies, source distribution, attention trends, emerging entities, recent signals.
2. **Trend Explorer** — topics, entity/source comparison, momentum, emerging-tech discovery.
3. **Entity Explorer** — search an entity → profile, aliases/relationships, related signals across sources, historical volume/attention/momentum, unified timeline.
4. **Signal Explorer** — searchable feed of underlying records, source/topic/entity/date/type filters, duplicate grouping, provenance inspection.
5. **Data Operations** — real pipeline execution data only: ingestion status, last run, records/run, history, failures, retries, latency, freshness, data-quality results, entity-resolution metrics. Never hardcoded.

All five pages share one global filter state (date range, source family, entity type, topic, geography where available, signal type), with active-filter indicators, clear/reset, and explicit loading/empty/error states.

## Visual identity
Premium editorial-tech aesthetic: dark navy/charcoal background, off-white type, restrained accent color, strong type hierarchy, high-quality charts (Plotly/ECharts) — not a generic admin dashboard template.

## Non-goals (explicitly out of scope, per task constraints)
Spark, Kafka, Kubernetes, a graph database, microservices, adoption/revenue/quality claims, auto-merging entities on weak similarity, fabricated or simulated data presented as real.

## Status
Phase 0 (this doc + architecture/data model/source contracts/implementation plan) complete. See `implementation_plan.md` for what's next.
