# SignalScope

> From scattered signals to ecosystem intelligence.

A multi-source intelligence platform that collects fragmented AI-ecosystem
information (news, model releases, repos, discussions, research, social
posts), normalizes it into one canonical data model, resolves entities
across sources, and surfaces attention/momentum analytics. Every number
in the product comes from a real pipeline run against live public APIs —
nothing in `data/` or the frontend is a hardcoded sample.

See [docs/product_spec.md](docs/product_spec.md), [docs/architecture.md](docs/architecture.md),
[docs/data_model.md](docs/data_model.md), [docs/source_contracts.md](docs/source_contracts.md),
and [docs/implementation_plan.md](docs/implementation_plan.md) for the full Phase 0 writeup.

## Status: Phase 1 (working vertical slice)

Four of six source connectors are live: **GDELT** (news), **Hugging Face**
(models), **GitHub** (repos), **Hacker News** (discussions). OpenAlex/arXiv
(research) and Bluesky (social) are implemented in Phase 2 — see
`docs/source_contracts.md` for the real, verified blocker on Bluesky's
search endpoint.

## Running the Phase 1 slice

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in GITHUB_TOKEN at minimum — see comments in the file
```

1. **Ingest** (hits live APIs, writes Bronze JSON):
   ```bash
   python scripts/run_ingestion.py
   ```
2. **Build Silver + Gold** (normalize, dedupe, resolve entities, aggregate):
   ```bash
   python -m processing.gold.build_gold
   ```
3. **Serve the API**:
   ```bash
   uvicorn api.main:app --reload
   ```
4. **Run the frontend**:
   ```bash
   cd frontend && npm install && npm run dev
   ```

## Tests

```bash
pytest
```

## Why GITHUB_TOKEN matters

GitHub's unauthenticated REST API is capped at 60 requests/hour (verified
live in Phase 0 — see `docs/source_contracts.md`). Without a token the
GitHub connector will work for occasional manual runs but not for any
real ingestion cadence.

## What this is not

Not a tutorial dashboard with sample data, and not a claim that signal
volume/attention metrics measure adoption, revenue, or quality — see
`docs/data_model.md` for exact metric definitions and their limits.
