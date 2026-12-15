# Market data layer — rulings and deferred items

Recorded while executing docs/superpowers/plans/2026-12-15-market-data-layer.md. Items marked FIXED were resolved in the final fix wave (aec0aaa..884b0d4).

## Rulings
- Ruling 1: T8 may update existing orchestration tests that assert run_identity at submission to assert config_identity instead — spec decision 1 mandates two-stage identity — cost if wrong: test churn only.
- Ruling 2: T2 reference lot sizes: implementer may fetch the latest NSE F&O bhavcopy once by hand; if network fails, use best-known current values with a dated comment saying "overwritten by ingest instruments" — values are overwritten by ingestion anyway — cost if wrong: wrong lot sizes in fixture mode until first ingest.
- Ruling 3: Docker daemon is not running; live Docker/Timescale verification steps (T1 step 8, T6 step 5 DB part, T10 step 6–7) are skipped by implementers and recorded as unverified; Timescale test still written (skips without TEST_DATABASE_URL), CI covers it — cost if wrong: hypertable/migration bugs surface only in CI or on the user's first docker run. Live network smoke tests (Yahoo/NSE without DB) still attempted.
- Ruling 4: uq_instrument_contract becomes (exchange, symbol) — contract symbols encode expiry/strike/type; NULL-including key would not dedupe EQ/INDEX rows nor support ON CONFLICT — cost if wrong: none expected. Sent to T1 implementer before review.
- Ruling 5: contract symbol format becomes f"{underlying}{expiry:%d%b%y}{'FUT' if fut else f'{strike:g}{opt}'}".upper() (e.g. NIFTY29DEC2624000CE, NIFTY29DEC26FUT) for ALL contracts — plan's %y%b collided for weekly expiries (390 dup symbols in 20261214 file) and would overwrite contracts under the (exchange,symbol) key — cost if wrong: symbol cosmetics only. Sent to T3 implementer before review.
- Ruling 6: live ingest check runs against throwaway SQLite file DB since Docker is down — cost if wrong: Postgres-specific upsert paths unexercised live.
- Ruling 7: Critical 1 fixed at read time — for is_adjusted series apply actions to bars with ts < ex_date AND ingested_at < ex_date (uses stored data, no schema change) — cost if wrong: a re-fetched-but-unchanged bar keeps old ingested_at and gets adjusted though Yahoo already adjusted it... mitigated because a post-split re-fetch changes values, which moves ingested_at.
- Ruling 8: Important 5 — for days in years with no holiday rows, don't count missing bars (mark calendar unavailable in the report) rather than seeding historical holiday lists — cost if wrong: gaps in pre-current-year data go unflagged.

## Deferred minors
- Task 1: minor (deferred): 007 downgrade leaves instruments.exchange NOT NULL w/ default (not exact old shape)
- Task 1: minor (deferred): 007 downgrade drop of uq_instrument_contract untested on Postgres
- Task 1: minor (deferred): test_timescale.py creates tables on target DB and never drops them
- Task 1: minor (deferred): full fresh-DB chain 001→007 not exercised end-to-end on any dialect (005 SQLite-incompatible, no Docker) — final review / CI — FIXED
- Task 2: minor (deferred): empty df on new series claims ownership with null range
- Task 2: minor (deferred): same-source upsert with different is_adjusted silently flips flag
- Task 2: minor (deferred): NaN OHLCV breaks 0-on-reingest (Yahoo provider T5 drops NaN rows; check)
- Task 2: minor (deferred): tz-aware timestamps not guarded in upsert_candles
- Task 2: minor (deferred): corp-action symbol lookup ignores exchange
- Task 2: minor (deferred): repository commits inside each method — no caller-composed transactions (T6 note)
- Task 2: minor (deferred): lot sizes in reference.py unverified by reviewer (implementer claims 2026-12-14 bhavcopy)
- Task 2: minor (deferred): force with empty frame wipes series (consistent with "replaces whole series"; T6 must not pass force with empty frames)
- Task 3: minor (deferred): fetch_instruments builds per-contract frames just to get lot sizes (slow on full file)
- Task 3: minor (deferred): retries only on TimeoutException, not other TransportError (connection resets) — FIXED
- Task 3: minor (deferred): {strike:g} 6 sig digits could collide for odd decimal strikes (plan-mandated)
- Task 3: minor (deferred): no test for retry exhaustion / no-bhavcopy-in-7-days path (lot sizes silently unpatched)
- Task 3: minor (deferred): missing UDiFF column raises bare KeyError
- Task 4: minor (deferred): bonus regex misses "Bonus Issue 1:1" phrasing (plan-mandated regex) — could drop real bonuses — FIXED
- Task 4: minor (deferred): price_factor ZeroDivisionError aborts whole corp-action parse; no dedupe of repeated (symbol, ex_date)
- Task 4: minor (deferred): parse_holidays returns [] silently for non-current years
- Task 4: minor (deferred): astype(float) inside per-action loop; no direct test of missing clamp / duplicate timestamps counted as actual
- Task 5: minor (deferred): volume may stay float after fillna(0); per-element time filter slow; no 15m/1h clamp tests; chunk continuity not asserted; special-session bars dropped
- Task 6: minor (deferred): ingest reaches into provider's private _http for NIFTY50 list; untested
- Task 6: minor (deferred): per-contract commits make F&O backfills slow (hours for months)
- Task 6: minor (deferred): CLI exits 0 on partial failure, summary omits failed count — FIXED
- Task 6: minor (deferred): no tests for ingest_daily, incremental last_ts branch, CLI parsing
- Task 6: minor (deferred): datetime.now() host-local instead of IST; utcnow deprecated — FIXED
- Task 6: minor (deferred): ingest_candles duplicates _tracked; provider name hardcoded "yahoo"; --from>--to silently 0; BaseException leaves run RUNNING
- Task 7: minor (deferred): adjustment_applied=True even when no corporate actions exist (means "path ran")
- Task 7: minor (deferred): nested holidays_fn duplicated per branch; max_missing_pct read twice; test gaps (fixture out-of-range, holiday+missing combined)
- Task 8: minor (deferred): no end-to-end test submitting start_date/end_date through the route (23:59:59 end + range metrics untested via route)
- Task 8: minor (deferred): submission test pairs config_identity/run_identity checks across two different runs; duplicate test seeds QUEUED row by hand
- Task 8: minor (deferred): a new DatasetModel row per completed run, not deduped by content_hash
- Task 9: minor (deferred): LIKE wildcards in q not escaped (q=_ / % match everything)
- Task 9: minor (deferred): symbol case-insensitivity relies on stored upper-case symbols
- Task 9: minor (deferred): /instruments N+1 coverage query per row in db mode; fixture coverage loads 4 CSVs per request
- Task 9: minor (deferred): no tests for fixture-mode equity coverage [] / bad timeframe 400; test_api asyncio.run at import
- Task 10: minor (deferred): instrument search — in-flight stale responses can overwrite newer results (no cancel flag)
- Task 10: minor (deferred): empty-query instruments fetch has no limit=8; fetch errors swallowed
- Task 10: minor (deferred): modal shows "No data" copy on network/strategy-load failure
- Task 10: minor (deferred): dashboard renders raw range strings; README "91 tests" count stale — FIXED
