"""演示重放控制接口（§2.3.7）：评委只打开网页即可复现演示剧本。

- 场景由 replay 模块提供（device-bridge CSV 重放引擎的薄封装）；
- 重放任务经由标准 Ingest API 入库与推送，与真机链路完全一致；
- Redis 计数锁限制并发运行数 <= DEMO_MAX_CONCURRENT。
"""
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from app.api.deps import CurrentUser, DbDep, require_role
from app.core.config import get_settings
from app.core.errors import problem_404, problem_409
from app.core.ids import new_id
from app.core.redis import get_redis
from app.models.entities import User
from app.schemas.api import (
    DemoRunOut,
    DemoRunRequest,
    DemoScenarioListResponse,
)
from replay.runner import cancel_run, get_run_outbox_pending, get_run_status, start_run

router = APIRouter(prefix="/demo", tags=["demo"])

ACTIVE_KEY = "sw:demo:active"


@router.get("/scenarios", response_model=DemoScenarioListResponse)
async def list_scenarios(user: CurrentUser) -> DemoScenarioListResponse:
    from replay.scenarios import list_scenarios as _list

    return DemoScenarioListResponse(items=_list())


@router.post("/runs", response_model=DemoRunOut, status_code=201)
async def create_run(
    body: DemoRunRequest,
    db: DbDep,
    user: Annotated[User, Depends(require_role("caregiver", "demo"))],
) -> DemoRunOut:
    from replay.scenarios import get_scenario
    scenario = get_scenario(body.scenario_id)
    if scenario is None:
        raise problem_404(f"场景不存在: {body.scenario_id}")

    r = get_redis()
    active = int(await r.get(ACTIVE_KEY) or 0)
    if active >= get_settings().demo_max_concurrent:
        raise problem_409("DEMO_BUSY", "并发演示任务已达上限，请稍后再试")

    run_id = new_id("run")
    await r.incr(ACTIVE_KEY)
    start_run(
        run_id=run_id,
        scenario=scenario,
        elder_id=body.elder_id,
        speed=body.speed,
        simulate_outage=body.simulate_outage or scenario.simulate_outage,
        active_key=ACTIVE_KEY,
    )
    return DemoRunOut(run_id=run_id, status="running", device_id="bs-replay01")


@router.get("/runs/{run_id}", response_model=DemoRunOut)
async def run_status(run_id: str, user: CurrentUser) -> DemoRunOut:
    status = get_run_status(run_id)
    if status is None:
        raise problem_404("演示任务不存在")
    return DemoRunOut(
        run_id=run_id,
        status=status,
        device_id="bs-replay01",
        outbox_pending=get_run_outbox_pending(run_id),
    )


@router.delete("/runs/{run_id}", status_code=204)
async def abort_run(
    run_id: str,
    user: Annotated[User, Depends(require_role("caregiver", "demo"))],
) -> None:
    cancel_run(run_id)
