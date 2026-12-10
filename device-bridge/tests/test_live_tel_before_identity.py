from device_bridge.live_engine import LiveBridge

from live_helpers import LinkSink, run_bridge, status_packet, tel_packet


def test_telemetry_before_status_is_buffered_until_identity(tmp_path):
    sink = LinkSink()
    bridge = LiveBridge(
        sink,
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    frames = [(1000 + index * 20, index, 0, 0) for index in range(10)]

    run_bridge(bridge, [tel_packet(42, 0, frames), status_packet()])

    assert len(sink.telemetry) == 2
    assert bridge._telemetry_buffer == []
    assert bridge.outbox.dead_letter_count() == 0
    assert bridge.stats.telemetry_dropped == 0
    bridge.close()
