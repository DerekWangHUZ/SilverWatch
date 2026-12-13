"""50 Hz 六轴跌倒片段时序运动语义提取器。

将 Clip 原始物理量序列拆解为四阶段生物力学语义：
1. 冲击前活动状态与参考姿态；
2. 主冲击强度、脉冲宽度与二次磕碰/回弹检测；
3. 确认静止窗内姿态角变化与微动/抖动次数；
4. 确认后起身挣扎尝试与最终姿态恢复情况。

同时输出关键时间锚点（phases），供大模型推理与前端 3D 姿态回放联动跳转。
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from app.services.clip_convert import convert_clip

if TYPE_CHECKING:
    from app.models.entities import Clip


def _unit_vec(vectors: list[tuple[float, float, float]]) -> tuple[float, float, float] | None:
    if not vectors:
        return None
    sx = sum(v[0] for v in vectors) / len(vectors)
    sy = sum(v[1] for v in vectors) / len(vectors)
    sz = sum(v[2] for v in vectors) / len(vectors)
    norm = math.sqrt(sx * sx + sy * sy + sz * sz)
    if norm < 1e-6:
        return None
    return (sx / norm, sy / norm, sz / norm)


def _angle_deg(a: tuple[float, float, float] | None, b: tuple[float, float, float] | None) -> float | None:
    if a is None or b is None:
        return None
    dot = max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]))
    return round(math.degrees(math.acos(dot)), 1)


def _count_bursts(mask: list[bool], min_len: int = 1) -> list[tuple[int, int]]:
    """统计布尔序列中连续 True 的起止下标片段。"""
    segments: list[tuple[int, int]] = []
    start: int | None = None
    for idx, flag in enumerate(mask):
        if flag and start is None:
            start = idx
        elif not flag and start is not None:
            if idx - start >= min_len:
                segments.append((start, idx - 1))
            start = None
    if start is not None and len(mask) - start >= min_len:
        segments.append((start, len(mask) - 1))
    return segments


def extract_motion_semantics_from_series(
    *,
    t_rel_ms: list[float],
    acc_x_g: list[float],
    acc_y_g: list[float],
    acc_z_g: list[float],
    acc_mag_g: list[float],
    gyro_x_dps: list[float],
    gyro_y_dps: list[float],
    gyro_z_dps: list[float],
    state: list[int],
    impact_index: int,
    confirm_index: int,
    rate_hz: int = 50,
) -> dict:
    """从 50 Hz 物理量序列提取四阶段运动语义与 3D 回放时间锚点。"""
    n = len(t_rel_ms)
    if n < 5:
        return {
            "available": False,
            "sample_count": n,
            "rate_hz": rate_hz,
            "phases": [],
        }

    imp = max(0, min(impact_index, n - 1))
    conf = max(imp, min(confirm_index, n - 1))
    gyro_mag = [
        math.sqrt(gx * gx + gy * gy + gz * gz)
        for gx, gy, gz in zip(gyro_x_dps, gyro_y_dps, gyro_z_dps)
    ]

    # ---------- Phase 1: 冲击前 ----------
    pre_slice = range(0, imp) if imp > 0 else range(0, 1)
    pre_walk_ratio = sum(1 for i in pre_slice if state[i] == 1) / len(pre_slice)
    pre_avg_gyro = sum(gyro_mag[i] for i in pre_slice) / len(pre_slice)
    if pre_avg_gyro >= 100.0:
        pre_activity = "brisk"
        pre_label = "冲击前处于快速转身或较剧烈活动"
    elif pre_walk_ratio >= 0.2 or pre_avg_gyro >= 25.0:
        pre_activity = "walking"
        pre_label = "冲击前处于走动状态"
    else:
        pre_activity = "stationary"
        pre_label = "冲击前处于站立/静坐等低活动状态"

    pre_low_dyn = [
        (acc_x_g[i], acc_y_g[i], acc_z_g[i])
        for i in pre_slice
        if 0.82 <= acc_mag_g[i] <= 1.18 and gyro_mag[i] < 60.0
    ]
    g_pre = _unit_vec(pre_low_dyn) or _unit_vec(
        [(acc_x_g[i], acc_y_g[i], acc_z_g[i]) for i in pre_slice]
    )

    # ---------- Phase 2: 主冲击与二次磕碰/回弹 ----------
    imp_lo = max(0, imp - 2)
    imp_hi = min(n, imp + max(10, int(0.35 * rate_hz)))
    primary_idx = max(range(imp_lo, imp_hi), key=lambda i: acc_mag_g[i])
    primary_peak_g = round(acc_mag_g[primary_idx], 2)
    peak_gyro_dps = round(max(gyro_mag[i] for i in range(imp_lo, imp_hi)), 1)

    high_imp_indices = [i for i in range(imp_lo, imp_hi) if acc_mag_g[i] >= 2.0]
    if high_imp_indices:
        impulse_duration_ms = round(
            max(1000.0 / max(1, rate_hz), t_rel_ms[high_imp_indices[-1]] - t_rel_ms[high_imp_indices[0]]),
            1,
        )
    else:
        impulse_duration_ms = 0.0

    # 二次磕碰：主冲击后 80ms~800ms 内，先回落至 <1.3g 再出现 >=1.8g 的局部峰值
    secondary_detected = False
    secondary_g: float | None = None
    secondary_ms: float | None = None
    dipped = False
    best_sec_idx: int | None = None
    for i in range(primary_idx + 1, n):
        dt = t_rel_ms[i] - t_rel_ms[primary_idx]
        if dt > 800.0:
            break
        if acc_mag_g[i] < 1.3:
            dipped = True
        if dipped and dt >= 80.0 and acc_mag_g[i] >= 1.8:
            if best_sec_idx is None or acc_mag_g[i] > acc_mag_g[best_sec_idx]:
                best_sec_idx = i
    if best_sec_idx is not None:
        secondary_detected = True
        secondary_g = round(acc_mag_g[best_sec_idx], 2)
        secondary_ms = round(t_rel_ms[best_sec_idx], 1)

    # ---------- Phase 3: 确认静止窗 ----------
    still_start = min(conf, imp + int(0.2 * rate_hz))
    still_candidates = [
        (acc_x_g[i], acc_y_g[i], acc_z_g[i])
        for i in range(still_start, conf + 1)
        if 0.78 <= acc_mag_g[i] <= 1.25 and gyro_mag[i] < 45.0
    ]
    if not still_candidates:
        still_candidates = [
            (acc_x_g[i], acc_y_g[i], acc_z_g[i])
            for i in range(max(imp, conf - 10), conf + 1)
        ]
    g_still = _unit_vec(still_candidates)
    posture_change_deg = _angle_deg(g_pre, g_still)
    if posture_change_deg is None:
        posture_shift_label = "unknown"
    elif posture_change_deg >= 55.0:
        posture_shift_label = "lying_transition"
    elif posture_change_deg >= 30.0:
        posture_shift_label = "moderate_tilt"
    else:
        posture_shift_label = "minimal_shift"

    twitch_mask = [
        (t_rel_ms[i] > 150.0) and (gyro_mag[i] > 25.0 or abs(acc_mag_g[i] - 1.0) > 0.25)
        for i in range(imp, conf + 1)
    ]
    confirm_twitch_count = len(_count_bursts(twitch_mask, min_len=1))

    # ---------- Phase 4: 确认后演化 ----------
    post_indices = list(range(conf + 1, n))
    struggle_mask = [
        (state[i] != 1) and (gyro_mag[i] >= 45.0 or (acc_mag_g[i] >= 1.45 and gyro_mag[i] >= 30.0))
        for i in post_indices
    ]
    struggle_segments = _count_bursts(struggle_mask, min_len=2)
    struggle_attempt_count = len(struggle_segments)
    struggle_anchor_ms = (
        round(t_rel_ms[post_indices[struggle_segments[0][0]]], 1)
        if struggle_segments
        else None
    )

    tail_start = max(conf, n - min(15, n))
    g_tail = _unit_vec([(acc_x_g[i], acc_y_g[i], acc_z_g[i]) for i in range(tail_start, n)])
    final_posture_delta_deg = _angle_deg(g_pre, g_tail)
    post_confirm_recovery = any(state[i] == 1 for i in post_indices) or (
        posture_change_deg is not None
        and posture_change_deg >= 50.0
        and final_posture_delta_deg is not None
        and final_posture_delta_deg < 25.0
    )

    # ---------- 关键时间锚点（供大模型叙事与 3D 姿态回放跳转） ----------
    phases: list[dict] = [
        {
            "phase_id": "pre_impact",
            "label": "冲击前状态",
            "start_ms": round(t_rel_ms[0], 1),
            "end_ms": round(t_rel_ms[imp], 1),
            "anchor_ms": round(max(t_rel_ms[0], -500.0), 1),
            "summary": f"{pre_label}（均角速度 {pre_avg_gyro:.0f}°/s）",
        },
        {
            "phase_id": "impact",
            "label": "主冲击瞬间",
            "start_ms": round(t_rel_ms[imp], 1),
            "end_ms": round(t_rel_ms[min(n - 1, imp + 15)], 1),
            "anchor_ms": round(t_rel_ms[primary_idx], 1),
            "summary": (
                f"峰值 {primary_peak_g:.2f}g、角速度 {peak_gyro_dps:.0f}°/s"
                + (
                    f"，+{secondary_ms:.0f}ms 出现 {secondary_g:.2f}g 二次回弹/磕碰"
                    if secondary_detected and secondary_ms is not None and secondary_g is not None
                    else ""
                )
            ),
        },
    ]
    if secondary_detected and secondary_ms is not None and secondary_g is not None:
        phases.append({
            "phase_id": "secondary_impact",
            "label": "二次磕碰/回弹",
            "start_ms": round(max(0.0, secondary_ms - 60.0), 1),
            "end_ms": round(secondary_ms + 80.0, 1),
            "anchor_ms": secondary_ms,
            "summary": f"主冲击后 +{secondary_ms:.0f}ms 再次检测到 {secondary_g:.2f}g 碰撞冲击",
        })
    phases.append({
        "phase_id": "confirm_window",
        "label": "静止确认窗",
        "start_ms": round(t_rel_ms[imp], 1),
        "end_ms": round(t_rel_ms[conf], 1),
        "anchor_ms": round(t_rel_ms[conf], 1),
        "summary": (
            f"姿态倾角变化 {posture_change_deg:.1f}°" if posture_change_deg is not None else "姿态倾角变化待定"
        ) + (f"，其间出现 {confirm_twitch_count} 次微动抖动" if confirm_twitch_count else "，全程持续静止"),
    })
    if post_indices:
        if post_confirm_recovery:
            post_summary = "确认后检测到起身恢复活动"
        elif struggle_attempt_count:
            post_summary = f"倒地后检测到 {struggle_attempt_count} 次尝试翻身/挣扎微动，仍未起身"
        else:
            post_summary = "确认后持续卧地静止，未见起身迹象"
        phases.append({
            "phase_id": "post_confirm",
            "label": "确认后演化",
            "start_ms": round(t_rel_ms[conf], 1),
            "end_ms": round(t_rel_ms[-1], 1),
            "anchor_ms": struggle_anchor_ms if struggle_anchor_ms is not None else round(t_rel_ms[-1], 1),
            "summary": post_summary,
        })

    return {
        "available": True,
        "rate_hz": rate_hz,
        "sample_count": n,
        "pre_activity": pre_activity,
        "pre_walk_ratio": round(pre_walk_ratio, 3),
        "pre_avg_gyro_dps": round(pre_avg_gyro, 1),
        "primary_peak_g": primary_peak_g,
        "peak_gyro_dps": peak_gyro_dps,
        "impulse_duration_ms": impulse_duration_ms,
        "secondary_impact_detected": secondary_detected,
        "secondary_impact_g": secondary_g,
        "secondary_impact_ms": secondary_ms,
        "posture_change_deg": posture_change_deg,
        "posture_shift_label": posture_shift_label,
        "confirm_twitch_count": confirm_twitch_count,
        "struggle_attempt_count": struggle_attempt_count,
        "post_confirm_recovery": post_confirm_recovery,
        "final_posture_delta_deg": final_posture_delta_deg,
        "phases": phases,
    }


def extract_motion_semantics(clip: "Clip | None", incident_id: str = "") -> dict:
    """将数据库 Clip 转换为物理量并提取四阶段运动语义。"""
    if clip is None or not (clip.rows or []):
        return {
            "available": False,
            "sample_count": 0,
            "rate_hz": clip.rate_hz if clip else 50,
            "phases": [],
        }
    converted = convert_clip(clip, incident_id)
    return extract_motion_semantics_from_series(
        t_rel_ms=converted.t_rel_ms,
        acc_x_g=converted.acc_x_g,
        acc_y_g=converted.acc_y_g,
        acc_z_g=converted.acc_z_g,
        acc_mag_g=converted.acc_mag_g,
        gyro_x_dps=converted.gyro_x_dps,
        gyro_y_dps=converted.gyro_y_dps,
        gyro_z_dps=converted.gyro_z_dps,
        state=converted.state,
        impact_index=converted.impact_index,
        confirm_index=converted.confirm_index,
        rate_hz=converted.rate_hz,
    )
