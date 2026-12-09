import json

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
