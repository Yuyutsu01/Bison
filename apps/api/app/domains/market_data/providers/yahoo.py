"""Yahoo Finance candle provider (via yfinance). Yahoo OHLC is split-adjusted."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Callable, Optional

import pandas as pd

from app.domains.market_data.clock import IST, MARKET_CLOSE as _MARKET_CLOSE
from app.domains.market_data.clock import MARKET_OPEN as _MARKET_OPEN
from app.domains.market_data.clock import ist_now as _ist_now
from app.domains.market_data.types import InstrumentNotFoundError

COLUMNS = ["timestamp", "open", "high", "low", "close", "volume"]
_TF_MAP = {"5m": "5m", "15m": "15m", "1h": "60m", "1d": "1d"}
_MAX_HISTORY = {
    "5m": timedelta(days=59),
    "15m": timedelta(days=59),
    "1h": timedelta(days=729),
    "1d": None,
}
_CHUNK = {"5m": timedelta(days=59), "15m": timedelta(days=59), "1h": timedelta(days=365), "1d": None}

class YahooCandleProvider:
    name = "yahoo"
    is_adjusted = True
    supported_timeframes = {"5m", "15m", "1h", "1d"}

    def __init__(
        self,
        download: Optional[Callable] = None,
        now: Callable[[], datetime] = _ist_now,
    ):
        if download is None:
            import yfinance

            download = yfinance.download
        self._download = download
        self._now = now  # naive IST wall clock

    def max_history(self, timeframe: str) -> timedelta | None:
        return _MAX_HISTORY[timeframe]

    def fetch_candles(
        self, instrument, timeframe: str, start: datetime, end: datetime
    ) -> pd.DataFrame:
        if timeframe not in self.supported_timeframes:
            raise ValueError(f"Yahoo does not serve timeframe {timeframe!r}")
        token = (getattr(instrument, "provider_tokens", None) or {}).get("yahoo")
        if not token:
            raise InstrumentNotFoundError(
                f"{getattr(instrument, 'symbol', instrument)!r} has no Yahoo token"
            )

        window = _MAX_HISTORY[timeframe]
        if window is not None:
            start = max(start, self._now() - window)
        if start >= end:
            return pd.DataFrame(columns=COLUMNS)

        frames = []
        for c_start, c_end in self._chunks(timeframe, start, end):
            raw = self._download(
                token,
                start=c_start,
                end=c_end,
                interval=_TF_MAP[timeframe],
                auto_adjust=False,
                progress=False,
                multi_level_index=False,
            )
            if raw is not None and len(raw):
                frames.append(raw)
        if not frames:
            return pd.DataFrame(columns=COLUMNS)
        return self._normalise(pd.concat(frames), timeframe)

    @staticmethod
    def _chunks(timeframe: str, start: datetime, end: datetime):
        step = _CHUNK[timeframe]
        if step is None:
            yield start, end
            return
        cur = start
        while cur < end:
            nxt = min(cur + step, end)
            yield cur, nxt
            cur = nxt

    @staticmethod
    def _normalise(raw: pd.DataFrame, timeframe: str) -> pd.DataFrame:
        df = raw[["Open", "High", "Low", "Close", "Volume"]].copy()
        df.columns = ["open", "high", "low", "close", "volume"]
        idx = pd.DatetimeIndex(df.index)
        idx = idx.tz_localize(IST) if idx.tz is None else idx.tz_convert(IST)
        idx = idx.tz_localize(None)
        if timeframe == "1d":
            idx = idx.normalize()
        df.index = idx
        df.index.name = "timestamp"
        if timeframe != "1d":
            tod = df.index.time
            keep = [(_MARKET_OPEN <= t < _MARKET_CLOSE) for t in tod]
            df = df[keep]
        df = df.dropna(subset=["open", "high", "low", "close"])
        df["volume"] = df["volume"].fillna(0)
        df = df[~df.index.duplicated(keep="last")].sort_index()
        df = df.reset_index()
        df["timestamp"] = df["timestamp"].astype("datetime64[ns]")
        return df[COLUMNS].reset_index(drop=True)
