"""账本角色权限：所有者 / 管理员 / 普通成员 / 只读成员。"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ErrCode, forbidden, not_found
from app.models import Ledger, LedgerMember, Transaction, User

ROLES = ("owner", "admin", "member", "viewer")


def get_ledger(db: Session, ledger_id: int) -> Ledger:
    ledger = db.get(Ledger, ledger_id)
    if ledger is None:
        raise not_found("账本不存在", ErrCode.RESOURCE_NOT_FOUND)
    if ledger.deleted_at is not None:
        raise forbidden("账本已删除", ErrCode.LEDGER_DELETED)
    return ledger


def get_membership(db: Session, ledger_id: int, user_id: int) -> LedgerMember | None:
    return db.scalar(
        select(LedgerMember).where(LedgerMember.ledger_id == ledger_id, LedgerMember.user_id == user_id)
    )


def require_member(db: Session, ledger: Ledger, user: User) -> LedgerMember:
    member = get_membership(db, ledger.id, user.id)
    if member is None:
        raise forbidden("你不是该账本的成员，无权访问")
    return member


def can_add(member: LedgerMember) -> bool:
    return member.role in ("owner", "admin", "member")


def can_edit_own(member: LedgerMember) -> bool:
    return member.role in ("owner", "admin", "member")


def can_edit_transaction(member: LedgerMember, tx: Transaction, user: User) -> bool:
    if tx.created_by == user.id:
        return can_edit_own(member)
    if member.role == "owner":
        return True
    if member.role == "admin" and member.can_edit_others:
        return True
    return False


def can_manage_ledger(member: LedgerMember) -> bool:
    return member.role == "owner"


def can_delete_ledger(member: LedgerMember) -> bool:
    return member.role == "owner"


def can_transfer_owner(member: LedgerMember) -> bool:
    return member.role == "owner"


def can_invite(member: LedgerMember) -> bool:
    return member.role in ("owner", "admin")


def can_manage_members(member: LedgerMember) -> bool:
    if member.role == "owner":
        return True
    return member.role == "admin" and bool(member.can_manage_members)


def can_manage_budget(member: LedgerMember) -> bool:
    return member.role in ("owner", "admin")


def can_manage_categories(member: LedgerMember) -> bool:
    return member.role in ("owner", "admin")
