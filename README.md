# Bison – Production-Grade Indian Algorithmic Trading Platform

[![Build & Test](https://github.com/yuyutsu01/Bison/actions/workflows/ci.yml/badge.svg)](https://github.com/yuyutsu01/Bison/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Next.js 14](https://img.shields.io/badge/Next.js-14-black)](https://nextjs.org/)

**Bison** is a production-grade algorithmic trading platform built specifically for Indian market traders (NIFTY, BANKNIFTY, and NSE/BSE Equities). It provides an extensible, event-driven, zero look-ahead bias backtesting engine paired with a modern visual rule builder, order & execution simulator, portfolio accounting engine, risk management controls, and quantitative analytics dashboard.

---

## Core Platform Capabilities

1. **Foundation & Infrastructure**: Monorepo infrastructure, Next.js frontend, FastAPI backend, PostgreSQL, Redis, worker infrastructure, Docker Compose, CI pipeline.
2. **Instruments & Market Data**: Instrument model, NSE instruments, NIFTY/BANKNIFTY fixtures, CSV ingestion, data validation, missing candle detection, OHLCV normalization.
3. **Strategy DSL**: Formal JSON strategy specification schema, entry/exit condition tree, Pydantic validation models.
4. **Indicator Engine**: SMA, EMA, RSI, MACD, Bollinger Bands, ATR calculations with warm-up protection and numerical tests.
5. **Signal Engine**: Deterministic signal generation (`BUY`, `SELL`, `EXIT`), logical condition tree evaluation (`AND`, `OR`, `NOT`), and crossover detection.
6. **Order & Execution Simulator**: Strongly typed Order domain, state machine lifecycle (`CREATED` -> `PENDING` -> `FILLED`), `NEXT_BAR_OPEN` execution policy, slippage models (`Zero`, `FixedPoints`, `Percentage`), tick size normalization, idempotency protection, and REST API endpoints.
7. **Portfolio & Risk Engine**: Execution-driven portfolio state machine, weighted average entry price accounting, realized/unrealized P&L tracking, position sizing engine (`FixedQuantity`, `FixedCapital`, `PercentCapital`), risk controls (`StopLoss`, `Target`, `TrailingStop`, `MaxHoldingBars`, `EODExit`, `MaxPositions`), intrabar conflict policy, gap execution rules, ORM persistence, and REST endpoints.
8. **Indian Transaction Cost & Charges Engine**: Modular, versioned, effective-dated Indian transaction cost engine calculating Brokerage, STT, Exchange Turnover Fees, SEBI Fees, Stamp Duty, and 18% GST (on taxable base), integrated into Portfolio net cash accounting & P&L with full DB persistence, REST endpoints, and UI dashboard.
9. **Backtest Orchestration & Job Execution Engine**: Production-grade asynchronous simulation orchestration, deterministic SHA-256 run identity hashing, lifecycle state machine (`CREATED` -> `QUEUED` -> `RUNNING` -> `COMPLETED`/`FAILED`/`CANCELLED`), live progress tracking, responsive cancellation tokens, retry policies for transient faults, atomic database persistence, and dashboard integration.
10. **Strategy Exits, Sessions & Datasets**: Signal-driven exit rule groups, Bollinger Band (upper/middle/lower) and MACD (line/signal/histogram) operands, intraday square-off on the session's final bar, timeframe resampling (5m / 15m / 1h / 1d), per-instrument datasets for all 8 listed symbols, and timeframe-correct Sharpe annualisation.
11. **Web Application**: Animated dark UI (Next.js 14 + Tailwind + Framer Motion) with a landing page, personal dashboard, visual strategy builder (templates, live validation, versioned saves), backtest library, results report (equity & drawdown, price chart with fill markers, per-trade P&L, cost breakdown, orders/fills/risk ledgers, trade inspector, authenticated CSV export) and a cost-profile explorer with a round-trip calculator.

---

##  System Architecture

```mermaid
graph TD
    Client[Next.js 14 Web Frontend] -->|REST API / JWT| API[FastAPI Gateway]
    API -->|Auth & CRUD| DB[(PostgreSQL Database)]
    API -->|Enqueue Jobs| Queue[Redis Queue]
    Worker[Async Worker] -->|Fetch Jobs| Queue
    Worker -->|Run Engine| Engine[Pure Backtesting Engine]
    Engine -->|Signals| Signals[Signal Engine]
    Signals -->|Orders| Factory[Order Factory]
    Factory -->|Executes| ExecSim[Execution Simulator]
    ExecSim -->|Fills| Portfolio[Portfolio Service]
    Portfolio -->|Revalues| Risk[Risk Engine]
    Risk -->|Exit Orders| Factory
    Portfolio -->|Persist State| DB
    API -->|Poll Status / Results| Client
```

---

## Quick Start (Local Setup)

### Prerequisites
- Docker & Docker Compose
- Node.js 18+ & Python 3.11+ (if running without Docker)

### Running via Docker Compose
```bash
# 1. Clone repository
git clone https://github.com/yuyutsu01/Bison.git
cd Bison

# 2. Setup environment variables
cp .env.example .env

# 3. Launch full stack (PostgreSQL, Redis, API with in-process job runner, Web)
docker-compose up --build
```

Access services:
- **Web App**: `http://localhost:3000`
- **FastAPI OpenAPI Docs**: `http://localhost:8000/docs`

---

## Local Development (without Docker)

```bash
# Backend (SQLite by default: no Postgres needed)
cd apps/api
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000     # seeds default NSE cost profiles on startup

# Frontend (in a second terminal)
cd apps/web
npm install
npm run dev                                    # http://localhost:3000
```

Set `NEXT_PUBLIC_API_URL` if the API is not on `http://localhost:8000/api/v1`, and `CORS_ORIGINS` on the API if the web app is served from another origin.

### Upgrading an existing database

The market-data layer reshapes the `instruments` table. Startup `create_all` only creates missing tables and never alters existing ones, so a database created before this change fails at startup (the API logs an error naming this section).

- **Authoritative schema path:** Alembic (`apps/api/migrations`) for Postgres and production. Startup `create_all` exists only to bootstrap fresh development databases.
- **SQLite dev:** delete `apps/api/bison.db` and restart the API; it is recreated and reseeded.
- **Postgres created by an older startup `create_all`** (no `alembic_version` table): from `apps/api`, with `DATABASE_URL` pointing at it, run

  ```bash
  alembic stamp 006_backtest_orchestration && alembic upgrade head
  ```

  A Postgres database already managed by Alembic only needs `alembic upgrade head`.

### Tests

```bash
cd apps/api && python -m pytest tests/        # backend suite (210 tests; 13 skip without TEST_DATABASE_URL)
cd apps/web && npm test                       # frontend unit tests (vitest)
```

### Market data

Bison reads real NSE data from TimescaleDB (instruments, F&O contracts, candles, holidays, splits/bonuses) through swappable providers. Only free sources are used:

| Source | Provides | Limits |
|--------|----------|--------|
| NSE archives / API | Instrument list, F&O bhavcopy (UDiFF format, July 2024 onward), holidays, corporate actions | Polite rate limiting; F&O backfill defaults to NIFTY, BANKNIFTY, FINNIFTY (`--include-stock-fo` adds stock F&O) |
| Yahoo Finance (`yfinance`) | Equity and index candles (already split-adjusted) | 5m history reaches about 60 days at most (Yahoo often returns less) but grows with each daily run; 1d goes back years |

Each (instrument, timeframe) series has one source. Ingesting from a different source is refused unless `--force` is passed, which replaces the whole series. A run fails only when there is no data in range or when more than `BISON_MAX_MISSING_PCT` of expected bars are missing; smaller gaps are reported as warnings in the backtest report. Missing bars are counted only in years whose NSE holiday calendar has been ingested (`ingest calendar --year YYYY`); other years are excluded and the report says so.

Configuration (environment):

- `BISON_MARKET_DATA`: `db` or `fixtures`. Defaults to `fixtures` when `DATABASE_URL` starts with `sqlite`, otherwise `db`.
- `BISON_MAX_MISSING_PCT`: maximum share of missing bars before a run fails (default `20`).
- `BISON_INGEST_SYMBOLS`: comma-separated symbols for the daily job (default: the indices plus NIFTY 50 constituents).

Ingestion commands (run from `apps/api`):

```bash
python -m app.domains.market_data.ingest instruments
python -m app.domains.market_data.ingest calendar
python -m app.domains.market_data.ingest corporate-actions
python -m app.domains.market_data.ingest candles --symbols NIFTY,RELIANCE --timeframes 5m,1d
python -m app.domains.market_data.ingest fo-bhavcopy --from 2026-10-01 --to 2026-10-31
python -m app.domains.market_data.ingest daily
```

`make ingest-backfill` runs instruments, calendar and candles; `make ingest-daily` runs the daily job. With Docker, `docker-compose --profile ingest up -d` starts a container that runs the daily job at 18:30 Asia/Kolkata every day (`ingest wait-until 18:30` sleeps until the next 18:30 IST, whatever the host timezone). Without Docker, schedule it with cron in IST:

```cron
CRON_TZ=Asia/Kolkata
30 18 * * 1-5 cd /path/apps/api && python -m app.domains.market_data.ingest daily
```

Each daily step (instruments, calendar, corporate actions, candles, F&O bhavcopy) runs even if an earlier one fails; failures are recorded in `ingestion_runs`, the summary line ends with `failed=N`, and the command exits non-zero. All ingestion dates use IST. A run before the 15:30 IST close does not store bars of the still-open session.

Local SQLite development (no Docker) runs in fixture mode: backtests use the deterministic, NSE-session-aligned 5-minute CSVs in `data/fixtures/` (synthetic, for exercising the engine only). Regenerate them with `python data/generate_fixtures.py`. In fixture mode an unknown symbol or an out-of-range date still raises an error; there is no silent fallback.

In the web app, the strategy builder searches instruments by symbol or name, and the run-backtest dialog prefills the date range from stored coverage. The report shows the range, data source, adjusted/raw status and any missing bars. Equity series are pre-adjusted, so there is no adjusted/raw toggle yet.

---

##  Repository Structure

```text
Bison/
├── apps/
│   ├── api/            # FastAPI Python backend & backtesting engine
│   └── web/            # Next.js 14 TypeScript web frontend
├── docs/               # System architecture, iterations & decision records
├── data/               # Deterministic test fixtures & sample market data
├── infra/              # Dockerfiles & container configurations
├── docker-compose.yml
└── README.md
```

---

## ⚠️ Disclaimer

This platform is intended exclusively for educational, research, and backtesting purposes. Historical performance does not guarantee future results. Algorithmic trading involves substantial risk of loss. Always perform thorough risk management before deploying real capital.
