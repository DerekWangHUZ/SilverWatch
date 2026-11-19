"""Redis 客户端封装。

- 生产：REDIS_URL 指向任意真实 Redis（托管/自建均可）。
- 开发/测试：REDIS_URL=fakeredis:// 时使用进程内 FakeRedis，零外部依赖。
- 三项职责由调用方使用：online:{device_id} TTL 键、sw:events 队列、sw:push Pub/Sub。
"""
from redis import asyncio as aioredis

_client: aioredis.Redis | None = None


async def init_redis(url: str) -> aioredis.Redis:
    global _client
    if url.startswith("fakeredis"):
        from fakeredis import aioredis as fake_aioredis
        from fakeredis import FakeServer

        server = FakeServer()
        _client = fake_aioredis.FakeRedis(server=server, decode_responses=True)
    else:
        _client = aioredis.from_url(url, decode_responses=True)
    return _client


def get_redis() -> aioredis.Redis:
    if _client is None:
        raise RuntimeError("Redis 未初始化：请先在应用 lifespan 中调用 init_redis()")
    return _client


def set_redis(client: aioredis.Redis) -> None:
    """测试注入用。"""
    global _client
    _client = client


async def close_redis() -> None:
    global _client
    if _client is not None:
        try:
            await _client.aclose()
        except Exception:
            pass
        _client = None
