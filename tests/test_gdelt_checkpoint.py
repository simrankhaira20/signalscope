"""GdeltConnector.next_checkpoint's seen_urls dedup/trim logic, tested
in isolation from the network (GdeltConnector.fetch_since itself isn't
unit-tested here, consistent with how the other connectors' HTTP calls
are only exercised by actually running them — see tests/test_connector_base.py)."""
from __future__ import annotations

from ingestion.common.base import RawRecord, utc_now_iso
from ingestion.connectors.gdelt import GdeltConnector


def _record(url: str) -> RawRecord:
    return RawRecord(source_id="gdelt", source_item_id=url, fetched_at=utc_now_iso(), payload={})


def test_next_checkpoint_dedupes_and_preserves_order():
    connector = GdeltConnector()
    records = [_record("https://a"), _record("https://b"), _record("https://a")]

    checkpoint = connector.next_checkpoint({}, records)

    assert checkpoint["seen_urls"] == ["https://a", "https://b"]


def test_next_checkpoint_trim_is_deterministic_across_repeated_calls():
    """list(set(...))[-2000:] (the old implementation) depends on
    Python's hash-randomized set iteration order and can evict a
    different subset of URLs on every process restart. The ordered-list
    implementation must give the exact same trimmed result every time,
    independent of PYTHONHASHSEED."""
    connector = GdeltConnector()
    seed_urls = [f"https://example.com/{i}" for i in range(2500)]
    checkpoint = {"seen_urls": seed_urls}

    first = connector.next_checkpoint(checkpoint, [])["seen_urls"]
    second = connector.next_checkpoint(checkpoint, [])["seen_urls"]

    assert first == second == seed_urls[-2000:]


def test_next_checkpoint_keeps_most_recently_seen_urls_when_trimming():
    connector = GdeltConnector()
    checkpoint = {"seen_urls": [f"https://old/{i}" for i in range(2000)]}
    records = [_record("https://new/1"), _record("https://new/2")]

    trimmed = connector.next_checkpoint(checkpoint, records)["seen_urls"]

    assert len(trimmed) == 2000
    assert trimmed[-2:] == ["https://new/1", "https://new/2"]
    assert "https://old/0" not in trimmed  # evicted, oldest-first
