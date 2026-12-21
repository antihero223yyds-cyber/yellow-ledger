"""测试公共辅助函数。"""
from datetime import date, timedelta


def cats_by_name(client, headers, ledger_id, ctype="expense", include_inactive=False):
    url = f"/api/v1/ledgers/{ledger_id}/categories?type={ctype}"
    if include_inactive:
        url += "&include_inactive=true"
    r = client.get(url, headers=headers)
    assert r.status_code == 200, r.text
    return {c["name"]: c for c in r.json()["data"]}


def add_tx(client, headers, ledger_id, tx_type="expense", amount="10", tx_at=None, cat_id=None,
           note="", currency=None, refund_of_id=None, expect=200):
    body = {"type": tx_type, "amount": str(amount), "transaction_at": tx_at, "note": note}
    if cat_id is not None:
        body["category_id"] = cat_id
    if currency:
        body["currency"] = currency
    if refund_of_id is not None:
        body["refund_of_id"] = refund_of_id
    r = client.post(f"/api/v1/transactions?ledger_id={ledger_id}", headers=headers, json=body)
    assert r.status_code == expect, f"expected {expect}, got {r.status_code}: {r.text}"
    return r.json()["data"] if expect == 200 else r.json()


def invite_member(client, owner_headers, ledger_id, role="member", max_uses=1):
    r = client.post(
        f"/api/v1/ledgers/{ledger_id}/members/invite",
        headers=owner_headers,
        json={"role": role, "max_uses": max_uses, "expires_in_hours": 72},
    )
    assert r.status_code == 200, r.text
    return r.json()["data"]["code"]


def join_ledger(client, user_headers, code, expect=200):
    r = client.post("/api/v1/invitations/accept", headers=user_headers, json={"code": code})
    assert r.status_code == expect, f"expected {expect}, got {r.status_code}: {r.text}"
    return r.json()


def month_range(today: date) -> tuple[str, str]:
    start = today.replace(day=1)
    nxt = (start + timedelta(days=32)).replace(day=1)
    end = nxt - timedelta(days=1)
    return start.isoformat(), end.isoformat()
