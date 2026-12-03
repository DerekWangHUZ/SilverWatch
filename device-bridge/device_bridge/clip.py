"""15 s 原始片段切片：冲击前 5 s ~ 确认后 10 s（§1.5.3）。"""

from __future__ import annotations

from device_bridge.constants import RATE_HZ, SD_COLUMNS
from device_bridge.csv_loader import Frame


def build_clip(frames: list[Frame], impact_index: int, confirm_index: int, event_id: str) -> dict:
    half_pre = 5 * RATE_HZ
    half_post = 10 * RATE_HZ
    lo = max(0, impact_index - half_pre)
    hi = min(len(frames), confirm_index + half_post)
    window = frames[lo:hi]
    rows = [
        [f.ts_ms, f.seq, f.acc[0], f.acc[1], f.acc[2], f.gyro[0], f.gyro[1], f.gyro[2], f.csi_var,
         f.state if f.state is not None else 0]
        for f in window
    ]
    return {
        "event_id": event_id,
        "rate_hz": RATE_HZ,
        "scale": {"acc_lsb_per_g": 2048.0, "gyro_lsb_per_dps": 16.384},
        "impact_index": impact_index - lo,
        "confirm_index": confirm_index - lo,
        "columns": SD_COLUMNS,
        "rows": rows,
    }
