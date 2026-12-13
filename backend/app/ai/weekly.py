"""AI 健康周报：近 7 天特征聚合、LLM 生成与规则模板降级。"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from datetime import date, datetime, time as day_time, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Integer, case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm_client
from app.ai.proactive import evaluate_elder_risk, evaluate_elder_risk_if_due
from app.ai.rag import retrieve_knowledge
from app.core.config import get_settings
from app.core.ids import new_id
from app.core.timeutil import TZ_CN
from app.db.base import session_scope
from app.models.entities import (
    Device,
    EdgeEvent,
    Elder,
    Incident,
    Interpretation,
    ProactiveAlert,
    Report,
    TelemetryPoint,
)
from app.schemas.api import WeeklyReportContent, WeeklyReportOut

logger = logging.getLogger(__name__)

PROMPT_VERSION = "v2"
PROMPT_PATH = Path(__file__).parent / "prompts" / PROMPT_VERSION / "weekly_system.md"
PERIOD_DAYS = 7
REPORT_WAIT_S = 45.0
SCHEDULER_INTERVAL_S = 3600


@dataclass(frozen=True)
class ReportPeriod:
    start: datetime
    end: datetime
    start_date: date
    end_date: date

    @property
    def key(self) -> str:
        return f"{self.start_date.isoformat()}_{self.end_date.isoformat()}"


class WeeklyLLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=10, max_length=400)
    risk_level: str = Field(pattern="^(low|medium|high|critical)$")
    precursor_findings: list[str] = Field(default_factory=list, max_length=6)
    recommendations: list[str] = Field(min_length=1, max_length=6)
    family_summary: str = Field(min_length=5, max_length=400)
    cited_kb_ids: list[str] = Field(default_factory=list, max_length=6)


def rolling_period(now: datetime | None = None, end_offset_days: int = 0) -> ReportPeriod:
    local = now or datetime.now(tz=TZ_CN)
    if local.tzinfo is None:
        local = local.replace(tzinfo=TZ_CN)
    else:
        local = local.astimezone(TZ_CN)
    end_date = local.date() - timedelta(days=end_offset_days)
    start_date = end_date - timedelta(days=PERIOD_DAYS - 1)
    return ReportPeriod(
        start=datetime.combine(start_date, day_time.min, tzinfo=TZ_CN),
        end=datetime.combine(end_date + timedelta(days=1), day_time.min, tzinfo=TZ_CN),
        start_date=start_date,
        end_date=end_date,
    )


def load_system_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def _utc_naive(value: datetime) -> datetime:
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _local_naive(value: datetime) -> datetime:
    return value.astimezone(TZ_CN).replace(tzinfo=None)


async def _walk_ratio(session: AsyncSession, device_ids: list[str],
                      start: datetime, end: datetime) -> float:
    rows = await session.execute(
        select(
            func.count(TelemetryPoint.id),
            func.sum(case((TelemetryPoint.state == 1, 1), else_=0)),
        ).where(
            TelemetryPoint.device_id.in_(device_ids),
            TelemetryPoint.ts >= start,
            TelemetryPoint.ts < end,
        )
    )
    total, walking = rows.one()
    return float(walking or 0) / total if total else 0.0


async def _avg_still_bout_s(session: AsyncSession, device_ids: list[str],
                            start: datetime, end: datetime) -> float:
    states = (await session.execute(
        select(TelemetryPoint.state)
        .where(
            TelemetryPoint.device_id.in_(device_ids),
            TelemetryPoint.ts >= start,
            TelemetryPoint.ts < end,
        )
        .order_by(TelemetryPoint.ts.desc())
        .limit(20_000)
    )).scalars().all()
    states.reverse()
    idle_count = 0
    bouts = 0
    in_bout = False
    for state in states:
        if state == 0:
            idle_count += 1
            if not in_bout:
                bouts += 1
                in_bout = True
        else:
            in_bout = False
    return round(idle_count * 0.1 / bouts, 1) if bouts else 0.0


async def build_weekly_features(
    session: AsyncSession, elder_id: str, period: ReportPeriod
) -> dict:
    start_utc, end_utc = _utc_naive(period.start), _utc_naive(period.end)
    start_local, end_local = _local_naive(period.start), _local_naive(period.end)
    device_ids = (await session.execute(
        select(Device.device_id).where(Device.elder_id == elder_id)
    )).scalars().all()

    fall_count = (await session.execute(
        select(func.count(Incident.id)).where(
            Incident.elder_id == elder_id,
            Incident.created_at >= start_utc,
            Incident.created_at < end_utc,
        )
    )).scalar_one()

    event_rows = (await session.execute(
        select(EdgeEvent.type, func.count(EdgeEvent.id))
        .where(
            EdgeEvent.device_id.in_(device_ids) if device_ids else False,
            EdgeEvent.ts >= start_local,
            EdgeEvent.ts < end_local,
            EdgeEvent.type.in_(["fall.suspected", "fall.cancelled"]),
        )
        .group_by(EdgeEvent.type)
    )).all()
    event_counts = {event_type: count for event_type, count in event_rows}
    suspected = int(event_counts.get("fall.suspected", 0))
    cancelled = int(event_counts.get("fall.cancelled", 0))
    near_miss_count = max(max(0, suspected - int(fall_count)), cancelled)

    telemetry_points = 0
    online_rate = 0.0
    observed_hours = 0.0
    activity_trend = "stable"
    walk_ratio = 0.0
    activity_change = 0.0
    avg_still_bout_s = 0.0
    if device_ids:
        # TelemetryPoint.ts / EdgeEvent.ts 均按 UTC+8 本地墙钟存储；
        # Incident.created_at 使用 UTC。两类时间列分别按对应口径过滤。
        telemetry_points = (await session.execute(
            select(func.count(TelemetryPoint.id)).where(
                TelemetryPoint.device_id.in_(device_ids),
                TelemetryPoint.ts >= start_local,
                TelemetryPoint.ts < end_local,
            )
        )).scalar_one()
        first_ts, last_ts = (await session.execute(
            select(
                func.min(TelemetryPoint.ts),
                func.max(TelemetryPoint.ts),
            ).where(
                TelemetryPoint.device_id.in_(device_ids),
                TelemetryPoint.ts >= start_local,
                TelemetryPoint.ts < end_local,
            )
        )).one()
        if telemetry_points and first_ts is not None and last_ts is not None:
            # 按“实际被观测到的在线时段”计算，避免新上线设备被 7 天窗口
            # 稀释成 0%。观测窗口从首个点到最后一个点，至少 60 秒。
            observed_s = max(60.0, (last_ts - first_ts).total_seconds() + 0.1)
            # 基站按 200ms 批量上传，直接用“点数 × 0.1s”会把批量间隔算成离线。
            # 改用 10 秒时隙覆盖率：只要一个时隙内有任意采样，就视为在线。
            dialect_name = ""
            try:
                dialect_name = session.get_bind().dialect.name
            except Exception:  # noqa: BLE001
                dialect_name = ""
            if dialect_name == "sqlite":
                ts_epoch = func.strftime("%s", TelemetryPoint.ts)
            elif dialect_name == "mysql":
                ts_epoch = func.unix_timestamp(TelemetryPoint.ts)
            else:
                ts_epoch = func.extract("epoch", TelemetryPoint.ts)
            slot = func.floor(ts_epoch / 10)
            slots = (await session.execute(
                select(func.count(func.distinct(slot))).where(
                    TelemetryPoint.device_id.in_(device_ids),
                    TelemetryPoint.ts >= start_local,
                    TelemetryPoint.ts < end_local,
                )
            )).scalar_one()
            online_rate = round(min(1.0, float(slots or 0) * 10.0 / observed_s), 4)
            observed_hours = round(observed_s / 3600, 2)
        midpoint = period.start + (period.end - period.start) / 2
        first_ratio = await _walk_ratio(
            session, device_ids, start_local, _local_naive(midpoint)
        )
        second_ratio = await _walk_ratio(
            session, device_ids, _local_naive(midpoint), end_local
        )
        walk_ratio = round((first_ratio + second_ratio) / 2, 4)
        activity_change = round(second_ratio - first_ratio, 4)
        if activity_change > 0.05:
            activity_trend = "up"
        elif activity_change < -0.05:
            activity_trend = "down"
        avg_still_bout_s = await _avg_still_bout_s(
            session, device_ids, start_local, end_local
        )

    elder = (await session.execute(
        select(Elder).where(Elder.elder_id == elder_id)
    )).scalar_one_or_none()
    health_profile = dict((elder.health_profile if elder else None) or {})

    latest_alert = (await session.execute(
        select(ProactiveAlert)
        .where(ProactiveAlert.elder_id == elder_id)
        .order_by(ProactiveAlert.created_at.desc(), ProactiveAlert.id.desc())
    )).scalars().first()
    if latest_alert is not None:
        proactive_summary = {
            "risk_score": latest_alert.risk_score,
            "risk_level": latest_alert.risk_level,
            "signals": [s.get("label", s.get("code")) for s in (latest_alert.signals or [])],
            "signal_codes": [s.get("code") for s in (latest_alert.signals or [])],
        }
    else:
        quick_risk = await evaluate_elder_risk(session, elder_id, persist=False, allow_llm=False)
        proactive_summary = {
            "risk_score": quick_risk.risk_score,
            "risk_level": quick_risk.risk_level,
            "signals": [s.label for s in quick_risk.signals],
            "signal_codes": [s.code for s in quick_risk.signals],
        }

    recent_interps = (await session.execute(
        select(Incident, Interpretation)
        .outerjoin(Interpretation, Interpretation.incident_id == Incident.incident_id)
        .where(
            Incident.elder_id == elder_id,
            Incident.created_at >= start_utc,
            Incident.created_at < end_utc,
        )
        .order_by(Incident.created_at.desc())
        .limit(5)
    )).all()
    recent_incident_patterns = [
        {
            "peak_acc_g": inc.peak_acc_g,
            "edge_status": inc.edge_status,
            "headline": interp.headline if interp else "",
            "secondary_impact": bool((interp.motion_semantics or {}).get("secondary_impact_detected")) if interp else False,
            "struggle_attempts": int((interp.motion_semantics or {}).get("struggle_attempt_count", 0)) if interp else 0,
        }
        for inc, interp in recent_interps
    ]

    rag_tags = list(proactive_summary["signal_codes"])
    for c in health_profile.get("chronic_conditions", []) or []:
        rag_tags.append(str(c))
    for h in health_profile.get("home_hazards", []) or []:
        rag_tags.append(str(h))
    if activity_trend == "down":
        rag_tags.append("activity_drop")
    if near_miss_count > 0:
        rag_tags.append("near_miss_surge")
    cards, rag_mode = await retrieve_knowledge(
        f"老年跌倒周报 跌倒{fall_count} 险情{near_miss_count} {' '.join(rag_tags)}",
        tags=rag_tags,
        top_k=4,
    )

    return {
        "elder_id": elder_id,
        "period_key": period.key,
        "period_start": period.start_date.isoformat(),
        "period_end": period.end_date.isoformat(),
        "period_days": PERIOD_DAYS,
        "fall_count": int(fall_count),
        "near_miss_count": near_miss_count,
        "suspected_count": suspected,
        "cancelled_count": cancelled,
        "activity_trend": activity_trend,
        "activity_change": activity_change,
        "walk_ratio": walk_ratio,
        "avg_still_bout_s": avg_still_bout_s,
        "device_online_rate": online_rate,
        "observed_hours": observed_hours,
        "telemetry_points": int(telemetry_points),
        "device_count": len(device_ids),
        "health_profile": health_profile,
        "proactive_summary": proactive_summary,
        "recent_incident_patterns": recent_incident_patterns,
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
        "rag_mode": rag_mode,
    }


def _risk_level(features: dict) -> str:
    falls = int(features["fall_count"])
    near_miss = int(features["near_miss_count"])
    if falls >= 3:
        return "critical"
    if falls >= 1 and near_miss >= 2:
        return "high"
    if falls >= 1 or near_miss >= 3:
        return "medium"
    return "low"


def _recommendations(features: dict) -> list[str]:
    items: list[str] = []
    if features["fall_count"]:
        items.append("逐一回访近 7 天跌倒工单，确认受伤情况与处置闭环")
    if features["near_miss_count"]:
        items.append("关注未确认冲击，排查地面湿滑、夜间照明与辅助器具")
    if features["activity_trend"] == "down":
        items.append("结合活动量下降安排主动关怀，并制定适度活动计划")
    if features["device_online_rate"] < 0.8:
        items.append("检查设备佩戴、充电与网络链路，提升在线时长")
    if not items:
        items.append("保持规律作息与每日活动，继续观察步态和活动变化")
    items.append("复核独居场景的紧急联系人与上门响应路径")
    return items[:5]


def _fallback_content(features: dict, latency_ms: int) -> dict:
    fall_count = int(features["fall_count"])
    near_miss = int(features["near_miss_count"])
    trend_label = {"up": "较前半周上升", "down": "较前半周下降", "stable": "总体平稳"}[
        features["activity_trend"]
    ]
    online_text = f"设备在线率约 {features['device_online_rate']:.0%}"
    if features.get("observed_hours"):
        online_text += f"（本次在线 {features['observed_hours']:g} 小时）"
    if fall_count:
        summary = (
            f"近 7 天确认跌倒 {fall_count} 次，记录未确认冲击 {near_miss} 次；"
            f"活动趋势{trend_label}，{online_text}。"
        )
        family_summary = (
            f"本周记录到 {fall_count} 次跌倒。照护人员会逐条回访确认，"
            "也请您留意老人近期步态与精神状态，保持电话畅通。"
        )
    elif near_miss:
        summary = (
            f"近 7 天未确认跌倒，记录未确认冲击 {near_miss} 次；"
            f"活动趋势{trend_label}，{online_text}。"
        )
        family_summary = (
            "本周未确认跌倒，设备记录到少量未确认冲击。"
            "建议关注家中地面防滑与夜间照明，并提醒老人活动时注意节奏。"
        )
    else:
        summary = (
            "近 7 天未记录跌倒或未确认冲击；"
            f"活动趋势{trend_label}，{online_text}。"
        )
        family_summary = "本周整体平稳，未记录跌倒事件。请继续保持日常问候与规律活动。"
    proactive_signals = list((features.get("proactive_summary") or {}).get("signals") or [])
    precursor_findings = (
        [f"10 Hz 遥测发现前兆：{s}" for s in proactive_signals[:3]]
        if proactive_signals
        else ["本周 10 Hz 日常节律与活动水平总体平稳"]
    )
    return {
        "summary": summary,
        "risk_level": _risk_level(features),
        "fall_count": fall_count,
        "near_miss_count": near_miss,
        "activity_trend": features["activity_trend"],
        "recommendations": _recommendations(features),
        "family_summary": family_summary,
        "precursor_findings": precursor_findings,
        "knowledge_citations": [],
        "proactive_risk_score": (features.get("proactive_summary") or {}).get("risk_score"),
        "model_meta": {
            "provider": "rule_based_fallback",
            "model": "deterministic_template",
            "prompt_version": f"{PROMPT_VERSION}-fallback",
            "route_tier": "fallback",
            "rag_mode": features.get("rag_mode", "local_bm25"),
            "latency_ms": latency_ms,
            "is_fallback": True,
        },
    }


async def _generate_content(features: dict, allow_llm: bool) -> tuple[str, dict]:
    started = time.perf_counter()
    if allow_llm:
        try:
            # 只把结论所需字段交给模型。suspected_count 含已确认事件，
            # 直接暴露会让模型把同一次跌倒重复算成“未确认冲击”。
            llm_features = {
                key: features[key] for key in (
                    "period_start", "period_end", "period_days",
                    "fall_count", "near_miss_count", "activity_trend",
                    "activity_change", "walk_ratio", "avg_still_bout_s",
                    "device_online_rate", "observed_hours", "device_count",
                    "health_profile", "proactive_summary",
                    "recent_incident_patterns", "knowledge_cards",
                )
            }
            content = await llm_client.chat_json(
                load_system_prompt(),
                json.dumps(llm_features, ensure_ascii=False),
                tier="reasoning",
            )
            parsed = WeeklyLLMOutput.model_validate(llm_client.parse_json_object(content))
            route = llm_client.resolve_route("reasoning")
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
            return "ready", {
                "summary": parsed.summary,
                "risk_level": parsed.risk_level,
                "fall_count": int(features["fall_count"]),
                "near_miss_count": int(features["near_miss_count"]),
                "activity_trend": features["activity_trend"],
                "recommendations": parsed.recommendations,
                "family_summary": parsed.family_summary,
                "precursor_findings": parsed.precursor_findings,
                "knowledge_citations": citations,
                "proactive_risk_score": (features.get("proactive_summary") or {}).get("risk_score"),
                "model_meta": {
                    "provider": route.provider,
                    "model": route.model,
                    "prompt_version": PROMPT_VERSION,
                    "route_tier": "reasoning",
                    "rag_mode": features.get("rag_mode", "local_bm25"),
                    "latency_ms": int((time.perf_counter() - started) * 1000),
                    "is_fallback": False,
                },
            }
        except Exception as exc:  # noqa: BLE001 —— 未配置/超时/限流/解析失败一律降级
            if isinstance(exc, (ValidationError, json.JSONDecodeError)):
                logger.warning("周报大模型输出校验失败，使用规则模板: %s", exc)
            else:
                logger.warning("周报大模型不可用，使用规则模板: %s", exc)
    latency_ms = int((time.perf_counter() - started) * 1000)
    return "fallback", _fallback_content(features, latency_ms)


async def _find_report(session: AsyncSession, elder_id: str, period_key: str) -> Report | None:
    return (await session.execute(
        select(Report).where(
            Report.elder_id == elder_id,
            Report.period_key == period_key,
        )
    )).scalars().first()


async def generate_report(
    elder_id: str,
    period: ReportPeriod | None = None,
    *,
    allow_llm: bool = True,
    force_refresh: bool = False,
) -> Report:
    target = period or rolling_period()
    async with session_scope() as session:
        existing = await _find_report(session, elder_id, target.key)
        if existing is not None and not force_refresh:
            return existing

        features = await build_weekly_features(session, elder_id, target)
        status, content = await _generate_content(features, allow_llm)
        if existing is not None:
            existing.status = status
            existing.content = content
            await session.commit()
            return existing

        report = Report(
            report_id=new_id("rpt"),
            elder_id=elder_id,
            period_key=target.key,
            period_start=target.start_date.isoformat(),
            period_end=target.end_date.isoformat(),
            status=status,
            content=content,
        )
        session.add(report)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            existing = await _find_report(session, elder_id, target.key)
            if existing is None:
                raise
            return existing
        return report


async def get_or_generate_report(
    elder_id: str, period: ReportPeriod, *, force_refresh: bool = False
) -> Report:
    # 查询接口按 period_key 精确取用当前滚动窗口；调度器生成的“昨日窗口”
    # 不会被当天实时数据查询误用（两者 period_key 不同）。
    return await generate_report(elder_id, period, force_refresh=force_refresh)


def to_report_out(report: Report) -> WeeklyReportOut:
    return WeeklyReportOut(
        report_id=report.report_id,
        elder_id=report.elder_id,
        period_key=report.period_key,
        period_start=report.period_start,
        period_end=report.period_end,
        status=report.status,
        content=WeeklyReportContent.model_validate(report.content),
        created_at=report.created_at.isoformat(),
    )


async def run_report_scheduler(stop: asyncio.Event) -> None:
    logger.info("AI 周报与前兆预警调度器已启动（每小时检查一次）")
    while not stop.is_set():
        try:
            local = datetime.now(tz=TZ_CN)
            async with session_scope() as session:
                elder_ids = (await session.execute(
                    select(Device.elder_id)
                    .where(Device.elder_id.is_not(None))
                    .distinct()
                )).scalars().all()
            for elder_id in elder_ids:
                if not elder_id:
                    continue
                try:
                    async with session_scope() as risk_session:
                        await evaluate_elder_risk_if_due(risk_session, elder_id)
                except Exception:  # noqa: BLE001
                    logger.exception("前兆预警定期评估失败: elder_id=%s", elder_id)
                if local.hour >= 8:
                    period = rolling_period(local, end_offset_days=1)
                    try:
                        await generate_report(elder_id, period)
                    except Exception:  # noqa: BLE001
                        logger.exception("周报生成失败: elder_id=%s", elder_id)
        except Exception:  # noqa: BLE001
            logger.exception("周报与前兆调度轮次失败")
        try:
            await asyncio.wait_for(stop.wait(), timeout=SCHEDULER_INTERVAL_S)
        except asyncio.TimeoutError:
            continue
