"""平台管理后台、邀请码、用户禁用/启用、系统配置、日志保留与导出权限。"""
from datetime import timedelta

from app.core.timeutil import utcnow
from tests.conftest import auth_headers, today_local
from tests.utils import add_tx, cats_by_name, invite_member, join_ledger


def test_admin_authorization_and_platform_invitations(client, register_user, admin_user):
    normal = register_user("normaluser")
    ah = admin_user["headers"]

    # 普通用户访问任何管理接口都是 403
    for method, url, body in [
        ("get", "/api/v1/admin/overview", None),
        ("get", "/api/v1/admin/invitations", None),
        ("post", "/api/v1/admin/invitations", {"max_uses": 1}),
        ("get", "/api/v1/admin/users", None),
        ("get", "/api/v1/admin/settings", None),
        ("put", "/api/v1/admin/settings", {"ai_enabled": False}),
        ("post", "/api/v1/admin/ai-logs/purge", None),
    ]:
        r = getattr(client, method)(url, headers=normal["headers"], **({"json": body} if body is not None else {}))
        assert r.status_code == 403, f"{method} {url}: {r.status_code} {r.text}"
    # 未登录 401
    assert client.get("/api/v1/admin/overview").status_code == 401

    # 管理员概览
    ov = client.get("/api/v1/admin/overview", headers=ah).json()["data"]
    assert ov["total_users"] >= 3 and ov["active_users"] >= 3
    assert ov["ledgers"] >= 1

    # 平台邀请码：可用次数 2
    r = client.post("/api/v1/admin/invitations", headers=ah, json={"max_uses": 2, "expires_in_hours": 24})
    assert r.status_code == 200, r.text
    inv = r.json()["data"]
    assert inv["type"] == "platform" and inv["max_uses"] == 2 and inv["used_count"] == 0

    r1 = client.post("/api/v1/auth/register", json={"username": "newone1", "email": "newone1@example.com", "password": "Passw0rd!", "invite_code": inv["code"]})
    assert r1.status_code == 200, r1.text
    r2 = client.post("/api/v1/auth/register", json={"username": "newone2", "email": "newone2@example.com", "password": "Passw0rd!", "invite_code": inv["code"]})
    assert r2.status_code == 200, r2.text
    # 第三次超出次数
    r3 = client.post("/api/v1/auth/register", json={"username": "newone3", "email": "newone3@example.com", "password": "Passw0rd!", "invite_code": inv["code"]})
    assert r3.status_code == 400 and r3.json()["code"] == 40013
    listed = client.get("/api/v1/admin/invitations", headers=ah).json()["data"]
    row = next(i for i in listed if i["id"] == inv["id"])
    assert row["used_count"] == 2 and row["status"] == "exhausted"

    # 新建邀请码并撤销
    inv2 = client.post("/api/v1/admin/invitations", headers=ah, json={"max_uses": 3}).json()["data"]
    assert client.delete(f"/api/v1/admin/invitations/{inv2['id']}", headers=ah).status_code == 200
    r = client.post("/api/v1/auth/register", json={"username": "newone4", "email": "newone4@example.com", "password": "Passw0rd!", "invite_code": inv2["code"]})
    assert r.status_code == 400 and "撤销" in r.json()["message"]
    assert client.delete("/api/v1/admin/invitations/999999", headers=ah).status_code == 404

    # 平台管理员不能绕过成员权限读取他人账本
    assert client.get(f"/api/v1/ledgers/{normal['ledger_id']}", headers=ah).status_code == 403
    assert client.get(f"/api/v1/transactions?ledger_id={normal['ledger_id']}", headers=ah).status_code == 403
    assert client.get(f"/api/v1/statistics/overview?ledger_id={normal['ledger_id']}", headers=ah).status_code == 403


