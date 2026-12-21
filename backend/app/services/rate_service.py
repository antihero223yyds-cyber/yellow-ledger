"""汇率快照：只做直接汇率或反向汇率换算，不做跨币种三角推算，缺失时绝不假设为 1。"""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.timeutil import iso_z, utcnow
from app.models import ExchangeRate
from app.services.money import Q10, Q6, to_decimal


def get_rate_snapshot(db: Session, base: str, quote: str, at=None) -> dict | None:
    """返回 1 单位 base 折合多少 quote 的汇率快照；缺失返回 None。"""
    if base == quote:
        return {"base": base, "quote": quote, "rate": Decimal("1"), "source": "same_currency",
                "effective_at": None, "path": "same"}
    at = at or utcnow()
    direct = db.scalar(
        select(ExchangeRate)
        .where(
            ExchangeRate.base_currency == base,
            ExchangeRate.quote_currency == quote,
            ExchangeRate.effective_at <= at,
        )
        .order_by(ExchangeRate.effective_at.desc(), ExchangeRate.id.desc())
        .limit(1)
    )
    if direct is not None and to_decimal(direct.rate) > 0:
        return {
            "base": base,
            "quote": quote,
            "rate": to_decimal(direct.rate),
            "source": direct.source,
            "effective_at": iso_z(direct.effective_at),
            "path": "direct",
        }
    inverse = db.scalar(
        select(ExchangeRate)
        .where(
            ExchangeRate.base_currency == quote,
            ExchangeRate.quote_currency == base,
            ExchangeRate.effective_at <= at,
        )
        .order_by(ExchangeRate.effective_at.desc(), ExchangeRate.id.desc())
        .limit(1)
    )
    if inverse is not None and to_decimal(inverse.rate) > 0:
        rate = (Decimal(1) / to_decimal(inverse.rate)).quantize(Q10)
        return {
            "base": base,
            "quote": quote,
            "rate": rate,
            "source": inverse.source,
            "effective_at": iso_z(inverse.effective_at),
            "path": "inverse",
        }
    return None


def snapshot_public(snap: dict) -> dict:
    from app.services.money import fmt_rate

    return {
        "base": snap["base"],
        "quote": snap["quote"],
        "rate": fmt_rate(snap["rate"]),
        "source": snap["source"],
        "effective_at": snap["effective_at"],
        "path": snap["path"],
    }


def convert_amount(amount: Decimal, snap: dict) -> Decimal:
    if snap["path"] == "same":
        return to_decimal(amount).quantize(Q6)
    return (to_decimal(amount) * snap["rate"]).quantize(Q6)
