"""Extract source-native popularity metrics from each Bronze record into
signal_metrics_snapshots rows (docs/data_model.md): one row per metric
per observation, never bolted onto the Signal row itself, because the
same underlying item (a repo, a model) gets re-observed across runs and
each observation is its own point-in-time snapshot.
"""
from __future__ import annotations

from typing import Any

METRIC_EXTRACTORS = {
    "github": lambda p: {
        "stars": p.get("stargazers_count"),
        "forks": p.get("forks_count"),
        "open_issues": p.get("open_issues_count"),
    },
    "huggingface": lambda p: {
        "downloads": p.get("downloads"),
        "likes": p.get("likes"),
    },
    "hackernews": lambda p: {
        "points": p.get("score"),
        "comments": p.get("descendants"),
    },
    "openalex": lambda p: {
        "citations": p.get("cited_by_count"),
    },
    "bluesky": lambda p: {
        "likes": p.get("likeCount"),
        "reposts": p.get("repostCount"),
        "replies": p.get("replyCount"),
    },
}


def extract_metrics(signal: dict[str, Any], raw_payload: dict[str, Any]) -> list[dict[str, Any]]:
    extractor = METRIC_EXTRACTORS.get(signal["source_id"])
    if extractor is None:
        return []
    rows = []
    for metric_name, metric_value in extractor(raw_payload).items():
        if metric_value is None:
            continue
        rows.append(
            {
                "signal_id": signal["signal_id"],
                "source_id": signal["source_id"],
                "source_item_id": signal["source_item_id"],
                "captured_at": signal["discovered_at"],
                "metric_name": metric_name,
                "metric_value": metric_value,
            }
        )
    return rows
