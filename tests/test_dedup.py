from processing.deduplication.dedup import assign_duplicate_groups


def test_identical_content_hash_grouped_but_not_deleted():
    signals = [
        {"signal_id": "a", "content_hash": "same", "discovered_at": "2026-12-09T01:00:00+00:00"},
        {"signal_id": "b", "content_hash": "same", "discovered_at": "2026-12-09T02:00:00+00:00"},
        {"signal_id": "c", "content_hash": "different", "discovered_at": "2026-12-09T01:30:00+00:00"},
    ]
    result = assign_duplicate_groups(signals)
    # all three rows survive — dedup flags, never deletes
    assert len(result) == 3

    by_id = {s["signal_id"]: s for s in result}
    assert by_id["a"]["duplicate_group_id"] == by_id["b"]["duplicate_group_id"]
    assert by_id["a"]["is_primary"] is True
    assert by_id["b"]["is_primary"] is False
    assert by_id["c"]["is_primary"] is True
    assert by_id["c"]["duplicate_group_id"] != by_id["a"]["duplicate_group_id"]


def test_earliest_discovered_is_primary_regardless_of_input_order():
    signals = [
        {"signal_id": "later", "content_hash": "x", "discovered_at": "2026-12-09T05:00:00+00:00"},
        {"signal_id": "earlier", "content_hash": "x", "discovered_at": "2026-12-09T01:00:00+00:00"},
    ]
    result = assign_duplicate_groups(signals)
    by_id = {s["signal_id"]: s for s in result}
    assert by_id["earlier"]["is_primary"] is True
    assert by_id["later"]["is_primary"] is False


def test_independent_signals_not_merged():
    signals = [
        {"signal_id": "a", "content_hash": "hash1", "discovered_at": "t1"},
        {"signal_id": "b", "content_hash": "hash2", "discovered_at": "t2"},
    ]
    result = assign_duplicate_groups(signals)
    assert len(result) == 2
    assert result[0]["duplicate_group_id"] != result[1]["duplicate_group_id"]
