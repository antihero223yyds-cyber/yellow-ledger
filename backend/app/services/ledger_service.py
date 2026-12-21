"""账本、成员、邀请相关的核心业务逻辑。"""
import secrets
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, ErrCode, conflict, forbidden, not_found, unauthorized
from app.core.security import hash_jti, hash_password, verify_password
from app.core.timeutil import iso_z, utcnow
from app.models import Invitation, Ledger, LedgerMember, RefreshToken, User, UserSetting
from app.services.category_data import seed_categories
from app.services.notification_service import add_notification

INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_invite_code(db: Session, prefix: str = "YL") -> str:
    for _ in range(20):
        code = prefix + "".join(secrets.choice(INVITE_ALPHABET) for _ in range(8))
        if not db.scalar(select(Invitation.id).where(Invitation.code == code)):
            return code
    raise AppError(500, ErrCode.INTERNAL, "邀请码生成失败，请重试")


def create_ledger(
    db: Session,
    owner: User,
    *,
    name: str,
    ledger_type: str,
    base_currency: str | None = None,
    timezone_name: str | None = None,
    week_start_day: int | None = None,
    description: str | None = None,
) -> Ledger:
    setting = db.scalar(select(UserSetting).where(UserSetting.user_id == owner.id))
    ledger = Ledger(
        name=name.strip(),
        type=ledger_type,
        owner_id=owner.id,
        base_currency=base_currency or (setting.default_currency if setting else "CNY"),
        timezone=timezone_name or (setting.timezone if setting else "Asia/Shanghai"),
        week_start_day=week_start_day if week_start_day is not None else (setting.week_start_day if setting else 1),
        description=description,
    )
    db.add(ledger)
    db.flush()
    db.add(
        LedgerMember(
            ledger_id=ledger.id,
            user_id=owner.id,
            role="owner",
            can_edit_others=True,
            can_manage_members=True,
        )
    )
    db.flush()
    seed_categories(db, ledger)
    return ledger


def create_personal_ledger_for_user(db: Session, user: User, setting: UserSetting) -> Ledger:
    return create_ledger(
        db,
        user,
        name="我的个人账本",
        ledger_type="personal",
        base_currency=setting.default_currency,
        timezone_name=setting.timezone,
        week_start_day=setting.week_start_day,
    )


def issue_tokens(db: Session, user: User) -> dict:
    from app.core.security import create_access_token, create_refresh_token

    access = create_access_token(user.id, user.token_version)
    refresh, jti, exp = create_refresh_token(user.id, user.token_version)
    db.add(RefreshToken(user_id=user.id, jti_hash=hash_jti(jti), expires_at=exp))
    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_MINUTES * 60,
    }


def _validate_and_consume_invite(db: Session, code: str, expected_type: str) -> Invitation:
    inv = db.scalar(
        select(Invitation).where(Invitation.code == code.strip().upper()).with_for_update()
    )
    if inv is None or inv.type != expected_type:
        raise AppError(400, ErrCode.INVITE_INVALID, "邀请码无效")
    if inv.status == "revoked":
        raise AppError(400, ErrCode.INVITE_INVALID, "邀请码已被撤销")
    now = utcnow()
    if inv.status == "exhausted" or inv.used_count >= inv.max_uses:
        inv.status = "exhausted"
        raise AppError(400, ErrCode.INVITE_EXHAUSTED, "邀请码使用次数已用完")
    if inv.expires_at is not None and inv.expires_at < now:
        raise AppError(400, ErrCode.INVITE_EXPIRED, "邀请码已过期")
    inv.used_count += 1
    if inv.used_count >= inv.max_uses:
        inv.status = "exhausted"
    return inv


