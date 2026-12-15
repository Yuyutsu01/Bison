import io
import re
import zipfile
from datetime import date
from pathlib import Path

import httpx
import pytest

from app.domains.market_data.providers import ProviderRegistry, default_registry
from app.domains.market_data.providers.nse import (
    NseFoBhavcopyProvider,
    NseInstrumentProvider,
    parse_equity_list,
    parse_fo_bhavcopy,
    parse_nifty50_symbols,
    underlying_lot_sizes,
)
from app.domains.market_data.providers.nse_http import NseHttpClient

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "market_data"


def _read(name: str) -> bytes:
    return (FIX / name).read_bytes()


def _zip(csv_bytes: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("BhavCopy_NSE_FO_0_0_0_20261214_F_0000.csv", csv_bytes)
    return buf.getvalue()


def _client(handler) -> NseHttpClient:
    return NseHttpClient(
        client=httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True),
        sleep=lambda s: None,
    )


def test_parse_equity_list_keeps_eq_series():
    recs = parse_equity_list(_read("EQUITY_L_sample.csv"))
    assert recs and all(r.segment == "EQ" for r in recs)
    assert {r.symbol for r in recs} == {"INFY", "RELIANCE", "TCS"}  # BE row dropped
    rel = next(r for r in recs if r.symbol == "RELIANCE")
    assert rel.provider_tokens["yahoo"] == "RELIANCE.NS"
    assert len(rel.isin) == 12 and rel.exchange == "NSE"


def test_parse_nifty50_symbols():
    syms = parse_nifty50_symbols(_read("ind_nifty50list_sample.csv"))
    assert syms[0] == "ADANIENT" and "ADANIPORTS" in syms


def test_parse_fo_bhavcopy_contract_fields():
    recs, frames = parse_fo_bhavcopy(_read("BhavCopy_NSE_FO_sample.csv"), None)
    ce = next(r for r in recs if r.underlying_symbol == "NIFTY" and r.option_type == "CE")
    assert ce.segment == "OPT"
    assert isinstance(ce.strike, float)
    assert ce.expiry == date(2026, 12, 29)
    assert re.match(r"^NIFTY\d{2}[A-Z]{3}\d{2}\d+CE$", ce.symbol)
    assert ce.symbol == "NIFTY29DEC2626600CE"
    fut = next(r for r in recs if r.symbol == "NIFTY29DEC26FUT")
    assert fut.segment == "FUT" and fut.strike is None and fut.option_type is None
    frame = frames[ce.symbol]
    assert len(frame) == 1
    assert frame["oi"].notna().all()
    assert frame["timestamp"].iloc[0].isoformat() == "2026-12-14T00:00:00"
    assert {"open", "high", "low", "close", "volume"} <= set(frame.columns)
    assert frames["NIFTY29DEC26FUT"]["close"].iloc[0] == pytest.approx(25932.80)


def test_weekly_and_monthly_expiries_get_distinct_symbols():
    recs, frames = parse_fo_bhavcopy(_read("BhavCopy_NSE_FO_sample.csv"), None)
    symbols = [r.symbol for r in recs]
    assert len(symbols) == len(set(symbols))
    assert set(frames) <= set(symbols)  # untraded contracts have no bar
    same = [r for r in recs if r.underlying_symbol == "NIFTY" and r.option_type == "CE" and r.strike == 26600.0]
    assert {r.symbol for r in same} == {"NIFTY22DEC2626600CE", "NIFTY29DEC2626600CE"}


def test_parse_fo_bhavcopy_filters_underlyings():
    recs, frames = parse_fo_bhavcopy(_read("BhavCopy_NSE_FO_sample.csv"), {"NIFTY"})
    assert recs and {r.underlying_symbol for r in recs} == {"NIFTY"}
    assert set(frames) <= {r.symbol for r in recs}
    assert "NIFTY29DEC2628400PE" not in frames  # TtlTradgVol == 0 in the sample


