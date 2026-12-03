"""统一信封封装（§1.3）。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class EnvelopeOptions:
    device_id: str
    boot_id: int
    source: str
    time_quality: str


def make_envelope(kind: str, options: EnvelopeOptions, device_ts_ms: int,
                  occurred_at: str, body: dict,
                  bridge_observed_at: str | None = None) -> dict:
    envelope = {
        "v": 1,
        "kind": kind,
        "device_id": options.device_id,
        "boot_id": options.boot_id,
        "source": options.source,
        "device_ts_ms": device_ts_ms,
        "occurred_at": occurred_at,
        "time_quality": options.time_quality,
        "body": body,
    }
    if bridge_observed_at:
        envelope["bridge_observed_at"] = bridge_observed_at
    return envelope
