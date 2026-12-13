"""大模型事件解读流水线（v2：50 Hz 时序语义 + 老人画像 + 双模 RAG + MaaS fast 路由）。

- 正常路径：50 Hz 时序特征提取 + 老人健康画像 + 适老护理知识库检索 → MaaS fast 模型 JSON 解读 → Pydantic 二次校验；
- 降级路径：超时/异常/未配置 → 确定性规则模板 Fallback（<=500ms），保留运动阶段锚点；
- 完成后：落库 + 生成家属通知 + WS 推送 incident.ai_ready / notification.created。
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm_client
from app.ai.fallback import build_fallback
from app.ai.motion_semantics import extract_motion_semantics
from app.ai.rag import retrieve_knowledge
from app.core.ids import new_id
from app.core.timeutil import now_iso
from app.db.base import session_scope
from app.models.entities import (
    Clip,
    EdgeEvent,
    Elder,
    Incident,
    Interpretation,
    Notification,
    User,
)
from app.schemas.api import RecommendedAction
from app.services import ws_broker

logger = logging.getLogger(__name__)

PROMPT_VERSION = "v2"
_MAX_CLIP_WAIT_S = 10.0
_PROMPT_PATH = Path(__file__).parent / "prompts" / PROMPT_VERSION / "interpret_system.md"


class LLMInterpretation(BaseModel):
    """模型输出二次校验模型。"""
    model_config = ConfigDict(extra="forbid")

    severity: str = Field(pattern="^(low|medium|high|critical)$")
    headline: str = Field(min_length=4, max_length=120)
    narrative: str = Field(min_length=10, max_length=2000)
    risk_factors: list[str] = Field(min_length=0, max_length=10)
    recommended_actions: list[RecommendedAction] = Field(min_length=0, max_length=10)
    caregiver_brief: str = Field(min_length=2, max_length=500)
    family_notice: str = Field(min_length=2, max_length=500)
    reasoning_steps: list[str] = Field(default_factory=list, max_length=8)
    cited_kb_ids: list[str] = Field(default_factory=list, max_length=6)


def load_system_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")


def _build_rag_query_and_tags(
    incident: Incident,
    elder: Elder | None,
    semantics: dict,
) -> tuple[str, list[str]]:
    profile = dict((elder.health_profile if elder else None) or {})
    tags: list[str] = []
    if elder and elder.living_mode == "居家独居":
        tags.append("独居")
    if elder and elder.age and elder.age >= 75:
        tags.append("高龄")
    if incident.edge_status.startswith("cleared_"):
        tags.extend(["自行起身", "alarm_cleared"])
    else:
        tags.extend(["持续静止", "no_getup"])
    if incident.peak_acc_g >= 3.8:
        tags.append("高冲击")
    if semantics.get("secondary_impact_detected"):
        tags.extend(["二次磕碰", "secondary_impact"])
    if semantics.get("struggle_attempt_count", 0) > 0:
        tags.extend(["挣扎", "struggle"])
    if semantics.get("posture_shift_label") == "lying_transition":
        tags.append("lying_transition")
    for item in profile.get("chronic_conditions", []) or []:
        tags.append(str(item))
    for item in profile.get("home_hazards", []) or []:
        tags.append(str(item))
    if profile.get("mobility_aid") and profile.get("mobility_aid") != "无":
        tags.append(str(profile["mobility_aid"]))
    if profile.get("fall_history_90d", 0) > 0:
        tags.append("既往跌倒")
    if "降压" in str(profile.get("care_notes", "")):
        tags.append("降压药")

    query = (
        f"跌倒处置 峰值{incident.peak_acc_g:.1f}g "
        f"{'已起身' if incident.edge_status.startswith('cleared_') else '持续静止'} "
        f"{' '.join(tags)}"
    )
    return query, tags


def build_features(
    incident: Incident,
    confirmed: EdgeEvent,
    clip: Clip | None,
    elder: Elder | None,
    *,
    motion_semantics: dict | None = None,
    recent_incidents_90d: int = 0,
    recent_near_miss_7d: int = 0,
    knowledge_cards: list[dict] | None = None,
    rag_mode: str = "local_bm25",
) -> dict:
    p = confirmed.payload
    semantics = motion_semantics if motion_semantics is not None else extract_motion_semantics(clip, incident.incident_id)
    profile = dict((elder.health_profile if elder else None) or {})
    features = {
        "peak_acc_g": p.get("peak_acc_g", incident.peak_acc_g),
        "confirm_latency_ms": p.get("confirm_latency_ms", incident.confirm_latency_ms),
        "still_duration_ms": p.get("still_duration_ms", 0),
        "still_window_ms": p.get("still_window_ms", 1500),
        "alarm_cleared": incident.edge_status.startswith("cleared_"),
        "source": incident.source,
        "replayed_after_outage": confirmed.replayed_after_outage,
        "living_alone": bool(elder and elder.living_mode == "居家独居"),
        "elder_age": elder.age if elder else None,
        "recent_incidents_90d": recent_incidents_90d,
        "recent_near_miss_7d": recent_near_miss_7d,
        "health_profile": profile,
        "motion_semantics": semantics,
        "knowledge_cards": [
            {
                "kb_id": c["kb_id"],
                "title": c["title"],
                "category": c["category"],
                "source": c["source"],
                "summary": c["summary"],
            }
            for c in (knowledge_cards or [])
        ],
        "rag_mode": rag_mode,
    }
    if clip is not None:
        features["clip"] = {
            "rate_hz": clip.rate_hz,
            "sample_count": len(clip.rows or []),
            "impact_index": clip.impact_index,
            "confirm_index": clip.confirm_index,
        }
    return features


async def prepare_features(
    session: AsyncSession,
    incident: Incident,
    confirmed: EdgeEvent,
    clip: Clip | None,
    elder: Elder | None,
) -> dict:
    now_utc = datetime.now(tz=timezone.utc).replace(tzinfo=None)
    recent_incidents_90d = 0
    recent_near_miss_7d = 0
    if incident.elder_id:
        recent_incidents_90d = int((await session.execute(
            select(func.count(Incident.id)).where(
                Incident.elder_id == incident.elder_id,
                Incident.created_at >= now_utc - timedelta(days=90),
            )
        )).scalar_one() or 0)
    if incident.device_id:
        recent_near_miss_7d = int((await session.execute(
            select(func.count(EdgeEvent.id)).where(
                EdgeEvent.device_id == incident.device_id,
                EdgeEvent.type == "fall.cancelled",
                EdgeEvent.created_at >= now_utc - timedelta(days=7),
            )
        )).scalar_one() or 0)

    semantics = extract_motion_semantics(clip, incident.incident_id)
    query, tags = _build_rag_query_and_tags(incident, elder, semantics)
    cards, rag_mode = await retrieve_knowledge(
        query,
        tags=tags,
        categories=["emergency_triage", "chronic_care", "home_safety"],
        top_k=4,
    )
    return build_features(
        incident,
        confirmed,
        clip,
        elder,
        motion_semantics=semantics,
        recent_incidents_90d=recent_incidents_90d,
        recent_near_miss_7d=recent_near_miss_7d,
        knowledge_cards=cards,
        rag_mode=rag_mode,
    )


async def interpret_incident(incident_id: str) -> None:
    """解读一个工单并完成落库/通知/推送；任何失败都保证 Fallback 落地。"""
    async with session_scope() as session:
        incident = (await session.execute(
            select(Incident).where(Incident.incident_id == incident_id)
        )).scalar_one_or_none()
        if incident is None:
            logger.warning("解读任务指向不存在的工单: %s", incident_id)
            return

        confirmed = (await session.execute(
            select(EdgeEvent).where(EdgeEvent.event_id == incident.event_id)
        )).scalar_one()
        wait_started = time.perf_counter()
        clip = None
        while time.perf_counter() - wait_started < _MAX_CLIP_WAIT_S:
            async with session_scope() as wait_session:
                clip = (await wait_session.execute(
                    select(Clip).where(Clip.event_id == incident.event_id)
                )).scalar_one_or_none()
            if clip is not None:
                break
            await asyncio.sleep(0.1)
        elder = (await session.execute(
            select(Elder).where(Elder.elder_id == incident.elder_id)
        )).scalar_one_or_none()

        features = await prepare_features(session, incident, confirmed, clip, elder)
        result = await _generate(features)
        await _save_and_notify(session, incident, result)


async def _generate(features: dict) -> dict:
    started = time.perf_counter()
    try:
        llm_payload = {k: v for k, v in features.items() if k != "rag_mode"}
        content = await llm_client.chat_json(
            load_system_prompt(),
            json.dumps(llm_payload, ensure_ascii=False),
            tier="fast",
        )
        parsed = LLMInterpretation.model_validate(llm_client.parse_json_object(content))
        latency_ms = int((time.perf_counter() - started) * 1000)
        route = llm_client.resolve_route("fast")

        cards_by_id = {c["kb_id"]: c for c in features.get("knowledge_cards", [])}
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

        return {
            "status": "ready",
            "severity": parsed.severity,
            "headline": parsed.headline,
            "narrative": parsed.narrative,
            "risk_factors": parsed.risk_factors,
            "recommended_actions": [a.model_dump() for a in parsed.recommended_actions],
            "caregiver_brief": parsed.caregiver_brief,
            "family_notice": parsed.family_notice,
            "motion_semantics": features.get("motion_semantics") or {"available": False, "phases": []},
            "knowledge_citations": citations,
            "reasoning_steps": parsed.reasoning_steps,
            "model_meta": {
                "provider": route.provider,
                "model": route.model,
                "prompt_version": PROMPT_VERSION,
                "route_tier": "fast",
                "rag_mode": features.get("rag_mode", "local_bm25"),
                "latency_ms": latency_ms,
                "is_fallback": False,
            },
        }
    except Exception as exc:  # noqa: BLE001 —— 任何失败（超时/限流/解析错误/未配置）一律降级
        logger.warning("大模型解读降级 Fallback: %s", exc)
        result = build_fallback(features)
        result["model_meta"]["latency_ms"] = int((time.perf_counter() - started) * 1000)
        return result


async def _save_and_notify(session: AsyncSession, incident: Incident, result: dict) -> None:
    interp = (await session.execute(
        select(Interpretation).where(Interpretation.incident_id == incident.incident_id)
    )).scalar_one_or_none()
    if interp is None:
        interp = Interpretation(incident_id=incident.incident_id)
        session.add(interp)

    interp.status = result["status"]
    interp.severity = result["severity"]
    interp.headline = result["headline"]
    interp.narrative = result["narrative"]
    interp.risk_factors = result["risk_factors"]
    interp.recommended_actions = result["recommended_actions"]
    interp.caregiver_brief = result["caregiver_brief"]
    interp.family_notice = result["family_notice"]
    interp.motion_semantics = result.get("motion_semantics") or {}
    interp.knowledge_citations = result.get("knowledge_citations") or []
    interp.reasoning_steps = result.get("reasoning_steps") or []
    interp.model_meta = result["model_meta"]
    interp.prompt_version = result["model_meta"].get("prompt_version", "")
    await session.flush()

    # 生成家属通知（绑定该老人的 family 用户）
    users = (await session.execute(
        select(User).where(User.role == "family")
    )).scalars().all()
    bound = [u for u in users if incident.elder_id in (u.bound_elder_ids or [])]

    notification_ids: list[str] = []
    for u in bound:
        notif = Notification(
            notification_id=new_id("ntf"),
            user_id=u.user_id,
            incident_id=incident.incident_id,
            headline=result["headline"],
            family_notice=result["family_notice"],
        )
        session.add(notif)
        notification_ids.append(notif.notification_id)
    await session.commit()

    topics = ["incidents"]
    if incident.elder_id:
        topics.append(f"elder:{incident.elder_id}")
    await ws_broker.publish(topics, "incident.ai_ready", {
        "incident_id": incident.incident_id,
        "interpretation": {
            "status": interp.status,
            "severity": interp.severity,
            "headline": interp.headline,
            "narrative": interp.narrative,
            "risk_factors": interp.risk_factors,
            "recommended_actions": interp.recommended_actions,
            "caregiver_brief": interp.caregiver_brief,
            "family_notice": interp.family_notice,
            "motion_semantics": interp.motion_semantics,
            "knowledge_citations": interp.knowledge_citations,
            "reasoning_steps": interp.reasoning_steps,
            "model_meta": interp.model_meta,
        },
    })
    for u, nid in zip(bound, notification_ids):
        await ws_broker.publish([f"me:notifications:{u.user_id}"], "notification.created", {
            "notification_id": nid,
            "incident_id": incident.incident_id,
            "headline": result["headline"],
            "family_notice": result["family_notice"],
            "created_at": now_iso(),
        })
