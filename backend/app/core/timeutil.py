"""时间工具：全系统统一北京时间 ISO 8601（+08:00）。"""
from datetime import datetime, timedelta, timezone

TZ_CN = timezone(timedelta(hours=8))


def now_iso() -> str:
    return datetime.now(tz=TZ_CN).isoformat(timespec="milliseconds")


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)


def diff_ms(later: str | datetime, earlier: str | datetime) -> float:
    """两个时刻的毫秒差（later - earlier）。无时区的 datetime 视为 UTC。"""
    a = parse_iso(later) if isinstance(later, str) else later
    b = parse_iso(earlier) if isinstance(earlier, str) else earlier
    if a.tzinfo is None:
        a = a.replace(tzinfo=timezone.utc)
    if b.tzinfo is None:
        b = b.replace(tzinfo=timezone.utc)
    return (a - b).total_seconds() * 1000.0
