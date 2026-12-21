"""M4：交易 CRUD、批量原子性、退款规则、软删除与恢复、审计、列表筛选、日历、导出、附件由前端处理。"""
from tests.conftest import today_local
from tests.utils import add_tx, cats_by_name


def _seed(client, register_user, name="txuser"):
    u = register_user(name)
    cats = cats_by_name(client, u["headers"], u["ledger_id"])
    inc = cats_by_name(client, u["headers"], u["ledger_id"], "income")
    return u, cats, inc


def test_crud_audit_restore(client, register_user):
    u, cats, inc = _seed(client, register_user)
    h, lid = u["headers"], u["ledger_id"]
    today = today_local()

    tx = add_tx(client, h, lid, amount="100", cat_id=cats["餐饮"]["id"], tx_at=today, note="午餐")
    assert tx["amount"] == "100.00"
    assert tx["category_name"] == "餐饮"
    assert tx["creator_name"] == "txuser"
    assert tx["transaction_date"] == today

    r = client.put(f"/api/v1/transactions/{tx['id']}", headers=h, json={"amount": "120.5", "note": "午餐加饮料"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["amount"] == "120.50"

    audits = client.get(f"/api/v1/transactions/{tx['id']}/audits", headers=h).json()["data"]
    assert [a["action"] for a in audits] == ["update", "create"]
    assert audits[0]["changes"] == {"amount": {"from": "100.00", "to": "120.50"}, "note": {"from": "午餐", "to": "午餐加饮料"}}

    # 软删除：默认列表不可见，include_deleted 可见，详情仅管理者可见
    assert client.delete(f"/api/v1/transactions/{tx['id']}", headers=h).status_code == 200
    listed = client.get(f"/api/v1/transactions?ledger_id={lid}", headers=h).json()["data"]
    assert listed["total"] == 0
    listed_all = client.get(f"/api/v1/transactions?ledger_id={lid}&include_deleted=true", headers=h).json()["data"]
    assert listed_all["total"] == 1 and listed_all["items"][0]["deleted_at"] is not None
    assert client.delete(f"/api/v1/transactions/{tx['id']}", headers=h).status_code == 409
    # 统计不包含已删除账单
    ov = client.get(f"/api/v1/statistics/overview?ledger_id={lid}", headers=h).json()["data"]
    assert ov["expense"] == "0.00"

    # 恢复
    r = client.post(f"/api/v1/transactions/{tx['id']}/restore", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["deleted_at"] is None
    audits = client.get(f"/api/v1/transactions/{tx['id']}/audits", headers=h).json()["data"]
    assert [a["action"] for a in audits] == ["restore", "delete", "update", "create"]
    # 恢复后又出现在统计中
    ov = client.get(f"/api/v1/statistics/overview?ledger_id={lid}", headers=h).json()["data"]
    assert ov["expense"] == "120.50"

    # 参数校验
    base = {"type": "expense", "amount": "10", "transaction_at": today}
    assert client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h, json={**base, "amount": "0"}).status_code == 422
    assert client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h, json={**base, "amount": "-5"}).status_code == 422
    assert client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h, json={**base, "amount": "1.1234567"}).status_code == 422
    assert client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h, json={**base, "currency": "XYZ"}).status_code == 422
    assert client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h, json={**base, "transaction_at": "not-a-date"}).status_code == 422
    assert client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h, json={**base, "category_id": inc["工资"]["id"]}).status_code == 422
    assert client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h, json={**base, "note": "x" * 256}).status_code == 422
    assert client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h, json={**base, "type": "refund"}).status_code == 422


