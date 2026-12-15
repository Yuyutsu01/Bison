# Bison – Indian Algorithmic Trading Platform

[![Build & Test](https://github.com/Yuyutsu01/Bison/actions/workflows/ci.yml/badge.svg)](https://github.com/Yuyutsu01/Bison/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Next.js 14](https://img.shields.io/badge/Next.js-14-black)](https://nextjs.org/)

**Bison** is an algorithmic trading platform built for Indian markets: NIFTY, BANKNIFTY, FINNIFTY and NSE equities. You design rule-based strategies in a visual builder and backtest them on real NSE data. The backtester is event-driven with no look-ahead, and every run is charged the full Indian cost stack (brokerage, STT, exchange fees, SEBI fees, stamp duty, GST).

> **Status:** prototype built to production standards. Backtesting on real market data works end to end. Paper trading, broker integration, options and live trading are not built yet; see [Roadmap](#roadmap).

---

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Market data](#market-data)
- [Configuration](#configuration)
- [Testing](#testing)
- [Upgrading an existing database](#upgrading-an-existing-database)
- [Repository structure](#repository-structure)
- [Roadmap](#roadmap)
- [Disclaimer](#disclaimer)

---

## Features

### Strategy building
- **Visual strategy builder:** entry and exit rules from templates, live validation, and versioned saves.
- **Strategy DSL:** a formal JSON spec validated with Pydantic. Rules are condition trees combined with `AND`, `OR` and `NOT`, using comparison and crossover operators.
- **Indicators:** SMA, EMA, RSI, MACD (line, signal, histogram), Bollinger Bands (upper, middle, lower) and ATR. Each has warm-up protection.
- **Timeframes:** 5m, 15m, 1h and 1d.

### Backtesting
- **Event-driven simulation with no look-ahead.** Orders fill at the next bar's open (`NEXT_BAR_OPEN`).
- **Order domain:** a typed state machine (`CREATED → PENDING → FILLED`) with tick-size normalisation and idempotency protection.
- **Slippage models:** zero, fixed points, or percentage.
- **Portfolio accounting:** weighted-average entry price and realised and unrealised P&L.
- **Position sizing:** fixed quantity, fixed capital, or percent of capital.
- **Risk controls:** stop loss, target, trailing stop, max holding bars, end-of-day exit and max positions. Intrabar conflicts and price gaps follow defined rules.
- **Indian transaction costs:** brokerage, STT, exchange turnover fees, SEBI fees, stamp duty and 18% GST. Cost profiles are versioned with effective dates, and the costs feed into net P&L.
- **Job orchestration:** runs go `QUEUED → RUNNING → COMPLETED/FAILED/CANCELLED`, with live progress and cancellation.
- **Reproducible runs:**
  - Each run gets a *config identity* at submission, used to block duplicate runs.
  - Each run also gets a *run identity*: a SHA-256 hash of the configuration plus the exact candles used.
  - Re-running on unchanged data gives the same identity. Changed data gives a new one.

### Market data
- **Real NSE data from free sources:** instruments, F&O contracts and lot sizes, candles, trading holidays, and splits and bonuses.
- **Storage and providers:** data is stored in TimescaleDB and loaded through swappable providers. See [Market data](#market-data).
- **Date ranges:** each backtest takes a start and end date. The report records the data source, the range, whether prices are adjusted, and any missing bars.

### Web app
- Dark, animated UI (Next.js 14, Tailwind, Framer Motion): a landing page, a dashboard and the strategy builder with instrument search.
- A backtest library and a run dialog whose date range is prefilled from the data available.
- **Results report:**
  - equity and drawdown curves
  - a price chart with fill markers
  - per-trade P&L and a cost breakdown
  - order, fill and risk ledgers
  - a trade inspector
  - CSV export
- A cost-profile explorer with a round-trip calculator.

---

## Architecture

```mermaid
graph TD
    Web[Next.js web app] -->|REST + JWT| API[FastAPI]
    API --> DB[(PostgreSQL + TimescaleDB)]
    API -->|background task| Worker[Backtest job runner]
    Worker -->|load_series| MD[Market data service]
    MD --> DB
    Worker --> Engine[Backtest engine]
    Engine --> Signals[Signal engine]
    Signals --> Orders[Order factory]
    Orders --> Exec[Execution simulator]
    Exec --> Portfolio[Portfolio + costs]
    Portfolio --> Risk[Risk engine]
    Risk -->|exit orders| Orders
    Worker -->|results, provenance| DB
    Ingest[Ingestion CLI / daily job] -->|NSE + Yahoo providers| DB
```

- **Job runner:** backtests run as FastAPI background tasks. The simulation itself runs in a worker thread. Redis is in `docker-compose.yml` but not used yet; a separate worker process is on the roadmap.
- **Market data:** the ingestion CLI fills the database. Backtests and the API read it through one service (`app/domains/market_data/service.py`). That service resolves symbols, applies split and bonus adjustment, checks quality against the trading calendar, and hashes the data used.

More detail is in [`docs/architecture/`](docs/architecture/).

---

## Quick start

### Prerequisites
- Docker and Docker Compose, for the full stack.
- Node.js 18+ and Python 3.11+, to run without Docker.

### With Docker (TimescaleDB, real data)

```bash
git clone https://github.com/Yuyutsu01/Bison.git
cd Bison
cp .env.example .env
docker-compose up --build -d        # TimescaleDB, Redis, API, web
make ingest-backfill                # download instruments, holidays and candles
```

- Web app: http://localhost:3000
- API docs (OpenAPI): http://localhost:8000/docs

Keep data current by starting the daily ingestion job, which runs at 18:30 IST:

```bash
docker-compose --profile ingest up -d
```

### Without Docker (SQLite, sample data)

```bash
# Backend
cd apps/api
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000    # creates bison.db and seeds cost profiles and reference instruments

# Frontend (second terminal)
cd apps/web
npm install
npm run dev                                   # http://localhost:3000
```

With SQLite the platform runs in **fixture mode**. Backtests use the synthetic 5-minute CSVs in `data/fixtures/`, which are aligned to NSE sessions and exist to exercise the engine. They are not real market data. You can regenerate them with `python data/generate_fixtures.py`.

Set `NEXT_PUBLIC_API_URL` if the API isn't at `http://localhost:8000/api/v1`. Set `CORS_ORIGINS` on the API if the web app is served from another origin.

---

## Market data

Only free sources are used for now. Each source sits behind a small provider interface (`app/domains/market_data/providers/`). Moving to a broker feed later, such as Zerodha Kite, means adding one provider class.

| Source | Provides | Limits |
|--------|----------|--------|
| NSE archives / API | Equity list, NIFTY 50 constituents, F&O bhavcopy (contracts, lot sizes, daily OHLC and OI), trading holidays, splits and bonuses | Bhavcopy is UDiFF format only, July 2024 onward. F&O backfill defaults to NIFTY, BANKNIFTY and FINNIFTY. Requests are rate-limited. |
| Yahoo Finance (`yfinance`) | Equity and index candles: 5m, 15m, 1h, 1d. Prices are already split-adjusted. | 5m and 15m go back about 60 days at most, and Yahoo often returns less. History grows as the daily job runs. 1h goes back about 2 years; 1d goes back many years. |

### How it behaves
- **One source per series.** Each instrument and timeframe has one owning source. Ingesting the same series from a different source is refused unless `--force` is passed, which replaces the whole series.
- **No silent fallback.** An unknown symbol, or a date range with no data, fails with a clear error that names the range available.
- **Symbol aliases.** `nifty`, `NIFTY 50`, `NIFTY50` and `^NSEI` all resolve to `NIFTY`. F&O contract symbols include the expiry day, for example `NIFTY29DEC2624000CE` or `NIFTY29DEC26FUT`.
- **Splits and bonuses** are applied when data is read. A bar that Yahoo had already adjusted is never adjusted again, and bars downloaded before an ex-date are corrected.
- **Missing bars** are counted against the NSE holiday calendar. A run fails only if there is no data in range, or if more than `BISON_MAX_MISSING_PCT` of the expected bars are missing. Smaller gaps appear as warnings in the report. Missing bars are counted only in years whose holiday calendar has been ingested.

### Ingestion commands

Run these from `apps/api`:

```bash
python -m app.domains.market_data.ingest instruments                 # equity list + lot sizes
python -m app.domains.market_data.ingest calendar --year 2026        # NSE trading holidays
python -m app.domains.market_data.ingest corporate-actions --from 2026-01-01 --to 2026-12-31
python -m app.domains.market_data.ingest candles --symbols NIFTY,RELIANCE --timeframes 5m,1d
python -m app.domains.market_data.ingest fo-bhavcopy --from 2026-12-01 --to 2026-12-14
python -m app.domains.market_data.ingest daily                       # everything since the last run
```

- `make ingest-backfill` runs instruments, calendar and candles. `make ingest-daily` runs the daily job.
- Re-running a command never creates duplicates. Each run is logged in the `ingestion_runs` table.
- **The daily job:**
  - Each step runs even if an earlier one fails. The summary line ends with `failed=N`, and the command exits non-zero when anything failed.
  - All dates are in IST. A run before the 15:30 IST close doesn't store bars from the session still in progress.
- **Scheduling without Docker:** use cron in IST.

  ```cron
  CRON_TZ=Asia/Kolkata
  30 18 * * 1-5 cd /path/to/Bison/apps/api && python -m app.domains.market_data.ingest daily
  ```

---

## Configuration

Environment variables (see `.env.example`):

| Variable | Purpose | Default |
|----------|---------|---------|
| `DATABASE_URL` | Database connection | `sqlite+aiosqlite:///./bison.db` |
| `SECRET_KEY` | JWT signing key. **Change this in any shared deployment.** | development value |
| `CORS_ORIGINS` | Allowed web origins | `http://localhost:3000,http://127.0.0.1:3000` |
| `NEXT_PUBLIC_API_URL` | API base URL for the web app | `http://localhost:8000/api/v1` |
| `BISON_MARKET_DATA` | `db` (TimescaleDB) or `fixtures` (sample CSVs) | `fixtures` when `DATABASE_URL` is SQLite, otherwise `db` |
| `BISON_MAX_MISSING_PCT` | Missing-bar share above which a backtest fails | `20` |
| `BISON_INGEST_SYMBOLS` | Comma-separated symbols for the daily job | indices plus NIFTY 50 constituents |

---

## Testing

```bash
cd apps/api && python -m pytest tests/      # backend: 210 tests, 13 skip without TEST_DATABASE_URL
cd apps/web && npm test                     # frontend unit tests (vitest)
```

The skipped tests run against Postgres and TimescaleDB. To run them, point `TEST_DATABASE_URL` at a TimescaleDB instance:

```bash
TEST_DATABASE_URL=postgresql+asyncpg://bison_user:bison_password@localhost:5432/bison_db python -m pytest tests/
```

**CI** (`.github/workflows/ci.yml`) runs the backend suite against a TimescaleDB service. It also runs an Alembic `upgrade head → downgrade base → upgrade head` round trip, and runs the web tests and production build. All tests are offline: the NSE and Yahoo providers are tested against recorded sample responses.

---

## Upgrading an existing database

The market data layer changed the shape of the `instruments` table. Startup `create_all` only creates missing tables and never alters existing ones. A database created before this change therefore fails at startup, and the API logs an error that points here.

- **Schema source of truth:** Alembic (`apps/api/migrations`) for Postgres and production. Startup `create_all` only bootstraps fresh development databases.
- **SQLite dev:** delete `apps/api/bison.db` and restart the API. It is recreated and reseeded.
- **Postgres created by an older startup `create_all`** (no `alembic_version` table): from `apps/api`, with `DATABASE_URL` pointing at it, run

  ```bash
  alembic stamp 006_backtest_orchestration && alembic upgrade head
  ```

  A Postgres database already managed by Alembic only needs `alembic upgrade head`.

---

## Repository structure

```text
Bison/
├── apps/
│   ├── api/                      # FastAPI backend
│   │   ├── app/domains/
│   │   │   ├── market_data/      # providers, ingestion CLI, repository, read service
│   │   │   ├── backtesting/      # engine, orchestration, routes
│   │   │   ├── strategies/       # DSL schemas + validator
│   │   │   ├── indicators/ signals/ orders/ execution/
│   │   │   ├── portfolio/ risk/ costs/ instruments/ jobs/ auth/
│   │   ├── migrations/           # Alembic
│   │   └── tests/                # unit + integration (offline)
│   └── web/                      # Next.js 14 frontend
├── data/                         # synthetic fixtures + generator
├── docs/
│   ├── architecture/             # engine, costs, risk, jobs, system overview
│   ├── superpowers/              # design specs and implementation plans
│   └── product/ iterations/ decisions/
├── docker-compose.yml            # TimescaleDB, Redis, API, web, optional ingest job
└── Makefile
```

---

## Roadmap

| Area | Status |
|------|--------|
| Strategy builder, indicators, signals | ✅ Done |
| Backtest engine, execution simulator, portfolio, risk | ✅ Done |
| Indian transaction cost engine | ✅ Done |
| Backtest orchestration and reproducible run identity | ✅ Done |
| Real market data (free sources, TimescaleDB) | ✅ Done |
| Paper trading (live bars, strategy runner, simulated orders) | ⏳ Next |
| Broker integration (Zerodha Kite, Dhan, Angel One); broker data feed | Planned |
| Options engine (multi-leg, strike selection, Greeks, margin) | Planned |
| Live trading and risk controls (kill switch, loss limits, scheduled square-off) | Planned |
| Production hardening (separate worker, refresh tokens, rate limiting, 2FA, monitoring) | Planned |
| Scheduled deployments, alerts, more indicators, optimisation, marketplace | Planned |

Known follow-ups from the market data work are in [`docs/superpowers/plans/2026-12-15-market-data-layer-followups.md`](docs/superpowers/plans/2026-12-15-market-data-layer-followups.md).

---

## Disclaimer

This platform is for education, research and backtesting only. Past performance does not guarantee future results. Algorithmic trading carries a substantial risk of loss. Use proper risk management before risking real capital.
