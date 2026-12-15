"""Async read path: resolve a symbol, load a range, adjust, check quality, hash."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Optional

import pandas as pd
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.market_data.adjustment import IST_OFFSET, adjust_prices
from app.domains.market_data.calendar import count_missing, format_years
from app.domains.market_data.config import market_data_mode, max_missing_pct
from app.domains.market_data.hashing import content_hash
from app.domains.market_data.loader import (
    DATASET_FILES, DataQualityReport, DatasetNotFoundError, MarketDataLoader,
)
from app.domains.market_data.repository import MarketDataRepository
from app.domains.market_data.types import DataQualityError, InstrumentNotFoundError

_TS_FORMAT = "%Y-%m-%d %H:%M:%S"
_FIXTURE_ALIASES = {
    "NIFTY 50": "NIFTY", "NIFTY50": "NIFTY", "NIFTY BANK": "BANKNIFTY",
    "NIFTY FIN SERVICE": "FINNIFTY",
}
_EXCHANGE = "NSE"


@dataclass
class LoadedSeries:
    df: pd.DataFrame
    report: DataQualityReport
    instrument_symbol: str
    instrument_id: Optional[str]
    timeframe: str
    source: str
    is_adjusted: bool
    adjustment_applied: bool
    range_start: datetime
    range_end: datetime
    available_start: datetime
    available_end: datetime
    content_hash: str


def _filter_range(df: pd.DataFrame, start: Optional[datetime], end: Optional[datetime]) -> pd.DataFrame:
    ts = pd.to_datetime(df["timestamp"])
    mask = pd.Series(True, index=df.index)
    if start is not None:
        mask &= ts >= pd.Timestamp(start)
    if end is not None:
        mask &= ts <= pd.Timestamp(end)
    return df[mask].reset_index(drop=True)


def _no_data(symbol: str, timeframe: str, first, last) -> DatasetNotFoundError:
    return DatasetNotFoundError(
        f"No {timeframe} data for {symbol} in the requested range; available {first} → {last}."
    )


async def load_series(
    session: AsyncSession, symbol: str, timeframe: str,
    start: Optional[datetime] = None, end: Optional[datetime] = None, adjust: bool = True,
) -> LoadedSeries:
    holidays_fn = None
    actions: list[tuple] = []
    if market_data_mode() == "db":
        repo = MarketDataRepository(session)
        inst = await repo.resolve(symbol)
        series = await repo.series(inst.id, timeframe)
        if series is None:
            raise DatasetNotFoundError(f"No {timeframe} data for {inst.symbol}; run ingest.")
        available_start, available_end = series.first_ts, series.last_ts
        df = await repo.read_candles(inst.id, timeframe, start, end, include_ingested_at=True)
        if df.empty:
            raise _no_data(inst.symbol, timeframe, available_start, available_end)
        symbol_out, instrument_id = inst.symbol, inst.id
        source, is_adjusted = series.source, series.is_adjusted
        adjustment_applied = False
        if adjust and inst.segment == "EQ":
            actions = [(a.ex_date, a.price_factor) for a in await repo.corporate_actions(inst.id)]
            if actions:
                # Pre-adjusted providers (Yahoo) adjust at fetch time, so a stored bar
                # still needs an action only if it was fetched before that ex-date.
                fetched = (df["ingested_at"] + IST_OFFSET) if is_adjusted else None
                df, changed = adjust_prices(df, actions, fetched)
                adjustment_applied = changed > 0
        df = df.drop(columns=["ingested_at"])

        async def holidays_fn(lo, hi):
            return await repo.holidays(_EXCHANGE, lo, hi)

        async def calendar_years_fn():
            return await repo.holiday_years(_EXCHANGE)
    else:
        key = " ".join((symbol or "").upper().split())
        key = _FIXTURE_ALIASES.get(key, key)
        if key not in DATASET_FILES:
            raise InstrumentNotFoundError(f"Unknown instrument symbol '{symbol}'.")
        full, _ = MarketDataLoader.load_for_instrument(key, timeframe)
        ts_all = pd.to_datetime(full["timestamp"])
        available_start, available_end = ts_all.min().to_pydatetime(), ts_all.max().to_pydatetime()
        df = _filter_range(full, start, end)
        if df.empty:
            raise _no_data(key, timeframe, available_start, available_end)
        symbol_out, instrument_id = key, None
        source, is_adjusted, adjustment_applied = "fixture", True, False

        async def holidays_fn(lo, hi):
            return set()

        async def calendar_years_fn():
            return None  # fixtures: weekday calendar, every year counted

    df, report = MarketDataLoader.process_and_validate(df, symbol_out)
    if df.empty:
        raise _no_data(symbol_out, timeframe, available_start, available_end)
    df["timestamp"] = pd.to_datetime(df["timestamp"]).dt.strftime(_TS_FORMAT)

    days = pd.to_datetime(df["timestamp"]).dt.date
    holidays = await holidays_fn(days.min(), days.max())
    calendar_years = await calendar_years_fn()
    expected, missing = count_missing(df, timeframe, holidays, calendar_years)
    if calendar_years is not None:
        uncovered = sorted(set(days.map(lambda d: d.year)) - calendar_years)
        if uncovered:
            report.issues.append(
                f"holiday calendar unavailable for {format_years(uncovered)}; "
                "missing bars not counted for those years"
            )
    pct = (missing / expected * 100.0) if expected else 0.0
    report.expected_bars, report.missing_candles, report.missing_pct = expected, missing, pct
    if missing:
        report.status = "WARNING"
        report.issues.append(f"{missing} of {expected} expected bars missing ({pct:.1f}%).")
    if pct > max_missing_pct():
        raise DataQualityError(
            f"{symbol_out} {timeframe}: {missing} of {expected} expected bars missing "
            f"({pct:.1f}% > {max_missing_pct():g}% allowed)."
        )

    return LoadedSeries(
        df=df, report=report, instrument_symbol=symbol_out, instrument_id=instrument_id,
        timeframe=timeframe, source=source, is_adjusted=is_adjusted,
        adjustment_applied=adjustment_applied,
        range_start=pd.Timestamp(df["timestamp"].iloc[0]).to_pydatetime(),
        range_end=pd.Timestamp(df["timestamp"].iloc[-1]).to_pydatetime(),
        available_start=available_start, available_end=available_end,
        content_hash=content_hash(df),
    )
