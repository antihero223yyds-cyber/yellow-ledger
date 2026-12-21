"""OpenAI 兼容大模型调用（可选）：支持后台页面配置（加密入库）或 .env 环境变量。

优先级：管理后台保存的配置（system_settings.llm_config） > 环境变量 LLM_*。
未配置或调用失败时由上层降级到本地规则 / 统计事实模板。
"""
import json
import re

import httpx

from app.core.config import settings
from app.core.timeutil import iso_z, utcnow
from app.services import settings_service
from app.services.secret_crypto import decrypt_secret, encrypt_secret

LLM_CONFIG_KEY = "llm_config"
DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"


def _clean_base(url: str | None) -> str:
    return (url or "").strip().rstrip("/")


def get_stored_llm_config(db) -> dict | None:
    if db is None:
        return None
    val = settings_service.get_setting(db, LLM_CONFIG_KEY, None)
    if isinstance(val, dict) and val.get("api_key") and val.get("base_url") and val.get("model"):
        return val
    return None


def get_llm_config(db=None) -> dict | None:
    """返回当前生效的大模型配置；未配置返回 None。"""
    stored = get_stored_llm_config(db)
    if stored:
        key = decrypt_secret(stored.get("api_key"))
        if key:
            return {
                "api_key": key,
                "base_url": _clean_base(stored["base_url"]),
                "model": str(stored["model"]),
                "source": "database",
            }
    if settings.llm_configured:
        return {
            "api_key": settings.LLM_API_KEY.strip(),
            "base_url": _clean_base(settings.LLM_BASE_URL) or DEFAULT_BASE_URL,
            "model": (settings.LLM_MODEL or "").strip() or DEFAULT_MODEL,
            "source": "env",
        }
    return None


def is_configured(db=None) -> bool:
    return get_llm_config(db) is not None


def mask_api_key(key: str | None) -> str:
    key = (key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    tail = key[-4:]
    return f"sk-***{tail}" if key.startswith("sk-") else f"***{tail}"


def describe_llm_config(db) -> dict:
    """给后台页面的脱敏配置描述，绝不返回明文密钥。"""
    cfg = get_llm_config(db)
    if cfg is None:
        return {"configured": False, "source": "none", "base_url": "", "model": "", "api_key_masked": ""}
    return {
        "configured": True,
        "source": cfg["source"],
        "base_url": cfg["base_url"],
        "model": cfg["model"],
        "api_key_masked": mask_api_key(cfg["api_key"]),
    }


def validate_llm_fields(base_url: str | None, model: str | None) -> tuple[str, str]:
    base = _clean_base(base_url)
    if not base or not (base.startswith("http://") or base.startswith("https://")):
        raise ValueError("Base URL 必须以 http:// 或 https:// 开头")
    if len(base) > 200:
        raise ValueError("Base URL 过长")
    m = (model or "").strip()
    if not m:
        raise ValueError("模型名称不能为空")
    if len(m) > 80:
        raise ValueError("模型名称过长")
    return base, m


def save_llm_config(db, *, base_url: str | None = None, model: str | None = None,
                    api_key: str | None = None, clear: bool = False) -> None:
    if clear:
        settings_service.set_setting(db, LLM_CONFIG_KEY, None)
        return
    existing = settings_service.get_setting(db, LLM_CONFIG_KEY, None)
    existing = existing if isinstance(existing, dict) else {}
    base_raw = base_url if base_url not in (None, "") else (existing.get("base_url") or settings.LLM_BASE_URL)
    model_raw = model if model not in (None, "") else (
        existing.get("model") or (settings.LLM_MODEL if settings.llm_configured else "")
    )
    base, m = validate_llm_fields(base_raw, model_raw)
    new_key = (api_key or "").strip()
    if new_key:
        if len(new_key) < 8 or len(new_key) > 256:
            raise ValueError("API Key 长度不合法（应为 8-256 个字符）")
        encrypted = encrypt_secret(new_key)
    else:
        encrypted = existing.get("api_key")
        if not encrypted or decrypt_secret(encrypted) is None:
            raise ValueError("请填写 API Key")
    settings_service.set_setting(
        db,
        LLM_CONFIG_KEY,
        {"api_key": encrypted, "base_url": base, "model": m, "updated_at": iso_z(utcnow())},
    )


def _chat(messages: list[dict], json_mode: bool = False, cfg: dict | None = None,
          timeout: float | None = None) -> tuple[str | None, str | None]:
    if not cfg or not cfg.get("api_key"):
        return None, "llm_not_configured"
    url = cfg["base_url"].rstrip("/") + "/chat/completions"
    payload: dict = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": 0.1,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    try:
        resp = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {cfg['api_key']}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=timeout or settings.LLM_TIMEOUT_SECONDS,
        )
    except httpx.TimeoutException:
        return None, "llm_timeout"
    except httpx.HTTPError:
        return None, "llm_network_error"
    if resp.status_code >= 400:
        return None, f"llm_http_{resp.status_code}"
    try:
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            return None, "llm_empty"
        return content, None
    except (ValueError, KeyError, IndexError, TypeError):
        return None, "llm_bad_response"


