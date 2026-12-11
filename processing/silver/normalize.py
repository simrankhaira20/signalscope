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


# Fixed, arbitrary namespace for deriving signal_id deterministically.
# run_normalization() fully rebuilds signals.parquet from Bronze on every
# call (Airflow re-runs this DAG on a schedule, not incrementally) — a
# random uuid4() per call would silently reassign every signal's ID on
# each re-run, breaking every downstream reference to it (signal_entities,
# signal_topics, signal_metrics_snapshots, duplicate_group_id, and any
# bookmarked /signals/{signal_id} URL in the frontend). Found via a real
# idempotency test, not by inspection. uuid5 over (source_id,
# source_item_id) keeps the same raw item mapped to the same signal_id
# forever, while still producing a valid UUID.
_SIGNAL_ID_NAMESPACE = uuid.UUID("5c1b1f0a-3c1e-4b8a-9b2e-2f7b6a1d4e3c")


def _stable_signal_id(source_id: str, source_item_id: str) -> str:
    return str(uuid.uuid5(_SIGNAL_ID_NAMESPACE, f"{source_id}:{source_item_id}"))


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
        "signal_id": _stable_signal_id("gdelt", record["source_item_id"]),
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
        "signal_id": _stable_signal_id("huggingface", record["source_item_id"]),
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
        "signal_id": _stable_signal_id("github", record["source_item_id"]),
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
        "signal_id": _stable_signal_id("hackernews", record["source_item_id"]),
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


def _reconstruct_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    """OpenAlex stores abstracts as {word: [positions]} to save space."""
    if not inverted_index:
        return ""
    positions: dict[int, str] = {}
    for word, idxs in inverted_index.items():
        for i in idxs:
            positions[i] = word
    return " ".join(positions[i] for i in sorted(positions))


def normalize_openalex(record: dict[str, Any]) -> dict[str, Any]:
    payload = record["payload"]
    title = payload.get("title") or ""
    description = _reconstruct_abstract(payload.get("abstract_inverted_index"))
    authorships = payload.get("authorships") or []
    first_author = authorships[0]["author"]["display_name"] if authorships else None
    primary_location = payload.get("primary_location") or {}
    url = primary_location.get("landing_page_url") or payload.get("doi") or payload.get("id")
    return {
        "signal_id": _stable_signal_id("openalex", record["source_item_id"]),
        "source_id": "openalex",
        "source_item_id": record["source_item_id"],
        "signal_type": "paper",
        "title": title,
        "description": description,
        "url": url,
        "author": first_author,
        "published_at": payload.get("publication_date"),
        "discovered_at": record["fetched_at"],
        "language": None,
        "raw_payload_reference": record["_bronze_path"],
        "content_hash": _content_hash(title, description),
    }


def normalize_arxiv(record: dict[str, Any]) -> dict[str, Any]:
    payload = record["payload"]
    title = (payload.get("title") or "").replace("\n", " ").strip()
    description = (payload.get("summary") or "").replace("\n", " ").strip()
    authors = payload.get("authors") or []
    return {
        "signal_id": _stable_signal_id("arxiv", record["source_item_id"]),
        "source_id": "arxiv",
        "source_item_id": record["source_item_id"],
        "signal_type": "paper",
        "title": title,
        "description": description,
        "url": payload.get("link") or payload.get("id"),
        "author": authors[0] if authors else None,
        "published_at": payload.get("published"),
        "discovered_at": record["fetched_at"],
        "language": None,
        "raw_payload_reference": record["_bronze_path"],
        "content_hash": _content_hash(title, description),
    }


def normalize_bluesky(record: dict[str, Any]) -> dict[str, Any]:
    payload = record["payload"]
    post_record = payload.get("record") or {}
    text = post_record.get("text") or ""
    author = (payload.get("author") or {}).get("handle")
    return {
        "signal_id": _stable_signal_id("bluesky", record["source_item_id"]),
        "source_id": "bluesky",
        "source_item_id": record["source_item_id"],
        "signal_type": "social_post",
        "title": text[:140],
        "description": text,
        "url": f"https://bsky.app/profile/{author}/post/{record['source_item_id'].split('/')[-1]}"
        if author
        else None,
        "author": author,
        "published_at": post_record.get("createdAt") or payload.get("indexedAt"),
        "discovered_at": record["fetched_at"],
        "language": (post_record.get("langs") or [None])[0],
        "raw_payload_reference": record["_bronze_path"],
        "content_hash": _content_hash(text, ""),
    }


NORMALIZERS = {
    "gdelt": normalize_gdelt,
    "huggingface": normalize_huggingface,
    "github": normalize_github,
    "hackernews": normalize_hackernews,
    "openalex": normalize_openalex,
    "arxiv": normalize_arxiv,
    "bluesky": normalize_bluesky,
}


def normalize_record(source_id: str, record: dict[str, Any]) -> dict[str, Any]:
    normalizer = NORMALIZERS.get(source_id)
    if normalizer is None:
        raise ValueError(f"No Silver normalizer registered for source_id={source_id!r}")
    return normalizer(record)
