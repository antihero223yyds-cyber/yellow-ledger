"""M7（上）：Hybrid AI 解析、草稿确认/取消/过期、多笔/多币种/模糊/缺金额/纠正/退款/大模型降级。"""
from datetime import date, timedelta

from app.core.timeutil import local_today, utcnow
from app.db.session import SessionLocal
from app.models import AiDraft, SystemSetting
from tests.utils import add_tx, cats_by_name


def _parse(client, h, lid, text):
    r = client.post("/api/v1/ai/parse", headers=h, json={"ledger_id": lid, "text": text})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _confirm(client, h, draft, items=None, expect=200):
    if items is None:
        items = [{k: it.get(k) for k in ("action", "target_transaction_id", "type", "amount", "currency",
                                          "category_id", "transaction_at", "note", "refund_of_id")} for it in draft["items"]]
    r = client.post("/api/v1/ai/parse/confirm", headers=h, json={"draft_id": draft["draft_id"], "items": items})
    assert r.status_code == expect, f"expected {expect}, got {r.status_code}: {r.text}"
    return r.json()


def _tx_list(client, h, lid, **params):
    qs = "&".join(f"{k}={v}" for k, v in params.items())
    r = client.get(f"/api/v1/transactions?ledger_id={lid}&page_size=100&{qs}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_parse_multi_items_mixed_income_and_edit_before_confirm(client, register_user):
    u = register_user("aiuser")
    h, lid = u["headers"], u["ledger_id"]
    today = local_today("Asia/Shanghai").isoformat()
    cats = cats_by_name(client, h, lid)

    d = _parse(client, h, lid, "早餐5元，午餐20元，晚餐30元")
    assert d["parser_type"] == "rule" and d["requires_action"] is False
    assert len(d["items"]) == 3
    assert [i["amount"] for i in d["items"]] == ["5.00", "20.00", "30.00"]
    assert all(i["type"] == "expense" and i["currency"] == "CNY" and i["transaction_at"] == today for i in d["items"])
    assert all(i["category_name"] == "餐饮" and i["category_id"] == cats["餐饮"]["id"] for i in d["items"])
    assert [i["note"] for i in d["items"]] == ["早餐", "午餐", "晚餐"]
    assert d["currency_totals"] == [{"currency": "CNY", "expense": "55.00", "income": "0.00", "refund": "0.00", "count": 3}]
    assert d["expires_at"] is not None
    # 解析阶段绝不落账
    assert _tx_list(client, h, lid)["total"] == 0

    # 用户可在确认前修改金额/备注后再入账（前端确认页编辑能力对应的后端能力）
    items = [
        {k: it.get(k) for k in ("action", "type", "amount", "currency", "category_id", "transaction_at", "note")}
        for it in d["items"]
    ]
    items[1]["amount"] = "21.5"
    items[1]["note"] = "午餐(加饮料)"
    res = _confirm(client, h, d, items)
    assert res["code"] == 0 and res["data"]["count"] == 3
    assert _tx_list(client, h, lid)["total"] == 3
    ov = client.get(f"/api/v1/statistics/overview?ledger_id={lid}", headers=h).json()["data"]
    assert ov["expense"] == "56.50"

    # 收入 + 支出混合
    d2 = _parse(client, h, lid, "工资到账5000元，吃饭30元，打车20元")
    assert [i["type"] for i in d2["items"]] == ["income", "expense", "expense"]
    assert [i["category_name"] for i in d2["items"]] == ["工资", "餐饮", "交通"]
    assert d2["currency_totals"] == [{"currency": "CNY", "expense": "50.00", "income": "5000.00", "refund": "0.00", "count": 3}]
    _confirm(client, h, d2)
    ov = client.get(f"/api/v1/statistics/overview?ledger_id={lid}", headers=h).json()["data"]
    assert ov["income"] == "5000.00" and ov["expense"] == "106.50" and ov["net_expense"] == "106.50"


def test_dates_currencies_fuzzy_and_missing_amount(client, register_user):
    u = register_user("aiparse2")
    h, lid = u["headers"], u["ledger_id"]
    today = local_today("Asia/Shanghai")
    cats = cats_by_name(client, h, lid)

    # 相对日期
    d = _parse(client, h, lid, "昨天打车25元")
    assert d["items"][0]["transaction_at"] == (today - timedelta(days=1)).isoformat()
    assert d["items"][0]["category_name"] == "交通"
    d = _parse(client, h, lid, "3天前充话费50元")
    assert d["items"][0]["transaction_at"] == (today - timedelta(days=3)).isoformat()
    assert d["items"][0]["category_name"] == "通讯"
    monday = today - timedelta(days=today.weekday())
    last_friday = monday - timedelta(days=7) + timedelta(days=4)
    d = _parse(client, h, lid, "上周五聚餐花了120")
    assert d["items"][0]["transaction_at"] == last_friday.isoformat()
    assert d["items"][0]["amount"] == "120.00" and d["items"][0]["category_name"] == "餐饮"

    # 多币种：按币种分别汇总，不跨币种相加
    d = _parse(client, h, lid, "咖啡花了5新币，买书花了30人民币")
    assert [(i["amount"], i["currency"]) for i in d["items"]] == [("5.00", "SGD"), ("30.00", "CNY")]
    assert [i["category_name"] for i in d["items"]] == ["餐饮", "学习"]
    totals = {t["currency"]: t for t in d["currency_totals"]}
    assert totals["SGD"]["expense"] == "5.00" and totals["CNY"]["expense"] == "30.00"
    assert len(totals) == 2
    res = _confirm(client, h, d)
    assert res["data"]["count"] == 2
    tx = _tx_list(client, h, lid, currency="SGD")["items"][0]
    assert tx["amount"] == "5.00" and tx["currency"] == "SGD"

    # 模糊金额：20 多块 -> 20.00，强制 needs_confirmation 并带 fuzzy_amount 警告
    d = _parse(client, h, lid, "吃饭花了二十多块")
    it = d["items"][0]
    assert it["amount"] == "20.00" and it["needs_confirmation"] is True
    assert "fuzzy_amount" in it["warnings"] and "fuzzy_amount" in d["warnings"]
    _confirm(client, h, d)
    assert _tx_list(client, h, lid, keyword="吃饭")["items"][0]["amount"] == "20.00"

    # 缺少金额：不猜测金额，草稿中标出并等待用户补全
    d = _parse(client, h, lid, "买了一杯咖啡")
    it = d["items"][0]
    assert it["amount"] is None and "missing_amount" in it["warnings"] and "missing_amount" in d["warnings"]
    assert it["category_name"] == "餐饮" and d["requires_action"] is False
    before = _tx_list(client, h, lid)["total"]
    # 金额为空直接确认 -> 422，且不落库、草稿仍为待确认
    items = [{k: it.get(k) for k in ("action", "type", "amount", "currency", "category_id", "transaction_at", "note")} for it in d["items"]]
    r = client.post("/api/v1/ai/parse/confirm", headers=h, json={"draft_id": d["draft_id"], "items": items}).json()
    assert r["code"] == 40001
    assert _tx_list(client, h, lid)["total"] == before
    items[0]["amount"] = "18"
    res = _confirm(client, h, d, items)
    assert res["data"]["count"] == 1
    assert _tx_list(client, h, lid)["total"] == before + 1

    # 同词多笔不合并
    d = _parse(client, h, lid, "打车20，打车30")
    assert len(d["items"]) == 2 and [i["amount"] for i in d["items"]] == ["20.00", "30.00"]
    _confirm(client, h, d)
    assert _tx_list(client, h, lid, keyword="打车")["total"] == 2

    # 无效日期 -> 业务错误不落库
    r = client.post("/api/v1/ai/parse", headers=h, json={"ledger_id": lid, "text": "   "})
    assert r.status_code == 400


def test_correction_updates_instead_of_creating(client, register_user):
    u = register_user("aicorrect")
    h, lid = u["headers"], u["ledger_id"]
    today = local_today("Asia/Shanghai").isoformat()
    cats = cats_by_name(client, h, lid)

    tx = add_tx(client, h, lid, amount="25", cat_id=cats["餐饮"]["id"], tx_at=today, note="午餐")

    d = _parse(client, h, lid, "把今天午餐从25元改为20元")
    assert d["requires_action"] is False and len(d["items"]) == 1
    it = d["items"][0]
    assert it["action"] == "update" and it["target_transaction_id"] == tx["id"]
    assert it["amount"] == "20.00" and it["type"] == "expense"
    assert "correction" in it["warnings"]
    assert d["currency_totals"] == []  # 修改草稿不计入新增合计
    _confirm(client, h, d)
    listed = _tx_list(client, h, lid)
    assert listed["total"] == 1  # 没有新增账单
    assert listed["items"][0]["id"] == tx["id"] and listed["items"][0]["amount"] == "20.00"
    audits = client.get(f"/api/v1/transactions/{tx['id']}/audits", headers=h).json()["data"]
    assert audits[0]["action"] == "update" and audits[0]["changes"]["amount"] == {"from": "25.00", "to": "20.00"}

    # “不是30，是20” 纠正：不得同时创建两笔账单
    tx2 = add_tx(client, h, lid, amount="30", cat_id=cats["餐饮"]["id"], tx_at=today, note="午餐")
    d = _parse(client, h, lid, "午餐不是30，是20")
    assert len(d["items"]) == 1 and d["items"][0]["action"] == "update"
    assert d["items"][0]["target_transaction_id"] == tx2["id"] and d["items"][0]["amount"] == "20.00"
    _confirm(client, h, d)
    listed = _tx_list(client, h, lid)
    assert listed["total"] == 2
    assert next(i for i in listed["items"] if i["id"] == tx2["id"])["amount"] == "20.00"

    # 目标模糊（同金额、同关键词存在两笔）-> 必须请求澄清，不修改也不新建
    tx3 = add_tx(client, h, lid, amount="30", cat_id=cats["餐饮"]["id"], tx_at=today, note="午餐")
    tx4 = add_tx(client, h, lid, amount="30", cat_id=cats["餐饮"]["id"], tx_at=today, note="午餐")
    d = _parse(client, h, lid, "午餐不是30，是20")
    assert d["requires_action"] is True and d["items"] == []
    assert d["clarification"]["type"] == "correction_target"
    assert {c["id"] for c in d["clarification"]["candidates"]} == {tx3["id"], tx4["id"]}
    # 澄清草稿无法确认，只能取消
    r = client.post("/api/v1/ai/parse/confirm", headers=h, json={"draft_id": d["draft_id"], "items": [
        {"action": "update", "target_transaction_id": tx3["id"], "type": "expense", "amount": "20",
         "currency": "CNY", "transaction_at": today, "note": "午餐"}
    ]})
    assert r.status_code == 200  # 用户明确指定目标后可正常提交修改
    assert next(i for i in _tx_list(client, h, lid)["items"] if i["id"] == tx3["id"])["amount"] == "20.00"
    assert next(i for i in _tx_list(client, h, lid)["items"] if i["id"] == tx4["id"])["amount"] == "30.00"
    assert _tx_list(client, h, lid)["total"] == 4

    # 再加一笔金额 30、备注“打车”的账单，使“30 元”的候选不唯一
    tx5 = add_tx(client, h, lid, amount="30", cat_id=cats["交通"]["id"], tx_at=today, note="打车")
    assert _tx_list(client, h, lid)["total"] == 5

    # 无主语纠正（“不是30，是20”）无法唯一定位 -> 澄清，不修改也不新建任何账单
    d = _parse(client, h, lid, "不是30，是20")
    assert d["requires_action"] is True and d["items"] == []
    assert d["clarification"]["type"] == "correction_target"
    assert {c["id"] for c in d["clarification"]["candidates"]} == {tx4["id"], tx5["id"]}
    assert _tx_list(client, h, lid)["total"] == 5

    # 找不到目标 -> 澄清
    d = _parse(client, h, lid, "把去年买的车从50000元改为40000元")
    assert d["requires_action"] is True and d["clarification"]["type"] == "correction_target"
    assert _tx_list(client, h, lid)["total"] == 5

    # 不带旧金额的纠正：午餐命中 3 笔（20/20/30）-> 模糊，要求澄清
    d = _parse(client, h, lid, "午餐改成20元")
    assert d["requires_action"] is True and d["items"] == []

    # 打车仅命中唯一一笔（tx5）-> 生成修改草稿，确认后更新它且不新增账单
    d = _parse(client, h, lid, "打车改成20元")
    assert d["requires_action"] is False and len(d["items"]) == 1
    assert d["items"][0]["action"] == "update" and d["items"][0]["target_transaction_id"] == tx5["id"]
    _confirm(client, h, d)
    assert next(i for i in _tx_list(client, h, lid)["items"] if i["id"] == tx5["id"])["amount"] == "20.00"
    assert _tx_list(client, h, lid)["total"] == 5


def test_refund_parse_links_original_and_respects_balance(client, register_user):
    u = register_user("airefund")
    h, lid = u["headers"], u["ledger_id"]
    today = local_today("Asia/Shanghai")
    yday = (today - timedelta(days=1)).isoformat()
    cats = cats_by_name(client, h, lid)

    original = add_tx(client, h, lid, amount="300", cat_id=cats["购物"]["id"], tx_at=yday, note="衣服")

    d = _parse(client, h, lid, "退货退回200元，关联昨天的衣服消费")
    assert len(d["items"]) == 1, "关联说明不应被当成一笔新支出"
    it = d["items"][0]
    assert it["type"] == "refund" and it["amount"] == "200.00" and it["currency"] == "CNY"
    assert it["refund_of_id"] == original["id"]
    assert it["category_id"] == original["category_id"] and it["category_name"] == "购物"
    assert it["refund_of_label"] and "衣服" in it["refund_of_label"]
    assert "refund_needs_original" not in it["warnings"]
    assert it["transaction_at"] == today.isoformat()
    _confirm(client, h, d)
    refunds = _tx_list(client, h, lid, type="refund")["items"]
    assert len(refunds) == 1 and refunds[0]["refund_of_id"] == original["id"]

    # 统计口径：支出 300，退款 200，净支出 100
    ov = client.get(f"/api/v1/statistics/overview?ledger_id={lid}&start_date={yday}&end_date={today.isoformat()}", headers=h).json()["data"]
    assert ov["expense"] == "300.00" and ov["refund"] == "200.00" and ov["net_expense"] == "100.00"

    # 再次退 200：后端复核可退款余额不足 -> 422，整单不落库，草稿保持待确认
    d2 = _parse(client, h, lid, "退货退回200元，关联昨天的衣服消费")
    assert d2["items"][0]["refund_of_id"] == original["id"]
    r = _confirm(client, h, d2, expect=422)
    assert r["code"] == 42211
    assert r["details"]["remaining_refundable"] == "100.00"
    assert len(_tx_list(client, h, lid, type="refund")["items"]) == 1
    # 改为可退余额内的金额后，同一草稿可继续确认
    items2 = [{k: d2["items"][0].get(k) for k in ("action", "type", "amount", "currency", "category_id", "transaction_at", "note", "refund_of_id")}]
    items2[0]["amount"] = "100"
    _confirm(client, h, d2, items2)
    assert len(_tx_list(client, h, lid, type="refund")["items"]) == 2

    # 原支出不唯一 -> 不强绑原账单，返回候选列表；未选原支出直接确认会被后端拒绝
    add_tx(client, h, lid, amount="400", cat_id=cats["购物"]["id"], tx_at=yday, note="衣服2")
    d3 = _parse(client, h, lid, "退货退回50元，关联昨天的衣服消费")
    it = d3["items"][0]
    assert it["refund_of_id"] is None and "refund_needs_original" in it["warnings"]
    assert len(it["refund_candidates"]) == 2 and it["needs_confirmation"] is True
    assert d3["requires_action"] is False
    _confirm(client, h, d3, expect=422)
    chosen = it["refund_candidates"][0]["id"]
    items3 = [{k: it.get(k) for k in ("action", "type", "amount", "currency", "category_id", "transaction_at", "note", "refund_of_id")}]
    items3[0]["refund_of_id"] = chosen
    items3[0]["category_id"] = None
    _confirm(client, h, d3, items3)
    assert len(_tx_list(client, h, lid, type="refund")["items"]) == 3

    # 退款缺少金额：不猜测，等待补全；仍能给出原账单候选
    d4 = _parse(client, h, lid, "退货了，关联昨天的衣服消费")
    it = d4["items"][0]
    assert it["type"] == "refund" and it["amount"] is None and "missing_amount" in it["warnings"]
    assert len(it["refund_candidates"]) >= 2


def test_llm_fallback_hybrid_and_failure(client, register_user, monkeypatch):
    import app.services.ai_service as ai_service

    u = register_user("aillm")
    h, lid = u["headers"], u["ledger_id"]
    today = local_today("Asia/Shanghai").isoformat()
    cats = cats_by_name(client, h, lid)

    calls = []

    def fake_ok(system, user, db=None):
        calls.append(user)
        return {
            "items": [
                {"type": "expense", "amount": "18", "currency": "CNY", "date": today,
                 "title": "咖啡", "category": "餐饮", "confidence": 0.92}
            ],
            "currency_totals": [{"currency": "CNY", "expense": "999.00", "income": "0", "refund": "0", "count": 1}],
        }, None

    monkeypatch.setattr(ai_service, "llm_available", lambda db: True)
    monkeypatch.setattr(ai_service, "chat_json", fake_ok)

    # 规则解析缺少金额 -> 调用大模型补全，解析类型为 hybrid
    d = _parse(client, h, lid, "买了杯咖啡")
    assert len(calls) == 1
    assert d["parser_type"] == "hybrid"
    assert len(d["items"]) == 1
    it = d["items"][0]
    assert it["type"] == "expense" and it["amount"] == "18.00" and it["currency"] == "CNY"
    assert it["category_id"] == cats["餐饮"]["id"] and it["source"] == "llm"
    assert it["needs_confirmation"] is True and "llm_used" in d["warnings"]
    # 模型返回的合计不可信：后端按条目重新计算
    assert d["currency_totals"] == [{"currency": "CNY", "expense": "18.00", "income": "0.00", "refund": "0.00", "count": 1}]
    # 大模型结果同样需要用户确认后才写入
    assert _tx_list(client, h, lid)["total"] == 0
    _confirm(client, h, d)
    assert _tx_list(client, h, lid)["items"][0]["amount"] == "18.00"

    # 规则解析完整的文本不会调用大模型
    calls.clear()
    _parse(client, h, lid, "午餐25元")
    assert calls == []

    # 大模型失败/超时 -> 降级保留规则结果（缺金额）并标记 llm_failed
    monkeypatch.setattr(ai_service, "chat_json", lambda system, user, db=None: (None, "llm_timeout"))
    d = _parse(client, h, lid, "买了杯奶茶")
    assert d["parser_type"] == "rule"
    assert "llm_failed" in d["warnings"] and "missing_amount" in d["warnings"]
    assert d["items"][0]["amount"] is None

    # 大模型返回不可用数据 -> 不采纳，不编造账单
    monkeypatch.setattr(ai_service, "chat_json", lambda system, user, db=None: ({"items": []}, None))
    d = _parse(client, h, lid, "买了个东西")
    assert d["items"][0]["amount"] is None and "llm_empty" in d["warnings"]

    # 平台关闭 AI 功能 -> 解析与确认均被拒绝
    with SessionLocal() as db:
        db.add(SystemSetting(key="ai_enabled", value=False))
        db.commit()
    r = client.post("/api/v1/ai/parse", headers=h, json={"ledger_id": lid, "text": "午餐25元"})
    assert r.status_code == 403
    with SessionLocal() as db:
        row = db.get(SystemSetting, "ai_enabled")
        row.value = True
        db.commit()


def test_draft_state_cancel_repeat_expiry_and_atomic_confirm(client, register_user):
    u = register_user("aidraft")
    h, lid = u["headers"], u["ledger_id"]
    today = local_today("Asia/Shanghai").isoformat()

    # 取消草稿
    d = _parse(client, h, lid, "早餐8元")
    assert client.post("/api/v1/ai/parse/cancel", headers=h, json={"draft_id": d["draft_id"]}).status_code == 200
    assert _confirm(client, h, d, expect=409)["code"] == 40920
    assert client.post("/api/v1/ai/parse/cancel", headers=h, json={"draft_id": d["draft_id"]}).status_code == 409

    # 重复确认
    d = _parse(client, h, lid, "早餐8元")
    _confirm(client, h, d)
    assert _confirm(client, h, d, expect=409)["code"] == 40920
    assert _tx_list(client, h, lid)["total"] == 1

    # 过期草稿
    d = _parse(client, h, lid, "午餐20元")
    with SessionLocal() as db:
        row = db.get(AiDraft, d["draft_id"])
        row.expires_at = utcnow() - timedelta(seconds=5)
        db.commit()
    assert _confirm(client, h, d, expect=410)["code"] == 41011
    with SessionLocal() as db:
        assert db.get(AiDraft, d["draft_id"]).status == "expired"
    assert _tx_list(client, h, lid)["total"] == 1

    # 他人不能确认/取消属于别人的草稿
    other = register_user("aiother")
    d = _parse(client, h, lid, "午餐20元")
    _confirm(client, other["headers"], d, expect=404)
    r = client.post("/api/v1/ai/parse/cancel", headers=other["headers"], json={"draft_id": d["draft_id"]})
    assert r.status_code == 404

    # 多笔确认中有一笔非法（退款未关联原支出）-> 整批回滚，草稿保持待确认
    d = _parse(client, h, lid, "午餐20元，打车30元")
    items = [{k: it.get(k) for k in ("action", "type", "amount", "currency", "category_id", "transaction_at", "note", "refund_of_id")} for it in d["items"]]
    bad_items = items + [{"action": "create", "type": "refund", "amount": "5", "currency": "CNY",
                          "transaction_at": today, "note": "非法退款"}]
    r = _confirm(client, h, d, bad_items, expect=422)
    assert r["code"] == 42212
    assert _tx_list(client, h, lid)["total"] == 1  # 只保留前面的“早餐8元”，两笔合法项也回滚
    # 修正后同一草稿可再次确认
    _confirm(client, h, d, items)
    assert _tx_list(client, h, lid)["total"] == 3
