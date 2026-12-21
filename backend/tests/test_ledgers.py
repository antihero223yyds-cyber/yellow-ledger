"""M2/M3：共享账本、邀请、角色权限、所有权转移、分类管理。"""
from tests.conftest import auth_headers, today_local
from tests.utils import add_tx, cats_by_name, invite_member, join_ledger


def _setup_shared(client, register_user):
    owner = register_user("owner")
    member = register_user("member")
    member2 = register_user("member2")
    admin = register_user("admin1")
    viewer = register_user("viewer1")
    r = client.post("/api/v1/ledgers", headers=owner["headers"], json={"name": "家庭账本", "type": "shared"})
    assert r.status_code == 200, r.text
    lid = r.json()["data"]["id"]
    join_ledger(client, member["headers"], invite_member(client, owner["headers"], lid, "member"))
    join_ledger(client, member2["headers"], invite_member(client, owner["headers"], lid, "member"))
    join_ledger(client, admin["headers"], invite_member(client, owner["headers"], lid, "admin"))
    join_ledger(client, viewer["headers"], invite_member(client, owner["headers"], lid, "viewer"))
    return {"owner": owner, "member": member, "member2": member2, "admin": admin, "viewer": viewer, "lid": lid}


def test_roles_and_transaction_permissions(client, register_user):
    s = _setup_shared(client, register_user)
    lid = s["lid"]
    cats = cats_by_name(client, s["owner"]["headers"], lid)
    today = today_local()

    # 只读成员：可查看，不可新增、不可用 AI 记账、不可设置预算/分类/邀请
    assert client.get(f"/api/v1/ledgers/{lid}", headers=s["viewer"]["headers"]).status_code == 200
    assert client.post(
        f"/api/v1/transactions?ledger_id={lid}", headers=s["viewer"]["headers"],
        json={"type": "expense", "amount": "10", "transaction_at": today},
    ).status_code == 403
    assert client.post("/api/v1/ai/parse", headers=s["viewer"]["headers"], json={"ledger_id": lid, "text": "午餐20元"}).status_code == 403
    assert client.post("/api/v1/budgets", headers=s["viewer"]["headers"], json={"ledger_id": lid, "period_type": "month", "amount": "100"}).status_code == 403
    assert client.post(f"/api/v1/ledgers/{lid}/categories", headers=s["viewer"]["headers"], json={"name": "宠物", "type": "expense"}).status_code == 403
    assert client.get(f"/api/v1/transactions?ledger_id={lid}", headers=s["viewer"]["headers"]).status_code == 200

    # 普通成员可以新增自己的账单
    tx = add_tx(client, s["member"]["headers"], lid, amount="88", cat_id=cats["餐饮"]["id"], tx_at=today, note="聚餐")
    # 成员不能修改他人账单
    r = client.put(f"/api/v1/transactions/{tx['id']}", headers=s["member2"]["headers"], json={"amount": "1"})
    assert r.status_code == 403
    # 管理员未获授权时也不能修改他人账单
    r = client.put(f"/api/v1/transactions/{tx['id']}", headers=s["admin"]["headers"], json={"amount": "1"})
    assert r.status_code == 403 and r.json()["code"] == 40301
    # 所有者可以修改任何人的账单，并留下审计
    r = client.put(f"/api/v1/transactions/{tx['id']}", headers=s["owner"]["headers"], json={"amount": "90"})
    assert r.status_code == 200 and r.json()["data"]["amount"] == "90.00"
    audits = client.get(f"/api/v1/transactions/{tx['id']}/audits", headers=s["viewer"]["headers"]).json()["data"]
    assert audits[0]["action"] == "update" and audits[0]["operator_id"] == s["owner"]["user"]["id"]
    assert audits[0]["changes"]["amount"] == {"from": "88.00", "to": "90.00"}

    # 所有者给管理员授予"修改他人账单"权限后，管理员可以修改并留下审计
    r = client.put(f"/api/v1/ledgers/{lid}/members/{s['admin']['user']['id']}", headers=s["owner"]["headers"], json={"can_edit_others": True})
    assert r.status_code == 200, r.text
    r = client.put(f"/api/v1/transactions/{tx['id']}", headers=s["admin"]["headers"], json={"note": "管理员修改"})
    assert r.status_code == 200, r.text
    audits = client.get(f"/api/v1/transactions/{tx['id']}/audits", headers=s["owner"]["headers"]).json()["data"]
    assert audits[0]["operator_id"] == s["admin"]["user"]["id"]
    assert audits[0]["changes"]["note"] == {"from": "聚餐", "to": "管理员修改"}

    # 管理员不能删除他人账单（除非有修改权限，此时可以），成员不能删除他人账单
    r = client.delete(f"/api/v1/transactions/{tx['id']}", headers=s["member2"]["headers"])
    assert r.status_code == 403
    r = client.delete(f"/api/v1/transactions/{tx['id']}", headers=s["admin"]["headers"])
    assert r.status_code == 200, r.text

    # 非成员访问共享账本一律 403
    outsider = register_user("outsider")
    assert client.get(f"/api/v1/ledgers/{lid}", headers=outsider["headers"]).status_code == 403
    assert client.get(f"/api/v1/transactions?ledger_id={lid}", headers=outsider["headers"]).status_code == 403


