"""内置演示场景（合成 50 Hz IMU 剧本）。

P0 阶段的自测桩：成员 B 交付 CSV 重放引擎（replay_injector）后，
本模块将被替换为对其的薄封装；对云端而言数据格式完全一致（source="replay"）。
"""
import math
import random
from dataclasses import dataclass, field

RATE_HZ = 50
DT_MS = 1000 // RATE_HZ


@dataclass
class Phase:
    motion: str  # idle / walk / impact / still / getup
    state: int   # 0 idle, 1 walk, 2 fall_pending, 3 fall_confirmed
    duration_s: float


@dataclass
class ScenarioEvent:
    t_s: float
    type: str
    payload_extra: dict = field(default_factory=dict)


@dataclass
class Scenario:
    scenario_id: str
    title: str
    description: str
    phases: list[Phase]
    events: list[ScenarioEvent]
    impact_acc_g: float = 3.42

    @property
    def duration_s(self) -> float:
        return sum(p.duration_s for p in self.phases)


def _fall_lying_phases() -> list[Phase]:
    return [
        Phase("walk", 1, 6.0),
        Phase("impact", 2, 0.03),
        Phase("still", 2, 1.487),
        Phase("still", 3, 12.0),
    ]


def _fall_getup_phases() -> list[Phase]:
    return [
        Phase("walk", 1, 6.0),
        Phase("impact", 2, 0.03),
        Phase("still", 2, 1.487),
        Phase("still", 3, 5.0),
        Phase("getup", 3, 0.4),
        Phase("walk", 1, 5.0),
    ]


def _quick_sitdown_phases() -> list[Phase]:
    return [
        Phase("walk", 1, 6.0),
        Phase("impact", 2, 0.03),
        Phase("still", 2, 0.8),
        Phase("walk", 1, 8.0),
    ]


SCENARIOS: dict[str, Scenario] = {
    "fall_lying": Scenario(
        scenario_id="fall_lying",
        title="真实跌倒后躺平未起",
        description="走动中发生 3.42g 冲击，1.5s 静止确认窗判定跌倒成立，随后持续躺平未起身，现场告警锁存。",
        phases=_fall_lying_phases(),
        events=[
            ScenarioEvent(6.0, "fall.suspected", {
                "from_state": "walk", "impact_acc_g": 3.42,
            }),
            ScenarioEvent(7.517, "fall.confirmed", {
                "from_state": "fall_pending", "peak_acc_g": 3.42,
                "confirm_latency_ms": 1517, "still_duration_ms": 1517,
            }),
        ],
        impact_acc_g=3.42,
    ),
    "fall_getup": Scenario(
        scenario_id="fall_getup",
        title="跌倒后自行爬起",
        description="跌倒确认约 5 秒后老人持续起身活动，现场告警自动解除，但人工处置工单保持待办。",
        phases=_fall_getup_phases(),
        events=[
            ScenarioEvent(6.0, "fall.suspected", {
                "from_state": "walk", "impact_acc_g": 3.38,
            }),
            ScenarioEvent(7.517, "fall.confirmed", {
                "from_state": "fall_pending", "peak_acc_g": 3.38,
                "confirm_latency_ms": 1517, "still_duration_ms": 1517,
            }),
            ScenarioEvent(12.917, "alarm.cleared", {
                "to_state": "walk", "clear_reason": "auto_getup",
                "alarm_duration_ms": 5400,
            }),
        ],
        impact_acc_g=3.38,
    ),
    "quick_sitdown": Scenario(
        scenario_id="quick_sitdown",
        title="快速坐下误报抑制",
        description="3.15g 冲击进入待确认窗，但 0.8s 后恢复运动，边缘状态机判定取消，不建工单。",
        phases=_quick_sitdown_phases(),
        events=[
            ScenarioEvent(6.0, "fall.suspected", {
                "from_state": "walk", "impact_acc_g": 3.15,
            }),
            ScenarioEvent(6.83, "fall.cancelled", {
                "to_state": "walk", "cancel_reason": "motion_resumed",
                "duration_ms": 830, "peak_acc_g": 3.15,
            }),
        ],
        impact_acc_g=3.15,
    ),
    "outage_replay": Scenario(
        scenario_id="outage_replay",
        title="断网补传模拟",
        description="公网中断期间事件全部落盘缓存，恢复后按序补传（replayed_after_outage=true），服务端幂等去重零丢失。",
        phases=_fall_lying_phases(),
        events=[
            ScenarioEvent(6.0, "fall.suspected", {
                "from_state": "walk", "impact_acc_g": 3.42,
            }),
            ScenarioEvent(7.517, "fall.confirmed", {
                "from_state": "fall_pending", "peak_acc_g": 3.42,
                "confirm_latency_ms": 1517, "still_duration_ms": 1517,
            }),
        ],
        impact_acc_g=3.42,
    ),
}


