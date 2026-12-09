"""GitHub REST API connector (repos).

Verified: unauthenticated requests are capped at 60/hr (x-ratelimit-limit
header). GITHUB_TOKEN raises this to 5,000/hr and is required for any
real ingestion cadence (docs/source_contracts.md). Runs degraded (small
query, accepts getting rate-limited) without a token rather than
blocking the other connectors.
"""
from __future__ import annotations

import os
from typing import Any

from ingestion.common.base import Connector, RawRecord, http_get_with_backoff, utc_now_iso

GITHUB_SEARCH_ENDPOINT = "https://api.github.com/search/repositories"

DEFAULT_QUERY = (
    # Verified: GitHub's `in:` qualifier only binds to the single term
    # immediately before it, not to a whole OR chain — adding
    # `in:name,description,topics` here silently zeroed every result.
    # Omitting it is correct: GitHub's default search scope already
    # covers name + description.
    'llm OR "large language model" OR "ai agent" pushed:>2026-11-01'
)


class GitHubConnector(Connector):
    source_id = "github"

    def __init__(self, query: str = DEFAULT_QUERY, per_page: int = 30):
        self.query = query
        self.per_page = per_page
        self.token = os.environ.get("GITHUB_TOKEN")

    def fetch_since(self, checkpoint: dict[str, Any]) -> list[RawRecord]:
        headers = {"Accept": "application/vnd.github+json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        resp = http_get_with_backoff(
            GITHUB_SEARCH_ENDPOINT,
            params={"q": self.query, "sort": "updated", "order": "desc", "per_page": self.per_page},
            headers=headers,
        )
        items = resp.json().get("items", [])

        last_seen = checkpoint.get("last_updated_seen")
        records: list[RawRecord] = []
        for repo in items:
            updated_at = repo.get("updated_at")
            if last_seen and updated_at and updated_at <= last_seen:
                continue
            records.append(
                RawRecord(
                    source_id=self.source_id,
                    source_item_id=str(repo.get("id")),
                    fetched_at=utc_now_iso(),
                    payload=repo,
                )
            )
        return records

    def next_checkpoint(
        self, checkpoint: dict[str, Any], records: list[RawRecord]
    ) -> dict[str, Any]:
        last_updated_seen = checkpoint.get("last_updated_seen")
        for r in records:
            ua = r.payload.get("updated_at")
            if ua and (not last_updated_seen or ua > last_updated_seen):
                last_updated_seen = ua
        return {"last_updated_seen": last_updated_seen, "last_run_at": utc_now_iso()}
