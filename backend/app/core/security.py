"""密码哈希（Argon2id）与 JWT 令牌。"""
import hashlib
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.core.config import settings
from app.core.errors import AppError, ErrCode

_hasher = PasswordHasher()  # 默认 Argon2id


def hash_password(raw: str) -> str:
    return _hasher.hash(raw)


def verify_password(raw: str, hashed: str) -> bool:
    try:
        return _hasher.verify(hashed, raw)
    except (VerifyMismatchError, InvalidHashError):
        return False


def _encode(sub: int, token_type: str, ver: int, expires_delta: timedelta) -> tuple[str, str, datetime]:
    now = datetime.now(timezone.utc)
    exp = now + expires_delta
    jti = uuid.uuid4().hex
    payload = {
        "sub": str(sub),
        "type": token_type,
        "ver": ver,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return token, jti, exp.replace(tzinfo=None)


def create_access_token(user_id: int, token_version: int) -> str:
    token, _, _ = _encode(user_id, "access", token_version, timedelta(minutes=settings.ACCESS_TOKEN_MINUTES))
    return token


def create_refresh_token(user_id: int, token_version: int) -> tuple[str, str, datetime]:
    return _encode(user_id, "refresh", token_version, timedelta(days=settings.REFRESH_TOKEN_DAYS))


def decode_token(token: str, expected_type: str) -> dict:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise AppError(401, ErrCode.TOKEN_EXPIRED, "登录已过期，请重新登录")
    except jwt.PyJWTError:
        raise AppError(401, ErrCode.TOKEN_INVALID, "无效的登录凭证")
    if payload.get("type") != expected_type:
        raise AppError(401, ErrCode.TOKEN_INVALID, "无效的登录凭证")
    return payload


def hash_jti(jti: str) -> str:
    return hashlib.sha256(f"{jti}:{settings.JWT_SECRET}".encode()).hexdigest()
