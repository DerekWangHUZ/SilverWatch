"""Ingest 管线核心逻辑（§1.7 / §1.8 / §2.5）。

- event_id 全局唯一幂等去重（At-least-once + 服务端去重 = 等效 Exactly-once）；
- 事件先落库，再按同一 boot 的连续 evt_seq 应用，乱序到达等待缺口补齐；
- fall.suspected 严禁建单；仅 fall.confirmed 建单并投递 AI 解读任务；
- alarm.cleared 仅更新 edge_status，不自动关闭人工处置工单。
"""
import json
import logging
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import problem_422
from app.core.ids import new_id
from app.core.redis import get_redis
from app.core.timeutil import TZ_CN, now_iso, parse_iso
from app.models.entities import Clip, Device, EdgeEvent, Elder, Incident, TelemetryPoint
from app.schemas.ingest import (
    ClipEnvelope,
    EventEnvelope,
    EventsIngestResult,
    RejectedItem,
    StatusEnvelope,
    TelemetryEnvelope,
)
from app.services import ws_broker
from app.services.incident_state import edge_status_from_clear_reason

logger = logging.getLogger(__name__)

AI_TASK_QUEUE = "sw:events"


def _to_local_naive(dt: datetime) -> datetime:
    """将业务时刻统一转换为无时区的北京时间墙钟，兼容 SQLite/MySQL DateTime 列。"""
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(TZ_CN).replace(tzinfo=None)


def _topics_for(device: Device) -> list[str]:
    topics = ["incidents", "devices"]
    if device.elder_id:
        topics.append(f"elder:{device.elder_id}")
    return topics


async def _pending_events_for_device(session: AsyncSession, device: Device) -> list[EdgeEvent]:
    rows = (await session.execute(
        select(EdgeEvent)
        .where(EdgeEvent.device_id == device.device_id)
        .where(
            (EdgeEvent.boot_id > device.last_boot_id)
            | ((EdgeEvent.boot_id == device.last_boot_id)
               & (EdgeEvent.evt_seq > device.last_evt_seq))
        )
        .order_by(EdgeEvent.boot_id, EdgeEvent.evt_seq, EdgeEvent.id)
    )).scalars().all()
    return rows


async def _apply_pending_events(
    session: AsyncSession,
    device: Device,
    pending_tasks: list[dict],
    pending_publishes: list[tuple[list[str], str, dict]],
) -> None:
    events = await _pending_events_for_device(session, device)
    events_by_boot: dict[int, list[EdgeEvent]] = {}
    for event in events:
        events_by_boot.setdefault(event.boot_id, []).append(event)

    for boot_id, boot_events in events_by_boot.items():
        if boot_id < device.last_boot_id:
            continue
        expected_seq = (
            1 if boot_id > device.last_boot_id else max(1, device.last_evt_seq + 1)
        )
        for event in boot_events:
            if event.evt_seq < expected_seq:
                continue
            if event.evt_seq > expected_seq:
                break
            await _apply_event(
                session, device, event, pending_tasks, pending_publishes
            )
            device.last_boot_id = boot_id
            device.last_evt_seq = event.evt_seq
            expected_seq += 1


async def ingest_events(
    session: AsyncSession,
    device: Device,
    items: list[EventEnvelope],
) -> EventsIngestResult:
    accepted: list[str] = []
    duplicates: list[str] = []
    rejected: list[RejectedItem] = []
    # Redis 副作用（AI 任务投递 + WS 推送）先收集，commit 之后再执行，
    # 避免 Worker/前端抢在事务提交前消费到尚未落库的数据
    pending_tasks: list[dict] = []
    pending_publishes: list[tuple[list[str], str, dict]] = []

    # 先持久化，再按同一 boot 的连续 evt_seq 应用，避免乱序到达提前翻转状态。
    locked_device = (await session.execute(
        select(Device).where(Device.id == device.id).with_for_update()
    )).scalar_one()
    device = locked_device
    ordered = sorted(items, key=lambda e: (e.boot_id, e.body.evt_seq))
    for env in ordered:
        body = env.body
        if env.device_id != device.device_id:
            rejected.append(RejectedItem(
                event_id=body.event_id, code="DEVICE_MISMATCH",
                reason=f"信封 device_id={env.device_id} 与鉴权设备 {device.device_id} 不符",
            ))
            continue

        exists = await session.execute(
            select(EdgeEvent.id).where(EdgeEvent.event_id == body.event_id)
        )
        if exists.scalar_one_or_none() is not None:
            duplicates.append(body.event_id)
            continue

        occurred = _to_local_naive(parse_iso(env.occurred_at))
        event = EdgeEvent(
            event_id=body.event_id,
            device_id=env.device_id,
            boot_id=env.boot_id,
            evt_seq=body.evt_seq,
            type=body.type,
            source=env.source,
            device_ts_ms=env.device_ts_ms or 0,
            occurred_at=env.occurred_at,
            ts=occurred,
            time_quality=env.time_quality,
            bridge_observed_at=env.bridge_observed_at or "",
            received_at=now_iso(),
            replayed_after_outage=body.replayed_after_outage,
            payload=body.payload.model_dump(),
        )
        session.add(event)
        await session.flush()
        accepted.append(body.event_id)

    try:
        await _apply_pending_events(session, device, pending_tasks, pending_publishes)
    except Exception:  # noqa: BLE001
        logger.exception("事件副作用执行失败: device_id=%s", device.device_id)

    await session.commit()

    # 事务已提交：安全投递 AI 任务与 WS 推送
    r = get_redis()
    for task in pending_tasks:
        await r.rpush(AI_TASK_QUEUE, json.dumps(task))
    for topics, msg_type, data in pending_publishes:
        await ws_broker.publish(topics, msg_type, data)

    return EventsIngestResult(
        accepted=accepted,
        duplicates=duplicates,
        rejected=rejected,
        server_time=now_iso(),
    )