def register_user(db: Session, *, username: str, email: str, password: str, invite_code: str | None) -> tuple[User, dict]:
    email_norm = email.strip().lower()
    if not settings.ALLOW_REGISTRATION_WITHOUT_INVITE and not invite_code:
        raise AppError(400, ErrCode.INVITE_REQUIRED, "注册需要平台邀请码")
    if db.scalar(select(User.id).where(func.lower(User.username) == username.lower())):
        raise conflict("用户名已被占用", ErrCode.USERNAME_TAKEN)
    if db.scalar(select(User.id).where(User.email == email_norm)):
        raise conflict("该邮箱已注册", ErrCode.EMAIL_TAKEN)
    try:
        if invite_code:
            _validate_and_consume_invite(db, invite_code, "platform")
        # 不提供邀请码时仅用于初始化首个平台管理员（由 CLI 调用）
        user = User(username=username.strip(), email=email_norm, password_hash=hash_password(password))
        db.add(user)
        db.flush()
        setting = UserSetting(user_id=user.id)
        db.add(setting)
        db.flush()
        create_personal_ledger_for_user(db, user, setting)
        db.commit()
    except AppError:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise conflict("用户名或邮箱已被占用")
    db.refresh(user)
    tokens = issue_tokens(db, user)
    db.commit()
    return user, tokens


def authenticate(db: Session, account: str, password: str) -> User:
    acc = account.strip()
    user = db.scalar(
        select(User).where((func.lower(User.username) == acc.lower()) | (User.email == acc.lower()))
    )
    if user is None or not verify_password(password, user.password_hash):
        raise unauthorized("账号或密码错误", ErrCode.INVALID_CREDENTIALS)
    if user.status != "active":
        raise AppError(403, ErrCode.USER_DISABLED, "账号已被禁用，请联系平台管理员")
    return user


def revoke_all_refresh_tokens(db: Session, user_id: int) -> None:
    now = utcnow()
    tokens = db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
    ).all()
    for t in tokens:
        t.revoked_at = now


def refresh_tokens_flow(db: Session, refresh_token: str) -> dict:
    from app.core.security import decode_token, hash_jti

    payload = decode_token(refresh_token, "refresh")
    jti_hash = hash_jti(payload["jti"])
    stored = db.scalar(select(RefreshToken).where(RefreshToken.jti_hash == jti_hash).with_for_update())
    now = utcnow()
    if stored is None or stored.revoked_at is not None or stored.expires_at < now:
        raise unauthorized("登录已失效，请重新登录", ErrCode.TOKEN_INVALID)
    user = db.get(User, stored.user_id)
    if user is None or payload.get("ver") != user.token_version:
        raise unauthorized("登录已失效，请重新登录", ErrCode.TOKEN_INVALID)
    if user.status != "active":
        raise AppError(403, ErrCode.USER_DISABLED, "账号已被禁用，请联系平台管理员")
    stored.revoked_at = now  # 旋转刷新令牌
    tokens = issue_tokens(db, user)
    db.commit()
    return tokens


def accept_ledger_invitation(db: Session, user: User, code: str) -> Ledger:
    inv = db.scalar(
        select(Invitation).where(Invitation.code == code.strip().upper()).with_for_update()
    )
    if inv is None or inv.type != "ledger" or inv.ledger_id is None:
        raise AppError(400, ErrCode.INVITE_INVALID, "邀请码无效")
    ledger = db.get(Ledger, inv.ledger_id)
    if ledger is None or ledger.deleted_at is not None:
        raise AppError(410, ErrCode.LEDGER_DELETED, "目标账本已不存在或已删除")
    existing = db.scalar(
        select(LedgerMember).where(LedgerMember.ledger_id == ledger.id, LedgerMember.user_id == user.id)
    )
    if existing is not None:
        raise conflict("你已经是该账本的成员", ErrCode.ALREADY_MEMBER)
    try:
        _validate_and_consume_invite(db, inv.code, "ledger")
        member = LedgerMember(ledger_id=ledger.id, user_id=user.id, role=inv.role or "member")
        db.add(member)
        db.flush()
        add_notification(
            db,
            ledger.owner_id,
            "member_joined",
            "新成员加入账本",
            f"{user.username} 通过邀请码加入了账本「{ledger.name}」，角色为 {inv.role or 'member'}。",
            ledger_id=ledger.id,
        )
        db.commit()
    except AppError:
        db.rollback()
        raise
    db.refresh(ledger)
    return ledger


def serialize_ledger_for(db: Session, ledger: Ledger, user: User) -> dict:
    from app.services.serializers import ledger_out

    member = db.scalar(
        select(LedgerMember).where(LedgerMember.ledger_id == ledger.id, LedgerMember.user_id == user.id)
    )
    count = db.scalar(select(func.count(LedgerMember.id)).where(LedgerMember.ledger_id == ledger.id)) or 0
    return ledger_out(ledger, member, int(count))
