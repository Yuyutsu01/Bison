# Market Data Layer — Design

Date: 2026-12-15
Status: Draft, awaiting approval

## Intent

Bison's backtests currently run on synthetic CSV fixtures (8 symbols, 20 sessions of 5-minute bars). Results say nothing about real markets. This work replaces that with real Indian market data, stored in TimescaleDB and loaded through a provider interface. It is the foundation for paper trading, live trading and the options engine that come next.

Bison is at prototype stage, but it should be built like the production system. For now, use **free data sources only**. Once the product is complete, paid or broker sources (Zerodha Kite Connect and others) will replace the free ones. Swapping a source must mean writing one new provider class, not reworking storage, the loader or the engine.

## Goals

1. **Real candles.** Backtests run on real NSE OHLCV data for indices and equities.
2. **Instrument master.** A database-backed list of NSE instruments:
   - every NSE equity
   - the main indices (NIFTY 50, NIFTY BANK, NIFTY FIN SERVICE, plus the rest of the NSE index list where a free source has it)
   - F&O contracts with expiry, strike, option type and current lot size
3. **Trading calendar.** NSE trading holidays, used to tell a real data gap from a market holiday.
4. **Corporate actions.** Splits and bonuses for equities, so price history can be adjusted.
5. **Downloader.** A command that downloads data and runs again daily to append new data. Re-running it must never create duplicates.
6. **Date ranges.** Backtests take a start and end date. The run identity hash covers the actual data used, so a rerun on the same range reproduces the result exactly.
7. **Swappable providers.** Each data type comes from a provider that implements a small interface.

## Non-goals (this phase)

