"""跨家庭数据隔离测试：设备 REST 归属校验 + WS 主题强制授权（服务端扇出行为）。"""
import asyncio
import json

import httpx

from tests.conftest import device_headers, logged_in

TOKEN = "dev-token-bs-a1b2c3"  # 绑定 eld_demo_02 的设备
HDRS = device_headers(TOKEN)


def _confirmed_item() -> dict:
    from pathlib import Path

    fixtures = Path(__file__).resolve().parent.parent.parent / "docs" / "contracts" / "fixtures"
    return json.loads((fixtures / "event_fall_confirmed.json").read_text(encoding="utf-8"))


# ---------- REST：设备接口归属校验 ----------

async def test_family_device_list_is_bound_filtered(client):
    # family_demo 只绑定 eld_demo_01（设备 bs-replay01）；bs-a1b2c3 属于 eld_demo_02
    async with logged_in(client, "family_demo") as headers:
        resp = await client.get("/api/v1/devices", headers=headers)
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert [d["device_id"] for d in items] == ["bs-replay01"]

        resp = await client.get("/api/v1/devices/bs-a1b2c3", headers=headers)
        assert resp.status_code == 403

        resp = await client.get("/api/v1/devices/bs-replay01", headers=headers)
        assert resp.status_code == 200
        assert resp.json()["elder_id"] == "eld_demo_01"


async def test_family_with_no_binding_sees_no_devices(client):
    from sqlalchemy import select

    from app.db.base import session_scope
    from app.models.entities import User

    async with session_scope() as session:
        user = (await session.execute(
            select(User).where(User.username == "family_demo2")
        )).scalar_one()
        user.bound_elder_ids = []
        await session.commit()

    async with logged_in(client, "family_demo2") as headers:
        resp = await client.get("/api/v1/devices", headers=headers)
        assert resp.json()["items"] == []


async def test_caregiver_device_access_unchanged(client):
    async with logged_in(client, "caregiver_demo") as headers:
        resp = await client.get("/api/v1/devices", headers=headers)
        assert resp.status_code == 200
        devices = {d["device_id"] for d in resp.json()["items"]}
        assert devices == {"bs-replay01", "bs-a1b2c3"}


# ---------- WS：family 全局主题剔除与行级隔离（真实扇出） ----------

async def _live_server():
    from tests.test_ws import _start_seeded_server

    return await _start_seeded_server()


async def _ticket(base_url: httpx.URL, username: str) -> str:
    async with httpx.AsyncClient(base_url=base_url) as c:
        r = await c.post("/api/v1/auth/login",
                         json={"username": username, "password": "demo1234"})
        assert r.status_code == 200, r.text
        r = await c.post("/api/v1/ws/ticket",
                         headers={"Authorization": f"Bearer {r.json()['access_token']}"})
        assert r.status_code == 200, r.text
        return r.json()["ticket"]


async def test_family_cannot_subscribe_global_topics_and_receives_no_pushes():
    import websockets

    srv = await _live_server()
    try:
        family_ticket = await _ticket(srv.base_url, "family_demo")

        async with websockets.connect(f"{srv.ws_url}/api/v1/ws?ticket={family_ticket}") as ws:
            await ws.send(json.dumps({"op": "subscribe", "topics": ["incidents", "devices"]}))
            ack = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert ack["type"] == "ws.subscribed"
            assert ack["data"]["topics"] == []  # 全局主题对 family 一律剔除

            # eld_demo_02 的跌倒建单：family（未订阅任何主题）不得收到任何推送
            async with httpx.AsyncClient(base_url=srv.base_url) as c:
                r = await c.post("/api/v1/ingest/events",
                                 json={"items": [_confirmed_item()]}, headers=HDRS)
                assert r.status_code == 200

            await ws.send(json.dumps({"op": "ping"}))
            pong = json.loads(await asyncio.wait_for(ws.recv(), 10))
            assert pong["type"] == "ws.pong"  # 队列里只有 ping 的回包，无任何业务推送
    finally:
        srv.stop()


