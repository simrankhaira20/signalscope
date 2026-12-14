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
| gold_entity_momentum | entity | current vs. preceding period, anchored to each entity's own latest signal (not a shared cross-source date — see below) |
| gold_source_distribution | source | share of total signal volume |
| gold_source_freshness | source | latest published_date and days_stale per source, for distinguishing "this entity's attention declined" from "this source hasn't been re-ingested recently" |
| gold_cross_source_signals | signal cluster | signals about the same entity/event across ≥2 sources |
| gold_research_activity | day × topic | OpenAlex/arXiv paper volume, citation deltas |
| gold_developer_activity | day × repo | GitHub star/fork/release deltas |

## Metric definitions (precise, to prevent overclaiming)
- **Signal volume**: count of Silver `signals` rows matching a filter, by day. Raw attention count, not deduplicated engagement.
- **Attention share**: an entity's or topic's signal volume ÷ total signal volume in the same window. A relative measure — a drop can mean "this entity got less attention" or "overall volume in this window grew elsewhere"; both are reported, never conflated.
- **Momentum**: `(current_period_volume - preceding_period_volume) / preceding_period_volume`, same-length adjacent periods, anchored to *that entity's own* latest signal date — not one shared cross-source date. Sources update on very different cadences (some structurally can't be backfilled, so one going stale doesn't mean another has), so anchoring every entity to the same global "latest date" would read "this source hasn't been re-ingested recently" as "attention for this entity collapsed." If `preceding_period_volume == 0`: momentum is reported as "new / insufficient history," never as `+∞%` or `0%`. If total history available is shorter than one full comparison period: reported as "insufficient history," not computed.
- **Source diversity**: count of distinct `source_id` values contributing signals to an entity/topic in a window — a proxy for how broadly something is being discussed, not a quality signal.
- **Developer activity**: GitHub star/fork/release *deltas* over a window (from `signal_metrics_snapshots`), not point-in-time totals — totals conflate "active now" with "accumulated over years."
- **Research velocity**: count of new OpenAlex/arXiv papers per topic/entity per window, plus citation-count deltas where available.
- **Discussion engagement**: Hacker News points + comment-count deltas, Bluesky reply/repost/like deltas where available — explicitly discussion volume, not sentiment.
- **Cross-source emergence**: an entity/topic crossing a configured attention threshold in a source family it had near-zero presence in during the preceding window — surfaced via `gold_cross_source_signals`, flagged as "emerging," never as "about to succeed."

None of the above are claimed anywhere in the product as adoption, revenue, quality, or market-success indicators — that's a UI copy requirement as much as a metric-definition one, enforced by labeling every chart with its literal definition.
