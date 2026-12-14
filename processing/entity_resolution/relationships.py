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


def _known_producer_pairs() -> set[frozenset[str]]:
    """Unordered (entity_id, entity_id) pairs with an independently known
    org_produces_model / org_produces_product fact (seed_relationships.json),
    used to gate ownership-implying co-occurrence labels below."""
    return {
        frozenset((rel["from_entity_id"], rel["to_entity_id"]))
        for rel in load_seed_relationships()
        if rel["relationship_type"] in ("org_produces_model", "org_produces_product")
    }


def _classify_cooccurrence(
    source_id: str,
    entity_id_a: str,
    entity_id_b: str,
    type_a: str | None,
    type_b: str | None,
    known_producer_pairs: set[frozenset[str]],
) -> str:
    """Pick a relationship_type for two entities that co-occur in one
    signal. Two entities merely appearing in the same signal is NOT
    evidence of ownership, authorship, or who announced what -- a
    GitHub repo about running Llama on Azure co-mentions "Llama" and
    "Microsoft" without Microsoft owning or publishing Llama, and a
    news digest mentioning two orgs together doesn't mean either one
    "announced" anything. "model_has_repo"/"model_has_paper" are only
    asserted when the specific org/model pair is independently
    confirmed as a real producer relationship (seed_relationships.json);
    otherwise -- and always for the news/HN "who announced what" case,
    which co-occurrence can never establish -- this stays the neutral
    "related_signal" (mere co-occurrence, no implied relationship)."""
    types = {type_a, type_b}
    is_known_producer_pair = frozenset((entity_id_a, entity_id_b)) in known_producer_pairs
    if is_known_producer_pair and "model" in types and "organization" in types:
        if source_id == "github":
            return "model_has_repo"
        if source_id in ("arxiv", "openalex"):
            return "model_has_paper"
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

    known_producer_pairs = _known_producer_pairs()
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
                    "relationship_type": _classify_cooccurrence(
                        source_id, a["entity_id"], b["entity_id"], type_a, type_b, known_producer_pairs
                    ),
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
