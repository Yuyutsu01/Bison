"""Exchange wall clock: NSE runs on Asia/Kolkata time regardless of the host's timezone."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)


def ist_now() -> datetime:
    """Current naive IST wall-clock time."""
    return datetime.now(IST).replace(tzinfo=None)


def seconds_until(hhmm: str, now: Optional[datetime] = None) -> float:
    """Seconds from `now` (naive IST) until the next `hhmm` IST; a full day if it is now."""
    now = now or ist_now()
    hour, minute = (int(p) for p in hhmm.split(":"))
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()
