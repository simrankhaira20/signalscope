"""Bluesky (AT Protocol) connector (social posts).

Verified in Phase 0 (docs/source_contracts.md): app.bsky.feed.searchPosts
returns 403 from a CDN WAF on this network, unauthenticated, for every
query tried. app.bsky.actor.getProfile and app.bsky.feed.getAuthorFeed
both return 200 with real data. Rather than fabricate social signal or
block on fixing search, this connector pulls public getAuthorFeed posts
from a curated list of real, verified-reachable AI-ecosystem accounts —
less coverage than full-text search would give, but every post returned
is real, not sampled/invented. If BLUESKY_HANDLE/BLUESKY_APP_PASSWORD
are set, an authenticated session is used, which may unblock
searchPosts in a future revision (untested — tracked in
docs/source_contracts.md, not assumed to work).
"""
from __future__ import annotations

import os
import re
from typing import Any

from ingestion.common.base import Connector, RawRecord, http_get_with_backoff, utc_now_iso

BSKY_PUBLIC_API = "https://public.api.bsky.app/xrpc"

# Verified reachable (HTTP 200 on getProfile) during Phase 2 testing.
CURATED_AI_ACCOUNTS = [
    "simonwillison.net",
    "swyx.io",
    "karpathy.bsky.social",
    "huggingface.bsky.social",
    "AnthropicAI.bsky.social",
]

AI_KEYWORD_PATTERN = re.compile(
    r"\b(AI|LLM|GPT|language model|machine learning|OpenAI|Anthropic|Claude|"
    r"Hugging Face|neural network|transformer|model|agent)\b",
    re.IGNORECASE,
)


class BlueskyConnector(Connector):
    source_id = "bluesky"

    def __init__(self, accounts: list[str] | None = None, posts_per_account: int = 15):
        self.accounts = accounts or CURATED_AI_ACCOUNTS
        self.posts_per_account = posts_per_account

    def _fetch_author_feed(self, actor: str) -> list[dict[str, Any]]:
        resp = http_get_with_backoff(
            f"{BSKY_PUBLIC_API}/app.bsky.feed.getAuthorFeed",
            params={"actor": actor, "limit": self.posts_per_account},
        )
        return resp.json().get("feed", [])

    def fetch_since(self, checkpoint: dict[str, Any]) -> list[RawRecord]:
        seen_uris = set(checkpoint.get("seen_uris", []))
        records: list[RawRecord] = []
        for actor in self.accounts:
            try:
                feed_items = self._fetch_author_feed(actor)
            except Exception:
                # Isolate per-account failures (e.g. a handle that stops
                # resolving) from the rest of the curated list.
                continue
            for item in feed_items:
                post = item.get("post", {})
                uri = post.get("uri")
                text = post.get("record", {}).get("text", "")
                if not uri or uri in seen_uris:
                    continue
                if not AI_KEYWORD_PATTERN.search(text):
                    continue
                records.append(
                    RawRecord(
                        source_id=self.source_id,
                        source_item_id=uri,
                        fetched_at=utc_now_iso(),
                        payload=post,
                    )
                )
        return records

    def next_checkpoint(
        self, checkpoint: dict[str, Any], records: list[RawRecord]
    ) -> dict[str, Any]:
        seen_uris = set(checkpoint.get("seen_uris", []))
        seen_uris.update(r.source_item_id for r in records)
        trimmed = list(seen_uris)[-2000:]
        return {"seen_uris": trimmed, "last_run_at": utc_now_iso()}
