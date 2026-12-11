"""Entity relationships: a small set of known facts (seed_relationships.json
— OpenAI produces GPT-4, etc.) plus relationships derived from real
co-occurrence evidence in signal_entities. Every derived relationship
carries evidence_signal_id — the actual signal that justified it — per
docs/data_model.md. Confirmed matches only (never "candidate" links),
same rule as Gold aggregation in processing/gold/build_gold.py.
"""
from __future__ import annotations

import json
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any

SEED_PATH = Path(__file__).parent / "seed_relationships.json"


def load_seed_relationships() -> list[dict[str, Any]]:
    seeds = json.loads(SEED_PATH.read_text())
    for row in seeds:
        row.setdefault("evidence_signal_id", None)
        row.setdefault("confidence", 1.0)
    return seeds


def _entity_type(entity_id: str, entities_by_id: dict[str, dict[str, Any]]) -> str | None:
    entity = entities_by_id.get(entity_id)
    return entity["entity_type"] if entity else None


def _classify_cooccurrence(
    source_id: str, type_a: str | None, type_b: str | None
) -> str:
    """Pick a relationship_type for two entities that co-occur in one
    signal, based on the source family and entity types involved —
    rather than labeling every co-occurrence as a generic catch-all."""
    types = {type_a, type_b}
    if source_id == "github" and "model" in types and "organization" in types:
        return "model_has_repo"
    if source_id in ("arxiv", "openalex") and "model" in types and "organization" in types:
        return "model_has_paper"
    if source_id in ("gdelt", "hackernews") and "organization" in types:
        return "org_announces"
    return "related_signal"


def derive_relationships_from_cooccurrence(
    signal_entities: list[dict[str, Any]],
    signals_by_id: dict[str, dict[str, Any]],
    entities_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    by_signal: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for link in signal_entities:
        if link["match_method"] == "candidate":
            continue  # unconfirmed — never used as relationship evidence
        by_signal[link["signal_id"]].append(link)

    relationships: list[dict[str, Any]] = []
    for signal_id, links in by_signal.items():
        if len(links) < 2:
            continue
        signal = signals_by_id.get(signal_id, {})
        source_id = signal.get("source_id", "")
        for a, b in combinations(links, 2):
            type_a = _entity_type(a["entity_id"], entities_by_id)
            type_b = _entity_type(b["entity_id"], entities_by_id)
            relationships.append(
                {
                    "from_entity_id": a["entity_id"],
                    "to_entity_id": b["entity_id"],
                    "relationship_type": _classify_cooccurrence(source_id, type_a, type_b),
                    "evidence_signal_id": signal_id,
                    "confidence": round(min(a["confidence"], b["confidence"]), 3),
                }
            )
    return relationships


def build_relationships(
    signal_entities: list[dict[str, Any]],
    signals_by_id: dict[str, dict[str, Any]],
    entities_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    return load_seed_relationships() + derive_relationships_from_cooccurrence(
        signal_entities, signals_by_id, entities_by_id
    )
