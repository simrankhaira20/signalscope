# SignalScope — Canonical Data Model

## Silver: `signals` (the canonical Signal schema)
| field | type | notes |
|---|---|---|
| signal_id | uuid (PK) | generated at Silver normalization time |
| source_id | text | one of: `gdelt`, `huggingface`, `github`, `hackernews`, `openalex`, `arxiv`, `bluesky` |
| source_item_id | text | the source's own id (GDELT url hash, HF model id, GitHub repo id, HN item id, OpenAlex/arXiv id, Bluesky post uri) |
| signal_type | text | `news`, `model`, `repo`, `discussion`, `paper`, `social_post` |
| title | text | |
| description | text | abstract/body/summary, source-dependent |
| url | text | canonical source URL — always preserved, never dropped |
| author | text | nullable; publisher/org/username depending on source |
| published_at | timestamptz | normalized to UTC; nullable for sources with ambiguous timestamps (handled explicitly, not defaulted to ingestion time) |
| discovered_at | timestamptz | when SignalScope's Bronze ingestion first saw it |
| language | text | nullable |
| raw_payload_reference | text | path to the exact Bronze JSON/Parquet record (provenance pointer, not a copy) |
| content_hash | text | normalized-text hash, used by dedup, not identity |

Source-specific fields that don't fit the canonical shape (GitHub stars/forks, HF downloads/likes, HN points/descendants, OpenAlex citations) live in `signal_metrics_snapshots`, not bolted onto `signals` — metrics change over time and need their own timestamped rows; the Signal row itself describes the *record*, not its current popularity.

## Silver: supporting tables
- **entities** `(entity_id, entity_type, canonical_name, description, first_seen_at, metadata jsonb)` — `entity_type` ∈ `organization | model | product | technology | research_topic | person`. OpenAI (organization), ChatGPT (product), GPT-4.1 (model) are three rows, linked via `signal_relationships`, never merged.
- **entity_aliases** `(alias_id, entity_id, alias_text, alias_source, confidence)` — every name variant that resolves to an entity, with where it came from (manual seed, GitHub org login, HF author string, fuzzy-match promotion).
- **signal_entities** `(signal_id, entity_id, confidence, match_method)` — `match_method` ∈ `exact_id | alias | fuzzy | embedding | manual`. This table is the audit trail for every resolution decision; a low-confidence row is kept (not deleted) so recall/precision can be measured against it later.
- **topics** `(topic_id, name)` — fixed, controlled taxonomy: LLMs, AI Agents, Multimodal AI, Generative AI, AI Infrastructure, Model Training, Inference, AI Coding Tools, Robotics, Computer Vision, AI Safety, AI Regulation, Open Source AI, AI Research.
- **signal_topics** `(signal_id, topic_id, confidence)` — multi-label.
- **signal_relationships** `(relationship_id, from_entity_id, to_entity_id, relationship_type, evidence_signal_id, confidence)` — `relationship_type` ∈ `org_produces_product | org_produces_model | model_has_repo | model_has_paper | related_signal`. `model_has_repo`/`model_has_paper` are only derived when the specific org/model pair co-occurring is independently confirmed as a producer relationship (not just any org + any model in the same GitHub/arXiv/OpenAlex signal); every other co-occurrence — including news/HN signals, where co-occurrence can't establish who announced what — is the neutral `related_signal`. `evidence_signal_id` means every relationship traces back to the signal that justified it.
- **signal_metrics_snapshots** `(snapshot_id, signal_id, captured_at, metric_name, metric_value)` — time-series of source-native popularity metrics (stars, downloads, points, citations), one row per observation, so momentum can be computed as a real delta instead of recomputed from a single current value.

