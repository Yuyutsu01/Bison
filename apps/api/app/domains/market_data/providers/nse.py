"""NSE parsers (equity list, Nifty 50, UDiFF F&O bhavcopy) and providers."""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Optional

import pandas as pd

from app.domains.market_data.adjustment import price_factor
from app.domains.market_data.clock import ist_now
from app.domains.market_data.providers.nse_http import (
    CORP_ACTIONS_API,
    EQUITY_LIST,
    FO_BHAVCOPY,
    HOLIDAYS_API,
    NseHttpClient,
)
from app.domains.market_data.types import CorporateAction, Holiday, InstrumentRecord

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
        if float(r["TtlTradgVol"] or 0) == 0:
            continue  # untraded: NSE reports O/H/L as 0, so store the contract but no bar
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
        today = self._today or ist_now().date()
        lots: dict[str, int] = {}
        for back in range(self.LOOKBACK_DAYS + 1):
            day = self._fo.fetch_day(today - timedelta(days=back), None)
            if day is not None:
                lots = underlying_lot_sizes(day[0])
                break
        return [replace(e, lot_size=lots[e.symbol]) if e.symbol in lots else e for e in equities]


_SPLIT_RE = re.compile(r"From\s*R[se]\.?\s*(\d+(?:\.\d+)?).*?To\s*R[se]\.?\s*(\d+(?:\.\d+)?)", re.I)
_BONUS_RE = re.compile(r"Bonus\s*(?:issue\s*)?(?:of\s*)?(\d+)\s*:\s*(\d+)", re.I)


def _nse_date(text: str) -> date:
    return datetime.strptime(text.strip(), "%d-%b-%Y").date()


def parse_holidays(payload: dict, year: int) -> list[Holiday]:
    """Cash-market (CM) trading holidays of `year`."""
    out = []
    for item in payload.get("CM", []):
        d = _nse_date(item["tradingDate"])
        if d.year == year:
            out.append(Holiday("NSE", d, item.get("description", "")))
    return out


def parse_purpose(purpose: str) -> tuple[str, float, float] | None:
    lowered = purpose.lower()
    if "split" in lowered or "sub-division" in lowered:
        m = _SPLIT_RE.search(purpose)
        if m:
            return "SPLIT", float(m.group(1)), float(m.group(2))
    m = _BONUS_RE.search(purpose)
    if m:
        return "BONUS", float(m.group(1)), float(m.group(2))
    return None


def parse_corporate_actions(payload: list[dict]) -> list[CorporateAction]:
    out = []
    for item in payload:
        subject = item.get("subject") or ""
        parsed = parse_purpose(subject)
        if parsed is None:
            continue
        try:
            ex_date = _nse_date(item["exDate"])
        except (KeyError, ValueError):
            continue  # no usable ex-date (e.g. "-")
        kind, a, b = parsed
        out.append(CorporateAction(
            symbol=item["symbol"], ex_date=ex_date, action_type=kind,
            ratio_from=a, ratio_to=b, price_factor=price_factor(kind, a, b), raw_purpose=subject,
        ))
    return out


class NseCalendarProvider:
    def __init__(self, http: NseHttpClient):
        self._http = http

    def fetch_holidays(self, year: int) -> list[Holiday]:
        return parse_holidays(self._http.get_api_json(HOLIDAYS_API, {"type": "trading"}), year)


class NseCorporateActionProvider:
    def __init__(self, http: NseHttpClient):
        self._http = http

    def fetch_actions(self, start: date, end: date) -> list[CorporateAction]:
        payload = self._http.get_api_json(CORP_ACTIONS_API, {
            "index": "equities",
            "from_date": start.strftime("%d-%m-%Y"),
            "to_date": end.strftime("%d-%m-%Y"),
        })
        return parse_corporate_actions(payload)
