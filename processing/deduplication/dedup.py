"""Dedup identical/syndicated records by content_hash while preserving
every row — provenance is never deleted, only flagged. A group of
signals sharing a content_hash gets a shared duplicate_group_id; the
earliest-discovered row in each group is marked is_primary=True so
analytics can choose to count groups once without losing the rest.
"""
from __future__ import annotations

from typing import Any


def assign_duplicate_groups(signals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_hash: dict[str, list[dict[str, Any]]] = {}
    for signal in signals:
        by_hash.setdefault(signal["content_hash"], []).append(signal)

    for group in by_hash.values():
        group.sort(key=lambda s: s["discovered_at"])
        for i, signal in enumerate(group):
            signal["duplicate_group_id"] = group[0]["signal_id"]
            signal["is_primary"] = i == 0
    return signals
