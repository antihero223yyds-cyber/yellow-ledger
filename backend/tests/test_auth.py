"""M1：注册邀请、登录、刷新、登出、资料与设置。"""
from tests.conftest import auth_headers


def test_register_requires_valid_single_use_invite(client, db):
    # 无邀请码
    r = client.post(
        "/api/v1/auth/register",
        json={"username": "noinvite", "email": "noinvite@example.com", "password": "Passw0rd!"},
    )
    assert r.status_code == 400
    assert r.json()["code"] == 40010  # INVITE_REQUIRED

    # 无效邀请码
    r = client.post(
        "/api/v1/auth/register",
        json={"username": "badinvite", "email": "badinvite@example.com", "password": "Passw0rd!", "invite_code": "NOTEXIST"},
    )
    assert r.status_code == 400
    assert r.json()["code"] == 40011

    # 用测试夹具创建有效邀请码（一次）
    from app.models import Invitation, User

    admin = User(username="inviter", email="inviter@example.com", password_hash="x", is_platform_admin=True)
    db.add(admin)
    db.flush()
    db.add(Invitation(code="ONCE1234", type="platform", created_by=admin.id, max_uses=1, used_count=0, status="active"))
    db.commit()

    r = client.post(
        "/api/v1/auth/register",
        json={"username": "alice", "email": "Alice@Example.com", "password": "Passw0rd!", "invite_code": "ONCE1234"},
    )
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["user"]["email"] == "alice@example.com"
    assert "password_hash" not in data["user"]
    assert data["settings"]["default_currency"] == "CNY"
    token = data["access_token"]

    # 自动创建个人账本与默认分类
    ledgers = client.get("/api/v1/ledgers", headers=auth_headers(token)).json()["data"]
    assert len(ledgers) == 1
    assert ledgers[0]["type"] == "personal"
    assert ledgers[0]["my_role"] == "owner"
    assert ledgers[0]["member_count"] == 1
    cats = client.get(f"/api/v1/ledgers/{ledgers[0]['id']}/categories", headers=auth_headers(token)).json()["data"]
    assert len(cats) == 18

    # 同一邀请码再次使用 -> 已用完
    r = client.post(
        "/api/v1/auth/register",
        json={"username": "bob", "email": "bob@example.com", "password": "Passw0rd!", "invite_code": "ONCE1234"},
    )
    assert r.status_code == 400
    assert r.json()["code"] == 40013

    # 重复用户名 / 邮箱
    db.add(Invitation(code="MULTI123", type="platform", created_by=admin.id, max_uses=5, used_count=0, status="active"))
    db.commit()
    r = client.post(
        "/api/v1/auth/register",
        json={"username": "alice", "email": "alice2@example.com", "password": "Passw0rd!", "invite_code": "MULTI123"},
    )
    assert r.status_code == 409 and r.json()["code"] == 40910
    r = client.post(
        "/api/v1/auth/register",
        json={"username": "alice2", "email": "alice@example.com", "password": "Passw0rd!", "invite_code": "MULTI123"},
    )
    assert r.status_code == 409 and r.json()["code"] == 40911

    # 弱密码 / 非法用户名被参数校验拦截
    r = client.post(
        "/api/v1/auth/register",
        json={"username": "x y", "email": "z@example.com", "password": "123", "invite_code": "MULTI123"},
    )
    assert r.status_code == 422


