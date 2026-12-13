"""pytest 公共夹具。

- 临时文件 SQLite（WAL 模式）+ fakeredis：零外部依赖，且 Worker 与请求
  读写并发安全（内存 SQLite 的 StaticPool 单连接会引发事务交错）；
- 每个测试全新 app 实例 + 全新数据库文件（lifespan 完整启动）；
- 种子数据与 scripts/init_db.py 一致。
"""
import asyncio
import os
import tempfile
import uuid

_TMP_DIR = tempfile.mkdtemp(prefix="sw_test_")
os.environ["ENV"] = "test"
os.environ["REDIS_URL"] = "fakeredis://"
os.environ["JWT_SECRET"] = "test-secret"
os.environ["LLM_API_KEY"] = ""
os.environ["LLM_BASE_URL"] = ""
os.environ["LLM_MODEL"] = ""
os.environ["PUBLIC_BASE_URL"] = "asgi://"
os.environ["DEMO_DEVICE_TOKEN"] = "dev-token-bs-replay01"

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.security import device_token_hash, hash_password
from app.db.base import session_scope
from app.main import create_app
from app.models.entities import Device, Elder, User

SEED_PASSWORD = "demo1234"
DEVICE_TOKENS = {
    "bs-replay01": "dev-token-bs-replay01",
    "bs-a1b2c3": "dev-token-bs-a1b2c3",
}


async def seed_data() -> None:
    async with session_scope() as session:
        # 老人档案（先提交：devices.elder_id 外键依赖）
        session.add(Elder(
            elder_id="eld_demo_01",
            display_name="张奶奶（演示档案）",
            age=78,
            living_mode="居家独居",
            health_profile={
                "chronic_conditions": ["骨质疏松", "高血压"],
                "mobility_aid": "单手拐杖",
                "fall_history_90d": 1,
                "home_hazards": ["夜间走廊无感应灯", "卫生间无扶手"],
                "care_notes": "服用降压药，晨起及夜间起夜易头晕",
                "emergency_contact_hint": "子女同城约 20 分钟可达",
            },
        ))
        session.add(Elder(
            elder_id="eld_demo_02",
            display_name="李爷爷（演示档案）",
            age=75,
            living_mode="居家独居",
            health_profile={
                "chronic_conditions": ["体位性低血压", "轻度步态迟缓"],
                "mobility_aid": "无",
                "fall_history_90d": 0,
                "home_hazards": ["卧室门槛偏高", "浴室地面易湿滑"],
                "care_notes": "起身过快易眼前发黑",
                "emergency_contact_hint": "社区网格员 10 分钟内可上门",
            },
        ))
        await session.flush()

        for device_id, token in DEVICE_TOKENS.items():
            elder = "eld_demo_01" if device_id == "bs-replay01" else "eld_demo_02"
            session.add(Device(device_id=device_id, elder_id=elder,
                               token_hash=device_token_hash(token), fw_version="sw-bs-1.0.0"))
        for user_id, username, role, display, bound in [
            ("usr_caregiver_demo", "caregiver_demo", "caregiver", "值班照护员-李", []),
            ("usr_family_demo", "family_demo", "family", "家属-王", ["eld_demo_01"]),
            ("usr_family_demo2", "family_demo2", "family", "家属-赵", ["eld_demo_02"]),
            ("usr_demo", "demo", "demo", "评委演示", []),
        ]:
            session.add(User(user_id=user_id, username=username,
                             password_hash=hash_password(SEED_PASSWORD),
                             role=role, display_name=display, bound_elder_ids=bound))
        await session.commit()


def fresh_db_env() -> str:
    """为自建 app 的测试（如 WS）设置独立临时数据库并刷新配置缓存。"""
    db_path = os.path.join(_TMP_DIR, f"sw_{uuid.uuid4().hex}.db")
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path}"
    from app.core.config import get_settings
    get_settings.cache_clear()
    return db_path


@pytest.fixture
async def client():
    # 每个测试独立的临时文件 SQLite（WAL），并刷新 settings 缓存
    db_path = os.path.join(_TMP_DIR, f"sw_{uuid.uuid4().hex}.db")
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path}"
    from app.core.config import get_settings
    get_settings.cache_clear()

    app = create_app()
    async with LifespanManager(app):
        await seed_data()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
    try:
        os.remove(db_path)
    except OSError:
        pass


async def login(client: AsyncClient, username: str) -> str:
    resp = await client.post("/api/v1/auth/login", json={
        "username": username, "password": SEED_PASSWORD,
    })
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


class AuthCtx:
    """测试辅助：按用户名登录并携带 Bearer 头。"""

    def __init__(self, client: AsyncClient, username: str):
        self.client = client
        self.username = username
        self.headers: dict = {}

    async def __aenter__(self):
        self.headers = {"Authorization": f"Bearer {await login(self.client, self.username)}"}
        return self.headers

    async def __aexit__(self, *exc):
        return False


def logged_in(client: AsyncClient, username: str) -> AuthCtx:
    return AuthCtx(client, username)


def device_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def wait_for(fn, timeout: float = 5.0, interval: float = 0.1):
    """轮询直到 fn() 返回真值或超时。"""
    import inspect

    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        result = await fn() if inspect.iscoroutinefunction(fn) else fn()
        if result:
            return result
        await asyncio.sleep(interval)
    raise TimeoutError("等待条件超时")
