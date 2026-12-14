# Source API Contracts (verified 2026-12-09)

Each entry reflects a live request made during Phase 0, not documentation alone. Re-verify if connectors start failing — these APIs are unversioned or loosely versioned and do drift.

## 1. GDELT DOC 2.0 API
- Endpoint: `https://api.gdeltproject.org/api/v2/doc/doc`
- Auth: **none**.
- Verified: `GET ?query=...&mode=artlist&maxrecords=N&format=json` returns a 200 but with a **plain-text throttle notice**, not JSON, when requests arrive faster than ~1 every 5 seconds: *"Please limit requests to one every 5 seconds..."*. This is not an HTTP error — it's a 200 with text/plain-ish body, so the connector must detect this string and treat it as a retryable rate-limit, not parse it as JSON.
- Required behavior: client-side throttle to ≥5s between requests; no documented hard daily cap, but GDELT asks high-volume users to switch to the ngrams dataset instead (out of scope here).
- Fields available in `artlist` JSON mode (per GDELT docs, consistent with prior runs): `url`, `url_mobile`, `title`, `seendate`, `socialimage`, `domain`, `language`, `sourcecountry`.
- Env vars: none required.
- **Verified 2026-12-14 (historical backfill, `scripts/run_backfill.py`)**: `startdatetime`/`enddatetime` (format `YYYYMMDDHHMMSS`) do scope `artlist` to a real historical window — `fetch_range()` uses this. But after this session's cumulative request volume for the day, every one of 10 consecutive backfill windows (spanning Dec 2025 – Sep 2026, different months, same 3 queries, same ≥5s inter-request throttle as `fetch_since`) returned persistent HTTP 429 that `http_get_with_backoff`'s 4-retry exponential backoff (~2 minutes) never cleared. This means the documented "no hard daily cap" is incomplete — there is some cumulative-volume-based throttle beyond the per-request 5s spacing, and it outlasts a multi-minute backoff window once triggered. GDELT backfill was left incomplete rather than burning more time retrying a block that wasn't clearing; `scripts/run_backfill.py` is safe to re-run later (arXiv/OpenAlex are fully checkpointed as done, so a re-run only retries GDELT's 12 months) once this throttle has had time to reset.

## 2. Hugging Face Hub API
- Endpoint: `https://huggingface.co/api/models`
- Auth: **none required** for public model listing/search; a token (`HF_TOKEN`) raises rate limits and is needed for gated/private models.
- Verified: `GET ?limit=N&sort=downloads&direction=-1` returns 200 JSON immediately — array of model objects with `id`, `_id`, `likes`, `downloads`, `private`, `tags` (library/task/dataset/arxiv/license tags are flattened into this one array — need prefix parsing, e.g. `arxiv:...`, `license:...`, `dataset:...`), `pipeline_tag`, timestamps via a separate `/api/models/{id}` detail call (`createdAt`, `lastModified`).
- Env vars: `HF_TOKEN` (optional).

## 3. GitHub REST API
- Endpoint: `https://api.github.com/repos/{owner}/{repo}` and `/search/repositories`
- Auth: optional but **strongly recommended** — verified unauthenticated rate limit via response headers: `x-ratelimit-limit: 60`, i.e. 60 requests/hour unauthenticated vs. 5,000/hour with a PAT. For any real ingestion volume this is a hard blocker without a token.
- Verified: returns 200 JSON with full repo object (`full_name`, `description`, `owner`, `topics` — requires `Accept: application/vnd.github+json` for topics to populate reliably, `stargazers_count`, `forks_count`, `open_issues_count`, `created_at`, `updated_at`, `language`).
- Env vars: `GITHUB_TOKEN` (required in practice for incremental ingestion at any real cadence).

