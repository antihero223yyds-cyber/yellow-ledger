"""Pydantic 请求模型。金额、币种等核心校验在服务层再次执行。"""
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.config import settings
from app.services.money import norm_currency, parse_amount

UsernameStr = Field(min_length=3, max_length=30)
RoleLiteral = Literal["admin", "member", "viewer"]


def _check_currency(v: str) -> str:
    return norm_currency(v)


class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=30)
    email: EmailStr
    password: str = Field(min_length=8, max_length=64)
    invite_code: str | None = Field(default=None, max_length=32)

    @field_validator("username")
    @classmethod
    def username_ok(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("用户名不能为空")
        for ch in v:
            if not (ch.isalnum() or ch == "_" or "\u4e00" <= ch <= "\u9fff"):
                raise ValueError("用户名只能包含中文、字母、数字和下划线")
        return v

    @field_validator("password")
    @classmethod
    def password_ok(cls, v: str) -> str:
        if len(v) < 8 or len(v) > 64:
            raise ValueError("密码长度需为 8-64 位")
        if v.strip() != v:
            raise ValueError("密码不能以空白字符开头或结尾")
        return v


class LoginIn(BaseModel):
    account: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=64)


class RefreshIn(BaseModel):
    refresh_token: str


class LogoutIn(BaseModel):
    refresh_token: str | None = None


class ProfileUpdateIn(BaseModel):
    username: str | None = Field(default=None, min_length=3, max_length=30)
    email: EmailStr | None = None
    avatar_url: str | None = Field(default=None, max_length=500)


class PasswordChangeIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=64)
    new_password: str = Field(min_length=8, max_length=64)


class UserSettingsIn(BaseModel):
    default_currency: str | None = None
    timezone: str | None = Field(default=None, max_length=64)
    week_start_day: int | None = Field(default=None, ge=0, le=1)

    @field_validator("default_currency")
    @classmethod
    def cur_ok(cls, v):
        return _check_currency(v) if v is not None else v


class LedgerCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    type: Literal["personal", "shared"] = "shared"
    base_currency: str | None = None
    timezone: str | None = Field(default=None, max_length=64)
    week_start_day: int | None = Field(default=None, ge=0, le=1)
    description: str | None = Field(default=None, max_length=255)

    @field_validator("base_currency")
    @classmethod
    def cur_ok(cls, v):
        return _check_currency(v) if v is not None else v


class LedgerUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    base_currency: str | None = None
    timezone: str | None = Field(default=None, max_length=64)
    week_start_day: int | None = Field(default=None, ge=0, le=1)
    description: str | None = Field(default=None, max_length=255)

    @field_validator("base_currency")
    @classmethod
    def cur_ok(cls, v):
        return _check_currency(v) if v is not None else v


class InviteCreateIn(BaseModel):
    role: RoleLiteral = "member"
    max_uses: int = Field(default=1, ge=1, le=50)
    expires_in_hours: int = Field(default=72, ge=1, le=720)


class InvitationAcceptIn(BaseModel):
    code: str = Field(min_length=4, max_length=32)


class MemberUpdateIn(BaseModel):
    role: Literal["admin", "member", "viewer"] | None = None
    can_edit_others: bool | None = None
    can_manage_members: bool | None = None


class TransferOwnerIn(BaseModel):
    user_id: int


class CategoryCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=20)
    type: Literal["expense", "income"]
    icon: str = Field(default="CollectionTag", max_length=40)
    color: str = Field(default="#F5C84C", max_length=16)
    sort_order: int = Field(default=50, ge=0, le=9999)


class CategoryUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=20)
    icon: str | None = Field(default=None, max_length=40)
    color: str | None = Field(default=None, max_length=16)
    sort_order: int | None = Field(default=None, ge=0, le=9999)
    is_active: bool | None = None


class TransactionCreateIn(BaseModel):
    type: Literal["expense", "income", "refund"]
    amount: Decimal
    currency: str | None = None
    category_id: int | None = None
    transaction_at: str | datetime
    note: str | None = Field(default=None, max_length=255)
    refund_of_id: int | None = None

    @field_validator("amount")
    @classmethod
    def amount_ok(cls, v):
        try:
            return parse_amount(v)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator("currency")
    @classmethod
    def cur_ok(cls, v):
        return _check_currency(v) if v is not None else v


