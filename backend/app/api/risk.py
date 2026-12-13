"""10 Hz 跌倒前兆预警与演示前兆注入接口。"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select

from app.ai.proactive import evaluate_elder_risk, to_alert_out
from app.api.deps import CurrentUser, DbDep, ensure_elder_access, require_role
from app.core.config import get_settings
from app.core.errors import ApiProblem, problem_404
from app.core.ids import new_id
from app.core.timeutil import TZ_CN, now_iso
from app.models.entities import Device, EdgeEvent, Elder, ProactiveAlert, TelemetryPoint, User
from app.schemas.api import (
    PrecursorSeedResponse,
    ProactiveAlertOut,
    RiskAckRequest,
    RiskAlertListResponse,
)
from app.services.privacy import scan_privacy

router = APIRouter(tags=["risk"])


def _project_for_role(out: ProactiveAlertOut, role: str) -> ProactiveAlertOut:
    if role == "family":
        # 家属端展示温和版提示，隐藏照护员内部确认备注
        return out.model_copy(update={"ack_note": ""})
    return out


@router.get("/elders/{elder_id}/risk", response_model=ProactiveAlertOut)
async def get_elder_risk(elder_id: str, user: CurrentUser, db: DbDep) -> ProactiveAlertOut:
    ensure_elder_access(user, elder_id)
    elder = (await db.execute(
        select(Elder).where(Elder.elder_id == elder_id)
    )).scalar_one_or_none()
    if elder is None:
        raise problem_404("老人档案不存在")

    latest = (await db.execute(
        select(ProactiveAlert)
        .where(ProactiveAlert.elder_id == elder_id)
        .order_by(ProactiveAlert.created_at.desc(), ProactiveAlert.id.desc())
    )).scalars().first()
    if latest is not None:
        return _project_for_role(to_alert_out(latest), user.role)

    out = await evaluate_elder_risk(db, elder_id, persist=False, allow_llm=False)
    return _project_for_role(out, user.role)


@router.post("/elders/{elder_id}/risk/evaluate", response_model=ProactiveAlertOut)
async def evaluate_elder_risk_endpoint(
    elder_id: str,
    db: DbDep,
    user: Annotated[User, Depends(require_role("caregiver", "demo"))],
) -> ProactiveAlertOut:
    del user
    elder = (await db.execute(
        select(Elder).where(Elder.elder_id == elder_id)
    )).scalar_one_or_none()
    if elder is None:
        raise problem_404("老人档案不存在")
    return await evaluate_elder_risk(db, elder_id, persist=True, allow_llm=True)


@router.get("/risk-alerts", response_model=RiskAlertListResponse)
async def list_risk_alerts(
    user: CurrentUser,
    db: DbDep,
    status: str | None = Query(default=None),
    elder_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
) -> RiskAlertListResponse:
    q = select(ProactiveAlert).order_by(ProactiveAlert.created_at.desc(), ProactiveAlert.id.desc())
    if status:
        statuses = [s.strip() for s in status.split(",") if s.strip()]
        q = q.where(ProactiveAlert.status.in_(statuses))
    if elder_id:
        ensure_elder_access(user, elder_id)
        q = q.where(ProactiveAlert.elder_id == elder_id)
    elif user.role == "family":
        q = q.where(ProactiveAlert.elder_id.in_(user.bound_elder_ids or ["__none__"]))

    rows = (await db.execute(q.limit(limit))).scalars().all()
    return RiskAlertListResponse(
        items=[_project_for_role(to_alert_out(r), user.role) for r in rows]
    )


@router.post("/risk-alerts/{alert_id}/ack", response_model=ProactiveAlertOut)
async def ack_risk_alert(
    alert_id: str,
    body: RiskAckRequest,
    db: DbDep,
    user: Annotated[User, Depends(require_role("caregiver"))],
) -> ProactiveAlertOut:
    row = (await db.execute(
        select(ProactiveAlert).where(ProactiveAlert.alert_id == alert_id)
    )).scalar_one_or_none()
    if row is None:
        raise problem_404("前兆预警不存在")

    violation = scan_privacy({"note": body.note}, "risk_ack")
    if violation:
        raise ApiProblem(422, "Unprocessable Entity", "PRIVACY_VIOLATION", violation)

    row.status = "acknowledged" if body.action == "acknowledge" else "dismissed"
    row.ack_by = user.display_name or user.username
    row.ack_note = body.note
    row.ack_at = now_iso()
    await db.commit()
    return to_alert_out(row)


@router.post("/demo/precursor-seed", response_model=PrecursorSeedResponse)
async def seed_demo_precursor(
    db: DbDep,
    user: Annotated[User, Depends(require_role("caregiver", "demo"))],
    elder_id: str = Query(default="eld_demo_01"),
) -> PrecursorSeedResponse:
    """非生产环境下，为演示老人注入 7 日基线 + 近 24h 前兆异常并触发评估。"""
    del user
    if get_settings().env.lower() == "prod":
        raise ApiProblem(403, "Forbidden", "DEMO_DISABLED", "生产环境禁用前兆演示注入")

    elder = (await db.execute(
        select(Elder).where(Elder.elder_id == elder_id)
    )).scalar_one_or_none()
    if elder is None:
        raise problem_404("老人档案不存在")
    device = (await db.execute(
        select(Device).where(Device.elder_id == elder_id)
    )).scalars().first()
    if device is None:
        raise problem_404("该老人尚未绑定设备")

    now_cn = datetime.now(tz=TZ_CN).replace(tzinfo=None)
    pts_added = 0
    # 1. 基线（前 4 天）：日间走动充分、夜间安静
    for day in (5, 4, 3, 2):
        day_base = (now_cn - timedelta(days=day)).replace(hour=10, minute=0, second=0, microsecond=0)
        for i in range(20):
            ts = day_base + timedelta(seconds=i * 30)
            db.add(TelemetryPoint(
                device_id=device.device_id,
                ts=ts,
                ts_iso=ts.replace(tzinfo=TZ_CN).isoformat(timespec="milliseconds"),
                acc_g=[0.08, 0.12, 1.02],
                acc_peak_g=1.18,
                gyro_peak_dps=36.0,
                csi_var=25,
                state=1 if i < 12 else 0,
            ))
            pts_added += 1
        night_base = (now_cn - timedelta(days=day)).replace(hour=2, minute=0, second=0, microsecond=0)
        for i in range(12):
            ts = night_base + timedelta(seconds=i * 20)
            db.add(TelemetryPoint(
                device_id=device.device_id,
                ts=ts,
                ts_iso=ts.replace(tzinfo=TZ_CN).isoformat(timespec="milliseconds"),
                acc_g=[0.02, 0.04, 0.99],
                acc_peak_g=1.01,
                gyro_peak_dps=4.0,
                csi_var=12,
                state=0,
            ))
            pts_added += 1

    # 2. 近 24h 前兆异常：日间步行骤降 + 夜间频繁离床 + 步态晃动放大
    if 6 <= now_cn.hour < 22:
        day_recent = now_cn - timedelta(hours=1)
    else:
        day_recent = (now_cn - timedelta(hours=12)).replace(hour=14, minute=0, second=0, microsecond=0)
    for i in range(20):
        ts = day_recent + timedelta(seconds=i * 20)
        walking = i < 3
        db.add(TelemetryPoint(
            device_id=device.device_id,
            ts=ts,
            ts_iso=ts.replace(tzinfo=TZ_CN).isoformat(timespec="milliseconds"),
            acc_g=[0.35, 0.45, 1.55] if walking else [0.02, 0.03, 0.99],
            acc_peak_g=1.82 if walking else 1.02,
            gyro_peak_dps=138.0 if walking else 5.0,
            csi_var=28 if walking else 12,
            state=1 if walking else 0,
        ))
        pts_added += 1

    if now_cn.hour >= 22 or now_cn.hour < 6:
        night_recent = now_cn - timedelta(minutes=150)
    else:
        night_recent = now_cn.replace(hour=1, minute=30, second=0, microsecond=0)
    for bout in range(3):
        for i in range(7):
            ts = night_recent + timedelta(minutes=bout * 45, seconds=i * 5)
            is_walk = i < 6
            db.add(TelemetryPoint(
                device_id=device.device_id,
                ts=ts,
                ts_iso=ts.replace(tzinfo=TZ_CN).isoformat(timespec="milliseconds"),
                acc_g=[0.28, 0.40, 1.48] if is_walk else [0.02, 0.03, 0.99],
                acc_peak_g=1.74 if is_walk else 1.01,
                gyro_peak_dps=128.0 if is_walk else 4.0,
                csi_var=27 if is_walk else 12,
                state=1 if is_walk else 0,
            ))
            pts_added += 1

    # 3. 2 次近 72h 未确认险情（fall.cancelled）
    events_added = 0
    for idx in range(1, 3):
        ev_ts = now_cn - timedelta(hours=18 * idx)
        ev_iso = ev_ts.replace(tzinfo=TZ_CN).isoformat(timespec="milliseconds")
        db.add(EdgeEvent(
            event_id=new_id("pre"),
            device_id=device.device_id,
            boot_id=999,
            evt_seq=900 + idx,
            type="fall.cancelled",
            source="synthetic",
            device_ts_ms=idx * 1000,
            occurred_at=ev_iso,
            ts=ev_ts,
            time_quality="estimated",
            received_at=now_iso(),
            payload={"cancel_reason": "motion_resumed", "to_state": "walk"},
        ))
        events_added += 1

    await db.commit()
    alert = await evaluate_elder_risk(db, elder_id, persist=True, allow_llm=True)
    return PrecursorSeedResponse(
        elder_id=elder_id,
        device_id=device.device_id,
        telemetry_points_added=pts_added,
        near_miss_events_added=events_added,
        alert=alert,
    )
