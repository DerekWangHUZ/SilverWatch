"""双轨工单状态机（§2.2.2）。

- care_status 仅由照护员动作驱动；edge_status 仅由边缘事件驱动；
- alarm.cleared 只更新 edge_status，绝不自动关闭人工处置工单。
"""
from app.core.errors import problem_409

# action -> {当前状态: 目标状态}
CARE_TRANSITIONS: dict[str, dict[str, str]] = {
    "ack": {"open": "acknowledged"},
    "dispatch": {"acknowledged": "dispatched"},
    "resolve": {"acknowledged": "resolved", "dispatched": "resolved"},
    "mark_false_alarm": {"open": "false_alarm", "acknowledged": "false_alarm"},
}

TERMINAL_STATUSES = {"resolved", "false_alarm"}


def next_care_status(current: str, action: str) -> str:
    """合法返回目标状态；非法迁跃抛 409 INVALID_STATE_TRANSITION。"""
    table = CARE_TRANSITIONS.get(action)
    if table is None:
        raise problem_409("INVALID_STATE_TRANSITION", f"未知动作: {action}")
    target = table.get(current)
    if target is None:
        raise problem_409(
            "INVALID_STATE_TRANSITION",
            f"工单当前 care_status={current}，不允许执行动作 {action}",
        )
    return target


def edge_status_from_clear_reason(reason: str) -> str:
    if reason == "auto_getup":
        return "cleared_auto_getup"
    if reason == "manual_key":
        return "cleared_manual_key"
    raise problem_409("INVALID_STATE_TRANSITION", f"未知告警解除原因: {reason}")
