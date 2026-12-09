"""Entity resolution: canonical-id exact match -> alias match -> RapidFuzz
normalized fuzzy match -> confidence score. Below FUZZY_ACCEPT_THRESHOLD
a match is never written as a confirmed signal_entities row; between
CANDIDATE_THRESHOLD and FUZZY_ACCEPT_THRESHOLD it's written with
match_method="candidate" for manual review, never auto-merged. This is
a correctness requirement, not a performance one: OpenAI (org), ChatGPT
(product), and GPT-4 (model) must stay distinct entities even though
they co-occur in the same text constantly.

Embedding similarity is listed in the architecture as a later stage
(Phase 2) once there's enough Silver volume to make it worth the added
dependency/latency — exact/alias/fuzzy already resolves the seeded
entity set for Phase 1's purposes.
"""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

SEED_PATH = Path(__file__).parent / "seed_entities.json"
FUZZY_ACCEPT_THRESHOLD = 90
CANDIDATE_THRESHOLD = 75


def load_seed_entities() -> list[dict[str, Any]]:
    return json.loads(SEED_PATH.read_text())


def _build_alias_index(entities: list[dict[str, Any]]) -> dict[str, str]:
    """normalized alias text -> entity_id, for exact/alias matching."""
    index: dict[str, str] = {}
    for entity in entities:
        for alias in entity["aliases"]:
            index[alias.strip().lower()] = entity["entity_id"]
    return index


def _tokenize_candidates(text: str) -> list[str]:
    """Extract candidate phrases (1-3 word windows) to fuzzy-match against
    alias strings, rather than fuzzy-matching the whole title at once."""
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-\.]*", text)
    candidates = set(words)
    for n in (2, 3):
        for i in range(len(words) - n + 1):
            candidates.add(" ".join(words[i : i + n]))
    # Candidates under 4 chars (e.g. "AI", "In", "a") produce spurious
    # high RapidFuzz ratios against short aliases like "xAI" purely from
    # edit-distance-on-short-strings, not real similarity. Alias/exact
    # matching already catches real short-name mentions exactly, so
    # fuzzy matching doesn't need to cover them.
    return [c for c in candidates if len(c) >= 4]


def resolve_signal_entities(
    signals: list[dict[str, Any]], entities: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    entities = entities or load_seed_entities()
    alias_index = _build_alias_index(entities)
    all_aliases = list(alias_index.keys())

    links: list[dict[str, Any]] = []
    for signal in signals:
        text = f"{signal.get('title', '')} {signal.get('description', '')}"
        matched_entity_ids: set[str] = set()

        # 1 & 2: exact / alias match (word-boundary substring on normalized text)
        normalized_text = text.lower()
        for alias, entity_id in alias_index.items():
            if re.search(rf"\b{re.escape(alias)}\b", normalized_text):
                links.append(
                    {
                        "signal_id": signal["signal_id"],
                        "entity_id": entity_id,
                        "confidence": 1.0,
                        "match_method": "alias",
                    }
                )
                matched_entity_ids.add(entity_id)

        # 3: RapidFuzz normalized fuzzy match on remaining candidate phrases
        for candidate in _tokenize_candidates(text):
            best_alias, best_score = None, 0.0
            for alias in all_aliases:
                score = fuzz.ratio(candidate.lower(), alias)
                if score > best_score:
                    best_alias, best_score = alias, score
            if best_score < CANDIDATE_THRESHOLD or best_alias is None:
                continue
            entity_id = alias_index[best_alias]
            if entity_id in matched_entity_ids:
                continue  # already confirmed via alias match
            method = "fuzzy" if best_score >= FUZZY_ACCEPT_THRESHOLD else "candidate"
            links.append(
                {
                    "signal_id": signal["signal_id"],
                    "entity_id": entity_id,
                    "confidence": round(best_score / 100, 3),
                    "match_method": method,
                }
            )
            matched_entity_ids.add(entity_id)

    return links
