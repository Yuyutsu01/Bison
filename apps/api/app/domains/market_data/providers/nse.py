"""NSE parsers (equity list, Nifty 50, UDiFF F&O bhavcopy) and providers."""

from __future__ import annotations

import io
import zipfile
from dataclasses import replace
from datetime import date, timedelta
from typing import Optional

import pandas as pd

from app.domains.market_data.providers.nse_http import (
    EQUITY_LIST,
    FO_BHAVCOPY,
    NseHttpClient,
)
from app.domains.market_data.types import InstrumentRecord

_KIND = {"IDF": "FUT", "STF": "FUT", "IDO": "OPT", "STO": "OPT"}


def parse_equity_list(csv_bytes: bytes) -> list[InstrumentRecord]:
    df = pd.read_csv(io.BytesIO(csv_bytes), dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    out = []
    for _, row in df.iterrows():
        if row["SERIES"].strip() != "EQ":
            continue
        symbol = row["SYMBOL"].strip()
        out.append(
            InstrumentRecord(
                symbol=symbol,
                exchange="NSE",
                segment="EQ",
                name=row["NAME OF COMPANY"].strip(),
                isin=row["ISIN NUMBER"].strip() or None,
                provider_tokens={"yahoo": f"{symbol}.NS"},
            )
        )
    return out


def parse_nifty50_symbols(csv_bytes: bytes) -> list[str]:
    df = pd.read_csv(io.BytesIO(csv_bytes), dtype=str)
    df.columns = [c.strip() for c in df.columns]
    return [s.strip() for s in df["Symbol"]]


def parse_fo_bhavcopy(
    csv_bytes: bytes, underlyings: Optional[set[str]]
) -> tuple[list[InstrumentRecord], dict[str, pd.DataFrame]]:
    df = pd.read_csv(io.BytesIO(csv_bytes), dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    records: list[InstrumentRecord] = []
    frames: dict[str, pd.DataFrame] = {}
    for r in df.to_dict("records"):
        segment = _KIND.get(r["FinInstrmTp"].strip())
        underlying = r["TckrSymb"].strip()
        if segment is None or (underlyings is not None and underlying not in underlyings):
            continue
        expiry = date.fromisoformat(r["XpryDt"].strip())
        strike = option_type = None
        if segment == "OPT":
            strike = float(r["StrkPric"])
            option_type = r["OptnTp"].strip()
            suffix = f"{strike:g}{option_type}"
        else:
            suffix = "FUT"
        symbol = f"{underlying}{expiry:%d%b%y}{suffix}".upper()
        records.append(
            InstrumentRecord(
                symbol=symbol,
                exchange="NSE",
                segment=segment,
                name=r["FinInstrmNm"].strip() or symbol,
                underlying_symbol=underlying,
                expiry=expiry,
                strike=strike,
                option_type=option_type,
                lot_size=int(float(r["NewBrdLotQty"])),
            )
        )
        frames[symbol] = pd.DataFrame(
            {
                "timestamp": [pd.Timestamp(r["TradDt"].strip())],
                "open": [float(r["OpnPric"])],
                "high": [float(r["HghPric"])],
                "low": [float(r["LwPric"])],
                "close": [float(r["ClsPric"])],
                "volume": [float(r["TtlTradgVol"])],
                "oi": [float(r["OpnIntrst"])],
            }
        )
    return records, frames


def underlying_lot_sizes(records: list[InstrumentRecord]) -> dict[str, int]:
    """Lot size of the nearest-expiry future per underlying."""
    nearest: dict[str, InstrumentRecord] = {}
    for r in records:
        if r.segment != "FUT" or r.underlying_symbol is None or r.expiry is None:
            continue
        cur = nearest.get(r.underlying_symbol)
        if cur is None or r.expiry < cur.expiry:
            nearest[r.underlying_symbol] = r
    return {u: r.lot_size for u, r in nearest.items()}


def _unzip_single(data: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(z.namelist()[0])


class NseFoBhavcopyProvider:
    def __init__(self, http: NseHttpClient):
        self._http = http

    def fetch_day(
        self, d: date, underlyings: Optional[set[str]]
    ) -> Optional[tuple[list[InstrumentRecord], dict[str, pd.DataFrame]]]:
        data = self._http.get_archive(FO_BHAVCOPY.format(yyyymmdd=d.strftime("%Y%m%d")))
        if data is None:
            return None
        return parse_fo_bhavcopy(_unzip_single(data), underlyings)


class NseInstrumentProvider:
    LOOKBACK_DAYS = 7

    def __init__(self, http: NseHttpClient, today: Optional[date] = None):
        self._http = http
        self._fo = NseFoBhavcopyProvider(http)
        self._today = today

    def fetch_instruments(self) -> list[InstrumentRecord]:
        csv_bytes = self._http.get_archive(EQUITY_LIST)
        if csv_bytes is None:
            raise RuntimeError("NSE equity list not available")
        equities = parse_equity_list(csv_bytes)
        today = self._today or date.today()
        lots: dict[str, int] = {}
        for back in range(self.LOOKBACK_DAYS + 1):
            day = self._fo.fetch_day(today - timedelta(days=back), None)
            if day is not None:
                lots = underlying_lot_sizes(day[0])
                break
        return [replace(e, lot_size=lots[e.symbol]) if e.symbol in lots else e for e in equities]
