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

### Tests

```bash
cd apps/api && python -m pytest tests/        # backend suite (91 tests)
cd apps/web && npm test                       # frontend unit tests (vitest)
```

### Market data

Backtests run on deterministic, NSE-session-aligned 5-minute fixtures in `data/fixtures/` (20 sessions, 75 bars/session) for every instrument exposed by `/api/v1/instruments`. Coarser timeframes are resampled on the fly. Regenerate them byte-for-byte with:

```bash
python data/generate_fixtures.py
```

The data is synthetic and exists to exercise the engine; it is not historical market data.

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
