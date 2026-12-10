"""replay_injector 引擎：CSV → 判定 → 事件/遥测/clip → Sink。"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path

from device_bridge.clip import build_clip
from device_bridge.csv_loader import Frame, load_csv
from device_bridge.envelope import EnvelopeOptions, make_envelope
from device_bridge.events import BridgeEvent, scan_events
from device_bridge.fall_engine import FallEngine, FallState
from device_bridge.telemetry import build_telemetry, build_telemetry_batches
from device_bridge.time_anchor import anchor_occurred_at


TZ_CN = timezone(timedelta(hours=8))


@dataclass
class ReplayResult:
    scenario_id: str
    event_count: int
    telemetry_batches: int
    clip_count: int
    outbox_pending: int = 0
    dead_letter: int = 0
    frames: list[Frame] = field(default_factory=list)
    events: list[BridgeEvent] = field(default_factory=list)


class ReplayEngine:
    def __init__(self, csv_path: str, device_id: str = "bs-replay01", boot_id: int | None = None,
                 bridge_id: str = "gw-local") -> None:
        self._csv_path = csv_path
        self._device_id = device_id
        self._bridge_id = bridge_id
        self._frames = load_csv(csv_path)
        # 单调递增的 boot_id：取模会让时间回绕后小于设备 last_boot_id，
        # 后端按“旧 boot”丢弃整轮事件（演示不再生成工单）。
        self.boot_id = boot_id or (int(time.time()) % (2**32))
        self.scenario_id = Path(csv_path).stem

    def run(self, sink, speed: float = 1.0, simulate_outage: bool = False,
            source: str = "replay", outbox=None, wall_start: datetime | None = None) -> ReplayResult:
        if source not in ("replay", "sd_recovery", "live"):
            raise ValueError(f"不支持的 source: {source}")
        if outbox is None and simulate_outage:
            from device_bridge.outbox import Outbox
            outbox = Outbox(":memory:")
        options = EnvelopeOptions(
            device_id=self._device_id,
            boot_id=self.boot_id,
            source=source,
            time_quality="unknown" if source == "sd_recovery" else "estimated",
        )
        start_wall = wall_start or datetime.now(tz=TZ_CN)
        frames = self._frames
        engine_frames = frames
        if frames and frames[0].state is None:
            engine_frames = self._infer_states(frames)
            frames = engine_frames

        events = scan_events(frames)
        telemetry_points = build_telemetry(frames)
        telemetry_batches = build_telemetry_batches(telemetry_points)

        confirmed = next((e for e in events if e.type == "fall.confirmed"), None)
        confirmed_index = self._index_of_frame(frames, confirmed.frame) if confirmed else None
        suspected = next((e for e in events if e.type == "fall.suspected"), None)
        impact_index = self._index_of_frame(frames, suspected.frame) if suspected else None
        clip_payload = None
        if confirmed and impact_index is not None:
            confirmed_event_id = f"{self._device_id}:{self.boot_id}:{events.index(confirmed) + 1}"
            clip_payload = build_clip(frames, impact_index, confirmed_index, confirmed_event_id)

        evt_seq = 0
        envelopes = []
        for bridge_event in events:
            evt_seq += 1
            event_id = f"{self._device_id}:{self.boot_id}:{evt_seq}"
            payload = dict(bridge_event.payload)
            if bridge_event.type == "alarm.cleared":
                confirmed_seq = next(
                    (i for i, e in enumerate(events[:events.index(bridge_event)], 1) if e.type == "fall.confirmed"),
                    None,
                )
                if confirmed_seq:
                    payload["related_confirmed_event_id"] = f"{self._device_id}:{self.boot_id}:{confirmed_seq}"
            body = {
                "event_id": event_id,
                "evt_seq": evt_seq,
                "type": bridge_event.type,
                "replayed_after_outage": simulate_outage,
                "payload": payload,
            }
            occurred_at = anchor_occurred_at(start_wall, bridge_event.frame.ts_ms, speed)
            envelopes.append(make_envelope(
                "event", options, bridge_event.frame.ts_ms, occurred_at, body,
            ))

        clip_envelope = None
        if clip_payload:
            clip_envelope = make_envelope(
                "clip", options, frames[impact_index].ts_ms,
                anchor_occurred_at(start_wall, frames[impact_index].ts_ms, speed),
                clip_payload,
            )

        heartbeat_body = {
            "uptime_ms": frames[-1].ts_ms if frames else 0,
            "state": "idle",
            "wearable_link": True,
            "frames_ok": len(frames),
            "frames_bad": 0,
            "oled_ok": True,
            "sd_ok": True,
            "sd_drop": 0,
            "csi_mode": "stub",
            "bridge": {"bridge_id": self._bridge_id, "outbox_pending": 0, "rssi_dbm": -46},
        }
        heartbeat = make_envelope(
            "status", options, frames[0].ts_ms if frames else 0,
            anchor_occurred_at(start_wall, frames[0].ts_ms if frames else 0, speed),
            heartbeat_body,
        )

        if simulate_outage:
            for envelope in envelopes:
                seq = envelope["body"]["evt_seq"]
                outbox.enqueue(priority=0, boot_id=self.boot_id, evt_seq=seq,
                               endpoint="/api/v1/ingest/events", payload={"items": [envelope]})
            if clip_envelope:
                outbox.enqueue(priority=1, boot_id=self.boot_id, evt_seq=0,
                               endpoint="/api/v1/ingest/clips", payload=clip_envelope)
            outbox.enqueue(priority=2, boot_id=self.boot_id, evt_seq=0,
                           endpoint="/api/v1/ingest/heartbeats", payload=heartbeat)
            pending = outbox.pending_count()
        else:
            sink.send("/api/v1/ingest/heartbeats", heartbeat)
            batch = []
            for envelope in envelopes:
                batch.append(envelope)
                if len(batch) >= 100:
                    sink.send("/api/v1/ingest/events", {"items": batch})
                    batch = []
            if batch:
                sink.send("/api/v1/ingest/events", {"items": batch})
            telemetry_envelopes = [
                make_envelope(
                    "telemetry", options,
                    frames[0].ts_ms + point_index * 500,
                    anchor_occurred_at(start_wall, frames[0].ts_ms + point_index * 500, speed),
                    telemetry_batch,
                )
                for point_index, telemetry_batch in enumerate(telemetry_batches)
            ]
            for telemetry_envelope in telemetry_envelopes:
                sink.send("/api/v1/ingest/telemetry", telemetry_envelope)
            if clip_envelope:
                sink.send("/api/v1/ingest/clips", clip_envelope)
            pending = 0

        return ReplayResult(
            scenario_id=self.scenario_id,
            event_count=len(envelopes),
            telemetry_batches=len(telemetry_batches),
            clip_count=1 if clip_envelope else 0,
            outbox_pending=pending,
            dead_letter=outbox.dead_letter_count() if outbox else 0,
            frames=frames,
            events=events,
        )

    def _infer_states(self, frames: list[Frame]) -> list[Frame]:
        engine = FallEngine()
        inferred: list[Frame] = []
        for frame in frames:
            result = engine.feed(frame.acc, frame.gyro, frame.ts_ms)
            inferred.append(Frame(frame.ts_ms, frame.seq, frame.acc, frame.gyro, frame.csi_var, result.state))
        return inferred

    @staticmethod
    def _index_of_frame(frames: list[Frame], target: Frame) -> int:
        for index, frame in enumerate(frames):
            if frame.ts_ms == target.ts_ms and frame.seq == target.seq:
                return index
        return 0

    @staticmethod
    def list_scenarios(directory: str = "../firmware/base_station/tools/offline_test/data") -> list[str]:
        return sorted(path.stem for path in Path(directory).glob("*.csv"))
