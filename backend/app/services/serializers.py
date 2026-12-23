"""ORM 对象 -> JSON 可序列化字典。所有金额以字符串返回，保留两位小数。"""
from decimal import Decimal

from app.core.timeutil import iso_z, local_date_of
from app.models import (
    AiConversation,
    AiDraft,
    AiMessage,
    Budget,
    Category,
    ExchangeRate,
    Invitation,
    Ledger,
    LedgerMember,
    Notification,
    Transaction,
    TransactionAudit,
    User,
    UserSetting,
)
from app.services.money import fmt_money, fmt_rate


def user_out(u: User) -> dict:
    return {
        "id": u.id,
        "username": u.username,
        "email": u.email,
        "avatar_url": u.avatar_url,
        "status": u.status,
        "is_platform_admin": u.is_platform_admin,
        "created_at": iso_z(u.created_at),
    }


def settings_out(s: UserSetting) -> dict:
    return {
        "default_currency": s.default_currency,
        "timezone": s.timezone,
        "week_start_day": s.week_start_day,
    }


def ledger_out(ledger: Ledger, member: LedgerMember | None = None, member_count: int | None = None) -> dict:
    data = {
        "id": ledger.id,
        "name": ledger.name,
        "type": ledger.type,
        "owner_id": ledger.owner_id,
        "base_currency": ledger.base_currency,
        "timezone": ledger.timezone,
        "week_start_day": ledger.week_start_day,
        "description": ledger.description,
        "created_at": iso_z(ledger.created_at),
    }
    if member is not None:
        data["my_role"] = member.role
        data["my_permissions"] = {
            "can_edit_others": member.role == "owner" or (member.role == "admin" and member.can_edit_others),
            "can_manage_members": member.role == "owner"
            or (member.role == "admin" and member.can_manage_members),
            "can_manage_ledger": member.role == "owner",
            "can_manage_budget": member.role in ("owner", "admin"),
            "can_manage_categories": member.role in ("owner", "admin"),
            "can_invite": member.role in ("owner", "admin"),
            "can_add_transaction": member.role in ("owner", "admin", "member"),
            "can_delete_ledger": member.role == "owner",
            "can_transfer_owner": member.role == "owner",
        }
    if member_count is not None:
        data["member_count"] = member_count
    return data


def member_out(m: LedgerMember, u: User) -> dict:
    return {
        "id": m.id,
        "user_id": m.user_id,
        "username": u.username,
        "email": u.email,
        "avatar_url": u.avatar_url,
        "role": m.role,
        "can_edit_others": bool(m.can_edit_others) or m.role == "owner",
        "can_manage_members": bool(m.can_manage_members) or m.role == "owner",
        "joined_at": iso_z(m.joined_at),
    }


def invitation_out(inv: Invitation) -> dict:
    return {
        "id": inv.id,
        "code": inv.code,
        "type": inv.type,
        "ledger_id": inv.ledger_id,
        "role": inv.role,
        "max_uses": inv.max_uses,
        "used_count": inv.used_count,
        "expires_at": iso_z(inv.expires_at),
        "status": inv.status,
        "created_at": iso_z(inv.created_at),
    }


def category_out(c: Category) -> dict:
    return {
        "id": c.id,
        "ledger_id": c.ledger_id,
        "name": c.name,
        "type": c.type,
        "icon": c.icon,
        "color": c.color,
        "is_system": bool(c.is_system),
        "is_active": bool(c.is_active),
        "sort_order": c.sort_order,
    }


def transaction_out(tx: Transaction, tz_name: str, category: Category | None = None, creator: User | None = None) -> dict:
    data = {
        "id": tx.id,
        "ledger_id": tx.ledger_id,
        "type": tx.type,
        "amount": fmt_money(tx.amount),
        "currency": tx.currency,
        "category_id": tx.category_id,
        "category_name": category.name if category else "未分类",
        "category_icon": category.icon if category else "MoreFilled",
        "category_color": category.color if category else "#94A3B8",
        "created_by": tx.created_by,
        "creator_name": creator.username if creator else None,
        "refund_of_id": tx.refund_of_id,
        "transaction_at": iso_z(tx.transaction_at),
        "transaction_date": local_date_of(tx.transaction_at, tz_name).isoformat(),
        "note": tx.note or "",
        "created_at": iso_z(tx.created_at),
        "updated_at": iso_z(tx.updated_at),
        "deleted_at": iso_z(tx.deleted_at),
    }
    return data


def audit_out(a: TransactionAudit, operator: User | None = None) -> dict:
    return {
        "id": a.id,
        "transaction_id": a.transaction_id,
        "operator_id": a.operator_id,
        "operator_name": operator.username if operator else None,
        "action": a.action,
        "changes": a.changes,
        "snapshot": a.snapshot,
        "created_at": iso_z(a.created_at),
    }


def budget_out(b: Budget, category: Category | None = None) -> dict:
    return {
        "id": b.id,
        "ledger_id": b.ledger_id,
        "category_id": b.category_id,
        "category_name": category.name if category else ("总预算" if b.category_id is None else None),
        "currency": b.currency,
        "period_type": b.period_type,
        "amount": fmt_money(b.amount),
        "start_date": b.start_date.isoformat(),
        "end_date": b.end_date.isoformat() if b.end_date else None,
        "warning_threshold": b.warning_threshold,
        "alert_enabled": bool(b.alert_enabled),
        "created_by": b.created_by,
        "created_at": iso_z(b.created_at),
        "updated_at": iso_z(b.updated_at),
    }


def rate_out(r: ExchangeRate) -> dict:
    return {
        "id": r.id,
        "base_currency": r.base_currency,
        "quote_currency": r.quote_currency,
        "rate": fmt_rate(r.rate),
        "source": r.source,
        "effective_at": iso_z(r.effective_at),
        "created_at": iso_z(r.created_at),
    }


def notification_out(n: Notification) -> dict:
    return {
        "id": n.id,
        "ledger_id": n.ledger_id,
        "type": n.type,
        "title": n.title,
        "content": n.content,
        "read": n.read_at is not None,
        "read_at": iso_z(n.read_at),
        "created_at": iso_z(n.created_at),
    }


def conversation_out(c: AiConversation) -> dict:
    return {
        "id": c.id,
        "ledger_id": c.ledger_id,
        "conversation_type": c.conversation_type,
        "title": c.title,
        "created_at": iso_z(c.created_at),
        "updated_at": iso_z(c.updated_at),
    }


def message_out(m: AiMessage) -> dict:
    return {
        "id": m.id,
        "role": m.role,
        "content": m.content,
        "facts": m.facts,
        "generated_by": getattr(m, "generated_by", None),
        "created_at": iso_z(m.created_at),
    }


def draft_out(d: AiDraft) -> dict:
    return {
        "draft_id": d.id,
        "ledger_id": d.ledger_id,
        "input_text": d.input_text,
        "items": d.items or [],
        "currency_totals": d.currency_totals or [],
        "parser_type": d.parser_type,
        "warnings": d.warnings or [],
        "clarification": d.clarification,
        "expires_at": iso_z(d.expires_at),
        "created_at": iso_z(d.created_at),
    }
