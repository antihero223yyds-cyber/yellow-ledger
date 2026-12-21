"""交易核心服务：校验、退款余额、软删除、审计、预算触发。"""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrCode, forbidden
from app.core.timeutil import iso_z, local_date_of, parse_transaction_time, utcnow
from app.models import Category, Ledger, LedgerMember, Transaction, TransactionAudit, User
from app.services import budget_service
from app.services.money import fmt_money, parse_amount, to_decimal
from app.services.permissions import can_edit_transaction


def tx_category_type(tx_type: str) -> str:
    return "expense" if tx_type in ("expense", "refund") else "income"


def validate_category(db: Session, ledger_id: int, category_id: int | None, tx_type: str) -> Category | None:
    if category_id is None:
        return None
    c = db.get(Category, category_id)
    if c is None or c.ledger_id != ledger_id:
        raise AppError(422, ErrCode.VALIDATION, "分类不存在或不属于当前账本")
    if not c.is_active:
        raise AppError(422, ErrCode.VALIDATION, f"分类「{c.name}」已停用，不能用于新账单")
    if c.type != tx_category_type(tx_type):
        raise AppError(422, ErrCode.VALIDATION, "分类类型与账单类型不匹配")
    return c


def _parse_time(value, tz_name: str):
    try:
        return parse_transaction_time(value, tz_name)
    except ValueError as exc:
        raise AppError(422, ErrCode.VALIDATION, str(exc)) from exc


def snapshot(tx: Transaction) -> dict:
    return {
        "id": tx.id,
        "type": tx.type,
        "amount": fmt_money(tx.amount),
        "currency": tx.currency,
        "category_id": tx.category_id,
        "transaction_at": iso_z(tx.transaction_at),
        "note": tx.note,
        "refund_of_id": tx.refund_of_id,
        "deleted_at": iso_z(tx.deleted_at),
    }


def _audit(db: Session, tx: Transaction, operator_id: int, action: str, changes: dict | None = None) -> None:
    db.add(
        TransactionAudit(
            transaction_id=tx.id,
            ledger_id=tx.ledger_id,
            operator_id=operator_id,
            action=action,
            changes=changes,
            snapshot=snapshot(tx),
        )
    )


def _lock_original(db: Session, ledger: Ledger, original_id: int) -> Transaction:
    original = db.scalar(
        select(Transaction).where(Transaction.id == original_id).with_for_update()
    )
    if original is None or original.ledger_id != ledger.id:
        raise AppError(422, ErrCode.REFUND_ORIGINAL_MISSING, "关联的原支出账单不存在")
    if original.deleted_at is not None:
        raise AppError(422, ErrCode.REFUND_ORIGINAL_MISSING, "关联的原支出账单已删除，无法退款")
    if original.type != "expense":
        raise AppError(422, ErrCode.REFUND_INVALID, "退款只能关联原支出类型的账单")
    return original


def refunded_total(db: Session, original_id: int, exclude_tx_id: int | None = None) -> Decimal:
    stmt = select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.refund_of_id == original_id,
        Transaction.type == "refund",
        Transaction.deleted_at.is_(None),
    )
    if exclude_tx_id is not None:
        stmt = stmt.where(Transaction.id != exclude_tx_id)
    return to_decimal(db.scalar(stmt) or 0)


def _check_refund(
    db: Session, ledger: Ledger, *, original_id: int | None, amount: Decimal, currency: str,
    refund_tx_id: int | None = None,
) -> Transaction:
    if original_id is None:
        raise AppError(422, ErrCode.REFUND_INVALID, "退款必须关联原支出账单")
    original = _lock_original(db, ledger, original_id)
    if original.currency != currency:
        raise AppError(422, ErrCode.REFUND_MISMATCH, "退款币种必须与原支出币种一致")
    already = refunded_total(db, original.id, exclude_tx_id=refund_tx_id)
    if to_decimal(amount) + already > to_decimal(original.amount):
        remaining = to_decimal(original.amount) - already
        raise AppError(
            422,
            ErrCode.REFUND_EXCEED,
            f"退款金额超过原支出可退款余额（剩余可退 {fmt_money(remaining)} {original.currency}）",
            details={"remaining_refundable": fmt_money(max(remaining, Decimal("0"))), "currency": original.currency},
        )
    return original


