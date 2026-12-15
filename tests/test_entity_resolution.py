from processing.entity_resolution.resolve import resolve_signal_entities

TEST_ENTITIES = [
    {"entity_id": "org-openai", "entity_type": "organization", "canonical_name": "OpenAI", "aliases": ["OpenAI"]},
    {"entity_id": "product-chatgpt", "entity_type": "product", "canonical_name": "ChatGPT", "aliases": ["ChatGPT"]},
    {"entity_id": "model-gpt4", "entity_type": "model", "canonical_name": "GPT-4", "aliases": ["GPT-4", "GPT4"]},
]


def _signal(signal_id: str, title: str, description: str = ""):
    return {"signal_id": signal_id, "title": title, "description": description}


def test_exact_alias_match():
    signals = [_signal("s1", "OpenAI announces new product")]
    links = resolve_signal_entities(signals, TEST_ENTITIES)
    entity_ids = {l["entity_id"] for l in links}
    assert "org-openai" in entity_ids
    assert all(l["match_method"] == "alias" for l in links if l["entity_id"] == "org-openai")
    assert all(l["confidence"] == 1.0 for l in links if l["entity_id"] == "org-openai")


def test_openai_chatgpt_gpt4_stay_distinct_entities():
    """Never auto-merge distinct entities even when they co-occur constantly."""
    signals = [_signal("s1", "OpenAI's ChatGPT now uses GPT-4 under the hood")]
    links = resolve_signal_entities(signals, TEST_ENTITIES)
    entity_ids = {l["entity_id"] for l in links}
    assert entity_ids == {"org-openai", "product-chatgpt", "model-gpt4"}


def test_no_match_for_unrelated_text():
    signals = [_signal("s1", "A totally unrelated story about gardening")]
    links = resolve_signal_entities(signals, TEST_ENTITIES)
    assert links == []


def test_fuzzy_match_on_minor_misspelling():
    signals = [_signal("s1", "GPT4 model benchmark results")]
    links = resolve_signal_entities(signals, TEST_ENTITIES)
    entity_ids = {l["entity_id"] for l in links}
    assert "model-gpt4" in entity_ids


def test_low_confidence_matches_never_auto_confirmed():
    signals = [_signal("s1", "GPT4 model benchmark results")]
    links = resolve_signal_entities(signals, TEST_ENTITIES)
    for link in links:
        if link["match_method"] == "candidate":
            assert link["confidence"] < 0.9


def test_short_generic_word_does_not_fuzzy_match_short_alias():
    """Regression: "AI" was fuzzy-matching the short alias "xAI" purely
    from edit-distance-on-short-strings, flooding gold_entity_attention
    with false positives for every AI-related signal."""
    entities = [{"entity_id": "org-xai", "entity_type": "organization", "canonical_name": "xAI", "aliases": ["xAI"]}]
    signals = [_signal("s1", "New AI research paper published")]
    links = resolve_signal_entities(signals, entities)
    assert links == []


def test_an_entity_with_two_aliases_both_present_links_only_once():
    """Regression, found by a real duplicate-key warning in the Entity
    Explorer UI (not hypothesized): model-claude has aliases "Claude" and
    "Claude Sonnet". A signal whose text contains both literally produced
    two (signal_id, entity_id) links from the alias-matching loop -- one
    per matching alias string -- instead of one per matching entity.
    Verified against the real Silver output: 36 of 415 signal_entities
    rows were exact duplicates for exactly this reason (model-claude,
    model-llama, topic-ai-agents all affected), which inflated
    relationship "supporting signal" counts and duplicated rows in the
    Entity Explorer's related-signals list."""
    entities = [
        {
            "entity_id": "model-claude",
            "entity_type": "model",
            "canonical_name": "Claude",
            "aliases": ["Claude", "Claude Sonnet"],
        }
    ]
    signals = [_signal("s1", "Claude Sonnet is Anthropic's model", "Claude is widely used")]
    links = resolve_signal_entities(signals, entities)
    claude_links = [l for l in links if l["entity_id"] == "model-claude"]
    assert len(claude_links) == 1