- Live or streaming market data (that's the paper-trading phase).
- Options backtesting. F&O contracts and their daily candles get stored, but the engine still trades one underlying.
- Paid or broker data sources (Dhan, Zerodha). The interface must allow them; none are built now.
- BSE data.
- Dividend adjustment. Splits and bonuses only.
- UI work beyond what's needed to keep current pages working: the instrument picker reads from the database, and the backtest modal gets a date range.

## Anti-goals: failure even if it technically works

- **Silent fallback to the wrong data.** Today an unknown symbol backtests on `equity_5m.csv`. A missing symbol or range must fail loudly with a clear error.
- **Results that change under you.** If a later download adds or corrects data, an old run's identity must no longer match. A rerun must not quietly produce different numbers under the same identity.
- **Mixing adjusted and raw prices without knowing it.** Storage keeps raw prices. Adjustment is applied at read time, explicitly, and recorded in the run configuration.
- **Tests that hit the network.** The test suite must run offline against fixtures.

## Constraints

- **Storage is TimescaleDB** (the user's decision). The docker-compose `postgres:15-alpine` image changes to a TimescaleDB image of the same Postgres major version.
- **SQLite still works for everything except stored candles.** Local dev without Docker keeps working for auth, strategies and costs. Candle storage requires Postgres with TimescaleDB. Without it, the loader falls back to the existing fixtures, but only when explicitly configured with `BISON_MARKET_DATA=fixtures` (the default when `DATABASE_URL` is SQLite). The fixture mode is also what tests use.
- **The free intraday source limits history.** Yahoo Finance (via `yfinance`) serves about 60 days of 5-minute and 15-minute bars, about 730 days of hourly bars, and full daily history. 5-minute history therefore starts shallow and grows by running the downloader daily. The UI and API must show each symbol's available range so users know what they can backtest. This limit goes away when a broker source replaces Yahoo.
- **NSE endpoints need care.** The `nsearchives.nseindia.com` file downloads need a browser-like User-Agent. The `www.nseindia.com/api/*` JSON endpoints also need a cookie from first loading the home page. Requests must be polite: low concurrency, retries with backoff. The URLs below are the ones known today. The builder should verify them and isolate them in one module.
- **Schema creation.** Today tables come from `Base.metadata.create_all` at startup, and Alembic migrations `001`/`002` are missing. Hypertables need SQL after table creation (`create_hypertable`). See "Left to the builder".
- **Existing tests must stay green** (91 backend tests). Tests that use `MarketDataLoader.load_for_instrument` / `load_from_csv` keep working in fixture mode.

## Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| **A. TimescaleDB hypertable for candles** | One store for history now and live candles later; continuous aggregates do the 15m/1h/1d roll-ups. Needs Postgres+Timescale for real data, so no-Docker dev uses fixtures. | **Chosen** (the user's decision) |
| B. Parquet files per symbol/year | Fast pandas reads and keeps no-Docker dev working, but it doesn't suit live data, so a second store would be needed later. | Rejected |
| C. Plain Postgres table | Simplest, but slow at 5 years × hundreds of symbols × minute bars. | Rejected |

Data source: the user first chose Dhan, then chose free sources for the prototype, with Zerodha and others to replace them later.

## Design

### Free sources

| Data | Source | Notes |
|---|---|---|
| Equity list | NSE `EQUITY_L.csv` (nsearchives) | symbol, name, ISIN, series |
| F&O lot sizes | NSE `fo_mktlots.csv` (nsearchives) | per underlying, per month |
| F&O contracts + daily OHLC/OI | NSE UDiFF F&O bhavcopy, daily zip (nsearchives) | includes expired contracts, free |
| Equity daily OHLC (authoritative) | NSE UDiFF CM bhavcopy, daily zip | raw, unadjusted |
| Intraday candles (5m, 15m, 1h) | Yahoo via `yfinance` (`RELIANCE.NS`, `^NSEI`, `^NSEBANK`) | limited history (see Constraints) |
| Trading holidays | NSE `api/holiday-master?type=trading` | needs cookie session |
| Corporate actions | NSE `api/corporates-corporateActions?index=equities` | parse split/bonus ratios from the purpose text |

### Provider interface

One module per source, each implementing whichever of these protocols it supports:

```python
class InstrumentProvider(Protocol):
    def fetch_instruments(self) -> list[InstrumentRecord]: ...

class CandleProvider(Protocol):
    name: str                       # "yahoo", "nse_bhavcopy", later "kite"
    supported_timeframes: set[str]
    max_history(timeframe) -> timedelta | None
    def fetch_candles(self, instrument, timeframe, start, end) -> pd.DataFrame: ...

class CalendarProvider(Protocol):
    def fetch_holidays(self, year: int) -> list[date]: ...

class CorporateActionProvider(Protocol):
    def fetch_actions(self, start: date, end: date) -> list[CorporateAction]: ...
```

Which provider serves each data type is configured in one place (a registry or env setting). Replacing Yahoo with Kite later means adding `KiteCandleProvider` and changing the configuration.

### Storage (TimescaleDB)

- **`instruments`** (replaces the unused `InstrumentModel`): `id`, `symbol`, `exchange`, `segment` (EQ / INDEX / FUT / OPT), `name`, `isin`, `underlying_symbol`, `expiry`, `strike`, `option_type` (CE/PE), `lot_size`, `tick_size`, `is_active`, `provider_tokens` (JSON map, e.g. `{"yahoo": "RELIANCE.NS"}`, later `{"kite": 738561}`), `updated_at`. The unique key is (exchange, symbol, expiry, strike, option_type).
- **`candles`**, a hypertable on `ts`: `instrument_id`, `timeframe`, `ts` (timestamptz, bar open, IST session), `open`, `high`, `low`, `close`, `volume`, `oi` (nullable), `source`, `ingested_at`. Primary key (instrument_id, timeframe, ts). Inserts are upserts, so re-runs are idempotent. If a source sends a different value for an existing bar, the bar is updated and `ingested_at` moves.
- **Timeframes are stored as the source provides them.** 5m and 1d are stored directly. 15m and 1h come from Timescale continuous aggregates over 5m, aligned to the 09:15 session open, where 5m data exists. Where only hourly or daily data from Yahoo exists, those are stored directly. Pick whichever source covers the most history for a requested timeframe.
- **`trading_holidays`**: `exchange`, `date`, `description`.
- **`corporate_actions`**: `instrument_id`, `ex_date`, `action_type` (SPLIT / BONUS), `ratio_from`, `ratio_to`, `raw_purpose`.
- **`ingestion_runs`**: one row per downloader run per data type. Stores provider, data type, symbols, range, rows written, status and error, for debugging and for the UI's freshness display.
- `DatasetModel` is kept and repurposed as the record of what a backtest used (see Reproducibility).

### Downloader

The command is `python -m app.domains.market_data.ingest <command>`. A Makefile target wraps it.

- `instruments`: refresh the equity list, F&O lot sizes, and active F&O contracts from today's bhavcopy.
- `calendar --year 2026`
- `corporate-actions --from --to`
- `candles --symbols NIFTY,BANKNIFTY,... --timeframes 5m,1h,1d --from --to`: by default takes as much history as each provider allows. Requests are split into provider-sized chunks.
- `fo-bhavcopy --from --to`: backfill daily F&O contracts and EOD candles.
- `daily`: runs everything above for "since last run". This is the scheduled job.

The default symbol set for the prototype is the 3 indices plus the NIFTY 50 constituents, configurable. Scheduling is cron or a compose service running `daily` after market close (about 18:30 IST). How to schedule it is the builder's call.

### Read path

`MarketDataLoader.load_for_instrument(symbol, timeframe, start, end, adjust=True)` changes as follows:

1. Resolves the symbol through `instruments`. An unknown symbol raises `InstrumentNotFoundError`; there is no fallback.
2. Reads candles from Timescale for that range (or from fixtures in fixture mode).
3. If no data covers the range, raises `DatasetNotFoundError` and states the available range.
4. Applies split/bonus adjustment if `adjust=True` and the instrument is an equity.
5. Runs data quality checks with the trading calendar. Missing candles are counted for real: expected session bars minus actual, excluding holidays. A pre-holiday or special session with short hours is a warning, not a failure.

`/instruments` reads from the database, with search and segment filters, because there are thousands of rows. A new `/instruments/{symbol}/coverage` endpoint returns the available range per timeframe. Lot sizes come from the database, so the stale hardcoded values go away.

### Backtest config and reproducibility

- The backtest configuration gets `start_date`, `end_date` and `price_adjustment` (adjusted/raw). If dates are omitted, the default is the full available range. The resolved dates are stored on the run.
- Before simulating, the worker computes a content hash of the exact candle frame used (a stable hash of the timestamp and OHLCV columns). It passes that hash as `dataset_content_hash`, replacing the placeholder `"DATASET_DEFAULT_V1"`, and records a `datasets` row (symbol, timeframe, range, source, hash, row count).
- The same configuration over the same unchanged data gives the same identity. Changed data gives a new identity.

### Web app (minimal)

- The instrument picker uses search against the database list.
- The run-backtest modal gets start/end date fields, prefilled with the available range from `/coverage`.
- The backtest report shows the date range, data source, and adjusted or raw prices.

### Testing

- Each provider has unit tests against recorded sample responses (small files in `tests/fixtures/market_data/`). No network.
- Integration tests for Timescale storage run only when `TEST_DATABASE_URL` points at a TimescaleDB instance. CI adds a TimescaleDB service container.
- Tests to write:
  - adjustment maths (a 1:2 split halves earlier prices and doubles volume)
  - upsert idempotency
  - missing-candle counting with holidays
  - content hash stability
  - the unknown-symbol error

## Decisions settled after review (designer's calls)

These answer questions raised in the builder review. They override anything above that conflicts with them.

1. **Run identity has two stages.**
   - At submission, the route computes a *config identity* from the configuration plus the resolved start and end dates, but no data hash. It uses this to block duplicate active runs, as today.
   - After loading data, the worker computes the content hash and stores the final `run_identity`, which includes the data hash. It also stores the config identity in a new `config_identity` column.
   - A rerun is "the same result" only when `run_identity` matches.
2. **One source per instrument and timeframe. No mixing, no continuous aggregates in this phase.**
   - The `candles` primary key stays (instrument_id, timeframe, ts), and each (instrument, timeframe) series is owned by exactly one source.
   - The source is recorded in a new `candle_series` table: instrument_id, timeframe, source, is_adjusted, first_ts, last_ts. Ingesting from a different source for an owned series is refused unless forced, and forcing replaces the whole series.
   - Timeframes are stored as fetched: Yahoo supplies 5m, 15m and 1h directly. Continuous-aggregate roll-ups are deferred until a broker source supplies deep 5m history.
   - The earlier "15m and 1h come from continuous aggregates" text in Storage is superseded.
3. **Adjustment depends on the source.**
   - Yahoo bars are already split-adjusted, so they're stored as-is with `is_adjusted=true` and never adjusted again.
   - Read-time split/bonus adjustment applies only to series with `is_adjusted=false`.
   - The report records adjusted or raw, and the raw option is only offered for raw series.
   - The anti-goal "storage keeps raw prices" is narrowed to: every series records whether it is adjusted, and nothing is adjusted twice.
4. **Daily source and backfill depth.**
   - Equity and index daily history comes from Yahoo (long history, adjusted).
   - NSE bhavcopy is parsed only in its UDiFF format (July 2024 onward). It's used for F&O contracts, lot sizes and F&O daily OHLC/OI.
   - The pre-2024 bhavcopy format is out of scope.
   - F&O backfill defaults to index derivatives (NIFTY, BANKNIFTY, FINNIFTY) only. A flag enables stock F&O.
5. **Data gaps warn, never fail.**
   - Missing candles are counted against the calendar and shown in the quality report and the backtest result.
   - A run fails only when the requested range has no data at all, or when more than 20% of expected bars are missing. The 20% threshold is a config setting.
6. **Existing symbols stay canonical.** `NIFTY`, `BANKNIFTY`, `FINNIFTY` and equity tickers remain the `symbol` values. An `instrument_aliases` mapping (or a JSON column) resolves `NIFTY50`, `NIFTY 50` and `NIFTY BANK`, plus provider tokens like `^NSEI`. Saved strategies need no migration.

## Left to the builder

- **Schema setup.** Pick one way to create the schema and hypertables. Writing proper Alembic migrations (including the missing `001`/`002` baseline) is preferred; startup `create_all` plus raw SQL is acceptable. Either way, document it.
- **Library choices** for HTTP (httpx is already a dependency), the zip/CSV parsing approach and the hash function.
- **Exact continuous-aggregate definitions and refresh policies.**
- **Provider rate limits and retry tuning.**
- **How to mark a fixture-mode run in the UI**, if at all.
- **Whether to keep the synthetic fixtures** beyond tests (for example a demo mode).
