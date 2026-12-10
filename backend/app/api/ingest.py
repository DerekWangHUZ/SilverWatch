"""边云 Ingest 接入管线（§1.7）：四类广域网段端点 + Device Token 鉴权。"""
import logging
from typing import Annotated

from fastapi import APIRouter, Header, Request
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DbDep
from app.core.errors import problem_422
from app.core.request_body import decode_json_body
from app.schemas.ingest import (
    ClipEnvelope,
    EventEnvelope,
    EventsIngestResult,
    RejectedItem,
    StatusEnvelope,
    TelemetryEnvelope,
)
from app.services import ingest_svc
from app.services.privacy import scan_privacy

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ingest", tags=["ingest"])

_event_adapter = TypeAdapter(EventEnvelope)
_status_adapter = TypeAdapter(StatusEnvelope)
_telemetry_adapter = TypeAdapter(TelemetryEnvelope)
_clip_adapter = TypeAdapter(ClipEnvelope)


async def _device_from_token(session: AsyncSession, authorization: str | None) -> object:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise problem_422("DEVICE_AUTH_FAILED", "缺少 Device Token")
    return await ingest_svc.resolve_device_by_token(session, authorization.split(" ", 1)[1].strip())


@router.post("/events", response_model=EventsIngestResult)
async def ingest_events(
    request: Request,
    db: DbDep,
    authorization: str | None = Header(default=None),
) -> EventsIngestResult:
    """批量上报事件（1..100 条）：accepted / duplicates / rejected 三段语义。"""
    device = await _device_from_token(db, authorization)
    raw = await decode_json_body(request)
    if not isinstance(raw, dict) or not isinstance(raw.get("items"), list):
        raise problem_422("SCHEMA_VIOLATION", "请求体必须为 {\"items\": [...]}")

    valid: list[EventEnvelope] = []
    rejected: list[RejectedItem] = []
    for i, item in enumerate(raw["items"]):
        reason = scan_privacy(item)
        if reason:
            rejected.append(RejectedItem(
                event_id=str(item.get("body", {}).get("event_id", f"items[{i}]")),
                code="PRIVACY_VIOLATION", reason=reason,
            ))
            continue
        try:
            valid.append(_event_adapter.validate_python(item))
        except ValidationError as e:
            rejected.append(RejectedItem(
                event_id=str(item.get("body", {}).get("event_id", f"items[{i}]")),
                code="SCHEMA_VIOLATION",
                reason="; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:3]),
            ))

    result = await ingest_svc.ingest_events(db, device, valid)
    result.rejected.extend(rejected)
    return result


@router.post("/telemetry", status_code=204)
async def ingest_telemetry(
    request: Request,
    db: DbDep,
    authorization: str | None = Header(default=None),
) -> None:
    device = await _device_from_token(db, authorization)
    raw = await decode_json_body(request)
    reason = scan_privacy(raw)
    if reason:
        raise problem_422("PRIVACY_VIOLATION", reason)
    try:
        env = _telemetry_adapter.validate_python(raw)
    except ValidationError as e:
        raise problem_422("SCHEMA_VIOLATION", e.errors()[0]["msg"])
    await ingest_svc.ingest_telemetry(db, device, env)


@router.post("/clips", status_code=201)
async def ingest_clips(
    request: Request,
    db: DbDep,
    authorization: str | None = Header(default=None),
):
    device = await _device_from_token(db, authorization)
    raw = await decode_json_body(request)
    reason = scan_privacy(raw)
    if reason:
        raise problem_422("PRIVACY_VIOLATION", reason)
    try:
        env = _clip_adapter.validate_python(raw)
    except ValidationError as e:
        raise problem_422("SCHEMA_VIOLATION", e.errors()[0]["msg"])
    return await ingest_svc.ingest_clip(db, device, env)


@router.post("/heartbeats", status_code=204)
async def ingest_heartbeats(
    request: Request,
    db: DbDep,
    authorization: str | None = Header(default=None),
) -> None:
    device = await _device_from_token(db, authorization)
    raw = await decode_json_body(request)
    reason = scan_privacy(raw)
    if reason:
        raise problem_422("PRIVACY_VIOLATION", reason)
    try:
        env = _status_adapter.validate_python(raw)
    except ValidationError as e:
        raise problem_422("SCHEMA_VIOLATION", e.errors()[0]["msg"])
    await ingest_svc.ingest_heartbeat(db, device, env)
