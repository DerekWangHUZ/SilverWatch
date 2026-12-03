"""CSV 姿态流加载：SD 卡 10 列与离线合成格式归一化为 Frame 序列。"""

from __future__ import annotations

import csv
from dataclasses import dataclass

from device_bridge.constants import ACC_LSB_PER_G, GYRO_LSB_PER_DPS


@dataclass
class Frame:
    ts_ms: int
    seq: int
    acc: tuple[int, int, int]
    gyro: tuple[int, int, int]
    csi_var: int = 0
    state: int | None = None


class CsvFormatError(ValueError):
    pass


def _clamp_i16(value: int) -> int:
    return max(-32768, min(32767, value))


def _quantize(value: float, lsb_per_unit: float) -> int:
    return _clamp_i16(round(value * lsb_per_unit))


def load_csv(path: str) -> list[Frame]:
    with open(path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.reader(handle))
    if not rows:
        raise CsvFormatError(f"空文件: {path}")
    columns = [name.replace("\r", "").strip() for name in rows[0]]
    index = {name: pos for pos, name in enumerate(columns)}
    acc_names = [name for name in columns if name.split("_")[0] == "AccX"]
    acc_y_name = acc_names[0].replace("AccX", "AccY")
    acc_z_name = acc_names[0].replace("AccX", "AccZ")
    if not acc_names or acc_y_name not in index or acc_z_name not in index:
        raise CsvFormatError(f"无法识别的表头: {rows[0]}")
    acc_x_name = acc_names[0]
    g_unit = acc_x_name.endswith("_g")
    required = ["Timestamp_ms", "Seq", acc_y_name, acc_z_name, "GyroX", "GyroY", "GyroZ"]
    for name in required:
        if name not in index:
            raise CsvFormatError(f"缺少必需列: {name}")
    has_csi = "CSI_Variance" in index
    has_state = "State" in index
    acc_index = (index[acc_x_name], index[acc_y_name], index[acc_z_name])
    gyro_index = (index["GyroX"], index["GyroY"], index["GyroZ"])
    scale = ACC_LSB_PER_G if g_unit else 1.0
    gyro_scale = GYRO_LSB_PER_DPS if g_unit else 1.0

    frames: list[Frame] = []
    last_ts: int | None = None
    for raw in rows[1:]:
        if not raw or all(not cell.strip() for cell in raw):
            continue
        try:
            ts_ms = int(float(raw[index["Timestamp_ms"]]))
            seq = int(float(raw[index["Seq"]]))
            if g_unit:
                acc = tuple(_quantize(float(raw[i]), scale) for i in acc_index)
                gyro = tuple(_quantize(float(raw[i]), gyro_scale) for i in gyro_index)
            else:
                acc = tuple(_clamp_i16(int(float(raw[i]))) for i in acc_index)
                gyro = tuple(_clamp_i16(int(float(raw[i]))) for i in gyro_index)
            csi_var = int(float(raw[index["CSI_Variance"]])) if has_csi else 0
            state = int(float(raw[index["State"]])) if has_state else None
        except (ValueError, IndexError):
            continue
        if last_ts is not None and ts_ms < last_ts:
            ts_ms = last_ts
        frames.append(Frame(ts_ms, seq, acc, gyro, csi_var, state))
        last_ts = ts_ms
    if not frames:
        raise CsvFormatError(f"无有效数据行: {path}")
    return frames
