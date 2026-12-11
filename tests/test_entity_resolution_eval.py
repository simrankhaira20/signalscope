"""Hand-labeled entity-resolution eval set with measured precision/recall
— not estimated, not asserted-and-forgotten. Each case is a short
title/description pair labeled by hand with the entity_id(s) a human
reader would say it's actually about, including true negatives (text
that mentions an AI-adjacent word but no tracked entity, or a near-miss
string that should NOT match) to catch false positives, not just recall.

Only "alias" and "fuzzy" matches count as confirmed predictions here,
consistent with how the rest of the app treats match_method ==
"candidate": kept for review, excluded from anything that claims
confidence (docs/data_model.md, processing/gold/build_gold.py's
_confirmed_links). This eval would silently lose value if candidate
matches were counted as hits — it's specifically measuring whether
*confirmed* resolution is precise, not whether the candidate queue is
big enough to paper over low precision.
"""
from __future__ import annotations

from processing.entity_resolution.resolve import load_seed_entities, resolve_signal_entities

# (signal_id, title, description, expected_entity_ids)
# expected_entity_ids is the set of entity_ids a human would say this
# text is genuinely about; an empty set is a true negative.
EVAL_CASES: list[tuple[str, str, str, set[str]]] = [
    ("e1", "OpenAI releases new reasoning model", "The model from OpenAI improves on math benchmarks.", {"org-openai"}),
    ("e2", "Anthropic launches Claude Opus update", "Claude now handles longer context windows.", {"org-anthropic", "model-claude"}),
    ("e3", "Meta open-sources Llama weights", "Llama is now available for commercial use.", {"org-meta", "model-llama"}),
    ("e4", "Google DeepMind ships Gemini 3", "Gemini adds native video understanding.", {"org-google-deepmind", "model-gemini"}),
    ("e5", "xAI's Grok gets a coding mode", "Grok can now write and execute Python.", {"org-xai", "model-grok"}),
    ("e6", "A new open source AI tool for scheduling meetings", "Nothing to do with any specific lab.", set()),
    ("e7", "Why artificial intelligence adoption is accelerating", "A general industry trend piece with no named entity.", set()),
    ("e8", "ChatGPT usage keeps climbing among students", "Students use ChatGPT for homework help.", {"product-chatgpt"}),
    ("e9", "DeepSeek releases a new open-weight model", "DeepSeek's latest release rivals larger labs.", {"org-deepseek"}),
    ("e10", "Qwen 3.5 benchmarks beat prior Alibaba releases", "Alibaba's Qwen team published new numbers.", {"model-qwen", "org-alibaba"}),
    ("e11", "GitHub Copilot adds a new autocomplete mode", "Copilot now supports more languages.", {"product-github-copilot"}),
    ("e12", "Cursor raises funding round", "The AI coding editor Cursor closed a new round.", {"product-cursor"}),
    ("e13", "LangChain ships a new agent framework update", "LangChain's new release focuses on tool calling.", {"technology-langchain"}),
    ("e14", "Perplexity adds a shopping assistant", "Perplexity's new feature helps with online shopping.", {"product-perplexity"}),
    ("e15", "Midjourney v7 improves photorealism", "Midjourney's latest version renders more realistic faces.", {"product-midjourney"}),
    ("e16", "Stability AI releases a new diffusion model", "Stability AI's model targets video generation.", {"org-stability-ai"}),
    ("e17", "Cohere focuses on enterprise retrieval", "Cohere's embeddings target enterprise search.", {"org-cohere"}),
    ("e18", "Sam Altman discusses compute scaling at a conference", "Altman spoke about future compute needs.", {"person-sam-altman"}),
    ("e19", "Yann LeCun criticizes current LLM architectures", "LeCun argues for a different research direction.", {"person-yann-lecun"}),
    ("e20", "Andrej Karpathy publishes a new tutorial", "Karpathy's tutorial covers transformer internals.", {"person-andrej-karpathy", "technology-transformer"}),
    ("e21", "A general post about machine learning careers", "Advice for breaking into ML roles.", set()),
    ("e22", "An unrelated post about gardening tips", "Nothing about AI at all.", set()),
    ("e23", "Amazon expands its AI chip lineup", "Amazon's custom silicon targets inference workloads.", {"org-amazon"}),
    ("e24", "Microsoft integrates Copilot across Office", "Microsoft's Copilot now spans the whole suite.", {"org-microsoft"}),
    ("e25", "Elon Musk comments on AI safety regulation", "Musk weighed in on proposed AI rules.", {"person-elon-musk"}),
]


def _confirmed_entity_ids(links: list[dict], signal_id: str) -> set[str]:
    return {
        link["entity_id"]
        for link in links
        if link["signal_id"] == signal_id and link["match_method"] in ("alias", "fuzzy")
    }


def _run_eval() -> tuple[float, float, int, int, int]:
    entities = load_seed_entities()
    signals = [
        {"signal_id": sid, "title": title, "description": desc}
        for sid, title, desc, _ in EVAL_CASES
    ]
    links = resolve_signal_entities(signals, entities)

    true_positives = 0
    false_positives = 0
    false_negatives = 0
    for sid, _, _, expected in EVAL_CASES:
        predicted = _confirmed_entity_ids(links, sid)
        true_positives += len(predicted & expected)
        false_positives += len(predicted - expected)
        false_negatives += len(expected - predicted)

    precision = true_positives / (true_positives + false_positives) if (true_positives + false_positives) else 1.0
    recall = true_positives / (true_positives + false_negatives) if (true_positives + false_negatives) else 1.0
    return precision, recall, true_positives, false_positives, false_negatives


def test_entity_resolution_eval_precision_and_recall():
    precision, recall, tp, fp, fn = _run_eval()
    # Measured at 1.000/1.000 against the current resolver + seed set
    # (see docs/implementation_plan.md) after fixing two real issues this
    # eval surfaced: an eval-labeling gap, and a genuinely ambiguous bare
    # "Copilot" alias that collided with Microsoft 365 Copilot (removed
    # from processing/entity_resolution/seed_entities.json, keeping only
    # the unambiguous "GitHub Copilot"). Thresholds are set a bit below
    # that so adding more seed entities later doesn't make this flaky on
    # the first new near-miss, while still catching a real regression.
    assert precision >= 0.90, f"precision regressed: {precision:.3f} (tp={tp} fp={fp})"
    assert recall >= 0.85, f"recall regressed: {recall:.3f} (tp={tp} fn={fn})"


def test_true_negatives_produce_no_confirmed_match():
    entities = load_seed_entities()
    negative_cases = [(sid, t, d) for sid, t, d, expected in EVAL_CASES if not expected]
    signals = [{"signal_id": sid, "title": t, "description": d} for sid, t, d in negative_cases]
    links = resolve_signal_entities(signals, entities)
    for sid, _, _ in negative_cases:
        confirmed = _confirmed_entity_ids(links, sid)
        assert confirmed == set(), f"{sid} should have no confirmed match, got {confirmed}"
