from processing.silver.normalize import normalize_record


def _record(source_id: str, source_item_id: str, payload: dict, fetched_at: str = "2026-12-09T00:00:00+00:00"):
    return {
        "source_id": source_id,
        "source_item_id": source_item_id,
        "fetched_at": fetched_at,
        "payload": payload,
        "_bronze_path": "data/bronze/fake/2026-12-09/000000.json",
    }


def test_normalize_gdelt_maps_core_fields():
    record = _record(
        "gdelt",
        "https://example.com/article",
        {
            "url": "https://example.com/article",
            "title": "OpenAI releases new model",
            "domain": "example.com",
            "seendate": "20261209T130000Z",
            "language": "English",
        },
    )
    signal = normalize_record("gdelt", record)
    assert signal["signal_type"] == "news"
    assert signal["url"] == "https://example.com/article"
    assert signal["author"] == "example.com"
    assert signal["published_at"] == "2026-12-09T13:00:00+00:00"
    assert signal["content_hash"]


def test_normalize_gdelt_handles_bad_date():
    record = _record("gdelt", "u1", {"url": "u1", "title": "t", "seendate": "not-a-date"})
    signal = normalize_record("gdelt", record)
    assert signal["published_at"] is None


def test_normalize_huggingface_maps_model_fields():
    record = _record(
        "huggingface",
        "openai/gpt-oss",
        {"id": "openai/gpt-oss", "pipeline_tag": "text-generation", "tags": ["pytorch"], "createdAt": "2026-01-01"},
    )
    signal = normalize_record("huggingface", record)
    assert signal["signal_type"] == "model"
    assert signal["author"] == "openai"
    assert signal["url"] == "https://huggingface.co/openai/gpt-oss"


def test_normalize_github_maps_repo_fields():
    record = _record(
        "github",
        "123",
        {
            "full_name": "acme/llm-tool",
            "description": "An LLM tool",
            "html_url": "https://github.com/acme/llm-tool",
            "owner": {"login": "acme"},
            "created_at": "2026-01-01T00:00:00Z",
            "language": "Python",
        },
    )
    signal = normalize_record("github", record)
    assert signal["signal_type"] == "repo"
    assert signal["author"] == "acme"
    assert signal["language"] == "Python"


def test_normalize_hackernews_maps_discussion_fields():
    record = _record(
        "hackernews",
        "42",
        {"title": "New AI agent framework", "by": "someone", "time": 1765296000},
    )
    signal = normalize_record("hackernews", record)
    assert signal["signal_type"] == "discussion"
    assert signal["url"] == "https://news.ycombinator.com/item?id=42"
    assert signal["author"] == "someone"


def test_normalize_unknown_source_raises():
    record = _record("unknown_source", "1", {})
    try:
        normalize_record("unknown_source", record)
        assert False, "expected ValueError"
    except ValueError:
        pass
