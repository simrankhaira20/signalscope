from processing.entity_resolution.relationships import (
    build_relationships,
    derive_relationships_from_cooccurrence,
    load_seed_relationships,
)

ENTITIES_BY_ID = {
    "org-openai": {"entity_type": "organization"},
    "model-gpt-4": {"entity_type": "model"},
    "product-chatgpt": {"entity_type": "product"},
}


def test_seed_relationships_load_with_defaults():
    seeds = load_seed_relationships()
    assert len(seeds) > 0
    for row in seeds:
        assert row["evidence_signal_id"] is None
        assert row["confidence"] == 1.0
        assert row["from_entity_id"] and row["to_entity_id"]


def test_cooccurrence_on_github_signal_is_model_has_repo():
    signal_entities = [
        {"signal_id": "s1", "entity_id": "org-openai", "confidence": 1.0, "match_method": "alias"},
        {"signal_id": "s1", "entity_id": "model-gpt-4", "confidence": 0.95, "match_method": "fuzzy"},
    ]
    signals_by_id = {"s1": {"source_id": "github"}}
    rels = derive_relationships_from_cooccurrence(signal_entities, signals_by_id, ENTITIES_BY_ID)
    assert len(rels) == 1
    assert rels[0]["relationship_type"] == "model_has_repo"
    assert rels[0]["evidence_signal_id"] == "s1"


def test_cooccurrence_on_news_signal_is_never_labeled_as_an_announcement():
    """Regression: co-occurrence in a news/HN story used to be labeled
    "org_announces" purely from an org-type entity being present. Two
    entities appearing in the same news digest doesn't establish that
    either one announced anything -- that's an unjustified inference
    from mere co-occurrence, so this must stay the neutral
    "related_signal" label."""
    signal_entities = [
        {"signal_id": "s1", "entity_id": "org-openai", "confidence": 1.0, "match_method": "alias"},
        {"signal_id": "s1", "entity_id": "product-chatgpt", "confidence": 1.0, "match_method": "alias"},
    ]
    signals_by_id = {"s1": {"source_id": "gdelt"}}
    rels = derive_relationships_from_cooccurrence(signal_entities, signals_by_id, ENTITIES_BY_ID)
    assert rels[0]["relationship_type"] == "related_signal"


def test_cooccurrence_with_an_unconfirmed_org_model_pair_is_not_promoted_to_model_has_repo():
    """Regression: a GitHub repo that mentions a model and some other
    org together (e.g. a "running Llama on Azure" repo mentioning
    Llama and Microsoft) used to be recorded as "model_has_repo" --
    implying Microsoft owns/published Llama -- purely from an
    (model-type, organization-type) pair co-occurring on a GitHub
    signal, with no check that this specific org actually produced
    this specific model. org-microsoft/model-gpt-4 is not a known
    producer pair in seed_relationships.json, so this must fall back
    to the neutral "related_signal" label rather than asserting
    ownership that was never established."""
    signal_entities = [
        {"signal_id": "s1", "entity_id": "org-microsoft", "confidence": 1.0, "match_method": "alias"},
        {"signal_id": "s1", "entity_id": "model-gpt-4", "confidence": 1.0, "match_method": "alias"},
    ]
    entities_by_id = {**ENTITIES_BY_ID, "org-microsoft": {"entity_type": "organization"}}
    signals_by_id = {"s1": {"source_id": "github"}}
    rels = derive_relationships_from_cooccurrence(signal_entities, signals_by_id, entities_by_id)
    assert len(rels) == 1
    assert rels[0]["relationship_type"] == "related_signal"


def test_candidate_matches_excluded_from_evidence():
    signal_entities = [
        {"signal_id": "s1", "entity_id": "org-openai", "confidence": 1.0, "match_method": "alias"},
        {"signal_id": "s1", "entity_id": "model-gpt-4", "confidence": 0.8, "match_method": "candidate"},
    ]
    signals_by_id = {"s1": {"source_id": "github"}}
    rels = derive_relationships_from_cooccurrence(signal_entities, signals_by_id, ENTITIES_BY_ID)
    assert rels == []


def test_single_entity_signal_produces_no_relationship():
    signal_entities = [{"signal_id": "s1", "entity_id": "org-openai", "confidence": 1.0, "match_method": "alias"}]
    rels = derive_relationships_from_cooccurrence(signal_entities, {"s1": {"source_id": "github"}}, ENTITIES_BY_ID)
    assert rels == []


def test_build_relationships_combines_seed_and_derived():
    signal_entities = [
        {"signal_id": "s1", "entity_id": "org-openai", "confidence": 1.0, "match_method": "alias"},
        {"signal_id": "s1", "entity_id": "model-gpt-4", "confidence": 1.0, "match_method": "alias"},
    ]
    all_rels = build_relationships(signal_entities, {"s1": {"source_id": "github"}}, ENTITIES_BY_ID)
    seed_count = len(load_seed_relationships())
    assert len(all_rels) == seed_count + 1
