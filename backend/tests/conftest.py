import os
from pathlib import Path


def _resolve_test_database_url() -> str:
    """测试库连接串：优先读 TEST_DATABASE_URL；否则复用本地未提交的 .env 的 DATABASE_URL，仅把库名换成测试库。

    仓库内不保存任何数据库密码；克隆仓库后请复制 .env.example 为 .env 并填入本机 MySQL 账号密码，
    或显式设置环境变量 TEST_DATABASE_URL=mysql+pymysql://user:pass@127.0.0.1:3306/yellow_ledger_test?charset=utf8mb4
    """
    explicit = os.environ.get("TEST_DATABASE_URL", "").strip()
    if explicit:
        return explicit
    candidates: list[str] = []
    env_file = Path(__file__).resolve().parents[1] / ".env"
    if env_file.exists():
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line.startswith("DATABASE_URL="):
                candidates.append(line.split("=", 1)[1].strip().strip('"').strip("'"))
                break
    candidates.append(os.environ.get("DATABASE_URL", ""))
    for url in candidates:
        if url and "/yellow_ledger" in url:
            return url.replace("/yellow_ledger", "/yellow_ledger_test", 1)
    return "mysql+pymysql://root@127.0.0.1:3306/yellow_ledger_test?charset=utf8mb4"


# 必须在导入 app 之前设置测试环境：使用本机 MySQL 的独立测试库与独立的测试密钥
os.environ["DATABASE_URL"] = _resolve_test_database_url()
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["LLM_API_KEY"] = ""
os.environ["JWT_SECRET"] = "yellow-ledger-test-secret-0123456789abcdef"
os.environ["ALLOW_REGISTRATION_WITHOUT_INVITE"] = "false"
os.environ["ENV"] = "test"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.core.timeutil import local_today  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Invitation, User  # noqa: E402

assert "yellow_ledger_test" in settings.DATABASE_URL, "测试必须使用独立测试库"


@pytest.fixture(scope="session", autouse=True)
def _create_schema():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def _clean_db():
    app.state.limiter.reset()
    with engine.begin() as conn:
        conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))
        tables = [t.name for t in Base.metadata.sorted_tables]
        for t in tables:
            conn.execute(text(f"TRUNCATE TABLE `{t}`"))
        conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))
    yield


@pytest.fixture()
def db():
    session = Session(engine, autoflush=False, expire_on_commit=False)
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def auth_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def register_user(client, db):
    counter = {"n": 0}

    def _do(username: str, password: str = "Passw0rd!", email: str | None = None, login: bool = True) -> dict:
        counter["n"] += 1
        email = email or f"{username.lower()}{counter['n']}@example.com"
        code = f"INV{counter['n']:04d}{username[:6].upper()}"
        inviter = User(
            username=f"inviter{counter['n']}",
            email=f"inviter{counter['n']}@example.com",
            password_hash="x",
            is_platform_admin=True,
            status="active",
        )
        db.add(inviter)
        db.flush()
        db.add(
            Invitation(
                code=code,
                type="platform",
                created_by=inviter.id,
                max_uses=1,
                used_count=0,
                status="active",
                expires_at=None,
            )
        )
        db.commit()
        resp = client.post(
            "/api/v1/auth/register",
            json={"username": username, "email": email, "password": password, "invite_code": code},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        token = data["access_token"]
        r = client.get("/api/v1/ledgers", headers=auth_headers(token))
        assert r.status_code == 200, r.text
        personal = r.json()["data"][0]
        return {
            "token": token,
            "refresh": data["refresh_token"],
            "headers": auth_headers(token),
            "user": data["user"],
            "password": password,
            "email": email,
            "ledger_id": personal["id"],
        }

    return _do


@pytest.fixture()
def admin_user(db, client):
    user = User(
        username="platform_admin",
        email="platform_admin@example.com",
        password_hash=hash_password("Admin@12345"),
        is_platform_admin=True,
        status="active",
    )
    db.add(user)
    db.commit()
    resp = client.post("/api/v1/auth/login", json={"account": "platform_admin", "password": "Admin@12345"})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    return {
        "token": data["access_token"],
        "headers": auth_headers(data["access_token"]),
        "user": data["user"],
    }


def today_local() -> str:
    return local_today("Asia/Shanghai").isoformat()
