import json
from pathlib import Path

from device_bridge.ingest_client import RecordingSink
from device_bridge.outbox import Outbox
from device_bridge.replay_engine import ReplayEngine


DATA_DIR = Path(__file__).resolve().parent.parent.parent / "firmware" / "base_station" / "tools" / "offline_test" / "data"


def _run(csv_name, **kwargs):
    engine = ReplayEngine(str(DATA_DIR / csv_name), device_id="bs-replay01", boot_id=42)
    sink = RecordingSink()
    result = engine.run(sink, **kwargs)
    return engine, sink, result


def test_default_boot_id_is_monotonic_epoch(monkeypatch):
    monkeypatch.setattr("device_bridge.replay_engine.time.time", lambda: 1_765_368_000)
    engine = ReplayEngine(str(DATA_DIR / "fall_lying.csv"), device_id="bs-replay01")
    assert engine.boot_id == 1_765_368_000


def test_replay_fall_lying_online():
    engine, sink, result = _run("fall_lying.csv", wall_start=__import__("datetime").datetime(2026, 12, 3, 10, 0, 0))
    assert result.event_count >= 2
    types = [env["body"]["type"] for env in sink.events[0]["items"]]
    assert "fall.suspected" in types
    assert "fall.confirmed" in types
    assert len(sink.telemetry) > 0
    assert len(sink.clips) == 1
    assert result.clip_count == 1


def test_replay_fall_getup_online():
    engine, sink, result = _run("fall_getup.csv")
    types = [env["body"]["type"] for env in sink.events[0]["items"]]
    assert "fall.cancelled" in types or "fall.confirmed" in types


def test_replay_bump_walk_sit_no_false_alarm():
    engine, sink, result = _run("bump_walk_sit.csv")
    types = [env["body"]["type"] for env in sink.events[0]["items"]]
    assert "fall.cancelled" in types
    assert "fall.confirmed" not in types
    assert result.clip_count == 0


def test_replay_outage_outbox_order(tmp_path):
    db = tmp_path / "outbox.db"
    engine, sink, result = _run("fall_lying.csv", simulate_outage=True, outbox=Outbox(db))
    assert result.outbox_pending > 0
    outbox = Outbox(db)
    items = outbox.pending()
    event_seq = [i.evt_seq for i in items if i.priority == 0]
    assert event_seq == sorted(event_seq)
    priorities = [i.priority for i in items]
    assert priorities == sorted(priorities)
    outbox.close()


def test_replay_schema_shape():
    engine, sink, result = _run("fall_lying.csv")
    envelope = sink.events[0]["items"][0]
    assert envelope["v"] == 1
    assert envelope["kind"] == "event"
    assert envelope["device_id"] == "bs-replay01"
    assert envelope["boot_id"] == 42
    assert envelope["source"] == "replay"
    assert envelope["time_quality"] == "estimated"
    assert envelope["body"]["replayed_after_outage"] is False
    assert envelope["body"]["event_id"].startswith("bs-replay01:42:")
