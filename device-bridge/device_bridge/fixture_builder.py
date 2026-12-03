"""契约样例生成：从合成场景产出 fixtures/ 下的真实形状 JSON。"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from device_bridge.clip import build_clip
from device_bridge.envelope import EnvelopeOptions, make_envelope
from device_bridge.events import scan_events
from device_bridge.replay_engine import TZ_CN, ReplayEngine
from device_bridge.telemetry import build_telemetry


FIXTURE_NAMES = [
    "event_fall_confirmed.json",
    "event_alarm_cleared.json",
    "telemetry_batch_10hz.json",
    "clip_fall_lying.json",
    "event_fall_suspected.json",
]

FIXTURE_SEQ = {
    "fall.suspected": 16,
    "fall.confirmed": 17,
    "alarm.cleared": 18,
}


def build_fixtures(scenario_dir: str, output_dir: str,
                   device_id: str = "bs-a1b2c3", boot_id: int = 42) -> dict[str, dict]:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    fixtures: dict[str, dict] = {}
    options = EnvelopeOptions(device_id=device_id, boot_id=boot_id,
                              source="replay", time_quality="estimated")
    start_wall = datetime(2026, 12, 3, 10, 0, 0, tzinfo=TZ_CN)

    engine = ReplayEngine(str(Path(scenario_dir) / "fall_lying.csv"),
                          device_id=device_id, boot_id=boot_id)
    frames = engine._frames
    if frames and frames[0].state is None:
        frames = engine._infer_states(frames)
    events = scan_events(frames)

    def occurred(ts_ms: int) -> str:
        return (start_wall + timedelta(milliseconds=ts_ms)).isoformat(timespec="milliseconds")

    def make_event(bridge_event, evt_seq: int) -> dict:
        event_id = f"{device_id}:{boot_id}:{evt_seq}"
        body = dict(bridge_event.payload)
        body["event_id"] = event_id
        body["evt_seq"] = evt_seq
        body["type"] = bridge_event.type
        body["replayed_after_outage"] = False
        return make_envelope("event", options, bridge_event.frame.ts_ms,
                             occurred(bridge_event.frame.ts_ms), body)

    def make_canonical_event(bridge_event) -> dict | None:
        evt_seq = FIXTURE_SEQ.get(bridge_event.type)
        if evt_seq is None:
            return None
        envelope = make_event(bridge_event, evt_seq)
        body = dict(envelope["body"])
        payload_keys = {
            key: body.pop(key)
            for key in list(body)
            if key not in {"event_id", "evt_seq", "type", "replayed_after_outage"}
        }
        body["payload"] = payload_keys
        envelope["body"] = body
        fixture = envelope
        return fixture

    suspected = next((e for e in events if e.type == "fall.suspected"), None)
    confirmed = next((e for e in events if e.type == "fall.confirmed"), None)
    cleared = next((e for e in events if e.type == "alarm.cleared"), None)
    suspected_seq = FIXTURE_SEQ["fall.suspected"]
    confirmed_seq = FIXTURE_SEQ["fall.confirmed"]

    if suspected:
        fixtures["event_fall_suspected.json"] = make_canonical_event(suspected)
    if confirmed:
        fixture = make_canonical_event(confirmed)
        impact_index = ReplayEngine._index_of_frame(frames, suspected.frame) if suspected else 0
        confirm_index = ReplayEngine._index_of_frame(frames, confirmed.frame)
        clip = build_clip(frames, impact_index, confirm_index,
                          f"{device_id}:{boot_id}:{confirmed_seq}")
        fixtures["event_fall_confirmed.json"] = fixture
        fixtures["clip_fall_lying.json"] = make_envelope(
            "clip", options, frames[impact_index].ts_ms,
            occurred(frames[impact_index].ts_ms), clip,
        )
        points = build_telemetry(frames[impact_index:impact_index + 5])
        telemetry_body = {
            "dt_ms": 100,
            "points": [p.__dict__ for p in points],
        }
        fixtures["telemetry_batch_10hz.json"] = make_envelope(
            "telemetry", options, frames[impact_index].ts_ms,
            occurred(frames[impact_index].ts_ms), telemetry_body,
        )
    if cleared:
        fixture = make_canonical_event(cleared)
        fixture["body"]["related_confirmed_event_id"] = f"{device_id}:{boot_id}:{confirmed_seq}"
        fixtures["event_alarm_cleared.json"] = fixture

    for name, payload in fixtures.items():
        (output / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
    return fixtures
