"""统计口径：净支出 = 支出 - 退款；结余 = 收入 - 净支出。

- 所有统计基于未删除账单；
- 统计币种默认账本本位币，其他币种使用明确汇率快照换算并随结果返回；
- 汇率缺失的币种不参与合计，单独以原币种展示，绝不假设汇率为 1；
- 币种之间不做三角换算。
"""
from collections import OrderedDict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import bad_request
from app.core.timeutil import (
    add_months,
    iter_days,
    iter_months,
    local_date_of,
    local_today,
    period_bounds,
    range_bounds_utc,
)
from app.models import Category, Ledger, LedgerMember, Transaction, User
from app.services.money import compute_percent, fmt_money, to_decimal, to_float
from app.services.rate_service import convert_amount, get_rate_snapshot, snapshot_public

ZERO = Decimal("0")
MAX_RANGE_DAYS = 3660


def _target(ledger: Ledger, currency: str | None) -> str:
    if not currency:
        return ledger.base_currency
    c = currency.strip().upper()
    if c not in settings.supported_currencies:
        raise bad_request(f"不支持的统计币种：{currency}")
    return c


def default_range(ledger: Ledger, start_date: date | None, end_date: date | None) -> tuple[date, date]:
    today = local_today(ledger.timezone)
    end = end_date or today
    start = start_date or end.replace(day=1)
    if start > end:
        raise bad_request("开始日期不能晚于结束日期")
    if (end - start).days > MAX_RANGE_DAYS:
        raise bad_request("统计区间不能超过 10 年")
    return start, end


def _load_txs(db: Session, ledger: Ledger, start: date, end: date, created_by: int | None = None) -> list[Transaction]:
    s, e = range_bounds_utc(start, end, ledger.timezone)
    stmt = select(Transaction).where(
        Transaction.ledger_id == ledger.id,
        Transaction.deleted_at.is_(None),
        Transaction.transaction_at >= s,
        Transaction.transaction_at < e,
    )
    if created_by is not None:
        stmt = stmt.where(Transaction.created_by == created_by)
    return list(db.scalars(stmt.order_by(Transaction.transaction_at.asc(), Transaction.id.asc())).all())


def _prepare(db: Session, ledger: Ledger, txs: list[Transaction], target: str):
    cache: dict[str, dict | None] = {}
    rows = []
    for tx in txs:
        cur = tx.currency
        if cur not in cache:
            cache[cur] = get_rate_snapshot(db, cur, target)
        snap = cache[cur]
        conv = convert_amount(tx.amount, snap) if snap is not None else None
        rows.append(
            {
                "tx": tx,
                "date": local_date_of(tx.transaction_at, ledger.timezone),
                "currency": cur,
                "conv": conv,
                "snapshot": snap,
            }
        )
    return rows, cache


def _raw_metrics(rows: list[dict]) -> dict:
    income = expense = refund = ZERO
    count = 0
    for r in rows:
        if r["conv"] is None:
            continue
        count += 1
        t = r["tx"].type
        if t == "income":
            income += r["conv"]
        elif t == "expense":
            expense += r["conv"]
        elif t == "refund":
            refund += r["conv"]
    net = expense - refund
    return {
        "income": income,
        "expense": expense,
        "refund": refund,
        "net_expense": net,
        "balance": income - net,
        "transaction_count": count,
    }


def _fmt_metrics(raw: dict) -> dict:
    return {
        "income": fmt_money(raw["income"]),
        "expense": fmt_money(raw["expense"]),
        "refund": fmt_money(raw["refund"]),
        "net_expense": fmt_money(raw["net_expense"]),
        "balance": fmt_money(raw["balance"]),
        "transaction_count": raw["transaction_count"],
    }


def _snapshots(cache: dict[str, dict | None], target: str) -> list[dict]:
    out = []
    for cur, snap in cache.items():
        if cur == target or snap is None:
            continue
        out.append(snapshot_public(snap))
    return out


def _missing(cache: dict[str, dict | None], target: str) -> list[dict]:
    return [{"base": cur, "quote": target} for cur, snap in cache.items() if cur != target and snap is None]


