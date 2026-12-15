# Market Data Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace Bison's synthetic CSV fixtures with real NSE market data (instruments, F&O contracts, candles, holidays, splits/bonuses). The data comes from free sources, is stored in TimescaleDB, and reaches the backtester through swappable providers.

**Architecture:**
- A new `app/domains/market_data/` package holds four layers:
  - provider protocols plus one module per free source (NSE archives/API, Yahoo via `yfinance`)
  - a repository that does dialect-aware upserts (works on SQLite for tests, Postgres/Timescale in Docker)
  - an ingestion service with a CLI
  - an async read service that resolves symbols, applies adjustment, checks quality against the trading calendar, and hashes the exact frame used
- The backtest worker and the instrument routes switch to the read service. Fixture mode keeps the old CSVs for offline tests and no-Docker dev.

**Tech Stack:**
- Python 3.11, FastAPI, SQLAlchemy 2 async (asyncpg / aiosqlite), Alembic
- TimescaleDB on Postgres 15, pandas, httpx (already a dependency), yfinance (new), pytest + pytest-asyncio
- Next.js 14 + vitest on the web side

**Spec:** `docs/superpowers/specs/2026-12-15-market-data-layer-design.md`. Its "Decisions settled after review" section overrides earlier spec text where they conflict.

## Global Constraints

- Free data sources only. No Dhan, Zerodha or paid vendors in this plan.
- Storage is TimescaleDB: docker-compose uses `timescale/timescaledb:latest-pg15`.
- The test suite never touches the network. Providers are tested against recorded samples in `apps/api/tests/fixtures/market_data/`.
- **No silent fallback.** An unknown symbol raises `InstrumentNotFoundError`. A range with no data raises `DatasetNotFoundError` and states the available range. Delete `DEFAULT_DATASET_FILE`.
- **One source per (instrument, timeframe) series**, recorded in `candle_series`. Ingesting from a different source is refused unless `force=True`, which replaces the whole series.
- **Yahoo series are split-adjusted** (`is_adjusted=True`) and never adjusted again. Read-time split/bonus adjustment applies only to `is_adjusted=False` series.
- **Bhavcopy is parsed in UDiFF format only** (July 2024 onward). F&O backfill defaults to NIFTY, BANKNIFTY and FINNIFTY. A `--include-stock-fo` flag enables stock F&O.
- **Missing candles warn.** A run fails only when there's no data in range, or when the missing share is over `BISON_MAX_MISSING_PCT`, default `20`.
- **Canonical symbols stay** `NIFTY`, `BANKNIFTY`, `FINNIFTY` and plain NSE equity tickers. Aliases resolve `NIFTY50`, `NIFTY 50`, `NIFTY BANK`, `NIFTY FIN SERVICE` and Yahoo tokens.
- **Market data mode** comes from env `BISON_MARKET_DATA`, either `db` or `fixtures`. It defaults to `fixtures` when `DATABASE_URL` starts with `sqlite`, otherwise `db`.
- **Timestamps** are stored and returned as naive IST (`Asia/Kolkata` wall clock), with the bar open time as the timestamp. This matches the existing frames' `"%Y-%m-%d %H:%M:%S"` strings. *Planner's call: the spec said timestamptz, but naive IST keeps SQLite tests and the engine unchanged.*
- **Lot sizes come from the F&O bhavcopy `NewBrdLotQty` column.** NSE's `fo_mktlots.csv` is not used. *Planner's call: one fewer source, same data.*
- All 91 existing backend tests must still pass.
- **No raw equity series exist yet.** Every equity and index series comes from Yahoo, which is already adjusted. The read-time adjustment path and the `price_adjustment` setting are built and tested for the broker sources that will come later, so the web app doesn't show an adjusted/raw toggle yet. The NSE equity bhavcopy (CM) isn't ingested in this plan. *Planner's call, following spec decision 4.*

## Review Focus

1. **A symbol typed in a different case or spelling** (`nifty`, `NIFTY 50`, `^NSEI`) resolves to the same instrument, and a typo raises `InstrumentNotFoundError`. Tests go in Task 2.
2. **Running the downloader twice for the same range** writes no duplicate candles, and an `ingestion_runs` row records 0 new rows the second time. Test goes in Task 6.
3. **A requested range that only partly overlaps the stored data** returns the overlap and reports the real available range. A range with no overlap raises `DatasetNotFoundError` naming the available range. Tests go in Task 7.
4. **A backtest range that spans an NSE holiday** counts no missing bars for the holiday. Test goes in Task 7.
5. **Re-ingesting corrected data for a range an old run used** changes the next run's `run_identity` but not its `config_identity`. Test goes in Task 8.

---

## File Structure

```
apps/api/app/domains/market_data/
  __init__.py
  types.py            # dataclasses + provider Protocols + errors
  config.py           # mode + thresholds from env
  calendar.py         # expected-bars maths
  adjustment.py       # split/bonus factor maths
  hashing.py          # content hash of a candle frame
  repository.py       # DB reads/writes (dialect-aware upserts)
  reference.py        # canonical index instruments + aliases seed
  service.py          # async read path used by worker + routes
  ingest.py           # IngestionService + CLI (python -m ...)
  loader.py           # (existing) fixture mode only, fallback removed
  providers/
    __init__.py       # registry: which provider serves what
    nse_http.py       # polite NSE HTTP client (UA, cookies, retries)
    nse.py            # NSE instrument/bhavcopy/holiday/corp-action parsers + providers
    yahoo.py          # Yahoo candle provider
apps/api/app/db/models.py                 # modify: market data models, backtest_runs cols
apps/api/app/db/timescale.py              # create: ensure_timescale(conn)
apps/api/migrations/versions/001_baseline.py, 007_market_data.py
apps/api/app/main.py                      # modify: timescale hook + reference seed
apps/api/app/domains/instruments/routes.py  # modify
apps/api/app/domains/backtesting/{configuration,routes}.py, jobs/worker.py  # modify
apps/web/lib/api.ts, components/RunBacktestModal.tsx, components/VisualBuilder.tsx,
  components/PerformanceDashboard.tsx      # modify
docker-compose.yml, .github/workflows/ci.yml, Makefile, README.md, requirements.txt
```

---

### Task 1: Schema, TimescaleDB and migrations

**Files:**
- Modify: `apps/api/app/db/models.py`, `apps/api/app/main.py`, `docker-compose.yml`, `.github/workflows/ci.yml`, `apps/api/requirements.txt`
- Create: `apps/api/app/db/timescale.py`, `apps/api/migrations/versions/001_baseline.py`, `apps/api/migrations/versions/007_market_data.py`
- Test: `apps/api/tests/unit/market_data/test_schema.py`, `apps/api/tests/integration/market_data/test_timescale.py`

