"""状态沿扫描：合成 device.boot 与七类 Ingest 事件（§1.4）。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from device_bridge.constants import ACC_LSB_PER_G, GYRO_LSB_PER_DPS, PENDING_MAX_MS
from device_bridge.csv_loader import Frame


@dataclass
class BridgeEvent:
    type: str
    frame: Frame
    payload: dict


def _mag_g(frame: Frame) -> float:
    return math.sqrt(sum(float(v) ** 2 for v in frame.acc)) / ACC_LSB_PER_G


def scan_events(frames: list[Frame]) -> list[BridgeEvent]:
    if not frames:
        return []
    boot_payload = {
        "fw_version": "sw-bs-1.0.0",
        "wifi_role": "softap",
        "channel": 6,
        "thresholds": {
            "impact_g": 3.0,
            "still_ms": 1500,
            "pending_max_ms": 4000,
            "getup_dps": 100.0,
            "getup_hold_ms": 400,
        },
        "peripherals": {"oled_ok": True, "sd_ok": True, "sd_file": "-"},
    }
    events: list[BridgeEvent] = [BridgeEvent("device.boot", frames[0], boot_payload)]
    pending_start: Frame | None = None
    confirmed_start: Frame | None = None
    confirmed_payload: dict | None = None
    previous_state: int | None = None
    previous_frame: Frame | None = None
    link_lost = False
    last_seq: int | None = None

    for frame in frames:
        if last_seq is not None:
            expected = (last_seq + 1) % 65536
            if frame.seq != expected and not link_lost:
                link_lost = True
                events.append(BridgeEvent("wearable.link_lost", frame, {
                    "last_seq": last_seq,
                    "outage_ms": 3000,
                    "alarm_locked": previous_state == 3,
                }))
            elif frame.seq == expected and link_lost:
                link_lost = False
                events.append(BridgeEvent("wearable.link_restored", frame, {
                    "last_seq": frame.seq,
                    "outage_ms": 0,
                    "alarm_locked": previous_state == 3,
                }))
        last_seq = frame.seq
        state = frame.state
        if state is None:
            previous_frame = frame
            previous_state = state
            continue
        if previous_state is None:
            previous_frame = frame
            previous_state = state
            if state == 2:
                pending_start = frame
            continue
        if state == previous_state:
            previous_frame = frame
            previous_state = state
            continue

        transition = (previous_state, state)
        now = frame.ts_ms
        impact_frame = pending_start or previous_frame
        if transition in ((0, 2), (1, 2)):
            pending_start = frame
            events.append(BridgeEvent("fall.suspected", frame, {
                "from_state": "walk" if previous_state == 1 else "idle",
                "impact_ts_ms": now,
                "impact_acc_g": round(_mag_g(frame), 2),
                "pose_seq": frame.seq,
            }))
        elif transition == (2, 3):
            duration = now - (impact_frame.ts_ms if impact_frame else now)
            window_start = impact_frame.ts_ms if impact_frame else 0
            peak = max((_mag_g(f) for f in frames if f.ts_ms >= window_start), default=0.0)
            payload = {
                "from_state": "fall_pending",
                "impact_ts_ms": window_start,
                "confirm_ts_ms": now,
                "confirm_latency_ms": duration,
                "peak_acc_g": round(peak, 2),
                "still_window_ms": 1500,
                "still_duration_ms": duration,
                "posture_gate": {"status": "disabled", "angle_deg": None},
                "csi": {"mode": "stub", "judge_enabled": False, "variance": 0},
                "local_snapshot": {"triggered": True, "storage": "wearable_psram_only"},
            }
            confirmed_payload = payload
            confirmed_start = frame
            events.append(BridgeEvent("fall.confirmed", frame, payload))
        elif transition in ((2, 0), (2, 1)):
            duration = now - (impact_frame.ts_ms if impact_frame else now)
            window_start = impact_frame.ts_ms if impact_frame else 0
            peak = max((_mag_g(f) for f in frames if f.ts_ms >= window_start), default=0.0)
            reason = "pending_timeout_4s" if duration >= PENDING_MAX_MS else "motion_resumed"
            events.append(BridgeEvent("fall.cancelled", frame, {
                "to_state": "walk" if state == 1 else "idle",
                "impact_ts_ms": window_start,
                "duration_ms": duration,
                "peak_acc_g": round(peak, 2),
                "cancel_reason": reason,
            }))
            pending_start = None
        elif transition in ((3, 0), (3, 1)):
            events.append(BridgeEvent("alarm.cleared", frame, {
                "to_state": "walk" if state == 1 else "idle",
                "alarm_duration_ms": now - confirmed_start.ts_ms if confirmed_start else 0,
                "clear_reason": "auto_getup",
                "related_confirmed_event_id": None,
            }))
            confirmed_start = None
            confirmed_payload = None
        previous_frame = frame
        previous_state = state
    return events