def list_scenarios() -> list[dict]:
    return [
        {
            "scenario_id": s.scenario_id,
            "title": s.title,
            "duration_s": round(s.duration_s, 1),
            "description": s.description,
        }
        for s in SCENARIOS.values()
    ]


def get_scenario(scenario_id: str) -> Scenario | None:
    return SCENARIOS.get(scenario_id)


def generate_frames(scenario: Scenario, seed: int = 42) -> list[dict]:
    """合成 50 Hz 帧序列：t_ms / seq / acc(g) / gyro(°/s) / state。"""
    rng = random.Random(seed)
    frames: list[dict] = []
    t_ms = 0
    seq = 0
    for phase in scenario.phases:
        n = max(1, round(phase.duration_s * RATE_HZ))
        for i in range(n):
            local_t = i / RATE_HZ
            if phase.motion == "walk":
                acc = (
                    0.35 * math.sin(2 * math.pi * 1.6 * local_t) + 0.03 * rng.uniform(-1, 1),
                    0.20 * math.sin(2 * math.pi * 1.6 * local_t + 1.0) + 0.03 * rng.uniform(-1, 1),
                    1.0 + 0.12 * math.sin(2 * math.pi * 3.2 * local_t) + 0.03 * rng.uniform(-1, 1),
                )
                gyro = (
                    45 * math.sin(2 * math.pi * 1.6 * local_t) + 3 * rng.uniform(-1, 1),
                    30 * math.sin(2 * math.pi * 1.6 * local_t + 0.5) + 3 * rng.uniform(-1, 1),
                    25 * math.sin(2 * math.pi * 1.6 * local_t + 1.0) + 3 * rng.uniform(-1, 1),
                )
            elif phase.motion == "impact":
                if i == 0:
                    acc = (1.9, -1.3, 2.6)  # |a| ≈ 3.42g
                    gyro = (246.0, -180.0, 120.0)
                else:
                    acc = (0.04 * rng.uniform(-1, 1), -0.08, 1.0 + 0.03 * rng.uniform(-1, 1))
                    gyro = (1.5 * rng.uniform(-1, 1), 1.2 * rng.uniform(-1, 1), 2.0 * rng.uniform(-1, 1))
            elif phase.motion == "getup":
                acc = (0.5 * rng.uniform(-1, 1), 0.4 * rng.uniform(-1, 1), 1.0 + 0.2 * rng.uniform(-1, 1))
                gyro = (120 + 10 * rng.uniform(-1, 1), 80 + 8 * rng.uniform(-1, 1), 60 + 6 * rng.uniform(-1, 1))
            elif phase.motion == "still":
                acc = (0.04 * rng.uniform(-1, 1), -0.08 + 0.02 * rng.uniform(-1, 1), 1.0 + 0.03 * rng.uniform(-1, 1))
                gyro = (1.5 * rng.uniform(-1, 1), 1.2 * rng.uniform(-1, 1), 2.0 * rng.uniform(-1, 1))
            else:  # idle
                acc = (0.02 * rng.uniform(-1, 1), -0.01 * rng.uniform(-1, 1), 1.0 + 0.02 * rng.uniform(-1, 1))
                gyro = (2 * rng.uniform(-1, 1), 1.5 * rng.uniform(-1, 1), 2.5 * rng.uniform(-1, 1))
            frames.append({
                "t_ms": t_ms,
                "seq": seq,
                "acc": acc,
                "gyro": gyro,
                "state": phase.state,
            })
            t_ms += DT_MS
            seq += 1
    return frames
