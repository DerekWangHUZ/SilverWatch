"""WebSocket 推送集成测试：真实 uvicorn 服务器 + websockets 客户端。

比 TestClient portal 方案更可靠，同时覆盖真实部署路径（TCP + WS 协议）。
"""
import asyncio
import json
import socket
import threading
import time
from pathlib import Path

import httpx
import uvicorn
import websockets

from app.main import create_app
from tests.conftest import SEED_PASSWORD, fresh_db_env, seed_data

FIXTURES = Path(__file__).resolve().parent.parent.parent / "docs" / "contracts" / "fixtures"
HDRS = {"Authorization": "Bearer dev-token-bs-a1b2c3"}


def _confirmed_item() -> dict:
    return json.loads((FIXTURES / "event_fall_confirmed.json").read_text(encoding="utf-8"))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class LiveServer:
    def __init__(self):
        self.port = _free_port()
        self.config = uvicorn.Config(create_app(), host="127.0.0.1",
                                     port=self.port, log_level="warning")
        self.server = uvicorn.Server(self.config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def ws_url(self) -> str:
        return f"ws://127.0.0.1:{self.port}"

    def start(self):
        self.thread.start()
        deadline = time.time() + 15
        while not self.server.started and time.time() < deadline:
            time.sleep(0.05)
        assert self.server.started, "uvicorn 启动超时"

    def stop(self):
        self.server.should_exit = True
        self.thread.join(timeout=10)


async def _start_seeded_server():
    fresh_db_env()
    # 先在测试循环内建表 + 种子（文件 DB 跨引擎持久，服务器 lifespan 复用同一文件）
    from app.core.config import get_settings
    from app.db.base import get_engine, init_engine
    from app.models.entities import Base

    init_engine(get_settings().database_url)
    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await seed_data()
    await get_engine().dispose()

    srv = LiveServer()
    srv.start()
    return srv


async def _login_and_ticket(base_url: str, username: str) -> str:
    """登录并换发 WS 一次性票据。"""
    async with httpx.AsyncClient(base_url=base_url) as c:
        r = await c.post("/api/v1/auth/login",
                         json={"username": username, "password": SEED_PASSWORD})
        assert r.status_code == 200, r.text
        r = await c.post("/api/v1/ws/ticket",
                         headers={"Authorization": f"Bearer {r.json()['access_token']}"})
        assert r.status_code == 200, r.text
        return r.json()["ticket"]


async def test_ws_subscribe_and_incident_created_push():
    srv = await _start_seeded_server()
    try:
        ticket = await _login_and_ticket(srv.base_url, "caregiver_demo")
        async with websockets.connect(f"{srv.ws_url}/api/v1/ws?ticket={ticket}") as ws:
            await ws.send(json.dumps({"op": "subscribe",
                                      "topics": ["incidents", "elder:eld_demo_02"]}))
            ack = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert ack["type"] == "ws.subscribed"
            assert set(ack["data"]["topics"]) == {"incidents", "elder:eld_demo_02"}

            async with httpx.AsyncClient(base_url=srv.base_url) as c:
                r = await c.post("/api/v1/ingest/events",
                                 json={"items": [_confirmed_item()]}, headers=HDRS)
                assert r.status_code == 200

            got_incident = False
            while True:
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
                if msg["type"] == "incident.created":
                    got_incident = True
                    assert msg["topic"] in ("incidents", "elder:eld_demo_02")
                    assert msg["data"]["care_status"] == "open"
                    assert msg["data"]["edge_status"] == "alarming"
                    break
            assert got_incident
    finally:
        srv.stop()


async def test_ws_family_topic_isolation():
    srv = await _start_seeded_server()
    try:
        ticket = await _login_and_ticket(srv.base_url, "family_demo")
        async with websockets.connect(f"{srv.ws_url}/api/v1/ws?ticket={ticket}") as ws:
            await ws.send(json.dumps({"op": "subscribe",
                                      "topics": ["elder:eld_demo_02", "me:notifications"]}))
            ack = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert "elder:eld_demo_02" not in ack["data"]["topics"]
            assert any(t.startswith("me:notifications:") for t in ack["data"]["topics"])

            # eld_demo_02 的跌倒不应推送给该家属（未订阅该主题）
            async with httpx.AsyncClient(base_url=srv.base_url) as c:
                r = await c.post("/api/v1/ingest/events",
                                 json={"items": [_confirmed_item()]}, headers=HDRS)
                assert r.status_code == 200

            await ws.send(json.dumps({"op": "ping"}))
            pong = json.loads(await asyncio.wait_for(ws.recv(), 10))
            assert pong["type"] == "ws.pong"
    finally:
        srv.stop()