**Interfaces:**
- Produces these ORM models in `app/db/models.py` (later tasks import them):
  - **`InstrumentModel`** (table `instruments`). Columns: `id`, `symbol`, `exchange`, `segment` (`EQ|INDEX|FUT|OPT`), `name`, `isin`, `underlying_symbol`, `expiry` (Date), `strike` (Float), `option_type` (`CE|PE`), `lot_size`, `tick_size`, `is_active`, `provider_tokens` (JSON), `updated_at`.
    - Drop the old `unique=True` on `symbol`.
    - Add `UniqueConstraint("exchange","symbol","expiry","strike","option_type", name="uq_instrument_contract")`.
    - The old `asset_type` column is removed; `segment` replaces it.
  - **`InstrumentAliasModel`** (table `instrument_aliases`): `alias` (String PK, stored upper-case), `instrument_id` FK.
  - **`CandleModel`** (table `candles`): `instrument_id`, `timeframe`, `ts` (DateTime, naive IST), `open`, `high`, `low`, `close`, `volume`, `oi` (nullable), `source`, `ingested_at`. Composite PK (`instrument_id`, `timeframe`, `ts`).
  - **`CandleSeriesModel`** (table `candle_series`): PK (`instrument_id`, `timeframe`), plus `source`, `is_adjusted`, `first_ts`, `last_ts`, `row_count`, `updated_at`.
  - **`TradingHolidayModel`** (table `trading_holidays`): PK (`exchange`, `date`), plus `description`.
  - **`CorporateActionModel`** (table `corporate_actions`): `id`, `instrument_id`, `ex_date`, `action_type` (`SPLIT|BONUS`), `ratio_from`, `ratio_to`, `price_factor` (Float), `raw_purpose`. Unique on (`instrument_id`, `ex_date`, `action_type`).
  - **`IngestionRunModel`** (table `ingestion_runs`): `id`, `provider`, `data_type`, `symbols` (JSON), `range_start`, `range_end`, `rows_written`, `status` (`RUNNING|COMPLETED|FAILED`), `error_message`, `started_at`, `finished_at`.
  - **`DatasetModel`** keeps its table name `datasets`. `file_path` becomes nullable. Add `instrument_id`, `source`, `is_adjusted`, `range_start`, `range_end`, `content_hash` (String 64).
  - **`BacktestRunModel`** gains `config_identity` (String 64, indexed).
- Produces `async def ensure_timescale(conn: AsyncConnection) -> None` in `app/db/timescale.py`.
  - It's a no-op unless `conn.dialect.name == "postgresql"`.
  - Otherwise it runs `CREATE EXTENSION IF NOT EXISTS timescaledb` and `SELECT create_hypertable('candles','ts', if_not_exists => TRUE, migrate_data => TRUE)`.

- [ ] **Step 1: Write the failing schema test**

`tests/unit/market_data/test_schema.py`:

```python
from app.db.base import Base
import app.db.models  # noqa: F401

def test_market_data_tables_registered():
    for t in ["instruments", "instrument_aliases", "candles", "candle_series",
              "trading_holidays", "corporate_actions", "ingestion_runs", "datasets"]:
        assert t in Base.metadata.tables

def test_candle_primary_key():
    pk = [c.name for c in Base.metadata.tables["candles"].primary_key.columns]
    assert pk == ["instrument_id", "timeframe", "ts"]

def test_backtest_runs_has_config_identity():
    assert "config_identity" in Base.metadata.tables["backtest_runs"].c
```

- [ ] **Step 2: Run it to make sure it fails**

Run `cd apps/api && python -m pytest tests/unit/market_data/test_schema.py -v`. Expected: FAIL, with `instrument_aliases` missing.

- [ ] **Step 3: Add the models, `ensure_timescale`, and the hook in `main.py`**

In `lifespan`, call `await ensure_timescale(conn)` after `create_all`, inside the same `begin()` block.

- [ ] **Step 4: Run the schema test and the full suite**

Run `python -m pytest tests/ -q`. Expected: all pass.

Delete the local `apps/api/bison.db` first if `test_api.py` errors on missing columns. It's gitignored dev state, and `create_all` doesn't alter existing tables.

- [ ] **Step 5: Write the migrations**

- `001_baseline.py` (`revision='001_baseline'`, `down_revision=None`) creates every table that existed before `003`: users, strategies, strategy_versions, instruments (old shape), datasets (old shape), backtest_runs (pre-006 columns) and trades. Get each table's pre-003 shape from what `003`–`006` add on top of it.
- Point `003_orders_and_executions.down_revision` at `'001_baseline'`. There is no `002`; say so in the 001 docstring.
- `007_market_data.py` (`down_revision='006_backtest_orchestration'`) does three things:
  - alters `instruments` and `datasets` to the new shapes
  - creates the new tables and adds `backtest_runs.config_identity`
  - on Postgres, runs the two `ensure_timescale` statements via `op.execute`

- [ ] **Step 6: Switch Docker and CI to TimescaleDB**

- `docker-compose.yml`: set `db.image: timescale/timescaledb:latest-pg15`.
- `ci.yml` backend job:
  - add a `services.timescale` with the same image, plus env `POSTGRES_USER/PASSWORD/DB` and a `pg_isready` health check
  - set the job env `TEST_DATABASE_URL=postgresql+asyncpg://bison_user:bison_password@localhost:5432/bison_db`
- `requirements.txt`: add `yfinance>=0.2.50`.

- [ ] **Step 7: Write the Timescale integration test (skips without `TEST_DATABASE_URL`)**

`tests/integration/market_data/test_timescale.py`:
- `pytestmark = pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="needs TimescaleDB")`
- `test_candles_is_hypertable` creates the tables on that URL, runs `ensure_timescale`, then asserts:

```python
(await conn.execute(text(
    "select count(*) from timescaledb_information.hypertables "
    "where hypertable_name='candles'"
))).scalar() == 1
```

- [ ] **Step 8: Verify the migration and hypertable test against real TimescaleDB**

Run:

```bash
docker-compose up -d db
cd apps/api
DATABASE_URL=postgresql+asyncpg://bison_user:bison_password@localhost:5432/bison_db alembic upgrade head
TEST_DATABASE_URL=postgresql+asyncpg://bison_user:bison_password@localhost:5432/bison_db \
  python -m pytest tests/integration/market_data -v
```

Expected: the upgrade reaches `007_market_data`, and the test passes.

- [ ] **Step 9: Commit** with message `feat(market-data): timescale schema, baseline + 007 migrations`.

---

### Task 2: Domain types, repository and symbol resolution

**Files:**
- Create: `app/domains/market_data/{__init__,types,config,repository,reference}.py`
- Modify: `app/main.py` (seed reference instruments at startup)
- Test: `tests/unit/market_data/test_repository.py`, `tests/unit/market_data/conftest.py`