async def test_caregiver_still_receives_incident_on_global_topic():
    import websockets

    srv = await _live_server()
    try:
        ticket = await _ticket(srv.base_url, "caregiver_demo")

        async with websockets.connect(f"{srv.ws_url}/api/v1/ws?ticket={ticket}") as ws:
            await ws.send(json.dumps({"op": "subscribe", "topics": ["incidents"]}))
            ack = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert ack["data"]["topics"] == ["incidents"]

            async with httpx.AsyncClient(base_url=srv.base_url) as c:
                r = await c.post("/api/v1/ingest/events",
                                 json={"items": [_confirmed_item()]}, headers=HDRS)
                assert r.status_code == 200

            while True:
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
                if msg["type"] == "incident.created":
                    assert msg["topic"] == "incidents"
                    assert msg["data"]["elder_id"] == "eld_demo_02"
                    break
    finally:
        srv.stop()


async def test_family_subscription_revalidates_binding_change():
    import websockets

    from sqlalchemy import select

    from app.db.base import session_scope
    from app.models.entities import User

    srv = await _live_server()
    try:
        ticket = await _ticket(srv.base_url, "family_demo")

        async with websockets.connect(f"{srv.ws_url}/api/v1/ws?ticket={ticket}") as ws:
            await ws.send(json.dumps({"op": "subscribe", "topics": ["elder:eld_demo_01"]}))
            ack = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert ack["data"]["topics"] == ["elder:eld_demo_01"]

            # 长连接期间解绑：下次 subscribe 必须即时生效
            async with session_scope() as session:
                user = (await session.execute(
                    select(User).where(User.username == "family_demo")
                )).scalar_one()
                user.bound_elder_ids = []
                await session.commit()

            await ws.send(json.dumps({"op": "subscribe", "topics": ["elder:eld_demo_01"]}))
            ack = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert ack["data"]["topics"] == []
    finally:
        srv.stop()


# ---------- WS 票据：签发 / 一次性 / 伪造 ----------

async def test_ws_ticket_requires_auth(client):
    resp = await client.post("/api/v1/ws/ticket")
    assert resp.status_code == 401

    resp = await client.post("/api/v1/ws/ticket", headers={"Authorization": "Bearer invalid"})
    assert resp.status_code == 401


async def test_ws_ticket_flow_one_shot_and_forgery(client):
    import websockets

    srv = await _live_server()
    try:
        async with httpx.AsyncClient(base_url=srv.base_url) as c:
            r = await c.post("/api/v1/auth/login",
                             json={"username": "caregiver_demo", "password": "demo1234"})
            token = r.json()["access_token"]
            r = await c.post("/api/v1/ws/ticket",
                             headers={"Authorization": f"Bearer {token}"})
            assert r.status_code == 200
            body = r.json()
            assert body["ticket"] and body["expires_in"] >= 1
            ticket = body["ticket"]

        async with websockets.connect(f"{srv.ws_url}/api/v1/ws?ticket={ticket}") as ws:
            await ws.send(json.dumps({"op": "ping"}))
            pong = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert pong["type"] == "ws.pong"

        # 同票二次连接：用后即焚，握手被拒
        await _assert_ws_handshake_rejected(f"{srv.ws_url}/api/v1/ws?ticket={ticket}")

        # 伪造票据：握手被拒
        await _assert_ws_handshake_rejected(f"{srv.ws_url}/api/v1/ws?ticket=forged-ticket-value")
    finally:
        srv.stop()


async def _assert_ws_handshake_rejected(url: str) -> None:
    """票据无效时握手不得成功：uvicorn 对 accept 前的 close 以 HTTP 403 拒绝升级，
    已 accept 场景则收到 close 4401。"""
    import websockets

    try:
        async with websockets.connect(url) as ws:
            await asyncio.wait_for(ws.recv(), 5)
        raise AssertionError("预期握手被拒绝，但连接成功")
    except websockets.exceptions.InvalidStatus as e:
        assert e.response.status_code in (401, 403), \
            f"预期升级被拒绝，实际 HTTP {e.response.status_code}"
    except websockets.exceptions.ConnectionClosed as e:
        assert e.rcvd and e.rcvd.code == 4401, f"预期 close 4401，实际 {e.rcvd}"
    except TimeoutError:
        raise AssertionError("预期握手被拒绝，但连接未被关闭")
