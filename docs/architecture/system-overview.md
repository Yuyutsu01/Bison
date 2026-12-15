# System Architecture Overview

## Architecture Goals

1. **Separation of Concerns**: Decouple strategy definitions, market data streaming, simulation execution, and UI visualization.
2. **Deterministic Backtesting Engine**: Completely isolated from database models, web framework dependencies, and frontend state.
3. **Asynchronous Execution**: Long-running simulations run in worker threads/processes decoupled from the REST API request-response loop.

## Monorepo Layout

- `apps/web`: Frontend application (Next.js 14, React Flow, Tailwind CSS, Recharts).
- `apps/api`: Backend application (FastAPI, SQLAlchemy 2.0, Alembic, Celery/Arq worker, Backtesting Engine).
- `data/fixtures`: Deterministic sample datasets for Indian indices, used in fixture mode (offline tests, SQLite dev).
- `infra/docker`: Infrastructure configurations.

## Market Data Layer

```
NSE archives/API ─┐                         ┌─> instrument routes (search, coverage, candles)
Yahoo (yfinance) ─┴─> ingestion service ─> TimescaleDB ─> async read service ─┤
   (providers)        (CLI / daily job)   (candles,       (symbol resolution,   └─> backtest worker
                                           candle_series,  adjustment, calendar-
                                           holidays, ...)  aware quality, hash)
```

- `app/domains/market_data/providers`: one module per free source behind provider protocols (NSE instruments, bhavcopy, holidays, corporate actions; Yahoo candles).
- `ingest.py`: the ingestion service and CLI. Upserts are idempotent, each (instrument, timeframe) series has a single source recorded in `candle_series`, and every run is logged in `ingestion_runs`.
- `repository.py`: dialect-aware upserts, so tests run on SQLite and production on Postgres/Timescale. Timestamps are stored as naive IST wall-clock with the bar open time.
- `service.py`: the async read path used by the backtest worker and the instrument routes. It resolves symbol aliases, applies split/bonus adjustment to unadjusted series only (Yahoo series are pre-adjusted), checks quality against the NSE trading calendar, and hashes the exact frame used.
- The backtest `run_identity` includes the dataset hash, so re-ingesting corrected data changes the next run's identity but not its `config_identity`. Results carry data provenance (source, range, adjusted/raw, missing bars).
- `BISON_MARKET_DATA=fixtures` keeps the old CSV loader for offline tests and no-Docker development; there is no silent fallback for unknown symbols or empty ranges.