def test_admin_user_status_settings_and_log_purge(client, register_user, admin_user, db):
    ah = admin_user["headers"]
    u = register_user("tobedisabled")

    page_data = client.get("/api/v1/admin/users?keyword=tobedisabled", headers=ah).json()["data"]
    assert page_data["total"] == 1
    row = page_data["items"][0]
    assert row["username"] == "tobedisabled" and row["ledger_count"] == 1
    assert "password_hash" not in row
    uid = row["id"]

    # 禁用用户：立即踢下线、无法再登录
    r = client.put(f"/api/v1/admin/users/{uid}/status", headers=ah, json={"status": "disabled"})
    assert r.status_code == 200 and r.json()["data"]["status"] == "disabled"
    assert client.get("/api/v1/auth/me", headers=u["headers"]).status_code == 403
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": u["refresh"]}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"account": "tobedisabled", "password": "Passw0rd!"}).status_code == 403
    # 被禁用用户再次登录也拿不到令牌，重新启用后恢复
    assert client.put(f"/api/v1/admin/users/{uid}/status", headers=ah, json={"status": "active"}).status_code == 200
    r = client.post("/api/v1/auth/login", json={"account": "tobedisabled", "password": "Passw0rd!"})
    assert r.status_code == 200
    fresh_headers = auth_headers(r.json()["data"]["access_token"])

    # 不能禁用自己或平台管理员
    admin_id = admin_user["user"]["id"]
    assert client.put(f"/api/v1/admin/users/{admin_id}/status", headers=ah, json={"status": "disabled"}).status_code == 400
    assert client.put("/api/v1/admin/users/999999/status", headers=ah, json={"status": "disabled"}).status_code == 404

    # 系统设置
    s = client.get("/api/v1/admin/settings", headers=ah).json()["data"]
    assert s["site_name"] == "小黄账" and s["ai_enabled"] is True and s["require_invite"] is True
    assert s["llm_configured"] is False and s["llm_model"] is None
    assert "CNY" in s["supported_currencies"]
    r = client.put("/api/v1/admin/settings", headers=ah, json={"site_name": "小黄账 Pro", "ai_enabled": False, "ai_log_retention_days": 7})
    assert r.status_code == 200
    s2 = client.get("/api/v1/admin/settings", headers=ah).json()["data"]
    assert s2["site_name"] == "小黄账 Pro" and s2["ai_enabled"] is False and s2["ai_log_retention_days"] == 7
    meta = client.get("/api/v1/meta", headers=fresh_headers).json()["data"]
    assert meta["site_name"] == "小黄账 Pro" and meta["ai_enabled"] is False
    # 恢复正常配置
    client.put("/api/v1/admin/settings", headers=ah, json={"site_name": "小黄账", "ai_enabled": True, "ai_log_retention_days": 30})

    # AI 日志保留清理：7 天前的旧日志被删除，新日志保留
    fresh = register_user("loguser")
    r = client.post("/api/v1/ai/parse", headers=fresh["headers"], json={"ledger_id": fresh["ledger_id"], "text": "午餐25元"})
    assert r.status_code == 200
    from app.models import AiParseLog

    old_log = db.query(AiParseLog).first()
    old_log.created_at = utcnow() - timedelta(days=40)
    db.commit()
    r = client.post("/api/v1/admin/ai-logs/purge", headers=ah)
    assert r.status_code == 200 and r.json()["data"]["older_than_days"] == 30
    assert r.json()["data"]["deleted"] == 1
    assert db.query(AiParseLog).count() == 0