def _raw_by_currency(rows: list[dict]) -> dict[str, dict]:
    groups: dict[str, dict] = {}
    for r in rows:
        cur = r["currency"]
        g = groups.setdefault(cur, {"income": ZERO, "expense": ZERO, "refund": ZERO, "count": 0})
        t = r["tx"].type
        if t == "income":
            g["income"] += to_decimal(r["tx"].amount)
        elif t == "expense":
            g["expense"] += to_decimal(r["tx"].amount)
        elif t == "refund":
            g["refund"] += to_decimal(r["tx"].amount)
        g["count"] += 1
    out = {}
    for cur, g in groups.items():
        net = g["expense"] - g["refund"]
        out[cur] = {
            "income": fmt_money(g["income"]),
            "expense": fmt_money(g["expense"]),
            "refund": fmt_money(g["refund"]),
            "net_expense": fmt_money(net),
            "balance": fmt_money(g["income"] - net),
            "count": g["count"],
        }
    return out


def _unconverted(rows: list[dict], cache: dict[str, dict | None], target: str) -> list[dict]:
    groups: dict[str, dict] = {}
    for r in rows:
        if r["currency"] == target or cache.get(r["currency"]) is not None:
            continue
        g = groups.setdefault(r["currency"], {"currency": r["currency"], "income": ZERO, "expense": ZERO, "refund": ZERO, "count": 0})
        t = r["tx"].type
        if t == "income":
            g["income"] += to_decimal(r["tx"].amount)
        elif t == "expense":
            g["expense"] += to_decimal(r["tx"].amount)
        elif t == "refund":
            g["refund"] += to_decimal(r["tx"].amount)
        g["count"] += 1
    out = []
    for g in groups.values():
        net = g["expense"] - g["refund"]
        out.append(
            {
                "currency": g["currency"],
                "income": fmt_money(g["income"]),
                "expense": fmt_money(g["expense"]),
                "refund": fmt_money(g["refund"]),
                "net_expense": fmt_money(net),
                "count": g["count"],
            }
        )
    return out


def _daily_raw(rows: list[dict]) -> dict[date, dict]:
    days: dict[date, dict] = {}
    for r in rows:
        d = r["date"]
        bucket = days.setdefault(d, {"expense": ZERO, "income": ZERO, "refund": ZERO, "count": 0})
        if r["conv"] is None:
            continue
        t = r["tx"].type
        if t == "expense":
            bucket["expense"] += r["conv"]
        elif t == "income":
            bucket["income"] += r["conv"]
        elif t == "refund":
            bucket["refund"] += r["conv"]
        bucket["count"] += 1
    return days


def _top_category(rows: list[dict], cats: dict[int, Category]):
    groups: dict[int | None, dict] = {}
    for r in rows:
        if r["conv"] is None or r["tx"].type == "income":
            continue
        g = groups.setdefault(r["tx"].category_id, {"amount": ZERO, "count": 0})
        if r["tx"].type == "expense":
            g["amount"] += r["conv"]
        else:
            g["amount"] -= r["conv"]
        g["count"] += 1
    if not groups:
        return None
    cid, g = max(groups.items(), key=lambda kv: kv[1]["amount"])
    c = cats.get(cid) if cid is not None else None
    return {
        "category_id": cid,
        "category_name": c.name if c else "未分类",
        "amount": fmt_money(max(g["amount"], ZERO)),
        "count": g["count"],
    }