def _friendly_error(err: str) -> str:
    if err == "llm_timeout":
        return "连接超时：请检查网络或 Base URL 是否可访问"
    if err == "llm_network_error":
        return "网络错误：无法连接该 Base URL，请检查地址与网络"
    if err == "llm_not_configured":
        return "尚未配置大模型"
    if err.startswith("llm_http_"):
        code = err.replace("llm_http_", "")
        mapping = {
            "401": "认证失败（HTTP 401）：API Key 无效或已失效",
            "403": "无权限（HTTP 403）：请检查 API Key 权限或模型是否可用",
            "404": "接口不存在（HTTP 404）：请检查 Base URL 是否正确（DeepSeek 为 https://api.deepseek.com）",
            "429": "请求过于频繁或余额不足（HTTP 429）",
            "400": "请求被拒绝（HTTP 400）：请检查模型名称是否正确",
        }
        return mapping.get(code, f"大模型服务返回错误（HTTP {code}）")
    if err in ("llm_bad_response", "llm_empty"):
        return "大模型返回格式异常，请确认该接口为 OpenAI 兼容的 /chat/completions"
    return "大模型调用失败"


def chat_text(system: str, user: str, db=None) -> tuple[str | None, str | None]:
    cfg = get_llm_config(db)
    if cfg is None:
        return None, "llm_not_configured"
    return _chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}], cfg=cfg
    )


def chat_json(system: str, user: str, db=None) -> tuple[dict | None, str | None]:
    cfg = get_llm_config(db)
    if cfg is None:
        return None, "llm_not_configured"
    content, err = _chat(
        [{"role": "system", "content": system}, {"role": "user", "content": user}],
        json_mode=True,
        cfg=cfg,
    )
    if err:
        return None, err
    text = (content or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        if not isinstance(data, dict):
            return None, "llm_bad_json"
        return data, None
    except (ValueError, TypeError):
        return None, "llm_bad_json"


def test_connection(db, *, base_url: str | None = None, model: str | None = None,
                    api_key: str | None = None) -> tuple[bool, str]:
    """用表单当前值（或已保存/环境变量值）做一次真实连通性测试。"""
    existing = settings_service.get_setting(db, LLM_CONFIG_KEY, None) if db is not None else None
    existing = existing if isinstance(existing, dict) else {}
    key = (api_key or "").strip() or decrypt_secret(existing.get("api_key")) or (
        settings.LLM_API_KEY.strip() if settings.llm_configured else ""
    )
    if not key:
        return False, "请先填写 API Key 再测试连接"
    base_raw = base_url if base_url not in (None, "") else (
        existing.get("base_url") or settings.LLM_BASE_URL
    )
    env_model = settings.LLM_MODEL if settings.llm_configured else ""
    model_raw = model if model not in (None, "") else (existing.get("model") or env_model)
    try:
        base, m = validate_llm_fields(base_raw, model_raw)
    except ValueError as exc:
        return False, str(exc)
    cfg = {"api_key": key, "base_url": base, "model": m}
    # 本地 Ollama 模型首次加载可能较慢，连接测试给 30 秒
    text, err = _chat([{"role": "user", "content": "请只回复四个字：连接成功"}], cfg=cfg, timeout=30.0)
    if err:
        return False, _friendly_error(err)
    return True, (text or "连接成功").strip()[:120]
