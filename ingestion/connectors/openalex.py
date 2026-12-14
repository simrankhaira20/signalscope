"""OpenAlex API connector (research papers).

Verified: GET /works works unauthenticated; shares a per-IP daily
budget without a key (docs/source_contracts.md). Incremental via
publication_date, sorted desc so new papers surface first.

OpenAlex's publication_date is the journal/venue's cover date, which for
forthcoming or in-press work is routinely months ahead of the actual
index date — sorting desc with no upper bound surfaces exactly those
far-future records first on every call, so the checkpoint's "last date
seen" latches onto a bogus future date and the connector stops making
incremental progress on real new work. A to_publication_date filter
bounds the window to work that has genuinely been dated as of today.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from ingestion.common.base import Connector, RawRecord, http_get_with_backoff, utc_now_iso

OPENALEX_ENDPOINT = "https://api.openalex.org/works"
DEFAULT_SEARCH = "large language model OR generative AI OR AI agent OR foundation model"
SELECT_FIELDS = (
    "id,doi,title,publication_date,authorships,cited_by_count,"
    "primary_location,abstract_inverted_index"
)


class OpenAlexConnector(Connector):
    source_id = "openalex"

    def __init__(self, search: str = DEFAULT_SEARCH, per_page: int = 25):
        self.search = search
        self.per_page = per_page
        self.api_key = os.environ.get("OPENALEX_API_KEY")

    def fetch_since(self, checkpoint: dict[str, Any]) -> list[RawRecord]:
        today = datetime.now(timezone.utc).date().isoformat()
        params = {
            "search": self.search,
            "sort": "publication_date:desc",
            "per-page": self.per_page,
            "select": SELECT_FIELDS,
            "filter": f"to_publication_date:{today}",
        }
        if self.api_key:
            params["api_key"] = self.api_key
        resp = http_get_with_backoff(OPENALEX_ENDPOINT, params=params)
        works = resp.json().get("results", [])

        last_seen = checkpoint.get("last_publication_date_seen")
        records: list[RawRecord] = []
        for work in works:
            pub_date = work.get("publication_date")
            if last_seen and pub_date and pub_date <= last_seen:
                continue
            records.append(
                RawRecord(
                    source_id=self.source_id,
                    source_item_id=work.get("id", ""),
                    fetched_at=utc_now_iso(),
                    payload=work,
                )
            )
        return records

    def next_checkpoint(
        self, checkpoint: dict[str, Any], records: list[RawRecord]
    ) -> dict[str, Any]:
        last_seen = checkpoint.get("last_publication_date_seen")
        for r in records:
            pd = r.payload.get("publication_date")
            if pd and (not last_seen or pd > last_seen):
                last_seen = pd
        return {"last_publication_date_seen": last_seen, "last_run_at": utc_now_iso()}

    def fetch_range(self, start_date: str, end_date: str, per_page: int = 15) -> list[RawRecord]:
        """Backfill: real historical papers with a publication_date in
        [start_date, end_date] (YYYY-MM-DD, inclusive). Independent of
        fetch_since's checkpoint — see ArxivConnector.fetch_range."""
        params = {
            "search": self.search,
            "sort": "publication_date:desc",
            "per-page": per_page,
            "select": SELECT_FIELDS,
            "filter": f"from_publication_date:{start_date},to_publication_date:{end_date}",
        }
        if self.api_key:
            params["api_key"] = self.api_key
        resp = http_get_with_backoff(OPENALEX_ENDPOINT, params=params)
        works = resp.json().get("results", [])
        return [
            RawRecord(
                source_id=self.source_id,
                source_item_id=work["id"],
                fetched_at=utc_now_iso(),
                payload=work,
            )
            for work in works
            if work.get("id")
        ]
