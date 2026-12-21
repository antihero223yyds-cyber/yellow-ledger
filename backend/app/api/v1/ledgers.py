"""账本、成员、邀请接口。"""
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user
from app.core.errors import AppError, ErrCode, bad_request, conflict, forbidden, not_found
from app.core.rate_limit import enforce_rate
from app.core.resp import ok
from app.core.timeutil import iso_z, utcnow
from app.db.session import get_db
from app.models import Invitation, Ledger, LedgerMember, User
from app.schemas import (
    InvitationAcceptIn,
    InviteCreateIn,
    LedgerCreateIn,
    LedgerUpdateIn,
    MemberUpdateIn,
    TransferOwnerIn,
)
from app.services import ledger_service as svc
from app.services import permissions as perm
from app.services.notification_service import add_notification
from app.services.serializers import invitation_out, ledger_out, member_out

router = APIRouter()


@router.get("/ledgers")
def list_ledgers(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(
        select(Ledger, LedgerMember)
        .join(LedgerMember, LedgerMember.ledger_id == Ledger.id)
        .where(LedgerMember.user_id == user.id, Ledger.deleted_at.is_(None))
        .order_by(Ledger.created_at.asc(), Ledger.id.asc())
    ).all()
    counts = dict(
        db.execute(
            select(LedgerMember.ledger_id, func.count(LedgerMember.id))
            .where(LedgerMember.ledger_id.in_([l.id for l, _ in rows] or [0]))
            .group_by(LedgerMember.ledger_id)
        ).all()
    )
    items = [ledger_out(l, m, int(counts.get(l.id, 0))) for l, m in rows]
    return ok(items)


@router.post("/ledgers")
def create_ledger(
    payload: LedgerCreateIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_rate(request, "ledger_create", 30, 3600)
    try:
        ledger = svc.create_ledger(
            db,
            user,
            name=payload.name,
            ledger_type=payload.type,
            base_currency=payload.base_currency,
            timezone_name=payload.timezone,
            week_start_day=payload.week_start_day,
            description=payload.description,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(ledger)
    return ok(svc.serialize_ledger_for(db, ledger, user), "账本已创建")


@router.get("/ledgers/{ledger_id}")
def get_ledger(ledger_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ledger = perm.get_ledger(db, ledger_id)
    perm.require_member(db, ledger, user)
    return ok(svc.serialize_ledger_for(db, ledger, user))


@router.put("/ledgers/{ledger_id}")
def update_ledger(
    ledger_id: int,
    payload: LedgerUpdateIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    member = perm.require_member(db, ledger, user)
    if not perm.can_manage_ledger(member):
        raise forbidden("只有账本所有者可以修改账本设置", ErrCode.ROLE_FORBIDDEN)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and data["name"] is not None:
        ledger.name = data["name"].strip()
    if "base_currency" in data and data["base_currency"] is not None:
        ledger.base_currency = data["base_currency"]
    if "timezone" in data and data["timezone"] is not None:
        try:
            from zoneinfo import ZoneInfo

            ZoneInfo(data["timezone"])
        except Exception:
            raise bad_request("时区不合法")
        ledger.timezone = data["timezone"]
    if "week_start_day" in data and data["week_start_day"] is not None:
        ledger.week_start_day = data["week_start_day"]
    if "description" in data:
        ledger.description = data["description"]
    db.commit()
    db.refresh(ledger)
    return ok(svc.serialize_ledger_for(db, ledger, user), "账本已更新")


@router.delete("/ledgers/{ledger_id}")
def delete_ledger(ledger_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ledger = perm.get_ledger(db, ledger_id)
    member = perm.require_member(db, ledger, user)
    if not perm.can_delete_ledger(member):
        raise forbidden("只有账本所有者可以删除账本", ErrCode.ROLE_FORBIDDEN)
    ledger.deleted_at = utcnow()
    db.commit()
    return ok(None, "账本已删除")


@router.get("/ledgers/{ledger_id}/members")
def list_members(ledger_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ledger = perm.get_ledger(db, ledger_id)
    member = perm.require_member(db, ledger, user)
    rows = db.execute(
        select(LedgerMember, User)
        .join(User, User.id == LedgerMember.user_id)
        .where(LedgerMember.ledger_id == ledger.id)
        .order_by(LedgerMember.id.asc())
    ).all()
    data = {
        "members": [member_out(m, u) for m, u in rows],
        "invitations": [],
    }
    if perm.can_invite(member):
        now = utcnow()
        invs = db.scalars(
            select(Invitation)
            .where(
                Invitation.ledger_id == ledger.id,
                Invitation.type == "ledger",
                Invitation.status == "active",
                Invitation.used_count < Invitation.max_uses,
            )
            .order_by(Invitation.id.desc())
        ).all()
        data["invitations"] = [
            invitation_out(i) for i in invs if i.expires_at is None or i.expires_at > now
        ]
    return ok(data)


@router.post("/ledgers/{ledger_id}/members/invite")
def invite_member(
    ledger_id: int,
    payload: InviteCreateIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_rate(request, "invite", settings.INVITE_RATE_LIMIT, 3600)
    ledger = perm.get_ledger(db, ledger_id)
    member = perm.require_member(db, ledger, user)
    if not perm.can_invite(member):
        raise forbidden("只有所有者或管理员可以邀请成员", ErrCode.ROLE_FORBIDDEN)
    if payload.role == "admin" and member.role != "owner":
        raise forbidden("只有所有者可以邀请管理员", ErrCode.ROLE_FORBIDDEN)
    inv = Invitation(
        code=svc.generate_invite_code(db),
        type="ledger",
        ledger_id=ledger.id,
        role=payload.role,
        created_by=user.id,
        max_uses=payload.max_uses,
        used_count=0,
        expires_at=utcnow() + timedelta(hours=payload.expires_in_hours),
        status="active",
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return ok(invitation_out(inv), "邀请码已生成")


@router.put("/ledgers/{ledger_id}/members/{user_id}")
def update_member(
    ledger_id: int,
    user_id: int,
    payload: MemberUpdateIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    actor = perm.require_member(db, ledger, user)
    if not perm.can_manage_members(actor):
        raise forbidden("没有管理成员的权限", ErrCode.ROLE_FORBIDDEN)
    target = db.scalar(
        select(LedgerMember).where(LedgerMember.ledger_id == ledger.id, LedgerMember.user_id == user_id)
    )
    if target is None:
        raise not_found("该用户不是账本成员")
    if target.role == "owner":
        raise forbidden("不能修改账本所有者的角色", ErrCode.ROLE_FORBIDDEN)
    if actor.role == "admin" and target.role == "admin":
        raise forbidden("管理员不能修改其他管理员", ErrCode.ROLE_FORBIDDEN)
    data = payload.model_dump(exclude_unset=True)
    if actor.role == "admin":
        if data.get("role") not in (None, "member", "viewer"):
            raise forbidden("只有所有者可以设置管理员", ErrCode.ROLE_FORBIDDEN)
        if "can_edit_others" in data or "can_manage_members" in data:
            raise forbidden("只有所有者可以授予管理权限", ErrCode.ROLE_FORBIDDEN)
    changed = []
    if "role" in data and data["role"] is not None and data["role"] != target.role:
        target.role = data["role"]
        if data["role"] != "admin":
            target.can_edit_others = False
            target.can_manage_members = False
        changed.append("角色")
    if "can_edit_others" in data and data["can_edit_others"] is not None:
        target.can_edit_others = bool(data["can_edit_others"]) and target.role == "admin"
        changed.append("修改他人账单权限")
    if "can_manage_members" in data and data["can_manage_members"] is not None:
        target.can_manage_members = bool(data["can_manage_members"]) and target.role == "admin"
        changed.append("管理成员权限")
    db.commit()
    if changed:
        add_notification(
            db,
            target.user_id,
            "role_changed",
            "账本角色已调整",
            f"你在账本「{ledger.name}」中的身份已更新为 {target.role}。",
            ledger_id=ledger.id,
        )
        db.commit()
    row = db.execute(
        select(LedgerMember, User).join(User, User.id == LedgerMember.user_id).where(LedgerMember.id == target.id)
    ).one()
    return ok(member_out(row[0], row[1]), "成员信息已更新")


@router.delete("/ledgers/{ledger_id}/members/{user_id}")
def remove_member(
    ledger_id: int,
    user_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    actor = perm.require_member(db, ledger, user)
    if not perm.can_manage_members(actor):
        raise forbidden("没有管理成员的权限", ErrCode.ROLE_FORBIDDEN)
    target = db.scalar(
        select(LedgerMember).where(LedgerMember.ledger_id == ledger.id, LedgerMember.user_id == user_id)
    )
    if target is None:
        raise not_found("该用户不是账本成员")
    if target.role == "owner":
        raise forbidden("不能移除账本所有者", ErrCode.ROLE_FORBIDDEN)
    if actor.role == "admin" and target.role != "viewer" and target.role != "member":
        raise forbidden("管理员只能移除普通成员或只读成员", ErrCode.ROLE_FORBIDDEN)
    if actor.role == "admin" and target.user_id == actor.user_id:
        raise forbidden("管理员不能移除自己，请使用退出账本", ErrCode.ROLE_FORBIDDEN)
    db.delete(target)
    add_notification(
        db,
        target.user_id,
        "member_removed",
        "已被移出账本",
        f"你已被移出账本「{ledger.name}」。历史账单仍保留在账本中。",
        ledger_id=ledger.id,
    )
    db.commit()
    return ok(None, "成员已移除")


@router.post("/ledgers/{ledger_id}/members/leave")
def leave_ledger(ledger_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ledger = perm.get_ledger(db, ledger_id)
    member = perm.require_member(db, ledger, user)
    if member.role == "owner":
        raise conflict("所有者需先转移所有权后才能退出账本", ErrCode.OWNER_CANNOT_LEAVE)
    db.delete(member)
    db.commit()
    return ok(None, "已退出账本")


@router.post("/ledgers/{ledger_id}/transfer-owner")
def transfer_owner(
    ledger_id: int,
    payload: TransferOwnerIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    actor = perm.require_member(db, ledger, user)
    if not perm.can_transfer_owner(actor):
        raise forbidden("只有账本所有者可以转移所有权", ErrCode.ROLE_FORBIDDEN)
    if payload.user_id == user.id:
        raise bad_request("不能将所有权转移给自己")
    target = db.scalar(
        select(LedgerMember)
        .where(LedgerMember.ledger_id == ledger.id, LedgerMember.user_id == payload.user_id)
        .with_for_update()
    )
    if target is None:
        raise not_found("接收人必须是该账本的现有成员")
    if target.role not in ("admin", "member"):
        raise bad_request("只能将所有权转移给管理员或普通成员，只读成员不能接收所有权")
    target.role = "owner"
    target.can_edit_others = True
    target.can_manage_members = True
    actor.role = "admin"
    actor.can_edit_others = True
    actor.can_manage_members = True
    ledger.owner_id = target.user_id
    add_notification(
        db,
        target.user_id,
        "owner_transferred",
        "你已成为账本所有者",
        f"{user.username} 已将账本「{ledger.name}」的所有权转移给你。",
        ledger_id=ledger.id,
    )
    add_notification(
        db,
        actor.user_id,
        "owner_transferred",
        "账本所有权已转移",
        f"账本「{ledger.name}」的所有权已转移给用户 {target.user_id}，你现为管理员。",
        ledger_id=ledger.id,
    )
    db.commit()
    return ok(svc.serialize_ledger_for(db, ledger, user), "所有权已转移")


@router.post("/invitations/accept")
def accept_invitation(
    payload: InvitationAcceptIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enforce_rate(request, "invite_accept", settings.INVITE_RATE_LIMIT, 3600)
    ledger = svc.accept_ledger_invitation(db, user, payload.code)
    return ok(svc.serialize_ledger_for(db, ledger, user), "已加入账本")
