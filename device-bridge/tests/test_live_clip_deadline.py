from device_bridge.live_engine import CLIP_DEADLINE_MS, LiveBridge

from live_helpers import LinkSink


def test_clip_deadline_compares_monotonic_seconds(tmp_path):
    bridge = LiveBridge(
        LinkSink(),
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    now = [100.0]
    bridge._clock = lambda: now[0]
    bridge._pending_clips = [{
        "event_id": "bs-test:42:1",
        "impact_ts_ms": 1000,
        "confirm_ts_ms": 2000,
        "boot_id": 42,
        "queued_at": 100.0,
    }]

    now[0] = 100.0 + CLIP_DEADLINE_MS / 1000 - 1
    bridge._expire_pending_clips()
    assert len(bridge._pending_clips) == 1
    assert bridge.outbox.dead_letter_count() == 0

    now[0] = 100.0 + CLIP_DEADLINE_MS / 1000 + 1
    bridge._expire_pending_clips()
    assert bridge._pending_clips == []
    assert bridge.outbox.dead_letter_count() == 1
    bridge.close()
