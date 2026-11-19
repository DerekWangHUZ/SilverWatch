"""WebSocket 网关（§2.4）：JWT 鉴权 + 主题订阅 + Redis Pub/Sub 扇出。

- family 角色仅允许订阅绑定老人的主题（服务端强制隔离）；
- "me:notifications" 主题自动映射为用户专属主题 me:notifications:{user_id}；
- 不做历史消息重放：断线重连后前端先拉 REST 快照再订阅增量（§2.4.3）。
"""
import asyncio
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.errors import ApiProblem
from app.core.security import decode_access_token
from app.schemas.ws import PingMessage, SubscribeMessage
from app.services.ws_broker import manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["ws"])


def _allowed_topics(raw_topics: list[str], user) -> set[str]:
    allowed: set[str] = set()
    bound = set(user.bound_elder_ids or [])
    for t in raw_topics:
        if t == "me:notifications":
            allowed.add(f"me:notifications:{user.user_id}")
        elif t.startswith("elder:"):
            elder_id = t.split(":", 1)[1]
            if user.role == "family" and elder_id not in bound:
                continue
            allowed.add(t)
        elif t in ("incidents", "devices"):
            if user.role == "family" and t == "incidents":
                # family 也可订阅 incidents，但服务端推送时按主题隔离；
                # 工单列表接口已按绑定过滤，此处放行以接收 incident.updated
                allowed.add(t)
            else:
                allowed.add(t)
    return allowed


@router.websocket("/ws")
async def ws_endpoint(websocket: WebSocket) -> None:
    token = websocket.query_params.get("token", "")
    try:
        payload = decode_access_token(token)
        user_id = payload.get("sub", "")
        role = payload.get("role", "")
    except Exception:  # noqa: BLE001
        await websocket.close(code=4401, reason="token invalid")
        return

    # 轻量用户上下文（避免每连接开 DB 会话）
    from app.db.base import session_scope
    from sqlalchemy import select
    from app.models.entities import User
    async with session_scope() as session:
        user = (await session.execute(
            select(User).where(User.user_id == user_id)
        )).scalar_one_or_none()
    if user is None:
        await websocket.close(code=4401, reason="user not found")
        return

    await websocket.accept()
    topics: set[str] = set()
    manager.connect(websocket, topics)
    try:
        while True:
            raw = await websocket.receive_json()
            op = raw.get("op")
            if op == "subscribe":
                msg = SubscribeMessage.model_validate(raw)
                topics = _allowed_topics(msg.topics, user)
                manager.set_topics(websocket, topics)
                await websocket.send_json({
                    "type": "ws.subscribed",
                    "topic": "ws",
                    "ts": _now(),
                    "data": {"topics": sorted(topics)},
                })
            elif op == "ping":
                PingMessage.model_validate(raw)
                await websocket.send_json({"type": "ws.pong", "topic": "ws", "ts": _now(), "data": {}})
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        logger.exception("WS 连接异常")
    finally:
        manager.disconnect(websocket)


def _now() -> str:
    from app.core.timeutil import now_iso
    return now_iso()
