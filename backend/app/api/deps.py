"""FastAPI 依赖：数据库会话、JWT 用户、角色控制、Device Token。"""
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import problem_401, problem_403
from app.core.security import decode_access_token
from app.db.base import get_session
from app.models.entities import User


async def db() -> AsyncSession:
    async for session in get_session():
        yield session


DbDep = Annotated[AsyncSession, Depends(db)]


async def current_user(
    authorization: Annotated[str | None, Header()] = None,
    session: AsyncSession = Depends(db),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise problem_401("缺少 Bearer 令牌")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_access_token(token)
    except Exception:  # noqa: BLE001
        raise problem_401("令牌无效或已过期")
    user = (await session.execute(
        select(User).where(User.user_id == payload.get("sub"))
    )).scalar_one_or_none()
    if user is None:
        raise problem_401("用户不存在")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_role(*roles: str):
    async def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise problem_403(f"该操作需要角色: {', '.join(roles)}")
        return user

    return checker


def ensure_elder_access(user: User, elder_id: str) -> None:
    """family 角色只能访问绑定老人；caregiver/demo 全量可读。"""
    if user.role == "family" and elder_id not in (user.bound_elder_ids or []):
        raise problem_403("无权访问该老人数据")
