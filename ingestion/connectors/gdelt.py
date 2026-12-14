"""GDELT DOC 2.0 API connector (news).

Verified in docs/source_contracts.md: no auth, but the API throttles to
~1 request every 5 seconds and returns a plain-text notice (not JSON)
when hit faster than that. We throttle client-side and treat a
non-JSON body as a signal to back off and retry, not as zero results.
"""
from __future__ import annotations

import time
from typing import Any

from ingestion.common.base import (
    Connector,
    ConnectorError,
    RawRecord,
    http_get_with_backoff,
    utc_now_iso,
)

GDELT_ENDPOINT = "https://api.gdeltproject.org/api/v2/doc/doc"
MIN_SECONDS_BETWEEN_REQUESTS = 5.0

# Narrow, deliberately chosen queries rather than one broad "AI" term,
# so Bronze isn't flooded with unrelated hits.
DEFAULT_QUERIES = [
    "artificial intelligence",
    "large language model",
    # GDELT requires OR'd terms to be parenthesized (verified: unparenthesized
    # OR raises "Queries containing OR'd terms must be surrounded by ().")
    '(OpenAI OR Anthropic OR "Hugging Face")',
]


class GdeltConnector(Connector):
    source_id = "gdelt"

    def __init__(self, queries: list[str] | None = None, max_records_per_query: int = 20):
        self.queries = queries or DEFAULT_QUERIES
        self.max_records_per_query = max_records_per_query

    def _fetch_query(
        self,
        query: str,
        *,
        max_records: int | None = None,
        startdatetime: str | None = None,
        enddatetime: str | None = None,
    ) -> list[dict[str, Any]]:
        params = {
            "query": query,
            "mode": "artlist",
            "maxrecords": max_records or self.max_records_per_query,
            "format": "json",
            "sort": "datedesc",
        }
        if startdatetime:
            params["startdatetime"] = startdatetime
        if enddatetime:
            params["enddatetime"] = enddatetime
        resp = http_get_with_backoff(GDELT_ENDPOINT, params=params)
        try:
            data = resp.json()
        except ValueError:
            # GDELT returns a plain-text throttle notice with HTTP 200
            # when hit too fast (see source_contracts.md) — not an error
            # status, so http_get_with_backoff won't retry it for us.
            raise ConnectorError(
                f"GDELT returned non-JSON (likely throttle notice): {resp.text[:200]}"
            )
        return data.get("articles", [])

    def fetch_since(self, checkpoint: dict[str, Any]) -> list[RawRecord]:
        seen_urls = set(checkpoint.get("seen_urls", []))
        records: list[RawRecord] = []
        for i, query in enumerate(self.queries):
            if i > 0:
                time.sleep(MIN_SECONDS_BETWEEN_REQUESTS)
            articles = self._fetch_query(query)
            for article in articles:
                url = article.get("url")
                if not url or url in seen_urls:
                    continue
                records.append(
                    RawRecord(
                        source_id=self.source_id,
                        source_item_id=url,
                        fetched_at=utc_now_iso(),
                        payload={**article, "query": query},
                    )
                )
        return records

    def next_checkpoint(
        self, checkpoint: dict[str, Any], records: list[RawRecord]
    ) -> dict[str, Any]:
        # Kept as an ordered list, not a set: Python's set iteration
        # order depends on PYTHONHASHSEED, which is randomized per
        # process by default, so trimming via list(set(...))[-2000:]
        # would evict a different, non-deterministic subset of
        # previously-seen URLs on every process restart.
        seen_urls = list(checkpoint.get("seen_urls", []))
        already_seen = set(seen_urls)
        for r in records:
            if r.source_item_id not in already_seen:
                seen_urls.append(r.source_item_id)
                already_seen.add(r.source_item_id)
        # Cap the dedup set so the checkpoint file doesn't grow unbounded.
        trimmed = seen_urls[-2000:]
        return {"seen_urls": trimmed, "last_run_at": utc_now_iso()}

    def fetch_range(self, start_date: str, end_date: str, max_records_per_query: int = 15) -> list[RawRecord]:
        """Backfill: real historical articles within [start_date, end_date]
        (YYYY-MM-DD, inclusive) per query, via GDELT's startdatetime/
        enddatetime params. Reuses the same client-side throttle as
        fetch_since. Independent of fetch_since's checkpoint — see
        ArxivConnector.fetch_range."""
        start_ts = start_date.replace("-", "") + "000000"
        end_ts = end_date.replace("-", "") + "235959"
        records: list[RawRecord] = []
        for i, query in enumerate(self.queries):
            if i > 0:
                time.sleep(MIN_SECONDS_BETWEEN_REQUESTS)
            articles = self._fetch_query(
                query, max_records=max_records_per_query, startdatetime=start_ts, enddatetime=end_ts
            )
            for article in articles:
                url = article.get("url")
                if not url:
                    continue
                records.append(
                    RawRecord(
                        source_id=self.source_id,
                        source_item_id=url,
                        fetched_at=utc_now_iso(),
                        payload={**article, "query": query},
                    )
                )
        return records
