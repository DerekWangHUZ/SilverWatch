"""认证与会话（§2.3.1）。"""
from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentUser, DbDep
from app.core.errors import problem_401
from app.core.security import create_access_token, verify_password
from app.core.config import get_settings
from app.models.entities import User
from app.schemas.api import LoginRequest, TokenResponse, UserOut

router = APIRouter(tags=["auth"])


@router.post("/auth/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: DbDep) -> TokenResponse:
    user = (await db.execute(
        select(User).where(User.username == body.username)
    )).scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        raise problem_401("用户名或密码错误")
    token = create_access_token(user.user_id, user.role)
    return TokenResponse(
        access_token=token,
        expires_in=get_settings().jwt_expires_s,
        user=UserOut(
            user_id=user.user_id,
            role=user.role,
            display_name=user.display_name,
            bound_elder_ids=user.bound_elder_ids or [],
        ),
    )


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut(
        user_id=user.user_id,
        role=user.role,
        display_name=user.display_name,
        bound_elder_ids=user.bound_elder_ids or [],
    )
