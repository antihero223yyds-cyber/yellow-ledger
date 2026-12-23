"""预算计算：周期口径、预算使用率、预警通知、支出预测。"""
import math
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ErrCode, conflict, not_found
from app.core.timeutil import day_start_utc, local_date_of, local_today, period_bounds
from app.models import Budget, Category, Ledger, Transaction
from app.services.money import compute_percent, fmt_money, parse_amount, to_decimal, to_float
from app.services.notification_service import add_notification

BUDGET_PERIODS = ("day", "week", "month", "custom")


def dimension_key(ledger_id: int, category_id: int | None, currency: str, period_type: str,
                  start_date: date, end_date: date | None) -> str:
    return f"{ledger_id}:{category_id or 0}:{currency}:{period_type}:{start_date.isoformat()}:{end_date.isoformat() if end_date else 'inf'}"


def validate_period(ledger: Ledger, period_type: str, start_date: date, end_date: date | None) -> None:
    if period_type == "custom":
        if end_date is None:
            raise ValueError("自定义预算必须填写结束日期")
        if end_date < start_date:
            raise ValueError("结束日期不能早于开始日期")
        if (end_date - start_date).days > 3660:
            raise ValueError("自定义预算周期不能超过 10 年")
        return
    if end_date is None:
        return  # 循环预算：从 start_date 起持续生效
    if period_type == "day":
        if end_date != start_date:
            raise ValueError("单日预算的结束日期必须等于开始日期；如需长期每日预算请不填结束日期")
    elif period_type == "week":
        ps, pe = period_bounds("week", start_date, ledger.week_start_day)
        if start_date != ps or end_date != pe:
            raise ValueError("周预算必须从账本周起始日开始、到周期结束日结束；长期循环请不填结束日期")
    elif period_type == "month":
        ps, pe = period_bounds("month", start_date)
        if start_date != ps or end_date != pe:
            raise ValueError("月预算必须覆盖完整自然月；长期循环请不填结束日期")


def resolve_period(budget: Budget, ledger: Ledger, target: date) -> tuple[date, date] | None:
    """返回预算在 target 当天所处的计算周期；不在生效范围返回 None。"""
    if target < budget.start_date:
        return None
    if budget.period_type == "custom":
        if budget.end_date is None or target > budget.end_date:
            return None
        return budget.start_date, budget.end_date
    if budget.end_date is not None and target > budget.end_date:
        return None
    if budget.period_type == "day":
        return target, target
    ps, pe = period_bounds(budget.period_type, target, ledger.week_start_day)
    return ps, pe


def _overlap_conflict(
    db: Session,
    ledger_id: int,
    category_id: int | None,
    currency: str,
    period_type: str,
    start_date: date,
    end_date: date | None,
    exclude_id: int | None = None,
) -> Budget | None:
    stmt = select(Budget).where(
        Budget.ledger_id == ledger_id,
        Budget.currency == currency,
        Budget.period_type == period_type,
        Budget.category_id.is_(None) if category_id is None else Budget.category_id == category_id,
    )
    if exclude_id is not None:
        stmt = stmt.where(Budget.id != exclude_id)
    if end_date is not None:
        stmt = stmt.where(Budget.start_date <= end_date)
    stmt = stmt.where(or_(Budget.end_date.is_(None), Budget.end_date >= start_date))
    return db.scalar(stmt.limit(1))


def create_budget(
    db: Session,
    ledger: Ledger,
    payload,
    user_id: int,
    category: Category | None,
) -> Budget:
    currency = payload.currency or ledger.base_currency
    start_date = payload.start_date or local_today(ledger.timezone)
    end_date = payload.end_date
    validate_period(ledger, payload.period_type, start_date, end_date)
    if _overlap_conflict(db, ledger.id, payload.category_id, currency, payload.period_type, start_date, end_date):
        raise conflict("已存在相同维度、周期重叠的预算", ErrCode.BUDGET_CONFLICT)
    key = dimension_key(ledger.id, payload.category_id, currency, payload.period_type, start_date, end_date)
    budget = Budget(
        ledger_id=ledger.id,
        category_id=payload.category_id,
        currency=currency,
        period_type=payload.period_type,
        amount=parse_amount(payload.amount, "预算金额"),
        start_date=start_date,
        end_date=end_date,
        warning_threshold=payload.warning_threshold,
        alert_enabled=payload.alert_enabled,
        dimension_key=key,
        created_by=user_id,
    )
    db.add(budget)
    return budget


