from datetime import date, datetime, timedelta

import pandas as pd
import pytest
from sqlalchemy import select

from app.db.models import CandleModel, IngestionRunModel
from app.domains.market_data.ingest import IngestionService
from app.domains.market_data.providers import ProviderRegistry
from app.domains.market_data.reference import seed_reference_instruments
from app.domains.market_data.repository import MarketDataRepository
from app.domains.market_data.types import InstrumentRecord


pytestmark = pytest.mark.asyncio


class FakeCandles:
    name = "fake"
    is_adjusted = True
    supported_timeframes = {"1d"}

    def __init__(self, fail_for=()):
        self.fail_for = set(fail_for)

    def max_history(self, timeframe):
        return None

    def fetch_candles(self, instrument, timeframe, start, end):
        if instrument.symbol in self.fail_for:
            raise RuntimeError(f"boom {instrument.symbol}")
        ts = pd.date_range("2026-12-01 09:15", periods=5, freq="D")
        return pd.DataFrame({
            "timestamp": ts, "open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 10.0,
        })


class FakeBhavcopy:
    def __init__(self, missing=()):
        self.missing = set(missing)

    def fetch_day(self, d, underlyings):
        if d in self.missing:
            return None
        sym = f"NIFTY{d:%d%b%y}".upper() + "FUT"
        rec = InstrumentRecord(
            symbol=sym, exchange="NSE", segment="FUT", name=sym,
            underlying_symbol="NIFTY", expiry=d + timedelta(days=20), lot_size=65,
        )
        frame = pd.DataFrame({
            "timestamp": [pd.Timestamp(d)], "open": [1.0], "high": [2.0], "low": [0.5],
            "close": [1.5], "volume": [10.0], "oi": [5.0],
        })
        return [rec], {sym: frame}


FIXED_NOW = datetime(2026, 12, 15, 20, 0)  # naive IST, after market close


def make_service(session_factory, candles=None, bhav=None, now=lambda: FIXED_NOW, **kw):
    registry = ProviderRegistry(
        instruments=kw.pop("instruments", None), fo_bhavcopy=bhav or FakeBhavcopy(),
        candles={"1d": candles or FakeCandles()},
        **{k: kw.pop(k) for k in ("calendar", "corporate_actions") if k in kw},
    )
    return IngestionService(session_factory, registry, nifty50_fetcher=lambda: ["TCS"], now=now)


async def seeded(session_factory):
    async with session_factory() as s:
        await seed_reference_instruments(s)


async def runs(session_factory):
    async with session_factory() as s:
        return list((await s.execute(
            select(IngestionRunModel).order_by(IngestionRunModel.started_at)
        )).scalars().all())


async def test_ingest_candles_twice_writes_nothing_new(session_factory):
    await seeded(session_factory)
    svc = make_service(session_factory)
    first = await svc.ingest_candles(["NIFTY"], ["1d"])
    second = await svc.ingest_candles(["NIFTY"], ["1d"])
    assert first == 5 and second == 0
    rows = await runs(session_factory)
    assert [r.status for r in rows] == ["COMPLETED", "COMPLETED"]
    assert [r.rows_written for r in rows] == [5, 0]
    async with session_factory() as s:
        assert len((await s.execute(select(CandleModel))).scalars().all()) == 5


async def test_ingest_candles_continues_after_symbol_failure(session_factory):
    await seeded(session_factory)
    svc = make_service(session_factory, candles=FakeCandles(fail_for={"TCS"}))
    n = await svc.ingest_candles(["TCS", "INFY"], ["1d"])
    assert n == 5
    async with session_factory() as s:
        repo = MarketDataRepository(s)
        assert (await repo.series((await repo.resolve("INFY")).id, "1d")).row_count == 5
        assert await repo.series((await repo.resolve("TCS")).id, "1d") is None
    (run,) = await runs(session_factory)
    assert run.status == "COMPLETED" and "TCS" in run.error_message