**Interfaces:**
- `types.py` produces:
  - **Dataclasses** (all `frozen=True`):
    - `InstrumentRecord(symbol, exchange, segment, name, isin=None, underlying_symbol=None, expiry: date|None=None, strike: float|None=None, option_type=None, lot_size=1, tick_size=0.05, provider_tokens: dict = {}, aliases: tuple[str,...] = ())`
    - `CorporateAction(symbol, ex_date: date, action_type, ratio_from: float, ratio_to: float, price_factor: float, raw_purpose: str)`
    - `Holiday(exchange, date, description)`
  - **Protocols** `InstrumentProvider`, `CandleProvider`, `CalendarProvider` and `CorporateActionProvider`, with the exact methods in the spec's "Provider interface" section. `CandleProvider` also has `is_adjusted: bool` and `def max_history(self, timeframe: str) -> timedelta | None`. `fetch_candles` returns a DataFrame with columns `timestamp` (naive IST datetime64), `open`, `high`, `low`, `close`, `volume` and optional `oi`.
  - **Errors:**
    - `InstrumentNotFoundError(LookupError)` with `error_code="INSTRUMENT_NOT_FOUND"`
    - `SeriesOwnershipError(ValueError)` with `error_code="SERIES_SOURCE_CONFLICT"`
    - `DataQualityError(ValueError)` with `error_code="DATA_QUALITY_FAILED"`
    - Keep using the existing `DatasetNotFoundError` from `loader.py` (re-export it).
- `config.py` produces `market_data_mode() -> Literal["db","fixtures"]` and `max_missing_pct() -> float`, read from env per Global Constraints.
- `repository.py` produces `class MarketDataRepository(session: AsyncSession)` with:
  - `async upsert_instruments(records: list[InstrumentRecord]) -> int`, which also upserts aliases
  - `async resolve(symbol: str) -> InstrumentModel`, which tries the exact symbol upper-cased first, then `instrument_aliases`; raises `InstrumentNotFoundError`
  - `async search_instruments(query: str|None, segment: str|None, limit: int) -> list[InstrumentModel]`
  - `async upsert_candles(instrument_id, timeframe, df, source, is_adjusted, force=False) -> int` (rows inserted or changed). It checks and updates `candle_series`, and raises `SeriesOwnershipError` on a source mismatch unless `force`. With `force`, it deletes that series' candles first.
  - `async read_candles(instrument_id, timeframe, start: datetime|None, end: datetime|None) -> pd.DataFrame`, which returns the same columns as `fetch_candles`, sorted by time
  - `async series(instrument_id, timeframe) -> CandleSeriesModel|None`
  - `async coverage(instrument_id) -> list[CandleSeriesModel]`
  - `async upsert_holidays(list[Holiday]) -> int`
  - `async holidays(exchange, start: date, end: date) -> set[date]`
  - `async upsert_corporate_actions(list[CorporateAction]) -> int`, which skips symbols not in `instruments`
  - `async corporate_actions(instrument_id) -> list[CorporateActionModel]`
  - Upserts use `sqlalchemy.dialects.postgresql.insert` or `sqlalchemy.dialects.sqlite.insert`, chosen by `session.bind.dialect.name`, with `on_conflict_do_update`. Write in batches of 5,000 rows.
- `reference.py` produces `REFERENCE_INSTRUMENTS: list[InstrumentRecord]`, which covers the 3 indices and the 5 fixture equities:
  - `NIFTY` has `provider_tokens={"yahoo":"^NSEI"}` and aliases `("NIFTY50","NIFTY 50","^NSEI")`.
  - `BANKNIFTY` has `{"yahoo":"^NSEBANK"}` and aliases `("NIFTY BANK","^NSEBANK")`.
  - `FINNIFTY` has `{"yahoo":"NIFTY_FIN_SERVICE.NS"}` and aliases `("NIFTY FIN SERVICE",)`.
  - Equities get `{"yahoo": f"{sym}.NS"}`.
  - Lot sizes are the current NSE values. Take them from the latest F&O bhavcopy when you implement this, and note the date in a comment. `ingest instruments` overwrites them later.
- `reference.py` also produces `async seed_reference_instruments(session) -> int`. It inserts the reference instruments only where the symbol is missing, so ingested values are never overwritten.

- [ ] **Step 1: Write the failing tests**

`tests/unit/market_data/conftest.py` provides an async `session` fixture: an in-memory `sqlite+aiosqlite://` engine with `Base.metadata.create_all`.

`tests/unit/market_data/test_repository.py`, with each test seeding what it needs:
- `test_resolve_is_case_and_alias_insensitive`: after `seed_reference_instruments`, `resolve("nifty")`, `resolve("NIFTY 50")` and `resolve("^NSEI")` all return the same `id` as `resolve("NIFTY")`.
- `test_resolve_unknown_raises`: `pytest.raises(InstrumentNotFoundError)` for `"NIFTYY"`.
- `test_upsert_candles_idempotent`:
  - The first call with 3 rows returns 3, and the second identical call returns 0.
  - `read_candles` returns 3 rows.
  - `series(...).row_count == 3`.
- `test_upsert_candles_updates_changed_bar`: re-upsert one bar with `close` changed. It returns 1, and the read shows the new close.
- `test_series_source_conflict`: upsert from `"yahoo"`, then from `"kite"`, which raises `SeriesOwnershipError`. With `force=True` it succeeds, and `series().source == "kite"`.
- `test_read_candles_range_filter`: 5 bars in, a `start`/`end` covering the middle 3, and 3 rows out.
- `test_seed_does_not_overwrite`: set `NIFTY` `lot_size=999` via `upsert_instruments`, run the seed again, and `lot_size` is still 999.

- [ ] **Step 2: Run them to make sure they fail**

Run `python -m pytest tests/unit/market_data/test_repository.py -v`. Expected: FAIL with an import error.

- [ ] **Step 3: Implement `types.py`, `config.py`, `repository.py` and `reference.py`; call `seed_reference_instruments` in `lifespan` after the cost seed**

- [ ] **Step 4: Run the market data tests and the full suite**

Run `python -m pytest tests/ -q`. Expected: all pass.

- [ ] **Step 5: Commit** with message `feat(market-data): repository, symbol aliases, reference instruments`.

---

### Task 3: NSE client, instruments and F&O bhavcopy

**Files:**
- Create: `app/domains/market_data/providers/{__init__,nse_http,nse}.py`
- Test: `tests/unit/market_data/test_nse_instruments.py`
- Fixtures: `tests/fixtures/market_data/EQUITY_L_sample.csv`, `ind_nifty50list_sample.csv`, `BhavCopy_NSE_FO_sample.csv`. Trim real downloads to about 10 rows each. Include a NIFTY future, NIFTY CE and PE options, a BANKNIFTY option and one stock future (RELIANCE).

