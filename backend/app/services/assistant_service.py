"""AI 财务助手：受控查询 -> 结构化事实 -> 模板或大模型润色。绝不让模型直接生成/执行 SQL。"""
import json
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import bad_request, forbidden, not_found
from app.core.timeutil import iso_z, local_today, period_bounds, utcnow
from app.models import AiConversation, AiMessage, Category, Ledger, User
from app.schemas import AssistantChatIn
from app.services import budget_service, settings_service, stats_service
from app.services.category_data import EXPENSE_KEYWORDS, INCOME_KEYWORDS
from app.services.llm_provider import chat_text, is_configured as llm_is_configured
from app.services.permissions import require_member
from app.services.serializers import conversation_out, message_out


def _range_from_text(text: str, today: date, ws: int) -> tuple[date, date, str, str]:
    """返回 (start, end, label, kind)；kind 用于对比周期 week/month/year。"""
    if "今天" in text or "今日" in text:
        return today, today, "今天", "day"
    if "昨天" in text or "昨日" in text:
        d = today - timedelta(days=1)
        return d, d, "昨天", "day"
    if any(k in text for k in ("本周", "这周", "本星期", "这个星期")):
        s, e = period_bounds("week", today, ws)
        return s, e, "本周", "week"
    if "上周" in text:
        s, e = period_bounds("week", today - timedelta(days=7), ws)
        return s, e, "上周", "week"
    if any(k in text for k in ("上个月", "上月")):
        s, e = period_bounds("month", today - timedelta(days=1) if today.day == 1 else today.replace(day=1) - timedelta(days=1))
        return s, e, "上月", "month"
    if any(k in text for k in ("本月", "这个月", "这月")):
        s, e = period_bounds("month", today)
        return s, e, "本月", "month"
    if any(k in text for k in ("今年", "本年")):
        s, e = date(today.year, 1, 1), date(today.year, 12, 31)
        return s, today, "今年", "year"
    if "去年" in text:
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31), "去年", "year"
    if any(k in text for k in ("最近7天", "近7天", "过去7天", "最近一周", "近一周")):
        return today - timedelta(days=6), today, "最近 7 天", "week"
    if any(k in text for k in ("最近30天", "近30天", "过去30天", "最近一个月", "近一个月")):
        return today - timedelta(days=29), today, "最近 30 天", "month"
    s, e = period_bounds("month", today)
    return s, today, "本月", "month"


def _detect_category(text: str, cats: list[Category]) -> Category | None:
    by_name = {c.name: c for c in cats if c.is_active}
    for name in sorted(by_name, key=len, reverse=True):
        if name in text and name != "其他":
            return by_name[name]
    for mapping in (EXPENSE_KEYWORDS, INCOME_KEYWORDS):
        for cat_name, words in mapping.items():
            for w in words.split():
                if len(w) >= 2 and w in text and cat_name in by_name:
                    if w in ("花", "吃", "喝", "玩", "买", "交", "付", "餐", "饭"):
                        continue
                    return by_name[cat_name]
    return None


def _amt(value: str, currency: str) -> str:
    return f"¥{value}" if currency == "CNY" else f"{currency} {value}"


def _pct(v) -> str:
    return f"{v:.1f}%"


def _budget_label(b: dict) -> str:
    return b["category_name"]


def _budget_allowance_suffix(b: dict, cur: str) -> str:
    """预算条目附带的剩余天数 / 每天可花额度说明。"""
    days = b.get("remaining_days")
    daily = b.get("daily_allowance")
    if days is None:
        return ""
    if days <= 0:
        return f"；本周期今天（{b['period_end']}）结束，无后续每日额度"
    try:
        remaining = float(b.get("remaining") or 0)
    except (TypeError, ValueError):
        remaining = 0.0
    if remaining <= 0:
        return f"；预算已用完或超支，后续 {days} 天每天可花约 {_amt('0', cur)}"
    if daily is None:
        return f"；周期还剩 {days} 天"
    return f"；按周期剩余 {days} 天（截至 {b['period_end']}）平均，之后每天最多可花约 {_amt(daily, cur)}"


