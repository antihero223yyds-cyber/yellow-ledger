"""智能记账解析编排：本地规则 -> 可选大模型补全 -> 待确认草稿 -> 用户确认后写入。

AI 只负责理解文本；金额合计、退款余额、分类/币种/时间校验全部由后端重新计算与校验。
"""
import time
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError, ErrCode, forbidden, not_found
from app.core.timeutil import iso_z, local_date_of, local_today, parse_transaction_time, utcnow
from app.models import AiDraft, AiParseLog, Category, Ledger, Transaction, User
from app.schemas import DraftConfirmIn, TransactionUpdateIn
from app.services import rule_parser, settings_service
from app.services import transaction_service as tx_svc
from app.services.category_data import suggest_category_name
from app.services.llm_provider import chat_json, is_configured as llm_is_configured
from app.services.money import fmt_money, norm_currency, parse_amount, to_decimal
from app.services.permissions import can_add, can_edit_transaction, require_member
from app.services.serializers import draft_out
from app.services.transaction_service import snapshot

ZERO = Decimal("0")


def ai_enabled(db: Session) -> bool:
    val = settings_service.get_setting(db, "ai_enabled", True)
    return bool(val)


def llm_available(db: Session) -> bool:
    return llm_is_configured(db) and ai_enabled(db)


def _cats(db: Session, ledger_id: int) -> list[Category]:
    return list(db.scalars(select(Category).where(Category.ledger_id == ledger_id)).all())


def _resolve_category(cats: list[Category], name: str | None, tx_type: str) -> int | None:
    if not name:
        return None
    want = "expense" if tx_type in ("expense", "refund") else "income"
    for c in cats:
        if c.type == want and c.name == name and c.is_active:
            return c.id
    return None


def _cat_name(cats: list[Category], cid: int | None) -> str | None:
    for c in cats:
        if c.id == cid:
            return c.name
    return None


def compute_currency_totals(items: list[dict]) -> list[dict]:
    """按币种分别汇总草稿金额（JSON 字符串小数），不做跨币种相加。"""
    groups: dict[str, dict] = {}
    for it in items:
        if it.get("action") != "create":
            continue
        raw = it.get("amount")
        if raw in (None, ""):
            continue
        try:
            amt = to_decimal(raw)
        except ValueError:
            continue
        cur = (it.get("currency") or "CNY").upper()
        g = groups.setdefault(cur, {"currency": cur, "expense": ZERO, "income": ZERO, "refund": ZERO, "count": 0})
        t = it.get("type")
        if t in ("expense", "income", "refund"):
            g[t] += amt
            g["count"] += 1
    out = []
    for cur in sorted(groups):
        g = groups[cur]
        out.append(
            {
                "currency": cur,
                "expense": fmt_money(g["expense"]),
                "income": fmt_money(g["income"]),
                "refund": fmt_money(g["refund"]),
                "count": g["count"],
            }
        )
    return out


def _candidate(tx: Transaction, cats: list[Category], tz_name: str) -> dict:
    return {
        "id": tx.id,
        "transaction_date": local_date_of(tx.transaction_at, tz_name).isoformat(),
        "amount": fmt_money(tx.amount),
        "currency": tx.currency,
        "note": tx.note or "",
        "category_name": _cat_name(cats, tx.category_id) or "未分类",
        "type": tx.type,
    }


