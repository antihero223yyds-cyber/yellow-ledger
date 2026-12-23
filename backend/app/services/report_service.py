"""AI 周报 / 月报：先由统计服务生成结构化事实，再生成文字总结。"""
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.timeutil import local_date_of, local_today, period_bounds, utcnow
from app.models import AiConversation, AiMessage, Category, Ledger, Transaction, User
from app.schemas import ReportIn
from app.services import budget_service, settings_service, stats_service
from app.services.llm_provider import chat_text, is_configured as llm_is_configured
from app.services.money import fmt_money, to_decimal, to_float
from app.services.permissions import get_ledger, require_member

ZERO = Decimal("0")


def _delta(cur: str, prev: str) -> dict:
    c, p = to_decimal(cur), to_decimal(prev)
    d = c - p
    return {
        "current": cur,
        "previous": prev,
        "delta": fmt_money(d),
        "delta_percent": round(to_float(d / abs(p) * Decimal(100), 2), 2) if p != 0 else None,
    }


def _template(facts: dict) -> str:
    ov = facts["overview"]
    cur = facts["currency"]
    lines = [f"【{facts['label']}】{facts['start_date']} 至 {facts['end_date']}"]
    lines.append(
        f"1. 收支总览：收入 {ov['income']} {cur}，支出 {ov['expense']} {cur}，退款 {ov['refund']} {cur}，"
        f"净支出 {ov['net_expense']} {cur}，结余 {ov['balance']} {cur}，共 {ov['transaction_count']} 笔。"
    )
    top = facts["top_expense_categories"][:3]
    if top:
        lines.append(
            "2. 主要支出：" + "；".join(f"{i['category_name']} {i['amount']} {cur}（{i['share_percent']}%）" for i in top) + "。"
        )
    else:
        lines.append("2. 主要支出：本周期暂无支出记录。")
    d = facts["deltas"]["net_expense"]
    if d["delta_percent"] is None:
        cmp_txt = f"上期净支出 {d['previous']} {cur}，本周期 {d['current']} {cur}。"
    else:
        word = "增加" if float(d["delta"]) > 0 else ("减少" if float(d["delta"]) < 0 else "持平")
        cmp_txt = f"净支出 {d['current']} {cur}，较上周期 {d['previous']} {cur} {word} {abs(float(d['delta_percent']))}%。"
    lines.append(f"3. 上期对比：{cmp_txt}")
    budgets = facts["budgets"]
    if budgets:
        btxt = "；".join(
            f"{b['category_name']}已用 {b['usage_percent']}%（{b['spent']}/{b['amount']} {b['currency']}，{b['status']}）"
            for b in budgets
        )
        lines.append(f"4. 预算执行：{btxt}。")
    else:
        lines.append("4. 预算执行：当前没有生效中的预算。")
    if facts["unusual_categories"]:
        utxt = "；".join(
            f"{u['category_name']} {u['previous']} → {u['current']} {cur}" for u in facts["unusual_categories"][:3]
        )
        lines.append(f"5. 变化较大分类：{utxt}。")
    if facts["missing_rates"]:
        lines.append("注：部分币种缺少汇率，未计入以上合计：" + "、".join(
            f"{m['base']}→{m['quote']}" for m in facts["missing_rates"]
        ) + "。")
    # 简单的规则化建议
    tips = []
    exceeded = [b for b in budgets if b["status"] == "exceeded"]
    if exceeded:
        tips.append(f"「{exceeded[0]['category_name']}」已超出预算，建议下周期适当压缩该项支出。")
    if facts["unusual_categories"]:
        u = facts["unusual_categories"][0]
        tips.append(f"「{u['category_name']}」支出增长明显，可以回顾是否有一次性大额消费。")
    if not tips:
        tips.append("整体支出平稳，继续保持记账习惯即可。")
    lines.append("建议：" + " ".join(tips))
    return "\n".join(lines)


