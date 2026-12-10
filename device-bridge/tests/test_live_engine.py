import json
import socket
import struct
import time
from datetime import timedelta, timezone

from device_bridge.live_engine import LiveBridge


TZ_CN = timezone(timedelta(hours=8))


class RecordingSink:
    def __init__(self, fail=False, duplicate=False, reject=False):
        self.sent = []
        self.fail_count = 0
        self.fail = fail
        self.duplicate = duplicate
        self.reject = reject

    def send(self, endpoint, payload):
        if self.fail:
            self.fail_count += 1
            raise RuntimeError("cloud unavailable")
        self.sent.append((endpoint, payload))
        if endpoint.endswith("/events"):
            event_ids = [item["body"]["event_id"] for item in payload["items"]]
            if self.reject:
                return {
                    "accepted": [],
                    "duplicates": [],
                    "rejected": [{
                        "event_id": event_ids[0],
                        "code": "SCHEMA_VIOLATION",
                        "reason": "rejected",
                    }],
                    "server_time": "",
                }
            if self.duplicate:
                return {"accepted": [], "duplicates": event_ids, "rejected": [], "server_time": ""}
            return {"accepted": event_ids, "duplicates": [], "rejected": [], "server_time": ""}
        return {}

    @property
    def events(self):
        return [payload for endpoint, payload in self.sent if endpoint.endswith("/events")]

    @property
    def telemetry(self):
        return [payload for endpoint, payload in self.sent if endpoint.endswith("/telemetry")]

    @property
    def clips(self):
        return [payload for endpoint, payload in self.sent if endpoint.endswith("/clips")]


def _raw18(seq, acc=(0, 0, 2048)):
    packet = bytearray(18)
    packet[0] = 0xAA
    packet[1] = 0x55
    struct.pack_into("<H", packet, 2, seq)
    struct.pack_into("<hhh", packet, 4, *acc)
    checksum = 0
    for byte in packet[2:16]:
        checksum ^= byte
    packet[16] = checksum
    packet[17] = 0x0D
    return bytes(packet)


def _tel_packet(boot_id, batch_seq, frames):
    header = struct.pack("<2sBBIHBB", b"SW", 1, 0x10, boot_id, batch_seq, len(frames), 0)
    body = b"".join(
        struct.pack("<IBI18s", ts, state, csi, _raw18(seq))
        for ts, seq, state, csi in frames
    )
    return header + body


def _status_packet(device_id="bs-test", boot_id=42, ts=1000):
    return json.dumps({
        "v": 1,
        "t": "status",
        "device_id": device_id,
        "boot_id": boot_id,
        "device_ts_ms": ts,
        "body": {
            "uptime_ms": ts,
            "state": "idle",
            "wearable_link": True,
            "frames_ok": 50,
            "frames_bad": 0,
            "oled_ok": True,
            "sd_ok": True,
            "sd_drop": 0,
            "csi_mode": "stub",
        },
    }).encode()


def _event_packet(event_id, evt_seq, event_type, ts, payload):
    return json.dumps({
        "v": 1,
        "t": "evt",
        "device_id": "bs-test",
        "boot_id": 42,
        "device_ts_ms": ts,
        "body": {
            "event_id": event_id,
            "evt_seq": evt_seq,
            "type": event_type,
            "replayed_after_outage": False,
            "payload": payload,
        },
    }).encode()


def _run_bridge(bridge, packets, duration=0.1):
    station = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    station.bind(("127.0.0.1", 0))
    station_address = station.getsockname()
    bridge._station_address = station_address
    bridge._socket.settimeout(0.01)

    for packet in packets:
        station.sendto(packet, bridge.local_address)
    result = bridge.run(max_duration_s=duration)
    station.close()
    return result


