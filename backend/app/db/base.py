"""异步 SQLAlchemy 引擎与会话。

连接串即抽象：
- sqlite+aiosqlite://...（本地开发/测试）
- mysql+aiomysql://...（生产 MySQL，任何托管/自建实例）
"""
from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    """全部 ORM 模型的声明基类。"""
    pass


_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def _normalize(url: str) -> str:
    if url.startswith("mysql://"):
        url = "mysql+aiomysql://" + url[len("mysql://"):]
    if url.startswith("sqlite://") and not url.startswith("sqlite+aiosqlite://"):
        url = "sqlite+aiosqlite://" + url[len("sqlite://"):]
    return url


def init_engine(url: str) -> AsyncEngine:
    global _engine, _sessionmaker
    url = _normalize(url)
    kwargs: dict = {"pool_pre_ping": True}
    is_memory_sqlite = url.startswith("sqlite+aiosqlite://") and ("//:memory:" in url or url.endswith("://"))
    if is_memory_sqlite:
        # 内存 SQLite：同进程共享连接，保证建表可见（仅限单会话串行场景）
        kwargs = {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}
    _engine = create_async_engine(url, **kwargs)
    if url.startswith("sqlite+aiosqlite://") and not is_memory_sqlite:
        # 文件 SQLite：WAL 模式 + busy_timeout，允许读写并发（Worker 与请求互不阻塞）
        from sqlalchemy import event

        @event.listens_for(_engine.sync_engine, "connect")
        def _sqlite_pragma(dbapi_conn, _):  # noqa: ANN001
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_engine() -> AsyncEngine:
    if _engine is None:
        raise RuntimeError("数据库引擎未初始化")
    return _engine


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    if _sessionmaker is None:
        raise RuntimeError("数据库引擎未初始化")
    async with _sessionmaker() as session:
        yield session


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖用。"""
    if _sessionmaker is None:
        raise RuntimeError("数据库引擎未初始化")
    async with _sessionmaker() as session:
        yield session