def test_export_permissions_and_notification_flow(client, register_user):
    owner = register_user("export_owner")
    viewer = register_user("export_viewer")
    member = register_user("export_member")
    h, lid = owner["headers"], owner["ledger_id"]
    today = today_local()
    cats = cats_by_name(client, h, lid)
    tx = add_tx(client, h, lid, amount="20", cat_id=cats["餐饮"]["id"], tx_at=today, note="早餐")

    # 邀请成员与只读成员加入；所有者收到"新成员加入"通知
    join_ledger(client, member["headers"], invite_member(client, h, lid, "member"))
    join_ledger(client, viewer["headers"], invite_member(client, h, lid, "viewer"))
    notes = client.get("/api/v1/notifications", headers=h).json()["data"]
    assert any(n["type"] == "member_joined" for n in notes["items"])

    # 只读成员可导出未删除账单，但不能查看/导出已删除账单
    assert client.get(f"/api/v1/transactions/export?ledger_id={lid}", headers=viewer["headers"]).status_code == 200
    assert client.get(f"/api/v1/transactions/export?ledger_id={lid}&include_deleted=true", headers=viewer["headers"]).status_code == 403
    assert client.get(f"/api/v1/transactions/export?ledger_id={lid}&include_deleted=true", headers=member["headers"]).status_code == 403
    assert client.get(f"/api/v1/transactions?ledger_id={lid}&include_deleted=true", headers=member["headers"]).status_code == 403
    assert client.get(f"/api/v1/transactions/export?ledger_id={lid}&include_deleted=true", headers=h).status_code == 200

    # 删除后：普通导出不含该账单，include_deleted 导出含"已删除"
    assert client.delete(f"/api/v1/transactions/{tx['id']}", headers=h).status_code == 200
    plain = client.get(f"/api/v1/transactions/export?ledger_id={lid}", headers=h).content.decode("utf-8-sig")
    assert "早餐" not in plain
    with_del = client.get(f"/api/v1/transactions/export?ledger_id={lid}&include_deleted=true", headers=h).content.decode("utf-8-sig")
    assert "早餐" in with_del and "已删除" in with_del

    # 非成员导出一律 403
    outsider = register_user("export_outsider")
    assert client.get(f"/api/v1/transactions/export?ledger_id={lid}", headers=outsider["headers"]).status_code == 403

    # 通知只能操作自己的
    n = client.get("/api/v1/notifications", headers=h).json()["data"]["items"][0]
    assert client.put(f"/api/v1/notifications/{n['id']}/read", headers=outsider["headers"]).status_code == 404
    assert client.put(f"/api/v1/notifications/{n['id']}/read", headers=h).status_code == 200
    assert client.get("/api/v1/notifications", headers=h).json()["data"]["unread_count"] == 1