def _find_original_for_refund(db: Session, ledger: Ledger, cats: list[Category], hint: dict) -> tuple[Transaction | None, list[dict]]:
    today = local_today(ledger.timezone)
    hint_date = None
    if hint.get("date"):
        try:
            hint_date = date.fromisoformat(hint["date"])
        except ValueError:
            hint_date = None
    keyword = (hint.get("keyword") or "").strip()
    txs = list(
        db.scalars(
            select(Transaction)
            .where(
                Transaction.ledger_id == ledger.id,
                Transaction.type == "expense",
                Transaction.deleted_at.is_(None),
            )
            .order_by(Transaction.transaction_at.desc(), Transaction.id.desc())
            .limit(300)
        ).all()
    )
    matched: list[Transaction] = []
    kw_cat_name = suggest_category_name(keyword, "expense") if keyword else None
    for tx in txs:
        d = local_date_of(tx.transaction_at, ledger.timezone)
        if hint_date is not None:
            if d != hint_date:
                continue
        else:
            if d < today - timedelta(days=60):
                continue
        if keyword:
            cname = _cat_name(cats, tx.category_id) or ""
            if not (keyword in (tx.note or "") or keyword in cname or (kw_cat_name and cname == kw_cat_name)):
                continue
        matched.append(tx)
    if len(matched) == 1:
        return matched[0], [_candidate(matched[0], cats, ledger.timezone)]
    pool = matched if matched else [t for t in txs if local_date_of(t.transaction_at, ledger.timezone) >= today - timedelta(days=90)]
    return None, [_candidate(t, cats, ledger.timezone) for t in pool[:5]]


def _normalize_rule_items(db: Session, ledger: Ledger, cats: list[Category], raw_items: list[dict]) -> list[dict]:
    out = []
    for raw in raw_items:
        tx_type = raw["type"]
        amount = raw.get("amount")
        item = {
            "action": "create",
            "type": tx_type,
            "amount": fmt_money(amount) if amount is not None else None,
            "currency": raw.get("currency") or ledger.base_currency,
            "category_id": None,
            "category_name": raw.get("category_name"),
            "transaction_at": raw.get("transaction_at"),
            "note": (raw.get("note") or "")[:255],
            "refund_of_id": None,
            "refund_of_label": None,
            "refund_candidates": [],
            "confidence": raw.get("confidence", 0.8),
            "needs_confirmation": bool(raw.get("needs_confirmation")),
            "warnings": list(raw.get("warnings") or []),
            "raw_text": raw.get("raw_text"),
            "source": "rule",
        }
        item["category_id"] = _resolve_category(cats, item["category_name"], tx_type)
        if tx_type == "refund":
            original, candidates = _find_original_for_refund(db, ledger, cats, raw.get("refund_hint") or {})
            item["refund_candidates"] = candidates
            if original is not None:
                item["refund_of_id"] = original.id
                item["refund_of_label"] = (
                    f"{local_date_of(original.transaction_at, ledger.timezone).isoformat()} "
                    f"{original.note or '支出'} {fmt_money(original.amount)} {original.currency}"
                )
                item["category_id"] = original.category_id
                item["category_name"] = _cat_name(cats, original.category_id)
            else:
                if "refund_needs_original" not in item["warnings"]:
                    item["warnings"].append("refund_needs_original")
                item["needs_confirmation"] = True
                item["category_name"] = None
        out.append(item)
    return out