def test_refund_rules(client, register_user):
    u, cats, inc = _seed(client, register_user, "refunduser")
    h, lid = u["headers"], u["ledger_id"]
    today = today_local()

    original = add_tx(client, h, lid, amount="100", cat_id=cats["餐饮"]["id"], tx_at=today, note="聚餐")

    # 退款必须关联原支出
    body = {"type": "refund", "amount": "10", "transaction_at": today}
    r = client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h, json=body)
    assert r.status_code == 422 and r.json()["code"] == 42212
    # 关联到收入账单 -> 非法
    income = add_tx(client, h, lid, tx_type="income", amount="100", cat_id=inc["工资"]["id"], tx_at=today, note="工资")
    r = client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h, json={**body, "refund_of_id": income["id"]})
    assert r.status_code == 422 and r.json()["code"] == 42212
    # 币种必须一致
    r = client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h, json={**body, "amount": "10", "refund_of_id": original["id"], "currency": "USD"})
    assert r.status_code == 422 and r.json()["code"] == 42214

    # 部分退款 40 + 60 恰好等于原支出
    r1 = add_tx(client, h, lid, tx_type="refund", amount="40", tx_at=today, note="退款1", refund_of_id=original["id"])
    assert r1["refund_of_id"] == original["id"]
    assert r1["category_id"] == original["category_id"]  # 未指定分类时继承原支出分类
    r2 = add_tx(client, h, lid, tx_type="refund", amount="60", tx_at=today, note="退款2", refund_of_id=original["id"])
    assert r2["amount"] == "60.00"
    # 超过累计可退款余额 -> 422
    over = add_tx(client, h, lid, tx_type="refund", amount="0.01", tx_at=today, refund_of_id=original["id"], expect=422)
    assert over["code"] == 42211
    assert over["details"]["remaining_refundable"] == "0.00"

    # 原支出存在有效退款时：不能删除、不能降额、不能改币种、不能改类型
    assert client.delete(f"/api/v1/transactions/{original['id']}", headers=h).status_code == 422
    r = client.put(f"/api/v1/transactions/{original['id']}", headers=h, json={"amount": "99.99"})
    assert r.status_code == 422 and r.json()["code"] == 42211
    r = client.put(f"/api/v1/transactions/{original['id']}", headers=h, json={"currency": "USD"})
    assert r.status_code == 422 and r.json()["code"] == 42214
    r = client.put(f"/api/v1/transactions/{original['id']}", headers=h, json={"type": "income"})
    assert r.status_code == 422 and r.json()["code"] == 42213
    # 修改备注不受影响，且留下审计
    assert client.put(f"/api/v1/transactions/{original['id']}", headers=h, json={"note": "聚餐(含退款)"}).status_code == 200

    # 修改退款金额：剩余可退 = 100 - 40 = 60，改到 70 超限
    r = client.put(f"/api/v1/transactions/{r2['id']}", headers=h, json={"amount": "70"})
    assert r.status_code == 422 and r.json()["code"] == 42211
    assert client.put(f"/api/v1/transactions/{r2['id']}", headers=h, json={"amount": "50"}).status_code == 200

    # 退款不能指向其他账本的账单
    other = register_user("other_ledger_user")
    other_tx = add_tx(client, other["headers"], other["ledger_id"], amount="50", tx_at=today)
    r = client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h, json={**body, "refund_of_id": other_tx["id"]})
    assert r.status_code == 422 and r.json()["code"] == 42210

    # 删除全部有效退款后原支出才可删除
    assert client.delete(f"/api/v1/transactions/{r1['id']}", headers=h).status_code == 200
    assert client.delete(f"/api/v1/transactions/{original['id']}", headers=h).status_code == 422  # 仍有 50 退款
    assert client.delete(f"/api/v1/transactions/{r2['id']}", headers=h).status_code == 200
    assert client.delete(f"/api/v1/transactions/{original['id']}", headers=h).status_code == 200

    # 原支出已删除时，不能恢复其退款
    r = client.post(f"/api/v1/transactions/{r2['id']}/restore", headers=h)
    assert r.status_code == 422 and r.json()["code"] == 42210
    # 先恢复原支出，再恢复退款成功
    assert client.post(f"/api/v1/transactions/{original['id']}/restore", headers=h).status_code == 200
    r = client.post(f"/api/v1/transactions/{r2['id']}/restore", headers=h)
    assert r.status_code == 200, r.text
    # 恢复后累计可退款余额再次被校验：再退 51 超出（已退 50 + 原 100 → 剩 50）
    over2 = add_tx(client, h, lid, tx_type="refund", amount="51", tx_at=today, refund_of_id=original["id"], expect=422)
    assert over2["code"] == 42211


