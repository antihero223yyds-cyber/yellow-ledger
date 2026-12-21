"""分类接口。"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.errors import ErrCode, conflict, forbidden, not_found
from app.core.resp import ok
from app.db.session import get_db
from app.models import Budget, Category, Ledger, Transaction, User
from app.schemas import CategoryCreateIn, CategoryUpdateIn
from app.services import permissions as perm
from app.services.serializers import category_out

router = APIRouter()


@router.get("/ledgers/{ledger_id}/categories")
def list_categories(
    ledger_id: int,
    type: str | None = Query(default=None, pattern="^(expense|income)$"),
    include_inactive: bool = Query(default=False),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    member = perm.require_member(db, ledger, user)
    stmt = select(Category).where(Category.ledger_id == ledger.id)
    if type:
        stmt = stmt.where(Category.type == type)
    if not (include_inactive and perm.can_manage_categories(member)):
        stmt = stmt.where(Category.is_active.is_(True))
    rows = db.scalars(stmt.order_by(Category.sort_order.asc(), Category.id.asc())).all()
    return ok([category_out(c) for c in rows])


@router.post("/ledgers/{ledger_id}/categories")
def create_category(
    ledger_id: int,
    payload: CategoryCreateIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = perm.get_ledger(db, ledger_id)
    member = perm.require_member(db, ledger, user)
    if not perm.can_manage_categories(member):
        raise forbidden("只有所有者或管理员可以管理分类", ErrCode.ROLE_FORBIDDEN)
    name = payload.name.strip()
    if not name:
        raise conflict("分类名称不能为空")
    dup = db.scalar(
        select(Category.id).where(
            Category.ledger_id == ledger.id, Category.type == payload.type, Category.name == name
        )
    )
    if dup:
        raise conflict("同类型下已存在同名分类", ErrCode.CONFLICT)
    c = Category(
        ledger_id=ledger.id,
        name=name,
        type=payload.type,
        icon=payload.icon,
        color=payload.color,
        sort_order=payload.sort_order,
        is_system=False,
        is_active=True,
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return ok(category_out(c), "分类已创建")


@router.put("/categories/{category_id}")
def update_category(
    category_id: int,
    payload: CategoryUpdateIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    c = db.get(Category, category_id)
    if c is None:
        raise not_found("分类不存在")
    ledger = perm.get_ledger(db, c.ledger_id)
    member = perm.require_member(db, ledger, user)
    if not perm.can_manage_categories(member):
        raise forbidden("只有所有者或管理员可以管理分类", ErrCode.ROLE_FORBIDDEN)
    data = payload.model_dump(exclude_unset=True)
    if data.get("name") is not None:
        name = data["name"].strip()
        if not name:
            raise conflict("分类名称不能为空")
        dup = db.scalar(
            select(Category.id).where(
                Category.ledger_id == ledger.id,
                Category.type == c.type,
                Category.name == name,
                Category.id != c.id,
            )
        )
        if dup:
            raise conflict("同类型下已存在同名分类", ErrCode.CONFLICT)
        if c.is_system and name != c.name:
            raise conflict("系统预设分类不能改名，可新建自定义分类", ErrCode.CATEGORY_SYSTEM)
        c.name = name
    for field in ("icon", "color", "sort_order"):
        if data.get(field) is not None:
            setattr(c, field, data[field])
    if data.get("is_active") is not None:
        c.is_active = bool(data["is_active"])
    db.commit()
    db.refresh(c)
    return ok(category_out(c), "分类已更新")


@router.delete("/categories/{category_id}")
def delete_category(category_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.get(Category, category_id)
    if c is None:
        raise not_found("分类不存在")
    ledger = perm.get_ledger(db, c.ledger_id)
    member = perm.require_member(db, ledger, user)
    if not perm.can_manage_categories(member):
        raise forbidden("只有所有者或管理员可以管理分类", ErrCode.ROLE_FORBIDDEN)
    if c.is_system:
        raise conflict("系统预设分类不可删除，只能停用", ErrCode.CATEGORY_SYSTEM)
    used = db.scalar(select(func.count(Transaction.id)).where(Transaction.category_id == c.id))
    used_budget = db.scalar(select(func.count(Budget.id)).where(Budget.category_id == c.id))
    if used or used_budget:
        raise conflict("该分类已被账单或预算引用，只能停用，不能删除", ErrCode.CATEGORY_IN_USE)
    db.delete(c)
    db.commit()
    return ok(None, "分类已删除")