def _normalize_llm_items(db: Session, ledger: Ledger, cats: list[Category], data: dict, today: date) -> tuple[list[dict], list[str]]:
    raw_items = data.get("items")
    warnings: list[str] = []
    if not isinstance(raw_items, list):
        return [], ["llm_bad_shape"]
    out: list[dict] = []
    for raw in raw_items[:30]:
        if not isinstance(raw, dict):
            continue
        tx_type = str(raw.get("type") or "expense").lower()
        if tx_type not in ("expense", "income", "refund"):
            tx_type = "expense"
        amount = None
        if raw.get("amount") not in (None, ""):
            try:
                amount = parse_amount(raw.get("amount"))
            except ValueError:
                amount = None
                warnings.append("fuzzy_amount")
        currency = ledger.base_currency
        try:
            if raw.get("currency"):
                currency = norm_currency(str(raw.get("currency")))
        except ValueError:
            currency = ledger.base_currency
        d = today
        if raw.get("date"):
            try:
                d = date.fromisoformat(str(raw.get("date"))[:10])
            except ValueError:
                d = today
        if d > today + timedelta(days=1):
            d = today
        title = str(raw.get("title") or raw.get("note") or "").strip()[:255]
        if not title:
            title = {"expense": "消费", "income": "收入", "refund": "退款"}[tx_type]
        cat_guess = raw.get("category")
        cat_name = str(cat_guess) if cat_guess else None
        if not cat_name:
            cat_name = suggest_category_name(title, tx_type)
        try:
            conf = float(raw.get("confidence", 0.7))
        except (TypeError, ValueError):
            conf = 0.7
        conf = max(0.0, min(1.0, conf))
        item_warnings = []
        if amount is None:
            item_warnings.append("missing_amount")
        if conf < 0.75:
            item_warnings.append("llm_low_confidence")
        item = {
            "action": "create",
            "type": tx_type,
            "amount": fmt_money(amount) if amount is not None else None,
            "currency": currency,
            "category_id": _resolve_category(cats, cat_name, tx_type) if tx_type != "refund" else None,
            "category_name": cat_name if _resolve_category(cats, cat_name, tx_type) else None,
            "transaction_at": d.isoformat(),
            "note": title,
            "refund_of_id": None,
            "refund_of_label": None,
            "refund_candidates": [],
            "confidence": round(conf, 2),
            "needs_confirmation": True,  # 大模型结果一律需要用户确认
            "warnings": item_warnings,
            "raw_text": None,
            "source": "llm",
        }
        if tx_type == "refund":
            original, candidates = _find_original_for_refund(db, ledger, cats, {"date": (today - timedelta(days=1)).isoformat(), "keyword": ""})
            item["refund_candidates"] = candidates
            if len([c for c in candidates if c["transaction_date"] == (today - timedelta(days=1)).isoformat()]) == 1:
                m = db.get(Transaction, candidates[0]["id"])
                if m is not None:
                    item["refund_of_id"] = m.id
                    item["refund_of_label"] = f"{candidates[0]['transaction_date']} {m.note or '支出'} {fmt_money(m.amount)} {m.currency}"
                    item["category_id"] = m.category_id
            if item["refund_of_id"] is None:
                item["warnings"].append("refund_needs_original")
        out.append(item)
    return out, warnings


def _resolve_correction(db: Session, ledger: Ledger, cats: list[Category], corr: dict, today: date) -> dict:
    anchor = today
    if corr.get("date"):
        try:
            anchor = date.fromisoformat(corr["date"])
        except ValueError:
            anchor = today
    start = anchor - timedelta(days=7 if corr.get("date") else 14)
    from app.core.timeutil import range_bounds_utc

    s, e = range_bounds_utc(start, anchor, ledger.timezone)
    txs = list(
        db.scalars(
            select(Transaction)
            .where(
                Transaction.ledger_id == ledger.id,
                Transaction.deleted_at.is_(None),
                Transaction.type.in_(("expense", "income")),
                Transaction.transaction_at >= s,
                Transaction.transaction_at < e,
            )
            .order_by(Transaction.transaction_at.desc(), Transaction.id.desc())
        ).all()
    )
    subject = (corr.get("subject") or "").strip()
    old_amount = corr.get("old_amount")

    def matches(tx: Transaction) -> bool:
        if old_amount is not None and to_decimal(tx.amount) != to_decimal(old_amount):
            return False
        if subject:
            cname = _cat_name(cats, tx.category_id) or ""
            kw_cat = suggest_category_name(subject, tx.type)
            if not (subject in (tx.note or "") or subject in cname or (kw_cat and cname == kw_cat)):
                return False
        return True

    matched = [t for t in txs if matches(t)]
    if len(matched) == 1:
        tx = matched[0]
        return {
            "item": {
                "action": "update",
                "target_transaction_id": tx.id,
                "type": tx.type,
                "amount": fmt_money(corr["new_amount"]),
                "currency": tx.currency,
                "category_id": tx.category_id,
                "category_name": _cat_name(cats, tx.category_id),
                "transaction_at": iso_z(tx.transaction_at),
                "note": tx.note or "",
                "refund_of_id": tx.refund_of_id,
                "refund_of_label": None,
                "refund_candidates": [],
                "confidence": 0.9,
                "needs_confirmation": True,
                "warnings": ["correction"],
                "raw_text": corr.get("raw_text"),
                "source": "rule",
                "target_before": _candidate(tx, cats, ledger.timezone),
            },
            "warnings": ["correction"],
            "clarification": None,
        }
    msg = (
        "没有找到要修改的那笔账单，请补充日期、原金额或备注关键词后重试；也可以直接在账单列表中修改。"
        if not matched
        else "找到多笔可能的账单，无法确定要修改哪一笔，请补充日期或原金额后重试。"
    )
    candidates = [_candidate(t, cats, ledger.timezone) for t in (matched or txs)[:5]]
    return {
        "item": None,
        "warnings": ["correction_target_not_found"],
        "clarification": {"type": "correction_target", "message": msg, "candidates": candidates},
    }