async def _apply_event(
    session: AsyncSession, device: Device, event: EdgeEvent,
    pending_tasks: list[dict],
    pending_publishes: list[tuple[list[str], str, dict]],
) -> None:
    body = event
    payload = body.payload
    topics = _topics_for(device)

    def defer(topics_: list[str], msg_type: str, data: dict) -> None:
        pending_publishes.append((topics_, msg_type, data))

    if body.type == "fall.suspected":
        device.current_edge_state = "fall_pending"
        defer(topics, "incident.suspected", {
            "device_id": device.device_id,
            "event_id": body.event_id,
            "status": "pending",
            "impact_acc_g": payload["impact_acc_g"],
            "occurred_at": body.occurred_at,
        })

    elif body.type == "fall.cancelled":
        device.current_edge_state = payload["to_state"]
        defer(topics, "incident.suspected", {
            "device_id": device.device_id,
            "event_id": body.event_id,
            "status": "cancelled",
            "cancel_reason": payload["cancel_reason"],
            "occurred_at": body.occurred_at,
        })

    elif body.type == "fall.confirmed":
        device.current_edge_state = "fall_confirmed"
        incident = Incident(
            incident_id=new_id("inc"),
            elder_id=device.elder_id or "",
            device_id=device.device_id,
            event_id=body.event_id,
            source=body.source,
            care_status="open",
            edge_status="alarming",
            peak_acc_g=payload["peak_acc_g"],
            confirm_latency_ms=payload["confirm_latency_ms"],
            impact_at=body.occurred_at,
            confirmed_at=body.occurred_at,
        )
        session.add(incident)
        await session.flush()

        # AI 解读任务：commit 后统一投递（见 ingest_events）
        pending_tasks.append({
            "incident_id": incident.incident_id,
            "event_id": body.event_id,
        })

        defer(topics, "incident.created", {
            "incident_id": incident.incident_id,
            "event_id": body.event_id,
            "device_id": device.device_id,
            "elder_id": incident.elder_id,
            "peak_acc_g": payload["peak_acc_g"],
            "confirm_latency_ms": payload["confirm_latency_ms"],
            "care_status": "open",
            "edge_status": "alarming",
            "occurred_at": body.occurred_at,
        })

        orphan_clips = (await session.execute(
            select(Clip).where(
                Clip.event_id == body.event_id,
                Clip.incident_id.is_(None),
            )
        )).scalars().all()
        for clip in orphan_clips:
            clip.incident_id = incident.incident_id
        incident.has_clip = bool(orphan_clips)

    elif body.type == "alarm.cleared":
        device.current_edge_state = payload["to_state"]
        incident = await _find_incident_for_clear(
            session, device, payload.get("related_confirmed_event_id")
        )
        if incident is not None:
            incident.edge_status = edge_status_from_clear_reason(payload["clear_reason"])
            await session.flush()
            defer(topics, "incident.updated", {
                "incident_id": incident.incident_id,
                "care_status": incident.care_status,
                "edge_status": incident.edge_status,
                "has_clip": incident.has_clip,
                "clear_reason": payload["clear_reason"],
            })

    elif body.type in ("wearable.link_lost", "wearable.link_restored"):
        device.wearable_link = body.type == "wearable.link_restored"
        defer(topics, "device.status.changed", {
            "device_id": device.device_id,
            "online": True,
            "wearable_link": device.wearable_link,
            "current_edge_state": device.current_edge_state,
        })

    elif body.type == "device.boot":
        device.fw_version = payload["fw_version"]


