# SignalScope — screen recording script

**Target length:** ~2:50–3:00 · **Pacing:** ~30s per page, 5 pages, plus
a ~20s close · **Recording:** the running app at `frontend` (React dev
server) against a real local pipeline run — not a staged demo

Each narration block is ~70–80 words, timed for ~30s at a normal,
unhurried pace (~145 wpm). Leave a beat of silence at the start of each
page for the visual to land before you speak.

---

## 0:00–0:30 — Ecosystem Overview

**On screen:** Load the home page. Hold on the three hero stat cards
(Total Signals, Source Families, Tracked Entities) for a beat, then
scroll to "What Changed Recently" and pause on the "AI Agents" card.

**Narration:**

> "This is SignalScope — it watches the public AI ecosystem across seven
> live sources into one connected picture. React and TypeScript up top,
> FastAPI and DuckDB underneath, off a Bronze-Silver-Gold Parquet
> pipeline — nothing here is hardcoded. 841 canonical signals right now.
> This card is the interesting part: 'AI Agents' went 1 to 52 — a correct
> plus-5100%. Instead of that headline, it says 'low baseline' and
> explains why."

---

## 0:30–1:00 — Trend Explorer

**On screen:** Click into Trend Explorer. Select a topic like "LLMs" to
show its volume chart, toggle the 7-day rolling-average overlay on, then
point out a gap in the line where the corpus itself has no coverage.

**Narration:**

> "Every momentum number here is classified, not just computed —
> insufficient history, low baseline, rising, sustained growth, or
> declining — using thresholds set from this project's real data, not
> picked to look good. This chart fixes a subtler bug too: Plotly used to
> draw a straight line across days with no real coverage, reading as zero
> activity. Now a true zero and a missing day are visually distinct, and
> this dotted line is a real 7-day average."

---

## 1:00–1:30 — Entity Explorer

**On screen:** Search an entity to show its profile briefly, then switch
to the Landscape toggle and cycle through Landscape, Relationship
Network, and Source Coverage modes. Click a node or edge to show the
info card and real evidence signal.

**Narration:**

> "Entity resolution runs exact and alias matching, then fuzzy matching
> with RapidFuzz, every match confidence-scored — measured at 1.000
> precision and recall on a hand-labeled eval set. This landscape
> replaced a flat relationship table: solid edges are curated facts,
> dashed edges are inferred co-occurrence, and this third mode is a
> bipartite graph of which sources mention which entities. The layout is
> a small force simulation I wrote myself."

---

## 1:30–2:00 — Signal Explorer

**On screen:** Show the signal feed, apply a source or topic filter, and
open one signal's detail panel to show its extracted entities and link
back to the original source.

**Narration:**

> "This is the evidence layer under every chart — every aggregate number
> traces back to real, clickable records here, not a black box. Signals
> are deduplicated by content hash into a stable identity, so a story
> covered by two sources collapses into one record instead of being
> double-counted, while still showing every source. Filters here are
> shared globally, so changing one changes every other page too."

---

## 2:00–2:30 — Data Operations

**On screen:** Show the connector status table, scroll to the row where
one source shows a real failure, and point out the success/failure count
at the top.

**Narration:**

> "Nothing on this page is simulated — it's read straight from the
> pipeline's run logs. Eleven Apache Airflow DAGs orchestrate ingestion
> through Gold, with dataset-based scheduling, so downstream DAGs trigger
> on real completion, not a fixed clock. Each connector is isolated, so
> one failing never blocks the rest — this failed row is a real GDELT
> rate limit, captured and left in, because a real failure handled
> gracefully beats a fake all-green dashboard."

---

## 2:30–2:50 — Close

**On screen:** Return to the Ecosystem Overview, or hold on the Data
Operations page.

**Narration:**

> "Built solo, end to end — ingestion, entity resolution, the Airflow
> pipeline, the API, and this frontend — with 132 tests, several run
> against real ingested data rather than fixtures. The full write-up,
> including every real bug this caught along the way, is linked in the
> project's README."

---

## Notes for recording

- Every number in this script — 841 signals, the 1-to-52 AI Agents
  swing, 1.000 precision/recall, seven sources, eleven DAGs, 132 tests —
  is a real, measured value from this repo as of this writing, not
  rounded up or invented for effect. If a later pipeline run changes any
  of them, update the script to match rather than leave it stale (see
  `docs/case_study.md` for where each number comes from).
- Keep mouse movement slow and deliberate, and pause on a card or chart
  for a beat before speaking over it — rapid clicking under a voiceover
  reads as rushed.
- The Entity Explorer landscape needs a second or two to finish its force
  layout after switching modes — let it settle before narrating over it,
  or the nodes will still be visibly moving.
- Record at a desktop width (1400px+) so the five-page nav bar and the
  landscape's SVG canvas aren't cramped.