def overview(db: Session, ledger: Ledger, start_date: date | None, end_date: date | None, currency: str | None = None) -> dict:
    start, end = default_range(ledger, start_date, end_date)
    target = _target(ledger, currency)
    txs = _load_txs(db, ledger, start, end)
    rows, cache = _prepare(db, ledger, txs, target)
    raw = _raw_metrics(rows)
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.ledger_id == ledger.id)).all()}
    days = (end - start).days + 1
    daily = _daily_raw(rows)
    highest = None
    if daily:
        d, g = max(daily.items(), key=lambda kv: kv[1]["expense"])
        if g["expense"] > 0:
            highest = {"date": d.isoformat(), "amount": fmt_money(g["expense"])}
    avg = (raw["net_expense"] / Decimal(days)) if days else ZERO
    return {
        "ledger_id": ledger.id,
        "currency": target,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "days": days,
        **_fmt_metrics(raw),
        "avg_daily_net_expense": fmt_money(avg),
        "highest_expense_day": highest,
        "top_expense_category": _top_category(rows, cats),
        "by_currency": _raw_by_currency(rows),
        "unconverted": _unconverted(rows, cache, target),
        "missing_rates": _missing(cache, target),
        "exchange_rate_snapshots": _snapshots(cache, target),
    }


def _bucket_ranges(ledger: Ledger, start: date, end: date, granularity: str) -> "OrderedDict[date, tuple[date, date]]":
    buckets: OrderedDict[date, tuple[date, date]] = OrderedDict()
    if granularity == "day":
        if (end - start).days > 366:
            raise bad_request("按日统计的区间不能超过 366 天")
        for d in iter_days(start, end):
            buckets[d] = (d, d)
    elif granularity == "week":
        cur = period_bounds("week", start, ledger.week_start_day)[0]
        while cur <= end:
            pe = cur + timedelta(days=6)
            buckets[cur] = (cur, pe)
            cur += timedelta(days=7)
    elif granularity == "month":
        for ms, me in iter_months(start, end):
            buckets[ms.replace(day=1)] = (ms, me)
    else:
        raise bad_request("granularity 仅支持 day / week / month")
    return buckets


def _label(granularity: str, bs: date, be: date) -> str:
    if granularity == "day":
        return bs.strftime("%m-%d")
    if granularity == "week":
        return f"{bs.strftime('%m-%d')}~{be.strftime('%m-%d')}"
    return bs.strftime("%Y-%m")


def series(db: Session, ledger: Ledger, start_date: date | None, end_date: date | None, granularity: str, currency: str | None = None) -> dict:
    start, end = default_range(ledger, start_date, end_date)
    target = _target(ledger, currency)
    buckets = _bucket_ranges(ledger, start, end, granularity)
    data = {k: {"income": ZERO, "expense": ZERO, "refund": ZERO, "count": 0} for k in buckets}
    txs = _load_txs(db, ledger, start, end)
    rows, cache = _prepare(db, ledger, txs, target)
    skipped = 0
    for r in rows:
        key = period_bounds(granularity, r["date"], ledger.week_start_day)[0]
        if key not in data:
            continue
        if r["conv"] is None:
            skipped += 1
            continue
        t = r["tx"].type
        if t == "income":
            data[key]["income"] += r["conv"]
        elif t == "expense":
            data[key]["expense"] += r["conv"]
        elif t == "refund":
            data[key]["refund"] += r["conv"]
        data[key]["count"] += 1
    points = []
    for key, (bs, be) in buckets.items():
        g = data[key]
        net = g["expense"] - g["refund"]
        points.append(
            {
                "key": key.isoformat(),
                "label": _label(granularity, bs, be),
                "start_date": bs.isoformat(),
                "end_date": be.isoformat(),
                "income": fmt_money(g["income"]),
                "expense": fmt_money(g["expense"]),
                "refund": fmt_money(g["refund"]),
                "net_expense": fmt_money(net),
                "count": g["count"],
            }
        )
    return {
        "ledger_id": ledger.id,
        "currency": target,
        "granularity": granularity,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "points": points,
        "unconverted_count": skipped,
        "missing_rates": _missing(cache, target),
        "exchange_rate_snapshots": _snapshots(cache, target),
    }