def test_invitation_rules(client, register_user):
    owner = register_user("owner2")
    r = client.post("/api/v1/ledgers", headers=owner["headers"], json={"name": "合租账本", "type": "shared"})
    lid = r.json()["data"]["id"]

    # 只读成员/普通成员不能邀请
    m1 = register_user("mem1")
    join_ledger(client, m1["headers"], invite_member(client, owner["headers"], lid, "member"))
    assert client.post(f"/api/v1/ledgers/{lid}/members/invite", headers=m1["headers"], json={"role": "member"}).status_code == 403

    # 管理员不能邀请管理员（仅所有者可授予管理员）
    a1 = register_user("adm1")
    join_ledger(client, a1["headers"], invite_member(client, owner["headers"], lid, "admin"))
    assert client.post(f"/api/v1/ledgers/{lid}/members/invite", headers=a1["headers"], json={"role": "admin"}).status_code == 403
    code = invite_member(client, a1["headers"], lid, "member")
    m2 = register_user("mem2")
    join_ledger(client, m2["headers"], code)

    # 一次性邀请码：同一用户重复接受 -> 已是成员 409
    join_ledger(client, m2["headers"], code, expect=409)
    # 其他用户使用已耗尽的邀请码 -> 400 已用完
    m3 = register_user("mem3")
    join_ledger(client, m3["headers"], code, expect=400)

    # 无效邀请码与过期邀请码
    r = client.post("/api/v1/invitations/accept", headers=m3["headers"], json={"code": "BADCODE1"})
    assert r.status_code == 400 and r.json()["code"] == 40011

    from datetime import timedelta

    from app.core.timeutil import utcnow
    from app.models import Invitation

    r = client.post(f"/api/v1/ledgers/{lid}/members/invite", headers=owner["headers"], json={"role": "viewer", "max_uses": 3})
    assert r.status_code == 200, r.text
    code2 = r.json()["data"]["code"]
    # 所有者可在成员列表看到有效邀请码
    members_data = client.get(f"/api/v1/ledgers/{lid}/members", headers=owner["headers"]).json()["data"]
    assert any(i["code"] == code2 for i in members_data["invitations"])
    # 普通成员看不到邀请码列表
    members_data_m = client.get(f"/api/v1/ledgers/{lid}/members", headers=m1["headers"]).json()["data"]
    assert members_data_m["invitations"] == []

    # 吊销后无法使用
    inv_id = r.json()["data"]["id"]
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        inv = db.get(Invitation, inv_id)
        inv.status = "revoked"
        db.commit()
    r = client.post("/api/v1/invitations/accept", headers=m3["headers"], json={"code": code2})
    assert r.status_code == 400 and "撤销" in r.json()["message"]

    # 过期邀请码无法使用（直接插入已过期邀请）
    from app.models import LedgerMember

    with SessionLocal() as db:
        db.add(Invitation(code="EXPIRED1", type="ledger", ledger_id=lid, role="member", created_by=owner["user"]["id"],
                          max_uses=5, used_count=0, expires_at=utcnow() - timedelta(hours=1), status="active"))
        db.commit()
    r = client.post("/api/v1/invitations/accept", headers=m3["headers"], json={"code": "EXPIRED1"})
    assert r.status_code == 400 and r.json()["code"] == 40012 or "过期" in r.json()["message"]


