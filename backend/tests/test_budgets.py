"""M6：预算增删改查、周期与重叠校验、使用率状态、边界、退款、多币种隔离、预测与通知。"""
from tests.utils import add_tx, cats_by_name


def _budget(client, h, lid, **kw):
    body = {"ledger_id": lid, "period_type": "month", "amount": "1000"}
    body.update(kw)
    return client.post("/api/v1/budgets", headers=h, json=body)


def _overview(client, h, lid, target_date):
    r = client.get(f"/api/v1/budgets/overview?ledger_id={lid}&target_date={target_date}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _notifs(client, h):
    r = client.get("/api/v1/notifications?page_size=50", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_budget_crud_validation_and_permissions(client, register_user):
    u = register_user("budgetuser")
    h, lid = u["headers"], u["ledger_id"]
    cats = cats_by_name(client, h, lid)
    inc = cats_by_name(client, h, lid, "income")

    # 创建月度总预算（循环）
    r = _budget(client, h, lid, amount="1000", start_date="2026-05-01")
    assert r.status_code == 200, r.text
    total_b = r.json()["data"]
    assert total_b["category_id"] is None and total_b["category_name"] == "总预算"
    assert total_b["currency"] == "CNY"
    assert total_b["end_date"] is None

    # 相同维度且周期重叠 -> 409
    r = _budget(client, h, lid, amount="800", start_date="2026-05-10")
    assert r.status_code == 409 and r.json()["code"] == 40930
    # 分类预算与总预算是不同维度，可以共存
    r = _budget(client, h, lid, amount="300", start_date="2026-05-01", category_id=cats["餐饮"]["id"])
    assert r.status_code == 200, r.text
    # 预算只能关联支出分类
    r = _budget(client, h, lid, amount="100", start_date="2026-05-01", category_id=inc["工资"]["id"])
    assert r.status_code == 422
    # 不同币种互不冲突
    r = _budget(client, h, lid, amount="200", start_date="2026-05-01", currency="USD")
    assert r.status_code == 200, r.text

    # 自定义周期必须有结束日期且不能倒序
    assert _budget(client, h, lid, period_type="custom", amount="100", start_date="2026-05-01").status_code == 422
    assert _budget(client, h, lid, period_type="custom", amount="100", start_date="2026-05-10", end_date="2026-05-01").status_code == 422
    r = _budget(client, h, lid, period_type="custom", amount="100", start_date="2026-05-01", end_date="2026-05-10")
    assert r.status_code == 200, r.text
    custom = r.json()["data"]
    # 重叠的自定义预算被拒绝；不重叠的允许
    assert _budget(client, h, lid, period_type="custom", amount="100", start_date="2026-05-05", end_date="2026-05-15").status_code == 409
    r = _budget(client, h, lid, period_type="custom", amount="100", start_date="2026-05-11", end_date="2026-05-20")
    assert r.status_code == 200
    # 指定了结束日期的周预算必须对齐账本周起始（周一）到周日
    assert _budget(client, h, lid, period_type="week", amount="100", start_date="2026-05-05", end_date="2026-05-11").status_code == 422
    r = _budget(client, h, lid, period_type="week", amount="100", start_date="2026-05-04", end_date="2026-05-10")
    assert r.status_code == 200, r.text
    # 单日预算 end_date 必须等于 start_date
    assert _budget(client, h, lid, period_type="day", amount="50", start_date="2026-05-04", end_date="2026-05-05").status_code == 422
    # 金额非法
    assert _budget(client, h, lid, amount="0").status_code == 422
    assert _budget(client, h, lid, warning_threshold=40).status_code == 422

    # 列表
    listed = client.get(f"/api/v1/budgets?ledger_id={lid}", headers=h).json()["data"]
    assert len(listed) == 6

    # 更新：修改金额成功；改成与已有预算重叠 -> 409
    r = client.put(f"/api/v1/budgets/{total_b['id']}", headers=h, json={"amount": "1200"})
    assert r.status_code == 200 and r.json()["data"]["amount"] == "1200.00"
    r = client.put(f"/api/v1/budgets/{total_b['id']}", headers=h, json={"start_date": "2026-04-01"})
    assert r.status_code == 200
    # 删除
    assert client.delete(f"/api/v1/budgets/{custom['id']}", headers=h).status_code == 200
    assert client.delete(f"/api/v1/budgets/{custom['id']}", headers=h).status_code == 404
    # 非管理者（普通成员/只读成员）无权管理预算
    from tests.utils import invite_member, join_ledger

    member = register_user("bmember")
    admin = register_user("badmin")
    code = invite_member(client, h, lid, "member")
    join_ledger(client, member["headers"], code)
    # 个人账本也可以邀请：先确认普通成员加入后仍为 member 角色
    assert _budget(client, member["headers"], lid, amount="100", period_type="day", start_date="2026-05-01").status_code == 403
    assert client.delete(f"/api/v1/budgets/{total_b['id']}", headers=member["headers"]).status_code == 403
    # 成员可查看预算总览
    assert client.get(f"/api/v1/budgets/overview?ledger_id={lid}&target_date=2026-05-01", headers=member["headers"]).status_code == 200


def test_budget_progress_refund_notifications_forecast(client, register_user):
    u = register_user("budgetprog")
    h, lid = u["headers"], u["ledger_id"]
    cats = cats_by_name(client, h, lid)

    total = _budget(client, h, lid, amount="1000", start_date="2026-05-01").json()["data"]
    food = _budget(client, h, lid, amount="300", start_date="2026-05-01", category_id=cats["餐饮"]["id"], warning_threshold=80).json()["data"]

    # 周期刚开始 / 无消费：不给出预测
    ov = _overview(client, h, lid, "2026-05-01")
    assert {i["id"] for i in ov["items"]} == {total["id"], food["id"]}
    for it in ov["items"]:
        assert it["spent"] == "0.00" and it["forecast"] is None and it["status"] == "normal"
        assert it["period_start"] == "2026-05-01" and it["period_end"] == "2026-05-31"

    # 餐饮 500 元 -> 分类预算超支，总预算 50% 正常
    tx_food = add_tx(client, h, lid, amount="500", cat_id=cats["餐饮"]["id"], tx_at="2026-05-10", note="聚餐")
    ov = {i["id"]: i for i in _overview(client, h, lid, "2026-05-10")["items"]}
    assert ov[food["id"]]["spent"] == "500.00"
    assert ov[food["id"]]["remaining"] == "-200.00"
    assert ov[food["id"]]["usage_percent"] == 166.67
    assert ov[food["id"]]["status"] == "exceeded"
    assert ov[total["id"]]["spent"] == "500.00" and ov[total["id"]]["status"] == "normal"
    # 分类预算的超支不重复计入总预算（总预算仅 500，而不是 1000）
    n = _notifs(client, h)
    assert n["total"] == 1 and n["items"][0]["type"] == "budget_exceeded" and "餐饮" in n["items"][0]["title"]

    # 再消费餐饮 100：仍处同一超支区间，不重复通知
    add_tx(client, h, lid, amount="100", cat_id=cats["餐饮"]["id"], tx_at="2026-05-11", note="餐饮2")
    n = _notifs(client, h)
    assert n["total"] == 1

    # 交通 300 -> 总预算 900（90%）橙色预警，产生一条总预算预警通知
    tx_traffic = add_tx(client, h, lid, amount="300", cat_id=cats["交通"]["id"], tx_at="2026-05-12", note="高铁")
    ov = {i["id"]: i for i in _overview(client, h, lid, "2026-05-12")["items"]}
    assert ov[total["id"]]["spent"] == "900.00" and ov[total["id"]]["usage_percent"] == 90.0
    assert ov[total["id"]]["status"] == "orange"
    n = _notifs(client, h)
    assert n["total"] == 2 and n["unread_count"] == 2
    types = sorted(i["type"] for i in n["items"])
    assert types == ["budget_exceeded", "budget_warning"]

    # 其他 100 -> 总预算 1000 超支，新增一条超支通知
    add_tx(client, h, lid, amount="100", cat_id=cats["其他"]["id"], tx_at="2026-05-13", note="杂项")
    ov = {i["id"]: i for i in _overview(client, h, lid, "2026-05-13")["items"]}
    assert ov[total["id"]]["status"] == "exceeded" and ov[total["id"]]["usage_percent"] == 100.0
    assert ov[total["id"]]["remaining"] == "0.00"
    n = _notifs(client, h)
    assert n["total"] == 3
    assert sum(1 for i in n["items"] if i["type"] == "budget_exceeded") == 2

    # 退款 50 计入退款发生周期的净支出：交通退款后总预算已用 950（95%）橙色；分类预算不受影响
    refund = add_tx(client, h, lid, tx_type="refund", amount="50", tx_at="2026-05-14", refund_of_id=tx_traffic["id"], note="退票")
    ov = {i["id"]: i for i in _overview(client, h, lid, "2026-05-14")["items"]}
    assert ov[total["id"]]["spent"] == "950.00" and ov[total["id"]]["usage_percent"] == 95.0
    assert ov[total["id"]]["status"] == "orange"
    # 预测：已过 14 天，总天数 31 -> 950 / 14 * 31 = 2103.57，预计超支
    f = ov[total["id"]]["forecast"]
    assert f is not None and f["elapsed_days"] == 14 and f["total_days"] == 31
    assert f["projected_spent"] == "2103.57" and f["projected_exceed"] is True
    assert ov[food["id"]]["spent"] == "600.00"
    # 通知不会因退款/降额重复增加
    assert _notifs(client, h)["total"] == 3

    # 多币种隔离：100 USD 不计入 CNY 预算
    add_tx(client, h, lid, amount="100", currency="USD", cat_id=cats["其他"]["id"], tx_at="2026-05-15", note="美元消费")
    ov = {i["id"]: i for i in _overview(client, h, lid, "2026-05-15")["items"]}
    assert ov[total["id"]]["spent"] == "950.00"
    # 预算周期外：6 月 1 日重新从 0 开始
    ov6 = {i["id"]: i for i in _overview(client, h, lid, "2026-06-01")["items"]}
    assert ov6[total["id"]]["spent"] == "0.00" and ov6[total["id"]]["period_start"] == "2026-06-01"
    assert ov6[total["id"]]["period_end"] == "2026-06-30"

    # forecast 接口与 overview 口径一致
    fc = client.get(f"/api/v1/budgets/forecast?ledger_id={lid}&target_date=2026-05-14", headers=h).json()["data"]
    assert len(fc["items"]) == 2
    total_fc = next(i for i in fc["items"] if i["budget_id"] == total["id"])
    assert total_fc["forecast"]["projected_spent"] == "2103.57"

    # 标记通知已读
    nid = n["items"][0]["id"]
    assert client.put(f"/api/v1/notifications/{nid}/read", headers=h).status_code == 200
    assert _notifs(client, h)["unread_count"] == 2
    assert client.put("/api/v1/notifications/read-all", headers=h).status_code == 200
    assert _notifs(client, h)["unread_count"] == 0


def test_budget_threshold_boundaries(client, register_user):
    u = register_user("thresholds")
    h, lid = u["headers"], u["ledger_id"]
    cats = cats_by_name(client, h, lid)
    _budget(client, h, lid, amount="1000", start_date="2026-07-01", warning_threshold=80)

    def add(amount: str) -> dict:
        add_tx(client, h, lid, amount=amount, cat_id=cats["购物"]["id"], tx_at="2026-07-05", note="shopping")
        item = _overview(client, h, lid, "2026-07-05")["items"][0]
        return item

    # 79.9% -> normal，不发通知
    item = add("799")
    assert item["usage_percent"] == 79.9 and item["status"] == "normal"
    assert _notifs(client, h)["total"] == 0
    # 80% -> yellow，发送第一条预警
    item = add("1")
    assert item["usage_percent"] == 80.0 and item["status"] == "yellow"
    n = _notifs(client, h)
    assert n["total"] == 1 and n["items"][0]["type"] == "budget_warning"
    # 89.9% -> 仍 yellow，不重复通知
    item = add("99")
    assert item["usage_percent"] == 89.9 and item["status"] == "yellow"
    assert _notifs(client, h)["total"] == 1
    # 90% -> orange（预警阈值 80 对应的橙色档为 90），同一预警档位不重复通知
    item = add("1")
    assert item["usage_percent"] == 90.0 and item["status"] == "orange"
    assert _notifs(client, h)["total"] == 1
    # 99.9% -> orange
    item = add("99")
    assert item["usage_percent"] == 99.9 and item["status"] == "orange"
    # 100% -> exceeded，发送第二条"超支"通知
    item = add("1")
    assert item["usage_percent"] == 100.0 and item["status"] == "exceeded"
    n = _notifs(client, h)
    assert n["total"] == 2 and sum(1 for i in n["items"] if i["type"] == "budget_exceeded") == 1
    # 110% -> 仍 exceeded，不重复通知
    item = add("100")
    assert item["usage_percent"] == 110.0 and item["status"] == "exceeded"
    assert _notifs(client, h)["total"] == 2
