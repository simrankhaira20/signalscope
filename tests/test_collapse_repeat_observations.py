"""Regression test for a bug surfaced by fixing signal_id to be
deterministic (see test_normalize.py): a connector re-fetching the same
(source_id, source_item_id) across separate ingestion runs now normalizes
to the same signal_id every time, so run_normalization() must collapse
those repeat observations to one row before dedup and before Gold/entity
resolution treat signal_id as a primary key. Caught via a real
pandas.DataFrame.set_index("signal_id") ValueError on actual ingested
data, not hypothesized."""
from processing.silver.pipeline import _collapse_repeat_observations


def test_keeps_latest_observation_per_signal_id():
    signals = [
        {"signal_id": "s1", "discovered_at": "2026-12-11T05:00:00+00:00", "title": "old"},
        {"signal_id": "s1", "discovered_at": "2026-12-11T06:00:00+00:00", "title": "new"},
        {"signal_id": "s2", "discovered_at": "2026-12-11T05:30:00+00:00", "title": "only"},
    ]
    bronze = [{"payload": {"v": i}} for i in range(len(signals))]

    kept_signals, kept_bronze = _collapse_repeat_observations(signals, bronze)

    assert len(kept_signals) == 2
    by_id = {s["signal_id"]: s for s in kept_signals}
    assert by_id["s1"]["title"] == "new"
    # the paired bronze record must be the one matching the kept observation
    kept_s1_index = kept_signals.index(by_id["s1"])
    assert kept_bronze[kept_s1_index]["payload"]["v"] == 1


def test_no_repeats_is_a_no_op():
    signals = [
        {"signal_id": "s1", "discovered_at": "2026-12-11T05:00:00+00:00"},
        {"signal_id": "s2", "discovered_at": "2026-12-11T05:30:00+00:00"},
    ]
    bronze = [{"payload": {}}, {"payload": {}}]
    kept_signals, kept_bronze = _collapse_repeat_observations(signals, bronze)
    assert len(kept_signals) == 2
    assert len(kept_bronze) == 2
