"""WebSocket 网关（§2.4）：一次性票据鉴权 + 主题订阅强制授权 + Redis Pub/Sub 扇出。

- 连接凭据为 POST /ws/ticket 换发的一次性短时票据（?ticket=），长期 JWT 不落 URL；
- 主题白名单由服务端按角色强制裁剪：family 仅允许 me:notifications 与绑定老人的
  elder:{id} 主题；全局主题（incidents/devices）仅 caregiver/demo 可订；
- 每次订阅重新读取用户最新绑定关系，长连接期间绑定变更即时生效；
- 不做历史消息重放：断线重连后前端先拉 REST 快照再订阅增量（§2.4.3）。
"""
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.schemas.ws import PingMessage, SubscribeMessage
from app.services.ws_broker import manager
from app.services.ws_tickets import consume_ticket

logger = logging.getLogger(__name__)
router = APIRouter(tags=["ws"])

GLOBAL_TOPICS = ("incidents", "devices")


def _resolve_topics(raw_topics: list[str], user) -> set[str]:
    """按角色与最新绑定关系裁剪可订阅主题；me:notifications 映射为用户专属主题。"""
    allowed: set[str] = set()
    role = user.role
    bound = set(user.bound_elder_ids or [])
    for t in raw_topics:
        if t == "me:notifications":
            allowed.add(f"me:notifications:{user.user_id}")
        elif t.startswith("elder:"):
            elder_id = t.split(":", 1)[1]
            if role == "family" and elder_id not in bound:
                continue
            allowed.add(t)
        elif t in GLOBAL_TOPICS:
            if role == "family":
                continue
            allowed.add(t)
    return allowed


@router.websocket("/ws")
async def ws_endpoint(websocket: WebSocket) -> None:
    ticket = websocket.query_params.get("ticket", "")
    user_id = await consume_ticket(ticket)
    if user_id is None:
        await websocket.close(code=4401, reason="ticket invalid")
        return

    # 轻量用户上下文（避免每连接常驻 DB 会话）
    from sqlalchemy import select

    from app.db.base import session_scope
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
                # 每次订阅重新校验最新角色与绑定关系（长连接期间可能变更）
                async with session_scope() as session:
                    current = (await session.execute(
                        select(User).where(User.user_id == user.user_id)
                    )).scalar_one_or_none()
                if current is None:
                    await websocket.close(code=4401, reason="user not found")
                    return
                topics = _resolve_topics(msg.topics, current)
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