def _answer_budget(ledger: Ledger, items: list[dict], category: Category | None, text: str,
                   focus_allowance: bool = False) -> tuple[dict, str]:
    target = category.name if category is not None else None
    if target:
        items = [i for i in items if i["category_name"] == target]
    facts = {
        "query": "budget_allowance" if focus_allowance else "budget_remaining",
        "ledger": ledger.name,
        "date": None,
        "category_filter": target,
        "currency": ledger.base_currency,
        "budgets": items,
    }
    if not items:
        msg = (
            f"没有找到「{target}」当前生效中的预算。可以在预算管理中为该分类设置预算。"
            if target
            else "当前没有生效中的预算。可以在预算管理中按日、周、月或自定义周期设置总预算或分类预算。"
        )
        return facts, msg
    lines = []
    if focus_allowance:
        lines.append("按预算周期剩余天数折算（不含已经过去的日期）：")
    for b in items:
        cur = b["currency"]
        status_cn = {"normal": "正常", "yellow": "接近上限", "orange": "预警", "exceeded": "已超支"}.get(b["status"], b["status"])
        lines.append(
            f"{b['category_name']}：预算 {_amt(b['amount'], cur)}，已用 {_amt(b['spent'], cur)}（{_pct(b['usage_percent'])}），"
            f"剩余 {_amt(b['remaining'], cur)}，状态：{status_cn}（周期 {b['period_start']} 至 {b['period_end']}）"
            f"{_budget_allowance_suffix(b, cur)}。"
        )
    return facts, "\n".join(lines)


def _answer_forecast(ledger: Ledger, items: list[dict], category: Category | None) -> tuple[dict, str]:
    if category is not None:
        items = [i for i in items if i["category_name"] == category.name]
    facts = {
        "query": "budget_forecast",
        "ledger": ledger.name,
        "category_filter": category.name if category else None,
        "budgets": [
            {
                "category_name": b["category_name"],
                "currency": b["currency"],
                "amount": b["amount"],
                "spent": b["spent"],
                "remaining": b["remaining"],
                "period_start": b["period_start"],
                "period_end": b["period_end"],
                "elapsed_days": b["elapsed_days"],
                "total_days": b["total_days"],
                "remaining_days": b.get("remaining_days"),
                "daily_allowance": b.get("daily_allowance"),
                "forecast": b["forecast"],
            }
            for b in items
        ],
    }
    if not items:
        return facts, "当前没有生效中的预算，暂时无法按预算给出支出预测。你可以先设置预算。"
    lines = []
    for b in items:
        f = b["forecast"]
        cur = b["currency"]
        if f is None:
            lines.append(f"{b['category_name']}：周期刚开始或暂无有效消费数据，暂不给出预测。")
            continue
        remark = "可能超出预算" if f["projected_exceed"] else "预计仍在预算内"
        extra = _budget_allowance_suffix(b, cur)
        lines.append(
            f"{b['category_name']}：按目前已过 {f['elapsed_days']}/{f['total_days']} 天的日均支出推算，"
            f"本周期预计支出约 {_amt(f['projected_spent'], cur)}，{remark}（预算 {_amt(b['amount'], cur)}，"
            f"预计差额 {_amt(f['projected_diff'], cur)}）{extra}。该结果仅为线性估算，仅供参考。"
        )
    return facts, "\n".join(lines)