async def _find_incident_for_clear(
    session: AsyncSession, device: Device, related_event_id: str | None
) -> Incident | None:
    if related_event_id:
        incident = (await session.execute(
            select(Incident).where(Incident.event_id == related_event_id)
        )).scalar_one_or_none()
        if incident is not None:
            return incident
    return (await session.execute(
        select(Incident)
        .where(Incident.device_id == device.device_id, Incident.edge_status == "alarming")
        .order_by(Incident.created_at.desc())
    )).scalars().first()


async def ingest_telemetry(
    session: AsyncSession, device: Device, env: TelemetryEnvelope
) -> None:
    base = _to_local_naive(parse_iso(env.occurred_at))
    points_out = []
    for p in env.body.points:
        ts = base + timedelta(milliseconds=p.offset_ms)
        ts_iso = ts.replace(tzinfo=TZ_CN).isoformat(timespec="milliseconds")
        session.add(TelemetryPoint(
            device_id=device.device_id,
            ts=ts,
            ts_iso=ts_iso,
            acc_g=p.acc_g,
            acc_peak_g=p.acc_peak_g,
            gyro_peak_dps=p.gyro_peak_dps,
            csi_var=p.csi_var,
            state=p.state,
        ))
        points_out.append({
            "ts": ts_iso,
            "acc_g": p.acc_g,
            "acc_peak_g": p.acc_peak_g,
            "gyro_peak_dps": p.gyro_peak_dps,
            "csi_var": p.csi_var,
            "state": p.state,
        })
    await session.commit()
    if device.elder_id:
        await ws_broker.publish([f"elder:{device.elder_id}"], "telemetry.batch", {
            "device_id": device.device_id,
            "points": points_out,
        })


async def ingest_clip(session: AsyncSession, device: Device, env: ClipEnvelope) -> dict:
    body = env.body
    incident = (await session.execute(
        select(Incident).where(Incident.event_id == body.event_id)
    )).scalar_one_or_none()

    clip = Clip(
        clip_id=new_id("clip"),
        event_id=body.event_id,
        incident_id=incident.incident_id if incident else None,
        device_id=device.device_id,
        rate_hz=body.rate_hz,
        scale=body.scale.model_dump(),
        impact_index=body.impact_index,
        confirm_index=body.confirm_index,
        columns=body.columns,
        rows=body.rows,
    )
    session.add(clip)
    if incident is not None:
        incident.has_clip = True
    await session.commit()

    if incident is not None:
        await ws_broker.publish(_topics_for(device), "incident.updated", {
            "incident_id": incident.incident_id,
            "care_status": incident.care_status,
            "edge_status": incident.edge_status,
            "has_clip": True,
        })
    return {"clip_id": clip.clip_id, "event_id": body.event_id}


async def ingest_heartbeat(session: AsyncSession, device: Device, env: StatusEnvelope) -> None:
    body = env.body
    s = get_settings()
    r = get_redis()
    online_key = f"online:{device.device_id}"
    was_online = await r.exists(online_key) == 1

    device.current_edge_state = body.state
    device.wearable_link = body.wearable_link
    device.oled_ok = body.oled_ok
    device.sd_ok = body.sd_ok
    device.csi_mode = body.csi_mode
    device.frames_ok = body.frames_ok
    device.frames_bad = body.frames_bad
    device.last_heartbeat_at = env.occurred_at
    await session.commit()

    await r.set(online_key, env.occurred_at, ex=s.heartbeat_ttl_s)

    if not was_online:
        await ws_broker.publish(_topics_for(device), "device.status.changed", {
            "device_id": device.device_id,
            "online": True,
            "wearable_link": body.wearable_link,
            "current_edge_state": body.state,
        })


async def resolve_device_by_token(session: AsyncSession, token: str) -> Device:
    from app.core.security import device_token_hash

    device = (await session.execute(
        select(Device).where(Device.token_hash == device_token_hash(token))
    )).scalar_one_or_none()
    if device is None:
        raise problem_422("DEVICE_AUTH_FAILED", "Device Token 无效")
    return device


async def elder_display_name(session: AsyncSession, elder_id: str) -> str:
    elder = (await session.execute(
        select(Elder).where(Elder.elder_id == elder_id)
    )).scalar_one_or_none()
    return elder.display_name if elder else elder_id
