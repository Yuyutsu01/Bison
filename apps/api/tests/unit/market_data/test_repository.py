import os
from datetime import datetime

import pandas as pd
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.db.base import Base
import app.db.models  # noqa: F401

from app.domains.market_data.reference import REFERENCE_INSTRUMENTS, seed_reference_instruments
from app.domains.market_data.repository import MarketDataRepository
from app.domains.market_data.types import (
    InstrumentNotFoundError, InstrumentRecord, SeriesOwnershipError,
)


_PG_URL = os.getenv("TEST_DATABASE_URL")


@pytest_asyncio.fixture(params=[
    "sqlite",
    pytest.param("postgres", marks=pytest.mark.skipif(not _PG_URL, reason="TEST_DATABASE_URL not set")),
])
async def session(request):
    """Runs every repository test on SQLite and, when TEST_DATABASE_URL is set, on Postgres."""
    if request.param == "sqlite":
        engine = create_async_engine("sqlite+aiosqlite://")
    else:
        engine = create_async_engine(_PG_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        if request.param == "postgres":
            await conn.run_sync(Base.metadata.drop_all)  # clean slate (e.g. after migrations)
        await conn.run_sync(Base.metadata.create_all)
    try:
        async with async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)() as s:
            yield s
    finally:
        if request.param == "postgres":
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()


def frame(n=3, close0=100.0):
    ts = pd.date_range("2026-01-05 09:15:00", periods=n, freq="5min")
    return pd.DataFrame({
        "timestamp": ts, "open": close0, "high": close0 + 1, "low": close0 - 1,
        "close": [close0 + i for i in range(n)], "volume": 1000.0,
    })


async def nifty(session):
    await seed_reference_instruments(session)
    return await MarketDataRepository(session).resolve("NIFTY")


@pytest.mark.asyncio
async def test_resolve_is_case_and_alias_insensitive(session):
    base = await nifty(session)
    repo = MarketDataRepository(session)
    for s in ("nifty", "NIFTY 50", "^NSEI", " nifty50 "):
        assert (await repo.resolve(s)).id == base.id


@pytest.mark.asyncio
async def test_resolve_unknown_raises(session):
    await seed_reference_instruments(session)
    with pytest.raises(InstrumentNotFoundError):
        await MarketDataRepository(session).resolve("NIFTYY")


@pytest.mark.asyncio
async def test_upsert_candles_idempotent(session):
    inst = await nifty(session)
    repo = MarketDataRepository(session)
    assert await repo.upsert_candles(inst.id, "5m", frame(3), "yahoo", True) == 3
    assert await repo.upsert_candles(inst.id, "5m", frame(3), "yahoo", True) == 0
    assert len(await repo.read_candles(inst.id, "5m", None, None)) == 3
    assert (await repo.series(inst.id, "5m")).row_count == 3


@pytest.mark.asyncio
async def test_upsert_candles_updates_changed_bar(session):
    inst = await nifty(session)
    repo = MarketDataRepository(session)
    await repo.upsert_candles(inst.id, "5m", frame(3), "yahoo", True)
    changed = frame(3).iloc[[1]].copy()
    changed["close"] = 555.0
    assert await repo.upsert_candles(inst.id, "5m", changed, "yahoo", True) == 1
    out = await repo.read_candles(inst.id, "5m", None, None)
    assert out["close"].tolist() == [100.0, 555.0, 102.0]
    assert (await repo.series(inst.id, "5m")).row_count == 3


@pytest.mark.asyncio
async def test_series_source_conflict(session):
    inst = await nifty(session)
    repo = MarketDataRepository(session)
    await repo.upsert_candles(inst.id, "5m", frame(3), "yahoo", True)
    with pytest.raises(SeriesOwnershipError):
        await repo.upsert_candles(inst.id, "5m", frame(2, 200.0), "kite", False)
    assert (await repo.series(inst.id, "5m")).source == "yahoo"
    assert await repo.upsert_candles(inst.id, "5m", frame(2, 200.0), "kite", False, force=True) == 2
    s = await repo.series(inst.id, "5m")
    assert s.source == "kite" and s.row_count == 2 and s.is_adjusted is False
    assert len(await repo.read_candles(inst.id, "5m", None, None)) == 2


@pytest.mark.asyncio
async def test_read_candles_range_filter(session):
    inst = await nifty(session)
    repo = MarketDataRepository(session)
    await repo.upsert_candles(inst.id, "5m", frame(5), "yahoo", True)
    out = await repo.read_candles(
        inst.id, "5m", datetime(2026, 1, 5, 9, 20), datetime(2026, 1, 5, 9, 30)
    )
    assert len(out) == 3
    assert out["timestamp"].is_monotonic_increasing


@pytest.mark.asyncio
async def test_seed_does_not_overwrite(session):
    repo = MarketDataRepository(session)
    await seed_reference_instruments(session)
    ref = next(r for r in REFERENCE_INSTRUMENTS if r.symbol == "NIFTY")
    await repo.upsert_instruments([InstrumentRecord(
        "NIFTY", "NSE", "INDEX", ref.name, lot_size=999, aliases=ref.aliases,
    )])
    assert await seed_reference_instruments(session) == 0
    assert (await repo.resolve("NIFTY")).lot_size == 999