def _llm_parse(db: Session, ledger: Ledger, cats: list[Category], text: str, today: date) -> tuple[list[dict], list[str]]:
    names = "、".join(f"{c.name}({ '支出' if c.type=='expense' else '收入'})" for c in cats if c.is_active)
    system = (
        "你是记账文本解析器，只输出 JSON 对象。格式："
        '{"items":[{"type":"expense|income|refund","amount":"数字字符串或null","currency":"ISO三位币种",'
        '"date":"YYYY-MM-DD","title":"简短用途","category":"分类名或null","confidence":0到1}],'
        '"clarifications":["需要用户补充的问题"]}。'
        f"今天日期是 {today.isoformat()}，默认币种是 {ledger.base_currency}。"
        f"账本已有分类：{names}。"
        "规则：1) 只提取文本中真实出现的交易，不要编造；2) 一句话多笔交易要拆成多条；"
        "3) 收入与支出、退款分别识别；4) 不知道的金额填 null，不要猜测；"
        "5) 不要计算合计，不要输出任何解释文字。"
    )
    data, err = chat_json(system, text, db=db)
    if err or data is None:
        return [], ["llm_failed"]
    items, warns = _normalize_llm_items(db, ledger, cats, data, today)
    if not items:
        return [], warns + ["llm_empty"]
    return items, warns


def _collect_warnings(items: list[dict], clar: dict | None) -> list[str]:
    out: list[str] = []
    for it in items:
        for w in it.get("warnings") or []:
            if w not in out:
                out.append(w)
    if clar is not None and "correction_target_not_found" not in out:
        out.append("correction_target_not_found")
    return out


def parse_to_draft(db: Session, ledger: Ledger, user: User, text: str) -> dict:
    started = time.perf_counter()
    today = local_today(ledger.timezone)
    cats = _cats(db, ledger.id)
    warnings: list[str] = []
    items: list[dict] = []
    clarification: dict | None = None
    parser_type = "rule"
    parsed = rule_parser.parse_text(text, today, ledger.base_currency)

    if parsed["kind"] == "correction":
        res = _resolve_correction(db, ledger, cats, parsed["correction"], today)
        clarification = res["clarification"]
        if res["item"] is not None:
            items = [res["item"]]
        warnings = res["warnings"]
        parser_type = "rule"
    elif parsed["kind"] == "items":
        items = _normalize_rule_items(db, ledger, cats, parsed["items"])
        need_llm = (not items or any(it["amount"] is None and it["type"] != "refund" for it in items))
        if need_llm and llm_available(db):
            llm_items, llm_warnings = _llm_parse(db, ledger, cats, text, today)
            if llm_items:
                parser_type = "hybrid" if items else "llm"
                items = llm_items
                for w in llm_warnings:
                    if w not in warnings:
                        warnings.append(w)
                warnings.append("llm_used")
            else:
                for w in llm_warnings:
                    if w not in warnings:
                        warnings.append(w)
        elif need_llm and not llm_is_configured(db):
            warnings.append("llm_not_configured")
        if not items:
            clarification = {
                "type": "no_items",
                "message": "没有识别到有效账单，请补充金额、日期和用途（例如：午餐 25 元）。",
                "candidates": [],
            }
    for w in _collect_warnings(items, clarification):
        if w not in warnings:
            warnings.append(w)
    if not items and clarification is None:
        clarification = {
            "type": "no_items",
            "message": "没有识别到有效账单，请补充金额、日期和用途。",
            "candidates": [],
        }
    totals = compute_currency_totals(items)
    now = utcnow()
    draft = AiDraft(
        user_id=user.id,
        ledger_id=ledger.id,
        input_text=text,
        items=items,
        currency_totals=totals,
        parser_type=parser_type,
        status="pending",
        warnings=warnings,
        clarification=clarification,
        expires_at=now + timedelta(minutes=settings.DRAFT_TTL_MINUTES),
    )
    db.add(draft)
    db.flush()
    duration = int((time.perf_counter() - started) * 1000)
    error_code = None
    if clarification is not None:
        error_code = clarification.get("type")
    elif warnings:
        error_code = ",".join(warnings)[:40]
    db.add(
        AiParseLog(
            user_id=user.id,
            ledger_id=ledger.id,
            raw_text=text,
            parser_type=parser_type,
            success=bool(items) and clarification is None,
            error_code=error_code,
            duration_ms=duration,
            result_count=len(items),
        )
    )
    db.commit()
    db.refresh(draft)
    data = draft_out(draft)
    data["requires_action"] = clarification is not None
    return data


