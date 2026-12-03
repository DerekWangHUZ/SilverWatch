"""内置演示场景注册表：映射到 device-bridge 重放引擎的合成 CSV。

场景到数据集的对应关系见 device-bridge/README.md「成员 A 接入清单」，
quick_sitdown 使用 bump_walk_sit.csv（碰撞后继续走动再坐下，非跌倒退出），
outage_replay 与 fall_lying 同源，仅叠加断网补传模拟。
"""
import csv
from dataclasses import dataclass
from pathlib import Path

REPLAY_DEVICE_ID = "bs-replay01"
_DATASETS_DIR = Path(__file__).resolve().parent.parent.parent / "datasets" / "synthetic"


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    title: str
    description: str
    csv_name: str
    duration_s: float
    simulate_outage: bool = False


def _csv_duration_s(csv_name: str) -> float:
    with (_DATASETS_DIR / csv_name).open(encoding="utf-8-sig", newline="") as handle:
        rows = [
            row for row in csv.reader(handle)
            if row and row[0].strip() not in ("", "Timestamp_ms")
        ]
    return int(float(rows[-1][0])) / 1000


def _scenario(scenario_id: str, title: str, description: str,
              csv_name: str, simulate_outage: bool = False) -> Scenario:
    return Scenario(
        scenario_id=scenario_id,
        title=title,
        description=description,
        csv_name=csv_name,
        duration_s=round(_csv_duration_s(csv_name), 1),
        simulate_outage=simulate_outage,
    )


SCENARIOS: dict[str, Scenario] = {
    "fall_lying": _scenario(
        "fall_lying",
        "真实跌倒后躺平未起",
        "走动中发生 3.42g 冲击，1.5s 静止确认窗判定跌倒成立，随后持续躺平未起身，现场告警锁存。",
        "fall_lying.csv",
    ),
    "fall_getup": _scenario(
        "fall_getup",
        "跌倒后自行爬起",
        "跌倒确认约 0.9 秒后老人起身活动，现场告警自动解除，但人工处置工单保持待办。",
        "fall_getup.csv",
    ),
    "quick_sitdown": _scenario(
        "quick_sitdown",
        "快速坐下误报抑制",
        "碰撞后继续走动再坐下，4 秒观察上限到期按非跌倒取消，不建工单。",
        "bump_walk_sit.csv",
    ),
    "outage_replay": _scenario(
        "outage_replay",
        "断网补传模拟",
        "公网中断期间事件全部落盘缓存，恢复后按序补传（replayed_after_outage=true），服务端幂等去重零丢失。",
        "fall_lying.csv",
        simulate_outage=True,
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
