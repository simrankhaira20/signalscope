import json
import os

from ingestion.common import base


class _FakeConnector(base.Connector):
    source_id = "fake"

    def __init__(self, records):
        self._records = records

    def fetch_since(self, checkpoint):
        return self._records

    def next_checkpoint(self, checkpoint, records):
        return {"n": checkpoint.get("n", 0) + len(records)}


def test_checkpoint_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "CHECKPOINT_ROOT", tmp_path)
    base.write_checkpoint("fake", {"a": 1})
    assert base.read_checkpoint("fake") == {"a": 1}


def test_checkpoint_missing_returns_empty_dict(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "CHECKPOINT_ROOT", tmp_path)
    assert base.read_checkpoint("does-not-exist") == {}


def test_run_isolates_fetch_failures():
    class _FailingConnector(base.Connector):
        source_id = "failing"

        def fetch_since(self, checkpoint):
            raise base.ConnectorError("boom")

        def next_checkpoint(self, checkpoint, records):
            return {}

    result = _FailingConnector().run()
    assert result["status"] == "failed"
    assert "boom" in result["error"]


def test_run_success_writes_bronze_and_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "CHECKPOINT_ROOT", tmp_path / "checkpoints")
    monkeypatch.setattr(base, "BRONZE_ROOT", tmp_path / "bronze")

    record = base.RawRecord(
        source_id="fake", source_item_id="1", fetched_at=base.utc_now_iso(), payload={"x": 1}
    )
    connector = _FakeConnector([record])
    result = connector.run()

    assert result["status"] == "success"
    assert result["records_fetched"] == 1
    bronze_path = tmp_path / "bronze"
    written_files = list(bronze_path.rglob("*.json"))
    assert len(written_files) == 1
    assert json.loads(written_files[0].read_text())[0]["source_item_id"] == "1"

    checkpoint = base.read_checkpoint("fake")
    assert checkpoint == {"n": 1}


def test_run_with_zero_records_does_not_write_bronze_but_updates_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "CHECKPOINT_ROOT", tmp_path / "checkpoints")
    monkeypatch.setattr(base, "BRONZE_ROOT", tmp_path / "bronze")

    connector = _FakeConnector([])
    result = connector.run()
    assert result["status"] == "success"
    assert result["records_fetched"] == 0
    assert result["bronze_path"] is None
    assert not (tmp_path / "bronze").exists()


def _one_record(source_id: str = "fake") -> base.RawRecord:
    return base.RawRecord(source_id=source_id, source_item_id="1", fetched_at=base.utc_now_iso(), payload={"x": 1})


def test_run_isolates_bronze_write_failures_and_never_reports_success(tmp_path, monkeypatch):
    """A Bronze persistence failure (disk full, permission error, etc.)
    must not crash run() (the whole ingestion script would otherwise
    take down every other connector with it) and must never be reported
    as a successful run."""
    monkeypatch.setattr(base, "CHECKPOINT_ROOT", tmp_path / "checkpoints")
    monkeypatch.setattr(base, "BRONZE_ROOT", tmp_path / "bronze")

    connector = _FakeConnector([_one_record()])
    monkeypatch.setattr(
        connector, "write_bronze", lambda records: (_ for _ in ()).throw(OSError("disk full"))
    )

    result = connector.run()

    assert result["status"] == "failed"
    assert result["stage"] == "bronze_write"
    assert "disk full" in result["error"]
    # Fetched records are reported even though they weren't persisted,
    # for diagnostics -- but records_fetched alone is not "success".
    assert result["records_fetched"] == 1


def test_bronze_write_failure_does_not_advance_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "CHECKPOINT_ROOT", tmp_path / "checkpoints")
    monkeypatch.setattr(base, "BRONZE_ROOT", tmp_path / "bronze")
    base.write_checkpoint("fake", {"n": 5})

    connector = _FakeConnector([_one_record()])
    monkeypatch.setattr(
        connector, "write_bronze", lambda records: (_ for _ in ()).throw(OSError("disk full"))
    )
    connector.run()

    # The checkpoint must be exactly what it was before this failed run
    # -- a retry must be able to fetch and persist the same records
    # again, not skip past them because the checkpoint silently moved.
    assert base.read_checkpoint("fake") == {"n": 5}


