import json
from datetime import date
from pathlib import Path

import httpx
import pandas as pd
import pytest

from app.domains.market_data.adjustment import apply_adjustments, price_factor
from app.domains.market_data.calendar import count_missing, expected_bars, trading_days
from app.domains.market_data.providers.nse import (
    NseCalendarProvider,
    NseCorporateActionProvider,
    parse_corporate_actions,
    parse_holidays,
    parse_purpose,
)
from app.domains.market_data.providers.nse_http import NseHttpClient

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "market_data"


def _load(name):
    return json.loads((FIX / name).read_text())


def test_parse_holidays_cm_only():
    payload = _load("holidays_sample.json")
    out = parse_holidays(payload, 2026)
    assert len(out) == len(payload["CM"]) > 0
    assert all(h.exchange == "NSE" and type(h.date) is date for h in out)
    assert date(2026, 1, 26) in {h.date for h in out}


def test_parse_purpose_split():
    p = "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"
    assert parse_purpose(p) == ("SPLIT", 10.0, 2.0)
    assert parse_purpose("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Re 1/- Per Share") == (
        "SPLIT", 10.0, 1.0)


def test_parse_purpose_bonus():
    assert parse_purpose("Bonus 1:1") == ("BONUS", 1.0, 1.0)


def test_parse_purpose_dividend_ignored():
    assert parse_purpose("Dividend - Rs 5 Per Share") is None
    assert parse_purpose("Demerger") is None


def test_parse_corporate_actions_from_fixture():
    acts = parse_corporate_actions(_load("corp_actions_sample.json"))
    assert {a.action_type for a in acts} == {"SPLIT", "BONUS"}
    assert len(acts) == 4  # dividends and demerger skipped
    split = next(a for a in acts if a.symbol == "KAMDHENU")
    assert (split.ratio_from, split.ratio_to) == (10.0, 1.0)
    assert split.price_factor == pytest.approx(0.1)
    assert split.ex_date.year == 2025


def test_price_factor():
    assert price_factor("SPLIT", 10, 5) == 0.5
    assert price_factor("BONUS", 1, 1) == 0.5
    assert price_factor("BONUS", 1, 2) == pytest.approx(2 / 3)
    with pytest.raises(ValueError):
        price_factor("MERGER", 1, 1)


def test_apply_adjustments_split_halves_prior_prices_doubles_volume():
    df = pd.DataFrame({
        "timestamp": pd.to_datetime(["2026-01-14 09:15:00", "2026-01-15 09:15:00"]),
        "open": [100.0, 100.0], "high": [100.0, 100.0], "low": [100.0, 100.0],
        "close": [100.0, 100.0], "volume": [10, 10],
    })
    out = apply_adjustments(df, [(date(2026, 1, 15), 0.5)])
    assert out.loc[0, "close"] == 50 and out.loc[0, "volume"] == 20
    assert out.loc[1, "close"] == 100 and out.loc[1, "volume"] == 10
    assert df.loc[0, "close"] == 100  # input untouched


def test_apply_adjustments_compound():
    df = pd.DataFrame({
        "timestamp": pd.to_datetime(["2026-01-10", "2026-01-20", "2026-02-10"]),
        "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0, "volume": 10.0,
    })
    out = apply_adjustments(df, [(date(2026, 1, 15), 0.5), (date(2026, 2, 1), 0.5)])
    assert list(out["close"]) == [25.0, 50.0, 100.0]


def test_expected_bars_skips_weekend_and_holiday():
    hol = {date(2026, 1, 26)}
    assert expected_bars("5m", date(2026, 1, 26), date(2026, 1, 30), hol) == 4 * 75
    assert trading_days(date(2026, 1, 23), date(2026, 1, 27), hol) == [date(2026, 1, 23), date(2026, 1, 27)]


def _session(day):
    return pd.date_range(f"{day} 09:15", periods=75, freq="5min")


def test_count_missing():
    ts = _session("2026-01-27").append(_session("2026-01-28"))
    df = pd.DataFrame({"timestamp": ts[5:], "close": 1.0})
    assert count_missing(df, "5m", set()) == (150, 5)


def test_count_missing_ignores_holiday_and_weekend_session():
    ts = _session("2026-01-23").append(_session("2026-01-24")).append(_session("2026-01-27"))
    df = pd.DataFrame({"timestamp": ts, "close": 1.0})
    # 23rd Fri, 26th holiday, 27th Tue -> 150 expected; Saturday special session is not "extra"
    assert count_missing(df, "5m", {date(2026, 1, 26)}) == (150, 0)


def _http(handler):
    return NseHttpClient(
        client=httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True),
        min_interval=0, sleep=lambda s: None,
    )


def test_providers_call_expected_endpoints():
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        if req.url.path == "/api/holiday-master":
            return httpx.Response(200, json=_load("holidays_sample.json"))
        if req.url.path == "/api/corporates-corporateActions":
            return httpx.Response(200, json=_load("corp_actions_sample.json"))
        return httpx.Response(200, text="ok")

    http = _http(handler)
    hol = NseCalendarProvider(http).fetch_holidays(2026)
    assert hol and hol[0].exchange == "NSE"
    acts = NseCorporateActionProvider(http).fetch_actions(date(2025, 1, 1), date(2025, 12, 31))
    assert len(acts) == 4
    h = next(r for r in seen if r.url.path == "/api/holiday-master")
    assert h.url.params["type"] == "trading"
    c = next(r for r in seen if r.url.path == "/api/corporates-corporateActions")
    assert c.url.params["index"] == "equities"
    assert c.url.params["from_date"] == "01-01-2025" and c.url.params["to_date"] == "31-12-2025"


def test_parse_purpose_bonus_issue_wording():
    assert parse_purpose("Bonus Issue 1:1") == ("BONUS", 1.0, 1.0)
    assert parse_purpose("Bonus issue of 1:1") == ("BONUS", 1.0, 1.0)
    assert parse_purpose("Bonus Issue Of 2 : 1") == ("BONUS", 2.0, 1.0)


def test_count_missing_restricted_to_years():
    df = pd.DataFrame({"timestamp": pd.to_datetime(["2025-12-31", "2026-01-05"])})
    assert count_missing(df, "1d", set(), years={2026}) == (3, 2)  # Jan 1, 2, 5
    assert count_missing(df, "1d", set(), years=set()) == (0, 0)
    assert count_missing(df, "1d", set()) == (4, 2)