def test_underlying_lot_sizes_uses_nearest_future():
    recs, _ = parse_fo_bhavcopy(_read("BhavCopy_NSE_FO_sample.csv"), None)
    futs = sorted(
        (r for r in recs if r.underlying_symbol == "NIFTY" and r.segment == "FUT"),
        key=lambda r: r.expiry,
    )
    assert len(futs) == 2
    lots = underlying_lot_sizes(recs)
    assert lots["NIFTY"] == futs[0].lot_size == 65
    assert lots["RELIANCE"] == 500
    assert "BANKNIFTY" not in lots  # no future in the sample


def test_fo_provider_returns_none_on_404():
    prov = NseFoBhavcopyProvider(_client(lambda req: httpx.Response(404)))
    assert prov.fetch_day(date(2026, 12, 13), None) is None


def test_fo_provider_parses_zip():
    seen = []

    def handler(req):
        seen.append(req.url.path)
        return httpx.Response(200, content=_zip(_read("BhavCopy_NSE_FO_sample.csv")))

    recs, frames = NseFoBhavcopyProvider(_client(handler)).fetch_day(date(2026, 12, 14), {"NIFTY"})
    assert seen == ["/content/fo/BhavCopy_NSE_FO_0_0_0_20261214_F_0000.csv.zip"]
    assert {r.underlying_symbol for r in recs} == {"NIFTY"} and frames


def test_instrument_provider_patches_lot_sizes_looking_back():
    zipped = _zip(_read("BhavCopy_NSE_FO_sample.csv"))

    def handler(req):
        if req.url.path.endswith("EQUITY_L.csv"):
            return httpx.Response(200, content=_read("EQUITY_L_sample.csv"))
        if "20261214" in req.url.path:
            return httpx.Response(200, content=zipped)
        return httpx.Response(404)

    prov = NseInstrumentProvider(_client(handler), today=date(2026, 12, 16))
    recs = {r.symbol: r for r in prov.fetch_instruments()}
    assert recs["RELIANCE"].lot_size == 500
    assert recs["TCS"].lot_size == 1  # not in F&O


def test_http_client_primes_cookies_once():
    hits = {"root": 0, "api": 0}

    def handler(req):
        if req.url.path == "/":
            hits["root"] += 1
            return httpx.Response(200, text="ok")
        hits["api"] += 1
        return httpx.Response(200, json={"a": 1})

    http = _client(handler)
    assert http.get_api_json("/api/x", {"p": 1}) == {"a": 1}
    http.get_api_json("/api/x", {"p": 2})
    assert hits == {"root": 1, "api": 2}


def test_http_client_archive_404_and_retry_on_5xx():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503 if len(calls) < 3 else 200, content=b"x")

    http = _client(handler)
    assert http.get_archive("/a") == b"x" and len(calls) == 3
    assert _client(lambda r: httpx.Response(404)).get_archive("/a") is None


def test_default_registry_shape():
    reg = default_registry()
    assert isinstance(reg, ProviderRegistry)
    assert reg.instruments is not None and reg.fo_bhavcopy is not None
    assert set(reg.candles) == {"5m", "15m", "1h", "1d"}
    assert reg.calendar is not None and reg.corporate_actions is not None


def test_http_client_retries_connection_reset():
    calls = []

    def handler(req):
        calls.append(1)
        if len(calls) < 3:
            raise httpx.RemoteProtocolError("connection reset", request=req)
        return httpx.Response(200, content=b"ok")

    assert _client(handler).get_archive("/a") == b"ok" and len(calls) == 3


def test_parse_fo_bhavcopy_skips_bars_of_untraded_contracts():
    import io
    import pandas as pd
    df = pd.read_csv(io.BytesIO(_read("BhavCopy_NSE_FO_sample.csv")), dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    fut = (df["FinInstrmTp"].str.strip() == "IDF") & (df["TckrSymb"].str.strip() == "NIFTY")
    df.loc[fut, ["TtlTradgVol", "OpnPric", "HghPric", "LwPric"]] = "0"
    recs, frames = parse_fo_bhavcopy(df.to_csv(index=False).encode(), {"NIFTY"})
    untraded = {r.symbol for r in recs if r.segment == "FUT"}
    assert "NIFTY29DEC26FUT" in untraded  # instrument record kept
    assert untraded.isdisjoint(frames)    # but no zero-price bar stored
    assert frames and all(f["volume"].iloc[0] > 0 for f in frames.values())
