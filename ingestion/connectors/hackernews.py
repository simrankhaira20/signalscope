"""Hacker News Firebase API connector (discussions).

Verified: no auth, no search endpoint — pull recent story ids and filter
client-side by AI-related keywords in the title (the API gives us no
other way to scope relevance). Checkpoint by max HN item id processed.
"""
from __future__ import annotations

import re
from typing import Any

from ingestion.common.base import Connector, RawRecord, http_get_with_backoff, utc_now_iso

HN_BASE = "https://hacker-news.firebaseio.com/v0"

AI_KEYWORD_PATTERN = re.compile(
    r"\b(AI|artificial intelligence|LLM|GPT|language model|machine learning|"
    r"OpenAI|Anthropic|Claude|Hugging Face|neural network|transformer)\b",
    re.IGNORECASE,
)


class HackerNewsConnector(Connector):
    source_id = "hackernews"

    def __init__(self, story_list: str = "newstories", scan_limit: int = 150):
        self.story_list = story_list
        self.scan_limit = scan_limit

    def fetch_since(self, checkpoint: dict[str, Any]) -> list[RawRecord]:
        last_max_id = checkpoint.get("last_max_id", 0)
        resp = http_get_with_backoff(f"{HN_BASE}/{self.story_list}.json")
        ids = resp.json()[: self.scan_limit]

        records: list[RawRecord] = []
        for item_id in ids:
            if item_id <= last_max_id:
                continue
            item_resp = http_get_with_backoff(f"{HN_BASE}/item/{item_id}.json")
            item = item_resp.json()
            if not item or item.get("type") != "story":
                continue
            title = item.get("title", "")
            if not AI_KEYWORD_PATTERN.search(title):
                continue
            records.append(
                RawRecord(
                    source_id=self.source_id,
                    source_item_id=str(item_id),
                    fetched_at=utc_now_iso(),
                    payload=item,
                )
            )
        return records

    def next_checkpoint(
        self, checkpoint: dict[str, Any], records: list[RawRecord]
    ) -> dict[str, Any]:
        last_max_id = checkpoint.get("last_max_id", 0)
        for r in records:
            item_id = int(r.source_item_id)
            last_max_id = max(last_max_id, item_id)
        return {"last_max_id": last_max_id, "last_run_at": utc_now_iso()}