def _notify(db: Session, ledger: Ledger, txs: list[Transaction]) -> None:
    dates: set[date] = {local_date_of(t.transaction_at, ledger.timezone) for t in txs}
    curs: set[str] = {t.currency for t in txs}
    if dates and curs:
        budget_service.notify_budget_thresholds(db, ledger, dates, curs)


def create_transaction(
    db: Session, ledger: Ledger, user: User, data, *, notify: bool = True
) -> Transaction:
    tx_type = data.type
    raw_amount = getattr(data, "amount", None)
    if raw_amount is None:
        raise AppError(422, ErrCode.MISSING_AMOUNT, "金额不能为空，请补全金额后再保存")
    amount = parse_amount(raw_amount)
    currency = (getattr(data, "currency", None) or ledger.base_currency).upper()
    tx_at = _parse_time(data.transaction_at, ledger.timezone)
    note = (getattr(data, "note", None) or "").strip()[:255]
    category_id = getattr(data, "category_id", None)
    refund_of_id = getattr(data, "refund_of_id", None)
    if tx_type == "refund":
        original = _check_refund(db, ledger, original_id=refund_of_id, amount=amount, currency=currency)
        if category_id is None:
            category_id = original.category_id
    else:
        if refund_of_id is not None:
            raise AppError(422, ErrCode.REFUND_INVALID, "只有退款类型的账单才能关联原支出")
    validate_category(db, ledger.id, category_id, tx_type)
    tx = Transaction(
        ledger_id=ledger.id,
        type=tx_type,
        amount=amount,
        currency=currency,
        category_id=category_id,
        created_by=user.id,
        refund_of_id=refund_of_id if tx_type == "refund" else None,
        transaction_at=tx_at,
        note=note,
    )
    db.add(tx)
    db.flush()
    _audit(db, tx, user.id, "create")
    if notify:
        _notify(db, ledger, [tx])
    return tx


