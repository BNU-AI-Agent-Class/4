"""Time helpers for Qiming Agent Core."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone


CHINA_TZ = timezone(timedelta(hours=8))


def china_now() -> datetime:
    return datetime.now(CHINA_TZ)


def iso_now() -> str:
    return china_now().isoformat()


def parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=CHINA_TZ)
    return parsed


def local_time_bucket(moment: datetime | None = None) -> str:
    hour = (moment or china_now()).astimezone(CHINA_TZ).hour
    if 6 <= hour < 12:
        return "morning"
    if 12 <= hour < 18:
        return "afternoon"
    if 18 <= hour < 23:
        return "evening"
    return "late_night"


def humanize_minutes(minutes: int | float | None) -> str:
    if minutes is None:
        return "第一次聊天"
    total = max(0, int(minutes))
    if total <= 0:
        return "0分钟"
    if total < 60:
        return f"{total}分钟"
    if total < 1440:
        hours, remain = divmod(total, 60)
        return f"{hours}小时" if remain == 0 else f"{hours}小时{remain}分钟"
    days, remain_minutes = divmod(total, 1440)
    hours, remain = divmod(remain_minutes, 60)
    if hours == 0 and remain == 0:
        return f"{days}天"
    if remain == 0:
        return f"{days}天{hours}小时"
    return f"{days}天{hours}小时{remain}分钟"
