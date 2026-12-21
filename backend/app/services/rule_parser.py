"""本地规则解析器：识别日期、币种、金额、收支类型、分类建议与纠正语句。

只负责"理解文本"，不负责写入数据库；结果须经前端确认、后端复核后才落账。
"""
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from app.core.timeutil import add_months
from app.services.category_data import suggest_category_name

CN_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
CN_UNITS = {"十": 10, "百": 100, "千": 1000, "万": 10000}

CURRENCY_RULES: list[tuple[str, str]] = [
    (r"新加坡元|新币|新元|(?<![A-Za-z])SGD(?![A-Za-z])", "SGD"),
    (r"人民币|(?<![A-Za-z])(?:CNY|RMB)(?![A-Za-z])", "CNY"),
    (r"美元|美金|(?<![A-Za-z])USD(?![A-Za-z])", "USD"),
    (r"日元|日币|(?<![A-Za-z])JPY(?![A-Za-z])", "JPY"),
    (r"港币|港元|(?<![A-Za-z])HKD(?![A-Za-z])", "HKD"),
    (r"欧元|(?<![A-Za-z])EUR(?![A-Za-z])", "EUR"),
    (r"英镑|(?<![A-Za-z])GBP(?![A-Za-z])", "GBP"),
    (r"韩元|(?<![A-Za-z])KRW(?![A-Za-z])", "KRW"),
    (r"澳元|(?<![A-Za-z])AUD(?![A-Za-z])", "AUD"),
    (r"加元|(?<![A-Za-z])CAD(?![A-Za-z])", "CAD"),
    (r"泰铢|(?<![A-Za-z])THB(?![A-Za-z])", "THB"),
    (r"林吉特|(?<![A-Za-z])MYR(?![A-Za-z])", "MYR"),
    (r"块钱|块|元|圆", "CNY"),
]

INCOME_WORDS = (
    "工资", "薪水", "月薪", "发薪", "薪资", "到账", "收入", "奖金", "年终奖", "提成", "绩效",
    "兼职", "外快", "稿费", "私活", "利息", "分红", "收益", "报销", "补贴", "补助", "中奖",
    "赚了", "收了", "收款", "卖出", "礼金", "份子钱",
)
REFUND_WORDS = ("退货", "退款", "退回", "退了", "退我", "返还", "退钱", "退费")
EXPENSE_WORDS = (
    "花了", "花费", "花", "买了", "买", "消费", "支出", "支付", "付了", "付", "交了", "充了",
    "充值", "用了", "吃", "打车", "请客",
)

FILLER_RE = re.compile(
    r"(?:大概|大约|差不多|一共|总共|共计|合计|累计|花了|花费|消费了|消费|支出|支付了|支付|付了|"
    r"到账了|到账|收入|买了|买|用了|退了|退回|退货|退款|返还|退我|退钱|退费|大概|约|左右|"
    r"关联|对应|关于|原路|那笔|这笔|记录|账单|消费|支出|订单|的|了|在|我|多|来|钱|是)"
)


def normalize(text: str) -> str:
    out = []
    for ch in text:
        code = ord(ch)
        if ch in "，":
            out.append(",")
        elif ch in "。":
            out.append(";")
        elif ch in "；;":
            out.append(";")
        elif ch in "：:":
            out.append(":")
        elif ch in "（(":
            out.append("(")
        elif ch in "）)":
            out.append(")")
        elif 0xFF10 <= code <= 0xFF19:
            out.append(chr(code - 0xFF10 + ord("0")))
        elif ch == "\u3000":
            out.append(" ")
        else:
            out.append(ch)
    return "".join(out).strip()


def _cn_to_number(token: str) -> Decimal | None:
    """支持阿拉伯数字与中文数字（含"两千五"这类口语简写）。"""
    s = token.strip().replace(",", "")
    if not s:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", s):
        try:
            return Decimal(s)
        except InvalidOperation:
            return None
    if not all(ch in CN_DIGITS or ch in CN_UNITS for ch in s):
        return None
    if s[-1] in CN_DIGITS and len(s) > 1 and s[-2] in "百千万":
        base = _cn_to_number(s[:-1])
        if base is not None:
            return base + Decimal(CN_DIGITS[s[-1]]) * Decimal(CN_UNITS[s[-2]] // 10)
    total = 0
    section = 0
    number = 0
    has_any = False
    for ch in s:
        if ch in CN_DIGITS:
            number = CN_DIGITS[ch]
            has_any = True
        elif ch in ("十", "百", "千"):
            unit = CN_UNITS[ch]
            if number == 0:
                number = 1
            section += number * unit
            number = 0
            has_any = True
        elif ch == "万":
            section = (section + number) * 10000
            total += section
            section = 0
            number = 0
            has_any = True
    if not has_any:
        return None
    return Decimal(total + section + number)


WEEKDAY_CN = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "日": 7, "天": 7}


