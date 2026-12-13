"""规则模板 Fallback（创新点④ 降级机制）。

大模型不可用/超时/限流时，确定性规则模板保证：
- 解读在 <= 500ms 内生成；
- 告警与详情页绝不"卡死在空白页"。
"""
from app.schemas.api import RecommendedAction

PROMPT_VERSION = "v2-fallback"


def build_fallback(features: dict) -> dict:
    peak = features.get("peak_acc_g", 0.0)
    still_ms = features.get("still_duration_ms", 0)
    cleared = bool(features.get("alarm_cleared"))
    alone = bool(features.get("living_alone", True))
    confirm_ms = features.get("confirm_latency_ms", 0)

    if cleared:
        severity = "low"
        headline = "跌倒后老人已自行起身活动，现场告警已解除"
        narrative = (
            f"可穿戴设备检测到 {peak:.2f}g 冲击并经 {confirm_ms}ms 静止确认窗判定跌倒。"
            f"随后检测到持续起身活动，现场告警已自动解除。"
            f"老人当前已恢复活动，但跌倒原因与身体状况仍需人工确认。"
        )
        risk = [
            f"冲击峰值 {peak:.2f}g (>3.0g)",
            "曾发生跌倒但已自行起身，需排查跌倒诱因",
        ]
        actions = [
            RecommendedAction(priority=1, action="电话回访确认状况", detail="尽快致电老人确认是否受伤、能否正常活动"),
            RecommendedAction(priority=2, action="记录本次事件", detail="将本次跌倒与起身情况记入照护档案，必要时安排上门查看"),
        ]
        caregiver = "老人已自行起身，请电话回访确认状况并记录本次事件。"
        family = "老人今天发生了一次跌倒，设备显示已自行起身、恢复了活动。建议您抽空打个电话确认一下身体状况。"
    elif peak >= 4.0 or alone:
        severity = "critical"
        headline = "高冲击跌倒后持续静止，需立即联络核实"
        narrative = (
            f"可穿戴设备检测到 {peak:.2f}g 强冲击，随后 {still_ms}ms 持续静止，"
            f"边缘端经 {confirm_ms}ms 确认窗判定跌倒成立。截至目前未检测到起身活动，"
            f"现场告警持续锁存，老人可能无法自行起身。"
        )
        risk = [
            f"冲击峰值 {peak:.2f}g (>3.0g)",
            f"{still_ms}ms 确认窗内无起身迹象",
            "独居场景下无人现场协助",
        ]
        actions = [
            RecommendedAction(priority=1, action="立即电话联络老人", detail="若无人接听或无法应答，立即启动紧急上门流程"),
            RecommendedAction(priority=2, action="通知紧急联系人/家属", detail="同步家属端告警，确认就近人员赶往现场"),
            RecommendedAction(priority=3, action="持续关注后续状态", detail="关注设备后续上报，若链路中断及时排查"),
        ]
        caregiver = "高冲击跌倒且持续静止，请立即电话联络；无人应答即启动紧急上门流程。"
        family = "设备检测到老人发生跌倒且暂未起身，平台已通知照护人员立即联络核实。请您保持电话畅通，我们会第一时间同步进展。"
    else:
        severity = "high"
        headline = "跌倒确认后未见起身活动，需尽快联络核实"
        narrative = (
            f"可穿戴设备检测到 {peak:.2f}g 冲击，经 {confirm_ms}ms 静止确认窗判定跌倒成立。"
            f"截至目前未检测到起身活动，现场告警仍在锁存，需要人工介入确认。"
        )
        risk = [
            f"冲击峰值 {peak:.2f}g (>3.0g)",
            f"{still_ms}ms 确认窗内无起身迹象",
        ]
        actions = [
            RecommendedAction(priority=1, action="电话联络老人", detail="确认老人意识与受伤情况"),
            RecommendedAction(priority=2, action="安排就近人员上门", detail="电话无人接听或老人自述不适时，安排上门查看"),
        ]
        caregiver = "跌倒已确认且未见起身，请尽快电话联络老人并视情况安排上门。"
        family = "设备检测到老人发生跌倒，目前未检测到起身活动。照护人员正在联络核实，请您留意后续通知。"

    return {
        "status": "fallback",
        "severity": severity,
        "headline": headline,
        "narrative": narrative,
        "risk_factors": risk,
        "recommended_actions": [a.model_dump() for a in actions],
        "caregiver_brief": caregiver,
        "family_notice": family,
        "motion_semantics": features.get("motion_semantics") or {"available": False, "phases": []},
        "knowledge_citations": [],
        "reasoning_steps": [],
        "model_meta": {
            "provider": "rule_based_fallback",
            "model": "deterministic_template",
            "prompt_version": PROMPT_VERSION,
            "route_tier": "fallback",
            "rag_mode": features.get("rag_mode", "local_bm25"),
            "latency_ms": 0,
            "is_fallback": True,
        },
    }
