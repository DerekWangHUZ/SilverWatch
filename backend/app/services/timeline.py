"""工单全链路时间线与量化指标（§2.3.3 timeline）。

指标口径：
- edge_confirm_latency_ms：边缘确认耗时（来自 fall.confirmed payload）；
- edge_to_cloud_ingest_ms：received_at - occurred_at；
- ingest_to_ai_ready_ms：解读完成时刻 - confirmed.received_at；
- confirm_to_family_notified_ms：家属通知创建时刻 - confirmed.occurred_at。
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timeutil import diff_ms, now_iso
from app.models.entities import (
    CareAction,
    EdgeEvent,
    Incident,
    Interpretation,
    Notification,
)
from app.schemas.api import TimelineEntry, TimelineMetrics, TimelineResponse


def _entry(ts: str, actor: str, event: str, summary: str) -> TimelineEntry:
    return TimelineEntry(ts=ts, actor_type=actor, event=event, summary=summary)


async def build_timeline(session: AsyncSession, incident: Incident) -> TimelineResponse:
    entries: list[TimelineEntry] = []
    device_id = incident.device_id

    # 边缘事件节点：该工单相关的 suspected / confirmed / cleared
    confirmed = (await session.execute(
        select(EdgeEvent).where(EdgeEvent.event_id == incident.event_id)
    )).scalar_one_or_none()

    related_id = None
    if confirmed is not None:
        related_id = confirmed.payload.get("impact_ts_ms")
    suspected = (await session.execute(
        select(EdgeEvent)
        .where(EdgeEvent.device_id == device_id, EdgeEvent.type == "fall.suspected")
        .order_by(EdgeEvent.ts.desc())
    )).scalars().all()
    # 取与 confirmed 冲击时刻最接近的 suspected（1.5s 确认窗内）
    if confirmed is not None and suspected:
        impact_ms = confirmed.payload.get("impact_ts_ms", 0)
        best = min(
            suspected,
            key=lambda e: abs(e.payload.get("impact_ts_ms", 0) - impact_ms),
        )
        if abs(best.payload.get("impact_ts_ms", 0) - impact_ms) <= 100:
            entries.append(_entry(
                best.occurred_at, "edge", "fall.suspected",
                f"检测到 {best.payload.get('impact_acc_g', 0):.2f}g 冲击，进入 1.5s 静止确认窗",
            ))
        del related_id

    if confirmed is not None:
        p = confirmed.payload
        entries.append(_entry(
            confirmed.occurred_at, "edge", "fall.confirmed",
            f"确认跌倒（峰值 {p.get('peak_acc_g', 0):.2f}g，确认耗时 "
            f"{p.get('confirm_latency_ms', 0)}ms），现场抓拍已留存穿戴端",
        ))
        entries.append(_entry(
            confirmed.received_at, "cloud", "incident.created", "云端入库建单",
        ))

    # alarm.cleared
    cleared = (await session.execute(
        select(EdgeEvent)
        .where(EdgeEvent.device_id == device_id, EdgeEvent.type == "alarm.cleared")
        .order_by(EdgeEvent.ts.desc())
    )).scalars().first()
    if cleared is not None and incident.edge_status.startswith("cleared_"):
        reason = cleared.payload.get("clear_reason", "")
        entries.append(_entry(
            cleared.occurred_at, "edge", "alarm.cleared",
            f"现场告警已解除（{reason}），人工处置工单保持待办",
        ))

    # AI 解读节点
    interp = (await session.execute(
        select(Interpretation).where(Interpretation.incident_id == incident.incident_id)
    )).scalar_one_or_none()
    if interp is not None and interp.status in {"ready", "fallback"}:
        label = "MaaS 生成分级解读" if interp.status == "ready" else "规则模板降级解读"
        entries.append(_entry(
            now_iso() if not interp.created_at else interp.created_at.isoformat(),
            "ai", "interpretation.ready",
            f"{label}：{interp.headline}",
        ))

    # 人工处置节点
    actions = (await session.execute(
        select(CareAction)
        .where(CareAction.incident_id == incident.incident_id)
        .order_by(CareAction.created_at.asc())
    )).scalars().all()
    for act in actions:
        note = f"：{act.note}" if act.note else ""
        entries.append(_entry(
            act.created_at.isoformat(), "human", f"action.{act.action}",
            f"{act.actor_name} 执行 {act.action}{note}",
        ))

    # 通知送达节点
    notif = (await session.execute(
        select(Notification)
        .where(Notification.incident_id == incident.incident_id)
        .order_by(Notification.created_at.asc())
    )).scalars().first()
    if notif is not None:
        entries.append(_entry(
            notif.created_at.isoformat(), "cloud", "notification.sent",
            "已向绑定家属推送告警通知",
        ))

    # 按时间排序（ISO 字符串同偏移下字典序即时间序；混合来源用解析比较）
    entries.sort(key=lambda e: e.ts)

    metrics = TimelineMetrics()
    if confirmed is not None:
        metrics.edge_confirm_latency_ms = float(incident.confirm_latency_ms)
        metrics.edge_to_cloud_ingest_ms = diff_ms(confirmed.received_at, confirmed.occurred_at)
        if interp is not None:
            metrics.ingest_to_ai_ready_ms = diff_ms(interp.created_at, confirmed.received_at)
        if notif is not None:
            metrics.confirm_to_family_notified_ms = diff_ms(notif.created_at, confirmed.occurred_at)

    return TimelineResponse(incident_id=incident.incident_id, metrics=metrics, entries=entries)
