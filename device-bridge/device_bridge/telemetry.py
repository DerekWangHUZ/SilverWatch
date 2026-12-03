"""10 Hz 保峰降采样遥测合成（§1.5.2）。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from device_bridge.constants import ACC_LSB_PER_G, GYRO_LSB_PER_DPS
from device_bridge.csv_loader import Frame


@dataclass
class TelemetryPoint:
    offset_ms: int
    acc_g: list[float]
    acc_peak_g: float
    gyro_peak_dps: float
    csi_var: int
    state: int


def _acc_mag(frame: Frame) -> float:
    return math.sqrt(sum(float(v) ** 2 for v in frame.acc)) / ACC_LSB_PER_G


def _gyro_mag(frame: Frame) -> float:
    return math.sqrt(sum(float(v) ** 2 for v in frame.gyro)) / GYRO_LSB_PER_DPS


def build_telemetry(frames: list[Frame], frames_per_point: int = 5) -> list[TelemetryPoint]:
    points: list[TelemetryPoint] = []
    for chunk_start in range(0, len(frames), frames_per_point):
        chunk = frames[chunk_start:chunk_start + frames_per_point]
        acc_avg = [
            sum(f.acc[axis] for f in chunk) / len(chunk) / ACC_LSB_PER_G
            for axis in range(3)
        ]
        acc_peak = max(_acc_mag(f) for f in chunk)
        gyro_peak = max(_gyro_mag(f) for f in chunk)
        state = max((f.state if f.state is not None else 0) for f in chunk)
        points.append(TelemetryPoint(
            offset_ms=(chunk_start) * 20,
            acc_g=[round(v, 4) for v in acc_avg],
            acc_peak_g=round(acc_peak, 4),
            gyro_peak_dps=round(gyro_peak, 3),
            csi_var=max(f.csi_var for f in chunk),
            state=state,
        ))
    return points


def build_telemetry_batches(points: list[TelemetryPoint], points_per_batch: int = 5) -> list[dict]:
    batches: list[dict] = []
    for start in range(0, len(points), points_per_batch):
        chunk = points[start:start + points_per_batch]
        batches.append({
            "dt_ms": 100,
            "points": [p.__dict__ for p in chunk],
        })
    return batches
