from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable, Optional
from zoneinfo import ZoneInfo

from models import Candle


UTC = timezone.utc
NY_TZ = ZoneInfo("America/New_York")
MSK_TZ = ZoneInfo("Europe/Moscow")

INTERVAL_MINUTES = {
    "5": 5,
    "60": 60,
    "240": 240,
}


def now_utc() -> datetime:
    return datetime.now(tz=UTC)


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def ny_session_date(at_utc: datetime) -> str:
    return ensure_utc(at_utc).astimezone(NY_TZ).date().isoformat()


def ny_session_bounds_utc(session_date_ny: str) -> tuple[datetime, datetime]:
    local_day = date.fromisoformat(session_date_ny)
    start_ny = datetime.combine(local_day, time(0, 0), tzinfo=NY_TZ)
    end_ny = start_ny + timedelta(hours=4)
    return start_ny.astimezone(UTC), end_ny.astimezone(UTC)


def interval_delta(interval: str) -> timedelta:
    minutes = INTERVAL_MINUTES.get(interval)
    if minutes is None:
        raise ValueError(f"Unsupported interval: {interval}")
    return timedelta(minutes=minutes)


def latest_closed_interval_close_time(at_utc: datetime, interval: str) -> datetime:
    current = ensure_utc(at_utc)
    seconds = int(interval_delta(interval).total_seconds())
    floored = int(current.timestamp()) // seconds * seconds
    return datetime.fromtimestamp(floored, tz=UTC)


def is_closed(candle: Candle, at_utc: Optional[datetime] = None) -> bool:
    current = ensure_utc(at_utc or now_utc())
    return candle.close_time <= current


def is_inside_range(close: float, range_low: float, range_high: float) -> bool:
    return range_low <= close <= range_high


def aggregate_range_from_5m(symbol: str, candles: Iterable[Candle]) -> tuple[float, float, float]:
    items = list(candles)
    if not items:
        raise ValueError(f"No candles to aggregate NY 4H range for {symbol}")
    high = max(c.high for c in items)
    low = min(c.low for c in items)
    return high, low, (high + low) / 2


def format_price(value: float) -> str:
    if value >= 100:
        return f"{value:.2f}"
    if value >= 1:
        return f"{value:.4f}"
    return f"{value:.6f}"


def format_msk_time(value: datetime) -> str:
    return ensure_utc(value).astimezone(MSK_TZ).strftime("%H:%M")


def to_iso(value: Optional[datetime]) -> Optional[str]:
    if value is None:
        return None
    return ensure_utc(value).isoformat()


def from_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    return ensure_utc(datetime.fromisoformat(value))