def test_run_isolates_checkpoint_write_failures_but_bronze_is_already_safe(tmp_path, monkeypatch):
    """If Bronze persisted successfully but the checkpoint write then
    fails, the run must still be reported as failed (so the caller
    knows to retry / investigate) but the already-durable Bronze file
    must be reported back, since no data was actually lost."""
    monkeypatch.setattr(base, "CHECKPOINT_ROOT", tmp_path / "checkpoints")
    monkeypatch.setattr(base, "BRONZE_ROOT", tmp_path / "bronze")

    connector = _FakeConnector([_one_record()])
    monkeypatch.setattr(
        base, "write_checkpoint", lambda source_id, checkpoint: (_ for _ in ()).throw(OSError("read-only fs"))
    )

    result = connector.run()

    assert result["status"] == "failed"
    assert result["stage"] == "checkpoint_write"
    assert result["bronze_path"] is not None
    written_files = list((tmp_path / "bronze").rglob("*.json"))
    assert len(written_files) == 1


def test_retry_after_bronze_failure_succeeds_and_does_not_lose_records(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "CHECKPOINT_ROOT", tmp_path / "checkpoints")
    monkeypatch.setattr(base, "BRONZE_ROOT", tmp_path / "bronze")

    connector = _FakeConnector([_one_record()])
    real_write_bronze = connector.write_bronze
    monkeypatch.setattr(
        connector, "write_bronze", lambda records: (_ for _ in ()).throw(OSError("transient"))
    )
    first = connector.run()
    assert first["status"] == "failed"
    assert base.read_checkpoint("fake") == {}

    # Retry with the transient failure gone (as a real retry would be).
    monkeypatch.setattr(connector, "write_bronze", real_write_bronze)
    second = connector.run()

    assert second["status"] == "success"
    assert second["records_fetched"] == 1
    assert base.read_checkpoint("fake") == {"n": 1}
    written_files = list((tmp_path / "bronze").rglob("*.json"))
    assert len(written_files) == 1


def test_checkpoint_write_is_atomic_and_never_leaves_a_torn_file(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "CHECKPOINT_ROOT", tmp_path)
    base.write_checkpoint("fake", {"n": 1})

    original_fdopen = os.fdopen

    def _crash_after_partial_write(fd, mode):
        f = original_fdopen(fd, mode)
        f.write('{"n": "THIS WOULD BE A TORN')  # simulate a crash mid-write
        f.flush()
        os.fsync(f.fileno())
        raise OSError("simulated crash mid-write")

    monkeypatch.setattr(os, "fdopen", _crash_after_partial_write)
    try:
        base.write_checkpoint("fake", {"n": 2})
    except OSError:
        pass

    # The previous, complete checkpoint must still be exactly as it was
    # -- never replaced by a half-written file -- and no stray .tmp file
    # should be left behind in the checkpoint directory.
    assert base.read_checkpoint("fake") == {"n": 1}
    assert list(tmp_path.glob("*.tmp")) == []


def test_corrupt_checkpoint_file_is_treated_as_no_checkpoint_rather_than_crashing(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "CHECKPOINT_ROOT", tmp_path)
    (tmp_path / "fake.json").write_text("{not valid json")

    assert base.read_checkpoint("fake") == {}


def test_existing_checkpoint_file_format_is_still_readable(tmp_path, monkeypatch):
    """A checkpoint file written by the pre-atomic-write code (a plain
    path.write_text(json.dumps(...))) is byte-for-byte the same format
    this still writes -- compatibility is about content, not the
    temp-file mechanics used to get it there safely."""
    monkeypatch.setattr(base, "CHECKPOINT_ROOT", tmp_path)
    (tmp_path / "fake.json").write_text(json.dumps({"last_published_seen": "2026-01-01", "last_run_at": "x"}))

    assert base.read_checkpoint("fake") == {"last_published_seen": "2026-01-01", "last_run_at": "x"}

    # And writing through the new path produces a file read_checkpoint
    # (and any external tooling expecting plain JSON) can still read.
    base.write_checkpoint("fake", {"a": 1})
    assert json.loads((tmp_path / "fake.json").read_text()) == {"a": 1}