**Interfaces:**
- `nse_http.py` produces `class NseHttpClient(client: httpx.Client | None = None)` with:
  - `get_archive(path: str) -> bytes | None`, against base `https://nsearchives.nseindia.com`. It returns `None` on 404 (holiday, or no file yet).
  - `get_api_json(path: str, params: dict) -> Any`, against base `https://www.nseindia.com`. It primes cookies with `GET /` once per client.
  - Both send browser-like `User-Agent`, `Accept` and `Referer: https://www.nseindia.com/` headers. They retry 3 times on 5xx or timeouts, with backoff of 1, 2 and 4 seconds, and wait at least 0.5s between requests.
  - All NSE URLs live in this module as constants:
    - `EQUITY_LIST = "/content/equities/EQUITY_L.csv"`
    - `NIFTY50_LIST = "/content/indices/ind_nifty50list.csv"`
    - `FO_BHAVCOPY = "/content/fo/BhavCopy_NSE_FO_0_0_0_{yyyymmdd}_F_0000.csv.zip"`
    - `HOLIDAYS_API = "/api/holiday-master"`
    - `CORP_ACTIONS_API = "/api/corporates-corporateActions"`
  - Before writing the parsers, confirm each URL works with one live request, and update the constants if NSE has moved them.
- `nse.py` produces:
  - `parse_equity_list(csv_bytes) -> list[InstrumentRecord]`. It keeps `SERIES == "EQ"` only and sets segment `EQ`, `isin` and `provider_tokens={"yahoo": f"{SYMBOL}.NS"}`. Column names have leading spaces; strip them.
  - `parse_nifty50_symbols(csv_bytes) -> list[str]`
  - `parse_fo_bhavcopy(csv_bytes, underlyings: set[str] | None) -> tuple[list[InstrumentRecord], dict[str, pd.DataFrame]]`:
    - `FinInstrmTp` maps `IDF`/`STF` to `FUT` and `IDO`/`STO` to `OPT`. `TckrSymb` becomes `underlying_symbol`.
    - Contract `symbol = f"{underlying}{expiry:%y%b}{'FUT' if fut else f'{strike:g}{opt}'}".upper()`, e.g. `NIFTY26DEC24000CE`.
    - `lot_size` comes from `NewBrdLotQty`.
    - The second return value maps contract symbol to a 1-row daily frame with timestamp `TradDt` 00:00, OHLC from `OpnPric/HghPric/LwPric/ClsPric`, volume from `TtlTradgVol`, and oi from `OpnIntrst`.
    - `underlyings=None` means all.
  - `underlying_lot_sizes(records) -> dict[str,int]`: the lot size of the nearest-expiry `FUT` per underlying, used to set lot sizes on index and equity rows.
  - `class NseInstrumentProvider(http: NseHttpClient)`. `fetch_instruments()` returns equities from `EQUITY_L`, with lot sizes patched from today's (or the latest available) F&O bhavcopy. It looks back up to 7 days to find one.
  - `class NseFoBhavcopyProvider(http)`. `fetch_day(d: date, underlyings: set[str] | None) -> tuple[list[InstrumentRecord], dict[str, pd.DataFrame]] | None` returns `None` when the file is 404.
  - The bhavcopy zip holds one CSV; read it with `zipfile` and `pandas.read_csv`.
- `providers/__init__.py` produces `def default_registry() -> ProviderRegistry`, where `ProviderRegistry` is a dataclass with fields `instruments`, `fo_bhavcopy`, `candles: dict[str, CandleProvider]` (timeframe to provider), `calendar` and `corporate_actions`. Tasks 4 and 5 fill in the rest.

- [ ] **Step 1: Write the failing tests** in `test_nse_instruments.py`, loading the bytes from the fixture files:
- `test_parse_equity_list_keeps_eq_series`: every record has `segment == "EQ"`, and RELIANCE has `provider_tokens["yahoo"] == "RELIANCE.NS"` and a 12-character ISIN.
- `test_parse_fo_bhavcopy_contract_fields`:
  - The NIFTY CE row produces `segment "OPT"`, `option_type "CE"`, a float `strike` and a `date` `expiry`.
  - Its symbol matches `^NIFTY\d{2}[A-Z]{3}\d+CE$`.
  - Its candle frame has `oi` set.
- `test_parse_fo_bhavcopy_filters_underlyings`: with `{"NIFTY"}`, no BANKNIFTY or RELIANCE records come back.
- `test_underlying_lot_sizes_uses_nearest_future`: when the sample has 2 NIFTY expiries, the result matches the nearest future's `NewBrdLotQty`.
- `test_fo_provider_returns_none_on_404`: an `httpx.MockTransport` returns 404, so `fetch_day` returns `None`.
- `test_http_client_primes_cookies_once`: with a MockTransport counting requests to `/`, two `get_api_json` calls make exactly one `/` request.

- [ ] **Step 2: Run them to make sure they fail**

Run `python -m pytest tests/unit/market_data/test_nse_instruments.py -v`. Expected: FAIL.

- [ ] **Step 3: Implement `nse_http.py`, the parsers and providers in `nse.py`, and the `providers/__init__.py` registry skeleton**

- [ ] **Step 4: Run the tests and make sure they pass**

Run `python -m pytest tests/unit/market_data -q`. Expected: PASS.

- [ ] **Step 5: Commit** with message `feat(market-data): NSE client, equity list and UDiFF F&O bhavcopy parsers`.

---

### Task 4: Trading calendar and corporate actions (NSE)

**Files:**
- Create: `app/domains/market_data/adjustment.py`, `app/domains/market_data/calendar.py`
- Modify: `app/domains/market_data/providers/nse.py`, `providers/__init__.py`
- Test: `tests/unit/market_data/test_calendar_and_actions.py`
- Fixtures: `tests/fixtures/market_data/holidays_sample.json` and `corp_actions_sample.json`. Use real response shapes, trimmed to a few entries, including one face-value split, one bonus and one dividend.

**Interfaces:**
- `nse.py` adds:
  - `parse_holidays(payload: dict, year: int) -> list[Holiday]`. It reads `payload["CM"]` items (`tradingDate` like `"26-Jan-2026"`, `description`) with exchange `"NSE"`.
  - `parse_purpose(purpose: str) -> tuple[str, float, float] | None` returns `("SPLIT", from_fv, to_fv)` or `("BONUS", a, b)`, and `None` for anything else.
    - The split regex is `From\s*R[se]\.?\s*(\d+(?:\.\d+)?).*?To\s*R[se]\.?\s*(\d+(?:\.\d+)?)` (case-insensitive) when the text contains "split" or "sub-division".
    - The bonus regex is `Bonus\s*(\d+)\s*:\s*(\d+)`.
  - `parse_corporate_actions(payload: list[dict]) -> list[CorporateAction]`. It reads `symbol`, `subject` and `exDate` (like `"15-Jan-2026"`) and skips dividends and anything else `parse_purpose` rejects.
  - `class NseCalendarProvider(http)`. `fetch_holidays(year)` calls `HOLIDAYS_API` with `{"type": "trading"}`.
  - `class NseCorporateActionProvider(http)`. `fetch_actions(start, end)` calls `CORP_ACTIONS_API` with `{"index":"equities","from_date": "dd-mm-YYYY","to_date": ...}`.
- `adjustment.py` produces:
  - `price_factor(action_type: str, ratio_from: float, ratio_to: float) -> float`. SPLIT gives `ratio_to / ratio_from` (FV 10 to 2 is `0.2`). BONUS `a:b` (a new shares for every b held) gives `b / (a + b)`.
  - `apply_adjustments(df: pd.DataFrame, actions: list[tuple[date, float]]) -> pd.DataFrame`. For each `(ex_date, factor)`, bars with a date before `ex_date` get `open/high/low/close *= factor` and `volume /= factor`. Factors compound. It returns a copy.
