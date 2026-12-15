"""Canonical reference instruments (indices + fixture equities) seeded at startup."""

from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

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


OUTDATED_SCHEMA_MESSAGE = (
    "The 'instruments' table has the pre-market-data shape (missing columns: {missing}). "
    "Startup create_all does not alter existing tables. See README section "
    "'Upgrading an existing database': delete apps/api/bison.db for SQLite dev, or run "
    "`alembic stamp 006_backtest_orchestration && alembic upgrade head` on Postgres."
)


async def missing_instrument_columns(conn: AsyncConnection) -> list[str]:
    """Columns of the current InstrumentModel absent from the database's instruments table."""
    def _inspect(sync_conn) -> list[str]:
        insp = inspect(sync_conn)
        if not insp.has_table("instruments"):
            return []
        present = {c["name"] for c in insp.get_columns("instruments")}
        return [c.name for c in InstrumentModel.__table__.columns if c.name not in present]

    return await conn.run_sync(_inspect)