def get_budget_checked(db: Session, ledger: Ledger, budget_id: int) -> Budget:
    b = db.get(Budget, budget_id)
    if b is None or b.ledger_id != ledger.id:
        raise not_found("预算不存在")
    return b


def update_budget(db: Session, ledger: Ledger, budget: Budget, data: dict, category_lookup) -> Budget:
    new_category_id = budget.category_id
    if "category_id" in data:
        new_category_id = data["category_id"]
        if new_category_id is not None:
            category_lookup(new_category_id)
    new_currency = data.get("currency") or budget.currency
    new_period = data.get("period_type") or budget.period_type
    new_amount = parse_amount(data["amount"], "预算金额") if data.get("amount") is not None else budget.amount
    new_start = data.get("start_date") or budget.start_date
    new_end = data["end_date"] if "end_date" in data else budget.end_date
    new_threshold = data.get("warning_threshold") if data.get("warning_threshold") is not None else budget.warning_threshold
    new_alert = data.get("alert_enabled") if data.get("alert_enabled") is not None else budget.alert_enabled
    validate_period(ledger, new_period, new_start, new_end)
    if _overlap_conflict(
        db, ledger.id, new_category_id, new_currency, new_period, new_start, new_end, exclude_id=budget.id
    ):
        raise conflict("已存在相同维度、周期重叠的预算", ErrCode.BUDGET_CONFLICT)
    budget.category_id = new_category_id
    budget.currency = new_currency
    budget.period_type = new_period
    budget.amount = new_amount
    budget.start_date = new_start
    budget.end_date = new_end
    budget.warning_threshold = new_threshold
    budget.alert_enabled = bool(new_alert)
    budget.dimension_key = dimension_key(ledger.id, new_category_id, new_currency, new_period, new_start, new_end)
    return budget


def spent_between(
    db: Session, ledger_id: int, currency: str, start_date: date, end_date: date,
    tz_name: str, category_id: int | None = None,
) -> tuple[Decimal, int]:
    """周期内预算已用金额：支出 - 退款（仅同币种；分类预算只看该分类）。"""
    start_utc = day_start_utc(start_date, tz_name)
    end_utc = day_start_utc(end_date + timedelta(days=1), tz_name)
    signed = case(
        (Transaction.type == "expense", Transaction.amount),
        else_=-Transaction.amount,
    )
    stmt = select(func.coalesce(func.sum(signed), 0), func.count(Transaction.id)).where(
        Transaction.ledger_id == ledger_id,
        Transaction.deleted_at.is_(None),
        Transaction.type.in_(("expense", "refund")),
        Transaction.currency == currency,
        Transaction.transaction_at >= start_utc,
        Transaction.transaction_at < end_utc,
    )
    if category_id is not None:
        stmt = stmt.where(Transaction.category_id == category_id)
    total, count = db.execute(stmt).one()
    return to_decimal(total), int(count)


def _status(usage: float, warning: int) -> tuple[str, float]:
    orange = math.ceil((warning + 100) / 2)
    if usage >= 100:
        return "exceeded", orange
    if usage >= orange:
        return "orange", orange
    if usage >= warning:
        return "yellow", orange
    return "normal", orange


def budget_progress(db: Session, ledger: Ledger, budget: Budget, target_date: date, category: Category | None = None) -> dict | None:
    period = resolve_period(budget, ledger, target_date)
    if period is None:
        return None
    ps, pe = period
    spent, count = spent_between(db, ledger.id, budget.currency, ps, pe, ledger.timezone, budget.category_id)
    amount = to_decimal(budget.amount)
    usage = compute_percent(spent, amount)
    status, orange = _status(usage, budget.warning_threshold)
    total_days = (pe - ps).days + 1
    elapsed_days = (target_date - ps).days + 1
    remaining_amount = amount - spent
    # 后续还剩几天（不含今天已过部分）：12-23 对 12-31 结束的周期 = 8 天
    remaining_days = max((pe - target_date).days, 0)
    daily_allowance = None
    if remaining_days > 0:
        # 剩余天数内平均每天还能花多少；已超支则为 0.00
        daily_allowance = fmt_money(max(remaining_amount, Decimal("0")) / Decimal(remaining_days))
    forecast = None
    if elapsed_days >= 1 and spent > 0:
        projected = (spent / Decimal(elapsed_days) * Decimal(total_days)).quantize(Decimal("0.000001"))
        forecast = {
            "projected_spent": fmt_money(projected),
            "projected_exceed": projected > amount,
            "projected_diff": fmt_money(projected - amount),
            "elapsed_days": elapsed_days,
            "total_days": total_days,
            "basis": "按当前周期已过天数的日均净支出线性推算，仅供参考",
        }
    return {
        "id": budget.id,
        "ledger_id": budget.ledger_id,
        "category_id": budget.category_id,
        "category_name": category.name if category else ("总预算" if budget.category_id is None else "未分类"),
        "currency": budget.currency,
        "period_type": budget.period_type,
        "amount": fmt_money(amount),
        "period_start": ps.isoformat(),
        "period_end": pe.isoformat(),
        "spent": fmt_money(max(spent, Decimal("0"))),
        "raw_spent": fmt_money(spent),
        "remaining": fmt_money(remaining_amount),
        "remaining_days": remaining_days,
        "daily_allowance": daily_allowance,
        "usage_percent": usage,
        "status": status,
        "warning_threshold": budget.warning_threshold,
        "orange_threshold": orange,
        "alert_enabled": bool(budget.alert_enabled),
        "elapsed_days": elapsed_days,
        "total_days": total_days,
        "transaction_count": count,
        "forecast": forecast,
    }


