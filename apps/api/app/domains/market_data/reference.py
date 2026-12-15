"""Canonical reference instruments (indices + fixture equities) seeded at startup."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.market_data.repository import MarketDataRepository
from app.domains.market_data.types import InstrumentRecord
from app.db.models import InstrumentModel

# Lot sizes: NewBrdLotQty of the nearest futures in the NSE F&O UDiFF bhavcopy of 2026-12-14.
# `ingest instruments` overwrites these with fresh values.
REFERENCE_INSTRUMENTS: list[InstrumentRecord] = [
    InstrumentRecord(
        "NIFTY", "NSE", "INDEX", "NIFTY 50 Index", lot_size=65,
        provider_tokens={"yahoo": "^NSEI"}, aliases=("NIFTY50", "NIFTY 50", "^NSEI"),
    ),
    InstrumentRecord(
        "BANKNIFTY", "NSE", "INDEX", "NIFTY Bank Index", lot_size=30,
        provider_tokens={"yahoo": "^NSEBANK"}, aliases=("NIFTY BANK", "^NSEBANK"),
    ),
    InstrumentRecord(
        "FINNIFTY", "NSE", "INDEX", "NIFTY Financial Services", lot_size=60,
        provider_tokens={"yahoo": "NIFTY_FIN_SERVICE.NS"}, aliases=("NIFTY FIN SERVICE",),
    ),
] + [
    InstrumentRecord(sym, "NSE", "EQ", name, lot_size=lot, provider_tokens={"yahoo": f"{sym}.NS"})
    for sym, name, lot in [
        ("RELIANCE", "Reliance Industries Ltd", 500),
        ("TCS", "Tata Consultancy Services", 225),
        ("INFY", "Infosys Limited", 400),
        ("HDFCBANK", "HDFC Bank Limited", 650),
        ("ICICIBANK", "ICICI Bank Limited", 700),
    ]
]


async def seed_reference_instruments(session: AsyncSession) -> int:
    """Insert reference instruments whose symbol is missing; never overwrite existing rows."""
    existing = set(
        (await session.execute(
            select(InstrumentModel.symbol).where(InstrumentModel.exchange == "NSE")
        )).scalars().all()
    )
    missing = [r for r in REFERENCE_INSTRUMENTS if r.symbol not in existing]
    if missing:
        await MarketDataRepository(session).upsert_instruments(missing)
    return len(missing)