async def test_ingest_candles_all_failing_marks_run_failed(session_factory):
    await seeded(session_factory)
    svc = make_service(session_factory, candles=FakeCandles(fail_for={"TCS"}))
    with pytest.raises(RuntimeError):
        await svc.ingest_candles(["TCS"], ["1d"])
    (run,) = await runs(session_factory)
    assert run.status == "FAILED" and "TCS" in run.error_message


async def test_ingest_fo_bhavcopy_skips_missing_days(session_factory):
    svc = make_service(session_factory, bhav=FakeBhavcopy(missing={date(2026, 12, 15)}))
    n = await svc.ingest_fo_bhavcopy(date(2026, 12, 14), date(2026, 12, 16))
    assert n == 2
    async with session_factory() as s:
        assert len((await s.execute(select(CandleModel))).scalars().all()) == 2


async def test_ingest_fo_bhavcopy_series_is_raw(session_factory):
    svc = make_service(session_factory)
    await svc.ingest_fo_bhavcopy(date(2026, 12, 14), date(2026, 12, 14))
    async with session_factory() as s:
        repo = MarketDataRepository(s)
        inst = await repo.resolve("NIFTY14DEC26FUT")
        series = await repo.series(inst.id, "1d")
    assert series.source == "nse_bhavcopy" and series.is_adjusted is False


async def test_default_symbols_env_override(session_factory, monkeypatch):
    svc = make_service(session_factory)
    assert await svc.default_symbols() == ["NIFTY", "BANKNIFTY", "FINNIFTY", "TCS"]
    monkeypatch.setenv("BISON_INGEST_SYMBOLS", "NIFTY,TCS")
    assert await svc.default_symbols() == ["NIFTY", "TCS"]


async def test_ingest_drops_current_session_bars_before_close(session_factory):
    await seeded(session_factory)
    svc = make_service(session_factory, now=lambda: datetime(2026, 12, 5, 11, 0))
    assert await svc.ingest_candles(["NIFTY"], ["1d"]) == 4
    async with session_factory() as s:
        repo = MarketDataRepository(s)
        series = await repo.series((await repo.resolve("NIFTY")).id, "1d")
    assert series.last_ts.date() == date(2026, 12, 4)


async def test_ingest_keeps_current_session_bars_after_close(session_factory):
    await seeded(session_factory)
    svc = make_service(session_factory, now=lambda: datetime(2026, 12, 5, 15, 30))
    assert await svc.ingest_candles(["NIFTY"], ["1d"]) == 5


async def test_ingest_candles_default_end_is_ist_now(session_factory):
    seen = {}

    class Spy(FakeCandles):
        def fetch_candles(self, instrument, timeframe, start, end):
            seen["end"] = end
            return super().fetch_candles(instrument, timeframe, start, end)

    await seeded(session_factory)
    now = datetime(2026, 12, 15, 19, 0)
    svc = make_service(session_factory, candles=Spy(), now=lambda: now)
    await svc.ingest_candles(["NIFTY"], ["1d"])
    assert seen["end"] == now



async def test_fo_ingest_deactivates_expired_contracts(session_factory):
    from app.db.models import InstrumentModel
    svc = make_service(session_factory)  # FIXED_NOW = 2026-12-15
    async with session_factory() as s:
        await MarketDataRepository(s).upsert_instruments([InstrumentRecord(
            "NIFTY27NOV26FUT", "NSE", "FUT", "old", underlying_symbol="NIFTY",
            expiry=date(2026, 11, 27))])
    await svc.ingest_fo_bhavcopy(date(2026, 12, 14), date(2026, 12, 14))
    async with session_factory() as s:
        rows = {r.symbol: r.is_active for r in (await s.execute(select(InstrumentModel))).scalars()}
    assert rows["NIFTY27NOV26FUT"] is False
    assert rows["NIFTY14DEC26FUT"] is True  # expiry 2027-01-03
