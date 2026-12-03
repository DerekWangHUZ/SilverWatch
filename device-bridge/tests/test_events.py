from device_bridge.csv_loader import Frame
from device_bridge.events import scan_events


def _frame(ts, seq, state, mag_tuple=(0, 0, 2048)):
    return Frame(ts, seq, mag_tuple, (0, 0, 0), 0, state)


def _continuous_frames():
    frames = []
    seq = 0
    for ts in range(0, 3100, 20):
        if ts < 100:
            state, mag = 0, (0, 0, 2048)
        elif ts == 100:
            state, mag = 1, (0, 0, 2048)
        elif 100 < ts < 200:
            state, mag = 1, (0, 0, 2048)
        elif ts == 200:
            state, mag = 2, (7000, 0, 0)
        elif 200 < ts < 1800:
            state, mag = 2, (0, 0, 2048)
        elif ts < 3000:
            state, mag = 3, (0, 0, 2048)
        else:
            state, mag = 1, (0, 0, 2048)
        frames.append(Frame(ts, seq, mag, (0, 0, 0), 0, state))
        seq += 1
    return frames


def test_confirmed_and_cleared_chain():
    frames = _continuous_frames()
    events = scan_events(frames)
    types = [e.type for e in events]
    assert types == ["device.boot", "fall.suspected", "fall.confirmed", "alarm.cleared"]
    confirmed = next(e for e in events if e.type == "fall.confirmed")
    assert confirmed.payload["impact_ts_ms"] == 200
    assert confirmed.payload["confirm_ts_ms"] == 1800
    assert confirmed.payload["peak_acc_g"] >= 3.0
    cleared = next(e for e in events if e.type == "alarm.cleared")
    assert cleared.payload["clear_reason"] == "auto_getup"


def test_cancelled_reason_timeout():
    frames = [
        _frame(0, 0, 0),
        _frame(100, 5, 2, (4000, 0, 0)),
        _frame(4100, 205, 0),
    ]
    events = scan_events(frames)
    cancelled = next(e for e in events if e.type == "fall.cancelled")
    assert cancelled.payload["cancel_reason"] == "pending_timeout_4s"


def test_link_lost_restored():
    frames = [
        _frame(0, 0, 0),
        _frame(20, 1, 0),
        _frame(4000, 200, 0),
        _frame(4020, 201, 0),
    ]
    events = scan_events(frames)
    types = [e.type for e in events]
    assert "wearable.link_lost" in types
    assert "wearable.link_restored" in types
