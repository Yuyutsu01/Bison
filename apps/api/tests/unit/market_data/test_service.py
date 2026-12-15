from datetime import date, datetime

import pandas as pd
import pytest

from app.domains.market_data.reference import seed_reference_instruments
from app.domains.market_data.repository import MarketDataRepository
from app.domains.market_data.service import load_series
from app.domains.market_data.types import (
    CorporateAction, DataQualityError, DatasetNotFoundError, Holiday, InstrumentNotFoundError,
)


@pytest.fixture(autouse=True)
def db_mode(monkeypatch):
    monkeypatch.setenv("BISON_MARKET_DATA", "db")
    monkeypatch.setenv("BISON_MAX_MISSING_PCT", "20")


def session_bars(day: str, n=75, close0=100.0, skip=()):
    ts = pd.date_range(f"{day} 09:15:00", periods=75, freq="5min")
    keep = [i for i in range(75) if i not in set(skip)][:n] if skip else list(range(n))
    ts = ts[keep]
    return pd.DataFrame({
        "timestamp": ts, "open": close0, "high": close0 + 1, "low": close0 - 1,
        "close": close0, "volume": 1000.0,
    })


async def put(session, symbol, frames, source="yahoo", is_adjusted=True, holiday_years=(2026,)):
    await seed_reference_instruments(session)
    repo = MarketDataRepository(session)
    # Missing bars are only counted in years with holiday data; seed a holiday per year.
    await repo.upsert_holidays([Holiday("NSE", date(y, 12, 25), "Christmas") for y in holiday_years])
    inst = await repo.resolve(symbol)
    await repo.upsert_candles(inst.id, "5m", pd.concat(frames, ignore_index=True), source, is_adjusted)
    return repo, inst


@pytest.mark.asyncio
async def test_load_series_unknown_symbol(session):
    await seed_reference_instruments(session)
    with pytest.raises(InstrumentNotFoundError):
        await load_series(session, "NOSUCH", "5m")


@pytest.mark.asyncio
async def test_load_series_no_series(session):
    await seed_reference_instruments(session)
    with pytest.raises(DatasetNotFoundError, match="run ingest"):
        await load_series(session, "NIFTY", "5m")


@pytest.mark.asyncio
async def test_load_series_range_outside_data_names_available_range(session):
    await put(session, "NIFTY", [session_bars("2026-01-05"), session_bars("2026-01-06")])
    with pytest.raises(DatasetNotFoundError) as e:
        await load_series(session, "NIFTY", "5m", datetime(2026, 2, 1), datetime(2026, 2, 28))
    assert "2026-01-05" in str(e.value)


@pytest.mark.asyncio
async def test_load_series_partial_overlap_returns_overlap(session):
    await put(session, "NIFTY", [session_bars("2026-01-05"), session_bars("2026-01-06")])
    s = await load_series(session, "NIFTY", "5m", datetime(2026, 1, 6), datetime(2026, 1, 10))
    assert set(s.df["timestamp"].str[:10]) == {"2026-01-06"}
    assert s.available_start == datetime(2026, 1, 5, 9, 15)
    assert s.range_start == datetime(2026, 1, 6, 9, 15)
    assert s.df["timestamp"].iloc[0] == "2026-01-06 09:15:00"


@pytest.mark.asyncio
async def test_holiday_not_counted_missing(session):
    repo, _ = await put(session, "NIFTY", [session_bars("2026-01-23"), session_bars("2026-01-27")])
    await repo.upsert_holidays([Holiday("NSE", date(2026, 1, 26), "Republic Day")])
    s = await load_series(session, "NIFTY", "5m")
    assert s.report.missing_candles == 0
    assert s.report.expected_bars == 150
    assert s.report.status == "PASSED"


@pytest.mark.asyncio
async def test_too_many_missing_raises(session):
    await put(session, "NIFTY", [session_bars("2026-01-05", skip=range(30))])
    with pytest.raises(DataQualityError, match="30 of 75"):
        await load_series(session, "NIFTY", "5m")


