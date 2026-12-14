"""
Deterministic synthetic market data generator for Bison fixtures.

Produces NSE-session-aligned 5-minute OHLCV bars (09:15 -> 15:25, 75 bars/day)
for every instrument exposed by the API. A fixed seed per symbol guarantees that
re-running this script yields byte-identical CSVs, which keeps backtest run
identities and reproducibility tests stable.

Usage:
    python data/generate_fixtures.py
"""

import os
import zlib
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
TRADING_DAYS = 20
BARS_PER_DAY = 75  # 09:15 .. 15:25 inclusive, 5-minute bars
START_DATE = date(2026, 8, 3)  # Monday

# symbol -> (file name, starting price, tick size, base volume, daily volatility)
INSTRUMENTS = {
    "NIFTY": ("nifty_5m.csv", 22000.0, 0.05, 150_000, 0.009),
    "BANKNIFTY": ("banknifty_5m.csv", 48000.0, 0.05, 250_000, 0.012),
    "FINNIFTY": ("finnifty_5m.csv", 21500.0, 0.05, 90_000, 0.010),
    "RELIANCE": ("reliance_5m.csv", 2900.0, 0.05, 60_000, 0.014),
    "TCS": ("tcs_5m.csv", 3950.0, 0.05, 35_000, 0.012),
    "INFY": ("infy_5m.csv", 1650.0, 0.05, 80_000, 0.013),
    "HDFCBANK": ("hdfcbank_5m.csv", 1620.0, 0.05, 110_000, 0.011),
    "ICICIBANK": ("icicibank_5m.csv", 1180.0, 0.05, 120_000, 0.012),
    # Generic equity fixture kept for backwards compatibility.
    "EQUITY": ("equity_5m.csv", 2500.0, 0.05, 50_000, 0.013),
}


def trading_days(start: date, count: int):
    d = start
    out = []
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def round_tick(x: float, tick: float) -> float:
    return round(round(x / tick) * tick, 2)


def generate(symbol: str, base: float, tick: float, base_vol: int, daily_vol: float) -> pd.DataFrame:
    rng = np.random.RandomState(zlib.crc32(symbol.encode()) & 0xFFFFFFFF)
    bar_sigma = daily_vol / np.sqrt(BARS_PER_DAY)

    rows = []
    price = base
    # Regime-switching drift so trend-following and mean-reversion rules both fire.
    regime_drift = 0.0
    for day in trading_days(START_DATE, TRADING_DAYS):
        if rng.rand() < 0.45:
            regime_drift = rng.choice([-1.0, 1.0]) * rng.uniform(0.03, 0.12) * bar_sigma
        # Overnight gap
        price *= 1.0 + rng.normal(0.0, daily_vol * 0.25)
        session_start = datetime(day.year, day.month, day.day, 9, 15)
        for b in range(BARS_PER_DAY):
            ts = session_start + timedelta(minutes=5 * b)
            # U-shaped intraday volatility profile (busy open/close, quiet lunch)
            u = 1.0 + 0.8 * ((b - BARS_PER_DAY / 2) / (BARS_PER_DAY / 2)) ** 2
            ret = regime_drift + rng.normal(0.0, bar_sigma * u)
            o = price
            c = o * (1.0 + ret)
            wick = abs(rng.normal(0.0, bar_sigma * u * 0.6))
            h = max(o, c) * (1.0 + wick)
            l = min(o, c) * (1.0 - abs(rng.normal(0.0, bar_sigma * u * 0.6)))
            o, h, l, c = (round_tick(v, tick) for v in (o, h, l, c))
            h = max(h, o, c)
            l = min(l, o, c)
            vol = int(base_vol * u * rng.uniform(0.6, 1.4))
            rows.append((ts.strftime("%Y-%m-%d %H:%M:%S"), o, h, l, c, vol))
            price = c

    return pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    for symbol, (fname, base, tick, vol, dvol) in INSTRUMENTS.items():
        df = generate(symbol, base, tick, vol, dvol)
        path = os.path.join(OUT_DIR, fname)
        df.to_csv(path, index=False, lineterminator="\n")
        print(f"{symbol:<10} -> {fname:<20} {len(df)} bars  close range {df.close.min():.2f} - {df.close.max():.2f}")


if __name__ == "__main__":
    main()