def update_transaction(db: Session, ledger: Ledger, user: User, tx: Transaction, payload) -> Transaction:
    member = db.scalar(
        select(LedgerMember).where(LedgerMember.ledger_id == ledger.id, LedgerMember.user_id == user.id)
    )
    if member is None or not can_edit_transaction(member, tx, user):
        raise forbidden("没有修改该账单的权限")
    if tx.deleted_at is not None:
        raise AppError(409, ErrCode.CONFLICT, "已删除的账单不能修改，请先恢复")

    data = payload.model_dump(exclude_unset=True)
    old = {
        "type": tx.type,
        "amount": fmt_money(tx.amount),
        "currency": tx.currency,
        "category_id": tx.category_id,
        "transaction_at": iso_z(tx.transaction_at),
        "note": tx.note,
        "refund_of_id": tx.refund_of_id,
    }
    old_currency = tx.currency
    old_at = tx.transaction_at

    new_type = data.get("type") if data.get("type") is not None else tx.type
    if "amount" in data:
        if data["amount"] is None:
            raise AppError(422, ErrCode.MISSING_AMOUNT, "金额不能为空")
        new_amount = parse_amount(data["amount"])
    else:
        new_amount = to_decimal(tx.amount)
    new_currency = (data.get("currency") if data.get("currency") is not None else tx.currency).upper()
    new_at = _parse_time(data["transaction_at"], ledger.timezone) if data.get("transaction_at") is not None else tx.transaction_at
    new_note = tx.note if "note" not in data else ((data["note"] or "").strip()[:255])
    new_category_id = data["category_id"] if "category_id" in data else tx.category_id
    new_refund_of = data["refund_of_id"] if "refund_of_id" in data else tx.refund_of_id

    # 原支出已被退款时的约束
    if tx.type == "expense":
        active_refunds = refunded_total(db, tx.id)
        if active_refunds > 0:
            if new_type != "expense":
                raise AppError(422, ErrCode.ORIGINAL_HAS_REFUND, "该支出已存在退款记录，不能变更类型")
            if new_currency != tx.currency:
                raise AppError(422, ErrCode.REFUND_MISMATCH, "该支出已存在退款记录，不能修改币种")
            if new_amount < active_refunds:
                raise AppError(
                    422,
                    ErrCode.REFUND_EXCEED,
                    f"修改后的金额不能小于已退款金额 {fmt_money(active_refunds)} {tx.currency}",
                )

    if new_type == "refund":
        original = _check_refund(
            db, ledger, original_id=new_refund_of, amount=new_amount, currency=new_currency, refund_tx_id=tx.id
        )
        if new_category_id is None:
            new_category_id = original.category_id
    else:
        if new_refund_of is not None:
            raise AppError(422, ErrCode.REFUND_INVALID, "只有退款类型的账单才能关联原支出")
        new_refund_of = None
        if tx.type == "refund":
            # 由退款改为普通收支时，重新校验分类（原分类为支出类）
            pass
    validate_category(db, ledger.id, new_category_id, new_type)

    tx.type = new_type
    tx.amount = new_amount
    tx.currency = new_currency
    tx.category_id = new_category_id
    tx.transaction_at = new_at
    tx.note = new_note
    tx.refund_of_id = new_refund_of if new_type == "refund" else None
    tx.updated_at = utcnow()

    changes: dict = {}
    new_vals = {
        "type": tx.type,
        "amount": fmt_money(tx.amount),
        "currency": tx.currency,
        "category_id": tx.category_id,
        "transaction_at": iso_z(tx.transaction_at),
        "note": tx.note,
        "refund_of_id": tx.refund_of_id,
    }
    for k, v in new_vals.items():
        if old[k] != v:
            changes[k] = {"from": old[k], "to": v}
    if changes:
        _audit(db, tx, user.id, "update", changes)
    # 新旧日期、币种都可能影响预算
    dates = {local_date_of(old_at, ledger.timezone), local_date_of(tx.transaction_at, ledger.timezone)}
    curs = {old_currency, tx.currency}
    budget_service.notify_budget_thresholds(db, ledger, dates, curs)
    return tx


def delete_transaction(db: Session, ledger: Ledger, user: User, tx: Transaction) -> None:
    from app.core.errors import forbidden
    from app.models import LedgerMember

    member = db.scalar(
        select(LedgerMember).where(LedgerMember.ledger_id == ledger.id, LedgerMember.user_id == user.id)
    )
    if member is None or not can_edit_transaction(member, tx, user):
        raise forbidden("没有删除该账单的权限")
    if tx.deleted_at is not None:
        raise AppError(409, ErrCode.CONFLICT, "账单已删除")
    if tx.type == "expense":
        active_refunds = refunded_total(db, tx.id)
        if active_refunds > 0:
            raise AppError(422, ErrCode.ORIGINAL_HAS_REFUND, "该支出已存在退款记录，请先删除关联的退款记录")
    tx.deleted_at = utcnow()
    tx.updated_at = utcnow()
    _audit(db, tx, user.id, "delete")


def restore_transaction(db: Session, ledger: Ledger, user: User, tx: Transaction) -> Transaction:
    from app.core.errors import forbidden
    from app.models import LedgerMember

    member = db.scalar(
        select(LedgerMember).where(LedgerMember.ledger_id == ledger.id, LedgerMember.user_id == user.id)
    )
    if member is None or not can_edit_transaction(member, tx, user):
        raise forbidden("没有恢复该账单的权限")
    if tx.deleted_at is None:
        raise AppError(409, ErrCode.CONFLICT, "账单未被删除，无需恢复")
    if tx.type == "refund":
        _check_refund(
            db, ledger, original_id=tx.refund_of_id, amount=to_decimal(tx.amount), currency=tx.currency,
            refund_tx_id=tx.id,
        )
    tx.deleted_at = None
    tx.updated_at = utcnow()
    db.flush()
    _audit(db, tx, user.id, "restore")
    _notify(db, ledger, [tx])
    return tx