- `calendar.py` produces:
  - `BARS_PER_SESSION = {"1m": 375, "5m": 75, "15m": 25, "1h": 7, "1d": 1}`
  - `trading_days(start: date, end: date, holidays: set[date]) -> list[date]`: Mon–Fri, excluding holidays
  - `expected_bars(timeframe, start, end, holidays) -> int`
  - `count_missing(df, timeframe, holidays) -> tuple[int, int]`, returning `(expected, missing)` over the frame's first-to-last date. Missing is clamped at 0, and bars on weekend special sessions don't count as extra.
- `parse_purpose` and `price_factor` together fill `CorporateAction.price_factor`.

- [ ] **Step 1: Write the failing tests** in `test_calendar_and_actions.py`:
- `test_parse_holidays_cm_only`: every result has `exchange == "NSE"` and a `date` type, with the count equal to the CM entries in the fixture.
- `test_parse_purpose_split`: `parse_purpose("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share") == ("SPLIT", 10.0, 2.0)`.
- `test_parse_purpose_bonus`: `parse_purpose("Bonus 1:1") == ("BONUS", 1.0, 1.0)`.
- `test_parse_purpose_dividend_ignored`: `parse_purpose("Dividend - Rs 5 Per Share") is None`.
- `test_price_factor`: `price_factor("SPLIT", 10, 5) == 0.5`, `price_factor("BONUS", 1, 1) == 0.5` and `price_factor("BONUS", 1, 2) == pytest.approx(2/3)`.
- `test_apply_adjustments_split_halves_prior_prices_doubles_volume`:
  - Bars on 2026-01-14 and 2026-01-15 with close 100 and volume 10, and action `(date(2026,1,15), 0.5)`.
  - The first bar ends with close 50 and volume 20. The second bar is unchanged.
- `test_expected_bars_skips_weekend_and_holiday`: Mon 2026-01-26 (holiday) to Fri 2026-01-30 at `"5m"` gives `4 * 75 == 300`.
- `test_count_missing`: a frame of 2 full 5m sessions with 5 bars removed gives `(150, 5)`.

- [ ] **Step 2: Run them to make sure they fail**

Run `python -m pytest tests/unit/market_data/test_calendar_and_actions.py -v`. Expected: FAIL.

- [ ] **Step 3: Implement the code and add `calendar` and `corporate_actions` to `default_registry()`**

- [ ] **Step 4: Run the tests and make sure they pass**

Run `python -m pytest tests/unit/market_data -q`. Expected: PASS.

- [ ] **Step 5: Commit** with message `feat(market-data): NSE holidays, split/bonus parsing and adjustment maths`.

---

### Task 5: Yahoo candle provider

**Files:**
- Create: `app/domains/market_data/providers/yahoo.py`
- Modify: `providers/__init__.py`
- Test: `tests/unit/market_data/test_yahoo.py`

**Interfaces:**
- Produces `class YahooCandleProvider(download: Callable = yfinance.download)`:
  - `name = "yahoo"`, `is_adjusted = True` and `supported_timeframes = {"5m","15m","1h","1d"}`
  - `max_history`: `5m` and `15m` are `timedelta(days=59)`, `1h` is `timedelta(days=729)`, and `1d` is `None`
  - `fetch_candles(instrument: InstrumentModel | InstrumentRecord, timeframe, start: datetime, end: datetime) -> pd.DataFrame`:
    - It uses `provider_tokens["yahoo"]` and raises `InstrumentNotFoundError` if that is missing.
    - It clamps `start` to `now - max_history`.
    - It splits the range into chunks no longer than the provider window (59 days for 5m/15m, 365 days for 1h, one call for 1d). Each chunk calls `download(token, start=..., end=..., interval=tf_map[timeframe], auto_adjust=False, progress=False, multi_level_index=False)`, with `tf_map = {"5m":"5m","15m":"15m","1h":"60m","1d":"1d"}`.
    - It keeps `Open/High/Low/Close/Volume` (not `Adj Close`; Yahoo OHLC is already split-adjusted).
    - It converts the index to `Asia/Kolkata`, then drops the timezone. For `1d`, it normalises to 00:00.
    - It drops rows outside 09:15–15:30 for intraday timeframes, drops rows with any NaN OHLC, de-duplicates, sorts, and returns the standard columns.
- `default_registry().candles` maps `{"5m","15m","1h","1d"}` to one shared `YahooCandleProvider`.

- [ ] **Step 1: Write the failing tests** in `test_yahoo.py`, using a fake `download` that records its calls and returns a small tz-aware (`Asia/Kolkata`) DataFrame shaped like yfinance output:
- `test_fetch_uses_yahoo_token_and_interval`: `NIFTY` at `"1h"` calls `download` with `"^NSEI"` and `interval="60m"`.
- `test_fetch_chunks_long_hourly_range`: a 700-day 1h range makes 2 calls, and no chunk is longer than 365 days.
- `test_fetch_clamps_5m_start_to_window`: a 5m request starting 200 days ago makes the first call start no earlier than `now - 59 days`.
- `test_output_is_naive_ist_standard_columns`: the columns are exactly `["timestamp","open","high","low","close","volume"]`, the timestamps have no timezone, and the first bar is `09:15:00`.
- `test_missing_token_raises`: an instrument without a `"yahoo"` token raises `InstrumentNotFoundError`.

- [ ] **Step 2: Run them to make sure they fail**

Run `python -m pytest tests/unit/market_data/test_yahoo.py -v`. Expected: FAIL.

- [ ] **Step 3: Implement `YahooCandleProvider` and register it**

- [ ] **Step 4: Run the tests, then smoke-test live once**

Run `python -m pytest tests/unit/market_data -q`. Expected: PASS.

Then run this once by hand:

```bash
python -c "from app.domains.market_data.providers.yahoo import *; from app.domains.market_data.reference import REFERENCE_INSTRUMENTS as R; import datetime as d; print(YahooCandleProvider().fetch_candles(R[0],'5m',d.datetime.now()-d.timedelta(days=5),d.datetime.now()).head())"
```

Expected: real NIFTY 5m bars starting 09:15.

- [ ] **Step 5: Commit** with message `feat(market-data): Yahoo candle provider with chunking and IST normalisation`.

---

### Task 6: Ingestion service and CLI

**Files:**
- Create: `app/domains/market_data/ingest.py`
- Modify: `Makefile`, `docker-compose.yml` (optional `ingest` service, see Step 6)
- Test: `tests/unit/market_data/test_ingest.py`

