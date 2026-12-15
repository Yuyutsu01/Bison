"""Database access for market data with dialect-aware upserts (SQLite for tests, Postgres in prod)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Iterable, Optional

import pandas as pd
from sqlalchemy import case, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    CandleModel, CandleSeriesModel, CorporateActionModel, InstrumentAliasModel,
    InstrumentModel, TradingHolidayModel, generate_uuid,
)
from app.domains.market_data.types import (
    CorporateAction, Holiday, InstrumentNotFoundError, InstrumentRecord, SeriesOwnershipError,
)

BATCH_SIZE = 5000
_SQLITE_MAX_VARS = 30000
CANDLE_COLUMNS = ["timestamp", "open", "high", "low", "close", "volume", "oi"]


class MarketDataRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # ---- helpers -------------------------------------------------------
    def _insert(self, model):
        name = self.session.bind.dialect.name
        if name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        elif name == "sqlite":
            from sqlalchemy.dialects.sqlite import insert
        else:  # pragma: no cover
            raise NotImplementedError(f"Unsupported dialect '{name}'")
        return insert(model)

    async def _bulk_upsert(
        self, model, rows: list[dict], conflict_cols: list[str], update_cols: list[str]
    ) -> None:
        if not rows:
            return
        batch = max(1, min(BATCH_SIZE, _SQLITE_MAX_VARS // len(rows[0])))
        for i in range(0, len(rows), batch):
            stmt = self._insert(model).values(rows[i:i + batch])
            if update_cols:
                stmt = stmt.on_conflict_do_update(
                    index_elements=conflict_cols,
                    set_={c: getattr(stmt.excluded, c) for c in update_cols},
                )
            else:
                stmt = stmt.on_conflict_do_nothing(index_elements=conflict_cols)
            await self.session.execute(stmt)

    # ---- instruments ---------------------------------------------------
    async def upsert_instruments(self, records: list[InstrumentRecord]) -> int:
        # One row per (exchange, symbol), last wins: Postgres rejects a statement that
        # upserts the same conflict key twice (CardinalityViolation).
        records = list({(r.exchange, r.symbol.upper()): r for r in records}.values())
        if not records:
            return 0
        now = datetime.utcnow()
        rows = [
            {
                "id": generate_uuid(), "symbol": r.symbol.upper(), "exchange": r.exchange,
                "segment": r.segment, "name": r.name, "isin": r.isin,
                "underlying_symbol": r.underlying_symbol, "expiry": r.expiry,
                "strike": r.strike, "option_type": r.option_type, "lot_size": r.lot_size,
                "tick_size": r.tick_size, "is_active": True,
                "provider_tokens": dict(r.provider_tokens), "updated_at": now,
            }
            for r in records
        ]
        update_cols = [
            "segment", "name", "isin", "underlying_symbol", "expiry", "strike", "option_type",
            "lot_size", "tick_size", "is_active", "provider_tokens", "updated_at",
        ]
        await self._bulk_upsert(InstrumentModel, rows, ["exchange", "symbol"], update_cols)

        # Resolve ids (existing rows keep their original id) and upsert aliases.
        alias_rows: list[dict] = []
        for exchange in {r.exchange for r in records}:
            symbols = [r.symbol.upper() for r in records if r.exchange == exchange and r.aliases]
            if not symbols:
                continue
            ids = {
                sym: iid for sym, iid in (await self.session.execute(
                    select(InstrumentModel.symbol, InstrumentModel.id).where(
                        InstrumentModel.exchange == exchange,
                        InstrumentModel.symbol.in_(symbols),
                    )
                )).all()
            }
            for r in records:
                if r.exchange == exchange and r.symbol.upper() in ids:
                    for a in r.aliases:
                        alias_rows.append(
                            {"alias": a.upper(), "instrument_id": ids[r.symbol.upper()]}
                        )
        await self._bulk_upsert(InstrumentAliasModel, alias_rows, ["alias"], ["instrument_id"])
        await self.session.commit()
        return len(records)

    async def resolve(self, symbol: str) -> InstrumentModel:
        key = (symbol or "").strip().upper()
        inst = (await self.session.execute(
            select(InstrumentModel).where(InstrumentModel.symbol == key)
            .order_by(InstrumentModel.exchange).limit(1)
        )).scalars().first()
        if inst is None:
            inst = (await self.session.execute(
                select(InstrumentModel).join(
                    InstrumentAliasModel, InstrumentAliasModel.instrument_id == InstrumentModel.id
                ).where(InstrumentAliasModel.alias == key).limit(1)
            )).scalars().first()
        if inst is None:
            raise InstrumentNotFoundError(f"Unknown instrument symbol '{symbol}'.")
        return inst

    async def search_instruments(
        self, query: Optional[str], segment: Optional[str], limit: int,
        include_inactive: bool = False,
    ) -> list[InstrumentModel]:
        """Search by symbol/name. `segment` may be a comma-separated list (e.g. "EQ,INDEX").

        Order: INDEX/EQ before derivatives, then symbol-prefix matches (with a query)
        or INDEX before EQ (without), then symbol.
        """
        stmt = select(InstrumentModel)
        if not include_inactive:
            stmt = stmt.where(InstrumentModel.is_active.is_(True))
        segments = [s.strip().upper() for s in (segment or "").split(",") if s.strip()]
        if segments:
            stmt = stmt.where(InstrumentModel.segment.in_(segments))
        tier = case((InstrumentModel.segment.in_(["INDEX", "EQ"]), 0), else_=1)
        if query:
            q = f"%{query.strip().upper()}%"
            stmt = stmt.where(
                InstrumentModel.symbol.like(q) | func.upper(InstrumentModel.name).like(q)
            )
            prefix = f"{query.strip().upper()}%"
            second = case((InstrumentModel.symbol.like(prefix), 0), else_=1)
        else:
            second = case((InstrumentModel.segment == "INDEX", 0), else_=1)
        stmt = stmt.order_by(tier, second, InstrumentModel.symbol).limit(limit)
        return list((await self.session.execute(stmt)).scalars().all())

    async def deactivate_expired(self, today: date) -> int:
        """Mark F&O contracts that expired before `today` inactive; returns rows changed."""
        result = await self.session.execute(
            update(InstrumentModel).where(
                InstrumentModel.segment.in_(["FUT", "OPT"]),
                InstrumentModel.expiry.is_not(None),
                InstrumentModel.expiry < today,
                InstrumentModel.is_active.is_(True),
            ).values(is_active=False)
        )
        await self.session.commit()
        return result.rowcount or 0

    # ---- candles -------------------------------------------------------
    async def series(self, instrument_id: str, timeframe: str) -> Optional[CandleSeriesModel]:
        return (await self.session.execute(
            select(CandleSeriesModel).where(
                CandleSeriesModel.instrument_id == instrument_id,
                CandleSeriesModel.timeframe == timeframe,
            )
        )).scalars().first()

    async def coverage(self, instrument_id: str) -> list[CandleSeriesModel]:
        return list((await self.session.execute(
            select(CandleSeriesModel).where(CandleSeriesModel.instrument_id == instrument_id)
            .order_by(CandleSeriesModel.timeframe)
        )).scalars().all())

    async def upsert_candles(
        self, instrument_id: str, timeframe: str, df: pd.DataFrame, source: str,
        is_adjusted: bool, force: bool = False,
    ) -> int:
        """Insert or update bars; returns rows inserted or changed."""
        existing_series = await self.series(instrument_id, timeframe)
        if existing_series is not None and existing_series.source != source and not force:
            raise SeriesOwnershipError(
                f"Series {instrument_id}/{timeframe} is owned by '{existing_series.source}'; "
                f"refusing to ingest from '{source}' without force=True."
            )
        if force and existing_series is not None:
            await self.session.execute(delete(CandleModel).where(
                CandleModel.instrument_id == instrument_id, CandleModel.timeframe == timeframe,
            ))

        written = 0
        if df is not None and len(df):
            frame = df.copy()
            frame["timestamp"] = pd.to_datetime(frame["timestamp"])
            frame = frame.drop_duplicates("timestamp", keep="last").sort_values("timestamp")
            has_oi = "oi" in frame.columns
            lo, hi = frame["timestamp"].min().to_pydatetime(), frame["timestamp"].max().to_pydatetime()
            old = {
                r.ts: (r.open, r.high, r.low, r.close, r.volume, r.oi)
                for r in (await self.session.execute(
                    select(CandleModel).where(
                        CandleModel.instrument_id == instrument_id,
                        CandleModel.timeframe == timeframe,
                        CandleModel.ts >= lo, CandleModel.ts <= hi,
                    )
                )).scalars().all()
            }
            now = datetime.utcnow()
            rows: list[dict] = []
            for rec in frame.itertuples(index=False):
                ts = rec.timestamp.to_pydatetime()
                oi = getattr(rec, "oi", None) if has_oi else None
                oi = None if oi is None or pd.isna(oi) else float(oi)
                vals = (float(rec.open), float(rec.high), float(rec.low), float(rec.close),
                        float(rec.volume), oi)
                if old.get(ts) == vals:
                    continue
                rows.append({
                    "instrument_id": instrument_id, "timeframe": timeframe, "ts": ts,
                    "open": vals[0], "high": vals[1], "low": vals[2], "close": vals[3],
                    "volume": vals[4], "oi": vals[5], "source": source, "ingested_at": now,
                })
            await self._bulk_upsert(
                CandleModel, rows, ["instrument_id", "timeframe", "ts"],
                ["open", "high", "low", "close", "volume", "oi", "source", "ingested_at"],
            )
            written = len(rows)

        await self.session.flush()
        first_ts, last_ts, count = (await self.session.execute(
            select(func.min(CandleModel.ts), func.max(CandleModel.ts), func.count()).where(
                CandleModel.instrument_id == instrument_id, CandleModel.timeframe == timeframe,
            )
        )).one()
        await self._bulk_upsert(
            CandleSeriesModel,
            [{
                "instrument_id": instrument_id, "timeframe": timeframe, "source": source,
                "is_adjusted": is_adjusted, "first_ts": first_ts, "last_ts": last_ts,
                "row_count": count, "updated_at": datetime.utcnow(),
            }],
            ["instrument_id", "timeframe"],
            ["source", "is_adjusted", "first_ts", "last_ts", "row_count", "updated_at"],
        )
        await self.session.commit()
        return written

    async def read_candles(
        self, instrument_id: str, timeframe: str,
        start: Optional[datetime] = None, end: Optional[datetime] = None,
        include_ingested_at: bool = False,
    ) -> pd.DataFrame:
        """Bars in CANDLE_COLUMNS order; `include_ingested_at` appends the UTC fetch time."""
        cols = [
            CandleModel.ts, CandleModel.open, CandleModel.high, CandleModel.low,
            CandleModel.close, CandleModel.volume, CandleModel.oi,
        ]
        if include_ingested_at:
            cols.append(CandleModel.ingested_at)
        stmt = select(*cols).where(CandleModel.instrument_id == instrument_id, CandleModel.timeframe == timeframe)
        if start is not None:
            stmt = stmt.where(CandleModel.ts >= start)
        if end is not None:
            stmt = stmt.where(CandleModel.ts <= end)
        rows = (await self.session.execute(stmt.order_by(CandleModel.ts))).all()
        names = CANDLE_COLUMNS + (["ingested_at"] if include_ingested_at else [])
        df = pd.DataFrame(rows, columns=names)
        if include_ingested_at:
            df["ingested_at"] = pd.to_datetime(df["ingested_at"])
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        return df

    # ---- holidays ------------------------------------------------------
    async def upsert_holidays(self, holidays: Iterable[Holiday]) -> int:
        rows = [{"exchange": h.exchange, "date": h.date, "description": h.description}
                for h in holidays]
        await self._bulk_upsert(TradingHolidayModel, rows, ["exchange", "date"], ["description"])
        await self.session.commit()
        return len(rows)

    async def holidays(self, exchange: str, start: date, end: date) -> set[date]:
        return set((await self.session.execute(
            select(TradingHolidayModel.date).where(
                TradingHolidayModel.exchange == exchange,
                TradingHolidayModel.date >= start, TradingHolidayModel.date <= end,
            )
        )).scalars().all())

    async def holiday_years(self, exchange: str) -> set[int]:
        """Years with at least one stored holiday (i.e. a calendar was ingested)."""
        return {d.year for d in (await self.session.execute(
            select(TradingHolidayModel.date).where(TradingHolidayModel.exchange == exchange)
        )).scalars().all()}

    # ---- corporate actions --------------------------------------------
    async def upsert_corporate_actions(self, actions: Iterable[CorporateAction]) -> int:
        actions = list(actions)
        if not actions:
            return 0
        ids = {
            sym: iid for sym, iid in (await self.session.execute(
                select(InstrumentModel.symbol, InstrumentModel.id).where(
                    InstrumentModel.symbol.in_({a.symbol.upper() for a in actions})
                )
            )).all()
        }
        rows: dict[tuple, dict[str, Any]] = {}
        for a in actions:
            iid = ids.get(a.symbol.upper())
            if iid is None:
                continue
            rows[(iid, a.ex_date, a.action_type)] = {
                "id": generate_uuid(), "instrument_id": iid, "ex_date": a.ex_date,
                "action_type": a.action_type, "ratio_from": a.ratio_from,
                "ratio_to": a.ratio_to, "price_factor": a.price_factor,
                "raw_purpose": a.raw_purpose,
            }
        await self._bulk_upsert(
            CorporateActionModel, list(rows.values()),
            ["instrument_id", "ex_date", "action_type"],
            ["ratio_from", "ratio_to", "price_factor", "raw_purpose"],
        )
        await self.session.commit()
        return len(rows)

    async def corporate_actions(self, instrument_id: str) -> list[CorporateActionModel]:
        return list((await self.session.execute(
            select(CorporateActionModel).where(CorporateActionModel.instrument_id == instrument_id)
            .order_by(CorporateActionModel.ex_date)
        )).scalars().all())
