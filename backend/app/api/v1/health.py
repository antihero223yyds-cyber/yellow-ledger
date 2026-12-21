"""健康检查与运行时配置查询。"""
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user
from app.core.resp import ok
from app.core.timeutil import iso_z, utcnow
from app.db.session import get_db
from app.models import User
from app.services import llm_provider, settings_service

router = APIRouter()


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return ok({"status": "ok", "time": iso_z(utcnow()), "service": "yellow-ledger-api"})


@router.get("/meta")
def meta(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """登录后获取站点名称与支持的币种等前端元信息。"""
    return ok(
        {
            "site_name": settings_service.get_setting(db, "site_name", "小黄账"),
            "supported_currencies": list(settings.supported_currencies),
            "ai_enabled": bool(settings_service.get_setting(db, "ai_enabled", True)),
            "llm_configured": llm_provider.is_configured(db),
            "llm_model": (llm_provider.get_llm_config(db) or {}).get("model"),
            "draft_ttl_minutes": settings.DRAFT_TTL_MINUTES,
        }
    )