**Interfaces:**
- Consumes: the Task 2 repository, the Task 3–5 providers, and `default_registry()`.
- Produces `class IngestionService(session_factory: async_sessionmaker, registry: ProviderRegistry)` with:
  - `async ingest_instruments() -> int`: upserts the NSE equity list and lot sizes, then re-runs `seed_reference_instruments`
  - `async ingest_calendar(year: int) -> int`
  - `async ingest_corporate_actions(start: date, end: date) -> int`
  - `async ingest_candles(symbols: list[str], timeframes: list[str], start: datetime|None, end: datetime|None, force=False) -> int`:
    - `start=None` means the provider's maximum history, or 10 years for `1d`.
    - `end=None` means now.
    - A symbol that fails is logged and recorded, and the run moves on to the next symbol.
  - `async ingest_fo_bhavcopy(start: date, end: date, include_stock_fo=False) -> int`:
    - It upserts contract instruments plus `1d` candles with `source="nse_bhavcopy"` and `is_adjusted=False`.
    - Underlyings default to `{"NIFTY","BANKNIFTY","FINNIFTY"}`.
    - It skips days with no file.
  - `async ingest_daily() -> dict[str,int]`, which runs these in order: instruments, calendar (current year), corporate actions (last 30 days), candles for the default symbols × `["5m","15m","1h","1d"]` from each series' `last_ts` (or full history), and fo-bhavcopy from the last ingested day to today.
  - Every method writes one `ingestion_runs` row: `RUNNING` at start, then `COMPLETED` with `rows_written`, or `FAILED` with `error_message` while still re-raising for whole-command failures.
  - `async default_symbols() -> list[str]`: `["NIFTY","BANKNIFTY","FINNIFTY"]` plus the NIFTY 50 constituents (via `NIFTY50_LIST`), overridable with env `BISON_INGEST_SYMBOLS` (comma-separated).
- CLI: `python -m app.domains.market_data.ingest {instruments|calendar|corporate-actions|candles|fo-bhavcopy|daily}` (argparse). Flags:
  - `--year`
  - `--from` and `--to` (ISO dates)
  - `--symbols` (comma-separated)
  - `--timeframes` (comma-separated, default `5m,15m,1h,1d`)
  - `--force`
  - `--include-stock-fo`

  It uses `AsyncSessionLocal`, runs `create_all` and `ensure_timescale` first, and prints a one-line summary per command.
- `Makefile` targets: `ingest-daily` (`cd apps/api && python -m app.domains.market_data.ingest daily`) and `ingest-backfill` (instruments, calendar, then candles with the default range).

- [ ] **Step 1: Write the failing tests** in `test_ingest.py`. Use fake providers (in-memory classes satisfying the protocols) and the SQLite `session` fixture's sessionmaker.
- `test_ingest_candles_twice_writes_nothing_new`: the first run returns N > 0, and the second run returns 0. Both `ingestion_runs` rows are `COMPLETED`, with `rows_written` N and 0.
- `test_ingest_candles_continues_after_symbol_failure`: the fake provider raises for `"TCS"`, but `"INFY"` is still written, and the run row records the TCS error.
- `test_ingest_fo_bhavcopy_skips_missing_days`: the fake returns `None` for one of 3 days, and contracts are written for 2.
- `test_ingest_fo_bhavcopy_series_is_raw`: the written series has `source == "nse_bhavcopy"` and `is_adjusted is False`.
- `test_default_symbols_env_override`: with `monkeypatch.setenv("BISON_INGEST_SYMBOLS","NIFTY,TCS")`, the result is `["NIFTY","TCS"]`.

- [ ] **Step 2: Run them to make sure they fail**

Run `python -m pytest tests/unit/market_data/test_ingest.py -v`. Expected: FAIL.

- [ ] **Step 3: Implement `IngestionService` and the CLI**

- [ ] **Step 4: Run the tests and make sure they pass**

Run `python -m pytest tests/unit/market_data -q`. Expected: PASS.

- [ ] **Step 5: Do a live end-to-end run against Docker TimescaleDB**

With `DATABASE_URL` set to the docker Postgres:

```bash
python -m app.domains.market_data.ingest instruments
python -m app.domains.market_data.ingest calendar --year 2026
python -m app.domains.market_data.ingest candles --symbols NIFTY,RELIANCE --timeframes 5m,1d
```

Expected:
- thousands of instruments
- 10+ holidays
- NIFTY 5m about 59 days × 75 bars
- `1d` going back years

- [ ] **Step 6: Add scheduling**

Add a docker-compose service `ingest`. It uses the api image and runs this command:

```
sh -c "while true; do python -m app.domains.market_data.ingest daily; sleep 86400; done"
```

Put it under `profiles: ["ingest"]` so it doesn't start by default. Document the cron alternative in the README (Task 10).

- [ ] **Step 7: Commit** with message `feat(market-data): ingestion service, CLI and daily job`.

---

### Task 7: Read service (resolution, adjustment, quality, hashing)

**Files:**
- Create: `app/domains/market_data/service.py`, `app/domains/market_data/hashing.py`
- Modify: `app/domains/market_data/loader.py`
- Test: `tests/unit/market_data/test_service.py`. Update `tests/unit/backtesting/test_engine_enhancements.py` only if it relied on the removed default file.

**Interfaces:**
- `hashing.py` produces `content_hash(df: pd.DataFrame) -> str`. It takes the SHA-256 hex of the CSV of `["timestamp","open","high","low","close","volume"]` (plus `oi` if present), written with `to_csv(index=False, float_format="%.6f", date_format="%Y-%m-%d %H:%M:%S")`.
- `loader.py` changes:
  - Delete `DEFAULT_DATASET_FILE`.
  - `resolve_dataset_path` raises `DatasetNotFoundError` for symbols not in `DATASET_FILES`.
  - Extend `DataQualityReport` with `expected_bars: int = 0` and `missing_pct: float = 0.0`.
  - Everything else stays as it is (fixture mode).
- `service.py` produces a dataclass `LoadedSeries(df: pd.DataFrame, report: DataQualityReport, instrument_symbol: str, instrument_id: str | None, timeframe: str, source: str, is_adjusted: bool, adjustment_applied: bool, range_start: datetime, range_end: datetime, available_start: datetime, available_end: datetime, content_hash: str)`.
- `service.py` also produces `async def load_series(session: AsyncSession, symbol: str, timeframe: str, start: datetime | None = None, end: datetime | None = None, adjust: bool = True) -> LoadedSeries`:
  - **`db` mode:**
    1. `repo.resolve(symbol)`.
    2. Look up `repo.series(...)`. If none exists, raise `DatasetNotFoundError("No {tf} data for {symbol}; run ingest.")`.
    3. Read the range. If it's empty, raise `DatasetNotFoundError` with a message that includes `available {first_ts} → {last_ts}`.
  - **`fixtures` mode:** use `MarketDataLoader.load_for_instrument(symbol.upper(), timeframe)`, filter by range, and set `source="fixture"`, `is_adjusted=True` and `instrument_id=None`.
    - Unknown symbols (not in `DATASET_FILES`, after alias normalisation `NIFTY50` / `NIFTY 50` → `NIFTY`) raise `InstrumentNotFoundError`.
  - **Adjustment:** only when `adjust and not is_adjusted and segment == "EQ"`, via `apply_adjustments` with that instrument's corporate actions. Record `adjustment_applied`.
  - **Quality:**
    - Run the existing `MarketDataLoader.process_and_validate`.
    - Count missing bars with `count_missing` and the NSE holidays in range (`fixtures` mode uses an empty holiday set). Set `expected_bars`, `missing_candles` and `missing_pct`.
    - Status is `WARNING` if anything is missing. If `missing_pct > max_missing_pct()`, raise `DataQualityError` with expected, missing and percentage in the message.
  - **Frame shape:** the returned `df["timestamp"]` uses the `"%Y-%m-%d %H:%M:%S"` strings the engine already expects. Compute `content_hash` on the final frame.

