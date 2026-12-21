"""汇率管理：任意登录用户可查看，仅平台管理员可维护。"""
from datetime import timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_platform_admin
from app.core.errors import bad_request
from app.core.resp import ok
from app.core.timeutil import iso_z, utcnow
from app.db.session import get_db
from app.models import ExchangeRate, User
from app.schemas import ExchangeRateIn
from app.services.rate_service import get_rate_snapshot
from app.services.serializers import rate_out

router = APIRouter()


@router.get("/exchange-rates")
def list_rates(
    base: str | None = Query(default=None, min_length=3, max_length=3),
    quote: str | None = Query(default=None, min_length=3, max_length=3),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(ExchangeRate)
    if base:
        stmt = stmt.where(ExchangeRate.base_currency == base.upper())
    if quote:
        stmt = stmt.where(ExchangeRate.quote_currency == quote.upper())
    rows = db.scalars(stmt.order_by(ExchangeRate.effective_at.desc(), ExchangeRate.id.desc()).limit(200)).all()
    return ok([rate_out(r) for r in rows])


@router.get("/exchange-rates/snapshot")
def rate_snapshot(
    base: str = Query(..., min_length=3, max_length=3),
    quote: str = Query(..., min_length=3, max_length=3),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    snap = get_rate_snapshot(db, base.upper(), quote.upper())
    if snap is None:
        return ok({"available": False, "base": base.upper(), "quote": quote.upper()})
    from app.services.rate_service import snapshot_public

    return ok({"available": True, **snapshot_public(snap)})


@router.post("/exchange-rates")
def create_rate(
    payload: ExchangeRateIn,
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    if payload.base_currency == payload.quote_currency:
        raise bad_request("基准币种与目标币种不能相同")
    # MySQL DATETIME 默认按秒存储（小数秒会四舍五入），这里主动截断到整秒，
    # 避免"立即生效"的汇率因进位到下一秒而短暂查不到快照。
    effective = utcnow().replace(microsecond=0)
    if payload.effective_at is not None:
        dt = payload.effective_at
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        effective = dt.replace(microsecond=0)
    rate = ExchangeRate(
        base_currency=payload.base_currency,
        quote_currency=payload.quote_currency,
        rate=payload.rate,
        source=payload.source,
        effective_at=effective,
        created_by=admin.id,
    )
    db.add(rate)
    db.commit()
    db.refresh(rate)
    return ok(rate_out(rate), "汇率已保存")


@router.delete("/exchange-rates/{rate_id}")
def delete_rate(rate_id: int, admin: User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    rate = db.get(ExchangeRate, rate_id)
    if rate is not None:
        db.delete(rate)
        db.commit()
    return ok(None, "汇率记录已删除")
