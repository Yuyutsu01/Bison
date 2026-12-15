"""Expected-bars maths against the NSE trading calendar."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

BARS_PER_SESSION = {"1m": 375, "5m": 75, "15m": 25, "1h": 7, "1d": 1}


def trading_days(start: date, end: date, holidays: set[date]) -> list[date]:
    days = []
    d = start
    while d <= end:
        if d.weekday() < 5 and d not in holidays:
            days.append(d)
        d += timedelta(days=1)
    return days


def expected_bars(timeframe: str, start: date, end: date, holidays: set[date]) -> int:
    return len(trading_days(start, end, holidays)) * BARS_PER_SESSION[timeframe]


def count_missing(df: pd.DataFrame, timeframe: str, holidays: set[date]) -> tuple[int, int]:
    """(expected, missing) over the frame's first-to-last date.

    Only bars on regular trading days count, so weekend special sessions never
    offset genuinely missing bars.
    """
    if df.empty:
        return 0, 0
    days = pd.to_datetime(df["timestamp"]).dt.date
    expected = expected_bars(timeframe, days.min(), days.max(), holidays)
    regular = set(trading_days(days.min(), days.max(), holidays))
    actual = int(days.isin(regular).sum())
    return expected, max(0, expected - actual)
