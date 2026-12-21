"""最小冒烟测试：认证 -> 账本 -> 分类 -> 交易 -> 统计 -> 预算 -> AI 解析确认。"""


def test_smoke_flow(client, register_user):
    u = register_user("smoke_user")
    h = u["headers"]
    lid = u["ledger_id"]

    cats = client.get(f"/api/v1/ledgers/{lid}/categories?type=expense", headers=h)
    assert cats.status_code == 200, cats.text
    cat_list = cats.json()["data"]
    assert len(cat_list) == 11
    food = next(c for c in cat_list if c["name"] == "餐饮")

    today = __import__("tests.conftest", fromlist=["today_local"]).today_local()
    r = client.post(
        f"/api/v1/transactions?ledger_id={lid}",
        headers=h,
        json={"type": "expense", "amount": "35.5", "category_id": food["id"], "transaction_at": today, "note": "午餐"},
    )
    assert r.status_code == 200, r.text
    tx = r.json()["data"]
    assert tx["amount"] == "35.50"

    ov = client.get(f"/api/v1/statistics/overview?ledger_id={lid}", headers=h)
    assert ov.status_code == 200, ov.text
    data = ov.json()["data"]
    assert data["expense"] == "35.50"
    assert data["net_expense"] == "35.50"
    assert data["balance"] == "-35.50"

    b = client.post(
        "/api/v1/budgets",
        headers=h,
        json={"ledger_id": lid, "period_type": "month", "amount": "1000", "category_id": food["id"]},
    )
    assert b.status_code == 200, b.text
    overview = client.get(f"/api/v1/budgets/overview?ledger_id={lid}", headers=h)
    assert overview.status_code == 200, overview.text
    item = overview.json()["data"]["items"][0]
    assert item["spent"] == "35.50"
    assert item["usage_percent"] == 3.55
    assert item["forecast"] is not None

    parse = client.post("/api/v1/ai/parse", headers=h, json={"ledger_id": lid, "text": "早餐8元，午餐20元"})
    assert parse.status_code == 200, parse.text
    draft = parse.json()["data"]
    assert len(draft["items"]) == 2
    confirm = client.post(
        "/api/v1/ai/parse/confirm",
        headers=h,
        json={
            "draft_id": draft["draft_id"],
            "items": [
                {
                    "action": "create",
                    "type": it["type"],
                    "amount": it["amount"],
                    "currency": it["currency"],
                    "category_id": it["category_id"],
                    "transaction_at": it["transaction_at"],
                    "note": it["note"],
                }
                for it in draft["items"]
            ],
        },
    )
    assert confirm.status_code == 200, confirm.text
    assert confirm.json()["data"]["count"] == 2

    ov2 = client.get(f"/api/v1/statistics/overview?ledger_id={lid}", headers=h).json()["data"]
    assert ov2["expense"] == "63.50"