def _load_draft_for_user(db: Session, draft_id: int, user: User) -> AiDraft:
    draft = db.scalar(select(AiDraft).where(AiDraft.id == draft_id).with_for_update())
    if draft is None or draft.user_id != user.id:
        raise not_found("草稿不存在")
    return draft


def cancel_draft(db: Session, user: User, draft_id: int) -> None:
    draft = _load_draft_for_user(db, draft_id, user)
    if draft.status != "pending":
        raise AppError(409, ErrCode.DRAFT_STATE, "草稿已处理，不能取消")
    if draft.expires_at < utcnow():
        draft.status = "expired"
        db.commit()
        raise AppError(410, ErrCode.DRAFT_EXPIRED, "草稿已过期，请重新解析")
    draft.status = "cancelled"
    db.commit()


def confirm_draft(db: Session, user: User, payload: DraftConfirmIn) -> dict:
    from app.services.permissions import get_ledger

    draft = _load_draft_for_user(db, payload.draft_id, user)
    if draft.status == "expired":
        raise AppError(410, ErrCode.DRAFT_EXPIRED, "草稿已过期，请重新解析")
    if draft.status != "pending":
        raise AppError(409, ErrCode.DRAFT_STATE, "草稿已处理，不能重复确认")
    if draft.expires_at < utcnow():
        draft.status = "expired"
        db.commit()
        raise AppError(410, ErrCode.DRAFT_EXPIRED, "草稿已过期，请重新解析")
    ledger = get_ledger(db, draft.ledger_id)
    member = require_member(db, ledger, user)
    if not can_add(member):
        raise forbidden("当前角色为只读成员，不能确认记账", ErrCode.ROLE_FORBIDDEN)
    results: list[Transaction] = []
    try:
        for item in payload.items:
            if item.action == "update":
                if item.target_transaction_id is None:
                    raise AppError(422, ErrCode.VALIDATION, "修改操作缺少目标账单")
                tx = db.scalar(
                    select(Transaction).where(Transaction.id == item.target_transaction_id).with_for_update()
                )
                if tx is None or tx.ledger_id != ledger.id:
                    raise not_found("要修改的账单不存在")
                if not can_edit_transaction(member, tx, user):
                    raise forbidden("没有修改该账单的权限", ErrCode.ROLE_FORBIDDEN)
                upd = TransactionUpdateIn(
                    type=item.type,
                    amount=item.amount,
                    currency=item.currency or tx.currency,
                    category_id=item.category_id,
                    transaction_at=item.transaction_at,
                    note=item.note or "",
                    refund_of_id=item.refund_of_id,
                )
                tx_svc.update_transaction(db, ledger, user, tx, upd)
                results.append(tx)
            else:
                tx = tx_svc.create_transaction(db, ledger, user, item, notify=False)
                results.append(tx)
        if results:
            tx_svc._notify(db, ledger, results)
        draft.status = "confirmed"
        draft.confirmed_at = utcnow()
        db.commit()
    except Exception:
        db.rollback()
        raise
    from app.api.v1.transactions import serialize_list

    serialized = []
    for t in results:
        db.refresh(t)
    serialized = serialize_list(db, ledger, results)
    return {"draft_id": draft.id, "status": "confirmed", "items": serialized, "count": len(serialized)}