def _summary_facts(db: Session, ledger: Ledger, start: date, end: date, label: str) -> tuple[dict, str]:
    ov = stats_service.overview(db, ledger, start, end)
    cats = stats_service.by_category(db, ledger, start, end, "expense")
    inc_cats = stats_service.by_category(db, ledger, start, end, "income")
    cur = ov["currency"]
    facts = {
        "query": "summary",
        "ledger": ledger.name,
        "label": label,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "digits": {k: ov[k] for k in ("currency", "income", "expense", "refund", "net_expense", "balance", "transaction_count", "avg_daily_net_expense", "highest_expense_day", "top_expense_category", "missing_rates")},
        "expense_categories": cats["items"][:5],
        "income_categories": inc_cats["items"][:3],
    }
    lines = [
        f"{ledger.name} {label}（{start.isoformat()} 至 {end.isoformat()}）财务概况：",
        f"- 收入 {_amt(ov['income'], cur)}，支出 {_amt(ov['expense'], cur)}，退款 {_amt(ov['refund'], cur)}，"
        f"净支出 {_amt(ov['net_expense'], cur)}，结余 {_amt(ov['balance'], cur)}，共 {ov['transaction_count']} 笔。",
    ]
    if ov["top_expense_category"]:
        tc = ov["top_expense_category"]
        lines.append(f"- 支出最多的分类是「{tc['category_name']}」，共 {_amt(tc['amount'], cur)}。")
    if ov["highest_expense_day"]:
        hd = ov["highest_expense_day"]
        lines.append(f"- 单日支出最高的是 {hd['date']}，支出 {_amt(hd['amount'], cur)}。")
    if ov["unconverted"]:
        names = "、".join(u["currency"] for u in ov["unconverted"])
        lines.append(f"- 注意：{names} 缺少可用汇率，未计入以上合计，已按原币种单独保留。")
    return facts, "\n".join(lines)


