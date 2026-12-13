"""老人档案、设备状态与遥测查询（§2.3.2 / §2.3.5）。"""
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.ai.rag import get_card
from app.api.deps import CurrentUser, DbDep, ensure_elder_access, require_role
from app.core.errors import ApiProblem, problem_404
from app.core.redis import get_redis
from app.core.timeutil import TZ_CN, parse_iso
from app.models.entities import Device, Elder, Incident, TelemetryPoint, User
from app.schemas.api import (
    DeviceDetailOut,
    DeviceListResponse,
    DeviceOut,
    ElderCard,
    ElderHealthProfile,
    ElderListResponse,
    KnowledgeCardOut,
    TelemetryPointOut,
    TelemetryResponse,
)
from app.services.privacy import scan_privacy

router = APIRouter(tags=["elders"])


def _local_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=TZ_CN)
    return value.astimezone(TZ_CN).replace(tzinfo=None)


async def _device_online(device_id: str) -> bool:
    return bool(await get_redis().exists(f"online:{device_id}"))


def _profile_out(elder: Elder, role: str) -> ElderHealthProfile:
    raw = dict(elder.health_profile or {})
    if role == "family":
        # 家属端不暴露照护员内部备注，保留慢病/辅具/居家隐患等共性信息
        raw.pop("care_notes", None)
    return ElderHealthProfile.model_validate(raw)


@router.get("/elders", response_model=ElderListResponse)
async def list_elders(user: CurrentUser, db: DbDep) -> ElderListResponse:
    elders = (await db.execute(select(Elder).order_by(Elder.elder_id))).scalars().all()
    if user.role == "family":
        allowed = set(user.bound_elder_ids or [])
        elders = [e for e in elders if e.elder_id in allowed]

    devices = {
        d.elder_id: d
        for d in (await db.execute(select(Device))).scalars().all()
        if d.elder_id
    }
    active_incidents = {
        i.elder_id: i.incident_id
        for i in (await db.execute(
            select(Incident).where(Incident.care_status.in_(["open", "acknowledged", "dispatched"]))
        )).scalars().all()
    }

    items = []
    for e in elders:
        d = devices.get(e.elder_id)
        items.append(ElderCard(
            elder_id=e.elder_id,
            display_name=e.display_name,
            age=e.age,
            living_mode=e.living_mode,
            device_id=d.device_id if d else None,
            device_online=await _device_online(d.device_id) if d else False,
            wearable_link=d.wearable_link if d else True,
            current_edge_state=d.current_edge_state if d else "idle",
            active_incident_id=active_incidents.get(e.elder_id),
            last_seen_at=d.last_heartbeat_at if d else None,
            health_profile=_profile_out(e, user.role),
        ))
    return ElderListResponse(items=items)


@router.get("/elders/{elder_id}")
async def elder_detail(elder_id: str, user: CurrentUser, db: DbDep) -> ElderCard:
    ensure_elder_access(user, elder_id)
    elder = (await db.execute(
        select(Elder).where(Elder.elder_id == elder_id)
    )).scalar_one_or_none()
    if elder is None:
        raise problem_404("老人档案不存在")
    device = (await db.execute(
        select(Device).where(Device.elder_id == elder_id)
    )).scalars().first()
    incident = (await db.execute(
        select(Incident)
        .where(Incident.elder_id == elder_id, Incident.care_status.in_(["open", "acknowledged", "dispatched"]))
        .order_by(Incident.created_at.desc())
    )).scalars().first()
    return ElderCard(
        elder_id=elder.elder_id,
        display_name=elder.display_name,
        age=elder.age,
        living_mode=elder.living_mode,
        device_id=device.device_id if device else None,
        device_online=await _device_online(device.device_id) if device else False,
        wearable_link=device.wearable_link if device else True,
        current_edge_state=device.current_edge_state if device else "idle",
        active_incident_id=incident.incident_id if incident else None,
        last_seen_at=device.last_heartbeat_at if device else None,
        health_profile=_profile_out(elder, user.role),
    )


