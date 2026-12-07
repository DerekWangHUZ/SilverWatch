"""大模型事件解读流水线（创新点④）。

事件 + clip 关键运动特征 → 结构化 Interpretation：
- 正常路径：OpenAI Compatible API（厂商无关）→ JSON 解读 → Pydantic 二次校验；
- 降级路径：超时(4s)/异常/未配置 → 确定性规则模板 Fallback（<=500ms）；
- 完成后：落库 + 生成家属通知 + WS 推送 incident.ai_ready / notification.created。
"""
import json
import logging
import time
import asyncio
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm_client
from app.ai.fallback import build_fallback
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
from app.services import ws_broker

logger = logging.getLogger(__name__)

PROMPT_VERSION = "v1"
_MAX_CLIP_WAIT_S = 10.0
_PROMPT_PATH = Path(__file__).parent / "prompts" / PROMPT_VERSION / "interpret_system.md"


class LLMInterpretation(BaseModel):
    """模型输出二次校验模型。"""
    model_config = ConfigDict(extra="forbid")

    severity: str = Field(pattern="^(low|medium|high|critical)$")
    headline: str = Field(min_length=4, max_length=120)
    narrative: str = Field(min_length=10, max_length=2000)
    risk_factors: list[str] = Field(min_length=0, max_length=10)
    recommended_actions: list[dict] = Field(min_length=0, max_length=10)
    caregiver_brief: str = Field(min_length=2, max_length=500)
    family_notice: str = Field(min_length=2, max_length=500)


def load_system_prompt() -> str:
    return _PROMPT_PATH.read_text(encoding="utf-8")


def build_features(
    incident: Incident, confirmed: EdgeEvent, clip: Clip | None, elder: Elder | None
) -> dict:
    p = confirmed.payload
    features = {
        "peak_acc_g": p.get("peak_acc_g", incident.peak_acc_g),
        "confirm_latency_ms": p.get("confirm_latency_ms", incident.confirm_latency_ms),
        "still_duration_ms": p.get("still_duration_ms", 0),
        "still_window_ms": p.get("still_window_ms", 1500),
        "alarm_cleared": incident.edge_status.startswith("cleared_"),
        "source": incident.source,
        "replayed_after_outage": confirmed.replayed_after_outage,
        "living_alone": bool(elder and elder.living_mode == "居家独居"),
    }
    if clip is not None:
        features["clip"] = {
            "rate_hz": clip.rate_hz,
            "sample_count": len(clip.rows or []),
            "impact_index": clip.impact_index,
            "confirm_index": clip.confirm_index,
        }
    return features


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

        features = build_features(incident, confirmed, clip, elder)
        result = await _generate(features)
        await _save_and_notify(session, incident, result)


async def _generate(features: dict) -> dict:
    started = time.perf_counter()
    try:
        content = await llm_client.chat_json(
            load_system_prompt(),
            json.dumps(features, ensure_ascii=False),
        )
        parsed = LLMInterpretation.model_validate(json.loads(content))
        latency_ms = int((time.perf_counter() - started) * 1000)
        from urllib.parse import urlparse

        from app.core.config import get_settings
        s = get_settings()
        provider = urlparse(s.llm_base_url).hostname or s.llm_base_url or "unknown"
        return {
            "status": "ready",
            "severity": parsed.severity,
            "headline": parsed.headline,
            "narrative": parsed.narrative,
            "risk_factors": parsed.risk_factors,
            "recommended_actions": parsed.recommended_actions,
            "caregiver_brief": parsed.caregiver_brief,
            "family_notice": parsed.family_notice,
            "model_meta": {
                "provider": provider,
                "model": s.llm_model,
                "prompt_version": PROMPT_VERSION,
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
