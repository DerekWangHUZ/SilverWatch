"""SilverWatch 云后端入口。

lifespan 职责：
- 初始化数据库引擎（连接串即抽象：SQLite/MySQL 均可）；
- dev 环境自动建表（checkfirst），生产建议 alembic；
- 初始化 Redis（真实实例或 fakeredis）；
- 启动 WS Pub/Sub 扇出与 AI 解读 Worker 两个后台任务。
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.weekly import run_report_scheduler
from app.api import auth, copilot, demo, elders, incidents, ingest, notifications, reports, risk, ws, ws_ticket
from app.core.config import get_settings
from app.core.errors import ApiProblem
from app.core.log_redact import install_access_log_redaction
from app.core.redis import close_redis, init_redis
from app.db.base import get_engine, init_engine
from app.models.entities import Base
from app.services.ws_broker import pubsub_listener
from app.worker.interpret_worker import run_interpret_worker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 当前运行中的 app 实例（lifespan 启动时登记）：
# 供 replay runner 的 asgi:// 内嵌模式直连本进程 ASGI 应用（测试/单进程部署）。
active_app: FastAPI | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global active_app
    active_app = app
    install_access_log_redaction()
    s = get_settings()
    init_engine(s.database_url)
    if s.env != "prod":
        # 开发/测试：自动建表（checkfirst）；生产用 alembic 管理迁移
        async with get_engine().begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    await init_redis(s.redis_url)

    stop = asyncio.Event()
    tasks = [
        asyncio.create_task(pubsub_listener(stop), name="ws-pubsub"),
        asyncio.create_task(run_interpret_worker(stop), name="ai-worker"),
    ]
    if s.env != "test":
        tasks.append(asyncio.create_task(run_report_scheduler(stop), name="weekly-reports"))
    logger.info("SilverWatch backend 已启动（env=%s）", s.env)
    try:
        yield
    finally:
        stop.set()
        for t in tasks:
            try:
                await asyncio.wait_for(t, timeout=3)
            except asyncio.TimeoutError:
                t.cancel()
        await close_redis()
        active_app = None


def create_app() -> FastAPI:
    app = FastAPI(
        title="SilverWatch API",
        version="0.1.0",
        description="银龄守望：端边云协同居家养老跌倒监护 AI 平台 · 云后端",
        lifespan=lifespan,
    )

    s = get_settings()
    origins = [o.strip() for o in s.cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.exception_handler(ApiProblem)
    async def problem_handler(request: Request, exc: ApiProblem):
        return JSONResponse(status_code=exc.status, content=exc.to_dict(),
                            media_type="application/problem+json")

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "type": "about:blank",
                "title": "Unprocessable Entity",
                "status": 422,
                "detail": "; ".join(
                    f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}"
                    for e in exc.errors()[:3]
                ),
                "code": "SCHEMA_VIOLATION",
            },
            media_type="application/problem+json",
        )

    for router in (auth.router, elders.router, reports.router, incidents.router,
                   notifications.router, demo.router, ingest.router, risk.router,
                   copilot.router, ws_ticket.router, ws.router):
        app.include_router(router, prefix="/api/v1")

    @app.get("/healthz", tags=["meta"])
    async def healthz() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
