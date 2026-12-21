"""交易接口：增删改查、批量、退款、恢复、审计、日历、CSV 导出。"""
import csv
import io
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import AppError, ErrCode, bad_request, forbidden, not_found
from app.core.resp import ok, page
from app.core.timeutil import day_start_utc, local_date_of, local_today, range_bounds_utc
from app.db.session import get_db
from app.models import Category, Ledger, Transaction, TransactionAudit, User
from app.schemas import TransactionBatchIn, TransactionCreateIn, TransactionUpdateIn
from app.services import permissions as perm
from app.services import transaction_service as svc
from app.services.money import fmt_money
from app.services.serializers import audit_out, transaction_out

router = APIRouter()


def _category_map(db: Session, ledger_id: int) -> dict[int, Category]:
    return {c.id: c for c in db.scalars(select(Category).where(Category.ledger_id == ledger_id)).all()}


def _user_map(db: Session, txs: list[Transaction]) -> dict[int, User]:
    ids = {t.created_by for t in txs}
    if not ids:
        return {}
    return {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids))).all()}


def serialize_list(db: Session, ledger: Ledger, txs: list[Transaction]) -> list[dict]:
    cats = _category_map(db, ledger.id)
    users = _user_map(db, txs)
    return [transaction_out(t, ledger.timezone, cats.get(t.category_id), users.get(t.created_by)) for t in txs]


def serialize_one(db: Session, ledger: Ledger, tx: Transaction) -> dict:
    return serialize_list(db, ledger, [tx])[0]


def _filters(
    ledger: Ledger,
    tx_type: str | None,
    category_id: int | None,
    currency: str | None,
    created_by: int | None,
    start_date: date | None,
    end_date: date | None,
    keyword: str | None,
    min_amount: float | None,
    max_amount: float | None,
    include_deleted: bool,
) -> list:
    conds = [Transaction.ledger_id == ledger.id]
    if include_deleted:
        pass
    else:
        conds.append(Transaction.deleted_at.is_(None))
    if tx_type:
        conds.append(Transaction.type == tx_type)
    if category_id is not None:
        conds.append(Transaction.category_id == category_id)
    if currency:
        conds.append(Transaction.currency == currency.upper())
    if created_by is not None:
        conds.append(Transaction.created_by == created_by)
    if start_date and end_date:
        s, e = range_bounds_utc(start_date, end_date, ledger.timezone)
        conds.append(Transaction.transaction_at >= s)
        conds.append(Transaction.transaction_at < e)
    elif start_date:
        conds.append(Transaction.transaction_at >= day_start_utc(start_date, ledger.timezone))
    elif end_date:
        conds.append(Transaction.transaction_at < day_start_utc(end_date + timedelta(days=1), ledger.timezone))
    if keyword:
        kw = keyword.strip()
        if kw:
            conds.append(Transaction.note.contains(kw, autoescape=True))
    if min_amount is not None:
        conds.append(Transaction.amount >= min_amount)
    if max_amount is not None:
        conds.append(Transaction.amount <= max_amount)
    return conds


# ---- M4 账单管理 ----


