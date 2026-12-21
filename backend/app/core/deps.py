"""接口依赖：当前登录用户、平台管理员。"""
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrCode, forbidden, unauthorized
from app.core.security import decode_token
from app.db.session import get_db
from app.models import User

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise unauthorized()
    payload = decode_token(credentials.credentials, "access")
    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        raise unauthorized("无效的登录凭证", ErrCode.TOKEN_INVALID)
    user = db.get(User, user_id)
    if user is None:
        raise unauthorized("用户不存在或登录已失效")
    if user.status != "active":
        raise AppError(403, ErrCode.USER_DISABLED, "账号已被禁用，请联系平台管理员")
    if payload.get("ver") != user.token_version:
        raise unauthorized("登录已失效，请重新登录")
    return user


def require_platform_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_platform_admin:
        raise forbidden("仅平台管理员可以执行此操作")
    return user
