"""金额工具：统一使用 Decimal，拒绝浮点误差。"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.core.config import settings

Q6 = Decimal("0.000001")
Q2 = Decimal("0.01")
Q10 = Decimal("0.0000000001")
MAX_AMOUNT = Decimal("999999999999.99")
HUNDRED = Decimal("100")


def to_decimal(value) -> Decimal:
    if isinstance(value, Decimal):
        d = value
    else:
        try:
            d = Decimal(str(value).strip())
        except (InvalidOperation, ValueError, AttributeError):
            raise ValueError("金额格式不正确")
    if not d.is_finite():
        raise ValueError("金额格式不正确")
    return d


def parse_amount(value, field: str = "金额", *, allow_zero: bool = False) -> Decimal:
    try:
        d = to_decimal(value)
    except ValueError as exc:
        raise ValueError(f"{field}格式不正确") from exc
    if d < 0 or (d == 0 and not allow_zero):
        raise ValueError(f"{field}必须大于 0")
    if d > MAX_AMOUNT:
        raise ValueError(f"{field}超出允许范围")
    if -d.as_tuple().exponent > 6:
        raise ValueError(f"{field}最多保留 6 位小数")
    return d.quantize(Q6)


def quantize_money(d: Decimal) -> Decimal:
    return Decimal(d).quantize(Q2, rounding=ROUND_HALF_UP)


def fmt_money(d: Decimal | int | float | None) -> str:
    if d is None:
        return "0.00"
    return str(quantize_money(to_decimal(d)).quantize(Q2))


def fmt_rate(d: Decimal) -> str:
    return format(Decimal(d).quantize(Q10, rounding=ROUND_HALF_UP), "f")


def to_float(d: Decimal, places: int = 2) -> float:
    q = Decimal(1).scaleb(-places)
    return float(Decimal(d).quantize(q, rounding=ROUND_HALF_UP))


def compute_percent(part: Decimal, whole: Decimal) -> float:
    if whole == 0:
        return 0.0
    return float((Decimal(part) / Decimal(whole) * HUNDRED).quantize(Q2, rounding=ROUND_HALF_UP))


def norm_currency(value: str) -> str:
    c = (value or "").strip().upper()
    if c not in settings.supported_currencies:
        raise ValueError(f"不支持的币种：{value}，支持：{', '.join(settings.supported_currencies)}")
    return c
