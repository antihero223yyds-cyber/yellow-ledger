"""M5：统计口径（含退款、多币种、汇率缺失、无三角换算、对比、成员统计）。"""
from tests.utils import add_tx, cats_by_name


def _seed_march(client, register_user, name="statsuser"):
    u = register_user(name)
    h, lid = u["headers"], u["ledger_id"]
    cats = cats_by_name(client, h, lid)
    inc = cats_by_name(client, h, lid, "income")
    add_tx(client, h, lid, tx_type="income", amount="1000", cat_id=inc["工资"]["id"], tx_at="2026-03-01", note="工资")
    food = add_tx(client, h, lid, amount="300", cat_id=cats["餐饮"]["id"], tx_at="2026-03-02", note="聚餐")
    add_tx(client, h, lid, amount="200", cat_id=cats["交通"]["id"], tx_at="2026-03-03", note="高铁")
    add_tx(client, h, lid, tx_type="refund", amount="50", tx_at="2026-03-04", refund_of_id=food["id"], note="退部分")
    add_tx(client, h, lid, amount="100", cat_id=cats["娱乐"]["id"], tx_at="2026-03-05", note="电影")
    return u, h, lid, cats


def test_overview_series_category(client, register_user):
    u, h, lid, cats = _seed_march(client, register_user)

    ov = client.get(f"/api/v1/statistics/overview?ledger_id={lid}&start_date=2026-03-01&end_date=2026-03-31", headers=h)
    assert ov.status_code == 200, ov.text
    d = ov.json()["data"]
    assert d["currency"] == "CNY"
    assert d["income"] == "1000.00"
    assert d["expense"] == "600.00"
    assert d["refund"] == "50.00"
    assert d["net_expense"] == "550.00"   # 支出 - 退款
    assert d["balance"] == "450.00"       # 收入 - 净支出
    assert d["transaction_count"] == 5
    assert d["days"] == 31
    assert d["avg_daily_net_expense"] == "17.74"  # 550 / 31 四舍五入
    assert d["highest_expense_day"] == {"date": "2026-03-02", "amount": "300.00"}
    assert d["top_expense_category"]["category_name"] == "餐饮"
    assert d["top_expense_category"]["amount"] == "250.00"
    assert d["missing_rates"] == [] and d["unconverted"] == []

    # 按日序列：补齐无交易日期；退款在发生日以负数净支出体现
    daily = client.get(f"/api/v1/statistics/daily?ledger_id={lid}&start_date=2026-03-01&end_date=2026-03-31", headers=h).json()["data"]
    pts = daily["points"]
    assert len(pts) == 31
    by_key = {p["key"]: p for p in pts}
    assert by_key["2026-03-01"]["income"] == "1000.00"
    assert by_key["2026-03-02"]["expense"] == "300.00"
    assert by_key["2026-03-04"]["refund"] == "50.00" and by_key["2026-03-04"]["net_expense"] == "-50.00"
    assert by_key["2026-03-10"]["net_expense"] == "0.00"
    # 按日区间最长 366 天
    too_long = client.get(f"/api/v1/statistics/daily?ledger_id={lid}&start_date=2025-01-01&end_date=2026-03-31", headers=h)
    assert too_long.status_code == 400

    # 按月趋势
    trend = client.get(f"/api/v1/statistics/trend?ledger_id={lid}&granularity=month&start_date=2026-01-01&end_date=2026-03-31", headers=h).json()["data"]
    assert [p["label"] for p in trend["points"]] == ["2026-01", "2026-02", "2026-03"]
    assert trend["points"][2]["net_expense"] == "550.00"
    assert trend["points"][0]["net_expense"] == "0.00"

    # 按周统计（周一起始）
    weekly = client.get(f"/api/v1/statistics/weekly?ledger_id={lid}&start_date=2026-03-01&end_date=2026-03-31", headers=h).json()["data"]
    assert weekly["points"][0]["start_date"] == "2026-02-23" and weekly["points"][0]["end_date"] == "2026-03-01"
    week_net = sum(float(p["net_expense"]) for p in weekly["points"])
    assert round(week_net, 2) == 550.0

    # 分类统计：支出分类按净额（支出-退款）排序，占比以分类合计为分母
    cat = client.get(f"/api/v1/statistics/category?ledger_id={lid}&type=expense&start_date=2026-03-01&end_date=2026-03-31", headers=h).json()["data"]
    names = [i["category_name"] for i in cat["items"]]
    assert names == ["餐饮", "交通", "娱乐"]
    assert cat["total"] == "550.00"
    food = cat["items"][0]
    assert food["amount"] == "250.00" and food["share_percent"] == 45.45 and food["count"] == 2
    assert cat["items"][1]["share_percent"] == 36.36
    # 收入分类
    inc_cat = client.get(f"/api/v1/statistics/category?ledger_id={lid}&type=income&start_date=2026-03-01&end_date=2026-03-31", headers=h).json()["data"]
    assert inc_cat["total"] == "1000.00" and inc_cat["items"][0]["category_name"] == "工资"

    # 成员统计（个人账本仅所有者）
    mem = client.get(f"/api/v1/statistics/members?ledger_id={lid}&start_date=2026-03-01&end_date=2026-03-31", headers=h).json()["data"]
    assert len(mem["items"]) == 1
    m = mem["items"][0]
    assert m["income"] == "1000.00" and m["expense"] == "600.00" and m["refund"] == "50.00" and m["net_expense"] == "550.00"
    assert m["count"] == 5

    # 非法参数
    assert client.get(f"/api/v1/statistics/overview?ledger_id={lid}&start_date=2026-03-31&end_date=2026-03-01", headers=h).status_code == 400
    assert client.get(f"/api/v1/statistics/overview?ledger_id={lid}&currency=XYZ", headers=h).status_code == 400


