"""认证与个人设置接口。"""
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user
from app.core.errors import AppError, ErrCode, bad_request, conflict, unauthorized
from app.core.rate_limit import enforce_rate
from app.core.resp import ok
from app.core.security import decode_token, hash_password, verify_password
from app.core.timeutil import iso_z, utcnow
from app.db.session import get_db
from app.models import RefreshToken, User, UserSetting
from app.schemas import (
    LoginIn,
    LogoutIn,
    PasswordChangeIn,
    ProfileUpdateIn,
    RefreshIn,
    RegisterIn,
    UserSettingsIn,
)
from app.services import ledger_service
from app.services.serializers import settings_out, user_out

router = APIRouter()


def _get_settings(db: Session, user: User) -> UserSetting:
    s = db.scalar(select(UserSetting).where(UserSetting.user_id == user.id))
    if s is None:
        s = UserSetting(user_id=user.id)
        db.add(s)
        db.commit()
        db.refresh(s)
    return s


def _auth_payload(db: Session, user: User, tokens: dict) -> dict:
    return {"user": user_out(user), "settings": settings_out(_get_settings(db, user)), **tokens}


@router.post("/auth/register")
def register(payload: RegisterIn, request: Request, db: Session = Depends(get_db)):
    enforce_rate(request, "register", settings.LOGIN_RATE_LIMIT, 600)
    user, tokens = ledger_service.register_user(
        db,
        username=payload.username,
        email=payload.email,
        password=payload.password,
        invite_code=payload.invite_code,
    )
    return ok(_auth_payload(db, user, tokens), "注册成功")


@router.post("/auth/login")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    enforce_rate(request, "login", settings.LOGIN_RATE_LIMIT, 300)
    user = ledger_service.authenticate(db, payload.account, payload.password)
    tokens = ledger_service.issue_tokens(db, user)
    db.commit()
    return ok(_auth_payload(db, user, tokens), "登录成功")


@router.post("/auth/refresh")
def refresh(payload: RefreshIn, db: Session = Depends(get_db)):
    tokens = ledger_service.refresh_tokens_flow(db, payload.refresh_token)
    return ok(tokens)


@router.post("/auth/logout")
def logout(
    payload: LogoutIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # 递增 token_version，使该用户所有已签发的访问令牌立即失效
    user.token_version = user.token_version + 1
    ledger_service.revoke_all_refresh_tokens(db, user.id)
    db.commit()
    return ok(None, "已退出登录")


@router.get("/auth/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = _get_settings(db, user)
    return ok({"user": user_out(user), "settings": settings_out(s)})


@router.put("/users/profile")
def update_profile(
    payload: ProfileUpdateIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = payload.model_dump(exclude_unset=True)
    if "username" in data and data["username"] is not None:
        name = data["username"].strip()
        if len(name) < 3 or len(name) > 30:
            raise bad_request("用户名长度需为 3-30 个字符")
        for ch in name:
            if not (ch.isalnum() or ch == "_" or "\u4e00" <= ch <= "\u9fff"):
                raise bad_request("用户名只能包含中文、字母、数字和下划线")
        dup = db.scalar(
            select(User.id).where(func.lower(User.username) == name.lower(), User.id != user.id)
        )
        if dup:
            raise conflict("用户名已被占用", ErrCode.USERNAME_TAKEN)
        user.username = name
    if "email" in data and data["email"] is not None:
        email_norm = data["email"].strip().lower()
        dup = db.scalar(select(User.id).where(User.email == email_norm, User.id != user.id))
        if dup:
            raise conflict("该邮箱已注册", ErrCode.EMAIL_TAKEN)
        user.email = email_norm
    if "avatar_url" in data:
        url = data["avatar_url"]
        if url and not (url.startswith("http://") or url.startswith("https://")):
            raise bad_request("头像地址必须是 http/https 链接")
        user.avatar_url = url or None
    db.commit()
    db.refresh(user)
    return ok(user_out(user), "资料已更新")


@router.put("/users/password")
def change_password(
    payload: PasswordChangeIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.old_password, user.password_hash):
        raise AppError(403, ErrCode.OLD_PASSWORD_WRONG, "原密码不正确")
    if len(payload.new_password) < 8 or len(payload.new_password) > 64:
        raise bad_request("新密码长度需为 8-64 位")
    if payload.new_password.strip() != payload.new_password:
        raise bad_request("密码不能以空白字符开头或结尾")
    if payload.new_password == payload.old_password:
        raise bad_request("新密码不能与原密码相同")
    user.password_hash = hash_password(payload.new_password)
    user.token_version = user.token_version + 1
    ledger_service.revoke_all_refresh_tokens(db, user.id)
    db.commit()
    return ok(None, "密码已修改，请重新登录")


@router.get("/users/settings")
def get_user_settings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return ok(settings_out(_get_settings(db, user)))


@router.put("/users/settings")
def update_user_settings(
    payload: UserSettingsIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    s = _get_settings(db, user)
    data = payload.model_dump(exclude_unset=True)
    if data.get("timezone") is not None:
        try:
            ZoneInfo(data["timezone"])
        except (ZoneInfoNotFoundError, ValueError):
            raise bad_request("时区不合法，例如 Asia/Shanghai")
        s.timezone = data["timezone"]
    if data.get("default_currency") is not None:
        s.default_currency = data["default_currency"]
    if data.get("week_start_day") is not None:
        s.week_start_day = data["week_start_day"]
    db.commit()
    db.refresh(s)
    return ok(settings_out(s), "设置已保存")