## 4. Hacker News Firebase API
- Endpoint: `https://hacker-news.firebaseio.com/v0/item/{id}.json`, `/v0/newstories.json`, `/v0/topstories.json`
- Auth: **none**.
- Verified: `GET /v0/item/1.json` returns 200 JSON immediately (`by`, `descendants`, `id`, `kids`, `score`, `time`, `title`, `type`, `url`).
- Caveats: no search/filter-by-keyword endpoint — ingestion must pull id lists (`newstories`/`topstories`/`askstories`/`showstories`) and filter client-side for AI-relevance (title/text keyword match), then walk `kids` for comments. No documented rate limit, but it's a shared Firebase-backed public endpoint — poll politely (checkpoint by last-seen id, not full re-walks).
- Env vars: none.

## 5a. OpenAlex
- Endpoint: `https://api.openalex.org/works`
- Auth: **none required**, but the no-key response body includes a live notice: unauthenticated requests "share one free daily budget ($0.10) with everyone on your network's IP address." A free API key ($1/day of its own) is obtained by `POST /api-keys` with an email, which OpenAlex then emails a confirmation link to.
- Decision: do **not** auto-request a key by emailing on the user's behalf — that's an account-creation action requiring explicit user consent (per working rules on credentials). Document `OPENALEX_API_KEY` as optional env var; connector works keyless for Phase 1 volumes, document the shared-budget limitation.
- Verified: `GET ?search=...&per-page=N` returns 200 JSON in ~900ms with `results[]` (`id`, `doi`, `title`, `display_name`, `publication_year`, `publication_date`, plus abstract/authorships/institutions/cited_by_count available in full record, not shown in truncated test).

## 5b. arXiv API
- Endpoint: `https://export.arxiv.org/api/query` (note: **https + `export.` subdomain** — the plain `http://export.arxiv.org` form returned an empty body in testing; use `https://export.arxiv.org`).
- Auth: **none**.
- Verified: returns 200 Atom/XML feed with `opensearch:totalResults`, `entry` elements (`id` = abs URL containing arXiv id, `title`, `summary`, `author`, `published`, `updated`, `category`).
- Env vars: none. Send a descriptive `User-Agent` (arXiv asks for contact info in high-volume use) — not enforced on this one request but documented courtesy.

## 6. Bluesky (AT Protocol) public API
- Endpoint family: `https://public.api.bsky.app/xrpc/...`
- Auth: documented as optional for "public" reads.
- Verified, mixed results — **this is a real Phase-0 blocker, not a documentation assumption**:
  - `app.bsky.actor.getProfile?actor=...` → **200 OK**, full profile JSON.
  - `app.bsky.feed.getAuthorFeed?actor=...` → **200 OK**, full feed JSON.
  - `app.bsky.feed.searchPosts?q=...` → **403 Forbidden** from a Bunny CDN WAF page, consistently, regardless of query term, User-Agent, or headers tried.
- Implication: full-text post search — the natural way to pull "AI ecosystem" chatter — is blocked on this network/IP for unauthenticated requests. Two mitigations to try in Phase 2, neither verified yet: (a) authenticate via `com.atproto.server.createSession` with an app password (`BLUESKY_HANDLE` / `BLUESKY_APP_PASSWORD` env vars) and retry `searchPosts` on the authenticated session (`bsky.social` host) — authenticated search is more likely to be allowed; (b) fall back to curated `getAuthorFeed` pulls from a hand-maintained list of known AI-ecosystem accounts instead of search. Connector interface will support both; Phase 1 does not include Bluesky (per the phased plan), so this is tracked, not resolved.
- Env vars: `BLUESKY_HANDLE`, `BLUESKY_APP_PASSWORD` (optional, needed only if search requires auth — to confirm in Phase 2).

## Cross-cutting
- No source requires a paid key for the Phase 1 vertical slice (GDELT, HF, GitHub unauth-but-limited, HN).
- GitHub's 60 req/hr unauthenticated ceiling means **`GITHUB_TOKEN` is a practical requirement**, not optional, documented in `.env.example` with a comment, connector must run (degraded) without it per the "never block on one source" rule.
- All six connectors will implement a shared `Connector` interface (`fetch_since(checkpoint) -> list[RawRecord]`) so failure isolation and backoff live in one place (`ingestion/common/`), not duplicated per source.