## Gold tables (every chart reads one of these — no per-chart ad hoc queries)
Entity comparison (Trend Explorer's compare view) and an entity's own
attention timeline (Entity Explorer) are served by filtering
`gold_entity_attention` at query time (`/api/entities/compare`,
`/api/entities/{id}`) — there is no separate `gold_entity_comparison` or
`gold_entity_timeline` table; an earlier version of this doc described
tables that were never actually built.

| table | grain | purpose |
|---|---|---|
| gold_signal_daily | day × source × signal_type | volume over time, per source/type |
| gold_topic_trends | day × topic | topic volume |
| gold_entity_attention | day × entity | signal count mentioning entity |
| gold_entity_momentum | entity | current vs. preceding period, anchored to each entity's own latest signal (not a shared cross-source date — see below), plus a backend-computed growth_category (see below) |
| gold_topic_momentum | topic | same computation as gold_entity_momentum, at topic grain |
| gold_source_distribution | source | share of total signal volume |
| gold_source_freshness | source | latest published_date and days_stale per source, for distinguishing "this entity's attention declined" from "this source hasn't been re-ingested recently" |
| gold_cross_source_signals | signal cluster | signals about the same entity/event across ≥2 sources |
| gold_research_activity | day × topic | OpenAlex/arXiv paper volume, citation deltas |
| gold_developer_activity | day × repo | GitHub star/fork/release deltas |

## Metric definitions (precise, to prevent overclaiming)
- **Signal volume**: count of Silver `signals` rows matching a filter, by day. Raw attention count, not deduplicated engagement.
- **Attention share**: an entity's or topic's signal volume ÷ total signal volume in the same window. A relative measure — a drop can mean "this entity got less attention" or "overall volume in this window grew elsewhere"; both are reported, never conflated.
- **Momentum**: `(current_period_volume - preceding_period_volume) / preceding_period_volume`, same-length adjacent periods, anchored to *that entity's own* latest signal date — not one shared cross-source date. Sources update on very different cadences (some structurally can't be backfilled, so one going stale doesn't mean another has), so anchoring every entity to the same global "latest date" would read "this source hasn't been re-ingested recently" as "attention for this entity collapsed." If `preceding_period_volume == 0`: momentum is reported as "new / insufficient history," never as `+∞%` or `0%`. If total history available is shorter than one full comparison period: reported as "insufficient history," not computed.
- **Growth category** (`processing/analytics/growth.py`): a mathematically-correct momentum percentage is still misleading when the preceding count is tiny — a swing from 1 to 52 signals is "+5100%" and far weaker evidence of a real trend than a swing from 40 to 50 ("+25%"). Every momentum row (entity or topic) is additionally classified into one of: `insufficient_history` (no comparable prior window), `early_signal` (first time this entity/topic appears in the corpus), `low_baseline` (preceding count below `MIN_RELIABLE_BASELINE=10` — the percentage is real but not trustworthy), `stable` (absolute change below `MIN_MEANINGFUL_ABSOLUTE_CHANGE=5`), `rising` (meaningful increase against a reliable baseline), `sustained_growth` (the increase already held across the prior comparison window too), `declining` (meaningful decrease against a reliable baseline). Both thresholds were set by inspecting this project's actual data (the largest preceding-period count ever observed for a "measured" entity was 4) and deliberately set above that, so they only relax as real data volume grows — never to validate today's numbers. The UI must always show the category and the absolute counts alongside any percentage, never the percentage alone.
- **Growth diagnostics** (`/api/analytics/growth_diagnostics`): supporting evidence for a momentum number — source contribution within the current window, whether one source dominates, whether volume concentrated on a single day, a heuristic "backfill signature" (signals discovered in a tight burst but published across many different dates), and real sample signals. Deliberately does NOT compute a rolling baseline or median-absolute-deviation anomaly score — this corpus's dense daily history spans at most a couple of weeks, nowhere near enough comparable windows for that to be a reliable statistic rather than noise dressed up as one.
- **Source diversity**: count of distinct `source_id` values contributing signals to an entity/topic in a window — a proxy for how broadly something is being discussed, not a quality signal.
- **Entity/topic landscape and relationship network** (`/api/landscape/*`, `frontend/src/components/EntityLandscape.tsx`): an interactive visualization replacing a plain entity list — node size is confirmed signal volume, node color is type, layout is a small dependency-free force simulation (`frontend/src/lib/forceLayout.ts`; the whole graph tops out at ~45 nodes / ~130 edges, too small to justify a graph-viz library). Three modes: Landscape (entity + topic volume, no edges), Relationship Network (`signal_relationships`, entity-entity only — solid lines are curated facts, dashed lines are inferred co-occurrence, never presented as ownership or authorship), and Source Coverage (`/api/landscape/source_entity_edges` — a bipartite source↔entity graph from confirmed `signal_entities` links, edge weight = signal count). A table view is always available as a non-visual alternative.
- **Developer activity**: GitHub star/fork/release *deltas* over a window (from `signal_metrics_snapshots`), not point-in-time totals — totals conflate "active now" with "accumulated over years."
- **Research velocity**: count of new OpenAlex/arXiv papers per topic/entity per window, plus citation-count deltas where available.
- **Discussion engagement**: Hacker News points + comment-count deltas, Bluesky reply/repost/like deltas where available — explicitly discussion volume, not sentiment.
- **Cross-source emergence**: an entity/topic crossing a configured attention threshold in a source family it had near-zero presence in during the preceding window — surfaced via `gold_cross_source_signals`, flagged as "emerging," never as "about to succeed."

None of the above are claimed anywhere in the product as adoption, revenue, quality, or market-success indicators — that's a UI copy requirement as much as a metric-definition one, enforced by labeling every chart with its literal definition.
