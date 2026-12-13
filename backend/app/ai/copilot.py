"""AI 照护副驾驶（Care Copilot）：上下文装配、多轮问答与一键草稿生成。

严格权限与隐私边界：
- 所有上下文装配严格限定在单个 elder_id 范围内；
- family 角色自动隐藏照护员内部备注，且回复自动切换为温和去术语视角；
- 所有用户输入先经过 privacy.scan_privacy() 扫描。
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm_client
from app.ai.proactive import evaluate_elder_risk
from app.ai.rag import retrieve_knowledge
from app.core.errors import ApiProblem, problem_403, problem_404
from app.core.ids import new_id
from app.models.entities import (
    CareAction,
    CopilotMessage,
    Elder,
    Incident,
    Interpretation,
    ProactiveAlert,
    User,
)
from app.schemas.api import (
    CopilotChatResponse,
    CopilotDraftResponse,
    CopilotHistoryItem,
    KnowledgeCitation,
)
from app.services.privacy import scan_privacy

logger = logging.getLogger(__name__)

PROMPT_VERSION = "v2"
_COPILOT_PROMPT_PATH = Path(__file__).parent / "prompts" / PROMPT_VERSION / "copilot_system.md"
_DRAFT_PROMPT_PATH = Path(__file__).parent / "prompts" / PROMPT_VERSION / "draft_system.md"


class CopilotLLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=5, max_length=1200)
    evidence_points: list[str] = Field(default_factory=list, max_length=6)
    suggested_followups: list[str] = Field(default_factory=list, max_length=5)
    cited_kb_ids: list[str] = Field(default_factory=list, max_length=4)


class DraftLLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=2, max_length=80)
    content: str = Field(min_length=10, max_length=1500)
    checklist: list[str] = Field(default_factory=list, max_length=8)
    cited_kb_ids: list[str] = Field(default_factory=list, max_length=4)


def session_key_for(elder_id: str, incident_id: str | None, user_id: str) -> str:
    return f"{elder_id}:{incident_id or 'general'}:{user_id}"


async def _assemble_context(
    session: AsyncSession,
    elder_id: str,
    user: User,
    incident_id: str | None,
    query_text: str,
) -> tuple[dict, list[dict], str]:
    elder = (await session.execute(
        select(Elder).where(Elder.elder_id == elder_id)
    )).scalar_one_or_none()
    if elder is None:
        raise problem_404("老人档案不存在")

    profile = dict(elder.health_profile or {})
    if user.role == "family":
        profile.pop("care_notes", None)

    latest_alert = (await session.execute(
        select(ProactiveAlert)
        .where(ProactiveAlert.elder_id == elder_id)
        .order_by(ProactiveAlert.created_at.desc(), ProactiveAlert.id.desc())
    )).scalars().first()
    if latest_alert is not None:
        risk_ctx = {
            "risk_score": latest_alert.risk_score,
            "risk_level": latest_alert.risk_level,
            "signals": latest_alert.signals or [],
            "summary": latest_alert.family_tip if user.role == "family" else latest_alert.summary,
        }
    else:
        quick = await evaluate_elder_risk(session, elder_id, persist=False, allow_llm=False)
        risk_ctx = {
            "risk_score": quick.risk_score,
            "risk_level": quick.risk_level,
            "signals": [s.model_dump() for s in quick.signals],
            "summary": quick.family_tip if user.role == "family" else quick.summary,
        }

    recent_rows = (await session.execute(
        select(Incident, Interpretation)
        .outerjoin(Interpretation, Interpretation.incident_id == Incident.incident_id)
        .where(Incident.elder_id == elder_id)
        .order_by(Incident.created_at.desc())
        .limit(5)
    )).all()
    recent_incidents = [
        {
            "incident_id": inc.incident_id,
            "care_status": inc.care_status,
            "edge_status": inc.edge_status,
            "peak_acc_g": inc.peak_acc_g,
            "confirmed_at": inc.confirmed_at,
            "headline": interp.headline if interp else "",
            "severity": interp.severity if interp else "",
        }
        for inc, interp in recent_rows
    ]

    focus_incident: dict | None = None
    if incident_id:
        inc = (await session.execute(
            select(Incident).where(
                Incident.incident_id == incident_id,
                Incident.elder_id == elder_id,
            )
        )).scalar_one_or_none()
        if inc is None:
            raise problem_404("工单不存在或不属于该老人")
        interp = (await session.execute(
            select(Interpretation).where(Interpretation.incident_id == inc.incident_id)
        )).scalar_one_or_none()
        actions: list[dict] = []
        if user.role != "family":
            act_rows = (await session.execute(
                select(CareAction)
                .where(CareAction.incident_id == inc.incident_id)
                .order_by(CareAction.created_at.asc())
            )).scalars().all()
            actions = [
                {"action": a.action, "actor": a.actor_name, "note": a.note}
                for a in act_rows
            ]
        focus_incident = {
            "incident_id": inc.incident_id,
            "care_status": inc.care_status,
            "edge_status": inc.edge_status,
            "peak_acc_g": inc.peak_acc_g,
            "confirm_latency_ms": inc.confirm_latency_ms,
            "confirmed_at": inc.confirmed_at,
            "interpretation": {
                "severity": interp.severity,
                "headline": interp.headline,
                "narrative": interp.family_notice if user.role == "family" else interp.narrative,
                "motion_semantics": interp.motion_semantics or {},
                "reasoning_steps": interp.reasoning_steps or [],
            } if interp else None,
            "care_actions": actions,
        }

    tags: list[str] = []
    for c in profile.get("chronic_conditions", []) or []:
        tags.append(str(c))
    for h in profile.get("home_hazards", []) or []:
        tags.append(str(h))
    for sig in risk_ctx.get("signals", []):
        if isinstance(sig, dict) and sig.get("code"):
            tags.append(str(sig["code"]))
    if focus_incident and focus_incident.get("interpretation"):
        sem = focus_incident["interpretation"].get("motion_semantics") or {}
        if sem.get("secondary_impact_detected"):
            tags.append("secondary_impact")
        if sem.get("struggle_attempt_count", 0) > 0:
            tags.append("struggle")

    cards, rag_mode = await retrieve_knowledge(
        f"{query_text} {' '.join(tags)}",
        tags=tags,
        top_k=3,
    )

    context = {
        "user_role": user.role,
        "elder": {
            "elder_id": elder.elder_id,
            "display_name": elder.display_name,
            "age": elder.age,
            "living_mode": elder.living_mode,
            "health_profile": profile,
        },
        "proactive_risk": risk_ctx,
        "recent_incidents": recent_incidents,
        "focus_incident": focus_incident,
        "knowledge_cards": [
            {
                "kb_id": c["kb_id"],
                "title": c["title"],
                "category": c["category"],
                "source": c["source"],
                "summary": c["summary"],
            }
            for c in cards
        ],
    }
    return context, cards, rag_mode


def _fallback_copilot_answer(
    context: dict, cards: list[dict], question: str
) -> tuple[str, list[str], list[str], list[dict]]:
    elder = context["elder"]
    profile = elder["health_profile"]
    risk = context["proactive_risk"]
    focus = context.get("focus_incident")
    is_family = context["user_role"] == "family"
    conditions = "、".join(profile.get("chronic_conditions") or []) or "暂无记录"
    hazards = "、".join(profile.get("home_hazards") or []) or "暂无记录"

    evidence: list[str] = [
        f"健康画像：{elder['living_mode']}，慢病 {conditions}",
        f"10 Hz 前兆评分：{risk['risk_score']}/100（{risk['risk_level']}）",
    ]
    if focus:
        evidence.append(
            f"当前工单 {focus['incident_id']}：峰值 {focus['peak_acc_g']:.2f}g，状态 {focus['edge_status']}"
        )
    elif context["recent_incidents"]:
        latest = context["recent_incidents"][0]
        evidence.append(
            f"最近事件：{latest['confirmed_at']}（{latest['peak_acc_g']:.2f}g / {latest['care_status']}）"
        )

    if focus and any(k in question for k in ("搬动", "注意", "风险", "为什么", "处置", "过程")):
        sem = (focus.get("interpretation") or {}).get("motion_semantics") or {}
        sec_tip = "波形检测到二次磕碰/回弹，需重点排查头部或局部疼痛。" if sem.get("secondary_impact_detected") else ""
        if is_family:
            answer = (
                f"{elder['display_name']}本次事件峰值 {focus['peak_acc_g']:.2f}g，结合其慢病（{conditions}），"
                "建议先电话确认意识与疼痛部位；如老人主诉髋部、腰背痛或无法自行起身，切勿强行搀扶搬动，请等待专业人员协助。"
                + sec_tip
            )
        else:
            answer = (
                f"针对 {elder['display_name']}（{conditions}，隐患：{hazards}），"
                f"当前工单峰值 {focus['peak_acc_g']:.2f}g（{focus['edge_status']}）。"
                f"{sec_tip}建议优先电话核实意识与疼痛部位，避免对骨质疏松高危老人盲目搬动。"
            )
    elif any(k in question for k in ("前兆", "夜间", "趋势", "最近", "7天", "基线")):
        sig_names = "、".join(s.get("label", "") for s in risk.get("signals", [])) or "暂无显著异常信号"
        answer = (
            f"{elder['display_name']}近 7 天前兆风险评分 {risk['risk_score']}/100，监测信号：{sig_names}。"
            f"{risk.get('summary', '')} 居家重点排查项：{hazards}。"
        )
    else:
        top_guide = cards[0]["summary"] if cards else "建议持续关注活动趋势并核实居家防滑与夜间照明。"
        answer = (
            f"结合 {elder['display_name']} 的实时档案（{elder['living_mode']}，慢病：{conditions}）与近期遥测，"
            f"当前前兆风险 {risk['risk_score']}/100。护理要点：{top_guide}"
        )

    followups = (
        ["居家环境有哪些重点改造建议？", "近期夜间活动或起夜有变化吗？", "如何生成居家自查清单？"]
        if is_family
        else ["结合慢病现场处置要注意什么？", "近 7 天前兆信号具体有哪些？", "帮我生成电话回访提纲"]
    )
    citations = [
        {
            "kb_id": c["kb_id"],
            "title": c["title"],
            "category": c["category"],
            "source": c["source"],
        }
        for c in cards[:2]
    ]
    return answer, evidence, followups, citations


async def chat_with_copilot(
    session: AsyncSession,
    elder_id: str,
    user: User,
    question: str,
    incident_id: str | None = None,
) -> CopilotChatResponse:
    violation = scan_privacy({"question": question}, "copilot_question")
    if violation:
        raise ApiProblem(422, "Unprocessable Entity", "PRIVACY_VIOLATION", violation)

    started = time.perf_counter()
    skey = session_key_for(elder_id, incident_id, user.user_id)
    context, cards, rag_mode = await _assemble_context(
        session, elder_id, user, incident_id, question
    )

    history_rows = (await session.execute(
        select(CopilotMessage)
        .where(CopilotMessage.elder_id == elder_id, CopilotMessage.session_key == skey)
        .order_by(CopilotMessage.created_at.desc(), CopilotMessage.id.desc())
        .limit(6)
    )).scalars().all()
    history_rows = list(reversed(history_rows))

    user_msg = CopilotMessage(
        message_id=new_id("cpm"),
        elder_id=elder_id,
        incident_id=incident_id,
        session_key=skey,
        user_id=user.user_id,
        user_role=user.role,
        role="user",
        content=question,
    )
    session.add(user_msg)
    await session.flush()

    answer, evidence_points, suggested_followups, citations = _fallback_copilot_answer(
        context, cards, question
    )
    model_meta = {
        "provider": "rule_based_fallback",
        "model": "deterministic_template",
        "prompt_version": f"{PROMPT_VERSION}-fallback",
        "route_tier": "fallback",
        "rag_mode": rag_mode,
        "latency_ms": 0,
        "is_fallback": True,
    }

    try:
        messages = [
            {"role": "system", "content": _COPILOT_PROMPT_PATH.read_text(encoding="utf-8")},
            {
                "role": "user",
                "content": f"老人实时上下文：\n{json.dumps(context, ensure_ascii=False)}",
            },
        ]
        for h in history_rows:
            messages.append({"role": h.role, "content": h.content})
        messages.append({"role": "user", "content": question})

        raw = await llm_client.chat_messages(messages, tier="reasoning", json_mode=True)
        parsed = CopilotLLMOutput.model_validate(llm_client.parse_json_object(raw))
        route = llm_client.resolve_route("reasoning")
        cards_by_id = {c["kb_id"]: c for c in cards}
        citations = [
            {
                "kb_id": cards_by_id[kb_id]["kb_id"],
                "title": cards_by_id[kb_id]["title"],
                "category": cards_by_id[kb_id]["category"],
                "source": cards_by_id[kb_id]["source"],
            }
            for kb_id in dict.fromkeys(parsed.cited_kb_ids)
            if kb_id in cards_by_id
        ]
        answer = parsed.answer
        evidence_points = parsed.evidence_points
        suggested_followups = parsed.suggested_followups
        model_meta = {
            "provider": route.provider,
            "model": route.model,
            "prompt_version": PROMPT_VERSION,
            "route_tier": "reasoning",
            "rag_mode": rag_mode,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "is_fallback": False,
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("副驾驶对话降级 Fallback: %s", exc)
        model_meta["latency_ms"] = int((time.perf_counter() - started) * 1000)

    assistant_msg = CopilotMessage(
        message_id=new_id("cpm"),
        elder_id=elder_id,
        incident_id=incident_id,
        session_key=skey,
        user_id=user.user_id,
        user_role=user.role,
        role="assistant",
        content=answer,
        evidence_points=evidence_points,
        knowledge_citations=citations,
        suggested_followups=suggested_followups,
        model_meta=model_meta,
    )
    session.add(assistant_msg)
    await session.commit()

    return CopilotChatResponse(
        message_id=assistant_msg.message_id,
        elder_id=elder_id,
        incident_id=incident_id,
        answer=answer,
        evidence_points=evidence_points,
        knowledge_citations=[KnowledgeCitation.model_validate(c) for c in citations],
        suggested_followups=suggested_followups,
        model_meta=model_meta,
        created_at=assistant_msg.created_at.isoformat(),
    )


async def list_copilot_history(
    session: AsyncSession,
    elder_id: str,
    user: User,
    incident_id: str | None = None,
    limit: int = 20,
) -> list[CopilotHistoryItem]:
    if incident_id:
        inc = (await session.execute(
            select(Incident.id).where(
                Incident.incident_id == incident_id,
                Incident.elder_id == elder_id,
            )
        )).scalar_one_or_none()
        if inc is None:
            raise problem_404("工单不存在或不属于该老人")
    skey = session_key_for(elder_id, incident_id, user.user_id)
    rows = (await session.execute(
        select(CopilotMessage)
        .where(CopilotMessage.elder_id == elder_id, CopilotMessage.session_key == skey)
        .order_by(CopilotMessage.created_at.asc(), CopilotMessage.id.asc())
        .limit(limit)
    )).scalars().all()
    return [
        CopilotHistoryItem(
            message_id=r.message_id,
            role=r.role,
            content=r.content,
            evidence_points=list(r.evidence_points or []),
            knowledge_citations=[KnowledgeCitation.model_validate(c) for c in (r.knowledge_citations or [])],
            suggested_followups=list(r.suggested_followups or []),
            model_meta=dict(r.model_meta or {}),
            created_at=r.created_at.isoformat(),
        )
        for r in rows
    ]


def _fallback_draft(draft_type: str, context: dict, cards: list[dict]) -> tuple[str, str, list[str], list[dict]]:
    elder = context["elder"]
    name = elder["display_name"]
    profile = elder["health_profile"]
    conditions = "、".join(profile.get("chronic_conditions") or []) or "无特殊慢病"
    hazards = "、".join(profile.get("home_hazards") or []) or "无明显环境隐患记录"
    risk = context["proactive_risk"]
    focus = context.get("focus_incident")

    if draft_type == "care_note":
        title = f"{name} · 工单核查与处置备注"
        if focus:
            content = (
                f"【事件核查】{focus['confirmed_at']} 监测到 {focus['peak_acc_g']:.2f}g 冲击（当前现场状态：{focus['edge_status']}）。"
                f"老人基础慢病：{conditions}；居家隐患：{hazards}。"
                "已致电核实意识、主诉疼痛部位及能否自主活动，并同步提醒勿盲目用力起身，后续按风险等级持续跟进。"
            )
        else:
            content = f"【主动关怀记录】老人 {name}（{conditions}），当前前兆评分 {risk['risk_score']}/100。已电话核实近期起夜与精神状态，提醒注意防滑与慢起。"
        checklist = ["核实老人意识清晰度与疼痛部位", "确认是否已通知绑定家属", "复核居家照明与地面防滑"]
    elif draft_type == "shift_handover":
        title = f"{name} · 照护交接班纪要"
        content = (
            f"交接对象：{name}（{elder['age'] or '未知'}岁，{elder['living_mode']}，慢病：{conditions}）。"
            f"当前 10 Hz 前兆风险 {risk['risk_score']}/100（{risk['risk_level']}），近期工单 {len(context['recent_incidents'])} 条。"
            f"下班次重点关注夜间起夜时段响应及居家隐患（{hazards}）提醒。"
        )
        checklist = ["重点关注夜间 22:00–06:00 告警动态", "跟进未闭环工单电话回访", "确认紧急联系人通讯畅通"]
    elif draft_type == "family_checklist":
        title = f"{name} · 居家适老防跌自查清单"
        content = (
            f"结合 {name} 近期活动与居家环境特点（{hazards}），建议本周末对照以下要点逐项排查改造，"
            "帮助长辈降低夜间起夜与日常走动滑倒风险。"
        )
        checklist = [
            "床边与走廊加装暖色红外感应夜灯",
            "卫生间铺设防滑垫并评估加装扶手",
            "提醒长辈醒后遵循“平躺-坐起-站稳”各 30 秒慢起",
            "确认手杖/助行器高度与底部防滑垫完好",
        ]
    else:  # callback_script
        title = f"{name} · 电话回访沟通提纲"
        content = (
            f"“{name}您好，我是照护中心工作人员。刚才设备提示您家里有一次动作变化，特意打来问候一下："
            "1) 您现在意识清楚吗，有没有头晕或胸闷？"
            "2) 髋部、腰背或膝盖有没有疼痛？（如不适请先原地休息，不要硬撑起身）"
            f"3) 记得按时监测血压并注意夜间开灯慢行。”（慢病参考：{conditions}）"
        )
        checklist = ["确认意识清醒与言语流畅", "排查髋部/腰背/头部疼痛", "提醒慢起与夜间开灯"]

    citations = [
        {
            "kb_id": c["kb_id"],
            "title": c["title"],
            "category": c["category"],
            "source": c["source"],
        }
        for c in cards[:2]
    ]
    return title, content, checklist, citations


async def generate_draft(
    session: AsyncSession,
    elder_id: str,
    user: User,
    draft_type: str,
    incident_id: str | None = None,
) -> CopilotDraftResponse:
    if draft_type in ("care_note", "shift_handover") and user.role == "family":
        raise problem_403("家属账号无权生成机构处置或交接班草稿")

    started = time.perf_counter()
    context, cards, rag_mode = await _assemble_context(
        session, elder_id, user, incident_id, f"生成草稿 {draft_type}"
    )
    title, content, checklist, citations = _fallback_draft(draft_type, context, cards)
    model_meta = {
        "provider": "rule_based_fallback",
        "model": "deterministic_template",
        "prompt_version": f"{PROMPT_VERSION}-fallback",
        "route_tier": "fallback",
        "rag_mode": rag_mode,
        "latency_ms": 0,
        "is_fallback": True,
    }

    try:
        llm_in = {"draft_type": draft_type, **context}
        raw = await llm_client.chat_json(
            _DRAFT_PROMPT_PATH.read_text(encoding="utf-8"),
            json.dumps(llm_in, ensure_ascii=False),
            tier="reasoning",
        )
        parsed = DraftLLMOutput.model_validate(llm_client.parse_json_object(raw))
        route = llm_client.resolve_route("reasoning")
        cards_by_id = {c["kb_id"]: c for c in cards}
        citations = [
            {
                "kb_id": cards_by_id[kb_id]["kb_id"],
                "title": cards_by_id[kb_id]["title"],
                "category": cards_by_id[kb_id]["category"],
                "source": cards_by_id[kb_id]["source"],
            }
            for kb_id in dict.fromkeys(parsed.cited_kb_ids)
            if kb_id in cards_by_id
        ]
        title = parsed.title
        content = parsed.content
        checklist = parsed.checklist
        model_meta = {
            "provider": route.provider,
            "model": route.model,
            "prompt_version": PROMPT_VERSION,
            "route_tier": "reasoning",
            "rag_mode": rag_mode,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "is_fallback": False,
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("副驾驶草稿生成降级 Fallback: %s", exc)
        model_meta["latency_ms"] = int((time.perf_counter() - started) * 1000)

    return CopilotDraftResponse(
        draft_type=draft_type,
        title=title,
        content=content,
        checklist=checklist,
        knowledge_citations=[KnowledgeCitation.model_validate(c) for c in citations],
        model_meta=model_meta,
    )