def test_batch_atomic_and_filters_calendar_export(client, register_user):
    u, cats, inc = _seed(client, register_user, "batchuser")
    h, lid = u["headers"], u["ledger_id"]

    r = client.post(
        f"/api/v1/transactions/batch?ledger_id={lid}",
        headers=h,
        json={"items": [
            {"type": "expense", "amount": "12", "transaction_at": "2026-06-01", "note": "早餐", "category_id": cats["餐饮"]["id"]},
            {"type": "expense", "amount": "30", "transaction_at": "2026-06-02", "note": "打车", "category_id": cats["交通"]["id"], "currency": "CNY"},
            {"type": "income", "amount": "5000", "transaction_at": "2026-06-05", "note": "工资", "category_id": inc["工资"]["id"]},
        ]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["data"]["count"] == 3

    # 原子性：第二条是非法的无原支出退款 -> 整批回滚，第一条也不能落库
    r = client.post(
        f"/api/v1/transactions/batch?ledger_id={lid}",
        headers=h,
        json={"items": [
            {"type": "expense", "amount": "99", "transaction_at": "2026-06-03", "note": "不应落库"},
            {"type": "refund", "amount": "10", "transaction_at": "2026-06-03", "note": "非法退款"},
        ]},
    )
    assert r.status_code == 422
    listed = client.get(f"/api/v1/transactions?ledger_id={lid}", headers=h).json()["data"]
    assert listed["total"] == 3
    assert all("不应落库" not in i["note"] for i in listed["items"])

    # 筛选
    q = f"/api/v1/transactions?ledger_id={lid}"
    assert client.get(q + "&type=income", headers=h).json()["data"]["total"] == 1
    assert client.get(q + "&type=expense", headers=h).json()["data"]["total"] == 2
    assert client.get(q + f"&category_id={cats['餐饮']['id']}", headers=h).json()["data"]["total"] == 1
    assert client.get(q + "&currency=CNY", headers=h).json()["data"]["total"] == 3
    assert client.get(q + "&currency=USD", headers=h).json()["data"]["total"] == 0
    assert client.get(q + "&keyword=打车", headers=h).json()["data"]["total"] == 1
    assert client.get(q + "&keyword=%25", headers=h).json()["data"]["total"] == 0  # 通配符被转义
    assert client.get(q + "&min_amount=20&max_amount=100", headers=h).json()["data"]["total"] == 1
    assert client.get(q + "&start_date=2026-06-01&end_date=2026-06-02", headers=h).json()["data"]["total"] == 2
    assert client.get(q + "&start_date=2026-06-02", headers=h).json()["data"]["total"] == 2
    assert client.get(q + "&end_date=2026-06-01", headers=h).json()["data"]["total"] == 1
    # 排序：时间倒序 + 分页
    p1 = client.get(q + "&page_size=2&page=1", headers=h).json()["data"]
    p2 = client.get(q + "&page_size=2&page=2", headers=h).json()["data"]
    assert p1["total"] == 3 and p1["pages"] == 2 and len(p1["items"]) == 2 and len(p2["items"]) == 1
    assert p1["items"][0]["transaction_date"] == "2026-06-05"
    assert client.get(q + "&page_size=101", headers=h).status_code == 422
    assert client.get(q + "&min_amount=100&max_amount=10", headers=h).status_code == 400

    # 日历
    cal = client.get(f"/api/v1/transactions/calendar?ledger_id={lid}&year=2026&month=6", headers=h)
    assert cal.status_code == 200, cal.text
    days = {d["date"]: d for d in cal.json()["data"]["days"]}
    assert days["2026-06-01"]["by_currency"]["CNY"]["expense"] == 12.0
    assert days["2026-06-05"]["by_currency"]["CNY"]["income"] == 5000.0
    assert days["2026-06-02"]["count"] == 1

    # 导出 CSV：带 UTF-8 BOM、表头和数据
    exp = client.get(f"/api/v1/transactions/export?ledger_id={lid}", headers=h)
    assert exp.status_code == 200
    assert "attachment" in exp.headers["content-disposition"]
    assert exp.content.startswith("\ufeff".encode("utf-8"))
    text = exp.content.decode("utf-8-sig")
    lines = [l for l in text.splitlines() if l.strip()]
    assert lines[0].startswith("交易ID,类型,金额,币种,分类,交易时间,备注,记录人")
    assert len(lines) == 4  # 表头 + 3 条
    assert "工资" in text and "打车" in text
    # 导出同样支持筛选
    exp2 = client.get(f"/api/v1/transactions/export?ledger_id={lid}&type=income", headers=h)
    lines2 = [l for l in exp2.content.decode("utf-8-sig").splitlines() if l.strip()]
    assert len(lines2) == 2
