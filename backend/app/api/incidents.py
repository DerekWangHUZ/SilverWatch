"""跌倒工单、时间线、AI 解读与 3D 回放片段（§2.3.3–§2.3.5）。"""
import csv
import io
import json
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy import select

from app.api.deps import CurrentUser, DbDep, require_role
from app.core.errors import problem_404
from app.core.ids import new_id
from app.core.redis import get_redis
from app.models.entities import CareAction, Clip, Incident, Interpretation, User
from app.schemas.api import (
    ActionRecordOut,
    ActionRequest,
    ActionResponse,
    ClipResponse,
    IncidentListResponse,
    IncidentOut,
    InterpretationOut,
    InterpretationSummary,
    RegenerateResponse,
    TimelineResponse,
)
from app.services import ws_broker
from app.services.clip_convert import convert_clip
from app.services.incident_state import next_care_status
from app.services.timeline import build_timeline

router = APIRouter(tags=["incidents"])

AI_TASK_QUEUE = "sw:events"


def _incident_out(incident: Incident, interp: Interpretation | None) -> IncidentOut:
    summary = None
    if interp is not None:
        summary = InterpretationSummary(
            status=interp.status,
            severity=interp.severity,
            headline=interp.headline,
            is_fallback=bool((interp.model_meta or {}).get("is_fallback", False)),
        )
    return IncidentOut(
        incident_id=incident.incident_id,
        elder_id=incident.elder_id,
        device_id=incident.device_id,
        event_id=incident.event_id,
        source=incident.source,
        care_status=incident.care_status,
        edge_status=incident.edge_status,
        peak_acc_g=incident.peak_acc_g,
        confirm_latency_ms=incident.confirm_latency_ms,
        impact_at=incident.impact_at,
        confirmed_at=incident.confirmed_at,
        has_clip=incident.has_clip,
        created_at=incident.created_at.isoformat(),
        updated_at=incident.updated_at.isoformat(),
        interpretation=summary,
    )


