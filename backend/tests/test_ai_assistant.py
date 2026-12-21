"""M7（下）：AI 财务助手受控查询、多轮会话、周报月报、LLM 润色与降级。"""
import calendar
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.core.config import settings
from app.core.timeutil import local_today
from tests.utils import add_tx, cats_by_name


def _seed(client, register_user):
    u = register_user("assistant_user")
    h, lid = u["headers"], u["ledger_id"]
    cats = cats_by_name(client, h, lid)
    inc = cats_by_name(client, h, lid, "income")
    today = local_today("Asia/Shanghai")
    first = today.replace(day=1)
    prev_month_day = (first - timedelta(days=1)).replace(day=10)

    # 上月：餐饮 100（用于环比）
    add_tx(client, h, lid, amount="100", cat_id=cats["餐饮"]["id"], tx_at=prev_month_day.isoformat(), note="上月餐饮")
    # 本月
    add_tx(client, h, lid, tx_type="income", amount="6000", cat_id=inc["工资"]["id"], tx_at=today.isoformat(), note="工资")
    add_tx(client, h, lid, amount="200", cat_id=cats["餐饮"]["id"], tx_at=today.isoformat(), note="聚餐")
    add_tx(client, h, lid, amount="100", cat_id=cats["娱乐"]["id"], tx_at=today.isoformat(), note="电影")
    traffic = add_tx(client, h, lid, amount="300", cat_id=cats["交通"]["id"], tx_at=today.isoformat(), note="高铁")
    add_tx(client, h, lid, tx_type="refund", amount="50", tx_at=today.isoformat(), refund_of_id=traffic["id"], note="退票")
    # 预算：总预算 2000，餐饮预算 500
    for body in (
        {"ledger_id": lid, "period_type": "month", "amount": "2000", "start_date": first.isoformat()},
        {"ledger_id": lid, "period_type": "month", "amount": "500", "category_id": cats["餐饮"]["id"], "start_date": first.isoformat()},
    ):
        r = client.post("/api/v1/budgets", headers=h, json=body)
        assert r.status_code == 200, r.text
    return u, h, lid, today, first