def build_answer(db: Session, ledger: Ledger, member, text: str) -> tuple[dict, str]:
    today = local_today(ledger.timezone)
    ws = ledger.week_start_day
    cats = list(db.scalars(select(Category).where(Category.ledger_id == ledger.id, Category.is_active.is_(True))).all())
    start, end, label, kind = _range_from_text(text, today, ws)
    category = _detect_category(text, cats)
    cur = ledger.base_currency
    is_shared = ledger.type == "shared"

    # 1) 预算 / 预算额度（平均每天可花多少、剩余天数）
    asks_daily = any(k in text for k in ("每天可花", "每日可花", "日均额度", "还能花多少", "剩余天数")) or (
        any(k in text for k in ("平均每天", "每天花多少", "每天能花", "每天最多"))
        and any(k in text for k in ("以后", "未来", "剩余", "还剩", "不超", "不超出", "预算", "还能"))
    )
    if any(k in text for k in ("预算", "超支")) or asks_daily:
        ov = budget_service.budget_overview(db, ledger, today)
        facts, ans = _answer_budget(ledger, ov["items"], category, text, focus_allowance=asks_daily)
        facts["date"] = ov["date"]
        return facts, ans
    # 2) 预测
    if any(k in text for k in ("预测", "预计", "月底", "按目前", "可能花", "还要花", "会花多少")):
        ov = budget_service.budget_overview(db, ledger, today)
        facts, ans = _answer_forecast(ledger, ov["items"], category)
        facts["date"] = ov["date"]
        return facts, ans
    # 3) 预算剩余问法（还剩多少）
    if "还剩" in text and not any(k in text for k in ("花", "支出", "消费", "收入", "结余")):
        ov = budget_service.budget_overview(db, ledger, today)
        facts, ans = _answer_budget(ledger, ov["items"], category, text)
        facts["date"] = ov["date"]
        return facts, ans
    # 4) 哪一天消费最高
    if any(k in text for k in ("哪一天", "哪天", "哪日")) and any(k in text for k in ("高", "多", "贵")):
        s, e, lb, _ = _range_from_text(text, today, ws)
        ov = stats_service.overview(db, ledger, s, e)
        facts = {"query": "highest_expense_day", "label": lb, "start_date": s.isoformat(), "end_date": e.isoformat(),
                 "currency": cur, "highest_expense_day": ov["highest_expense_day"], "net_expense": ov["net_expense"]}
        if ov["highest_expense_day"]:
            d = ov["highest_expense_day"]
            ans = f"{lb}（{s.isoformat()} 至 {e.isoformat()}）单日支出最高的是 {d['date']}，当日支出 {_amt(d['amount'], cur)}。"
        else:
            ans = f"{lb}没有支出记录，暂时无法判断哪一天消费最高。"
        return facts, ans
    # 5) 占比
    if any(k in text for k in ("占比", "比例", "占总支", "占多少", "占我", "占本")):
        cat_data = stats_service.by_category(db, ledger, start, end, "expense")
        target_name = category.name if category else None
        found = None
        if target_name:
            found = next((i for i in cat_data["items"] if i["category_name"] == target_name), None)
        facts = {
            "query": "category_share", "label": label, "start_date": start.isoformat(), "end_date": end.isoformat(),
            "currency": cur, "category_name": target_name, "total_expense": cat_data["total"],
            "category": found, "top_categories": cat_data["items"][:5],
        }
        if target_name is None:
            top = cat_data["items"][:3]
            if not top:
                ans = f"{label}暂无支出记录。"
            else:
                ans = f"{label}支出合计 {_amt(cat_data['total'], cur)}，占比最高的分类是：" + "；".join(
                    f"{i['category_name']} {_amt(i['amount'], cur)}（{_pct(i['share_percent'])}）" for i in top
                ) + "。"
        elif found is None:
            ans = f"{label}没有「{target_name}」的支出记录，占总支出比例为 0%。"
        else:
            ans = f"{label}「{target_name}」支出 {_amt(found['amount'], cur)}，占总支出的 {_pct(found['share_percent'])}（总支出 {_amt(cat_data['total'], cur)}）。"
        return facts, ans
    # 6) 对比 / 变化
    if any(k in text for k in ("增加", "减少", "变化", "对比", "比较", "比上", "相比", "多花", "少花", "更省", "趋势")):
        period_type = "week" if any(k in text for k in ("周", "星期")) else ("year" if "年" in text else "month")
        cmp_data = stats_service.comparison(db, ledger, period_type)
        facts = {
            "query": "comparison", "period_type": period_type, "currency": cmp_data["currency"],
            "current": cmp_data["current"], "previous": cmp_data["previous"], "deltas": cmp_data["deltas"],
            "category_deltas": cmp_data["category_deltas"][:5], "missing_rates": cmp_data["missing_rates"],
        }
        d = cmp_data["deltas"]["net_expense"]
        p = cmp_data["previous"]
        head = (
            f"{period_type_cn(period_type)}（{cmp_data['current']['start_date']} 至 {cmp_data['current']['end_date']}）"
            f"净支出 {_amt(d['current'], cur)}，上一周期（{p['start_date']} 至 {p['end_date']}）净支出 {_amt(d['previous'], cur)}"
        )
        if float(d["delta"]) == 0:
            ans = f"{head}，两期持平。"
        else:
            word = "增加" if float(d["delta"]) > 0 else "减少"
            pct = d["delta_percent"]
            abs_delta = d["delta"].lstrip("-")
            pct_txt = f"（{pct:+.2f}%）" if pct is not None else "（上期为 0，无法计算百分比）"
            ans = f"{head}，本期{word} {_amt(abs_delta, cur)}{pct_txt}。"
        return facts, ans
    # 7) 收入
    if any(k in text for k in ("收入", "赚了", "进账", "发了多少")) and not any(k in text for k in ("支出", "花了", "消费")):
        ov = stats_service.overview(db, ledger, start, end)
        facts = {"query": "income", "label": label, "start_date": start.isoformat(), "end_date": end.isoformat(),
                 "currency": cur, "income": ov["income"], "transaction_count": ov["transaction_count"],
                 "missing_rates": ov["missing_rates"]}
        return facts, f"{label}（{start.isoformat()} 至 {end.isoformat()}）收入合计 {_amt(ov['income'], cur)}。"
    # 8) 结余
    if any(k in text for k in ("结余", "能存", "存了", "剩下多少", "剩多少")):
        ov = stats_service.overview(db, ledger, start, end)
        facts = {"query": "balance", "label": label, "start_date": start.isoformat(), "end_date": end.isoformat(),
                 "currency": cur, "income": ov["income"], "net_expense": ov["net_expense"], "balance": ov["balance"],
                 "missing_rates": ov["missing_rates"]}
        return facts, f"{label}（{start.isoformat()} 至 {end.isoformat()}）收入 {_amt(ov['income'], cur)}，净支出 {_amt(ov['net_expense'], cur)}，结余 {_amt(ov['balance'], cur)}。"
    # 9) 分类支出或总支出
    if any(k in text for k in ("花", "支出", "消费", "用了", "开销")) and not any(k in text for k in ("总结", "概况", "报告")):
        if category is not None:
            cat_data = stats_service.by_category(db, ledger, start, end, "expense")
            found = next((i for i in cat_data["items"] if i["category_name"] == category.name), None)
            facts = {"query": "category_expense", "label": label, "category_name": category.name,
                     "start_date": start.isoformat(), "end_date": end.isoformat(), "currency": cur,
                     "total_expense": cat_data["total"], "category": found}
            if found is None:
                return facts, f"{label}（{start.isoformat()} 至 {end.isoformat()}）没有「{category.name}」的支出记录。"
            return facts, f"{label}（{start.isoformat()} 至 {end.isoformat()}）「{category.name}」支出 {_amt(found['amount'], cur)}，占总支出的 {_pct(found['share_percent'])}。"
        ov = stats_service.overview(db, ledger, start, end)
        facts = {"query": "total_expense", "label": label, "start_date": start.isoformat(), "end_date": end.isoformat(),
                 "currency": cur, "income": ov["income"], "expense": ov["expense"], "refund": ov["refund"],
                 "net_expense": ov["net_expense"], "transaction_count": ov["transaction_count"],
                 "missing_rates": ov["missing_rates"], "unconverted": ov["unconverted"]}
        ans = f"{label}（{start.isoformat()} 至 {end.isoformat()}）总支出 {_amt(ov['expense'], cur)}"
        if ov["refund"] != "0.00":
            ans += f"，扣除退款 {_amt(ov['refund'], cur)} 后净支出 {_amt(ov['net_expense'], cur)}"
        ans += f"，共 {ov['transaction_count']} 笔。"
        if ov["unconverted"]:
            ans += "另有 " + "、".join(u["currency"] for u in ov["unconverted"]) + " 账单缺少汇率，未计入合计。"
        return facts, ans
    # 10) 默认：概况总结
    facts, ans = _summary_facts(db, ledger, start, end, label)
    if is_shared:
        mem = stats_service.by_member(db, ledger, start, end)
        facts["member_count"] = len(mem["items"])
    return facts, ans