def by_category(db: Session, ledger: Ledger, start_date: date | None, end_date: date | None, tx_type: str = "expense", currency: str | None = None) -> dict:
    if tx_type not in ("expense", "income"):
        raise bad_request("type 仅支持 expense / income")
    start, end = default_range(ledger, start_date, end_date)
    target = _target(ledger, currency)
    txs = _load_txs(db, ledger, start, end)
    rows, cache = _prepare(db, ledger, txs, target)
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.ledger_id == ledger.id)).all()}
    groups: dict[int | None, dict] = {}
    skipped = 0
    for r in rows:
        t = r["tx"].type
        if tx_type == "expense":
            if t not in ("expense", "refund"):
                continue
        elif t != "income":
            continue
        if r["conv"] is None:
            skipped += 1
            continue
        g = groups.setdefault(r["tx"].category_id, {"amount": ZERO, "count": 0, "expense": ZERO, "refund": ZERO})
        g["count"] += 1
        if t == "expense":
            g["amount"] += r["conv"]
            g["expense"] += r["conv"]
        elif t == "refund":
            g["amount"] -= r["conv"]
            g["refund"] += r["conv"]
        else:
            g["amount"] += r["conv"]
            g["expense"] += r["conv"]
    total = sum((g["amount"] for g in groups.values()), ZERO)
    items = []
    for cid, g in groups.items():
        if g["amount"] == 0 and g["expense"] == 0 and g["refund"] == 0:
            continue
        c = cats.get(cid) if cid is not None else None
        items.append(
            {
                "category_id": cid,
                "category_name": c.name if c else "未分类",
                "icon": c.icon if c else "MoreFilled",
                "color": c.color if c else "#94A3B8",
                "amount": fmt_money(g["amount"]),
                "share_percent": compute_percent(g["amount"], total) if total > 0 else 0.0,
                "count": g["count"],
            }
        )
    items.sort(key=lambda x: Decimal(x["amount"]), reverse=True)
    return {
        "ledger_id": ledger.id,
        "currency": target,
        "type": tx_type,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "total": fmt_money(total),
        "items": items,
        "unconverted_count": skipped,
        "missing_rates": _missing(cache, target),
    }


def comparison(
    db: Session,
    ledger: Ledger,
    period_type: str,
    start_date: date | None = None,
    end_date: date | None = None,
    currency: str | None = None,
) -> dict:
    today = local_today(ledger.timezone)
    if period_type == "week":
        end = end_date or today
        cs, ce = period_bounds("week", end, ledger.week_start_day)
        ps, pe = cs - timedelta(days=7), cs - timedelta(days=1)
    elif period_type == "month":
        end = end_date or today
        cs, ce = period_bounds("month", end)
        prev_last = cs - timedelta(days=1)
        ps, pe = period_bounds("month", prev_last)
    elif period_type == "year":
        end = end_date or today
        cs, ce = date(end.year, 1, 1), date(end.year, 12, 31)
        ps, pe = date(end.year - 1, 1, 1), date(end.year - 1, 12, 31)
    elif period_type == "custom":
        if start_date is None or end_date is None:
            raise bad_request("自定义对比需要 start_date 与 end_date")
        if start_date > end_date:
            raise bad_request("开始日期不能晚于结束日期")
        if (end_date - start_date).days > MAX_RANGE_DAYS:
            raise bad_request("统计区间不能超过 10 年")
        cs, ce = start_date, end_date
        length = (ce - cs).days + 1
        pe = cs - timedelta(days=1)
        ps = pe - timedelta(days=length - 1)
    else:
        raise bad_request("period_type 仅支持 week / month / year / custom")
    target = _target(ledger, currency)
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.ledger_id == ledger.id)).all()}

    def calc(s: date, e: date):
        rows, cache = _prepare(db, ledger, _load_txs(db, ledger, s, e), target)
        raw = _raw_metrics(rows)
        cat_amounts: dict[int | None, Decimal] = {}
        for r in rows:
            if r["conv"] is None or r["tx"].type == "income":
                continue
            cat_amounts[r["tx"].category_id] = cat_amounts.get(r["tx"].category_id, ZERO) + (
                r["conv"] if r["tx"].type == "expense" else -r["conv"]
            )
        return raw, cat_amounts, cache

    cur_raw, cur_cats, cur_cache = calc(cs, ce)
    prev_raw, prev_cats, prev_cache = calc(ps, pe)
    deltas = {}
    for key in ("income", "expense", "refund", "net_expense", "balance"):
        c, p = cur_raw[key], prev_raw[key]
        delta = c - p
        deltas[key] = {
            "current": fmt_money(c),
            "previous": fmt_money(p),
            "delta": fmt_money(delta),
            "delta_percent": round(to_float(delta / abs(p) * Decimal(100), 2), 2) if p != 0 else None,
            "direction": "up" if delta > 0 else ("down" if delta < 0 else "flat"),
        }
    cat_deltas = []
    for cid in set(cur_cats) | set(prev_cats):
        c = cur_cats.get(cid, ZERO)
        p = prev_cats.get(cid, ZERO)
        if c == 0 and p == 0:
            continue
        cat = cats.get(cid) if cid is not None else None
        delta = c - p
        cat_deltas.append(
            {
                "category_id": cid,
                "category_name": cat.name if cat else "未分类",
                "current": fmt_money(c),
                "previous": fmt_money(p),
                "delta": fmt_money(delta),
                "delta_percent": round(to_float(delta / abs(p) * Decimal(100), 2), 2) if p != 0 else None,
            }
        )
    cat_deltas.sort(key=lambda x: abs(Decimal(x["delta"])), reverse=True)

    def block(s: date, e: date, raw: dict, cache: dict):
        return {"start_date": s.isoformat(), "end_date": e.isoformat(), **_fmt_metrics(raw),
                "missing_rates": _missing(cache, target), "exchange_rate_snapshots": _snapshots(cache, target)}

    all_cache = {**prev_cache, **cur_cache}
    return {
        "ledger_id": ledger.id,
        "currency": target,
        "period_type": period_type,
        "current": block(cs, ce, cur_raw, cur_cache),
        "previous": block(ps, pe, prev_raw, prev_cache),
        "deltas": deltas,
        "category_deltas": cat_deltas[:10],
        "missing_rates": _missing(all_cache, target),
        "exchange_rate_snapshots": _snapshots(all_cache, target),
    }


