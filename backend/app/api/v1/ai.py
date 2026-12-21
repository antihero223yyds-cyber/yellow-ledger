"""AI 接口：解析草稿、确认/取消、财务助手、周报月报、会话记录。"""
from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import get_current_user
from app.core.errors import AppError, ErrCode, bad_request, forbidden
from app.core.rate_limit import enforce_rate
from app.core.resp import ok
from app.db.session import get_db
from app.models import Ledger, User
from app.schemas import (
    AssistantChatIn,
    DraftActionIn,
    DraftConfirmIn,
    ParseIn,
    ReportIn,
)
from app.services import ai_service, assistant_service, report_service
from app.services import permissions as perm
from app.services.serializers import conversation_out

router = APIRouter()


def _ai_guard(request: Request) -> None:
    enforce_rate(request, "ai", settings.AI_RATE_LIMIT_PER_MINUTE, 60)


def _ensure_ai_enabled(db: Session) -> None:
    if not ai_service.ai_enabled(db):
        raise AppError(403, ErrCode.FORBIDDEN, "AI 功能已被平台管理员暂时关闭")


@router.post("/ai/parse")
def parse(
    payload: ParseIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ai_guard(request)
    _ensure_ai_enabled(db)
    text = payload.text.strip()
    if not text:
        raise bad_request("请输入要记账的文字")
    ledger = perm.get_ledger(db, payload.ledger_id)
    member = perm.require_member(db, ledger, user)
    if not perm.can_add(member):
        raise forbidden("当前角色为只读成员，不能使用智能记账", ErrCode.ROLE_FORBIDDEN)
    data = ai_service.parse_to_draft(db, ledger, user, text)
    return ok(data, "解析完成，请确认后入账")


@router.post("/ai/parse/confirm")
def confirm(
    payload: DraftConfirmIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ai_guard(request)
    _ensure_ai_enabled(db)
    data = ai_service.confirm_draft(db, user, payload)
    return ok(data, f"已确认入账 {data['count']} 笔账单")


@router.post("/ai/parse/cancel")
def cancel(
    payload: DraftActionIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ai_service.cancel_draft(db, user, payload.draft_id)
    return ok(None, "草稿已取消")


@router.post("/ai/assistant/chat")
def assistant_chat(
    payload: AssistantChatIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ai_guard(request)
    _ensure_ai_enabled(db)
    data = assistant_service.chat(db, user, payload)
    return ok(data)


@router.get("/ai/conversations")
def conversations(
    ledger_id: int | None = None,
    conversation_type: str | None = Query(default=None, pattern="^(assistant|report)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ok(assistant_service.list_conversations(db, user, ledger_id, conversation_type))


@router.get("/ai/conversations/{conversation_id}")
def conversation_detail(
    conversation_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return ok(assistant_service.get_conversation(db, user, conversation_id))


@router.post("/ai/reports")
def generate_report(
    payload: ReportIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ai_guard(request)
    _ensure_ai_enabled(db)
    data = report_service.generate_report(db, user, payload)
    return ok(data, "报告已生成")