@pytest.mark.asyncio
async def test_holidays_and_corporate_actions(session):
    from datetime import date
    from app.domains.market_data.types import CorporateAction, Holiday
    inst = await nifty(session)
    await seed_reference_instruments(session)
    repo = MarketDataRepository(session)
    h = [Holiday("NSE", date(2026, 1, 26), "Republic Day")]
    assert await repo.upsert_holidays(h) == 1
    assert await repo.upsert_holidays(h) == 1
    assert await repo.holidays("NSE", date(2026, 1, 1), date(2026, 1, 31)) == {date(2026, 1, 26)}
    assert await repo.holidays("NSE", date(2026, 2, 1), date(2026, 2, 28)) == set()
    reliance = await repo.resolve("RELIANCE")
    acts = [
        CorporateAction("RELIANCE", date(2026, 3, 1), "BONUS", 1, 1, 0.5, "Bonus 1:1"),
        CorporateAction("NOSUCH", date(2026, 3, 1), "SPLIT", 1, 2, 0.5, "x"),
    ]
    assert await repo.upsert_corporate_actions(acts) == 1
    assert await repo.upsert_corporate_actions(acts) == 1
    got = await repo.corporate_actions(reliance.id)
    assert len(got) == 1 and got[0].price_factor == 0.5


@pytest.mark.asyncio
async def test_force_same_source_replaces_series(session):
    inst = await nifty(session)
    repo = MarketDataRepository(session)
    await repo.upsert_candles(inst.id, "5m", frame(5), "yahoo", True)
    new = frame(2, 300.0)
    new["timestamp"] = pd.date_range("2026-02-02 09:15:00", periods=2, freq="5min")
    assert await repo.upsert_candles(inst.id, "5m", new, "yahoo", True, force=True) == 2
    out = await repo.read_candles(inst.id, "5m", None, None)
    assert out["timestamp"].tolist() == new["timestamp"].tolist()
    assert (await repo.series(inst.id, "5m")).row_count == 2


async def _with_contracts(session):
    from datetime import date
    await seed_reference_instruments(session)
    repo = MarketDataRepository(session)
    await repo.upsert_instruments([
        InstrumentRecord("RELIANCE29DEC26FUT", "NSE", "FUT", "RELIANCE 29DEC26 FUT",
                         underlying_symbol="RELIANCE", expiry=date(2026, 12, 29)),
        InstrumentRecord("RELIANCE24NOV26FUT", "NSE", "FUT", "RELIANCE 24NOV26 FUT",
                         underlying_symbol="RELIANCE", expiry=date(2026, 11, 24)),
        InstrumentRecord("NIFTY29DEC2624000CE", "NSE", "OPT", "NIFTY 29DEC26 24000 CE",
                         underlying_symbol="NIFTY", expiry=date(2026, 12, 29),
                         strike=24000.0, option_type="CE"),
    ])
    return repo


@pytest.mark.asyncio
async def test_search_ranks_index_and_equity_ahead_of_derivatives(session):
    repo = await _with_contracts(session)
    got = [r.symbol for r in await repo.search_instruments("RELIANCE", None, 10)]
    assert got[0] == "RELIANCE"
    nifty = [r.segment for r in await repo.search_instruments("NIFTY", None, 10)]
    first_fo = next(i for i, s in enumerate(nifty) if s in ("FUT", "OPT"))
    assert all(s in ("INDEX", "EQ") for s in nifty[:first_fo])
    assert all(s in ("FUT", "OPT") for s in nifty[first_fo:])
    # prefix-on-symbol stays the next key within the INDEX/EQ tier
    bank = [r.symbol for r in await repo.search_instruments("BANK", None, 10)]
    assert bank[0] == "BANKNIFTY"


@pytest.mark.asyncio
async def test_search_segment_list_and_inactive_excluded(session):
    from datetime import date
    repo = await _with_contracts(session)
    got = await repo.search_instruments(None, "EQ,INDEX", 50)
    assert got and {r.segment for r in got} <= {"EQ", "INDEX"}
    assert await repo.deactivate_expired(date(2026, 12, 15)) == 1
    fut = [r.symbol for r in await repo.search_instruments("RELIANCE", "FUT", 10)]
    assert fut == ["RELIANCE29DEC26FUT"]
    # expired contracts stay resolvable for backtests
    assert (await repo.resolve("RELIANCE24NOV26FUT")).is_active is False



@pytest.mark.asyncio
async def test_upsert_instruments_dedups_by_exchange_symbol(session):
    repo = MarketDataRepository(session)
    n = await repo.upsert_instruments([
        InstrumentRecord("ABC", "NSE", "EQ", "First", lot_size=1),
        InstrumentRecord("abc", "NSE", "EQ", "Second", lot_size=2),
    ])
    assert n == 1
    assert (await repo.resolve("ABC")).name == "Second"
