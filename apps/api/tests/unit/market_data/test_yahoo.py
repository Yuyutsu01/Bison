from datetime import datetime, timedelta

import pandas as pd
import pytest

from app.domains.market_data.providers import default_registry
from app.domains.market_data.providers.yahoo import YahooCandleProvider
from app.domains.market_data.reference import REFERENCE_INSTRUMENTS
from app.domains.market_data.types import InstrumentNotFoundError, InstrumentRecord

NIFTY = REFERENCE_INSTRUMENTS[0]
NOW = datetime(2026, 12, 15, 12, 0)


class FakeDownload:
    def __init__(self):
        self.calls = []

    def __call__(self, token, **kwargs):
        self.calls.append((token, kwargs))
        idx = pd.DatetimeIndex(
            ["2026-12-14 09:15", "2026-12-14 09:20", "2026-12-14 09:25",
             "2026-12-14 08:55", "2026-12-14 15:30", "2026-12-14 09:20"],
            tz="Asia/Kolkata",
        )
        return pd.DataFrame(
            {
                "Open": [1.0, 2.0, 3.0, 9.0, 9.0, 2.0],
                "High": [1.5, 2.5, 3.5, 9.0, 9.0, 2.5],
                "Low": [0.5, 1.5, float("nan"), 9.0, 9.0, 1.5],
                "Close": [1.2, 2.2, 3.2, 9.0, 9.0, 2.2],
                "Adj Close": [1.2, 2.2, 3.2, 9.0, 9.0, 2.2],
                "Volume": [10, 20, 30, 40, 50, 20],
            },
            index=idx,
        )


def make(fake):
    return YahooCandleProvider(download=fake, now=lambda: NOW)


def test_fetch_uses_yahoo_token_and_interval():
    fake = FakeDownload()
    make(fake).fetch_candles(NIFTY, "1h", NOW - timedelta(days=10), NOW)
    token, kw = fake.calls[0]
    assert token == "^NSEI"
    assert kw["interval"] == "60m"
    assert kw["auto_adjust"] is False and kw["progress"] is False
    assert kw["multi_level_index"] is False


def test_fetch_chunks_long_hourly_range():
    fake = FakeDownload()
    make(fake).fetch_candles(NIFTY, "1h", NOW - timedelta(days=700), NOW)
    assert len(fake.calls) == 2
    for _, kw in fake.calls:
        assert pd.Timestamp(kw["end"]) - pd.Timestamp(kw["start"]) <= timedelta(days=365)


def test_fetch_clamps_5m_start_to_window():
    fake = FakeDownload()
    make(fake).fetch_candles(NIFTY, "5m", NOW - timedelta(days=200), NOW)
    first_start = pd.Timestamp(fake.calls[0][1]["start"])
    assert first_start >= pd.Timestamp(NOW - timedelta(days=59))
    assert len(fake.calls) == 1


def test_output_is_naive_ist_standard_columns():
    df = make(FakeDownload()).fetch_candles(NIFTY, "5m", NOW - timedelta(days=5), NOW)
    assert list(df.columns) == ["timestamp", "open", "high", "low", "close", "volume"]
    assert df["timestamp"].dt.tz is None
    assert df["timestamp"].iloc[0] == pd.Timestamp("2026-12-14 09:15:00")
    # 08:55 and 15:30 dropped, NaN-low row dropped, duplicate 09:20 collapsed
    assert list(df["timestamp"].dt.strftime("%H:%M")) == ["09:15", "09:20"]
    assert not df[["open", "high", "low", "close"]].isna().any().any()


def test_daily_normalised_to_midnight_single_call():
    fake = FakeDownload()
    df = make(fake).fetch_candles(NIFTY, "1d", NOW - timedelta(days=2000), NOW)
    assert len(fake.calls) == 1
    assert (df["timestamp"].dt.hour == 0).all()


def test_registry_maps_timeframes_to_one_provider():
    reg = default_registry()
    assert set(reg.candles) == {"5m", "15m", "1h", "1d"}
    assert len({id(p) for p in reg.candles.values()}) == 1
    assert reg.candles["1d"].is_adjusted is True


def test_missing_token_raises():
    inst = InstrumentRecord("XYZ", "NSE", "EQ", "Xyz")
    with pytest.raises(InstrumentNotFoundError):
        make(FakeDownload()).fetch_candles(inst, "5m", NOW - timedelta(days=1), NOW)
