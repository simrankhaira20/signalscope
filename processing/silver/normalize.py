"""Bronze -> Silver normalization: map each source's raw payload shape
into the canonical Signal schema (docs/data_model.md). One function per
source, dispatched by source_id, because each source's field names and
timestamp formats are genuinely different — a single generic mapper
would just be a pile of per-source branches anyway.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any

CANONICAL_FIELDS = [
    "signal_id",
    "source_id",
    "source_item_id",
    "signal_type",
    "title",
    "description",
    "url",
    "author",
    "published_at",
    "discovered_at",
    "language",
    "raw_payload_reference",
    "content_hash",
]


def _content_hash(title: str, description: str) -> str:
    normalized = f"{(title or '').strip().lower()}|{(description or '').strip().lower()}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _parse_gdelt_date(seendate: str | None) -> str | None:
    # GDELT format: "20261209T130000Z"
    if not seendate:
        return None
    try:
        dt = datetime.strptime(seendate, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        return dt.isoformat()
    except ValueError:
        return None


def normalize_gdelt(record: dict[str, Any]) -> dict[str, Any]:
    payload = record["payload"]
    title = payload.get("title", "")
    description = payload.get("title", "")  # GDELT doc/artlist has no separate abstract
    return {
        "signal_id": str(uuid.uuid4()),
        "source_id": "gdelt",
        "source_item_id": record["source_item_id"],
        "signal_type": "news",
        "title": title,
        "description": description,
        "url": payload.get("url"),
        "author": payload.get("domain"),
        "published_at": _parse_gdelt_date(payload.get("seendate")),
        "discovered_at": record["fetched_at"],
        "language": payload.get("language"),
        "raw_payload_reference": record["_bronze_path"],
        "content_hash": _content_hash(title, description),
    }


def normalize_huggingface(record: dict[str, Any]) -> dict[str, Any]:
    payload = record["payload"]
    model_id = payload.get("id", record["source_item_id"])
    title = model_id
    tags = payload.get("tags", []) or []
    description = f"task={payload.get('pipeline_tag')} tags={','.join(tags[:8])}"
    return {
        "signal_id": str(uuid.uuid4()),
        "source_id": "huggingface",
        "source_item_id": record["source_item_id"],
        "signal_type": "model",
        "title": title,
        "description": description,
        "url": f"https://huggingface.co/{model_id}",
        "author": model_id.split("/")[0] if "/" in model_id else None,
        "published_at": payload.get("createdAt") or payload.get("lastModified"),
        "discovered_at": record["fetched_at"],
        "language": None,
        "raw_payload_reference": record["_bronze_path"],
        "content_hash": _content_hash(title, description),
    }


def normalize_github(record: dict[str, Any]) -> dict[str, Any]:
    payload = record["payload"]
    title = payload.get("full_name", "")
    description = payload.get("description") or ""
    return {
        "signal_id": str(uuid.uuid4()),
        "source_id": "github",
        "source_item_id": record["source_item_id"],
        "signal_type": "repo",
        "title": title,
        "description": description,
        "url": payload.get("html_url"),
        "author": (payload.get("owner") or {}).get("login"),
        "published_at": payload.get("created_at"),
        "discovered_at": record["fetched_at"],
        "language": payload.get("language"),
        "raw_payload_reference": record["_bronze_path"],
        "content_hash": _content_hash(title, description),
    }


def normalize_hackernews(record: dict[str, Any]) -> dict[str, Any]:
    payload = record["payload"]
    title = payload.get("title", "")
    description = payload.get("text") or ""
    published_at = None
    if payload.get("time"):
        published_at = datetime.fromtimestamp(payload["time"], tz=timezone.utc).isoformat()
    return {
        "signal_id": str(uuid.uuid4()),
        "source_id": "hackernews",
        "source_item_id": record["source_item_id"],
        "signal_type": "discussion",
        "title": title,
        "description": description,
        "url": payload.get("url") or f"https://news.ycombinator.com/item?id={record['source_item_id']}",
        "author": payload.get("by"),
        "published_at": published_at,
        "discovered_at": record["fetched_at"],
        "language": None,
        "raw_payload_reference": record["_bronze_path"],
        "content_hash": _content_hash(title, description),
    }


NORMALIZERS = {
    "gdelt": normalize_gdelt,
    "huggingface": normalize_huggingface,
    "github": normalize_github,
    "hackernews": normalize_hackernews,
}


def normalize_record(source_id: str, record: dict[str, Any]) -> dict[str, Any]:
    normalizer = NORMALIZERS.get(source_id)
    if normalizer is None:
        raise ValueError(f"No Silver normalizer registered for source_id={source_id!r}")
    return normalizer(record)
