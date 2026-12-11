from processing.silver.metrics import extract_metrics


def _signal(source_id: str, source_item_id: str = "1", signal_id: str = "s1"):
    return {
        "signal_id": signal_id,
        "source_id": source_id,
        "source_item_id": source_item_id,
        "discovered_at": "2026-12-09T00:00:00+00:00",
    }


def test_extract_github_metrics():
    rows = extract_metrics(_signal("github"), {"stargazers_count": 10, "forks_count": 2, "open_issues_count": 1})
    names = {r["metric_name"]: r["metric_value"] for r in rows}
    assert names == {"stars": 10, "forks": 2, "open_issues": 1}


def test_extract_skips_missing_values():
    rows = extract_metrics(_signal("github"), {"stargazers_count": 10})
    names = {r["metric_name"] for r in rows}
    assert names == {"stars"}


def test_extract_unknown_source_returns_empty():
    rows = extract_metrics(_signal("gdelt"), {"anything": 1})
    assert rows == []


def test_extract_huggingface_metrics():
    rows = extract_metrics(_signal("huggingface"), {"downloads": 100, "likes": 5})
    names = {r["metric_name"]: r["metric_value"] for r in rows}
    assert names == {"downloads": 100, "likes": 5}
