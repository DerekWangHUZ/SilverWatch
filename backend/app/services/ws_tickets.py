"""WS 连接一次性票据：Bearer JWT 换发短时票据，浏览器 WS 握手不携带长期凭据。

- 签发：secrets.token_urlsafe 高熵随机串，Redis 键为票据哈希，TTL 由 WS_TICKET_TTL_S 控制；
- 消费：GETDEL 原子取出并删除（用后即焚），同票二次连接必败；
- Redis 只存哈希与 user_id，票据明文仅存在于签发响应与握手 URL（60 秒内）。
"""
import secrets

from app.core.config import get_settings
from app.core.redis import get_redis
from app.core.security import ws_ticket_hash

_TICKET_PREFIX = "sw:ws-ticket:"


def _key(ticket: str) -> str:
    return _TICKET_PREFIX + ws_ticket_hash(ticket)


async def issue_ticket(user_id: str) -> str:
    ticket = secrets.token_urlsafe(32)
    ttl = max(1, get_settings().ws_ticket_ttl_s)
    await get_redis().set(_key(ticket), user_id, ex=ttl)
    return ticket


async def consume_ticket(ticket: str) -> str | None:
    """原子消费票据：有效返回 user_id 并立即作废，否则返回 None。"""
    if not ticket:
        return None
    return await get_redis().getdel(_key(ticket))
