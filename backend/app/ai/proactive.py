"""10 Hz 日常遥测跌倒前兆预警引擎（方向 3）。

基于连续入库的 10 Hz TelemetryPoint 与未确认险情事件（fall.suspected / fall.cancelled），
建立个体滚动基线对比，识别四类跌倒前兆信号：
1. nocturnal_activity_anomaly：夜间（22:00–06:00）活动或离床频次异常升高；
2. activity_drop：日间（06:00–22:00）步行活动度较个人基线骤降 >=30%；
3. near_miss_surge：近 72 小时未确认冲击（踉跄/险情）频次上升；
4. gait_instability：步行态下躯干加速度/角速度 95 分位晃动加剧。
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm_client
from app.ai.rag import retrieve_knowledge
from app.core.ids import new_id
from app.core.timeutil import TZ_CN, now_iso
from app.models.entities import Device, EdgeEvent, Elder, Incident, ProactiveAlert, TelemetryPoint
from app.schemas.api import KnowledgeCitation, ProactiveAlertOut, ProactiveSignal
from app.services import ws_broker

logger = logging.getLogger(__name__)

PROMPT_VERSION = "v2"
_PROACTIVE_SYSTEM_PROMPT = (
    "你是\"银龄守望\"居家养老平台的 AI 主动防跌倒预警引擎。"
    "请根据老人的 10 Hz 日常遥测基线对比信号、健康画像与护理知识卡片，输出简洁 JSON：\n"
    "- \"summary\": 80~180字照护预警研判，引用具体前兆变化与基线对比；\n"
    "- \"recommendations\": 2~4条可执行主动干预建议（每条<=45字）；\n"
    "- \"family_tip\": 60~110字温和家属提醒，避免技术术语；\n"
    "- \"cited_kb_ids\": 0~3条来自输入 knowledge_cards 的 kb_id。\n"
    "只输出一个 JSON 对象。"
)


class ProactiveLLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=10, max_length=400)
    recommendations: list[str] = Field(min_length=1, max_length=6)
    family_tip: str = Field(min_length=10, max_length=300)
    cited_kb_ids: list[str] = Field(default_factory=list, max_length=4)


def _p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(0.95 * (len(ordered) - 1))))
    return ordered[idx]


def _count_active_bouts(points: list[TelemetryPoint], min_points: int = 5) -> int:
    bouts = 0
    run = 0
    for p in points:
        if p.state != 0:
            run += 1
        else:
            if run >= min_points:
                bouts += 1
            run = 0
    if run >= min_points:
        bouts += 1
    return bouts


def _is_night(ts: datetime) -> bool:
    return ts.hour >= 22 or ts.hour < 6


def _analyze_signals(
    points: list[TelemetryPoint],
    events: list[EdgeEvent],
    incidents: list[Incident],
    elder: Elder | None,
    now_local: datetime,
) -> tuple[int, str, list[ProactiveSignal], dict]:
    """从遥测序列与险情事件计算四类前兆信号与 0–100 风险评分。"""
    signals: list[ProactiveSignal] = []
    score = 0

    now_local_naive = now_local.astimezone(TZ_CN).replace(tzinfo=None)
    cutoff_24h = now_local_naive - timedelta(hours=24)
    cutoff_72h = now_local_naive - timedelta(hours=72)

    window_mode = "insufficient_data"
    baseline_pts: list[TelemetryPoint] = []
    recent_pts: list[TelemetryPoint] = []

    if points:
        span_s = (points[-1].ts - points[0].ts).total_seconds()
        if span_s >= 36 * 3600:
            window_mode = "rolling_7d"
            baseline_pts = [p for p in points if p.ts < cutoff_24h]
            recent_pts = [p for p in points if p.ts >= cutoff_24h]
            if not recent_pts:
                split = max(1, int(len(points) * 0.7))
                baseline_pts, recent_pts = points[:split], points[split:]
        elif len(points) >= 60:
            window_mode = "adaptive_split"
            split = max(1, int(len(points) * 0.65))
            baseline_pts, recent_pts = points[:split], points[split:]

    # 1. 夜间活动/离床异常
    base_night = [p for p in baseline_pts if _is_night(p.ts)]
    rec_night = [p for p in recent_pts if _is_night(p.ts)]
    base_night_ratio = (sum(1 for p in base_night if p.state != 0) / len(base_night)) if base_night else 0.0
    rec_night_ratio = (sum(1 for p in rec_night if p.state != 0) / len(rec_night)) if rec_night else 0.0
    rec_night_bouts = _count_active_bouts(rec_night, min_points=4)
    base_night_bouts = _count_active_bouts(base_night, min_points=4)

    if rec_night_bouts >= 2 and (
        (base_night_ratio > 0 and rec_night_ratio >= base_night_ratio * 1.8 and rec_night_ratio >= 0.08)
        or (base_night_ratio == 0 and rec_night_ratio >= 0.12)
        or (base_night_bouts == 0 and rec_night_bouts >= 3)
    ):
        pts_add = min(30, 18 + rec_night_bouts * 3)
        score += pts_add
        delta_pct = int(((rec_night_ratio - base_night_ratio) / max(0.02, base_night_ratio)) * 100)
        signals.append(ProactiveSignal(
            code="nocturnal_activity_anomaly",
            label="夜间离床/活动异常",
            severity="high" if pts_add >= 25 else "medium",
            baseline_value=f"{base_night_ratio:.0%}（{base_night_bouts} 段）",
            recent_value=f"{rec_night_ratio:.0%}（{rec_night_bouts} 段）",
            delta_label=f"+{max(80, delta_pct)}%" if base_night_ratio > 0 else f"新增 {rec_night_bouts} 次夜间活动",
            detail="夜间（22:00–06:00）活动占比与离床段数明显高于个人基线，需关注夜尿、体位性低血压及夜间照明。",
        ))

    # 2. 日间活动度骤降
    base_day = [p for p in baseline_pts if not _is_night(p.ts)]
    rec_day = [p for p in recent_pts if not _is_night(p.ts)]
    base_walk = (sum(1 for p in base_day if p.state == 1) / len(base_day)) if base_day else 0.0
    rec_walk = (sum(1 for p in rec_day if p.state == 1) / len(rec_day)) if rec_day else 0.0
    if base_day and rec_day and base_walk >= 0.08:
        drop = (base_walk - rec_walk) / base_walk
        if drop >= 0.30:
            pts_add = min(25, int(12 + drop * 20))
            score += pts_add
            signals.append(ProactiveSignal(
                code="activity_drop",
                label="日间活动度骤降",
                severity="high" if drop >= 0.5 else "medium",
                baseline_value=f"步行占比 {base_walk:.0%}",
                recent_value=f"步行占比 {rec_walk:.0%}",
                delta_label=f"-{drop:.0%}",
                detail="日间主动步行比例较个人基线显著回落，需排查不适、疲劳或跌倒后心理恐惧。",
            ))

    # 3. 未确认冲击（踉跄/险情）频次上升
    suspected_72h = sum(1 for e in events if e.type == "fall.suspected" and e.ts >= cutoff_72h)
    cancelled_72h = sum(1 for e in events if e.type == "fall.cancelled" and e.ts >= cutoff_72h)
    cutoff_72h_utc = now_local.astimezone(timezone.utc).replace(tzinfo=None) - timedelta(hours=72)
    falls_72h = sum(1 for i in incidents if i.created_at >= cutoff_72h_utc)
    near_miss_72h = max(max(0, suspected_72h - falls_72h), cancelled_72h)
    cancelled_prev = sum(1 for e in events if e.type == "fall.cancelled" and e.ts < cutoff_72h)
    if near_miss_72h >= 2:
        pts_add = min(30, 15 + near_miss_72h * 5)
        score += pts_add
        signals.append(ProactiveSignal(
            code="near_miss_surge",
            label="险情（踉跄）频次上升",
            severity="high" if near_miss_72h >= 3 else "medium",
            baseline_value=f"前 4 日 {cancelled_prev} 次",
            recent_value=f"近 72h {near_miss_72h} 次",
            delta_label=f"近 3 天 {near_miss_72h} 次未确认冲击",
            detail="连续出现触发 3.0g 阈值但未确认跌倒的险情冲击，提示步态失稳或环境绊倒风险高。",
        ))

    # 4. 步行态步态晃动加剧
    base_walk_pts = [p for p in baseline_pts if p.state == 1]
    rec_walk_pts = [p for p in recent_pts if p.state == 1]
    base_p95_acc = _p95([p.acc_peak_g for p in base_walk_pts])
    rec_p95_acc = _p95([p.acc_peak_g for p in rec_walk_pts])
    base_p95_gyro = _p95([p.gyro_peak_dps for p in base_walk_pts])
    rec_p95_gyro = _p95([p.gyro_peak_dps for p in rec_walk_pts])

    acc_surge = rec_p95_acc >= 1.65 and (base_p95_acc == 0 or rec_p95_acc >= base_p95_acc * 1.20)
    gyro_surge = rec_p95_gyro >= 120.0 and (base_p95_gyro == 0 or rec_p95_gyro >= base_p95_gyro * 1.25)
    if len(rec_walk_pts) >= 5 and (acc_surge or gyro_surge):
        score += 15
        signals.append(ProactiveSignal(
            code="gait_instability",
            label="步行态晃动加剧",
            severity="medium",
            baseline_value=f"{base_p95_acc:.2f}g / {base_p95_gyro:.0f}°/s",
            recent_value=f"{rec_p95_acc:.2f}g / {rec_p95_gyro:.0f}°/s",
            delta_label="95分位波动超基线 20%+",
            detail="走动时躯干加速度与角速度波动明显放大，提示动态平衡能力下降。",
        ))

    profile = dict((elder.health_profile if elder else None) or {})
    if signals:
        if elder and elder.living_mode == "居家独居":
            score += 5
        if profile.get("fall_history_90d", 0) > 0:
            score += 5
    score = max(0, min(100, score))

    metrics = {
        "telemetry_points": len(points),
        "baseline_points": len(baseline_pts),
        "recent_points": len(recent_pts),
        "baseline_walk_ratio": round(base_walk, 4),
        "recent_walk_ratio": round(rec_walk, 4),
        "baseline_night_active_ratio": round(base_night_ratio, 4),
        "recent_night_active_ratio": round(rec_night_ratio, 4),
        "near_miss_72h": near_miss_72h,
        "recent_p95_acc_g": round(rec_p95_acc, 3),
        "recent_p95_gyro_dps": round(rec_p95_gyro, 1),
    }
    return score, window_mode, signals, metrics


def _fallback_proactive_copy(
    signals: list[ProactiveSignal],
    risk_score: int,
    risk_level: str,
    elder: Elder | None,
) -> tuple[str, list[str], str]:
    if not signals:
        return (
            "近 7 天 10 Hz 日常遥测节律平稳，夜间活动、日间步行占比与险情频次均处于个人基线范围内。",
            ["维持规律作息与适度日间活动", "保持设备正常佩戴与充电"],
            "近期日常作息与活动节律总体平稳，请继续保持日常问候。",
        )
    labels = "、".join(s.label for s in signals)
    recs: list[str] = []
    for s in signals:
        if s.code == "nocturnal_activity_anomaly":
            recs.append("排查夜间起夜原因，检查床边与走廊感应夜灯")
        elif s.code == "activity_drop":
            recs.append("主动致电或上门关怀，排查疼痛、乏力或跌倒恐惧")
        elif s.code == "near_miss_surge":
            recs.append("复核近 3 日险情发生时段与动线地面防滑")
        elif s.code == "gait_instability":
            recs.append("评估步态平衡及手杖/助行器适配高度")
    if elder and elder.living_mode == "居家独居":
        recs.append("核对独居紧急联系人响应状态")
    summary = (
        f"10 Hz 遥测基线对比识别到 {len(signals)} 项跌倒前兆信号（{labels}），"
        f"综合前兆评分 {risk_score}/100（{risk_level}），建议在真实跌倒发生前启动主动干预。"
    )
    family_tip = (
        f"系统监测到家人近期出现{labels}的趋势变化，目前尚未发生跌倒。"
        "建议您抽空电话关心精神与睡眠状态，并留意家中夜间照明与地面防滑。"
    )
    return summary, recs[:4], family_tip


async def evaluate_elder_risk(
    session: AsyncSession,
    elder_id: str,
    *,
    now: datetime | None = None,
    persist: bool = True,
    allow_llm: bool = True,
) -> ProactiveAlertOut:
    """对指定老人执行一次 10 Hz 前兆风险评估。"""
    started = time.perf_counter()
    now_local = (now or datetime.now(tz=TZ_CN))
    if now_local.tzinfo is None:
        now_local = now_local.replace(tzinfo=TZ_CN)
    start_local = (now_local - timedelta(days=7)).astimezone(TZ_CN).replace(tzinfo=None)
    end_local = now_local.astimezone(TZ_CN).replace(tzinfo=None)

    elder = (await session.execute(
        select(Elder).where(Elder.elder_id == elder_id)
    )).scalar_one_or_none()
    device_ids = (await session.execute(
        select(Device.device_id).where(Device.elder_id == elder_id)
    )).scalars().all()

    points: list[TelemetryPoint] = []
    events: list[EdgeEvent] = []
    incidents: list[Incident] = []
    if device_ids:
        points = list((await session.execute(
            select(TelemetryPoint)
            .where(
                TelemetryPoint.device_id.in_(device_ids),
                TelemetryPoint.ts >= start_local,
                TelemetryPoint.ts <= end_local,
            )
            .order_by(TelemetryPoint.ts.asc())
            .limit(40_000)
        )).scalars().all())
        events = list((await session.execute(
            select(EdgeEvent)
            .where(
                EdgeEvent.device_id.in_(device_ids),
                EdgeEvent.ts >= start_local,
                EdgeEvent.ts <= end_local,
                EdgeEvent.type.in_(["fall.suspected", "fall.cancelled"]),
            )
            .order_by(EdgeEvent.ts.asc())
        )).scalars().all())
    incidents = list((await session.execute(
        select(Incident).where(
            Incident.elder_id == elder_id,
            Incident.created_at >= datetime.now(tz=timezone.utc).replace(tzinfo=None) - timedelta(days=7),
        )
    )).scalars().all())

    score, window_mode, signals, metrics = _analyze_signals(
        points, events, incidents, elder, now_local
    )
    risk_level = "high" if score >= 60 else "elevated" if score >= 30 else "low"

    tags = [s.code for s in signals]
    profile = dict((elder.health_profile if elder else None) or {})
    for c in profile.get("chronic_conditions", []) or []:
        tags.append(str(c))
    for h in profile.get("home_hazards", []) or []:
        tags.append(str(h))
    if risk_level == "high":
        tags.append("high_proactive_risk")

    cards, rag_mode = await retrieve_knowledge(
        "跌倒前兆 主动预防 " + " ".join(s.label for s in signals),
        tags=tags,
        categories=["proactive_prevention", "home_safety", "chronic_care"],
        top_k=3,
    )

    citations: list[dict] = []
    model_meta = {
        "provider": "rule_based_fallback",
        "model": "deterministic_template",
        "prompt_version": f"{PROMPT_VERSION}-fallback",
        "route_tier": "fallback",
        "rag_mode": rag_mode,
        "latency_ms": 0,
        "is_fallback": True,
    }
    summary, recommendations, family_tip = _fallback_proactive_copy(
        signals, score, risk_level, elder
    )

    if allow_llm and signals:
        try:
            llm_in = {
                "elder_age": elder.age if elder else None,
                "living_mode": elder.living_mode if elder else "居家独居",
                "health_profile": profile,
                "risk_score": score,
                "risk_level": risk_level,
                "signals": [s.model_dump() for s in signals],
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
            raw = await llm_client.chat_json(
                _PROACTIVE_SYSTEM_PROMPT,
                json.dumps(llm_in, ensure_ascii=False),
                tier="reasoning",
            )
            parsed = ProactiveLLMOutput.model_validate(llm_client.parse_json_object(raw))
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
            summary = parsed.summary
            recommendations = parsed.recommendations
            family_tip = parsed.family_tip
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
            logger.warning("前兆预警大模型生成降级 Fallback: %s", exc)
            model_meta["latency_ms"] = int((time.perf_counter() - started) * 1000)
    else:
        model_meta["latency_ms"] = int((time.perf_counter() - started) * 1000)

    if not citations and signals:
        citations = [
            {
                "kb_id": c["kb_id"],
                "title": c["title"],
                "category": c["category"],
                "source": c["source"],
            }
            for c in cards[:2]
        ]

    alert_id = new_id("rsk")
    created_iso = now_iso()
    if persist:
        row = ProactiveAlert(
            alert_id=alert_id,
            elder_id=elder_id,
            risk_score=score,
            risk_level=risk_level,
            status="active" if risk_level in ("elevated", "high") else "acknowledged",
            window_mode=window_mode,
            signals=[s.model_dump() for s in signals],
            summary=summary,
            recommendations=recommendations,
            family_tip=family_tip,
            knowledge_citations=citations,
            metrics=metrics,
            model_meta=model_meta,
        )
        session.add(row)
        await session.commit()
        created_iso = row.created_at.isoformat()

        if risk_level in ("elevated", "high"):
            await ws_broker.publish(
                ["incidents", f"elder:{elder_id}"],
                "risk.alert.created",
                {
                    "alert_id": alert_id,
                    "elder_id": elder_id,
                    "risk_score": score,
                    "risk_level": risk_level,
                    "summary": summary,
                    "signal_count": len(signals),
                },
            )

    return ProactiveAlertOut(
        alert_id=alert_id,
        elder_id=elder_id,
        risk_score=score,
        risk_level=risk_level,
        status="active" if risk_level in ("elevated", "high") else "acknowledged",
        window_mode=window_mode,
        signals=signals,
        summary=summary,
        recommendations=recommendations,
        family_tip=family_tip,
        knowledge_citations=[KnowledgeCitation.model_validate(c) for c in citations],
        metrics=metrics,
        model_meta=model_meta,
        created_at=created_iso,
    )


def to_alert_out(row: ProactiveAlert) -> ProactiveAlertOut:
    return ProactiveAlertOut(
        alert_id=row.alert_id,
        elder_id=row.elder_id,
        risk_score=row.risk_score,
        risk_level=row.risk_level,
        status=row.status,
        window_mode=row.window_mode,
        signals=[ProactiveSignal.model_validate(s) for s in (row.signals or [])],
        summary=row.summary,
        recommendations=list(row.recommendations or []),
        family_tip=row.family_tip,
        knowledge_citations=[KnowledgeCitation.model_validate(c) for c in (row.knowledge_citations or [])],
        metrics=dict(row.metrics or {}),
        model_meta=dict(row.model_meta or {}),
        ack_by=row.ack_by,
        ack_note=row.ack_note,
        ack_at=row.ack_at,
        created_at=row.created_at.isoformat(),
    )


async def evaluate_elder_risk_if_due(session: AsyncSession, elder_id: str) -> ProactiveAlertOut | None:
    """后台周期评估：风险抬升/变化或超 6 小时未落库时自动生成前兆预警。"""
    preview = await evaluate_elder_risk(session, elder_id, persist=False, allow_llm=False)
    if preview.risk_level == "low":
        return None
    latest = (await session.execute(
        select(ProactiveAlert)
        .where(ProactiveAlert.elder_id == elder_id)
        .order_by(ProactiveAlert.created_at.desc(), ProactiveAlert.id.desc())
    )).scalars().first()
    now_utc = datetime.now(tz=timezone.utc).replace(tzinfo=None)
    if (
        latest is not None
        and latest.risk_level == preview.risk_level
        and (now_utc - latest.created_at) < timedelta(hours=6)
    ):
        return None
    return await evaluate_elder_risk(session, elder_id, persist=True, allow_llm=True)
