import pytest

from app import cli


def test_reset_password_and_validation(client, register_user):
    u = register_user("clireset")
    h = u["headers"]
    assert client.get("/api/v1/auth/me", headers=h).status_code == 200

    # 参数校验
    assert cli.main(["reset-password", "--password", "short"]) == 1
    assert cli.main(["reset-password", "--username", "clireset", "--password", "short"]) == 1
    assert cli.main(["reset-password", "--username", "clireset", "--password", " padded123 "]) == 1
    assert cli.main(["reset-password", "--username", "no_such_user_xyz", "--password", "NewPass@12345"]) == 1

    # 重置成功：新密码可登录，旧密码失效，旧令牌全部失效
    assert cli.main(["reset-password", "--username", "clireset", "--password", "NewPass@12345"]) == 0
    assert client.get("/api/v1/auth/me", headers=h).status_code == 401
    assert client.post("/api/v1/auth/login", json={"account": "clireset", "password": "Passw0rd!"}).status_code == 401
    r = client.post("/api/v1/auth/login", json={"account": "clireset", "password": "NewPass@12345"})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {r.json()['data']['access_token']}"}).status_code == 200

    # 也支持用邮箱定位
    assert cli.main(["reset-password", "--email", u["user"]["email"], "--password", "OtherPass@123"]) == 0
    assert client.post("/api/v1/auth/login", json={"account": "clireset", "password": "OtherPass@123"}).status_code == 200

    # 数据库中永远是 Argon2id 哈希，而不是明文
    from app.db.session import SessionLocal
    from app.models import User
    from sqlalchemy import select

    with SessionLocal() as db:
        row = db.scalar(select(User).where(User.username == "clireset"))
        assert row.password_hash.startswith("$argon2id$") and "OtherPass@123" not in row.password_hash
