"""
Instruments REST API Routes.

Instrument search, stored-series coverage and ranged candles, backed by the market data layer.
"""

from datetime import date, datetime, time
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.domains.market_data.config import market_data_mode
from app.domains.market_data.loader import (
    DATASET_FILES, MarketDataLoader, TIMEFRAME_RULES,
)
from app.domains.market_data.repository import MarketDataRepository
from app.domains.market_data.service import load_series
from app.domains.market_data.types import (
    DataQualityError, DatasetNotFoundError, InstrumentNotFoundError,
)

router = APIRouter(prefix="/instruments", tags=["Instruments"])

_TS_FORMAT = "%Y-%m-%d %H:%M:%S"
_FIXTURE_TIMEFRAMES = list(TIMEFRAME_RULES.keys())


class InstrumentDTO(BaseModel):
    symbol: str
    name: str
    exchange: str = "NSE"
    lot_size: int = 1
    tick_size: float = 0.05
    timeframes: List[str] = _FIXTURE_TIMEFRAMES
    segment: str = "EQ"
    expiry: Optional[date] = None
    strike: Optional[float] = None
    option_type: Optional[str] = None


class CoverageDTO(BaseModel):
    timeframe: str
    source: str
    is_adjusted: bool
    first_ts: str
    last_ts: str
    row_count: int


class CandleDTO(BaseModel):
    timestamp: str
    open: float
    high: float
    low: float
    close: float
    volume: Optional[float] = None


@router.get("", response_model=List[InstrumentDTO])
async def list_instruments(
    q: Optional[str] = Query(None),
    segment: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    repo = MarketDataRepository(db)
    rows = await repo.search_instruments(q, segment, limit)
    db_mode = market_data_mode() == "db"
    out = []
    for r in rows:
        timeframes = (
            [c.timeframe for c in await repo.coverage(r.id)] if db_mode else _FIXTURE_TIMEFRAMES
        )
        out.append(InstrumentDTO(
            symbol=r.symbol, name=r.name, exchange=r.exchange, lot_size=r.lot_size or 1,
            tick_size=r.tick_size or 0.05, timeframes=timeframes, segment=r.segment,
            expiry=r.expiry, strike=r.strike, option_type=r.option_type,
        ))
    return out


def _fmt(ts) -> str:
    return ts.strftime(_TS_FORMAT) if hasattr(ts, "strftime") else str(ts)


@router.get("/{symbol}/coverage", response_model=List[CoverageDTO])
async def get_coverage(symbol: str, db: AsyncSession = Depends(get_db)):
    repo = MarketDataRepository(db)
    try:
        inst = await repo.resolve(symbol)
    except InstrumentNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    if market_data_mode() == "db":
        return [
            CoverageDTO(
                timeframe=c.timeframe, source=c.source, is_adjusted=c.is_adjusted,
                first_ts=_fmt(c.first_ts), last_ts=_fmt(c.last_ts), row_count=c.row_count,
            )
            for c in await repo.coverage(inst.id)
        ]
    if inst.symbol not in DATASET_FILES:
        return []
    out = []
    for tf in _FIXTURE_TIMEFRAMES:
        df, _ = MarketDataLoader.load_for_instrument(inst.symbol, tf)
        out.append(CoverageDTO(
            timeframe=tf, source="fixture", is_adjusted=True,
            first_ts=_fmt(df["timestamp"].iloc[0]), last_ts=_fmt(df["timestamp"].iloc[-1]),
            row_count=len(df),
        ))
    return out


@router.get("/{symbol}/candles", response_model=List[CandleDTO])
async def get_candles(
    symbol: str,
    timeframe: str = Query("5m"),
    start: Optional[date] = Query(None),
    end: Optional[date] = Query(None),
    limit: int = Query(5000, ge=1, le=20000),
    db: AsyncSession = Depends(get_db),
):
    """Returns the OHLCV series backing backtests for a symbol (used for price charts)."""
    try:
        loaded = await load_series(
            db, symbol, timeframe,
            datetime.combine(start, time.min) if start else None,
            datetime.combine(end, time(23, 59, 59)) if end else None,
        )
    except InstrumentNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except DataQualityError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    df = loaded.df.tail(limit)
    cols = [c for c in ("timestamp", "open", "high", "low", "close", "volume") if c in df.columns]
    return [CandleDTO(**{k: (str(v) if k == "timestamp" else float(v)) for k, v in row.items()})
            for row in df[cols].to_dict(orient="records")]
