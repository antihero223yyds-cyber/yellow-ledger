"""财务统计接口。统计口径见 services/stats_service.py。"""
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.resp import ok
from app.db.session import get_db
from app.models import User
from app.services import permissions as perm
from app.services import stats_service as stats

router = APIRouter()


def _ledger(db: Session, ledger_id: int, user: User):
    ledger = perm.get_ledger(db, ledger_id)
    perm.require_member(db, ledger, user)
    return ledger


@router.get("/statistics/overview")
def overview(
    ledger_id: int = Query(...),
    start_date: date | None = None,
    end_date: date | None = None,
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = _ledger(db, ledger_id, user)
    try:
        data = stats.overview(db, ledger, start_date, end_date, currency)
    except ValueError as exc:
        from app.core.errors import bad_request

        raise bad_request(str(exc))
    return ok(data)


@router.get("/statistics/trend")
def trend(
    ledger_id: int = Query(...),
    granularity: str = Query(default="day", pattern="^(day|week|month)$"),
    start_date: date | None = None,
    end_date: date | None = None,
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ledger = _ledger(db, ledger_id, user)
    try:
        data = stats.series(db, ledger, start_date, end_date, granularity, currency)
    except ValueError as exc:
        from app.core.errors import bad_request

        raise bad_request(str(exc))
    return ok(data)


@router.get("/statistics/daily")
def daily(
    ledger_id: int = Query(...),
    start_date: date | None = None,
    end_date: date | None = None,
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ok(stats.series(db, _ledger(db, ledger_id, user), start_date, end_date, "day", currency))


@router.get("/statistics/weekly")
def weekly(
    ledger_id: int = Query(...),
    start_date: date | None = None,
    end_date: date | None = None,
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ok(stats.series(db, _ledger(db, ledger_id, user), start_date, end_date, "week", currency))


@router.get("/statistics/monthly")
def monthly(
    ledger_id: int = Query(...),
    start_date: date | None = None,
    end_date: date | None = None,
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ok(stats.series(db, _ledger(db, ledger_id, user), start_date, end_date, "month", currency))


@router.get("/statistics/category")
def category(
    ledger_id: int = Query(...),
    type: str = Query(default="expense", pattern="^(expense|income)$"),
    start_date: date | None = None,
    end_date: date | None = None,
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ok(stats.by_category(db, _ledger(db, ledger_id, user), start_date, end_date, type, currency))


@router.get("/statistics/comparison")
def comparison(
    ledger_id: int = Query(...),
    period_type: str = Query(default="month", pattern="^(week|month|year|custom)$"),
    start_date: date | None = None,
    end_date: date | None = None,
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ok(stats.comparison(db, _ledger(db, ledger_id, user), period_type, start_date, end_date, currency))


@router.get("/statistics/members")
def by_members(
    ledger_id: int = Query(...),
    start_date: date | None = None,
    end_date: date | None = None,
    currency: str | None = Query(default=None, min_length=3, max_length=3),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ok(stats.by_member(db, _ledger(db, ledger_id, user), start_date, end_date, currency))
