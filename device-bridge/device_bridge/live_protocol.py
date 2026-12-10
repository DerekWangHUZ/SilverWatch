"""Live L1 protocol decoding for station uplink packets."""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from typing import Any

from device_bridge.csv_loader import Frame


TEL_HEADER = struct.Struct("<2sBBIHBB")
TEL_FRAME = struct.Struct("<IBI18s")
TEL_MAGIC = b"SW"
TEL_TYPE = 0x10


class LiveProtocolError(ValueError):
    pass


@dataclass(frozen=True)
class TelBatch:
    boot_id: int
    batch_seq: int
    frames: tuple[Frame, ...]


def _decode_i16(raw: bytes, offset: int) -> int:
    return struct.unpack_from("<h", raw, offset)[0]


def _decode_raw18(raw: bytes) -> Frame:
    if len(raw) != 18 or raw[0] != 0xAA or raw[1] != 0x55 or raw[17] != 0x0D:
        raise LiveProtocolError("invalid raw posture frame")
    checksum = 0
    for byte in raw[2:16]:
        checksum ^= byte
    if checksum != raw[16]:
        raise LiveProtocolError("posture frame checksum mismatch")
    seq = struct.unpack_from("<H", raw, 2)[0]
    acc = (
        _decode_i16(raw, 4),
        _decode_i16(raw, 6),
        _decode_i16(raw, 8),
    )
    gyro = (
        _decode_i16(raw, 10),
        _decode_i16(raw, 12),
        _decode_i16(raw, 14),
    )
    return Frame(0, seq, acc, gyro)


def decode_tel(data: bytes) -> TelBatch:
    if len(data) < TEL_HEADER.size:
        raise LiveProtocolError("telemetry packet is too short")
    magic, version, packet_type, boot_id, batch_seq, frame_count, _reserved = (
        TEL_HEADER.unpack_from(data)
    )
    if magic != TEL_MAGIC or version != 1 or packet_type != TEL_TYPE:
        raise LiveProtocolError("invalid telemetry packet header")
    if frame_count < 1 or frame_count > 15:
        raise LiveProtocolError("invalid telemetry frame count")
    expected_size = TEL_HEADER.size + frame_count * TEL_FRAME.size
    if len(data) < expected_size:
        raise LiveProtocolError("telemetry packet is truncated")

    frames: list[Frame] = []
    for index in range(frame_count):
        offset = TEL_HEADER.size + index * TEL_FRAME.size
        ts_ms, state, csi_var, raw18 = TEL_FRAME.unpack_from(data, offset)
        frame = _decode_raw18(raw18)
        frames.append(Frame(
            ts_ms,
            frame.seq,
            frame.acc,
            frame.gyro,
            csi_var,
            state,
        ))
    return TelBatch(boot_id, batch_seq, tuple(frames))


def decode_json_packet(data: bytes) -> dict[str, Any]:
    try:
        packet = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LiveProtocolError("invalid JSON packet") from exc
    if not isinstance(packet, dict):
        raise LiveProtocolError("JSON packet must be an object")
    if packet.get("t") in {"status", "evt"} and "kind" not in packet:
        packet["kind"] = "status" if packet.get("t") == "status" else "event"
        packet.setdefault("v", 1)
        packet.setdefault("source", "live")
    if packet.get("v") != 1:
        raise LiveProtocolError("unsupported packet version")
    if packet.get("kind") not in {"event", "status"}:
        raise LiveProtocolError("unsupported JSON packet kind")
    return packet


def hello_packet(bridge_id: str, boot_id: int | None = None,
                 last_evt_seq: int | None = None) -> bytes:
    resume = None
    if boot_id is not None and last_evt_seq is not None:
        resume = {"boot_id": boot_id, "last_evt_seq": last_evt_seq}
    packet = {"v": 1, "t": "hello", "bridge_id": bridge_id}
    if resume is not None:
        packet["resume"] = resume
    return json.dumps(packet, separators=(",", ":")).encode("utf-8")


def ack_packet(boot_id: int, evt_seq: int) -> bytes:
    return json.dumps(
        {"v": 1, "t": "ack", "boot_id": boot_id, "evt_seq": evt_seq},
        separators=(",", ":"),
    ).encode("utf-8")