@pytest.mark.asyncio
async def test_few_missing_warns(session):
    await put(session, "NIFTY", [session_bars("2026-01-05", skip=range(5))])
    s = await load_series(session, "NIFTY", "5m")
    assert s.report.status == "WARNING"
    assert s.report.missing_candles == 5


async def split_setup(session, source, is_adjusted):
    repo, inst = await put(
        session, "RELIANCE",
        [session_bars("2026-01-05", close0=200.0), session_bars("2026-01-06", close0=100.0)],
        source=source, is_adjusted=is_adjusted,
    )
    await repo.upsert_corporate_actions([CorporateAction(
        "RELIANCE", date(2026, 1, 6), "SPLIT", 2, 1, 0.5, "Split 2 to 1")])


@pytest.mark.asyncio
async def test_raw_series_adjusted_once(session):
    await split_setup(session, "broker", False)
    s = await load_series(session, "RELIANCE", "5m")
    assert s.adjustment_applied is True and s.is_adjusted is False
    assert s.df["close"].iloc[0] == pytest.approx(100.0)
    assert s.df["close"].iloc[-1] == pytest.approx(100.0)
    raw = await load_series(session, "RELIANCE", "5m", adjust=False)
    assert raw.adjustment_applied is False
    assert raw.df["close"].iloc[0] == pytest.approx(200.0)


@pytest.mark.asyncio
async def test_adjusted_series_never_adjusted_again(session):
    await split_setup(session, "yahoo", True)
    s = await load_series(session, "RELIANCE", "5m")
    assert s.adjustment_applied is False
    assert s.df["close"].iloc[0] == pytest.approx(200.0)


@pytest.mark.asyncio
async def test_content_hash_stable_and_sensitive(session):
    repo, inst = await put(session, "NIFTY", [session_bars("2026-01-05")])
    a = await load_series(session, "NIFTY", "5m")
    b = await load_series(session, "nifty", "5m")
    assert a.content_hash == b.content_hash and len(a.content_hash) == 64
    changed = session_bars("2026-01-05").iloc[:1].copy()
    changed["close"] = 100.5
    await repo.upsert_candles(inst.id, "5m", changed, "yahoo", True)
    c = await load_series(session, "NIFTY", "5m")
    assert c.content_hash != a.content_hash


@pytest.mark.asyncio
async def test_fixture_mode_alias_and_no_fallback(session, monkeypatch):
    monkeypatch.setenv("BISON_MARKET_DATA", "fixtures")
    s = await load_series(session, "NIFTY50", "5m")
    assert s.instrument_symbol == "NIFTY" and s.source == "fixture"
    assert s.instrument_id is None and s.report.missing_candles == 0
    assert (await load_series(session, "nifty 50", "1h")).report.missing_candles == 0
    with pytest.raises(InstrumentNotFoundError):
        await load_series(session, "UNKNOWN", "5m")


async def set_ingested_at(session, inst_id, when):
    from sqlalchemy import update
    from app.db.models import CandleModel
    await session.execute(update(CandleModel).where(CandleModel.instrument_id == inst_id)
                          .values(ingested_at=when))
    await session.commit()


async def yahoo_split_setup(session, ingested_at):
    # Day 1 fetched pre-split at old scale (200); day 2 post-split (100).
    repo, inst = await put(
        session, "RELIANCE",
        [session_bars("2026-01-05", close0=200.0), session_bars("2026-01-06", close0=100.0)],
        source="yahoo", is_adjusted=True,
    )
    await set_ingested_at(session, inst.id, ingested_at)
    await repo.upsert_corporate_actions([CorporateAction(
        "RELIANCE", date(2026, 1, 6), "SPLIT", 2, 1, 0.5, "Split 2 to 1")])
    return repo, inst