@router.patch("/elders/{elder_id}/profile", response_model=ElderHealthProfile)
async def update_elder_profile(
    elder_id: str,
    body: ElderHealthProfile,
    db: DbDep,
    user: User = Depends(require_role("caregiver")),
) -> ElderHealthProfile:
    """更新老人健康与居家环境画像（仅 caregiver；强制隐私黑名单扫描）。"""
    del user
    elder = (await db.execute(
        select(Elder).where(Elder.elder_id == elder_id)
    )).scalar_one_or_none()
    if elder is None:
        raise problem_404("老人档案不存在")
    payload = body.model_dump()
    violation = scan_privacy(payload, "health_profile")
    if violation:
        raise ApiProblem(422, "Unprocessable Entity", "PRIVACY_VIOLATION", violation)
    elder.health_profile = payload
    await db.commit()
    return ElderHealthProfile.model_validate(payload)


@router.get("/knowledge/{kb_id}", response_model=KnowledgeCardOut)
async def knowledge_detail(kb_id: str, user: CurrentUser) -> KnowledgeCardOut:
    """查询适老护理知识库单条循证指南全文。"""
    del user
    card = get_card(kb_id)
    if card is None:
        raise problem_404("护理知识条目不存在")
    return KnowledgeCardOut.model_validate(card)


@router.get("/devices", response_model=DeviceListResponse)
async def list_devices(user: CurrentUser, db: DbDep) -> DeviceListResponse:
    devices = (await db.execute(select(Device).order_by(Device.device_id))).scalars().all()
    if user.role == "family":
        allowed = set(user.bound_elder_ids or [])
        devices = [d for d in devices if d.elder_id and d.elder_id in allowed]
    items = [
        DeviceOut(
            device_id=d.device_id,
            elder_id=d.elder_id,
            online=await _device_online(d.device_id),
            wearable_link=d.wearable_link,
            oled_ok=d.oled_ok,
            sd_ok=d.sd_ok,
            csi_mode=d.csi_mode,
            fw_version=d.fw_version,
            current_edge_state=d.current_edge_state,
            frames_ok=d.frames_ok,
            frames_bad=d.frames_bad,
        )
        for d in devices
    ]
    return DeviceListResponse(items=items)


@router.get("/devices/{device_id}", response_model=DeviceDetailOut)
async def device_detail(device_id: str, user: CurrentUser, db: DbDep) -> DeviceDetailOut:
    d = (await db.execute(
        select(Device).where(Device.device_id == device_id)
    )).scalar_one_or_none()
    if d is None:
        raise problem_404("设备不存在")
    ensure_elder_access(user, d.elder_id)
    return DeviceDetailOut(
        device_id=d.device_id,
        elder_id=d.elder_id,
        online=await _device_online(d.device_id),
        wearable_link=d.wearable_link,
        oled_ok=d.oled_ok,
        sd_ok=d.sd_ok,
        csi_mode=d.csi_mode,
        fw_version=d.fw_version,
        current_edge_state=d.current_edge_state,
        frames_ok=d.frames_ok,
        frames_bad=d.frames_bad,
        last_boot_id=d.last_boot_id,
        last_evt_seq=d.last_evt_seq,
        last_heartbeat_at=d.last_heartbeat_at or None,
    )


@router.get("/elders/{elder_id}/telemetry", response_model=TelemetryResponse)
async def elder_telemetry(
    elder_id: str,
    user: CurrentUser,
    db: DbDep,
    from_: datetime = Query(alias="from", default=None),
    to: datetime = Query(default=None),
    limit: int = Query(default=600, ge=1, le=6000),
) -> TelemetryResponse:
    ensure_elder_access(user, elder_id)
    device = (await db.execute(
        select(Device).where(Device.elder_id == elder_id)
    )).scalars().first()
    if device is None:
        return TelemetryResponse(items=[])

    q = select(TelemetryPoint).where(TelemetryPoint.device_id == device.device_id)
    if from_ is not None:
        q = q.where(TelemetryPoint.ts >= _local_naive(from_))
    if to is not None:
        q = q.where(TelemetryPoint.ts <= _local_naive(to))
    q = q.order_by(TelemetryPoint.ts.asc()).limit(limit)
    points = (await db.execute(q)).scalars().all()
    return TelemetryResponse(items=[
        TelemetryPointOut(
            ts=p.ts_iso,
            acc_g=p.acc_g,
            acc_peak_g=p.acc_peak_g,
            gyro_peak_dps=p.gyro_peak_dps,
            csi_var=p.csi_var,
            state=p.state,
        )
        for p in points
    ])