def test_comparison(client, register_user):
    u = register_user("cmpuser")
    h, lid = u["headers"], u["ledger_id"]
    cats = cats_by_name(client, h, lid)
    add_tx(client, h, lid, amount="200", cat_id=cats["餐饮"]["id"], tx_at="2026-02-10", note="二月餐饮")
    add_tx(client, h, lid, amount="100", cat_id=cats["餐饮"]["id"], tx_at="2026-03-02", note="三月餐饮1")
    add_tx(client, h, lid, amount="200", cat_id=cats["交通"]["id"], tx_at="2026-03-03", note="三月交通")
    add_tx(client, h, lid, tx_type="income", amount="500", tx_at="2026-03-04", note="三月收入")

    # 月度对比：2026-03 对比 2026-02
    r = client.get(f"/api/v1/statistics/comparison?ledger_id={lid}&period_type=month&end_date=2026-03-15", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["current"]["start_date"] == "2026-03-01" and d["current"]["end_date"] == "2026-03-31"
    assert d["previous"]["start_date"] == "2026-02-01" and d["previous"]["end_date"] == "2026-02-28"
    assert d["deltas"]["expense"] == {"current": "300.00", "previous": "200.00", "delta": "100.00", "delta_percent": 50.0, "direction": "up"}
    assert d["deltas"]["net_expense"]["current"] == "300.00" and d["deltas"]["net_expense"]["previous"] == "200.00"
    assert d["deltas"]["income"]["delta_percent"] is None  # 上期为 0 时不计算百分比
    movers = {c["category_name"]: c for c in d["category_deltas"]}
    assert movers["交通"]["current"] == "200.00" and movers["交通"]["previous"] == "0.00"
    assert movers["餐饮"]["delta"] == "-100.00" and movers["餐饮"]["delta_percent"] == -50.0

    # 自定义区间对比：等长前移
    r = client.get(f"/api/v1/statistics/comparison?ledger_id={lid}&period_type=custom&start_date=2026-03-01&end_date=2026-03-10", headers=h)
    d = r.json()["data"]
    assert d["previous"]["start_date"] == "2026-02-19" and d["previous"]["end_date"] == "2026-02-28"
    assert d["current"]["net_expense"] == "300.00"

    # 周对比 / 年对比
    r = client.get(f"/api/v1/statistics/comparison?ledger_id={lid}&period_type=week&end_date=2026-03-04", headers=h)
    d = r.json()["data"]
    assert d["current"]["start_date"] == "2026-03-02" and d["current"]["end_date"] == "2026-03-08"
    assert d["previous"]["start_date"] == "2026-02-23" and d["previous"]["end_date"] == "2026-03-01"
    r = client.get(f"/api/v1/statistics/comparison?ledger_id={lid}&period_type=year&end_date=2026-01-01", headers=h)
    assert r.status_code == 200
    assert client.get(f"/api/v1/statistics/comparison?ledger_id={lid}&period_type=custom", headers=h).status_code == 400


def test_multi_currency_rates_and_no_triangulation(client, register_user, admin_user):
    u = register_user("fxuser")
    h, lid = u["headers"], u["ledger_id"]
    o = admin_user["headers"]
    cats = cats_by_name(client, h, lid)

    add_tx(client, h, lid, amount="5", currency="SGD", cat_id=cats["餐饮"]["id"], tx_at="2026-04-10", note="咖啡")
    add_tx(client, h, lid, amount="100", cat_id=cats["餐饮"]["id"], tx_at="2026-04-11", note="聚餐")
    q = f"/api/v1/statistics/overview?ledger_id={lid}&start_date=2026-04-01&end_date=2026-04-30"

    # 缺少 SGD->CNY 汇率：不假设为 1，不计入合计，以原币种单独展示并给出缺失币种
    d = client.get(q, headers=h).json()["data"]
    assert d["currency"] == "CNY"
    assert d["expense"] == "100.00" and d["transaction_count"] == 1
    assert d["unconverted"] == [{"currency": "SGD", "income": "0.00", "expense": "5.00", "refund": "0.00", "net_expense": "5.00", "count": 1}]
    assert d["missing_rates"] == [{"base": "SGD", "quote": "CNY"}]
    assert d["by_currency"]["SGD"]["expense"] == "5.00" and d["by_currency"]["CNY"]["expense"] == "100.00"
    assert d["exchange_rate_snapshots"] == []

    # 普通用户不能维护汇率
    r = client.post("/api/v1/exchange-rates", headers=h, json={"base_currency": "SGD", "quote_currency": "CNY", "rate": "5.4"})
    assert r.status_code == 403
    # 平台管理员维护直接汇率 SGD -> CNY
    r = client.post("/api/v1/exchange-rates", headers=o, json={"base_currency": "SGD", "quote_currency": "CNY", "rate": "5.4", "source": "test"})
    assert r.status_code == 200, r.text
    # 同币种汇率非法
    assert client.post("/api/v1/exchange-rates", headers=o, json={"base_currency": "CNY", "quote_currency": "CNY", "rate": "1"}).status_code == 400
    assert client.post("/api/v1/exchange-rates", headers=o, json={"base_currency": "CNY", "quote_currency": "USD", "rate": "0"}).status_code == 422

    d = client.get(q, headers=h).json()["data"]
    assert d["expense"] == "127.00" and d["transaction_count"] == 2
    assert d["unconverted"] == [] and d["missing_rates"] == []
    snap = d["exchange_rate_snapshots"][0]
    assert snap["base"] == "SGD" and snap["quote"] == "CNY" and snap["path"] == "direct" and snap["source"] == "test"
    assert snap["rate"].startswith("5.4") and snap["effective_at"] is not None

    # 反向汇率：只配置 CNY -> USD 时，CNY 可直接换算，SGD 需要 SGD->USD，不做三角换算
    r = client.post("/api/v1/exchange-rates", headers=o, json={"base_currency": "CNY", "quote_currency": "USD", "rate": "0.14", "source": "test"})
    assert r.status_code == 200
    d_usd = client.get(q + "&currency=USD", headers=h).json()["data"]
    assert d_usd["currency"] == "USD"
    assert d_usd["expense"] == "14.00"  # 100 CNY * 0.14
    assert d_usd["missing_rates"] == [{"base": "SGD", "quote": "USD"}]
    assert d_usd["unconverted"][0]["currency"] == "SGD" and d_usd["unconverted"][0]["expense"] == "5.00"
    paths = {(s["base"], s["quote"]): s["path"] for s in d_usd["exchange_rate_snapshots"]}
    assert paths == {("CNY", "USD"): "direct"}

    # 分类占比同样遵循换算规则，且换算快照随响应返回
    by_cat = client.get(f"/api/v1/statistics/category?ledger_id={lid}&start_date=2026-04-01&end_date=2026-04-30&type=expense", headers=h).json()["data"]
    assert by_cat["total"] == "127.00"
    assert by_cat["items"][0]["category_name"] == "餐饮" and by_cat["items"][0]["amount"] == "127.00"

    # 汇率列表与快照查询
    rates = client.get("/api/v1/exchange-rates?base=SGD", headers=h).json()["data"]
    assert len(rates) == 1 and rates[0]["base_currency"] == "SGD"
    snap_api = client.get("/api/v1/exchange-rates/snapshot?base=CNY&quote=USD", headers=h).json()["data"]
    assert snap_api["available"] is True and snap_api["path"] == "direct"
    missing = client.get("/api/v1/exchange-rates/snapshot?base=USD&quote=SGD", headers=h).json()["data"]
    assert missing["available"] is False