def by_member(db: Session, ledger: Ledger, start_date: date | None, end_date: date | None, currency: str | None = None) -> dict:
    start, end = default_range(ledger, start_date, end_date)
    target = _target(ledger, currency)
    txs = _load_txs(db, ledger, start, end)
    rows, cache = _prepare(db, ledger, txs, target)
    stats: dict[int, dict] = {}
    skipped = 0
    for r in rows:
        if r["conv"] is None:
            skipped += 1
            continue
        g = stats.setdefault(r["tx"].created_by, {"income": ZERO, "expense": ZERO, "refund": ZERO, "count": 0})
        t = r["tx"].type
        g["count"] += 1
        if t == "income":
            g["income"] += r["conv"]
        elif t == "expense":
            g["expense"] += r["conv"]
        elif t == "refund":
            g["refund"] += r["conv"]
    members = db.execute(
        select(LedgerMember, User)
        .join(User, User.id == LedgerMember.user_id)
        .where(LedgerMember.ledger_id == ledger.id)
        .order_by(LedgerMember.id.asc())
    ).all()
    items = []
    for m, u in members:
        g = stats.get(u.id, {"income": ZERO, "expense": ZERO, "refund": ZERO, "count": 0})
        net = g["expense"] - g["refund"]
        items.append(
            {
                "user_id": u.id,
                "username": u.username,
                "avatar_url": u.avatar_url,
                "role": m.role,
                "income": fmt_money(g["income"]),
                "expense": fmt_money(g["expense"]),
                "refund": fmt_money(g["refund"]),
                "net_expense": fmt_money(net),
                "balance": fmt_money(g["income"] - net),
                "count": g["count"],
            }
        )
    items.sort(key=lambda x: Decimal(x["net_expense"]), reverse=True)
    return {
        "ledger_id": ledger.id,
        "currency": target,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "items": items,
        "unconverted_count": skipped,
        "missing_rates": _missing(cache, target),
        "exchange_rate_snapshots": _snapshots(cache, target),
    }