def test_live_bridge_forwards_status_and_acks_event(tmp_path):
    sink = RecordingSink()
    bridge = LiveBridge(
        sink,
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    event = _event_packet("bs-test:42:1", 1, "fall.confirmed", 2000, {
        "from_state": "fall_pending",
        "impact_ts_ms": 1000,
        "confirm_ts_ms": 2000,
        "confirm_latency_ms": 1000,
        "peak_acc_g": 3.2,
        "still_window_ms": 1500,
        "still_duration_ms": 1500,
        "posture_gate": {"status": "disabled", "angle_deg": None},
        "csi": {"mode": "stub", "judge_enabled": False, "variance": 0},
        "local_snapshot": {"triggered": True, "storage": "wearable_psram_only"},
    })
    stats = _run_bridge(bridge, [_status_packet(), event])
    assert bridge.device_id == "bs-test"
    assert bridge.boot_id == 42
    assert stats.status_received == 1
    assert stats.events_received == 1
    assert stats.events_acked == 1
    assert sink.sent[0][0] == "/api/v1/ingest/heartbeats"
    assert sink.sent[1][0] == "/api/v1/ingest/events"
    assert sink.sent[1][1]["items"][0]["time_quality"] == "anchored"
    assert sink.sent[1][1]["items"][0]["source"] == "live"
    bridge.close()


def test_live_bridge_rejected_event_is_dead_lettered_and_not_acked(tmp_path):
    sink = RecordingSink(reject=True)
    bridge = LiveBridge(
        sink,
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    _run_bridge(bridge, [_status_packet(), _event_packet(
        "bs-test:42:1", 1, "wearable.link_lost", 3000,
        {"last_seq": 10, "outage_ms": 3000, "alarm_locked": False},
    )])
    assert bridge.stats.events_acked == 0
    assert bridge.outbox.dead_letter_count() == 1
    assert bridge.outbox.pending_count() == 0
    bridge.close()


def test_live_bridge_recovers_outbox_and_acks_duplicate(tmp_path):
    sink = RecordingSink(fail=True)
    bridge = LiveBridge(
        sink,
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    station = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    station.bind(("127.0.0.1", 0))
    bridge._station_address = station.getsockname()
    station.sendto(_status_packet(), bridge.local_address)
    bridge.run(max_duration_s=0.05)
    assert bridge.outbox.pending_count() == 1

    sink.fail = False
    bridge._drain_outbox()
    assert bridge.outbox.pending_count() == 0
    assert sink.sent
    station.close()
    bridge.close()


def test_live_bridge_marks_outbox_replayed_event(tmp_path):
    sink = RecordingSink(fail=True)
    bridge = LiveBridge(
        sink,
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    station = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    station.bind(("127.0.0.1", 0))
    bridge._station_address = station.getsockname()
    station.sendto(_event_packet(
        "bs-test:42:1", 1, "wearable.link_lost", 3000,
        {"last_seq": 10, "outage_ms": 3000, "alarm_locked": False},
    ), bridge.local_address)
    bridge.run(max_duration_s=0.05)
    queued = bridge.outbox.pending()[0]
    payload = json.loads(queued.payload_json)
    assert payload["items"][0]["body"]["replayed_after_outage"] is True
    station.close()
    bridge.close()


def test_live_bridge_decodes_telemetry_and_queues_clip(tmp_path):
    sink = RecordingSink()
    bridge = LiveBridge(
        sink,
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    frames = [(1000 + index * 20, index, 0, 0) for index in range(10)]
    packet = _tel_packet(42, 0, frames)
    stats = _run_bridge(bridge, [_status_packet(), packet], duration=0.1)
    assert stats.telemetry_batches == 1
    assert len(bridge._frames) == 10
    assert sink.telemetry
    assert sink.telemetry[0]["body"]["dt_ms"] == 100
    assert len(sink.telemetry[0]["body"]["points"]) == 1
    bridge.close()


def test_live_bridge_queues_on_cloud_failure(tmp_path):
    sink = RecordingSink(fail=True)
    bridge = LiveBridge(
        sink,
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    stats = _run_bridge(bridge, [_status_packet()], duration=0.1)
    assert stats.outbox_pending == 1
    assert bridge.outbox.pending_count() == 1
    bridge.close()


def test_live_bridge_handles_cross_packet_telemetry(tmp_path):
    sink = RecordingSink()
    bridge = LiveBridge(
        sink,
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    first = _tel_packet(42, 0, [(1000 + index * 20, index, 0, 0) for index in range(3)])
    second = _tel_packet(42, 1, [(1060 + index * 20, 3 + index, 0, 0) for index in range(2)])
    _run_bridge(bridge, [_status_packet(), first, second], duration=0.1)
    assert len(sink.telemetry) == 1
    assert len(bridge._telemetry_buffer) == 0
    bridge.close()


def test_live_bridge_drains_short_bucket_after_timestamp_jitter(tmp_path):
    sink = RecordingSink()
    bridge = LiveBridge(
        sink,
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    # 60ms 抖动让首个 100ms 窗口只有 4 帧；旧实现会永久卡住缓冲头。
    timestamps = [1000, 1019, 1039, 1059, 1119, 1141, 1165, 1179, 1200, 1220]
    packet = _tel_packet(42, 0, [(ts, index, 0, 0) for index, ts in enumerate(timestamps)])
    _run_bridge(bridge, [_status_packet(), packet], duration=0.1)
    assert sink.telemetry
    assert len(bridge._telemetry_buffer) < 5
    bridge.close()


def test_live_bridge_clip_not_counted_on_cloud_failure(tmp_path):
    sink = RecordingSink(fail=True)
    bridge = LiveBridge(
        sink,
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    bridge.device_id = "bs-test"
    frames = [(1000 + index * 20, index, 0, 0) for index in range(602)]
    from device_bridge.csv_loader import Frame
    bridge._frames.extend(Frame(ts, seq, (0, 0, 2048), (0, 0, 0)) for ts, seq, _, _ in frames)
    bridge._send_clip({
        "event_id": "event",
        "impact_ts_ms": 1000,
        "confirm_ts_ms": 2000,
        "boot_id": 42,
        "queued_at": bridge._clock(),
    })
    assert sink.fail_count == 1
    assert bridge.stats.clips_sent == 0
    assert bridge.outbox.pending_count() == 1
    bridge.close()


def test_live_bridge_clip_sequence_gap_is_dead_lettered(tmp_path):
    sink = RecordingSink()
    bridge = LiveBridge(
        sink,
        station_address=("127.0.0.1", 1),
        bind_address=("127.0.0.1", 0),
        outbox_path=tmp_path / "outbox.db",
        hello_interval_s=10,
    )
    from device_bridge.csv_loader import Frame
    frames = [(1000 + index * 20, index, 0, 0) for index in range(600)]
    frames[300] = (7000, 999, 0, 0)
    bridge._frames.extend(Frame(ts, seq, (0, 0, 2048), (0, 0, 0)) for ts, seq, _, _ in frames)
    bridge._send_clip({
        "event_id": "event",
        "impact_ts_ms": 1000,
        "confirm_ts_ms": 2000,
        "boot_id": 42,
        "queued_at": bridge._clock(),
    })
    assert bridge.outbox.dead_letter_count() == 1
    assert sink.clips == []
    bridge.close()