def extract_date(text: str, today: date) -> tuple[date | None, str]:
    """提取第一个日期表达并从文本中移除所有日期表达。"""
    found: date | None = None
    work = text

    def set_once(d: date | None):
        nonlocal found
        if found is None and d is not None:
            found = d

    # 1) YYYY年M月D日 / YYYY-MM-DD
    def repl_full(m: re.Match) -> str:
        try:
            set_once(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            pass
        return " "

    work = re.sub(r"(\d{4})\s*[年\-/.]\s*(\d{1,2})\s*[月\-/.]\s*(\d{1,2})\s*[日号]?", repl_full, work)

    # 2) M月D日（未写年份：若晚于今天一天以上按去年理解）
    def repl_md(m: re.Match) -> str:
        try:
            mo, da = int(m.group(1)), int(m.group(2))
            d = date(today.year, mo, da)
            if d > today + timedelta(days=1):
                d = date(today.year - 1, mo, da)
            set_once(d)
        except ValueError:
            pass
        return " "

    work = re.sub(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]", repl_md, work)

    # 3) N天前
    def repl_days_ago(m: re.Match) -> str:
        set_once(today - timedelta(days=int(m.group(1))))
        return " "

    work = re.sub(r"(\d+)\s*天前", repl_days_ago, work)

    # 4) 相对日
    rel = {"大前天": 3, "前天": 2, "昨天": 1, "昨日": 1, "今天": 0, "今日": 0, "明天": -1, "后天": -2}

    def repl_rel(m: re.Match) -> str:
        set_once(today - timedelta(days=rel[m.group(1)]))
        return " "

    work = re.sub(r"(大前天|前天|昨天|昨日|今天|今日|明天|后天)", repl_rel, work)

    monday = today - timedelta(days=today.weekday())

    # 5) 上/这/本 周X
    def repl_week_scope(m: re.Match) -> str:
        scope, wd = m.group(1), m.group(3)
        if wd:
            offset = WEEKDAY_CN[wd] - 1
            if scope == "上":
                set_once(monday - timedelta(days=7) + timedelta(days=offset))
            else:
                d = monday + timedelta(days=offset)
                if d > today:
                    d -= timedelta(days=7)
                set_once(d)
        else:
            set_once(today - timedelta(days=7) if scope == "上" else today)
        return " "

    work = re.sub(r"(上|这|本)\s*(?:个)?\s*(周|星期|礼拜)\s*([一二三四五六日天])?", repl_week_scope, work)

    # 6) 周X / 星期X（默认本周内最近一天，避免落到未来）
    def repl_weekday(m: re.Match) -> str:
        offset = WEEKDAY_CN[m.group(2)] - 1
        d = monday + timedelta(days=offset)
        if d > today:
            d -= timedelta(days=7)
        set_once(d)
        return " "

    work = re.sub(r"(周|星期|礼拜)\s*([一二三四五六日天])", repl_weekday, work)

    # 7) 上个月 / 本月
    def repl_month(m: re.Match) -> str:
        tok = m.group(1)
        if tok in ("上个月", "上月"):
            set_once(add_months(today, -1))
        else:
            set_once(today)
        return " "

    work = re.sub(r"(上个月|上月|本月|这个月)", repl_month, work)
    return found, work


def extract_currency(text: str) -> tuple[str | None, str]:
    combined = "|".join(f"(?P<g{i}>{pat})" for i, (pat, _) in enumerate(CURRENCY_RULES))
    m = re.search(combined, text, flags=re.IGNORECASE)
    if not m:
        return None, text
    code = CURRENCY_RULES[m.lastindex - 1][1]
    work = text[: m.start()] + " ¤ " + text[m.end():]
    return code, work


ARABIC_RE = re.compile(r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*(万|千|百)?")
CN_NUM_RE = re.compile(r"[零一二两三四五六七八九十百千万]+")
FUZZY_RE = re.compile(r"左右|大概|大约|差不多|不到|接近|约(?![定束])|多|来")
MULT = {"万": Decimal(10000), "千": Decimal(1000), "百": Decimal(100)}


def extract_amount(work: str) -> tuple[Decimal | None, bool, str | None]:
    """返回 (金额, 是否模糊, 金额原文)。work 中币种已被替换成 ¤ 占位符。"""
    candidates: list[tuple[int, int, Decimal, bool, str]] = []  # (start, end, value, adjacent, raw)
    for m in ARABIC_RE.finditer(work):
        try:
            val = Decimal(m.group(1).replace(",", ""))
        except InvalidOperation:
            continue
        if m.group(2):
            val *= MULT[m.group(2)]
        # 排除 "1.2.3" 之类误匹配已由正则避免
        tail = work[m.end(): m.end() + 3]
        adjacent = "¤" in tail or (m.start() > 0 and work[m.start() - 1] == "¤")
        fuzzy = bool(re.match(r"\s*(多|来|左右)", tail)) or bool(
            re.search(r"(大概|大约|差不多|不到|接近)\s*$", work[: m.start()])
        )
        candidates.append((m.start(), m.end(), val, adjacent, m.group(0)))
    for m in CN_NUM_RE.finditer(work):
        raw = m.group(0)
        # 位于阿拉伯数字或占位符旁边的中文数字不重复计算
        before = work[: m.start()]
        after = work[m.end():]
        tail = after[:6]
        adjacent = bool(re.match(r"\s*(?:多|来|左右)?\s*¤", after)) or before.rstrip().endswith("¤")
        near_verb = bool(re.search(r"(?:花了|花|付了|付|到账|收入|退了|退回|改为|改成|应该是|应为|是|不是)\s*$", before))
        at_end = re.fullmatch(r"\s*[.。!！?？]*\s*", after) is not None
        if not (adjacent or near_verb or at_end):
            continue
        val = _cn_to_number(raw)
        if val is None:
            continue
        fuzzy = bool(re.match(r"\s*(多|来|左右)", tail)) or bool(
            re.search(r"(大概|大约|差不多|不到|接近)\s*$", before)
        )
        candidates.append((m.start(), m.end(), val, adjacent or near_verb, raw))
    if not candidates:
        return None, False, None
    candidates.sort(key=lambda c: c[0])
    adj = [c for c in candidates if c[3]]
    if adj:
        chosen = adj[0]
    else:
        chosen = candidates[-1]
    fuzzy = (
        bool(re.search(r"(左右|大概|大约|差不多|不到|接近)", work))
        or bool(re.search(r"(多|来|左右)", work[chosen[1]: chosen[1] + 4]))
        or bool(re.match(r"\s*(?:多|来|左右)", work[chosen[1]: chosen[1] + 4]))
    )
    return chosen[2], fuzzy, chosen[4]


def detect_type(clause: str) -> str:
    low = clause.lower()
    if any(w in low for w in REFUND_WORDS):
        return "refund"
    if any(w in low for w in INCOME_WORDS):
        return "income"
    return "expense"


def clean_title(work: str) -> str:
    """从去掉日期与币种占位符的片段中生成简短标题。"""
    s = ARABIC_RE.sub(" ", work)
    s = CN_NUM_RE.sub(" ", s)
    s = s.replace("¤", " ")
    prev = None
    while prev != s:
        prev = s
        s = FILLER_RE.sub("", s)
    s = re.sub(r"[\s,.;:!?、~\-]+", "", s)
    return s[:30]


def parse_refund(text: str, today: date, base_currency: str) -> list[dict]:
    """退款文本：只生成退款条目，关联信息由服务层结合账本账单解析。"""
    clauses = [c.strip() for c in re.split(r"[,;\n]+", text) if c.strip()]
    items: list[dict] = []
    hint_date: date | None = None
    hint_keyword_parts: list[str] = []
    for clause in clauses:
        cdate, cwork = extract_date(clause, today)
        if cdate is not None and hint_date is None:
            hint_date = cdate
        ccode, cwork = extract_currency(cwork)
        amount, fuzzy, raw_amount = extract_amount(cwork)
        if amount is not None:
            d = cdate or today
            items.append(
                {
                    "action": "create",
                    "type": "refund",
                    "amount": amount,
                    "currency": ccode or base_currency,
                    "transaction_at": d.isoformat(),
                    "note": "",
                    "category_name": None,
                    "confidence": 0.6 if fuzzy else 0.92,
                    "needs_confirmation": bool(fuzzy),
                    "warnings": ["fuzzy_amount"] if fuzzy else [],
                    "raw_text": clause,
                    "_title_work": cwork,
                }
            )
        else:
            cleaned = clean_title(cwork)
            if cleaned and not any(w in cleaned for w in REFUND_WORDS):
                hint_keyword_parts.append(cleaned)
    if not items:
        _, cwork = extract_date(text, today)
        _, cwork = extract_currency(cwork)
        items.append(
            {
                "action": "create",
                "type": "refund",
                "amount": None,
                "currency": base_currency,
                "transaction_at": (hint_date or today).isoformat(),
                "note": "",
                "category_name": None,
                "confidence": 0.4,
                "needs_confirmation": True,
                "warnings": ["missing_amount"],
                "raw_text": text,
                "_title_work": cwork,
            }
        )
    keyword = "".join(hint_keyword_parts).strip()
    for it in items:
        work = it.pop("_title_work", "")
        title = clean_title(work)
        if not title or title in ("退款", "退", "钱", "退货"):
            title = "退款"
        it["note"] = title
        it["refund_hint"] = {"date": hint_date.isoformat() if hint_date else None, "keyword": keyword}
    return items


def parse_items(text: str, today: date, base_currency: str) -> list[dict]:
    clauses = [c.strip() for c in re.split(r"[,;\n]+", text) if c.strip()]
    items: list[dict] = []
    for clause in clauses:
        cdate, work = extract_date(clause, today)
        ccode, work2 = extract_currency(work)
        amount, fuzzy, raw_amount = extract_amount(work2)
        tx_type = detect_type(clause)
        title = clean_title(work2)
        if not title:
            title = {"expense": "消费", "income": "收入", "refund": "退款"}.get(tx_type, "消费")
        warnings: list[str] = []
        if amount is None:
            warnings.append("missing_amount")
        if fuzzy:
            warnings.append("fuzzy_amount")
        confidence = 0.95
        if amount is None:
            confidence = 0.35
        elif fuzzy:
            confidence = 0.6
        if ccode is None:
            confidence = min(confidence, 0.85)
        cat_name = suggest_category_name(clause, tx_type)
        items.append(
            {
                "action": "create",
                "type": tx_type,
                "amount": amount,
                "currency": ccode or base_currency,
                "transaction_at": (cdate or today).isoformat(),
                "note": title,
                "category_name": cat_name,
                "confidence": confidence,
                "needs_confirmation": bool(warnings),
                "warnings": warnings,
                "raw_text": clause,
            }
        )
    return items


CORRECTION_A = re.compile(
    r"^(?P<subj>.*?)(?:不是|不再是)\s*(?P<old>\d+(?:\.\d+)?|[零一二两三四五六七八九十百千万]+)\s*(?:元|块|块钱)?\s*[;,]?\s*(?:而是|是|应该是|应为|改成了?|改为)\s*(?P<new>\d+(?:\.\d+)?|[零一二两三四五六七八九十百千万]+)"
)
CORRECTION_B = re.compile(
    r"^(?:把|将)?(?P<subj>.*?)从\s*(?P<old>\d+(?:\.\d+)?|[零一二两三四五六七八九十百千万]+)\s*(?:元|块|块钱)?\s*(?:改成了?|改为|修改为|换成|调成了?|调整为)\s*(?P<new>\d+(?:\.\d+)?|[零一二两三四五六七八九十百千万]+)"
)
CORRECTION_C = re.compile(
    r"^(?:把|将)?(?P<subj>.*?)(?:改成了?|改为|修改为|换成|调成了?|调整为)\s*(?P<new>\d+(?:\.\d+)?|[零一二两三四五六七八九十百千万]+)"
)


def try_parse_correction(text: str, today: date) -> dict | None:
    """识别"不是30，是20"、"把今天午餐从25元改为20元"等纠正语句。"""
    if not any(k in text for k in ("不是", "不再是", "改为", "改成", "修改为", "换成", "调成", "调整为")):
        return None
    m = CORRECTION_A.search(text) or CORRECTION_B.search(text)
    if m is None:
        m = CORRECTION_C.search(text)
    if m is None:
        return None
    groups = m.groupdict()
    new_amt = _cn_to_number(groups.get("new") or "")
    if new_amt is None or new_amt <= 0:
        return None
    old_amt = _cn_to_number(groups["old"]) if groups.get("old") else None
    subj = (groups.get("subj") or "").strip()
    d, subj_rest = extract_date(subj, today)
    subj_rest = re.sub(r"^(?:把|将)|(?:的|这笔|那笔|账单|消费|支出|记录|金额|从|元|块|钱|那笔账单)+$", "", subj_rest)
    subj_rest = re.sub(r"[\s,.;:!?、]+", "", subj_rest)
    return {
        "kind": "correction",
        "subject": subj_rest,
        "date": d.isoformat() if d else None,
        "old_amount": old_amt,
        "new_amount": new_amt,
        "raw_text": text,
    }


def parse_text(text: str, today: date, base_currency: str) -> dict:
    """返回 {kind, items, correction, warnings}。kind: items | correction | clarification。"""
    norm = normalize(text)
    correction = try_parse_correction(norm, today)
    if correction is not None:
        return {"kind": "correction", "correction": correction, "items": [], "warnings": []}
    if any(w in norm for w in REFUND_WORDS):
        items = parse_refund(norm, today, base_currency)
    else:
        items = parse_items(norm, today, base_currency)
    warnings: list[str] = []
    for it in items:
        warnings.extend(it.get("warnings", []))
    return {"kind": "items", "correction": None, "items": items, "warnings": warnings}
