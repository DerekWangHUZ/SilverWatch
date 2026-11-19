"""WebSocket 实时推送：Redis Pub/Sub（sw:push）→ 进程内按主题扇出。

网关保持轻量无状态：不做历史消息重放；断线重连由前端先拉 REST 快照再订阅增量（§2.4.3）。
"""
import asyncio
import json
import logging

from fastapi import WebSocket

from app.core.redis import get_redis
from app.core.timeutil import now_iso

logger = logging.getLogger(__name__)

PUBSUB_CHANNEL = "sw:push"


class ConnectionManager:
    def __init__(self) -> None:
        # websocket -> 已订阅主题集合
        self._conns: dict[int, tuple[WebSocket, set[str]]] = {}

    def connect(self, ws: WebSocket, topics: set[str]) -> None:
        self._conns[id(ws)] = (ws, topics)

    def disconnect(self, ws: WebSocket) -> None:
        self._conns.pop(id(ws), None)

    def set_topics(self, ws: WebSocket, topics: set[str]) -> None:
        entry = self._conns.get(id(ws))
        if entry:
            self._conns[id(ws)] = (entry[0], topics)

    async def broadcast(self, message: dict) -> None:
        topic = message.get("topic")
        dead: list[int] = []
        for key, (ws, topics) in list(self._conns.items()):
            if topic not in topics:
                continue
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(key)
        for key in dead:
            self._conns.pop(key, None)


manager = ConnectionManager()


async def publish(topics: list[str], msg_type: str, data: dict) -> None:
    """业务侧统一入口：向若干主题发布一条推送。"""
    r = get_redis()
    for topic in topics:
        envelope = {"type": msg_type, "topic": topic, "ts": now_iso(), "data": data}
        await r.publish(PUBSUB_CHANNEL, json.dumps(envelope, ensure_ascii=False))


async def pubsub_listener(stop: asyncio.Event) -> None:
    """后台任务：订阅 sw:push 并扇出到本进程 WS 连接。"""
    r = get_redis()
    pubsub = r.pubsub()
    await pubsub.subscribe(PUBSUB_CHANNEL)
    try:
        while not stop.is_set():
            msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            if msg and msg.get("type") == "message":
                try:
                    data = json.loads(msg["data"])
                    await manager.broadcast(data)
                except Exception:  # noqa: BLE001
                    logger.exception("扇出 WS 消息失败")
    finally:
        try:
            await pubsub.aclose()
        except Exception:  # noqa: BLE001
            pass