@pytest.mark.asyncio
async def test_adjusted_series_bars_fetched_before_ex_date_are_scaled(session):
    await yahoo_split_setup(session, datetime(2026, 1, 5, 12, 0))  # UTC, before ex-date
    s = await load_series(session, "RELIANCE", "5m")
    assert s.is_adjusted is True and s.adjustment_applied is True
    assert s.df["close"].iloc[0] == pytest.approx(100.0)
    assert s.df["close"].iloc[-1] == pytest.approx(100.0)
    assert "ingested_at" not in s.df.columns
    raw = await load_series(session, "RELIANCE", "5m", adjust=False)
    assert raw.df["close"].iloc[0] == pytest.approx(200.0)
    assert raw.content_hash != s.content_hash


@pytest.mark.asyncio
async def test_adjusted_series_bars_fetched_after_ex_date_not_scaled(session):
    repo, inst = await put(
        session, "RELIANCE",
        [session_bars("2026-01-05", close0=100.0), session_bars("2026-01-06", close0=100.0)],
        source="yahoo", is_adjusted=True,
    )
    await set_ingested_at(session, inst.id, datetime(2026, 1, 7, 12, 0))
    await repo.upsert_corporate_actions([CorporateAction(
        "RELIANCE", date(2026, 1, 6), "SPLIT", 2, 1, 0.5, "Split 2 to 1")])
    s = await load_series(session, "RELIANCE", "5m")
    assert s.adjustment_applied is False
    assert s.df["close"].iloc[0] == pytest.approx(100.0)


@pytest.mark.asyncio
async def test_adjusted_series_hash_excludes_ingested_at(session):
    repo, inst = await put(session, "NIFTY", [session_bars("2026-01-05")])
    a = await load_series(session, "NIFTY", "5m")
    await set_ingested_at(session, inst.id, datetime(2020, 1, 1))
    b = await load_series(session, "NIFTY", "5m")
    assert a.content_hash == b.content_hash


@pytest.mark.asyncio
async def test_raw_series_ignores_ingested_at(session):
    await split_setup(session, "broker", False)
    repo = MarketDataRepository(session)
    inst = await repo.resolve("RELIANCE")
    await set_ingested_at(session, inst.id, datetime(2026, 1, 7, 12, 0))
    s = await load_series(session, "RELIANCE", "5m")
    assert s.adjustment_applied is True
    assert s.df["close"].iloc[0] == pytest.approx(100.0)


@pytest.mark.asyncio
async def test_raw_series_without_actions_not_marked_adjusted(session):
    await put(session, "RELIANCE", [session_bars("2026-01-05")], source="broker", is_adjusted=False)
    s = await load_series(session, "RELIANCE", "5m")
    assert s.adjustment_applied is False


@pytest.mark.asyncio
async def test_years_without_holiday_data_not_counted_missing(session, monkeypatch):
    monkeypatch.setenv("BISON_MAX_MISSING_PCT", "100")
    # 2025 has a half session (counted nowhere), 2026 a full one; only 2026 has holidays.
    await put(session, "NIFTY", [
        session_bars("2025-12-30", skip=range(40)), session_bars("2026-01-05"),
    ])
    s = await load_series(session, "NIFTY", "5m")
    # 2026-01-01..05: Thu, Fri, Mon -> 3 sessions expected, 2 missing entirely.
    assert s.report.expected_bars == 3 * 75
    assert s.report.missing_candles == 2 * 75
    assert any("holiday calendar unavailable for 2025" in i for i in s.report.issues)


@pytest.mark.asyncio
async def test_no_holiday_data_at_all_counts_nothing(session):
    await put(session, "NIFTY", [session_bars("2024-01-05", skip=range(30)),
                                 session_bars("2025-01-06")], holiday_years=())
    s = await load_series(session, "NIFTY", "5m")
    assert s.report.expected_bars == 0 and s.report.missing_candles == 0
    assert any("holiday calendar unavailable for 2024–2025" in i for i in s.report.issues)


@pytest.mark.asyncio
async def test_fixture_mode_has_no_calendar_exclusion(session, monkeypatch):
    monkeypatch.setenv("BISON_MARKET_DATA", "fixtures")
    s = await load_series(session, "NIFTY", "5m")
    assert s.report.expected_bars > 0
    assert not any("holiday calendar" in i for i in s.report.issues)