def test_admin_llm_config_encrypted_and_connection_test(client, register_user, admin_user, monkeypatch):
    """后台大模型接入：DeepSeek 等 OpenAI 兼容接口可配置，密钥加密入库、脱敏展示、支持测试连接。"""
    from app.db.session import SessionLocal
    from app.models import SystemSetting
    from app.services import ai_service, llm_provider

    normal = register_user("llm_normal")
    ah = admin_user["headers"]

    # 普通用户无权测试连接/写入配置
    assert client.post("/api/v1/admin/llm/test", headers=normal["headers"], json={}).status_code == 403
    assert client.put("/api/v1/admin/settings", headers=normal["headers"], json={"llm_api_key": "sk-x"}).status_code == 403

    secret = "sk-deepseek-test-1234567890abcd"
    # 参数校验：非 http(s) base_url / 空模型 / 未提供 key
    assert client.put("/api/v1/admin/settings", headers=ah,
                      json={"llm_base_url": "ftp://x", "llm_model": "deepseek-chat", "llm_api_key": secret}).status_code == 400
    assert client.put("/api/v1/admin/settings", headers=ah,
                      json={"llm_base_url": "https://api.deepseek.com", "llm_model": "  ", "llm_api_key": secret}).status_code == 400
    assert client.put("/api/v1/admin/settings", headers=ah,
                      json={"llm_base_url": "https://api.deepseek.com", "llm_model": "deepseek-chat"}).status_code == 400

    # 保存 DeepSeek 配置
    r = client.put("/api/v1/admin/settings", headers=ah, json={
        "llm_base_url": "https://api.deepseek.com/",
        "llm_model": "deepseek-chat",
        "llm_api_key": secret,
    })
    assert r.status_code == 200, r.text

    data = client.get("/api/v1/admin/settings", headers=ah).json()["data"]
    llm = data["llm"]
    assert llm["configured"] is True and llm["source"] == "database"
    assert llm["base_url"] == "https://api.deepseek.com" and llm["model"] == "deepseek-chat"
    assert llm["api_key_masked"] == "sk-***abcd"
    assert data["llm_configured"] is True and data["llm_model"] == "deepseek-chat"
    # 接口任何位置都不出现明文密钥
    assert secret not in str(data)
    # 数据库中保存的是密文（enc: 前缀），而非明文
    with SessionLocal() as s:
        row = s.get(SystemSetting, "llm_config")
        stored = row.value
        assert stored["api_key"].startswith("enc:") and secret not in stored["api_key"]
        assert stored["base_url"] == "https://api.deepseek.com"
        # AI 各功能读取到运行时配置
        assert llm_provider.is_configured(s) and ai_service.llm_available(s)

    # 普通用户 /meta 也能看到“已配置”状态（不含密钥与地址细节）
    meta = client.get("/api/v1/meta", headers=normal["headers"]).json()["data"]
    assert meta["llm_configured"] is True and meta["llm_model"] == "deepseek-chat"

    # 全局 AI 开关关闭时，AI 服务不可用（即使模型已配置）
    with SessionLocal() as s:
        from app.services import settings_service
        settings_service.set_setting(s, "ai_enabled", False)
        s.commit()
        assert ai_service.llm_available(s) is False
        settings_service.set_setting(s, "ai_enabled", True)
        s.commit()

    # 只改模型名，不重填 Key：沿用已保存的加密密钥
    assert client.put("/api/v1/admin/settings", headers=ah, json={"llm_model": "deepseek-reasoner"}).status_code == 200
    llm2 = client.get("/api/v1/admin/settings", headers=ah).json()["data"]["llm"]
    assert llm2["model"] == "deepseek-reasoner" and llm2["api_key_masked"] == "sk-***abcd"

    # 测试连接：不填 Key 时使用已保存密钥；不发起真实网络（桩替换 _chat）
    captured = {}

    def fake_ok(messages, json_mode=False, cfg=None, timeout=None):
        captured["cfg"] = cfg
        captured["timeout"] = timeout
        return "连接成功", None

    monkeypatch.setattr(llm_provider, "_chat", fake_ok)
    r = client.post("/api/v1/admin/llm/test", headers=ah,
                    json={"llm_base_url": "https://api.deepseek.com", "llm_model": "deepseek-chat"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["reply"] == "连接成功"
    assert captured["cfg"] == {"api_key": secret, "base_url": "https://api.deepseek.com", "model": "deepseek-chat"}

    # 连通性失败返回可读原因（401 / 超时）
    monkeypatch.setattr(llm_provider, "_chat", lambda *a, **kw: (None, "llm_http_401"))
    r = client.post("/api/v1/admin/llm/test", headers=ah, json={})
    assert r.status_code == 400 and "401" in r.json()["message"] and "API Key" in r.json()["message"]
    monkeypatch.setattr(llm_provider, "_chat", lambda *a, **kw: (None, "llm_timeout"))
    r = client.post("/api/v1/admin/llm/test", headers=ah, json={})
    assert r.status_code == 400 and "超时" in r.json()["message"]

    # chat_json 走运行时配置：桩返回 JSON 字符串可被解析；失败时返回错误码供上层降级
    monkeypatch.setattr(llm_provider, "_chat", lambda *a, **kw: ('```json\n{"ok": true}\n```', None))
    with SessionLocal() as s:
        data_json, err = llm_provider.chat_json("sys", "user", db=s)
        assert err is None and data_json == {"ok": True}
        monkeypatch.setattr(llm_provider, "_chat", lambda *a, **kw: (None, "llm_timeout"))
        data_json, err = llm_provider.chat_json("sys", "user", db=s)
        assert data_json is None and err == "llm_timeout"

    # 清除密钥后恢复未配置状态；也可新填写密钥覆盖
    assert client.put("/api/v1/admin/settings", headers=ah, json={"llm_clear_api_key": True}).status_code == 200
    llm3 = client.get("/api/v1/admin/settings", headers=ah).json()["data"]["llm"]
    assert llm3 == {"configured": False, "source": "none", "base_url": "", "model": "", "api_key_masked": ""}
    with SessionLocal() as s:
        assert llm_provider.is_configured(s) is False and ai_service.llm_available(s) is False
    # 清除后不填 Key 无法仅靠改地址重新启用
    assert client.put("/api/v1/admin/settings", headers=ah,
                      json={"llm_base_url": "https://api.deepseek.com", "llm_model": "deepseek-chat"}).status_code == 400
    # 未配置时测试连接提示先填 Key
    monkeypatch.setattr(llm_provider, "_chat", fake_ok)
    r = client.post("/api/v1/admin/llm/test", headers=ah, json={"llm_base_url": "https://api.deepseek.com", "llm_model": "deepseek-chat"})
    assert r.status_code == 400 and "API Key" in r.json()["message"]


def test_admin_ollama_models_discovery(client, admin_user, register_user, monkeypatch):
    """Ollama 本地模型探测：管理员读取本机已安装模型；Ollama 未运行时给出提示而不是 500。"""
    import httpx as httpx_mod
    import app.api.v1.admin as admin_mod

    normal = register_user("ollama_normal")
    ah = admin_user["headers"]
    url = "/api/v1/admin/llm/ollama-models?base_url=http://127.0.0.1:11434/v1"
    assert client.get(url, headers=normal["headers"]).status_code == 403
    assert client.get("/api/v1/admin/llm/ollama-models?base_url=ftp://x", headers=ah).status_code == 400

    calls = {}

    class FakeResp:
        status_code = 200

        def json(self):
            return {"models": [{"name": "qwen2.5-coder:7b"}, {"name": "qwen2.5:7b"}, {"name": "qwen2.5-coder:7b"}]}

    def fake_get(u, timeout=None, **kw):
        calls["url"] = u
        calls["timeout"] = timeout
        return FakeResp()

    monkeypatch.setattr(admin_mod.httpx, "get", fake_get)
    r = client.get(url, headers=ah)
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["reachable"] is True and data["base_url"] == "http://127.0.0.1:11434/v1"
    assert data["models"] == ["qwen2.5-coder:7b", "qwen2.5:7b"]  # 去重 + 排序
    assert calls["url"] == "http://127.0.0.1:11434/api/tags"

    # 不带 /v1 的 Base URL 也能正确探测
    r = client.get("/api/v1/admin/llm/ollama-models?base_url=http://127.0.0.1:11434", headers=ah)
    assert r.status_code == 200 and calls["url"] == "http://127.0.0.1:11434/api/tags"

    # Ollama 已运行但没有任何模型
    class EmptyResp(FakeResp):
        def json(self):
            return {"models": []}

    monkeypatch.setattr(admin_mod.httpx, "get", lambda *a, **kw: EmptyResp())
    data = client.get(url, headers=ah).json()["data"]
    assert data["reachable"] is True and data["models"] == [] and "还没有" in data["message"]

    # Ollama 未启动：返回 reachable=False 与可读提示，而不是 500
    def fake_fail(*a, **kw):
        raise httpx_mod.ConnectError("connection refused")

    monkeypatch.setattr(admin_mod.httpx, "get", fake_fail)
    r = client.get(url, headers=ah)
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["reachable"] is False and data["models"] == [] and "Ollama" in data["message"]