- [ ] **Step 1: Write the failing tests** in `test_service.py`, using the SQLite session with `BISON_MARKET_DATA=db` set via monkeypatch and seeded candles, holidays and actions:
- `test_load_series_unknown_symbol`: raises `InstrumentNotFoundError`.
- `test_load_series_no_series`: a resolved symbol with no candles raises `DatasetNotFoundError` whose message contains `"run ingest"`.
- `test_load_series_range_outside_data_names_available_range`: candles on Jan 5–6 and a request for Feb gives `DatasetNotFoundError`, with `"2026-01-05"` in the message.
- `test_load_series_partial_overlap_returns_overlap`: candles Jan 5–6 and a request for Jan 6–10 returns only Jan 6 bars, with `available_start` on Jan 5.
- `test_holiday_not_counted_missing`: full 5m sessions on Jan 23 (Fri) and Jan 27 (Tue), with Jan 26 a holiday, gives `report.missing_candles == 0` and `expected_bars == 150`.
- `test_too_many_missing_raises`: with `BISON_MAX_MISSING_PCT=20` and a session missing 30 of 75 bars, it raises `DataQualityError`.
- `test_raw_series_adjusted_once`: a raw EQ series with a split action gives `adjustment_applied is True` and halved earlier prices. A Yahoo (`is_adjusted=True`) series with the same action gives `adjustment_applied is False` and unchanged prices.
- `test_content_hash_stable_and_sensitive`: two loads of the same data give the same hash. Changing one close via `upsert_candles` gives a different hash.
- `test_fixture_mode_alias_and_no_fallback`: in `fixtures` mode, `"NIFTY50"` loads, and `"UNKNOWN"` raises `InstrumentNotFoundError`.

- [ ] **Step 2: Run them to make sure they fail**

Run `python -m pytest tests/unit/market_data/test_service.py -v`. Expected: FAIL.

- [ ] **Step 3: Implement `hashing.py` and `service.py`, and change `loader.py`**

- [ ] **Step 4: Run the full suite**

Run `python -m pytest tests/ -q`. Expected: all pass.

- [ ] **Step 5: Commit** with message `feat(market-data): async read service with adjustment, calendar-aware quality and content hash`.

---

### Task 8: Backtest integration (date range, two-stage identity, dataset record)

**Files:**
- Modify: `app/domains/backtesting/configuration.py`, `app/domains/backtesting/routes.py`, `app/domains/jobs/worker.py`
- Test: `tests/integration/orchestration/test_market_data_identity.py`. Update the existing orchestration tests only where they assert the old identity call signature.

**Interfaces:**
- Consumes `load_series` and `LoadedSeries` (Task 7).
- `BacktestConfiguration` gains `price_adjustment: Literal["adjusted","raw"] = "adjusted"`. It already has `start_datetime`/`end_datetime` (ISO strings).
- `RunIdentityCalculator` changes:
  - Add `calculate_config_identity(config, strategy_dsl_version, cost_profile_version=1) -> str`. It's the same canonical dict without `dataset_content_hash`, with `price_adjustment` added.
  - `calculate_run_identity(...)` adds `price_adjustment` to its dict. Its default `dataset_content_hash` stays for backward compatibility.
- `CreateBacktestRequest` gains `start_date: Optional[date] = None`, `end_date: Optional[date] = None` and `price_adjustment: Literal["adjusted","raw"] = "adjusted"`. It validates `start_date <= end_date`, or returns 422.
- **Submission** (`routes.py`):
  - The `start_datetime` and `end_datetime` stored in the configuration are `f"{start_date} 00:00:00"` and `f"{end_date} 23:59:59"` when the dates are given, and `None` otherwise.
  - Compute the `config_identity` and use it for the duplicate-active-run check: `BacktestRunModel.config_identity == config_identity`.
  - Store it on the run, and set `run_identity` to `None` until the worker sets it.
- **Worker** (`worker.py`, step 5):
  - Replace `MarketDataLoader.load_for_instrument` with `await load_series(db, dsl.instrument.symbol, config.timeframe, start, end, adjust=config.price_adjustment == "adjusted")`. Do this before the existing `await db.commit()`, so the read happens inside the read transaction.
  - Then set `backtest_run.run_identity = calculate_run_identity(config, version, dataset_content_hash=series.content_hash)`.
  - Insert a `DatasetModel` row (`name=f"{symbol} {tf} {range}"`, plus symbol, timeframe, `instrument_id`, source, `is_adjusted`, `range_start`, `range_end`, `content_hash`, `row_count`) and set `backtest_run.dataset_id`.
  - Write `{"data_source","is_adjusted","adjustment_applied","range_start","range_end","missing_candles","expected_bars"}` into `execution_metrics_json["data"]`.
  - `InstrumentNotFoundError`, `DatasetNotFoundError` and `DataQualityError` fail the run as non-retryable, with their `error_code`. Follow the existing error classification in `orchestrator`/`state_machine`.
- The results DTO (`routes.py`) exposes `data: Optional[dict]` taken from `execution_metrics_json["data"]`.

- [ ] **Step 1: Write the failing tests** in `test_market_data_identity.py`. Follow the existing `test_worker_execution.py` setup in fixture mode, since fixture data is deterministic.
- `test_submit_sets_config_identity_not_run_identity`: right after submission, `config_identity` is a 64-character hex string and `run_identity is None`.
- `test_duplicate_active_run_blocked_by_config_identity`: two identical submissions while the first is QUEUED return the same id.
- `test_worker_sets_run_identity_and_dataset`: after the run completes, `run_identity` is 64-character hex, `dataset_id` points to a `datasets` row with that `content_hash`, and `execution_metrics_json["data"]["data_source"] == "fixture"`.
- `test_same_range_same_run_identity`: two completed runs with the same configuration have equal `run_identity`.
- `test_changed_data_changes_run_identity_not_config_identity` (Review Focus 5):
  - Monkeypatch `load_series` so the second run returns a frame with one close changed.
  - The two runs have equal `config_identity` and different `run_identity`.
- `test_date_range_validation`: `start_date > end_date` returns 422.
- `test_unknown_symbol_fails_run_with_code`: a strategy on `"UNKNOWN"` ends `FAILED` with `error_code == "INSTRUMENT_NOT_FOUND"` and is not retried.