class TransactionUpdateIn(BaseModel):
    type: Literal["expense", "income", "refund"] | None = None
    amount: Decimal | None = None
    currency: str | None = None
    category_id: int | None = None
    transaction_at: str | datetime | None = None
    note: str | None = Field(default=None, max_length=255)
    refund_of_id: int | None = None

    @field_validator("amount")
    @classmethod
    def amount_ok(cls, v):
        if v is None:
            return v
        try:
            return parse_amount(v)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator("currency")
    @classmethod
    def cur_ok(cls, v):
        return _check_currency(v) if v is not None else v


class TransactionBatchIn(BaseModel):
    items: list[TransactionCreateIn] = Field(min_length=1, max_length=100)


class DraftItemIn(BaseModel):
    action: Literal["create", "update"] = "create"
    target_transaction_id: int | None = None
    type: Literal["expense", "income", "refund"]
    amount: Decimal | None = None
    currency: str | None = None
    category_id: int | None = None
    transaction_at: str | datetime
    note: str | None = Field(default=None, max_length=255)
    refund_of_id: int | None = None

    @field_validator("amount")
    @classmethod
    def amount_ok(cls, v):
        if v is None:
            return v
        try:
            return parse_amount(v)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator("currency")
    @classmethod
    def cur_ok(cls, v):
        return _check_currency(v) if v is not None else v


class ParseIn(BaseModel):
    ledger_id: int
    text: str = Field(min_length=1, max_length=1000)


class DraftActionIn(BaseModel):
    draft_id: int


class DraftConfirmIn(BaseModel):
    draft_id: int
    items: list[DraftItemIn] = Field(min_length=1, max_length=50)


class BudgetCreateIn(BaseModel):
    ledger_id: int
    category_id: int | None = None
    currency: str | None = None
    period_type: Literal["day", "week", "month", "custom"]
    amount: Decimal
    start_date: date | None = None
    end_date: date | None = None
    warning_threshold: int = Field(default=80, ge=50, le=99)
    alert_enabled: bool = True

    @field_validator("amount")
    @classmethod
    def amount_ok(cls, v):
        try:
            return parse_amount(v)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator("currency")
    @classmethod
    def cur_ok(cls, v):
        return _check_currency(v) if v is not None else v


class BudgetUpdateIn(BaseModel):
    category_id: int | None = None
    currency: str | None = None
    period_type: Literal["day", "week", "month", "custom"] | None = None
    amount: Decimal | None = None
    start_date: date | None = None
    end_date: date | None = None
    warning_threshold: int | None = Field(default=None, ge=50, le=99)
    alert_enabled: bool | None = None

    @field_validator("amount")
    @classmethod
    def amount_ok(cls, v):
        if v is None:
            return v
        try:
            return parse_amount(v)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator("currency")
    @classmethod
    def cur_ok(cls, v):
        return _check_currency(v) if v is not None else v


class ExchangeRateIn(BaseModel):
    base_currency: str
    quote_currency: str
    rate: Decimal
    source: str = Field(default="manual", max_length=64)
    effective_at: datetime | None = None

    @field_validator("base_currency", "quote_currency")
    @classmethod
    def cur_ok(cls, v):
        return _check_currency(v)

    @field_validator("rate")
    @classmethod
    def rate_ok(cls, v):
        if v is None or v <= 0:
            raise ValueError("汇率必须大于 0")
        if v > Decimal("100000000"):
            raise ValueError("汇率超出允许范围")
        return v


class AdminInviteIn(BaseModel):
    max_uses: int = Field(default=1, ge=1, le=1000)
    expires_in_hours: int = Field(default=168, ge=1, le=24 * 365)
    note: str | None = Field(default=None, max_length=100)


class UserStatusIn(BaseModel):
    status: Literal["active", "disabled"]


class AssistantChatIn(BaseModel):
    ledger_id: int
    message: str = Field(min_length=1, max_length=500)
    conversation_id: int | None = None


class ReportIn(BaseModel):
    ledger_id: int
    period: Literal["week", "month"] = "month"
    reference_date: date | None = None


class SystemSettingsIn(BaseModel):
    site_name: str | None = Field(default=None, max_length=60)
    ai_enabled: bool | None = None
    ai_log_retention_days: int | None = Field(default=None, ge=1, le=3650)
    llm_base_url: str | None = Field(default=None, max_length=200)
    llm_model: str | None = Field(default=None, max_length=80)
    llm_api_key: str | None = Field(default=None, max_length=256)
    llm_clear_api_key: bool | None = None


class LlmTestIn(BaseModel):
    llm_base_url: str | None = Field(default=None, max_length=200)
    llm_model: str | None = Field(default=None, max_length=80)
    llm_api_key: str | None = Field(default=None, max_length=256)