def budget_overview(db: Session, ledger: Ledger, target_date: date) -> dict:
    budgets = db.scalars(
        select(Budget).where(Budget.ledger_id == ledger.id).order_by(Budget.id.asc())
    ).all()
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.ledger_id == ledger.id)).all()}
    items = []
    for b in budgets:
        prog = budget_progress(db, ledger, b, target_date, cats.get(b.category_id))
        if prog is not None:
            items.append(prog)
    counts = {"normal": 0, "yellow": 0, "orange": 0, "exceeded": 0}
    for it in items:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    return {
        "date": target_date.isoformat(),
        "ledger_id": ledger.id,
        "items": items,
        "status_counts": counts,
    }


def notify_budget_thresholds(
    db: Session, ledger: Ledger, tx_dates: Iterable[date], currencies: Iterable[str], exclude_budget_ids: set[int] | None = None
) -> None:
    """在账单变更后检查受影响日期/币种的预算，跨越预警或超支阈值时写入通知（同周期同级别去重）。"""
    dates = sorted(set(tx_dates))
    curs = set(currencies)
    if not dates or not curs:
        return
    budgets = db.scalars(
        select(Budget).where(
            Budget.ledger_id == ledger.id,
            Budget.currency.in_(curs),
            Budget.alert_enabled.is_(True),
            Budget.start_date <= dates[-1],
            or_(Budget.end_date.is_(None), Budget.end_date >= dates[0]),
        )
    ).all()
    if not budgets:
        return
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.ledger_id == ledger.id)).all()}
    seen: set[tuple[int, date]] = set()
    for b in budgets:
        if exclude_budget_ids and b.id in exclude_budget_ids:
            continue
        for d in dates:
            period = resolve_period(b, ledger, d)
            if period is None:
                continue
            if (b.id, period[0]) in seen:
                continue
            seen.add((b.id, period[0]))
            spent, _ = spent_between(db, ledger.id, b.currency, period[0], period[1], ledger.timezone, b.category_id)
            amount = to_decimal(b.amount)
            if amount <= 0:
                continue
            usage = compute_percent(spent, amount)
            if usage < b.warning_threshold:
                continue
            tier = "exceeded" if usage >= 100 else "warning"
            label = f"{cats[b.category_id].name if b.category_id in cats else '总预算'}预算"
            if tier == "exceeded":
                title = f"预算超支：{label}"
                content = (
                    f"账本「{ledger.name}」{period[0].isoformat()} 至 {period[1].isoformat()} 的{label}"
                    f"已支出 {spent:.2f} {b.currency}，超过预算 {amount:.2f} {b.currency}（使用率 {usage:.1f}%）。"
                )
                ntype = "budget_exceeded"
            else:
                title = f"预算预警：{label}"
                content = (
                    f"账本「{ledger.name}」{period[0].isoformat()} 至 {period[1].isoformat()} 的{label}"
                    f"已使用 {usage:.1f}%（{spent:.2f}/{amount:.2f} {b.currency}），请注意控制支出。"
                )
                ntype = "budget_warning"
            recipients = {b.created_by, ledger.owner_id}
            for uid in recipients:
                add_notification(
                    db,
                    uid,
                    ntype,
                    title,
                    content,
                    ledger_id=ledger.id,
                    dedupe_key=f"budget:{b.id}:{period[0].isoformat()}:{tier}",
                )
            db.flush()