def generate_report(db: Session, user: User, payload: ReportIn) -> dict:
    ledger = get_ledger(db, payload.ledger_id)
    require_member(db, ledger, user)
    today = local_today(ledger.timezone)
    ref = payload.reference_date or today
    ws = ledger.week_start_day
    if payload.period == "week":
        start, end = period_bounds("week", ref, ws)
        prev_start, prev_end = start - timedelta(days=7), start - timedelta(days=1)
        label = "周报"
    else:
        start, end = period_bounds("month", ref, ws)
        prev_end = start - timedelta(days=1)
        prev_start, _ = period_bounds("month", prev_end, ws)
        label = "月报"

    ov = stats_service.overview(db, ledger, start, end)
    prev_ov = stats_service.overview(db, ledger, prev_start, prev_end)
    cats = stats_service.by_category(db, ledger, start, end, "expense")
    prev_cats = stats_service.by_category(db, ledger, prev_start, prev_end, "expense")
    inc_cats = stats_service.by_category(db, ledger, start, end, "income")
    prev_map = {i["category_name"]: i for i in prev_cats["items"]}
    unusual = []
    for i in cats["items"]:
        p = prev_map.get(i["category_name"])
        cur_v = to_decimal(i["amount"])
        if p is None or cur_v <= 0:
            continue
        pv = to_decimal(p["amount"])
        if pv > 0 and cur_v >= pv * Decimal("1.5") and cur_v - pv >= Decimal("50"):
            unusual.append(
                {
                    "category_name": i["category_name"],
                    "previous": p["amount"],
                    "current": i["amount"],
                    "delta_percent": round(to_float((cur_v - pv) / pv * Decimal(100), 2), 2),
                }
            )
    unusual.sort(key=lambda x: abs(float(x["delta_percent"])), reverse=True)

    budget_target = min(max(ref, start), today) if ref <= today else today
    budget_ov = budget_service.budget_overview(db, ledger, budget_target)
    budgets = [
        {
            "category_name": b["category_name"],
            "currency": b["currency"],
            "amount": b["amount"],
            "spent": b["spent"],
            "remaining": b["remaining"],
            "usage_percent": b["usage_percent"],
            "status": b["status"],
            "period_start": b["period_start"],
            "period_end": b["period_end"],
        }
        for b in budget_ov["items"]
        if date.fromisoformat(b["period_end"]) >= start and date.fromisoformat(b["period_start"]) <= end
    ]

    # 本期最大单笔支出
    from app.core.timeutil import range_bounds_utc

    s_utc, e_utc = range_bounds_utc(start, end, ledger.timezone)
    biggest = db.scalar(
        select(Transaction)
        .where(
            Transaction.ledger_id == ledger.id,
            Transaction.deleted_at.is_(None),
            Transaction.type == "expense",
            Transaction.transaction_at >= s_utc,
            Transaction.transaction_at < e_utc,
        )
        .order_by(Transaction.amount.desc(), Transaction.id.asc())
        .limit(1)
    )
    biggest_out = None
    if biggest is not None:
        cat = db.get(Category, biggest.category_id) if biggest.category_id else None
        biggest_out = {
            "amount": fmt_money(biggest.amount),
            "currency": biggest.currency,
            "note": biggest.note or "",
            "category_name": cat.name if cat else "未分类",
            "date": local_date_of(biggest.transaction_at, ledger.timezone).isoformat(),
        }

    facts = {
        "ledger": ledger.name,
        "label": label,
        "period": payload.period,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "previous_start_date": prev_start.isoformat(),
        "previous_end_date": prev_end.isoformat(),
        "currency": ov["currency"],
        "overview": {
            "income": ov["income"],
            "expense": ov["expense"],
            "refund": ov["refund"],
            "net_expense": ov["net_expense"],
            "balance": ov["balance"],
            "transaction_count": ov["transaction_count"],
        },
        "previous_overview": {
            "income": prev_ov["income"],
            "expense": prev_ov["expense"],
            "refund": prev_ov["refund"],
            "net_expense": prev_ov["net_expense"],
            "balance": prev_ov["balance"],
            "transaction_count": prev_ov["transaction_count"],
        },
        "deltas": {
            k: _delta(ov[k], prev_ov[k]) for k in ("income", "expense", "refund", "net_expense", "balance")
        },
        "top_expense_categories": cats["items"][:5],
        "top_income_categories": inc_cats["items"][:3],
        "unusual_categories": unusual[:5],
        "budgets": budgets,
        "biggest_expense": biggest_out,
        "highest_expense_day": ov["highest_expense_day"],
        "missing_rates": ov["missing_rates"],
        "unconverted": ov["unconverted"],
    }

    narrative = None
    generated_by = "template"
    if llm_is_configured(db) and settings_service.get_setting(db, "ai_enabled", True):
        system = (
            "你是记账应用「小黄账」的财务分析师。请根据给定的结构化事实，写一份简洁的中文消费总结（分点，200-350 字），"
            "必须包含：收支总览、主要支出分类、与上期对比、预算执行情况、1-2 条消费建议。"
            "只能使用事实中的数字，不得编造或修改金额；如事实中存在 missing_rates 或预测为空，要说明限制。"
        )
        import json

        text, err = chat_text(system, json.dumps(facts, ensure_ascii=False), db=db)
        if text and text.strip():
            narrative = text.strip()
            generated_by = "llm"
    if narrative is None:
        narrative = _template(facts)

    conv = AiConversation(
        user_id=user.id,
        ledger_id=ledger.id,
        conversation_type="report",
        title=f"{ledger.name} {label}（{start.isoformat()}）"[:120],
    )
    db.add(conv)
    db.flush()
    db.add(AiMessage(
        conversation_id=conv.id, role="assistant", content=narrative, facts={"report": facts},
        generated_by=generated_by,
    ))
    conv.updated_at = utcnow()
    db.commit()
    db.refresh(conv)
    return {
        "conversation_id": conv.id,
        "period": payload.period,
        "label": label,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "currency": ov["currency"],
        "facts": facts,
        "report": narrative,
        "generated_by": generated_by,
    }
