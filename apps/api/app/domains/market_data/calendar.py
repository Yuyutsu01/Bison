"""Expected-bars maths against the NSE trading calendar."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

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


def count_missing(
    df: pd.DataFrame, timeframe: str, holidays: set[date], years: Optional[set[int]] = None,
) -> tuple[int, int]:
    """(expected, missing) over the frame's first-to-last date.

    Only bars on regular trading days count, so weekend special sessions never
    offset genuinely missing bars. With `years`, only days in those years count
    (years without holiday data would report every holiday as missing).
    """
    if df.empty:
        return 0, 0
    days = pd.to_datetime(df["timestamp"]).dt.date
    regular = set(trading_days(days.min(), days.max(), holidays))
    if years is not None:
        regular = {d for d in regular if d.year in years}
    expected = len(regular) * BARS_PER_SESSION[timeframe]
    actual = int(days.isin(regular).sum())
    return expected, max(0, expected - actual)


def format_years(years: list[int]) -> str:
    """[2019, 2020, 2021, 2023] -> '2019\u20132021, 2023'."""
    runs: list[list[int]] = []
    for y in sorted(years):
        if runs and y == runs[-1][-1] + 1:
            runs[-1].append(y)
        else:
            runs.append([y])
    return ", ".join(f"{r[0]}\u2013{r[-1]}" if len(r) > 1 else str(r[0]) for r in runs)