def test_login_refresh_logout_and_password_change(client, register_user):
    u = register_user("charlie", password="Passw0rd!")
    # 错误密码 -> 401 且不泄露细节
    r = client.post("/api/v1/auth/login", json={"account": "charlie", "password": "wrong-pass"})
    assert r.status_code == 401
    assert r.json()["code"] == 40101
    assert "charlie" not in r.json()["message"]

    # 用户名或邮箱均可登录
    r1 = client.post("/api/v1/auth/login", json={"account": "charlie", "password": "Passw0rd!"})
    assert r1.status_code == 200
    r2 = client.post("/api/v1/auth/login", json={"account": u["email"], "password": "Passw0rd!"})
    assert r2.status_code == 200
    d = r2.json()["data"]
    refresh = d["refresh_token"]

    # 不能用访问令牌调用刷新接口
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": d["access_token"]})
    assert r.status_code == 401

    # 刷新令牌旋转：旧令牌立即失效
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code == 200, r.text
    new_tokens = r.json()["data"]
    assert new_tokens["refresh_token"] != refresh
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code == 401

    # 登出后：访问令牌和刷新令牌均失效
    r = client.post(
        "/api/v1/auth/logout",
        headers=auth_headers(new_tokens["access_token"]),
        json={"refresh_token": new_tokens["refresh_token"]},
    )
    assert r.status_code == 200
    r = client.get("/api/v1/auth/me", headers=auth_headers(new_tokens["access_token"]))
    assert r.status_code == 401
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": new_tokens["refresh_token"]})
    assert r.status_code == 401

    # 重新登录后修改密码：旧密码错误 -> 403；成功后旧令牌失效，新密码可登录
    r = client.post("/api/v1/auth/login", json={"account": "charlie", "password": "Passw0rd!"})
    d = r.json()["data"]
    h = auth_headers(d["access_token"])
    r = client.put("/api/v1/users/password", headers=h, json={"old_password": "bad-old", "new_password": "NewPassw0rd!"})
    assert r.status_code == 403 and r.json()["code"] == 40311
    r = client.put("/api/v1/users/password", headers=h, json={"old_password": "Passw0rd!", "new_password": "NewPassw0rd!"})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    assert client.post("/api/v1/auth/login", json={"account": "charlie", "password": "Passw0rd!"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"account": "charlie", "password": "NewPassw0rd!"}).status_code == 200

    # 未携带令牌
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/ledgers").status_code == 401


def test_profile_and_user_settings(client, register_user):
    u = register_user("dora")
    h = u["headers"]
    r = client.put("/api/v1/users/profile", headers=h, json={"username": "dora_new", "avatar_url": "https://example.com/a.png"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["username"] == "dora_new"
    # 头像地址必须 http/https
    assert client.put("/api/v1/users/profile", headers=h, json={"avatar_url": "javascript:alert(1)"}).status_code == 400

    r = client.put("/api/v1/users/settings", headers=h, json={"default_currency": "USD", "timezone": "UTC", "week_start_day": 0})
    assert r.status_code == 200, r.text
    assert r.json()["data"] == {"default_currency": "USD", "timezone": "UTC", "week_start_day": 0}
    # 不支持的币种 / 时区
    assert client.put("/api/v1/users/settings", headers=h, json={"default_currency": "XYZ"}).status_code == 422
    assert client.put("/api/v1/users/settings", headers=h, json={"timezone": "Mars/Base"}).status_code == 400

    # 设置仅影响之后新建的账本
    r = client.post("/api/v1/ledgers", headers=h, json={"name": "美元账本", "type": "personal"})
    assert r.status_code == 200, r.text
    new_ledger = r.json()["data"]
    assert new_ledger["base_currency"] == "USD"
    assert new_ledger["timezone"] == "UTC"
    assert new_ledger["week_start_day"] == 0


def test_refresh_token_expired_and_disabled_user(client, register_user, db):
    from datetime import timedelta

    from app.core.timeutil import utcnow
    from app.models import RefreshToken, User

    u = register_user("eve")
    # 伪造过期刷新令牌记录
    row = db.query(RefreshToken).filter(RefreshToken.user_id == u["user"]["id"]).order_by(RefreshToken.id.desc()).first()
    row.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": u["refresh"]})
    assert r.status_code == 401

    # 被禁用用户：已签发令牌立即失效，且无法登录
    db.query(User).filter(User.id == u["user"]["id"]).update({"status": "disabled"})
    db.commit()
    r = client.get("/api/v1/auth/me", headers=u["headers"])
    assert r.status_code == 403 and r.json()["code"] == 40310
    r = client.post("/api/v1/auth/login", json={"account": "eve", "password": "Passw0rd!"})
    assert r.status_code == 403