@router.get("/transactions/export")
def export_transactions(
    ledger_id: int = Query(...),
    type: str | None = Query(default=None, pattern="^(expense|income|refund)$"),
    category_id: int | None = None,
    currency: str | None = None,
    created_by: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = None,
    min_amount: float | None = None,
    max_amount: float | None = None,
    include_deleted: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    member = perm.require_member(db, ledger, user)
    if include_deleted and member.role not in ("owner", "admin"):
        raise forbidden("只有所有者或管理员可以导出已删除账单", ErrCode.ROLE_FORBIDDEN)
    conds = _filters(ledger, type, category_id, currency, created_by, start_date, end_date, keyword,
                     min_amount, max_amount, include_deleted)
    txs = list(
        db.scalars(
            select(Transaction).where(*conds).order_by(Transaction.transaction_at.desc(), Transaction.id.desc()).limit(50000)
        ).all()
    )
    cats = _category_map(db, ledger.id)
    users = _user_map(db, txs)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["交易ID", "类型", "金额", "币种", "分类", "交易时间", "备注", "记录人", "关联原支出ID", "状态", "创建时间", "更新时间"])
    type_cn = {"expense": "支出", "income": "收入", "refund": "退款"}
    from app.core.timeutil import iso_z

    for t in txs:
        cat = cats.get(t.category_id)
        creator = users.get(t.created_by)
        writer.writerow(
            [
                t.id,
                type_cn.get(t.type, t.type),
                fmt_money(t.amount),
                t.currency,
                cat.name if cat else "未分类",
                iso_z(t.transaction_at),
                t.note or "",
                creator.username if creator else "",
                t.refund_of_id or "",
                "已删除" if t.deleted_at else "正常",
                iso_z(t.created_at),
                iso_z(t.updated_at),
            ]
        )
    content = "\ufeff" + buf.getvalue()
    filename = f"yellow_ledger_{ledger.id}_{local_today(ledger.timezone).isoformat()}.csv"
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/transactions/calendar")
def calendar(
    ledger_id: int = Query(...),
    year: int = Query(..., ge=2000, le=2100),
    month: int = Query(..., ge=1, le=12),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    perm.require_member(db, ledger, user)
    start = date(year, month, 1)
    end = (date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1))
    s, e = range_bounds_utc(start, end, ledger.timezone)
    txs = db.scalars(
        select(Transaction).where(
            Transaction.ledger_id == ledger.id,
            Transaction.deleted_at.is_(None),
            Transaction.transaction_at >= s,
            Transaction.transaction_at < e,
        )
    ).all()
    days: dict[str, dict] = {}
    for t in txs:
        d = local_date_of(t.transaction_at, ledger.timezone).isoformat()
        g = days.setdefault(d, {"date": d, "count": 0, "by_currency": {}})
        c = g["by_currency"].setdefault(t.currency, {"income": 0.0, "expense": 0.0, "refund": 0.0, "count": 0})
        amt = float(t.amount)
        c[t.type] += amt
        c["count"] += 1
        g["count"] += 1
    for g in days.values():
        for c in g["by_currency"].values():
            c["income"] = round(c["income"], 2)
            c["expense"] = round(c["expense"], 2)
            c["refund"] = round(c["refund"], 2)
            c["net_expense"] = round(c["expense"] - c["refund"], 2)
    return ok({"year": year, "month": month, "days": sorted(days.values(), key=lambda x: x["date"])})