def period_type_cn(p: str) -> str:
    return {"week": "本周", "month": "本月", "year": "今年"}.get(p, p)


def _narrate(db: Session, ledger: Ledger, message: str, facts: dict, template: str,
             history: str = "") -> tuple[str, str]:
    if llm_is_configured(db) and settings_service.get_setting(db, "ai_enabled", True):
        system = (
            "你是记账应用「小黄账」的财务助手。只能依据给定的结构化统计事实用简洁中文回答用户问题。"
            "金额、日期、占比必须与事实一致，不得编造数字；可以基于事实中的数字做加总、差值、除法等简单计算，并写明计算口径；"
            "如果事实不足以回答，请直接说明缺少什么信息；"
            "如果事实中有 missing_rates 或 unconverted，必须说明这些币种未计入合计；"
            "如果需要给建议，只能给出一般性、非投顾式的消费提醒。回答控制在 3-6 句话。"
        )
        user = f"用户问题：{message}\n结构化事实(JSON)：{json.dumps(facts, ensure_ascii=False)}"
        if history:
            user = f"最近对话（仅用于理解追问的指代，数字仍需以本轮事实为准）：\n{history}\n\n{user}"
        text, err = chat_text(system, user, db=db)
        if text and text.strip():
            return text.strip(), "llm"
    return template, "template"


def _is_budget_followup(text: str) -> bool:
    """识别“你计算一下”“除一下不就知道了吗”这类承接上一轮预算的追问。"""
    if len(text) > 80:
        return False
    return any(k in text for k in (
        "计算一下", "算一下", "算算", "除一下", "除以", "你除", "你算", "帮我算", "再算",
        "继续", "然后呢", "那每天", "那还剩", "那平均",
    ))


