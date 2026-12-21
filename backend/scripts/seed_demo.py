"""可选：为本地开发环境生成演示数据（需后端已启动，且已通过 CLI 创建平台管理员 admin）。

用法：
  python -m app.cli create-admin --username admin --email admin@example.com --password "Admin@12345"
  python scripts/seed_demo.py --base-url http://127.0.0.1:8000/api/v1

演示账号：demo / Demo@12345（所有者），ming / Demo@12345（普通成员）
"""
import argparse
import sys
from datetime import date, timedelta

import httpx

ADMIN = ("admin", "Admin@12345")
DEMO_PASSWORD = "Demo@12345"


def api(client: httpx.Client, method: str, url: str, token: str | None = None, **kw):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = client.request(method, url, headers=headers, **kw)
    try:
        body = resp.json()
    except Exception:
        raise SystemExit(f"{method} {url} -> {resp.status_code}: {resp.text[:300]}")
    if resp.status_code >= 400 or body.get("code") not in (0, None):
        raise SystemExit(f"{method} {url} -> {resp.status_code} {body}")
    return body.get("data")


def login(client: httpx.Client, account: str, password: str) -> str:
    data = api(client, "POST", "/auth/login", json={"account": account, "password": password})
    return data["access_token"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000/api/v1")
    args = parser.parse_args()
    today = date.today()
    with httpx.Client(base_url=args.base_url, timeout=30) as client:
        try:
            admin_token = login(client, *ADMIN)
        except SystemExit:
            print("请先执行：python -m app.cli create-admin --username admin --email admin@example.com --password Admin@12345")
            return 1
        inv = api(client, "POST", "/admin/invitations", token=admin_token, json={"max_uses": 10, "expires_in_hours": 24 * 365})
        code = inv["code"]
        print("平台邀请码（长期有效，可注册 10 人）：", code)

        def ensure_user(username: str, email: str) -> str:
            try:
                data = api(client, "POST", "/auth/register", json={
                    "username": username, "email": email, "password": DEMO_PASSWORD, "invite_code": code,
                })
                print(f"已创建用户 {username} / {DEMO_PASSWORD}")
                return data["access_token"]
            except SystemExit:
                print(f"用户 {username} 已存在，直接登录")
                return login(client, username, DEMO_PASSWORD)

        demo = ensure_user("demo", "demo@example.com")
        ming = ensure_user("ming", "ming@example.com")

        ledgers = api(client, "GET", "/ledgers", token=demo)
        shared = next((l for l in ledgers if l["name"] == "家庭账本"), None)
        if shared is None:
            shared = api(client, "POST", "/ledgers", token=demo, json={
                "name": "家庭账本", "type": "shared", "base_currency": "CNY",
                "timezone": "Asia/Shanghai", "week_start_day": 1, "description": "演示用共享账本：日常开销与预算管理",
            })
            invite = api(client, "POST", f"/ledgers/{shared['id']}/members/invite", token=demo,
                         json={"role": "member", "max_uses": 1, "expires_in_hours": 72})
            api(client, "POST", "/invitations/accept", token=ming, json={"code": invite["code"]})
            print("已创建共享账本「家庭账本」并邀请 ming 加入")
        lid = shared["id"]

        existing = api(client, "GET", "/transactions", token=demo, params={"ledger_id": lid, "page_size": 1})
        if existing["total"] > 0:
            print("共享账本已有账单，跳过演示账单/预算生成")
            return 0

        exp = {c["name"]: c["id"] for c in api(client, "GET", f"/ledgers/{lid}/categories", token=demo, params={"type": "expense"})}
        inc = {c["name"]: c["id"] for c in api(client, "GET", f"/ledgers/{lid}/categories", token=demo, params={"type": "income"})}

        def tx(token: str, **kw):
            body = {"currency": "CNY", "note": ""}
            body.update(kw)
            return api(client, "POST", "/transactions", token=token, params={"ledger_id": lid}, json=body)

        d = lambda offset: (today - timedelta(days=offset)).isoformat()
        first = today.replace(day=1).isoformat()

        tx(ming, type="income", amount="12000", category_id=inc["工资"], transaction_at=d(9), note="月薪")
        tx(demo, type="expense", amount="3500", category_id=exp["居住"], transaction_at=d(8), note="房租")
        tx(demo, type="expense", amount="15", category_id=exp["餐饮"], transaction_at=d(7), note="早餐")
        tx(ming, type="expense", amount="32", category_id=exp["餐饮"], transaction_at=d(6), note="午餐")
        tx(ming, type="expense", amount="6", category_id=exp["交通"], transaction_at=d(6), note="地铁")
        tx(demo, type="expense", amount="128", category_id=exp["购物"], transaction_at=d(5), note="日用品")
        tx(demo, type="expense", amount="80", category_id=exp["娱乐"], transaction_at=d(4), note="电影")
        tx(ming, type="expense", amount="88", category_id=exp["餐饮"], transaction_at=d(4), note="晚餐")
        tx(ming, type="expense", amount="26", category_id=exp["交通"], transaction_at=d(3), note="打车")
        tx(demo, type="expense", amount="50", category_id=exp["通讯"], transaction_at=d(2), note="话费")
        tx(demo, type="expense", amount="120", category_id=exp["生活缴费"], transaction_at=d(2), note="电费")
        tx(demo, type="expense", amount="260", category_id=exp["餐饮"], transaction_at=d(1), note="朋友聚餐")
        clothes = tx(demo, type="expense", amount="399", category_id=exp["购物"], transaction_at=d(1), note="买衣服")
        tx(demo, type="refund", amount="100", transaction_at=d(0), refund_of_id=clothes["id"], note="衣服部分退款")
        tx(demo, type="expense", amount="5", currency="USD", category_id=exp["餐饮"], transaction_at=d(0), note="咖啡(美元)")
        # 上月一笔，便于月报/环比展示
        prev = (today.replace(day=1) - timedelta(days=15)).isoformat()
        tx(demo, type="expense", amount="320", category_id=exp["餐饮"], transaction_at=prev, note="上月聚餐")

        for body in (
            {"ledger_id": lid, "period_type": "month", "amount": "6000", "start_date": first, "warning_threshold": 80},
            {"ledger_id": lid, "period_type": "month", "amount": "400", "category_id": exp["餐饮"], "start_date": first, "warning_threshold": 80},
            {"ledger_id": lid, "period_type": "month", "amount": "800", "category_id": exp["购物"], "start_date": first, "warning_threshold": 80},
            {"ledger_id": lid, "period_type": "month", "amount": "300", "category_id": exp["交通"], "start_date": first, "warning_threshold": 80},
        ):
            api(client, "POST", "/budgets", token=demo, json=body)

        # 汇率：以管理员维护（已存在同币种对时忽略报错）
        for base, quote, rate in (("USD", "CNY", "7.10"), ("SGD", "CNY", "5.40"), ("CNY", "USD", "0.1408")):
            try:
                api(client, "POST", "/exchange-rates", token=admin_token,
                    json={"base_currency": base, "quote_currency": quote, "rate": rate, "source": "demo-seed"})
            except SystemExit:
                pass
        print("演示数据已生成：共享账本「家庭账本」、成员 ming、本月账单/退款/美元账单、预算与汇率")
        print("登录账号：demo / Demo@12345（或 ming / Demo@12345）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