def test_member_management_and_transfer(client, register_user):
    s = _setup_shared(client, register_user)
    lid = s["lid"]
    owner, admin, member, member2, viewer = s["owner"], s["admin"], s["member"], s["member2"], s["viewer"]

    # 管理员未获"管理成员"授权时不能操作成员
    r = client.delete(f"/api/v1/ledgers/{lid}/members/{member2['user']['id']}", headers=admin["headers"])
    assert r.status_code == 403
    # 管理员不能给自己授权
    r = client.put(f"/api/v1/ledgers/{lid}/members/{admin['user']['id']}", headers=admin["headers"], json={"can_manage_members": True})
    assert r.status_code == 403
    # 所有者授权管理员可管理成员
    r = client.put(f"/api/v1/ledgers/{lid}/members/{admin['user']['id']}", headers=owner["headers"], json={"can_manage_members": True})
    assert r.status_code == 200, r.text
    # 管理员不能移除所有者，也不能修改其他管理员
    assert client.delete(f"/api/v1/ledgers/{lid}/members/{owner['user']['id']}", headers=admin["headers"]).status_code == 403
    # 管理员可移除普通成员
    r = client.delete(f"/api/v1/ledgers/{lid}/members/{member2['user']['id']}", headers=admin["headers"])
    assert r.status_code == 200, r.text
    assert client.get(f"/api/v1/ledgers/{lid}", headers=member2["headers"]).status_code == 403
    # 被移除后无法再查看账本账单
    assert client.get(f"/api/v1/transactions?ledger_id={lid}", headers=member2["headers"]).status_code == 403

    # 所有者不能退出，普通成员/只读成员可以退出
    r = client.post(f"/api/v1/ledgers/{lid}/members/leave", headers=owner["headers"])
    assert r.status_code == 409 and r.json()["code"] == 40940
    assert client.post(f"/api/v1/ledgers/{lid}/members/leave", headers=viewer["headers"]).status_code == 200

    # 只有所有者可修改账本设置与删除账本
    assert client.put(f"/api/v1/ledgers/{lid}", headers=admin["headers"], json={"name": "改名"}).status_code == 403
    assert client.delete(f"/api/v1/ledgers/{lid}", headers=admin["headers"]).status_code == 403
    assert client.put(f"/api/v1/ledgers/{lid}", headers=owner["headers"], json={"name": "家庭账本2026"}).status_code == 200

    # 只有所有者可转移所有权；不能转给只读成员或自己
    r = client.post(f"/api/v1/ledgers/{lid}/transfer-owner", headers=admin["headers"], json={"user_id": member["user"]["id"]})
    assert r.status_code == 403
    # 重新拉一个只读成员验证
    v2 = register_user("viewer2")
    join_ledger(client, v2["headers"], invite_member(client, owner["headers"], lid, "viewer"))
    r = client.post(f"/api/v1/ledgers/{lid}/transfer-owner", headers=owner["headers"], json={"user_id": v2["user"]["id"]})
    assert r.status_code == 400
    r = client.post(f"/api/v1/ledgers/{lid}/transfer-owner", headers=owner["headers"], json={"user_id": owner["user"]["id"]})
    assert r.status_code == 400

    # 转移给普通成员成功：新所有者获得全部权限，原所有者变为管理员
    r = client.post(f"/api/v1/ledgers/{lid}/transfer-owner", headers=owner["headers"], json={"user_id": member["user"]["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["owner_id"] == member["user"]["id"]
    assert r.json()["data"]["my_role"] == "admin"
    detail = client.get(f"/api/v1/ledgers/{lid}", headers=member["headers"]).json()["data"]
    assert detail["my_role"] == "owner" and detail["my_permissions"]["can_delete_ledger"] is True
    old = client.get(f"/api/v1/ledgers/{lid}", headers=owner["headers"]).json()["data"]
    assert old["my_role"] == "admin" and old["my_permissions"]["can_delete_ledger"] is False
    # 新所有者现在可以修改账本，原所有者不能删除账本
    assert client.put(f"/api/v1/ledgers/{lid}", headers=member["headers"], json={"description": "新 owner"}).status_code == 200
    assert client.delete(f"/api/v1/ledgers/{lid}", headers=owner["headers"]).status_code == 403
    # 原所有者此时可以退出
    assert client.post(f"/api/v1/ledgers/{lid}/members/leave", headers=owner["headers"]).status_code == 200

    # 新所有者删除账本（软删除）：所有成员访问均提示已删除
    r = client.delete(f"/api/v1/ledgers/{lid}", headers=member["headers"])
    assert r.status_code == 200
    r = client.get(f"/api/v1/transactions?ledger_id={lid}", headers=member["headers"])
    assert r.status_code == 403 and r.json()["code"] == 41010
    # 已删除账本不出现在列表中
    ids = [l["id"] for l in client.get("/api/v1/ledgers", headers=member["headers"]).json()["data"]]
    assert lid not in ids


def test_categories_rules(client, register_user):
    s = _setup_shared(client, register_user)
    lid = s["lid"]
    h = s["owner"]["headers"]
    today = today_local()
    cats = cats_by_name(client, h, lid)
    # 默认分类齐全
    assert {"餐饮", "交通", "购物", "娱乐", "医疗", "居住", "学习", "人情", "通讯", "生活缴费", "其他"} <= set(cats)

    # 成员只读可查看不可管理
    assert client.post(f"/api/v1/ledgers/{lid}/categories", headers=s["member"]["headers"], json={"name": "宠物", "type": "expense"}).status_code == 403

    r = client.post(f"/api/v1/ledgers/{lid}/categories", headers=h, json={"name": "宠物", "type": "expense", "icon": "Star", "color": "#FFAA00"})
    assert r.status_code == 200, r.text
    pet = r.json()["data"]
    assert pet["is_system"] is False
    # 同类型同名冲突
    assert client.post(f"/api/v1/ledgers/{lid}/categories", headers=h, json={"name": "宠物", "type": "expense"}).status_code == 409
    # 不同类型可同名
    r = client.post(f"/api/v1/ledgers/{lid}/categories", headers=h, json={"name": "宠物", "type": "income"})
    assert r.status_code == 200

    # 系统分类不能删除、不能改名，只能停用
    food = cats["餐饮"]
    r = client.delete(f"/api/v1/categories/{food['id']}", headers=h)
    assert r.status_code == 409 and r.json()["code"] == 40951
    r = client.put(f"/api/v1/categories/{food['id']}", headers=h, json={"name": "吃饭"})
    assert r.status_code == 409 and r.json()["code"] == 40951

    # 被已删除账单引用过的分类也只能停用，不能物理删除
    tx = add_tx(client, h, lid, amount="50", cat_id=pet["id"], tx_at=today, note="猫粮")
    assert client.delete(f"/api/v1/transactions/{tx['id']}", headers=h).status_code == 200
    r = client.delete(f"/api/v1/categories/{pet['id']}", headers=h)
    assert r.status_code == 409 and r.json()["code"] == 40950

    # 停用后：成员不可再选该分类（提交被拒绝），历史账单仍正常显示分类名
    r = client.put(f"/api/v1/categories/{pet['id']}", headers=h, json={"is_active": False})
    assert r.status_code == 200 and r.json()["data"]["is_active"] is False
    r = add_tx(client, s["member"]["headers"], lid, amount="30", cat_id=pet["id"], tx_at=today, note="新猫粮", expect=422)
    assert r["code"] == 40000
    active_names = [c["name"] for c in client.get(f"/api/v1/ledgers/{lid}/categories?type=expense", headers=s["member"]["headers"]).json()["data"]]
    assert "宠物" not in active_names
    all_names = [c["name"] for c in client.get(f"/api/v1/ledgers/{lid}/categories?type=expense&include_inactive=true", headers=h).json()["data"]]
    assert "宠物" in all_names
    old = client.get(f"/api/v1/transactions/{tx['id']}", headers=s["owner"]["headers"])
    assert old.status_code == 200 and old.json()["data"]["deleted_at"] is not None
    assert client.get(f"/api/v1/transactions/{tx['id']}", headers=s["member"]["headers"]).status_code == 404

    # 未使用的自定义分类可以删除
    income_pet = [c for c in client.get(f"/api/v1/ledgers/{lid}/categories?type=income", headers=h).json()["data"] if c["name"] == "宠物"][0]
    assert client.delete(f"/api/v1/categories/{income_pet['id']}", headers=h).status_code == 200

    # 分类类型必须与交易类型兼容
    r = client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h,
                    json={"type": "income", "amount": "10", "transaction_at": today, "category_id": cats["餐饮"]["id"]})
    assert r.status_code == 422
    # 不能使用其他账本的分类
    other = register_user("other_user")
    other_food = cats_by_name(client, other["headers"], other["ledger_id"])["餐饮"]
    r = client.post(f"/api/v1/transactions?ledger_id={lid}", headers=h,
                    json={"type": "expense", "amount": "10", "transaction_at": today, "category_id": other_food["id"]})
    assert r.status_code == 422
