"""家属通知（§2.3.6 P0）。"""
from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import CurrentUser, DbDep
from app.core.errors import problem_404
from app.core.timeutil import now_iso
from app.models.entities import Notification
from app.schemas.api import NotificationListResponse, NotificationOut

router = APIRouter(prefix="/me", tags=["notifications"])


@router.get("/notifications", response_model=NotificationListResponse)
async def list_notifications(
    user: CurrentUser,
    db: DbDep,
    unread_only: bool = Query(default=False),
    cursor: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
) -> NotificationListResponse:
    q = select(Notification).where(Notification.user_id == user.user_id)
    if unread_only:
        q = q.where(Notification.read_at.is_(None))
    q = q.order_by(Notification.created_at.desc(), Notification.id.desc())
    q = q.offset(cursor).limit(limit + 1)
    rows = (await db.execute(q)).scalars().all()
    has_more = len(rows) > limit
    return NotificationListResponse(
        items=[
            NotificationOut(
                notification_id=n.notification_id,
                incident_id=n.incident_id,
                headline=n.headline,
                family_notice=n.family_notice,
                read_at=n.read_at,
                created_at=n.created_at.isoformat(),
            )
            for n in rows[:limit]
        ],
        next_cursor=str(cursor + limit) if has_more else None,
    )


@router.post("/notifications/{notification_id}/read", status_code=204)
async def mark_read(notification_id: str, user: CurrentUser, db: DbDep) -> None:
    n = (await db.execute(
        select(Notification).where(
            Notification.notification_id == notification_id,
            Notification.user_id == user.user_id,
        )
    )).scalar_one_or_none()
    if n is None:
        raise problem_404("通知不存在")
    if n.read_at is None:
        n.read_at = now_iso()
        await db.commit()
