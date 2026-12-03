import math

from device_bridge.clip import build_clip
from device_bridge.csv_loader import Frame
from device_bridge.telemetry import build_telemetry, build_telemetry_batches


def _frame(ts, seq, acc=(0, 0, 2048), gyro=(0, 0, 0), state=1, csi=0):
    return Frame(ts, seq, acc, gyro, csi, state)


def test_telemetry_bucket_peak_and_state_priority():
    frames = [
        _frame(0, 0, (0, 0, 2048), (0, 0, 0), 1),
        _frame(20, 1, (0, 0, 2048), (0, 0, 0), 1),
        _frame(40, 2, (4000, 0, 0), (0, 0, 4000), 2),
        _frame(60, 3, (0, 0, 2048), (0, 0, 0), 1),
        _frame(80, 4, (0, 0, 2048), (0, 0, 0), 3),
    ]
    points = build_telemetry(frames)
    assert len(points) == 1
    point = points[0]
    assert point.state == 3
    assert point.acc_peak_g >= 1.95
    assert point.gyro_peak_dps >= 244
    assert point.offset_ms == 0
    assert abs(point.acc_g[2] - 0.8) < 0.01


def test_batches_and_offset_ms():
    frames = [_frame(i * 20, i, state=1) for i in range(25)]
    points = build_telemetry(frames)
    batches = build_telemetry_batches(points)
    assert len(batches) == 1
    offsets = [p["offset_ms"] for p in batches[0]["points"]]
    assert offsets == [0, 100, 200, 300, 400]


def test_clip_window_and_indices():
    frames = [_frame(i * 20, i, state=1) for i in range(400)]
    clip = build_clip(frames, impact_index=250, confirm_index=300, event_id="bs-test:1:3")
    assert clip["event_id"] == "bs-test:1:3"
    assert clip["impact_index"] == 250
    assert clip["confirm_index"] == 300
    assert len(clip["rows"]) == 400
    assert clip["columns"][0] == "Timestamp_ms"
