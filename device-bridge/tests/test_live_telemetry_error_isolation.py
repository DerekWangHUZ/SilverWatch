from device_bridge.live_engine import LiveBridge

from live_helpers import LinkSink, run_bridge, status_packet, tel_packet


def test_telemetry_sink_failure_does_not_break_run(tmp_path):
    sink = LinkSink(fail_endpoints=("/telemetry",))
    bridge = LiveBridge(
        sink,
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    frames = [(1000 + index * 20, index, 0, 0) for index in range(10)]

    stats = run_bridge(bridge, [status_packet(), tel_packet(42, 0, frames)])

    assert stats.telemetry_batches == 1
    assert stats.telemetry_dropped == 2
    assert stats.status_received == 1
    bridge.close()
