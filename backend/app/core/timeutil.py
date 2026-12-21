"""时间与周期工具：数据库统一存 UTC（naive DateTime），业务日期按账本时区换算。"""
from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso_z(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def get_tz(tz_name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name or "Asia/Shanghai")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("Asia/Shanghai")


def local_today(tz_name: str | None) -> date:
    return datetime.now(get_tz(tz_name)).date()


def local_date_of(dt_utc: datetime, tz_name: str | None) -> date:
    aware = dt_utc.replace(tzinfo=timezone.utc).astimezone(get_tz(tz_name))
    return aware.date()


def local_to_utc_naive(d: date, tz_name: str | None, at: time = time(0, 0)) -> datetime:
    local_dt = datetime.combine(d, at, tzinfo=get_tz(tz_name))
    return local_dt.astimezone(timezone.utc).replace(tzinfo=None)


def day_start_utc(d: date, tz_name: str | None) -> datetime:
    return local_to_utc_naive(d, tz_name, time(0, 0))


def range_bounds_utc(start_date: date, end_date: date, tz_name: str | None) -> tuple[datetime, datetime]:
    """返回 [start 00:00, end+1day 00:00) 的 UTC naive 边界。"""
    return day_start_utc(start_date, tz_name), day_start_utc(end_date + timedelta(days=1), tz_name)


def parse_transaction_time(value: str | datetime, tz_name: str | None) -> datetime:
    """接受日期、naive 日期时间（按账本时区理解）或带时区的 ISO 时间，返回 UTC naive。"""
    if isinstance(value, datetime):
        dt = value
    else:
        s = value.strip()
        if len(s) == 10:
            try:
                d = date.fromisoformat(s)
            except ValueError:
                raise ValueError("交易时间格式不正确")
            # 仅日期的记账统一落在账本时区当天中午，避免跨日边界漂移
            return local_to_utc_naive(d, tz_name, time(12, 0))
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("交易时间格式不正确")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=get_tz(tz_name))
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def period_bounds(period_type: str, anchor: date, week_start_day: int = 1) -> tuple[date, date]:
    """按日/周/月返回 anchor 所在周期的首尾日期。"""
    if period_type == "day":
        return anchor, anchor
    if period_type == "week":
        # week_start_day: 1=周一（默认），0=周日；Python weekday 周一=0 … 周日=6
        ws_py = 0 if week_start_day == 1 else 6
        diff = (anchor.weekday() - ws_py) % 7
        start = anchor - timedelta(days=diff)
        return start, start + timedelta(days=6)
    if period_type == "month":
        start = anchor.replace(day=1)
        return start, anchor.replace(day=monthrange(anchor.year, anchor.month)[1])
    if period_type == "year":
        return date(anchor.year, 1, 1), date(anchor.year, 12, 31)
    raise ValueError("unsupported period type")


def add_months(d: date, months: int) -> date:
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    day = min(d.day, monthrange(y, m)[1])
    return date(y, m, day)


def iter_days(start: date, end: date):
    cur = start
    while cur <= end:
        yield cur
        cur += timedelta(days=1)


def iter_months(start: date, end: date):
    cur = start.replace(day=1)
    while cur <= end:
        last = cur.replace(day=monthrange(cur.year, cur.month)[1])
        yield cur, min(last, end)
        cur = add_months(cur, 1)


def current_week_bounds(today: date, week_start_day: int) -> tuple[date, date]:
    return period_bounds("week", today, week_start_day)
