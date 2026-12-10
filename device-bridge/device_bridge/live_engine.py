"""Live station-to-cloud bridge with UDP discovery and durable forwarding."""

from __future__ import annotations

import json
import socket
import time
from copy import deepcopy
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from os import PathLike
from typing import Callable

from device_bridge.clip import build_clip
from device_bridge.csv_loader import Frame
from device_bridge.envelope import EnvelopeOptions, make_envelope
from device_bridge.ingest_client import CloudRejectedError
from device_bridge.live_protocol import (
    LiveProtocolError,
    ack_packet,
    decode_json_packet,
    decode_tel,
    hello_packet,
)
from device_bridge.outbox import Outbox
from device_bridge.telemetry import TelemetryPoint, build_telemetry


TZ_CN = timezone(timedelta(hours=8))
HELLO_INTERVAL_S = 2.0
SOCKET_TIMEOUT_S = 0.25
CLIP_POST_CONFIRM_MS = 10_000
FRAME_BUFFER_SIZE = 1_000
CLIP_DEADLINE_MS = CLIP_POST_CONFIRM_MS + 15_000
OUTBOX_RETRY_MIN_S = 1.0
OUTBOX_RETRY_MAX_S = 30.0


@dataclass
class LiveStats:
    hellos_sent: int = 0
    events_received: int = 0
    events_acked: int = 0
    status_received: int = 0
    telemetry_batches: int = 0
    telemetry_points: int = 0
    telemetry_dropped: int = 0
    clips_sent: int = 0
    outbox_pending: int = 0
    dead_letter: int = 0


