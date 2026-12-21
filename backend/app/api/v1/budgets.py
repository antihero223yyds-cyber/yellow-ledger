"""预算接口。"""
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import AppError, ErrCode, forbidden, not_found
from app.core.resp import ok
from app.core.timeutil import local_today
from app.db.session import get_db
from app.models import Budget, Category, Ledger, User
from app.schemas import BudgetCreateIn, BudgetUpdateIn
from app.services import budget_service as bsvc
from app.services import permissions as perm
from app.services.serializers import budget_out

router = APIRouter()


def _category_checked(db: Session, ledger_id: int, category_id: int | None) -> Category | None:
    if category_id is None:
        return None
    c = db.get(Category, category_id)
    if c is None or c.ledger_id != ledger_id:
        raise AppError(422, ErrCode.VALIDATION, "预算关联的分类不存在或不属于当前账本")
    if c.type != "expense":
        raise AppError(422, ErrCode.VALIDATION, "预算只能关联支出分类")
    if not c.is_active:
        raise AppError(422, ErrCode.VALIDATION, "预算不能关联已停用的分类")
    return c


def _budget_for(db: Session, budget_id: int, user: User) -> tuple[Budget, Ledger, object]:
    b = db.get(Budget, budget_id)
    if b is None:
        raise not_found("预算不存在")
    ledger = perm.get_ledger(db, b.ledger_id)
    member = perm.require_member(db, ledger, user)
    if not perm.can_manage_budget(member):
        raise forbidden("只有所有者或管理员可以管理预算", ErrCode.ROLE_FORBIDDEN)
    return b, ledger, member


@router.get("/budgets/overview")
def overview(
    ledger_id: int = Query(...),
    target_date: date | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    perm.require_member(db, ledger, user)
    target = target_date or local_today(ledger.timezone)
    return ok(bsvc.budget_overview(db, ledger, target))


@router.get("/budgets/forecast")
def forecast(
    ledger_id: int = Query(...),
    target_date: date | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    perm.require_member(db, ledger, user)
    target = target_date or local_today(ledger.timezone)
    data = bsvc.budget_overview(db, ledger, target)
    items = [
        {
            "budget_id": it["id"],
            "category_id": it["category_id"],
            "category_name": it["category_name"],
            "currency": it["currency"],
            "amount": it["amount"],
            "spent": it["spent"],
            "remaining": it["remaining"],
            "usage_percent": it["usage_percent"],
            "status": it["status"],
            "period_start": it["period_start"],
            "period_end": it["period_end"],
            "forecast": it["forecast"],
        }
        for it in data["items"]
    ]
    return ok({"date": data["date"], "ledger_id": ledger.id, "items": items})


@router.get("/budgets")
def list_budgets(
    ledger_id: int = Query(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    perm.require_member(db, ledger, user)
    budgets = db.scalars(select(Budget).where(Budget.ledger_id == ledger.id).order_by(Budget.id.asc())).all()
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.ledger_id == ledger.id)).all()}
    return ok([budget_out(b, cats.get(b.category_id)) for b in budgets])


@router.post("/budgets")
def create_budget(payload: BudgetCreateIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ledger = perm.get_ledger(db, payload.ledger_id)
    member = perm.require_member(db, ledger, user)
    if not perm.can_manage_budget(member):
        raise forbidden("只有所有者或管理员可以管理预算", ErrCode.ROLE_FORBIDDEN)
    _category_checked(db, ledger.id, payload.category_id)
    try:
        budget = bsvc.create_budget(db, ledger, payload, user.id, None)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise AppError(422, ErrCode.VALIDATION, str(exc))
    except Exception:
        db.rollback()
        raise
    db.refresh(budget)
    cat = db.get(Category, budget.category_id) if budget.category_id else None
    return ok(budget_out(budget, cat), "预算已创建")


@router.put("/budgets/{budget_id}")
def update_budget(
    budget_id: int,
    payload: BudgetUpdateIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    budget, ledger, _ = _budget_for(db, budget_id, user)
    data = payload.model_dump(exclude_unset=True)
    try:
        bsvc.update_budget(db, ledger, budget, data, lambda cid: _category_checked(db, ledger.id, cid))
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise AppError(422, ErrCode.VALIDATION, str(exc))
    except Exception:
        db.rollback()
        raise
    db.refresh(budget)
    cat = db.get(Category, budget.category_id) if budget.category_id else None
    return ok(budget_out(budget, cat), "预算已更新")


@router.delete("/budgets/{budget_id}")
def delete_budget(budget_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    budget, _, _ = _budget_for(db, budget_id, user)
    db.delete(budget)
    db.commit()
    return ok(None, "预算已删除")
