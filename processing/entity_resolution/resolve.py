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
# RapidFuzz's ratio() is unreliable at short string lengths: a single
# character substitution in a 4-letter word always scores exactly 75
# (= CANDIDATE_THRESHOLD) regardless of whether the two words are at all
# related -- "beta"/"meta" and "grow"/"grok" both score 75.0 purely from
# being four letters apart by one edit, not from any real similarity.
# Below this length (of the shorter of the two strings being compared),
# require full FUZZY_ACCEPT_THRESHOLD confidence instead of the lower
# CANDIDATE_THRESHOLD, so short generic words can't flood the candidate
# review queue with coincidental noise. Real entity-name typos are
# usually caught fine at FUZZY_ACCEPT_THRESHOLD once the name is long
# enough to carry real signal (e.g. "Antropic" vs "Anthropic" -> 94%).
SHORT_STRING_FUZZY_FLOOR = 6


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
    # fuzzy matching doesn't need to cover them. Sorted so candidate
    # ordering is deterministic regardless of PYTHONHASHSEED (set
    # iteration order is hash-randomized per process) -- see
    # resolve_signal_entities for why that matters.
    return sorted(c for c in candidates if len(c) >= 4)


def resolve_signal_entities(
    signals: list[dict[str, Any]], entities: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    entities = entities or load_seed_entities()
    alias_index = _build_alias_index(entities)
    # Sorted so alias-iteration order (and therefore which alias "wins" a
    # tied fuzzy score) is deterministic, not dependent on dict/set
    # iteration order or PYTHONHASHSEED.
    all_aliases = sorted(alias_index.keys())

    links: list[dict[str, Any]] = []
    for signal in signals:
        text = f"{signal.get('title', '')} {signal.get('description', '')}"
        matched_entity_ids: set[str] = set()

        # 1 & 2: exact / alias match (word-boundary substring on normalized text).
        # An entity can have several aliases that independently appear in the
        # same signal (e.g. model-claude's "Claude" and "Claude Sonnet" both
        # literally present in one title+description) -- that must still
        # produce exactly one link per (signal, entity), not one per matching
        # alias string. Verified against the real Silver output: this was
        # emitting duplicate (signal_id, entity_id) rows for exactly this
        # reason (model-claude, model-llama, topic-ai-agents all had real
        # duplicate links from this), which inflated relationship evidence
        # counts and duplicated rows in the Entity Explorer's related-signals
        # list. matched_entity_ids is populated as entities are matched, so
        # checking it here (not just after the loop) skips any later alias
        # for an entity already linked on this signal.
        normalized_text = text.lower()
        for alias in all_aliases:
            entity_id = alias_index[alias]
            if entity_id in matched_entity_ids:
                continue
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

        # 3: RapidFuzz normalized fuzzy match on remaining candidate
        # phrases. Collect every candidate phrase's best-matching entity
        # first, keeping only the single highest-confidence match per
        # entity across the whole signal, THEN decide what to keep --
        # so which candidate phrase happened to be considered first can
        # never change which match (or which confidence/method) is kept.
        best_per_entity: dict[str, tuple[str, float]] = {}
        for candidate in _tokenize_candidates(text):
            candidate_lower = candidate.lower()
            best_alias, best_score = None, 0.0
            for alias in all_aliases:
                score = fuzz.ratio(candidate_lower, alias)
                if score > best_score:
                    best_alias, best_score = alias, score
            if best_alias is None:
                continue
            entity_id = alias_index[best_alias]
            if entity_id in matched_entity_ids:
                continue  # already confirmed via alias match
            min_len = min(len(candidate_lower), len(best_alias))
            threshold = FUZZY_ACCEPT_THRESHOLD if min_len <= SHORT_STRING_FUZZY_FLOOR else CANDIDATE_THRESHOLD
            if best_score < threshold:
                continue
            current = best_per_entity.get(entity_id)
            if current is None or best_score > current[1]:
                best_per_entity[entity_id] = (best_alias, best_score)

        for entity_id in sorted(best_per_entity):
            _, score = best_per_entity[entity_id]
            method = "fuzzy" if score >= FUZZY_ACCEPT_THRESHOLD else "candidate"
            links.append(
                {
                    "signal_id": signal["signal_id"],
                    "entity_id": entity_id,
                    "confidence": round(score / 100, 3),
                    "match_method": method,
                }
            )

    return links