@router.get("/incidents", response_model=IncidentListResponse)
async def list_incidents(
    user: CurrentUser,
    db: DbDep,
    care_status: str | None = Query(default=None),
    elder_id: str | None = Query(default=None),
    source: str | None = Query(default=None),
    cursor: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> IncidentListResponse:
    q = select(Incident).order_by(Incident.created_at.desc(), Incident.id.desc())
    if care_status:
        statuses = [s.strip() for s in care_status.split(",") if s.strip()]
        q = q.where(Incident.care_status.in_(statuses))
    if elder_id:
        q = q.where(Incident.elder_id == elder_id)
    if source:
        q = q.where(Incident.source == source)
    if user.role == "family":
        q = q.where(Incident.elder_id.in_(user.bound_elder_ids or ["__none__"]))
    q = q.offset(cursor).limit(limit + 1)
    incidents = (await db.execute(q)).scalars().all()

    has_more = len(incidents) > limit
    items = []
    for inc in incidents[:limit]:
        interp = (await db.execute(
            select(Interpretation).where(Interpretation.incident_id == inc.incident_id)
        )).scalar_one_or_none()
        items.append(_incident_out(inc, interp))
    return IncidentListResponse(
        items=items,
        next_cursor=str(cursor + limit) if has_more else None,
    )


async def _get_incident(db, incident_id: str, user) -> Incident:
    incident = (await db.execute(
        select(Incident).where(Incident.incident_id == incident_id)
    )).scalar_one_or_none()
    if incident is None:
        raise problem_404("工单不存在")
    if user.role == "family" and incident.elder_id not in (user.bound_elder_ids or []):
        raise problem_404("工单不存在")
    return incident


@router.get("/incidents/{incident_id}", response_model=IncidentOut)
async def incident_detail(incident_id: str, user: CurrentUser, db: DbDep) -> IncidentOut:
    incident = await _get_incident(db, incident_id, user)
    interp = (await db.execute(
        select(Interpretation).where(Interpretation.incident_id == incident.incident_id)
    )).scalar_one_or_none()
    return _incident_out(incident, interp)


@router.post("/incidents/{incident_id}/actions", response_model=ActionResponse)
async def incident_action(
    incident_id: str,
    body: ActionRequest,
    db: DbDep,
    user: Annotated[User, Depends(require_role("caregiver"))],
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> ActionResponse:
    """照护员流转工单（仅 caregiver；支持 Idempotency-Key 幂等）。"""
    incident = await _get_incident(db, incident_id, user)

    # 幂等：同工单同 Key 的重复请求直接返回既有结果
    if idempotency_key:
        existing = (await db.execute(
            select(CareAction).where(
                CareAction.incident_id == incident_id,
                CareAction.idempotency_key == idempotency_key,
            )
        )).scalar_one_or_none()
        if existing is not None:
            return ActionResponse(
                incident_id=incident_id,
                care_status=incident.care_status,
                edge_status=incident.edge_status,
                action_record=ActionRecordOut(
                    action_id=existing.action_id,
                    action=existing.action,
                    actor_name=existing.actor_name,
                    note=existing.note,
                    created_at=existing.created_at.isoformat(),
                ),
            )

    target = next_care_status(incident.care_status, body.action)
    action = CareAction(
        action_id=new_id("act"),
        incident_id=incident_id,
        action=body.action,
        actor_name=user.display_name or user.username,
        note=body.note,
        idempotency_key=idempotency_key,
    )
    db.add(action)
    incident.care_status = target
    await db.commit()

    record = ActionRecordOut(
        action_id=action.action_id,
        action=action.action,
        actor_name=action.actor_name,
        note=action.note,
        created_at=action.created_at.isoformat(),
    )
    topics = ["incidents"]
    if incident.elder_id:
        topics.append(f"elder:{incident.elder_id}")
    await ws_broker.publish(topics, "incident.updated", {
        "incident_id": incident_id,
        "care_status": incident.care_status,
        "edge_status": incident.edge_status,
        "has_clip": incident.has_clip,
        "latest_action": record.model_dump(),
    })
    return ActionResponse(
        incident_id=incident_id,
        care_status=incident.care_status,
        edge_status=incident.edge_status,
        action_record=record,
    )


@router.get("/incidents/{incident_id}/timeline", response_model=TimelineResponse)
async def incident_timeline(incident_id: str, user: CurrentUser, db: DbDep) -> TimelineResponse:
    incident = await _get_incident(db, incident_id, user)
    return await build_timeline(db, incident)


@router.get("/incidents/{incident_id}/interpretation", response_model=InterpretationOut)
async def get_interpretation(incident_id: str, user: CurrentUser, db: DbDep) -> InterpretationOut:
    await _get_incident(db, incident_id, user)
    interp = (await db.execute(
        select(Interpretation).where(Interpretation.incident_id == incident_id)
    )).scalar_one_or_none()
    if interp is None:
        raise problem_404("解读尚未生成")
    return InterpretationOut(
        status=interp.status,
        severity=interp.severity,
        headline=interp.headline,
        narrative=interp.narrative,
        risk_factors=interp.risk_factors or [],
        recommended_actions=interp.recommended_actions or [],
        caregiver_brief=interp.caregiver_brief,
        family_notice=interp.family_notice,
        model_meta=interp.model_meta or {},
        motion_semantics=interp.motion_semantics or None,
        knowledge_citations=interp.knowledge_citations or [],
        reasoning_steps=interp.reasoning_steps or [],
    )


@router.post("/incidents/{incident_id}/interpretation/regenerate",
             response_model=RegenerateResponse, status_code=202)
async def regenerate_interpretation(
    incident_id: str,
    db: DbDep,
    user: Annotated[User, Depends(require_role("caregiver", "demo"))],
) -> RegenerateResponse:
    await _get_incident(db, incident_id, user)
    r = get_redis()
    await r.rpush(AI_TASK_QUEUE, json.dumps({
        "incident_id": incident_id, "event_id": "regenerate",
    }))
    return RegenerateResponse(incident_id=incident_id)


@router.get("/incidents/{incident_id}/clip")
async def incident_clip(
    incident_id: str,
    user: CurrentUser,
    db: DbDep,
    format: str = Query(default="json", pattern="^(json|csv)$"),
):
    incident = await _get_incident(db, incident_id, user)
    clip = (await db.execute(
        select(Clip).where(Clip.event_id == incident.event_id)
    )).scalar_one_or_none()
    if clip is None:
        raise problem_404("回放片段尚未上传")

    if format == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(clip.columns or [])
        for row in clip.rows or []:
            writer.writerow(row)
        return Response(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{incident_id}.csv"'},
        )

    data: ClipResponse = convert_clip(clip, incident_id)
    return json.loads(data.model_dump_json())
