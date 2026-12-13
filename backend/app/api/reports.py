"""AI 健康周报查询接口。"""
import asyncio
from typing import Literal

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.ai.weekly import (
    REPORT_WAIT_S,
    get_or_generate_report,
    rolling_period,
    to_report_out,
)
from app.api.deps import CurrentUser, DbDep
from app.core.errors import ApiProblem, problem_404
from app.models.entities import Elder
from app.schemas.api import WeeklyReportOut

router = APIRouter(tags=["reports"])


@router.get("/elders/{elder_id}/report", response_model=WeeklyReportOut)
async def elder_weekly_report(
    elder_id: str,
    user: CurrentUser,
    db: DbDep,
    period: Literal["last_7d"] = Query(default="last_7d"),
    refresh: bool = Query(default=False),
) -> WeeklyReportOut:
    if user.role == "family" and elder_id not in (user.bound_elder_ids or []):
        raise problem_404("周报不存在或无权访问")
    elder = (await db.execute(
        select(Elder).where(Elder.elder_id == elder_id)
    )).scalars().first()
    if elder is None:
        raise problem_404("老人档案不存在")

    force_refresh = refresh and user.role in ("caregiver", "demo")
    try:
        report = await asyncio.wait_for(
            get_or_generate_report(elder_id, rolling_period(), force_refresh=force_refresh),
            timeout=REPORT_WAIT_S,
        )
    except asyncio.TimeoutError as exc:
        raise ApiProblem(
            504, "Gateway Timeout", "REPORT_TIMEOUT", "周报生成超时，请稍后重试"
        ) from exc
    return to_report_out(report)