class LiveBridge:
    def __init__(
        self,
        sink,
        *,
        station_address: tuple[str, int] = ("192.168.4.1", 8890),
        bind_address: tuple[str, int] = ("0.0.0.0", 0),
        bridge_id: str = "gw-local",
        outbox_path: str | PathLike = "bridge_outbox.db",
        hello_interval_s: float = HELLO_INTERVAL_S,
        frame_buffer_size: int = FRAME_BUFFER_SIZE,
        clock: Callable[[], float] | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._sink = sink
        self._station_address = station_address
        self._bridge_id = bridge_id
        self._hello_interval_s = hello_interval_s
        if hello_interval_s <= 0:
            raise ValueError("hello_interval_s must be greater than zero")
        self._clock = clock or time.monotonic
        self._now = now or (lambda: datetime.now(tz=TZ_CN))
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._socket.bind(bind_address)
        self._socket.settimeout(0.01)
        self.outbox = Outbox(outbox_path)
        self.stats = LiveStats()
        self.device_id: str | None = None
        self.boot_id: int | None = None
        self._last_evt_seq: int | None = None
        self._anchors: dict[int, tuple[datetime, int]] = {}
        self._frames: deque[Frame] = deque(maxlen=frame_buffer_size)
        self._pending_clips: list[dict] = []
        self._station_rssi_dbm: int = -46
        self._telemetry_buffer: list[Frame] = []
        self._running = False

    @property
    def local_address(self) -> tuple[str, int]:
        return self._socket.getsockname()

    def close(self) -> None:
        self._socket.close()
        self.outbox.close()

    def run(self, stop: Callable[[], bool] | None = None, max_duration_s: float | None = None) -> LiveStats:
        self._running = True
        started = self._clock()
        next_hello = 0.0
        while self._running:
            now = self._clock()
            if max_duration_s is not None and now - started >= max_duration_s:
                break
            if stop is not None and stop():
                break
            if now >= next_hello:
                self._send_hello()
                next_hello = now + self._hello_interval_s
            try:
                data, source = self._socket.recvfrom(4096)
            except socket.timeout:
                self._expire_pending_clips()
                self._flush_pending_clips()
                self._maybe_drain_outbox()
                continue
            try:
                self._handle_packet(data, source)
            except LiveProtocolError:
                continue
            self._maybe_drain_outbox()
            self._flush_pending_clips()
        self._drain_outbox(only_due=True)
        self.stats.outbox_pending = self.outbox.pending_count()
        self.stats.dead_letter = self.outbox.dead_letter_count()
        return self.stats

    def stop(self) -> None:
        self._running = False

    def _send_hello(self) -> None:
        self._socket.sendto(hello_packet(
            self._bridge_id,
            self.boot_id,
            self._last_evt_seq,
        ), self._station_address)
        self.stats.hellos_sent += 1

    def _handle_packet(self, data: bytes, source: tuple[str, int]) -> None:
        if len(data) >= 2 and data[:2] == b"SW":
            self._handle_tel(decode_tel(data))
            return
        self._station_rssi_dbm = -46
        packet = decode_json_packet(data)
        if packet.get("kind") == "status":
            self._handle_status(packet)
            return
        self._handle_event(packet)

    def _anchor(self, boot_id: int, device_ts_ms: int) -> tuple[datetime, int]:
        anchor = self._anchors.get(boot_id)
        if anchor is None or device_ts_ms >= anchor[1]:
            anchor = (self._now(), device_ts_ms)
            self._anchors[boot_id] = anchor
        return anchor

    def _occurred_at(self, boot_id: int, device_ts_ms: int) -> str:
        anchor_wall, anchor_device_ms = self._anchor(boot_id, device_ts_ms)
        delta_ms = anchor_device_ms - device_ts_ms
        return (anchor_wall - timedelta(milliseconds=delta_ms)).isoformat(timespec="milliseconds")

    def _options(self, device_id: str, boot_id: int) -> EnvelopeOptions:
        return EnvelopeOptions(device_id, boot_id, "live", "anchored")

    def _handle_status(self, packet: dict) -> None:
        device_id = packet.get("device_id")
        boot_id = packet.get("boot_id")
        device_ts_ms = packet.get("device_ts_ms", 0)
        if not isinstance(device_id, str) or not isinstance(boot_id, int):
            raise LiveProtocolError("status packet is missing identity")
        self.device_id = device_id
        if self.boot_id is not None and self.boot_id != boot_id:
            self._anchors.pop(self.boot_id, None)
            self._frames.clear()
            self._telemetry_buffer.clear()
            self._pending_clips.clear()
        self.boot_id = boot_id
        body = dict(packet.get("body", {}))
        body["bridge"] = {
            "bridge_id": self._bridge_id,
            "outbox_pending": self.outbox.pending_count(),
            "rssi_dbm": self._station_rssi_dbm,
        }
        envelope = make_envelope(
            "status",
            self._options(device_id, boot_id),
            device_ts_ms,
            self._occurred_at(boot_id, device_ts_ms),
            body,
            bridge_observed_at=self._now().isoformat(timespec="milliseconds"),
        )
        self._send_or_queue(2, boot_id, 0, "/api/v1/ingest/heartbeats", envelope)
        self.stats.status_received += 1
        self.stats.outbox_pending = self.outbox.pending_count()
        self._drain_telemetry_buffer()

    def _handle_event(self, packet: dict) -> None:
        device_id = packet.get("device_id")
        boot_id = packet.get("boot_id")
        device_ts_ms = packet.get("device_ts_ms", 0)
        body = packet.get("body")
        if not isinstance(device_id, str) or not isinstance(boot_id, int) or not isinstance(body, dict):
            raise LiveProtocolError("event packet is missing identity")
        event_id = body.get("event_id")
        evt_seq = body.get("evt_seq")
        if not isinstance(event_id, str) or not isinstance(evt_seq, int):
            raise LiveProtocolError("event packet is missing event identity")
        if self.device_id is not None and self.device_id != device_id:
            raise LiveProtocolError("event packet device identity changed")
        if self.boot_id is not None and self.boot_id != boot_id:
            self._anchors.pop(self.boot_id, None)
        self.device_id = device_id
        self.boot_id = boot_id
        envelope = make_envelope(
            "event",
            self._options(device_id, boot_id),
            device_ts_ms,
            self._occurred_at(boot_id, device_ts_ms),
            body,
            bridge_observed_at=self._now().isoformat(timespec="milliseconds"),
        )
        self._send_or_queue(0, boot_id, evt_seq, "/api/v1/ingest/events", {"items": [envelope]})
        self.stats.events_received += 1
        if body.get("type") == "fall.confirmed":
            payload = body.get("payload", {})
            impact_ts_ms = payload.get("impact_ts_ms")
            confirm_ts_ms = payload.get("confirm_ts_ms")
            if isinstance(impact_ts_ms, int) and isinstance(confirm_ts_ms, int):
                self._queue_clip(event_id, impact_ts_ms, confirm_ts_ms, boot_id)

    def _handle_tel(self, batch) -> None:
        if self.boot_id is not None and self.boot_id != batch.boot_id:
            self._telemetry_buffer.clear()
            self._frames.clear()
            self._anchors.pop(self.boot_id, None)
        self.boot_id = batch.boot_id
        self._telemetry_buffer.extend(batch.frames)
        self._frames.extend(batch.frames)
        self.stats.telemetry_batches += 1
        self.stats.telemetry_points += len(batch.frames)
        if self.device_id is None:
            return
        self._drain_telemetry_buffer()

    def _drain_telemetry_buffer(self) -> None:
        if self.boot_id is None:
            return
        while self._telemetry_buffer:
            first_ts = self._telemetry_buffer[0].ts_ms
            bucket_frames = []
            for frame in self._telemetry_buffer:
                if frame.ts_ms - first_ts < 100:
                    bucket_frames.append(frame)
                else:
                    break
            # 窗口已闭合（后面还有帧）时，即使不足 5 帧也要前进；否则一次
            # 时间抖动造成 4 帧窗口会让缓冲头永久停顿，遥测随后全部停发。
            window_closed = len(bucket_frames) < len(self._telemetry_buffer)
            if len(bucket_frames) < 5 and not window_closed:
                break
            self._telemetry_buffer = self._telemetry_buffer[len(bucket_frames):]
            self._send_telemetry_bucket(bucket_frames, self.boot_id)

    def _send_telemetry_bucket(self, frames: list[Frame], boot_id: int) -> None:
        points = build_telemetry(frames, frames_per_point=len(frames))
        if not points:
            return
        point = points[0]
        point.offset_ms = 0
        body = {"dt_ms": 100, "points": [point.__dict__]}
        device_id = self.device_id
        if device_id is None:
            return
        envelope = make_envelope(
            "telemetry",
            self._options(device_id, boot_id),
            frames[0].ts_ms,
            self._occurred_at(boot_id, frames[0].ts_ms),
            body,
            bridge_observed_at=self._now().isoformat(timespec="milliseconds"),
        )
        try:
            self._send("/api/v1/ingest/telemetry", envelope)
        except Exception:
            self.stats.telemetry_dropped += 1

    def _flush_pending_clips(self) -> None:
        if not self._pending_clips:
            return
        latest_ts = self._frames[-1].ts_ms if self._frames else None
        ready = []
        remaining = []
        for pending in self._pending_clips:
            confirm_ts = pending["confirm_ts_ms"]
            if latest_ts is not None and latest_ts - confirm_ts >= CLIP_POST_CONFIRM_MS:
                ready.append(pending)
            else:
                remaining.append(pending)
        self._pending_clips = remaining
        for pending in ready:
            self._send_clip(pending)

    def _queue_clip(self, event_id: str, impact_ts_ms: int, confirm_ts_ms: int, boot_id: int) -> None:
        self._pending_clips.append({
            "event_id": event_id,
            "impact_ts_ms": impact_ts_ms,
            "confirm_ts_ms": confirm_ts_ms,
            "boot_id": boot_id,
            "queued_at": self._clock(),
        })

    def _expire_pending_clips(self) -> None:
        if not self._pending_clips:
            return
        now = self._clock()
        ready = []
        remaining = []
        for pending in self._pending_clips:
            if now - pending["queued_at"] >= CLIP_DEADLINE_MS / 1000:
                ready.append(pending)
            else:
                remaining.append(pending)
        self._pending_clips = remaining
        for pending in ready:
            self.outbox.to_dead_letter(
                "/api/v1/ingest/clips",
                pending,
                "CLIP_POST_CONFIRM_WINDOW_INCOMPLETE",
            )
            self.stats.dead_letter = self.outbox.dead_letter_count()

    def _send_clip(self, pending: dict) -> None:
        frames = list(self._frames)
        impact_frames = [index for index, frame in enumerate(frames) if frame.ts_ms >= pending["impact_ts_ms"]]
        confirm_frames = [index for index, frame in enumerate(frames) if frame.ts_ms >= pending["confirm_ts_ms"]]
        if not impact_frames or not confirm_frames:
            self.outbox.to_dead_letter(
                "/api/v1/ingest/clips",
                pending,
                "CLIP_FRAME_WINDOW_UNAVAILABLE",
            )
            return
        impact_index = impact_frames[0]
        confirm_index = confirm_frames[0]
        end_index = len(frames)
        for index, frame in enumerate(frames):
            if frame.ts_ms >= pending["confirm_ts_ms"] + CLIP_POST_CONFIRM_MS:
                end_index = index + 1
                break
        start_index = max(0, impact_index - 5 * 50)
        clip_frames = frames[start_index:end_index]
        expected_end_ts = pending["confirm_ts_ms"] + CLIP_POST_CONFIRM_MS
        impact_at = frames[impact_index].ts_ms
        expected_count = (
            impact_index - start_index
            + 1
            + max(0, (expected_end_ts - impact_at + 19) // 20)
        )
        if (len(clip_frames) < 2 or
                clip_frames[-1].ts_ms < expected_end_ts or
                len(clip_frames) < min(expected_count, 751)):
            self.outbox.to_dead_letter(
                "/api/v1/ingest/clips",
                pending,
                "CLIP_POST_CONFIRM_WINDOW_INCOMPLETE",
            )
            return
        expected_seq = frames[start_index].seq
        for frame in clip_frames:
            if frame.seq != expected_seq:
                self.outbox.to_dead_letter(
                    "/api/v1/ingest/clips",
                    pending,
                    "CLIP_FRAME_SEQUENCE_GAP",
                )
                return
            expected_seq = (expected_seq + 1) & 0xFFFF
        body = build_clip(
            clip_frames,
            impact_index - start_index,
            confirm_index - start_index,
            pending["event_id"],
        )
        device_id = self.device_id
        if device_id is None:
            self.outbox.to_dead_letter("/api/v1/ingest/clips", body, "CLIP_BEFORE_DEVICE_ID")
            return
        envelope = make_envelope(
            "clip",
            self._options(device_id, pending["boot_id"]),
            clip_frames[0].ts_ms,
            self._occurred_at(pending["boot_id"], clip_frames[0].ts_ms),
            body,
            bridge_observed_at=self._now().isoformat(timespec="milliseconds"),
        )
        try:
            self._send("/api/v1/ingest/clips", envelope)
            self.stats.clips_sent += 1
        except CloudRejectedError as exc:
            self.outbox.to_dead_letter(
                "/api/v1/ingest/clips",
                envelope,
                f"CLOUD_REJECTED_HTTP_{exc.status_code}",
            )
            self.stats.dead_letter = self.outbox.dead_letter_count()
        except Exception:
            self.outbox.enqueue(
                1, pending["boot_id"], 0, "/api/v1/ingest/clips", envelope,
                dedupe_key=pending["event_id"],
            )

    def _send(self, endpoint: str, payload: dict) -> dict:
        return self._sink.send(endpoint, payload)

    def _send_or_queue(self, priority: int, boot_id: int, evt_seq: int, endpoint: str, payload: dict) -> None:
        try:
            result = self._send(endpoint, payload)
            if endpoint.endswith("/events"):
                self._handle_cloud_event_result(boot_id, result, payload)
            return
        except CloudRejectedError as exc:
            self.outbox.to_dead_letter(endpoint, payload, f"CLOUD_REJECTED_HTTP_{exc.status_code}")
            self.stats.dead_letter = self.outbox.dead_letter_count()
        except Exception:
            queued_payload = deepcopy(payload)
            if endpoint.endswith("/events"):
                for item in queued_payload.get("items", []):
                    item["body"]["replayed_after_outage"] = True
            if endpoint.endswith("/heartbeats"):
                self.outbox.replace_status(boot_id, endpoint, queued_payload)
            else:
                self.outbox.enqueue(
                    priority, boot_id, evt_seq, endpoint, queued_payload,
                    dedupe_key=self._dedupe_key(endpoint, queued_payload),
                )
            self.stats.dead_letter = self.outbox.dead_letter_count()

    @staticmethod
    def _dedupe_key(endpoint: str, payload: dict) -> str | None:
        if endpoint.endswith("/events"):
            items = payload.get("items", [])
            if len(items) == 1:
                return items[0].get("body", {}).get("event_id")
            return None
        if endpoint.endswith("/clips"):
            return payload.get("body", {}).get("event_id")
        return None

    def _ack_event(self, boot_id: int, evt_seq: int) -> None:
        self._socket.sendto(ack_packet(boot_id, evt_seq), self._station_address)
        self.stats.events_acked += 1

    def _handle_cloud_event_result(self, boot_id: int, result: dict, payload: dict) -> bool:
        accepted = set(result.get("accepted", []))
        duplicates = set(result.get("duplicates", []))
        rejected_ids = {
            rejected_item.get("event_id")
            for rejected_item in result.get("rejected", [])
            if isinstance(rejected_item, dict)
        }
        items = payload.get("items", [])
        confirmed = [
            item["body"]["evt_seq"]
            for item in items
            if item["body"]["event_id"] in accepted | duplicates
        ]
        unconfirmed = [
            item["body"]
            for item in items
            if item["body"]["event_id"] not in accepted | duplicates
        ]
        if confirmed:
            self._last_evt_seq = max(self._last_evt_seq or 0, *confirmed)
            self._ack_event(boot_id, max(confirmed))
        if unconfirmed:
            reason = (
                "CLOUD_REJECTED"
                if any(body["event_id"] in rejected_ids for body in unconfirmed)
                else "CLOUD_RESULT_UNCONFIRMED"
            )
            self.outbox.to_dead_letter(
                "/api/v1/ingest/events",
                {"unconfirmed": unconfirmed, "result": result},
                reason,
            )
            self.stats.dead_letter = self.outbox.dead_letter_count()
        return not unconfirmed

    def _maybe_drain_outbox(self) -> None:
        self._drain_outbox(only_due=True)

    def _drain_outbox(self, only_due: bool = False) -> None:
        now = time.time()
        for item in self.outbox.pending(now if only_due else None):
            payload = json.loads(item.payload_json)
            try:
                result = self._send(item.endpoint, payload)
            except CloudRejectedError as exc:
                self.outbox.to_dead_letter(
                    item.endpoint,
                    payload,
                    f"CLOUD_REJECTED_HTTP_{exc.status_code}",
                )
                self.outbox.dequeue(item.id)
                self.stats.dead_letter = self.outbox.dead_letter_count()
                continue
            except Exception:
                delay = min(
                    OUTBOX_RETRY_MAX_S,
                    max(OUTBOX_RETRY_MIN_S, 2 ** min(item.attempts + 1, 5)),
                )
                self.outbox.mark_attempt(item.id, now + delay)
                continue
            if not item.endpoint.endswith("/events"):
                self.outbox.dequeue(item.id)
                continue
            accepted = set(result.get("accepted", []))
            duplicates = set(result.get("duplicates", []))
            items = payload.get("items", [])
            if all(
                item_body["body"]["event_id"] in accepted | duplicates
                for item_body in items
            ):
                self._handle_cloud_event_result(item.boot_id, result, payload)
                self.outbox.dequeue(item.id)
                continue
            self._handle_cloud_event_result(item.boot_id, result, payload)
            self.outbox.dequeue(item.id)