- [ ] **Step 2: Run them to make sure they fail**

Run `python -m pytest tests/integration/orchestration/test_market_data_identity.py -v`. Expected: FAIL.

- [ ] **Step 3: Implement the configuration, route and worker changes**

- [ ] **Step 4: Run the full suite**

Run `python -m pytest tests/ -q`. Expected: all pass.

- [ ] **Step 5: Commit** with message `feat(backtest): date ranges, two-stage run identity and dataset provenance`.

---

### Task 9: Instruments API

**Files:**
- Modify: `app/domains/instruments/routes.py`
- Test: `tests/unit/market_data/test_instruments_api.py`. `tests/test_api.py::test_list_instruments` must keep passing.

**Interfaces:**
- Remove the hardcoded `INDIAN_INSTRUMENTS` list.
- `GET /instruments?q=&segment=&limit=50`:
  - `limit` is between 1 and 500.
  - The query matches `symbol` or `name` with case-insensitive `LIKE` (prefix on symbol ranks first) via `repo.search_instruments`.
  - With no `q`, it lists `INDEX` rows first, then `EQ` rows, ordered by symbol.
  - The response keeps the `InstrumentDTO` fields (`symbol`, `name`, `exchange`, `lot_size`, `tick_size`, `timeframes`) and adds `segment`, `expiry`, `strike` and `option_type`.
  - `timeframes` lists the stored series timeframes in `db` mode, and `["5m","15m","1h","1d"]` in fixture mode.
- `GET /instruments/{symbol}/coverage` returns `[{timeframe, source, is_adjusted, first_ts, last_ts, row_count}]`, or 404 for unknown symbols. Fixture mode returns the fixture's range with `source "fixture"`.
- `GET /instruments/{symbol}/candles` gains `start`/`end` (ISO dates) and uses `load_series`. It maps `InstrumentNotFoundError` to 404, `DatasetNotFoundError` to 404 with its message, and `DataQualityError` to 422. `limit` still applies to the tail.

- [ ] **Step 1: Write the failing tests** in `test_instruments_api.py`, using a TestClient with a `get_db` override pointing at the SQLite fixture DB:
- `test_list_indices_first`: the first 3 results are `NIFTY`, `BANKNIFTY` and `FINNIFTY` (in any order), each with `segment "INDEX"`.
- `test_search_by_prefix`: `?q=rel` puts `RELIANCE` first.
- `test_segment_filter`: `?segment=OPT` returns only rows with `option_type` set.
- `test_coverage_unknown_404`.
- `test_candles_alias_symbol`: `/instruments/NIFTY50/candles` returns 200 in fixture mode.

- [ ] **Step 2: Run them to make sure they fail**

Run `python -m pytest tests/unit/market_data/test_instruments_api.py -v`. Expected: FAIL.

- [ ] **Step 3: Implement the routes**

- [ ] **Step 4: Run the full suite**

Run `python -m pytest tests/ -q`. Expected: all pass.

- [ ] **Step 5: Commit** with message `feat(api): database-backed instrument search, coverage and ranged candles`.

---

### Task 10: Web app, docs and final verification

**Files:**
- Modify: `apps/web/lib/api.ts`, `apps/web/components/VisualBuilder.tsx`, `apps/web/components/RunBacktestModal.tsx`, `apps/web/components/PerformanceDashboard.tsx`, `README.md`, `docs/architecture/system-overview.md`
- Create: `apps/web/lib/dateRange.ts`, `apps/web/lib/dateRange.test.ts`

**Interfaces:**
- `api.ts`:
  - `instruments(params?: { q?: string; segment?: string; limit?: number })`
  - `coverage(symbol: string): Promise<Coverage[]>`, where `Coverage = { timeframe; source; is_adjusted; first_ts; last_ts; row_count }`
  - the create-backtest payload gains `start_date?`, `end_date?` and `price_adjustment?`
  - the result type gains `data?: { data_source; is_adjusted; adjustment_applied; range_start; range_end; missing_candles; expected_bars }`
- `dateRange.ts` provides `defaultRange(cov: Coverage[], timeframe: string): { start: string; end: string } | null`, which returns the matching timeframe's `first_ts`/`last_ts` as `YYYY-MM-DD`, or `null` if there's no coverage for that timeframe.
- `VisualBuilder`: the instrument picker becomes a search box. It debounces 250ms, calls `api.instruments({ q })`, and shows the 8 default instruments when the box is empty. Keep the existing selected-chip look.
- `RunBacktestModal`: on open, it fetches `coverage(symbol)` and fills start/end date inputs from `defaultRange`, with min/max limited to the coverage. If there's no coverage, it shows "No data for this timeframe yet — run the data download" and disables Run. It sends `start_date`/`end_date`.
- `PerformanceDashboard`: the report header shows `range_start → range_end`, the source, adjusted or raw, and "N missing bars" when that's above 0.

- [ ] **Step 1: Write a failing vitest** in `dateRange.test.ts`:
- with coverage for `5m` from `2026-10-01 09:15:00` to `2026-12-12 15:25:00`, `defaultRange(cov,'5m')` returns `{ start: '2026-10-01', end: '2026-12-12' }`
- `defaultRange(cov,'1h')` returns `null`

- [ ] **Step 2: Run it to make sure it fails**

Run `cd apps/web && npm test`. Expected: FAIL.

- [ ] **Step 3: Implement `dateRange.ts`, the `api.ts` changes and the three components**

- [ ] **Step 4: Run the web tests and build**

Run `cd apps/web && npm test && npm run build`. Expected: the tests pass and the build succeeds.

- [ ] **Step 5: Update the docs**

- `README.md`: replace the "Market data" section. Cover:
  - the free sources and their limits (Yahoo 5m about 60 days, growing daily)
  - `BISON_MARKET_DATA`, `BISON_MAX_MISSING_PCT` and `BISON_INGEST_SYMBOLS`
  - the `ingest` commands and `make ingest-backfill` / `make ingest-daily`
  - the `ingest` compose profile and a cron line: `30 18 * * 1-5 cd /path/apps/api && python -m app.domains.market_data.ingest daily`
  - that local SQLite dev runs in fixture mode
- `system-overview.md`: add the market data layer to the diagram and text.

- [ ] **Step 6: Run the end-to-end check in Docker**

Run:

```bash
docker-compose up --build -d
make ingest-backfill
```

Then, in the web app:
- create a NIFTY 5m strategy
- confirm the modal prefills about 59 days
- run the backtest and confirm it completes
- confirm the report shows source `yahoo` and the range

- [ ] **Step 7: Run the full backend suite with the Timescale test enabled**

Run:

```bash
cd apps/api
TEST_DATABASE_URL=postgresql+asyncpg://bison_user:bison_password@localhost:5432/bison_db \
  python -m pytest tests/ -q
```

Expected: all pass, with none skipped.

- [ ] **Step 8: Commit** with message `feat(web): instrument search, backtest date range, data provenance; docs`.
