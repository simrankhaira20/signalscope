"""Hugging Face Hub API connector (models).

Verified: GET /api/models works unauthenticated; HF_TOKEN (optional)
raises rate limits. Incremental via `lastModified` cursor.
"""
from __future__ import annotations

import os
from typing import Any

from ingestion.common.base import Connector, RawRecord, http_get_with_backoff, utc_now_iso

HF_MODELS_ENDPOINT = "https://huggingface.co/api/models"


class HuggingFaceConnector(Connector):
    source_id = "huggingface"

    def __init__(self, limit: int = 50):
        self.limit = limit
        self.token = os.environ.get("HF_TOKEN")

    def fetch_since(self, checkpoint: dict[str, Any]) -> list[RawRecord]:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else None
        resp = http_get_with_backoff(
            HF_MODELS_ENDPOINT,
            params={
                "sort": "lastModified",
                "direction": -1,
                "limit": self.limit,
                "full": "true",
            },
            headers=headers,
        )
        models = resp.json()

        last_seen = checkpoint.get("last_modified_seen")
        records: list[RawRecord] = []
        for model in models:
            last_modified = model.get("lastModified")
            if last_seen and last_modified and last_modified <= last_seen:
                continue
            records.append(
                RawRecord(
                    source_id=self.source_id,
                    source_item_id=model.get("id", model.get("_id", "")),
                    fetched_at=utc_now_iso(),
                    payload=model,
                )
            )
        return records

    def next_checkpoint(
        self, checkpoint: dict[str, Any], records: list[RawRecord]
    ) -> dict[str, Any]:
        last_modified_seen = checkpoint.get("last_modified_seen")
        for r in records:
            lm = r.payload.get("lastModified")
            if lm and (not last_modified_seen or lm > last_modified_seen):
                last_modified_seen = lm
        return {"last_modified_seen": last_modified_seen, "last_run_at": utc_now_iso()}