def _chat(client, h, lid, message, conversation_id=None):
    body = {"ledger_id": lid, "message": message}
    if conversation_id is not None:
        body["conversation_id"] = conversation_id
    r = client.post("/api/v1/ai/assistant/chat", headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_assistant_controlled_queries(client, register_user):
    u, h, lid, today, first = _seed(client, register_user)

    # 1) 本月总支出（净支出口径，扣除退款）
    d = _chat(client, h, lid, "我这个月一共花了多少钱？")
    assert d["facts"]["query"] == "total_expense"
    assert d["facts"]["currency"] == "CNY"
    assert d["facts"]["expense"] == "600.00" and d["facts"]["refund"] == "50.00" and d["facts"]["net_expense"] == "550.00"
    assert "550.00" in d["answer"] and "退款" in d["answer"]
    assert d["generated_by"] == "template"
    assert d["message"]["role"] == "assistant" and d["message"]["facts"]["query"] == "total_expense"
    conv_id = d["conversation_id"]

    # 2) 指定分类支出
    d = _chat(client, h, lid, "本月餐饮支出是多少？", conv_id)
    assert d["conversation_id"] == conv_id
    assert d["facts"]["query"] == "category_expense" and d["facts"]["category_name"] == "餐饮"
    assert d["facts"]["category"]["amount"] == "200.00" and d["facts"]["category"]["share_percent"] == 36.36
    assert "200.00" in d["answer"] and "36.4%" in d["answer"]

    # 3) 分类占比
    d = _chat(client, h, lid, "娱乐消费占比多少？", conv_id)
    assert d["facts"]["query"] == "category_share"
    assert d["facts"]["category"]["amount"] == "100.00" and d["facts"]["category"]["share_percent"] == 18.18
    assert d["facts"]["total_expense"] == "550.00"
    assert "18.2%" in d["answer"]

    # 4) 哪一天消费最高（按当日总支出）
    d = _chat(client, h, lid, "哪一天消费最高？", conv_id)
    assert d["facts"]["query"] == "highest_expense_day"
    assert d["facts"]["highest_expense_day"] == {"date": today.isoformat(), "amount": "600.00"}
    assert today.isoformat() in d["answer"] and "600.00" in d["answer"]

    # 5) 预算剩余
    d = _chat(client, h, lid, "距离预算还剩多少钱？", conv_id)
    assert d["facts"]["query"] == "budget_remaining"
    budgets = {b["category_name"]: b for b in d["facts"]["budgets"]}
    assert budgets["总预算"]["amount"] == "2000.00" and budgets["总预算"]["spent"] == "550.00"
    assert budgets["总预算"]["remaining"] == "1450.00" and budgets["总预算"]["usage_percent"] == 27.5
    assert budgets["餐饮"]["remaining"] == "300.00"
    assert "1450.00" in d["answer"] and "300.00" in d["answer"]

    # 6) 按目前速度预测月底支出
    d = _chat(client, h, lid, "按目前速度月底可能花多少？", conv_id)
    assert d["facts"]["query"] == "budget_forecast"
    total_fc = next(b for b in d["facts"]["budgets"] if b["category_name"] == "总预算")
    dim = calendar.monthrange(today.year, today.month)[1]
    projected6 = (Decimal("550") / Decimal(today.day) * Decimal(dim)).quantize(Decimal("0.000001"))
    expected = str(projected6.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    assert total_fc["forecast"]["projected_spent"] == expected
    assert total_fc["forecast"]["projected_exceed"] is False  # 预测 550/20*31 ≈ 852.5 < 2000
    assert expected in d["answer"]

    # 7) 与上期对比
    d = _chat(client, h, lid, "最近消费是否增加？", conv_id)
    assert d["facts"]["query"] == "comparison"
    assert d["facts"]["current"]["net_expense"] == "550.00"
    assert d["facts"]["previous"]["net_expense"] == "100.00"
    assert d["facts"]["deltas"]["net_expense"]["delta"] == "450.00"
    assert d["facts"]["deltas"]["net_expense"]["delta_percent"] == 450.0
    assert "增加" in d["answer"]

    # 8) 总结
    d = _chat(client, h, lid, "帮我总结本月消费", conv_id)
    assert d["facts"]["query"] == "summary"
    assert d["facts"]["digits"]["net_expense"] == "550.00"
    assert d["facts"]["digits"]["income"] == "6000.00"
    assert d["facts"]["digits"]["balance"] == "5450.00"
    assert d["facts"]["expense_categories"][0]["category_name"] == "交通"
    assert "550.00" in d["answer"] and "6000.00" in d["answer"]

    # 9) 收入查询
    d = _chat(client, h, lid, "本月收入有多少？", conv_id)
    assert d["facts"]["query"] == "income" and d["facts"]["income"] == "6000.00"

    # 会话与消息持久化
    detail = client.get(f"/api/v1/ai/conversations/{conv_id}", headers=h)
    assert detail.status_code == 200, detail.text
    msgs = detail.json()["data"]["messages"]
    assert len(msgs) == 18  # 9 轮问答
    assert msgs[0]["role"] == "user" and msgs[1]["role"] == "assistant"
    convs = client.get(f"/api/v1/ai/conversations?ledger_id={lid}&conversation_type=assistant", headers=h).json()["data"]
    assert [c["id"] for c in convs] == [conv_id]
    # 他人不能读取该会话
    other = register_user("assistant_other")
    assert client.get(f"/api/v1/ai/conversations/{conv_id}", headers=other["headers"]).status_code == 404
    # 空消息 / 不属于当前账本的会话
    assert client.post("/api/v1/ai/assistant/chat", headers=h, json={"ledger_id": lid, "message": "   "}).status_code == 400
    assert client.post("/api/v1/ai/assistant/chat", headers=other["headers"], json={"ledger_id": other["ledger_id"], "message": "总结", "conversation_id": conv_id}).status_code == 404


def test_reports_week_and_month(client, register_user):
    u, h, lid, today, first = _seed(client, register_user)

    r = client.post("/api/v1/ai/reports", headers=h, json={"ledger_id": lid, "period": "month"})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["period"] == "month" and d["label"] == "月报"
    assert d["start_date"] == first.isoformat()
    assert d["end_date"] == today.replace(day=calendar.monthrange(today.year, today.month)[1]).isoformat()
    assert d["currency"] == "CNY" and d["generated_by"] == "template"
    f = d["facts"]
    assert f["overview"]["net_expense"] == "550.00" and f["overview"]["income"] == "6000.00"
    assert f["previous_overview"]["net_expense"] == "100.00"
    assert f["deltas"]["net_expense"]["delta"] == "450.00"
    assert f["top_expense_categories"][0]["category_name"] == "交通"
    assert f["biggest_expense"]["amount"] == "300.00" and f["biggest_expense"]["note"] == "高铁"
    assert {b["category_name"] for b in f["budgets"]} == {"总预算", "餐饮"}
    assert any(c["category_name"] == "餐饮" for c in f["unusual_categories"])  # 100 -> 200，增长 100%
    assert "550.00" in d["report"] and "收支总览" in d["report"]

    # 月报保存在会话中
    convs = client.get(f"/api/v1/ai/conversations?ledger_id={lid}&conversation_type=report", headers=h).json()["data"]
    assert len(convs) == 1 and convs[0]["id"] == d["conversation_id"]
    detail = client.get(f"/api/v1/ai/conversations/{d['conversation_id']}", headers=h).json()["data"]
    assert detail["messages"][0]["role"] == "assistant"
    assert detail["messages"][0]["facts"]["report"]["overview"]["net_expense"] == "550.00"

    # 周报
    r = client.post("/api/v1/ai/reports", headers=h, json={"ledger_id": lid, "period": "week", "reference_date": today.isoformat()})
    assert r.status_code == 200, r.text
    w = r.json()["data"]
    monday = today - timedelta(days=today.weekday())
    assert w["label"] == "周报" and w["start_date"] == monday.isoformat()
    assert w["end_date"] == (monday + timedelta(days=6)).isoformat()

    # 其他成员无权在别人的账本生成报告
    other = register_user("report_other")
    r = client.post("/api/v1/ai/reports", headers=other["headers"], json={"ledger_id": lid, "period": "month"})
    assert r.status_code == 403


def test_llm_narration_uses_facts_and_disabled_switch(client, register_user, monkeypatch, db):
    import app.services.assistant_service as assistant_service
    import app.services.report_service as report_service
    from app.models import SystemSetting

    u, h, lid, today, first = _seed(client, register_user)

    prompts = []

    def fake_chat(system, user, db=None):
        prompts.append((system, user))
        return "这是基于统计事实生成的回答。", None

    monkeypatch.setattr(assistant_service, "chat_text", fake_chat)
    monkeypatch.setattr(report_service, "chat_text", fake_chat)
    monkeypatch.setattr(settings, "LLM_API_KEY", "test-key")

    d = _chat(client, h, lid, "我这个月一共花了多少钱？")
    assert d["generated_by"] == "llm"
    assert d["answer"] == "这是基于统计事实生成的回答。"
    # 送给模型的只有统计事实，且事实中的数字未变
    assert d["facts"]["net_expense"] == "550.00"
    assert len(prompts) == 1
    assert "550.00" in prompts[0][1] and "不得编造" in prompts[0][0]
    assert d["message"]["facts"]["query"] == "total_expense"

    r = client.post("/api/v1/ai/reports", headers=h, json={"ledger_id": lid, "period": "month"})
    assert r.status_code == 200
    rep = r.json()["data"]
    assert rep["generated_by"] == "llm" and rep["report"] == "这是基于统计事实生成的回答。"
    assert rep["facts"]["overview"]["net_expense"] == "550.00"

    # 大模型调用失败 -> 自动降级为模板回答，不中断请求
    monkeypatch.setattr(assistant_service, "chat_text", lambda system, user, db=None: (None, "llm_timeout"))
    d = _chat(client, h, lid, "距离预算还剩多少钱？")
    assert d["generated_by"] == "template" and "1450.00" in d["answer"]

    # 管理员关闭 AI 开关 -> 助手与报告接口返回 403
    db.add(SystemSetting(key="ai_enabled", value=False))
    db.commit()
    r = client.post("/api/v1/ai/assistant/chat", headers=h, json={"ledger_id": lid, "message": "总结本月消费"})
    assert r.status_code == 403
    r = client.post("/api/v1/ai/reports", headers=h, json={"ledger_id": lid, "period": "month"})
    assert r.status_code == 403