def _recent_dialogue(db: Session, conversation_id: int, limit: int = 6) -> str:
    rows = db.scalars(
        select(AiMessage)
        .where(AiMessage.conversation_id == conversation_id)
        .order_by(AiMessage.id.desc())
        .limit(limit)
    ).all()
    lines = []
    for m in reversed(rows):
        who = "用户" if m.role == "user" else "助手"
        lines.append(f"{who}：{(m.content or '').strip()[:200]}")
    return "\n".join(lines)


def chat(db: Session, user: User, payload: AssistantChatIn) -> dict:
    from app.services.permissions import get_ledger

    ledger = get_ledger(db, payload.ledger_id)
    member = require_member(db, ledger, user)
    if member is None:
        raise forbidden()
    conv = None
    if payload.conversation_id is not None:
        conv = db.get(AiConversation, payload.conversation_id)
        if conv is None or conv.user_id != user.id or conv.conversation_type != "assistant":
            raise not_found("会话不存在")
        if conv.ledger_id != ledger.id:
            raise bad_request("该会话不属于当前账本")
    message = payload.message.strip()
    if not message:
        raise bad_request("请输入你的问题")
    if conv is None:
        conv = AiConversation(
            user_id=user.id, ledger_id=ledger.id, conversation_type="assistant", title=message[:40]
        )
        db.add(conv)
        db.flush()
    facts = template = None
    history = _recent_dialogue(db, conv.id) if conv.id else ""
    # 追问（如“你计算一下啊”）：承接上一轮预算话题，直接给出剩余天数与每天可花额度
    if _is_budget_followup(message) and conv.id:
        prev = db.scalar(
            select(AiMessage)
            .where(
                AiMessage.conversation_id == conv.id,
                AiMessage.role == "assistant",
                AiMessage.facts.is_not(None),
            )
            .order_by(AiMessage.id.desc())
            .limit(1)
        )
        prev_facts = prev.facts if prev is not None and isinstance(prev.facts, dict) else None
        if prev_facts and isinstance(prev_facts.get("budgets"), list) and prev_facts["budgets"]:
            ov = budget_service.budget_overview(db, ledger, local_today(ledger.timezone))
            facts, template = _answer_budget(ledger, ov["items"], None, message, focus_allowance=True)
            facts["date"] = ov["date"]
            facts["follow_up"] = True
    if facts is None:
        facts, template = build_answer(db, ledger, member, message)
    answer, generated_by = _narrate(db, ledger, message, facts, template, history=history)
    db.add(AiMessage(conversation_id=conv.id, role="user", content=message))
    assistant = AiMessage(
        conversation_id=conv.id, role="assistant", content=answer, facts=facts, generated_by=generated_by
    )
    db.add(assistant)
    conv.updated_at = utcnow()
    db.commit()
    db.refresh(conv)
    db.refresh(assistant)
    return {
        "conversation_id": conv.id,
        "conversation": conversation_out(conv),
        "message": message_out(assistant),
        "answer": answer,
        "facts": facts,
        "generated_by": generated_by,
    }


def list_conversations(db: Session, user: User, ledger_id: int | None, conversation_type: str | None) -> list[dict]:
    stmt = select(AiConversation).where(AiConversation.user_id == user.id)
    if ledger_id is not None:
        from app.services.permissions import get_ledger

        ledger = get_ledger(db, ledger_id)
        require_member(db, ledger, user)
        stmt = stmt.where(AiConversation.ledger_id == ledger_id)
    if conversation_type:
        stmt = stmt.where(AiConversation.conversation_type == conversation_type)
    rows = db.scalars(stmt.order_by(AiConversation.updated_at.desc(), AiConversation.id.desc()).limit(100)).all()
    return [conversation_out(c) for c in rows]


def get_conversation(db: Session, user: User, conversation_id: int) -> dict:
    conv = db.get(AiConversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise not_found("会话不存在")
    msgs = db.scalars(
        select(AiMessage).where(AiMessage.conversation_id == conv.id).order_by(AiMessage.id.asc())
    ).all()
    data = conversation_out(conv)
    data["messages"] = [message_out(m) for m in msgs]
    return data