@router.get("/transactions")
def list_transactions(
    ledger_id: int = Query(...),
    type: str | None = Query(default=None, pattern="^(expense|income|refund)$"),
    category_id: int | None = None,
    currency: str | None = None,
    created_by: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = Query(default=None, max_length=100),
    min_amount: float | None = Query(default=None, ge=0),
    max_amount: float | None = Query(default=None, ge=0),
    include_deleted: bool = False,
    page_no: int = Query(default=1, alias="page", ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    member = perm.require_member(db, ledger, user)
    if include_deleted and member.role not in ("owner", "admin"):
        raise forbidden("只有所有者或管理员可以查看已删除账单", ErrCode.ROLE_FORBIDDEN)
    if min_amount is not None and max_amount is not None and min_amount > max_amount:
        raise bad_request("最小金额不能大于最大金额")
    conds = _filters(ledger, type, category_id, currency, created_by, start_date, end_date, keyword,
                     min_amount, max_amount, include_deleted)
    total = db.scalar(select(func.count(Transaction.id)).where(*conds)) or 0
    txs = list(
        db.scalars(
            select(Transaction).where(*conds)
            .order_by(Transaction.transaction_at.desc(), Transaction.id.desc())
            .offset((page_no - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return ok(page(serialize_list(db, ledger, txs), int(total), page_no, page_size))


@router.post("/transactions")
def create_transaction(
    payload: TransactionCreateIn,
    ledger_id: int = Query(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    member = perm.require_member(db, ledger, user)
    if not perm.can_add(member):
        raise forbidden("当前角色为只读成员，不能新增账单", ErrCode.ROLE_FORBIDDEN)
    try:
        tx = svc.create_transaction(db, ledger, user, payload)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(tx)
    return ok(serialize_one(db, ledger, tx), "账单已保存")


@router.post("/transactions/batch")
def batch_create(
    payload: TransactionBatchIn,
    ledger_id: int = Query(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    member = perm.require_member(db, ledger, user)
    if not perm.can_add(member):
        raise forbidden("当前角色为只读成员，不能新增账单", ErrCode.ROLE_FORBIDDEN)
    created: list[Transaction] = []
    try:
        for item in payload.items:
            created.append(svc.create_transaction(db, ledger, user, item, notify=False))
        svc._notify(db, ledger, created)
        db.commit()
    except Exception:
        db.rollback()
        raise
    for t in created:
        db.refresh(t)
    return ok({"items": serialize_list(db, ledger, created), "count": len(created)}, f"已批量保存 {len(created)} 笔账单")


@router.get("/transactions/{transaction_id}")
def get_transaction(transaction_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tx = db.get(Transaction, transaction_id)
    if tx is None:
        raise not_found("账单不存在")
    ledger = perm.get_ledger(db, tx.ledger_id)
    member = perm.require_member(db, ledger, user)
    if tx.deleted_at is not None and member.role not in ("owner", "admin"):
        raise not_found("账单不存在或已删除")
    data = serialize_one(db, ledger, tx)
    return ok(data)


@router.put("/transactions/{transaction_id}")
def update_transaction(
    transaction_id: int,
    payload: TransactionUpdateIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = db.scalar(select(Transaction).where(Transaction.id == transaction_id).with_for_update())
    if tx is None:
        raise not_found("账单不存在")
    ledger = perm.get_ledger(db, tx.ledger_id)
    member = perm.require_member(db, ledger, user)
    if not perm.can_edit_transaction(member, tx, user):
        raise forbidden("没有修改该账单的权限", ErrCode.ROLE_FORBIDDEN)
    try:
        svc.update_transaction(db, ledger, user, tx, payload)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(tx)
    return ok(serialize_one(db, ledger, tx), "账单已更新")


@router.delete("/transactions/{transaction_id}")
def delete_transaction(transaction_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tx = db.get(Transaction, transaction_id)
    if tx is None:
        raise not_found("账单不存在")
    ledger = perm.get_ledger(db, tx.ledger_id)
    try:
        svc.delete_transaction(db, ledger, user, tx)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return ok(None, "账单已删除")


@router.post("/transactions/{transaction_id}/restore")
def restore_transaction(transaction_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tx = db.scalar(select(Transaction).where(Transaction.id == transaction_id).with_for_update())
    if tx is None:
        raise not_found("账单不存在")
    ledger = perm.get_ledger(db, tx.ledger_id)
    try:
        svc.restore_transaction(db, ledger, user, tx)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(tx)
    return ok(serialize_one(db, ledger, tx), "账单已恢复")


@router.get("/transactions/{transaction_id}/audits")
def transaction_audits(transaction_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tx = db.get(Transaction, transaction_id)
    if tx is None:
        raise not_found("账单不存在")
    ledger = perm.get_ledger(db, tx.ledger_id)
    perm.require_member(db, ledger, user)
    audits = db.scalars(
        select(TransactionAudit)
        .where(TransactionAudit.transaction_id == tx.id)
        .order_by(TransactionAudit.created_at.desc(), TransactionAudit.id.desc())
    ).all()
    op_ids = {a.operator_id for a in audits}
    ops = {u.id: u for u in db.scalars(select(User).where(User.id.in_(op_ids or {0}))).all()}
    return ok([audit_out(a, ops.get(a.operator_id)) for a in audits])
