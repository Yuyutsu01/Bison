"""Domain types, provider protocols and errors for the market data layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Optional, Protocol, runtime_checkable

import pandas as pd

from app.domains.market_data.loader import DatasetNotFoundError  # re-exported

__all__ = [
    "InstrumentRecord", "CorporateAction", "Holiday",
    "InstrumentProvider", "CandleProvider", "CalendarProvider", "CorporateActionProvider",
    "InstrumentNotFoundError", "SeriesOwnershipError", "DataQualityError", "DatasetNotFoundError",
]


@dataclass(frozen=True)
class InstrumentRecord:
    symbol: str
    exchange: str
    segment: str
    name: str
    isin: Optional[str] = None
    underlying_symbol: Optional[str] = None
    expiry: Optional[date] = None
    strike: Optional[float] = None
    option_type: Optional[str] = None
    lot_size: int = 1
    tick_size: float = 0.05
    provider_tokens: dict = field(default_factory=dict)
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class CorporateAction:
    symbol: str
    ex_date: date
    action_type: str  # SPLIT | BONUS
    ratio_from: float
    ratio_to: float
    price_factor: float
    raw_purpose: str


@dataclass(frozen=True)
class Holiday:
    exchange: str
    date: date
    description: str


@runtime_checkable
class InstrumentProvider(Protocol):
    def fetch_instruments(self) -> list[InstrumentRecord]: ...


@runtime_checkable
class CandleProvider(Protocol):
    name: str
    supported_timeframes: set[str]
    is_adjusted: bool

    def max_history(self, timeframe: str) -> timedelta | None: ...

    def fetch_candles(
        self, instrument, timeframe: str, start: datetime, end: datetime
    ) -> pd.DataFrame:
        """Columns: timestamp (naive IST datetime64), open, high, low, close, volume, optional oi."""
        ...


@runtime_checkable
class CalendarProvider(Protocol):
    def fetch_holidays(self, year: int) -> list[Holiday]: ...


@runtime_checkable
class CorporateActionProvider(Protocol):
    def fetch_actions(self, start: date, end: date) -> list[CorporateAction]: ...


class InstrumentNotFoundError(LookupError):
    error_code = "INSTRUMENT_NOT_FOUND"


class SeriesOwnershipError(ValueError):
    error_code = "SERIES_SOURCE_CONFLICT"


class DataQualityError(ValueError):
    error_code = "DATA_QUALITY_FAILED"
