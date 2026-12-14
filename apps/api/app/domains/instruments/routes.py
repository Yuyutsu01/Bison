"""
Instruments REST API Routes.

Provides Indian market instrument metadata (NSE/BSE indices and equities).
"""

from typing import List, Optional
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.domains.market_data.loader import (
    MarketDataLoader, DatasetNotFoundError, TIMEFRAME_RULES
)

router = APIRouter(prefix="/instruments", tags=["Instruments"])


class InstrumentDTO(BaseModel):
    symbol: str
    name: str
    exchange: str = "NSE"
    lot_size: int = 1
    tick_size: float = 0.05
    timeframes: List[str] = list(TIMEFRAME_RULES.keys())


INDIAN_INSTRUMENTS = [
    InstrumentDTO(symbol="NIFTY", name="NIFTY 50 Index", exchange="NSE", lot_size=50),
    InstrumentDTO(symbol="BANKNIFTY", name="NIFTY Bank Index", exchange="NSE", lot_size=15),
    InstrumentDTO(symbol="FINNIFTY", name="NIFTY Financial Services", exchange="NSE", lot_size=40),
    InstrumentDTO(symbol="RELIANCE", name="Reliance Industries Ltd", exchange="NSE", lot_size=250),
    InstrumentDTO(symbol="TCS", name="Tata Consultancy Services", exchange="NSE", lot_size=175),
    InstrumentDTO(symbol="INFY", name="Infosys Limited", exchange="NSE", lot_size=400),
    InstrumentDTO(symbol="HDFCBANK", name="HDFC Bank Limited", exchange="NSE", lot_size=550),
    InstrumentDTO(symbol="ICICIBANK", name="ICICI Bank Limited", exchange="NSE", lot_size=700)
]


@router.get("", response_model=List[InstrumentDTO])
async def list_instruments():
    return INDIAN_INSTRUMENTS



class CandleDTO(BaseModel):
    timestamp: str
    open: float
    high: float
    low: float
    close: float
    volume: Optional[float] = None


@router.get("/{symbol}/candles", response_model=List[CandleDTO])
async def get_candles(
    symbol: str,
    timeframe: str = Query("5m"),
    limit: int = Query(5000, ge=1, le=20000),
):
    """Returns the OHLCV series backing backtests for a symbol (used for price charts)."""
    known = {i.symbol for i in INDIAN_INSTRUMENTS}
    if symbol.upper() not in known:
        raise HTTPException(status_code=404, detail=f"Unknown instrument '{symbol}'.")
    try:
        df, _ = MarketDataLoader.load_for_instrument(symbol.upper(), timeframe)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    df = df.tail(limit)
    cols = [c for c in ("timestamp", "open", "high", "low", "close", "volume") if c in df.columns]
    return [CandleDTO(**{k: (str(v) if k == "timestamp" else float(v)) for k, v in row.items()})
            for row in df[cols].to_dict(orient="records")]
