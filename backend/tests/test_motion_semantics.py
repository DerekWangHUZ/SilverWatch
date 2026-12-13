"""50 Hz 时序运动语义提取器测试。"""
import json
from pathlib import Path

from app.ai.motion_semantics import extract_motion_semantics, extract_motion_semantics_from_series
from app.models.entities import Clip

FIXTURES = Path(__file__).resolve().parent.parent.parent / "docs" / "contracts" / "fixtures"


def test_extract_semantics_from_fixture_clip():
    raw = json.loads((FIXTURES / "clip_fall_lying.json").read_text(encoding="utf-8"))
    body = raw["body"]
    clip = Clip(
        clip_id="clip_test",
        event_id=body["event_id"],
        device_id="bs-a1b2c3",
        rate_hz=body["rate_hz"],
        scale=body["scale"],
        impact_index=body["impact_index"],
        confirm_index=body["confirm_index"],
        columns=body["columns"],
        rows=body["rows"],
    )
    sem = extract_motion_semantics(clip, "inc_test")
    assert sem["available"] is True
    assert sem["rate_hz"] == 50
    assert sem["primary_peak_g"] >= 3.0
    assert sem["post_confirm_recovery"] is False
    phase_ids = [p["phase_id"] for p in sem["phases"]]
    assert "pre_impact" in phase_ids
    assert "impact" in phase_ids
    assert "confirm_window" in phase_ids


def test_secondary_impact_and_struggle_detection():
    # 构造 50 Hz 序列：0..24 走动，25 主冲击(3.8g)，30 回落(0.9g)，35 二次磕碰(2.4g)，
    # 40..100 静止确认（由立转卧），101..140 尝试起身挣扎(角速度 80°/s)
    n = 140
    t_rel = [(i - 25) * 20.0 for i in range(n)]
    ax = [0.05] * n
    ay = [0.10] * n
    az = [1.00] * n
    gx = [5.0] * n
    gy = [5.0] * n
    gz = [5.0] * n
    state = [1 if i < 25 else (2 if i < 100 else 3) for i in range(n)]

    # 主冲击
    ax[25], az[25] = 3.2, 2.0
    gx[25] = 320.0
    # 谷值
    ax[30], az[30] = 0.2, 0.85
    # 二次磕碰 (+200ms)
    ax[35], az[35] = 1.9, 1.5
    # 确认窗躺平（重力转向 X 轴）
    for i in range(40, n):
        ax[i], ay[i], az[i] = 0.98, 0.05, 0.08
    # 确认后两次挣扎脉冲
    for i in (108, 109, 110, 125, 126, 127):
        gy[i] = 75.0
        az[i] = 0.6

    mag = [(x * x + y * y + z * z) ** 0.5 for x, y, z in zip(ax, ay, az)]
    sem = extract_motion_semantics_from_series(
        t_rel_ms=t_rel,
        acc_x_g=ax,
        acc_y_g=ay,
        acc_z_g=az,
        acc_mag_g=mag,
        gyro_x_dps=gx,
        gyro_y_dps=gy,
        gyro_z_dps=gz,
        state=state,
        impact_index=25,
        confirm_index=100,
        rate_hz=50,
    )
    assert sem["available"] is True
    assert sem["pre_activity"] == "walking"
    assert sem["secondary_impact_detected"] is True
    assert sem["secondary_impact_g"] >= 1.8
    assert sem["posture_change_deg"] >= 70.0
    assert sem["posture_shift_label"] == "lying_transition"
    assert sem["struggle_attempt_count"] >= 2
    assert sem["post_confirm_recovery"] is False
    assert any(p["phase_id"] == "secondary_impact" for p in sem["phases"])


def test_empty_clip_returns_unavailable():
    sem = extract_motion_semantics(None)
    assert sem["available"] is False
    assert sem["phases"] == []
