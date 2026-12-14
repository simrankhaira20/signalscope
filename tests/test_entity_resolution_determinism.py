"""Regression tests for Phase 3 (entity resolution determinism) bugs
found by inspection, on top of the existing tests/test_entity_resolution.py
and tests/test_entity_resolution_eval.py:

1. _tokenize_candidates used to build its result from a Python set,
   whose iteration order depends on PYTHONHASHSEED (randomized per
   process by default). Which candidate phrase was considered first
   for a given entity decided which confidence/match_method got
   recorded, so the same input could resolve differently across
   process restarts.
2. The fuzzy stage decided whether to keep a match as soon as it saw
   the first candidate phrase clearing threshold for an entity,
   instead of keeping the best-scoring one across the whole signal.
3. RapidFuzz ratio() is unreliable at short string lengths -- a single
   substitution in a 4-letter word always scores exactly 75 (the
   candidate threshold) regardless of real similarity, e.g. "beta" vs
   "meta" and "grow" vs "grok" in the actual seed_entities.json set.
"""
from __future__ import annotations

from processing.entity_resolution.resolve import load_seed_entities, resolve_signal_entities

ANTHROPIC_ENTITY = [
    {"entity_id": "org-anthropic", "entity_type": "organization", "canonical_name": "Anthropic", "aliases": ["Anthropic"]},
]


def _signal(signal_id: str, title: str, description: str = ""):
    return {"signal_id": signal_id, "title": title, "description": description}


def _confirmed(links, signal_id):
    return [l for l in links if l["signal_id"] == signal_id]


def test_highest_confidence_candidate_wins_regardless_of_word_order():
    # "anthropc" and "anthrpic" each score 94.1 against "anthropic";
    # "anthorpic" only scores 88.9. Whichever order they appear in the
    # text, the kept match must be the highest-scoring one (94.1, fuzzy),
    # not whichever phrase the fuzzy loop happened to see first.
    forward = resolve_signal_entities(
        [_signal("s1", "anthorpic research update", "see also anthropc for details")], ANTHROPIC_ENTITY
    )
    backward = resolve_signal_entities(
        [_signal("s1", "anthropc research update", "see also anthorpic for details")], ANTHROPIC_ENTITY
    )
    for links in (forward, backward):
        matches = _confirmed(links, "s1")
        assert len(matches) == 1
        assert matches[0]["match_method"] == "fuzzy"
        assert matches[0]["confidence"] == round(94.11764705882352 / 100, 3)


def test_result_is_independent_of_entity_input_order():
    entities = load_seed_entities()
    signals = [_signal("s1", "OpenAI's ChatGPT uses GPT-4", "xAI's Grok competes with Gemini")]
    forward = resolve_signal_entities(signals, entities)
    backward = resolve_signal_entities(signals, list(reversed(entities)))
    assert {(l["entity_id"], l["match_method"], l["confidence"]) for l in forward} == {
        (l["entity_id"], l["match_method"], l["confidence"]) for l in backward
    }


def test_repeated_execution_is_deterministic():
    entities = load_seed_entities()
    signals = [_signal("s1", "Antropic and Qwen and beta and zeta and mega and grow discussed together")]
    results = [resolve_signal_entities(signals, entities) for _ in range(5)]
    canonical = {(l["entity_id"], l["match_method"], l["confidence"]) for l in results[0]}
    for other in results[1:]:
        assert {(l["entity_id"], l["match_method"], l["confidence"]) for l in other} == canonical


def test_generic_short_words_do_not_fuzzy_match_real_seed_entities():
    """"beta"/"meta", "zeta"/"meta", "grow"/"grok" all score exactly 75
    (the old CANDIDATE_THRESHOLD) purely from 4-letter edit distance,
    not real similarity -- none of these should produce any match
    against the real seed entity set."""
    entities = load_seed_entities()
    signals = [_signal("s1", "The beta and zeta releases", "This will grow the audience, we think")]
    links = resolve_signal_entities(signals, entities)
    assert _confirmed(links, "s1") == []


def test_candidate_tier_still_works_for_longer_near_miss_words():
    # "anthorpic" (88.9, 9 chars, above the short-string floor) should
    # still land as a reviewable "candidate", not be silently dropped
    # or silently promoted to "fuzzy".
    links = resolve_signal_entities([_signal("s1", "anthorpic news today")], ANTHROPIC_ENTITY)
    matches = _confirmed(links, "s1")
    assert len(matches) == 1
    assert matches[0]["match_method"] == "candidate"
    assert matches[0]["confidence"] < 0.90


def test_exact_alias_match_takes_precedence_over_a_fuzzy_near_miss_for_the_same_entity():
    links = resolve_signal_entities(
        [_signal("s1", "Anthropic ships an update", "some typo nearby: anthropc")], ANTHROPIC_ENTITY
    )
    matches = _confirmed(links, "s1")
    assert len(matches) == 1
    assert matches[0]["match_method"] == "alias"
    assert matches[0]["confidence"] == 1.0


def test_duplicate_alias_across_entities_resolves_deterministically():
    entities = [
        {"entity_id": "entity-a", "entity_type": "organization", "canonical_name": "A", "aliases": ["SharedName"]},
        {"entity_id": "entity-b", "entity_type": "organization", "canonical_name": "B", "aliases": ["SharedName"]},
    ]
    results = [resolve_signal_entities([_signal("s1", "SharedName announced something")], entities) for _ in range(3)]
    canonical = {l["entity_id"] for l in results[0]}
    assert len(canonical) == 1  # the index can only point a shared alias at one entity_id
    for other in results[1:]:
        assert {l["entity_id"] for l in other} == canonical
