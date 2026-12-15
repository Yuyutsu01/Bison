"""Ingestion service and CLI: pulls instruments, calendar, actions, candles and F&O bhavcopy."""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from datetime import date, datetime, timedelta
from typing import Awaitable, Callable, Optional

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.models import CandleSeriesModel, IngestionRunModel, InstrumentModel
from app.domains.market_data.clock import MARKET_CLOSE, ist_now, seconds_until
from app.domains.market_data.providers import ProviderRegistry
from app.domains.market_data.providers.nse import parse_nifty50_symbols
from app.domains.market_data.providers.nse_http import NIFTY50_LIST
from app.domains.market_data.reference import seed_reference_instruments
from app.domains.market_data.repository import MarketDataRepository

logger = logging.getLogger("bison.ingest")

INDEX_SYMBOLS = ["NIFTY", "BANKNIFTY", "FINNIFTY"]
DEFAULT_TIMEFRAMES = ["5m", "15m", "1h", "1d"]
DEFAULT_FO_UNDERLYINGS = {"NIFTY", "BANKNIFTY", "FINNIFTY"}
DAILY_HISTORY = timedelta(days=3650)
BHAVCOPY_SOURCE = "nse_bhavcopy"


class DailyIngestError(RuntimeError):
    """Raised after every daily step ran when one or more of them failed."""

    def __init__(self, results: dict[str, int], failures: dict[str, str]):
        self.results, self.failures = results, failures
        super().__init__(
            f"{len(failures)} daily step(s) failed: "
            + "; ".join(f"{k}: {v}" for k, v in failures.items())
        )


def daily_summary(results: dict[str, int], failures: dict[str, str]) -> str:
    steps = list(results) + [k for k in failures if k not in results]
    parts = [f"{k}={'FAILED' if k in failures else results[k]}" for k in steps]
    return "daily: " + ", ".join(parts + [f"failed={len(failures)}"])


