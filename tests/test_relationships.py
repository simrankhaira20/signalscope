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


def test_cooccurrence_on_news_signal_with_org_is_org_announces():
    signal_entities = [
        {"signal_id": "s1", "entity_id": "org-openai", "confidence": 1.0, "match_method": "alias"},
        {"signal_id": "s1", "entity_id": "product-chatgpt", "confidence": 1.0, "match_method": "alias"},
    ]
    signals_by_id = {"s1": {"source_id": "gdelt"}}
    rels = derive_relationships_from_cooccurrence(signal_entities, signals_by_id, ENTITIES_BY_ID)
    assert rels[0]["relationship_type"] == "org_announces"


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
