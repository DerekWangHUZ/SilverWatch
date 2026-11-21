"""认证与令牌：JWT（前端用户）+ Device Token（边缘设备），双轨隔离。"""
import hashlib
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import get_settings

_TZ = timezone(timedelta(hours=8))


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("ascii"))
    except ValueError:
        return False


def create_access_token(user_id: str, role: str) -> str:
    s = get_settings()
    now = datetime.now(tz=timezone.utc)
    payload = {
        "sub": user_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=s.jwt_expires_s)).timestamp()),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """解码并校验 JWT；失败抛 jwt 异常。"""
    s = get_settings()
    return jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm])


def device_token_hash(token: str) -> str:
    """Device Token 只存哈希，不落明文。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def ws_ticket_hash(ticket: str) -> str:
    """WS 一次性票据只存哈希，不落明文。"""
    return hashlib.sha256(ticket.encode("utf-8")).hexdigest()
