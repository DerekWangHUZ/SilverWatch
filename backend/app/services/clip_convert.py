"""clip 原始 int16 → 标准物理量列式换算（§2.3.5）。

所有 LSB → 物理量换算在后端完成，前端拿到的即为 g 与 °/s，不硬编码传感器量程系数。
"""
import math

from app.models.entities import Clip
from app.schemas.api import ClipResponse

COLUMN_DEFAULTS = [
    "Timestamp_ms", "Seq", "AccX", "AccY", "AccZ",
    "GyroX", "GyroY", "GyroZ", "CSI_Variance", "State",
]


def convert_clip(clip: Clip, incident_id: str) -> ClipResponse:
    columns: list[str] = clip.columns or COLUMN_DEFAULTS
    idx = {name: i for i, name in enumerate(columns)}
    acc_lsb = float(clip.scale["acc_lsb_per_g"])
    gyro_lsb = float(clip.scale["gyro_lsb_per_dps"])

    rows = clip.rows or []
    if not rows:
        return ClipResponse(
            incident_id=incident_id, event_id=clip.event_id, rate_hz=clip.rate_hz,
            sample_count=0, impact_index=clip.impact_index, confirm_index=clip.confirm_index,
            t_rel_ms=[], acc_x_g=[], acc_y_g=[], acc_z_g=[], acc_mag_g=[],
            gyro_x_dps=[], gyro_y_dps=[], gyro_z_dps=[], state=[],
        )
    # 索引越界保护（片段可能被截短）
    impact_index = min(clip.impact_index, len(rows) - 1)
    ts = [float(r[idx["Timestamp_ms"]]) for r in rows]
    impact_ts = ts[impact_index]

    acc_x, acc_y, acc_z, acc_mag = [], [], [], []
    gyro_x, gyro_y, gyro_z = [], [], []
    t_rel, states = [], []

    for r in rows:
        ax = r[idx["AccX"]] / acc_lsb
        ay = r[idx["AccY"]] / acc_lsb
        az = r[idx["AccZ"]] / acc_lsb
        acc_x.append(round(ax, 4))
        acc_y.append(round(ay, 4))
        acc_z.append(round(az, 4))
        acc_mag.append(round(math.sqrt(ax * ax + ay * ay + az * az), 4))
        gyro_x.append(round(r[idx["GyroX"]] / gyro_lsb, 3))
        gyro_y.append(round(r[idx["GyroY"]] / gyro_lsb, 3))
        gyro_z.append(round(r[idx["GyroZ"]] / gyro_lsb, 3))
        t_rel.append(float(r[idx["Timestamp_ms"]]) - impact_ts)
        states.append(int(r[idx["State"]]))

    return ClipResponse(
        incident_id=incident_id,
        event_id=clip.event_id,
        rate_hz=clip.rate_hz,
        sample_count=len(rows),
        impact_index=impact_index,
        confirm_index=min(clip.confirm_index, len(rows) - 1),
        t_rel_ms=t_rel,
        acc_x_g=acc_x,
        acc_y_g=acc_y,
        acc_z_g=acc_z,
        acc_mag_g=acc_mag,
        gyro_x_dps=gyro_x,
        gyro_y_dps=gyro_y,
        gyro_z_dps=gyro_z,
        state=states,
    )
