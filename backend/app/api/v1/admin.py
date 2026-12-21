"""平台管理后台接口：仅平台管理员可用（不能借此查看其他用户账本明细）。"""
import secrets
from datetime import timedelta

import httpx

from fastapi import APIRouter, Depends, Query
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import require_platform_admin
from app.core.errors import AppError, ErrCode, bad_request, not_found
from app.core.resp import ok, page
from app.core.timeutil import iso_z, utcnow
from app.db.session import get_db
from app.models import (
    AiParseLog,
    Invitation,
    Ledger,
    LedgerMember,
    Transaction,
    User,
)
from app.schemas import AdminInviteIn, LlmTestIn, SystemSettingsIn, UserStatusIn
from app.services import ledger_service, llm_provider, settings_service
from app.services.serializers import invitation_out, user_out

router = APIRouter()


@router.get("/admin/invitations")
def list_platform_invitations(
    status: str | None = Query(default=None, pattern="^(active|revoked|exhausted)$"),
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    stmt = select(Invitation).where(Invitation.type == "platform")
    if status:
        stmt = stmt.where(Invitation.status == status)
    rows = db.scalars(stmt.order_by(Invitation.id.desc()).limit(200)).all()
    return ok([invitation_out(i) for i in rows])


@router.post("/admin/invitations")
def create_platform_invitation(
    payload: AdminInviteIn,
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    inv = Invitation(
        code=ledger_service.generate_invite_code(db, prefix="PT"),
        type="platform",
        role=None,
        created_by=admin.id,
        max_uses=payload.max_uses,
        used_count=0,
        expires_at=utcnow() + timedelta(hours=payload.expires_in_hours),
        status="active",
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    return ok(invitation_out(inv), "平台邀请码已生成")


@router.delete("/admin/invitations/{invitation_id}")
def revoke_platform_invitation(
    invitation_id: int,
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    inv = db.get(Invitation, invitation_id)
    if inv is None or inv.type != "platform":
        raise not_found("邀请码不存在")
    if inv.status == "active":
        inv.status = "revoked"
        db.commit()
    return ok(None, "邀请码已撤销")


@router.get("/admin/users")
def list_users(
    keyword: str | None = Query(default=None, max_length=60),
    status: str | None = Query(default=None, pattern="^(active|disabled)$"),
    page_no: int = Query(default=1, alias="page", ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    conds = []
    if keyword:
        kw = keyword.strip()
        conds.append(User.username.contains(kw, autoescape=True) | User.email.contains(kw, autoescape=True))
    if status:
        conds.append(User.status == status)
    total = db.scalar(select(func.count(User.id)).where(*conds)) or 0
    users = list(
        db.scalars(
            select(User).where(*conds).order_by(User.id.asc())
            .offset((page_no - 1) * page_size).limit(page_size)
        ).all()
    )
    ids = [u.id for u in users]
    counts = dict(
        db.execute(
            select(LedgerMember.user_id, func.count(LedgerMember.id))
            .where(LedgerMember.user_id.in_(ids or [0]))
            .group_by(LedgerMember.user_id)
        ).all()
    )
    items = []
    for u in users:
        d = user_out(u)
        d["ledger_count"] = int(counts.get(u.id, 0))
        items.append(d)
    return ok(page(items, int(total), page_no, page_size))


@router.put("/admin/users/{user_id}/status")
def update_user_status(
    user_id: int,
    payload: UserStatusIn,
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise not_found("用户不存在")
    if user.id == admin.id and payload.status == "disabled":
        raise bad_request("不能禁用当前登录的平台管理员账号")
    if user.is_platform_admin and payload.status == "disabled":
        raise bad_request("不能禁用平台管理员账号，请先取消其管理员身份")
    user.status = payload.status
    if payload.status == "disabled":
        # 禁用后立即使已签发令牌失效
        user.token_version = user.token_version + 1
        ledger_service.revoke_all_refresh_tokens(db, user.id)
    db.commit()
    db.refresh(user)
    return ok(user_out(user), "用户状态已更新")


@router.get("/admin/settings")
def get_system_settings(admin: User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    stored = {
        "site_name": settings_service.get_setting(db, "site_name", "小黄账"),
        "ai_enabled": bool(settings_service.get_setting(db, "ai_enabled", True)),
        "ai_log_retention_days": int(
            settings_service.get_setting(db, "ai_log_retention_days", settings.AI_LOG_RETENTION_DAYS)
        ),
    }
    llm_desc = llm_provider.describe_llm_config(db)
    return ok(
        {
            **stored,
            "llm": llm_desc,
            "llm_configured": llm_desc["configured"],
            "llm_model": llm_desc["model"] or None,
            "require_invite": not settings.ALLOW_REGISTRATION_WITHOUT_INVITE,
            "supported_currencies": list(settings.supported_currencies),
            "draft_ttl_minutes": settings.DRAFT_TTL_MINUTES,
            "access_token_minutes": settings.ACCESS_TOKEN_MINUTES,
        }
    )


@router.put("/admin/settings")
def update_system_settings(
    payload: SystemSettingsIn,
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    data = payload.model_dump(exclude_unset=True)
    if "site_name" in data and data["site_name"] is not None:
        name = data["site_name"].strip()
        if not name:
            raise bad_request("站点名称不能为空")
        settings_service.set_setting(db, "site_name", name)
    if "ai_enabled" in data and data["ai_enabled"] is not None:
        settings_service.set_setting(db, "ai_enabled", bool(data["ai_enabled"]))
    if "ai_log_retention_days" in data and data["ai_log_retention_days"] is not None:
        settings_service.set_setting(db, "ai_log_retention_days", int(data["ai_log_retention_days"]))
    llm_keys = ("llm_base_url", "llm_model", "llm_api_key", "llm_clear_api_key")
    if any(k in data for k in llm_keys):
        try:
            if data.get("llm_clear_api_key"):
                llm_provider.save_llm_config(db, clear=True)
            else:
                llm_provider.save_llm_config(
                    db,
                    base_url=data.get("llm_base_url"),
                    model=data.get("llm_model"),
                    api_key=data.get("llm_api_key"),
                )
        except ValueError as exc:
            db.rollback()
            raise bad_request(str(exc))
    db.commit()
    return ok(None, "系统设置已保存")


@router.get("/admin/llm/ollama-models")
def list_ollama_models(
    base_url: str | None = Query(default=None, max_length=200),
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    """探测本机 Ollama 服务并返回已安装模型列表，方便接入本地模型。"""
    root = (base_url or "http://127.0.0.1:11434/v1").strip().rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    if not (root.startswith("http://") or root.startswith("https://")):
        raise bad_request("Base URL 必须以 http:// 或 https:// 开头")
    try:
        resp = httpx.get(root.rstrip("/") + "/api/tags", timeout=4.0)
        if resp.status_code >= 400:
            raise ValueError(f"HTTP {resp.status_code}")
        payload = resp.json()
        names = sorted({str(m.get("name")) for m in payload.get("models", []) if isinstance(m, dict) and m.get("name")})
    except Exception:
        return ok(
            {
                "reachable": False,
                "base_url": root.rstrip("/") + "/v1",
                "models": [],
                "message": "未检测到本机 Ollama 服务：请先启动 Ollama（桌面应用或命令行 ollama serve），并确认已 ollama pull 模型",
            }
        )
    return ok(
        {
            "reachable": True,
            "base_url": root.rstrip("/") + "/v1",
            "models": names,
            "message": f"已读取本机模型 {len(names)} 个" if names else "Ollama 已启动，但还没有下载任何模型（可执行 ollama pull qwen2.5:7b）",
        }
    )


@router.post("/admin/llm/test")
def test_llm_connection(
    payload: LlmTestIn,
    admin: User = Depends(require_platform_admin),
    db: Session = Depends(get_db),
):
    """使用表单当前值（API Key 留空时用已保存的密钥）真实调用一次大模型接口。"""
    ok_flag, message = llm_provider.test_connection(
        db,
        base_url=payload.llm_base_url,
        model=payload.llm_model,
        api_key=payload.llm_api_key,
    )
    if not ok_flag:
        raise AppError(400, ErrCode.VALIDATION, message)
    return ok({"ok": True, "reply": message}, "连接成功，大模型接口可用")


@router.post("/admin/ai-logs/purge")
def purge_ai_logs(admin: User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    days = int(settings_service.get_setting(db, "ai_log_retention_days", settings.AI_LOG_RETENTION_DAYS))
    cutoff = utcnow() - timedelta(days=days)
    result = db.execute(delete(AiParseLog).where(AiParseLog.created_at < cutoff))
    db.commit()
    return ok({"deleted": result.rowcount or 0, "older_than_days": days}, "过期 AI 解析日志已清理")


@router.get("/admin/overview")
def platform_overview(admin: User = Depends(require_platform_admin), db: Session = Depends(get_db)):
    total_users = db.scalar(select(func.count(User.id))) or 0
    active_users = db.scalar(select(func.count(User.id)).where(User.status == "active")) or 0
    ledgers = db.scalar(select(func.count(Ledger.id)).where(Ledger.deleted_at.is_(None))) or 0
    txs = db.scalar(select(func.count(Transaction.id)).where(Transaction.deleted_at.is_(None))) or 0
    invites = db.scalar(
        select(func.count(Invitation.id)).where(Invitation.type == "platform", Invitation.status == "active")
    ) or 0
    since = utcnow() - timedelta(days=7)
    parses = db.scalar(select(func.count(AiParseLog.id)).where(AiParseLog.created_at >= since)) or 0
    return ok(
        {
            "total_users": int(total_users),
            "active_users": int(active_users),
            "active_platform_invitations": int(invites),
            "ledgers": int(ledgers),
            "transactions": int(txs),
            "ai_parse_7d": int(parses),
            "server_time": iso_z(utcnow()),
        }
    )
