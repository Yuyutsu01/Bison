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


class BrokenInstruments:
    def fetch_instruments(self):
        raise RuntimeError("NSE down")


class FakeCalendar:
    def fetch_holidays(self, year):
        from app.domains.market_data.types import Holiday
        return [Holiday("NSE", date(year, 12, 25), "Christmas")]


class FakeActions:
    def fetch_actions(self, start, end):
        return []


async def test_daily_failing_step_does_not_stop_later_steps(session_factory):
    from app.domains.market_data.ingest import DailyIngestError
    await seeded(session_factory)
    svc = make_service(session_factory, instruments=BrokenInstruments(),
                       calendar=FakeCalendar(), corporate_actions=FakeActions())
    with pytest.raises(DailyIngestError) as e:
        await svc.ingest_daily()
    assert set(e.value.failures) == {"instruments"}
    assert e.value.results["candles"] > 0 and e.value.results["calendar"] == 1
    assert "fo_bhavcopy" in e.value.results
    status = {r.data_type: r.status for r in await runs(session_factory)}
    assert status["instruments"] == "FAILED"
    assert status["candles"] == "COMPLETED" and status["fo_bhavcopy"] == "COMPLETED"


async def test_daily_symbol_list_failure_recorded_as_failed_candles_run(session_factory):
    from app.domains.market_data.ingest import DailyIngestError

    def no_list():
        raise RuntimeError("list unavailable")

    await seeded(session_factory)
    svc = make_service(session_factory, instruments=BrokenInstruments(),
                       calendar=FakeCalendar(), corporate_actions=FakeActions())
    svc._nifty50_fetcher = no_list
    with pytest.raises(DailyIngestError) as e:
        await svc.ingest_daily()
    assert set(e.value.failures) == {"instruments", "candles"}
    status = {r.data_type: r.status for r in await runs(session_factory)}
    assert status["candles"] == "FAILED" and status["fo_bhavcopy"] == "COMPLETED"


async def test_cli_daily_partial_failure_exit_code_and_summary(session_factory, capsys):
    from argparse import Namespace
    from app.domains.market_data.ingest import execute
    await seeded(session_factory)
    svc = make_service(session_factory, instruments=BrokenInstruments(),
                       calendar=FakeCalendar(), corporate_actions=FakeActions())
    code = await execute(svc, Namespace(command="daily"))
    out = capsys.readouterr()
    assert code == 1
    assert "instruments=FAILED" in out.out and "failed=1" in out.out
    assert "NSE down" in out.err


async def test_cli_daily_success_exit_zero(session_factory, capsys):
    from argparse import Namespace
    from app.domains.market_data.ingest import execute

    class OkInstruments:
        def fetch_instruments(self):
            return []

    await seeded(session_factory)
    svc = make_service(session_factory, instruments=OkInstruments(),
                       calendar=FakeCalendar(), corporate_actions=FakeActions())
    assert await execute(svc, Namespace(command="daily")) == 0
    assert "failed=0" in capsys.readouterr().out
