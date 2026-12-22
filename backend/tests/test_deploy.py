"""云端部署相关配置测试（CORS 正则、来源规范化、生产环境首页指引）。"""

from fastapi.testclient import TestClient

from app.core.config import Settings, settings
from app.main import create_app


def test_cors_settings_normalization():
    s = Settings(
        CORS_ORIGINS="https://demo.vercel.app/, http://localhost:5173 ",
        CORS_ORIGIN_REGEX=r"https://.*\.vercel\.app",
    )
    assert s.cors_origin_list == ["https://demo.vercel.app", "http://localhost:5173"]
    assert s.CORS_ORIGIN_REGEX == r"https://.*\.vercel\.app"


def test_cors_regex_allows_vercel_preview_origin(monkeypatch):
    # 测试环境默认未配置正则；模拟生产配置后，预检请求应允许任意 vercel.app 预览域名
    monkeypatch.setattr(settings, "CORS_ORIGIN_REGEX", r"https://.*\.vercel\.app")
    app2 = create_app()
    client = TestClient(app2)
    origin = "https://yellow-ledger-abc123-antihero.vercel.app"
    r = client.options(
        "/api/v1/health",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == origin
    # 非白名单来源不允许
    r2 = client.options(
        "/api/v1/health",
        headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET"},
    )
    assert r2.headers.get("access-control-allow-origin") != "https://evil.example.com"


def test_root_landing_production_message(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    client = TestClient(create_app())
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Vercel 前端域名" in resp.text and "5173" not in resp.text
