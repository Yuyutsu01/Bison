"""Polite HTTP client for NSE archives and the www.nseindia.com JSON API."""

from __future__ import annotations

import time
from typing import Any, Callable, Optional

import httpx

ARCHIVES_BASE = "https://nsearchives.nseindia.com"
API_BASE = "https://www.nseindia.com"

EQUITY_LIST = "/content/equities/EQUITY_L.csv"
NIFTY50_LIST = "/content/indices/ind_nifty50list.csv"
FO_BHAVCOPY = "/content/fo/BhavCopy_NSE_FO_0_0_0_{yyyymmdd}_F_0000.csv.zip"
HOLIDAYS_API = "/api/holiday-master"
CORP_ACTIONS_API = "/api/corporates-corporateActions"

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/json,text/csv,application/zip,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}
_BACKOFF_SECONDS = (1, 2, 4)


class NseHttpClient:
    def __init__(
        self,
        client: Optional[httpx.Client] = None,
        min_interval: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
    ):
        # NSE redirects www.nseindia.com to another host, so follow redirects.
        self._client = client or httpx.Client(
            headers=_HEADERS, timeout=30.0, follow_redirects=True
        )
        self._min_interval = min_interval
        self._sleep = sleep
        self._last_request = 0.0
        self._primed = False

    def _request(self, url: str, params: Optional[dict] = None) -> httpx.Response:
        last_exc: Optional[Exception] = None
        for attempt in range(len(_BACKOFF_SECONDS) + 1):
            wait = self._min_interval - (time.monotonic() - self._last_request)
            if wait > 0:
                self._sleep(wait)
            self._last_request = time.monotonic()
            try:
                resp = self._client.get(url, params=params, headers=_HEADERS)
                if resp.status_code < 500:
                    return resp
                last_exc = httpx.HTTPStatusError(
                    f"{resp.status_code} from {url}", request=resp.request, response=resp
                )
            except httpx.TransportError as exc:  # timeouts, connection resets, protocol errors
                last_exc = exc
            if attempt < len(_BACKOFF_SECONDS):
                self._sleep(_BACKOFF_SECONDS[attempt])
        raise last_exc  # type: ignore[misc]

    def get_archive(self, path: str) -> Optional[bytes]:
        """Bytes of an archive file, or None on 404 (holiday / not published yet)."""
        resp = self._request(ARCHIVES_BASE + path)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.content

    def _prime(self) -> None:
        if not self._primed:
            # The home page may answer 403 to scripts; the cookies it sets are what we want.
            self._request(API_BASE + "/")
            self._primed = True

    def get_api_json(self, path: str, params: dict) -> Any:
        self._prime()
        resp = self._request(API_BASE + path, params=params)
        resp.raise_for_status()
        return resp.json()
