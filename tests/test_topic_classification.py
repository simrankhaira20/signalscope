from processing.classification.topics import classify_signal, classify_signals


def _signal(signal_id: str, title: str, description: str = ""):
    return {"signal_id": signal_id, "title": title, "description": description}


def test_classifies_llm_topic():
    topics = classify_signal(_signal("s1", "New large language model released"))
    assert "LLMs" in topics


def test_multi_label_classification():
    topics = classify_signal(
        _signal("s1", "Open-source AI agent for code generation", "an agentic coding assistant")
    )
    assert "AI Agents" in topics
    assert "Open Source AI" in topics
    assert "AI Coding Tools" in topics


def test_no_match_returns_empty_list():
    topics = classify_signal(_signal("s1", "Local bakery wins award"))
    assert topics == []


def test_classify_signals_produces_rows_per_topic():
    signals = [_signal("s1", "AI safety and alignment research paper")]
    rows = classify_signals(signals)
    topic_names = {r["topic"] for r in rows}
    assert "AI Safety" in topic_names
    assert all(r["signal_id"] == "s1" for r in rows)
    assert all(r["confidence"] == 1.0 for r in rows)