class IngestionService:
    def __init__(
        self,
        session_factory: async_sessionmaker,
        registry: ProviderRegistry,
        nifty50_fetcher: Optional[Callable[[], list[str]]] = None,
        now: Callable[[], datetime] = ist_now,
    ):
        self._sf = session_factory
        self._registry = registry
        self._nifty50_fetcher = nifty50_fetcher
        self._now = now  # naive IST wall clock

    # ---- run bookkeeping ----------------------------------------------
    async def _start_run(
        self, provider: str, data_type: str, symbols=None,
        start: Optional[datetime] = None, end: Optional[datetime] = None,
    ) -> str:
        async with self._sf() as s:
            run = IngestionRunModel(
                provider=provider, data_type=data_type, symbols=symbols,
                range_start=start, range_end=end, status="RUNNING",
            )
            s.add(run)
            await s.commit()
            return run.id

    async def _finish_run(
        self, run_id: str, status: str, rows: int = 0, error: Optional[str] = None
    ) -> None:
        async with self._sf() as s:
            run = await s.get(IngestionRunModel, run_id)
            run.status, run.rows_written, run.error_message = status, rows, error
            run.finished_at = datetime.utcnow()
            await s.commit()

    async def _tracked(
        self, provider: str, data_type: str, work: Callable[[], Awaitable[int]],
        symbols=None, start=None, end=None,
    ) -> int:
        run_id = await self._start_run(provider, data_type, symbols, start, end)
        try:
            rows = await work()
        except Exception as exc:
            await self._finish_run(run_id, "FAILED", error=f"{type(exc).__name__}: {exc}")
            raise
        await self._finish_run(run_id, "COMPLETED", rows)
        return rows

    # ---- instruments ----------------------------------------------------
    async def ingest_instruments(self) -> int:
        async def work() -> int:
            records = await asyncio.to_thread(self._registry.instruments.fetch_instruments)
            async with self._sf() as s:
                n = await MarketDataRepository(s).upsert_instruments(records)
                await seed_reference_instruments(s)
            return n

        return await self._tracked("nse", "instruments", work)

    # ---- calendar -------------------------------------------------------
    async def ingest_calendar(self, year: int) -> int:
        async def work() -> int:
            holidays = await asyncio.to_thread(self._registry.calendar.fetch_holidays, year)
            async with self._sf() as s:
                return await MarketDataRepository(s).upsert_holidays(holidays)

        return await self._tracked("nse", "calendar", work)

    # ---- corporate actions ---------------------------------------------
    async def ingest_corporate_actions(self, start: date, end: date) -> int:
        async def work() -> int:
            actions = await asyncio.to_thread(
                self._registry.corporate_actions.fetch_actions, start, end
            )
            async with self._sf() as s:
                return await MarketDataRepository(s).upsert_corporate_actions(actions)

        return await self._tracked(
            "nse", "corporate_actions", work,
            start=datetime.combine(start, datetime.min.time()),
            end=datetime.combine(end, datetime.min.time()),
        )

    # ---- candles --------------------------------------------------------
    async def ingest_candles(
        self, symbols: list[str], timeframes: list[str],
        start: Optional[datetime] = None, end: Optional[datetime] = None,
        force: bool = False, incremental: bool = False,
    ) -> int:
        """`incremental` starts each series from its stored last_ts (used by the daily job)."""
        end_ts = end or self._now()
        failures: list[str] = []
        attempted = 0

        async def work() -> int:
            nonlocal attempted
            total = 0
            for symbol in symbols:
                for tf in timeframes:
                    attempted += 1
                    try:
                        total += await self._ingest_series(
                            symbol, tf, start, end_ts, force, incremental
                        )
                    except Exception as exc:
                        logger.warning("candles %s/%s failed: %s", symbol, tf, exc)
                        failures.append(f"{symbol}/{tf}: {type(exc).__name__}: {exc}")
            if attempted and len(failures) == attempted:
                raise RuntimeError("all series failed: " + "; ".join(failures))
            return total

        run_id = await self._start_run(
            "yahoo", "candles", {"symbols": symbols, "timeframes": timeframes}, start, end
        )
        try:
            total = await work()
        except Exception as exc:
            await self._finish_run(run_id, "FAILED", error=str(exc))
            raise
        await self._finish_run(
            run_id, "COMPLETED", total, "; ".join(failures) if failures else None
        )
        return total

    async def _ingest_series(
        self, symbol: str, tf: str, start: Optional[datetime], end: datetime,
        force: bool, incremental: bool,
    ) -> int:
        provider = self._registry.candles.get(tf)
        if provider is None:
            raise ValueError(f"No candle provider registered for timeframe {tf!r}")
        async with self._sf() as s:
            repo = MarketDataRepository(s)
            inst = await repo.resolve(symbol)
            series_start = start
            if series_start is None and incremental and not force:
                existing = await repo.series(inst.id, tf)
                if existing is not None and existing.last_ts is not None:
                    series_start = existing.last_ts
            if series_start is None:
                window = provider.max_history(tf)
                series_start = end - (window if window is not None else DAILY_HISTORY)
            df = await asyncio.to_thread(provider.fetch_candles, inst, tf, series_start, end)
            df = self._drop_open_session(df)
            if df is None or len(df) == 0:
                logger.info("candles %s/%s: provider returned no rows", symbol, tf)
                return 0  # never force-replace with an empty frame
            return await repo.upsert_candles(
                inst.id, tf, df, provider.name, provider.is_adjusted, force=force
            )

    def _drop_open_session(self, df: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
        """Before the 15:30 IST close, today's bars are still forming: never store them."""
        now = self._now()
        if df is None or len(df) == 0 or now.time() >= MARKET_CLOSE:
            return df
        days = pd.to_datetime(df["timestamp"]).dt.date
        return df[days != now.date()].reset_index(drop=True)

    # ---- F&O bhavcopy ---------------------------------------------------
    async def ingest_fo_bhavcopy(
        self, start: date, end: date, include_stock_fo: bool = False
    ) -> int:
        underlyings = None if include_stock_fo else set(DEFAULT_FO_UNDERLYINGS)

        async def work() -> int:
            total = 0
            day = start
            while day <= end:
                if day.weekday() < 5:
                    result = await asyncio.to_thread(
                        self._registry.fo_bhavcopy.fetch_day, day, underlyings
                    )
                    if result is None:
                        logger.info("fo-bhavcopy %s: no file, skipped", day)
                    else:
                        total += await self._write_fo_day(*result)
                day += timedelta(days=1)
            async with self._sf() as s:
                expired = await MarketDataRepository(s).deactivate_expired(self._now().date())
            if expired:
                logger.info("fo-bhavcopy: %d expired contracts marked inactive", expired)
            return total

        return await self._tracked(
            "nse", "fo_bhavcopy", work,
            start=datetime.combine(start, datetime.min.time()),
            end=datetime.combine(end, datetime.min.time()),
        )

    async def _write_fo_day(self, records, frames: dict[str, pd.DataFrame]) -> int:
        if not records:
            return 0
        written = 0
        async with self._sf() as s:
            repo = MarketDataRepository(s)
            await repo.upsert_instruments(records)
            symbols = [r.symbol for r in records]
            ids: dict[str, str] = {}
            for i in range(0, len(symbols), 500):
                rows = (await s.execute(
                    select(InstrumentModel.symbol, InstrumentModel.id).where(
                        InstrumentModel.exchange == "NSE",
                        InstrumentModel.symbol.in_(symbols[i:i + 500]),
                    )
                )).all()
                ids.update({sym: iid for sym, iid in rows})
            for symbol, frame in frames.items():
                written += await repo.upsert_candles(
                    ids[symbol], "1d", frame, BHAVCOPY_SOURCE, False
                )
        return written

    # ---- daily ----------------------------------------------------------
    async def default_symbols(self) -> list[str]:
        env = os.getenv("BISON_INGEST_SYMBOLS", "").strip()
        if env:
            return [s.strip() for s in env.split(",") if s.strip()]
        fetch = self._nifty50_fetcher or self._fetch_nifty50
        constituents = await asyncio.to_thread(fetch)
        return INDEX_SYMBOLS + [s for s in constituents if s not in INDEX_SYMBOLS]

    def _fetch_nifty50(self) -> list[str]:
        http = getattr(self._registry.instruments, "_http", None)
        data = http.get_archive(NIFTY50_LIST) if http is not None else None
        if data is None:
            raise RuntimeError("NIFTY 50 constituent list not available")
        return parse_nifty50_symbols(data)

    async def ingest_daily(self) -> dict[str, int]:
        """Run every step even if earlier ones fail; raise DailyIngestError at the end if any did."""
        today = self._now().date()
        out: dict[str, int] = {}
        failures: dict[str, str] = {}

        async def step(name: str, work: Callable[[], Awaitable[int]]) -> None:
            try:
                out[name] = await work()
            except Exception as exc:
                logger.error("daily step %s failed: %s: %s", name, type(exc).__name__, exc,
                             exc_info=True)
                failures[name] = f"{type(exc).__name__}: {exc}"

        async def candles() -> int:
            try:
                symbols = await self.default_symbols()
            except Exception as exc:  # no candles run started yet: record one as FAILED
                run_id = await self._start_run("yahoo", "candles")
                await self._finish_run(run_id, "FAILED", error=f"{type(exc).__name__}: {exc}")
                raise
            return await self.ingest_candles(symbols, DEFAULT_TIMEFRAMES, incremental=True)

        async def fo_bhavcopy() -> int:
            async with self._sf() as s:
                last = (await s.execute(
                    select(func.max(CandleSeriesModel.last_ts)).where(
                        CandleSeriesModel.source == BHAVCOPY_SOURCE,
                        CandleSeriesModel.timeframe == "1d",
                    )
                )).scalar()
            fo_start = last.date() if last is not None else today - timedelta(days=30)
            return await self.ingest_fo_bhavcopy(fo_start, today)

        await step("instruments", self.ingest_instruments)
        await step("calendar", lambda: self.ingest_calendar(today.year))
        await step("corporate_actions", lambda: self.ingest_corporate_actions(
            today - timedelta(days=30), today))
        await step("candles", candles)
        await step("fo_bhavcopy", fo_bhavcopy)
        if failures:
            raise DailyIngestError(out, failures)
        return out


# ---- CLI ----------------------------------------------------------------
def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.domains.market_data.ingest")
    p.add_argument(
        "command",
        choices=[
            "instruments", "calendar", "corporate-actions", "candles", "fo-bhavcopy", "daily",
            "wait-until",
        ],
    )
    p.add_argument("at", nargs="?", default="18:30", help="HH:MM IST, for wait-until")
    p.add_argument("--year", type=int)
    p.add_argument("--from", dest="start", type=date.fromisoformat)
    p.add_argument("--to", dest="end", type=date.fromisoformat)
    p.add_argument("--symbols")
    p.add_argument("--timeframes", default=",".join(DEFAULT_TIMEFRAMES))
    p.add_argument("--force", action="store_true")
    p.add_argument("--include-stock-fo", action="store_true")
    return p


def _csv(value: Optional[str]) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


async def run_command(service: IngestionService, args: argparse.Namespace) -> str:
    cmd = args.command
    today = ist_now().date()
    if cmd == "instruments":
        return f"instruments: {await service.ingest_instruments()} upserted"
    if cmd == "calendar":
        year = args.year or today.year
        return f"calendar {year}: {await service.ingest_calendar(year)} holidays"
    if cmd == "corporate-actions":
        start, end = args.start or today - timedelta(days=30), args.end or today
        n = await service.ingest_corporate_actions(start, end)
        return f"corporate-actions {start}..{end}: {n} actions"
    if cmd == "candles":
        symbols = _csv(args.symbols) or await service.default_symbols()
        tfs = _csv(args.timeframes)
        start = datetime.combine(args.start, datetime.min.time()) if args.start else None
        end = datetime.combine(args.end, datetime.max.time()).replace(microsecond=0) if args.end else None
        n = await service.ingest_candles(symbols, tfs, start, end, force=args.force)
        return f"candles: {n} rows written for {len(symbols)} symbols x {','.join(tfs)}"
    if cmd == "fo-bhavcopy":
        start, end = args.start or today, args.end or today
        n = await service.ingest_fo_bhavcopy(start, end, args.include_stock_fo)
        return f"fo-bhavcopy {start}..{end}: {n} rows written"
    return daily_summary(await service.ingest_daily(), {})


async def execute(service: IngestionService, args: argparse.Namespace) -> int:
    """Run one command, print its summary line; exit code 1 on any (partial) failure."""
    try:
        print(await run_command(service, args), flush=True)
        return 0
    except DailyIngestError as exc:
        print(daily_summary(exc.results, exc.failures), flush=True)
        print(f"{args.command} FAILED: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"{args.command} FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


async def _main(argv: Optional[list[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "wait-until":
        delay = seconds_until(args.at)
        print(f"wait-until: sleeping {delay:.0f}s until {args.at} Asia/Kolkata", flush=True)
        await asyncio.sleep(delay)
        return 0
    from app.db.base import Base
    import app.db.models  # noqa: F401
    from app.db.session import AsyncSessionLocal, async_engine
    from app.db.timescale import ensure_timescale
    from app.domains.market_data.providers import default_registry

    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await ensure_timescale(conn)
    service = IngestionService(AsyncSessionLocal, default_registry())
    try:
        return await execute(service, args)
    finally:
        await async_engine.dispose()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    sys.exit(asyncio.run(_main()))


if __name__ == "__main__":
    main()
