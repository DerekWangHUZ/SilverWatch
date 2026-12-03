"""时间锚定：设备单调毫秒 → 墙钟 ISO 8601（+08:00）。"""

from __future__ import annotations

from datetime import datetime, timedelta


def anchor_occurred_at(start_wall: datetime, ts_ms: int, speed: float = 1.0) -> str:
    return (start_wall + timedelta(milliseconds=ts_ms / speed)).isoformat(timespec="milliseconds")
