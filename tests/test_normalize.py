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


def test_signal_id_is_stable_across_repeated_normalization_runs():
    """Regression test: signal_id used to be a fresh uuid4() on every
    call, so every Airflow re-run of silver_normalization reassigned a
    new ID to every signal already in the corpus, breaking every
    downstream reference (signal_entities, signal_topics,
    signal_metrics_snapshots, duplicate_group_id, frontend deep links).
    The same (source_id, source_item_id) must always normalize to the
    same signal_id, independent of when it was fetched."""
    record = _record("github", "octocat/hello-world", {"full_name": "octocat/hello-world"})
    first = normalize_record("github", record)

    later_record = _record(
        "github", "octocat/hello-world", {"full_name": "octocat/hello-world"}, fetched_at="2027-01-01T00:00:00+00:00"
    )
    second = normalize_record("github", later_record)

    assert first["signal_id"] == second["signal_id"]


def test_signal_id_differs_across_sources_and_items():
    a = normalize_record("github", _record("github", "item-1", {"full_name": "a/a"}))
    b = normalize_record("github", _record("github", "item-2", {"full_name": "b/b"}))
    c = normalize_record("hackernews", _record("hackernews", "item-1", {"title": "t"}))
    assert len({a["signal_id"], b["signal_id"], c["signal_id"]}) == 3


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


def test_normalize_openalex_reconstructs_abstract_from_inverted_index():
    record = _record(
        "openalex",
        "https://openalex.org/W1",
        {
            "id": "https://openalex.org/W1",
            "title": "A Survey of Large Language Models",
            "publication_date": "2026-01-01",
            "authorships": [{"author": {"display_name": "Jane Doe"}}],
            "primary_location": {"landing_page_url": "https://doi.org/x"},
            "abstract_inverted_index": {"Large": [0], "language": [1], "models": [2]},
        },
    )
    signal = normalize_record("openalex", record)
    assert signal["signal_type"] == "paper"
    assert signal["description"] == "Large language models"
    assert signal["author"] == "Jane Doe"


def test_normalize_openalex_handles_missing_abstract():
    record = _record("openalex", "id1", {"title": "t", "abstract_inverted_index": None})
    signal = normalize_record("openalex", record)
    assert signal["description"] == ""


def test_normalize_arxiv_maps_paper_fields():
    record = _record(
        "arxiv",
        "http://arxiv.org/abs/1234.5678v1",
        {
            "id": "http://arxiv.org/abs/1234.5678v1",
            "title": "Transformers\nAll the Way Down",
            "summary": "We study\ntransformers.",
            "published": "2026-01-01T00:00:00Z",
            "authors": ["Alice", "Bob"],
            "link": "https://arxiv.org/abs/1234.5678v1",
        },
    )
    signal = normalize_record("arxiv", record)
    assert signal["signal_type"] == "paper"
    assert signal["title"] == "Transformers All the Way Down"
    assert signal["author"] == "Alice"


def test_normalize_bluesky_maps_social_post_fields():
    record = _record(
        "bluesky",
        "at://did:plc:abc/app.bsky.feed.post/xyz",
        {
            "author": {"handle": "someone.bsky.social"},
            "record": {"text": "New LLM just dropped", "createdAt": "2026-01-01T00:00:00Z", "langs": ["en"]},
        },
    )
    signal = normalize_record("bluesky", record)
    assert signal["signal_type"] == "social_post"
    assert signal["author"] == "someone.bsky.social"
    assert signal["url"] == "https://bsky.app/profile/someone.bsky.social/post/xyz"
    assert signal["language"] == "en"


def test_normalize_unknown_source_raises():
    record = _record("unknown_source", "1", {})
    try:
        normalize_record("unknown_source", record)
        assert False, "expected ValueError"
    except ValueError:
        pass
