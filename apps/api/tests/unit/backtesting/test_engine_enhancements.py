"""
Regression tests for engine behaviour added while completing the platform:
exit-rule evaluation, Bollinger/MACD outputs, graceful sizing failures, intraday session
square-off, cooperative cancellation, and dataset resolution/resampling.
"""

import pandas as pd
import pytest

from app.domains.strategies.schemas import StrategyDSL
from app.domains.backtesting.engine import BacktestEngine, CostModelConfig
from app.domains.backtesting.costs import SlippageType
from app.domains.backtesting.state_machine import JobCancelledError
from app.domains.market_data.loader import MarketDataLoader, resample_ohlcv, resolve_dataset_path
from app.domains.risk.models import RiskEventType

FREE = CostModelConfig(slippage_type=SlippageType.ZERO, brokerage_per_order=0.0, brokerage_percent_cap=0.0)


def _bars(closes, day="2026-08-03", start_minute=15):
    rows = []
    for i, c in enumerate(closes):
        minute = start_minute + 5 * i
        ts = f"{day} {9 + minute // 60:02d}:{minute % 60:02d}:00"
        rows.append({"timestamp": ts, "open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 100})
    return pd.DataFrame(rows)


def _strategy(entry, exit_conditions=None, eod=False, sizing=None):
    return StrategyDSL(
        name="t",
        instrument={"symbol": "NIFTY", "timeframe": "5m"},
        entry={"operator": "AND", "conditions": entry},
        exit={"operator": "OR", "conditions": exit_conditions or []},
        risk={"end_of_day_exit": eod},
        position_sizing=sizing or {"type": "FIXED_QUANTITY", "value": 1},
    )


CLOSE_GT_100 = [{"left": {"type": "price", "field": "close"}, "operator": "GREATER_THAN",
                 "right": {"type": "constant", "value": 100}}]


def test_exit_rules_close_position_on_next_bar_open():
    df = _bars([101, 102, 103, 120, 125, 126])
    exit_rule = [{"left": {"type": "price", "field": "close"}, "operator": "GREATER_THAN",
                  "right": {"type": "constant", "value": 110}}]
    res = BacktestEngine(_strategy(CLOSE_GT_100, exit_rule), cost_config=FREE).run(df)

    first = res.trades[0]
    assert first.entry_price == 102  # signal on bar 0 -> fills bar 1 open
    assert first.exit_reason == "EXIT_RULE_TRIGGERED"
    assert first.exit_time == df.iloc[4]["timestamp"]  # exit signal on bar 3 close -> bar 4 open
    assert first.exit_price == 125


def test_bollinger_band_operand_is_computed():
    closes = [100 + (i % 5) for i in range(40)]
    bb_lower = {"type": "indicator", "name": "BB", "parameters": {"period": 20, "std_dev": 2, "band": "lower"}}
    entry = [{"left": {"type": "price", "field": "close"}, "operator": "GREATER_THAN", "right": bb_lower}]
    res = BacktestEngine(_strategy(entry), cost_config=FREE).run(_bars(closes))
    assert res.total_trades >= 1
    assert any(k.startswith("BB_") for k in res.trades[0].entry_indicators)


def test_insufficient_capital_is_recorded_not_raised():
    df = _bars([101, 102, 103, 104])
    sizing = {"type": "PERCENT_OF_CAPITAL", "value": 1}  # 1% of 100 capital cannot buy a 100+ share
    res = BacktestEngine(_strategy(CLOSE_GT_100, sizing=sizing), initial_capital=100.0, cost_config=FREE).run(df)
    assert res.total_trades == 0
    assert any(ev.event_type == RiskEventType.INSUFFICIENT_CAPITAL for ev in res.risk_events)


def test_intraday_square_off_fills_on_last_bar_of_each_session():
    day1 = _bars([101 + i for i in range(10)], day="2026-08-03")
    day2 = _bars([111 + i for i in range(10)], day="2026-08-04")
    df = pd.concat([day1, day2], ignore_index=True)
    res = BacktestEngine(_strategy(CLOSE_GT_100, eod=True), cost_config=FREE).run(df)

    eod_trades = [t for t in res.trades if t.exit_reason == "END_OF_DAY_EXIT"]
    assert eod_trades, "expected session square-off exits"
    for t in eod_trades:
        # Exits fill on the session's final bar, never on the next day's open.
        assert t.exit_time.split(" ")[0] == t.entry_time.split(" ")[0]
        assert t.exit_time.endswith("10:00:00")


def test_cancellation_check_aborts_simulation():
    df = _bars([101 + i for i in range(30)])
    engine = BacktestEngine(_strategy(CLOSE_GT_100), cost_config=FREE,
                            cancellation_check=lambda: True, progress_interval=1)
    with pytest.raises(JobCancelledError):
        engine.run(df)


def test_progress_callback_reaches_total():
    seen = []
    df = _bars([101 + i for i in range(30)])
    BacktestEngine(_strategy(CLOSE_GT_100), cost_config=FREE,
                   progress_callback=lambda p, t: seen.append((p, t)), progress_interval=10).run(df)
    assert seen[-1] == (30, 30)


def test_dataset_resolution_and_resampling():
    path = resolve_dataset_path("BANKNIFTY")
    assert path.endswith("banknifty_5m.csv")

    df5, _ = MarketDataLoader.load_for_instrument("NIFTY", "5m")
    df15, _ = MarketDataLoader.load_for_instrument("NIFTY", "15m")
    df1d = resample_ohlcv(df5, "1d")
    assert len(df15) * 3 == len(df5)
    assert df15.iloc[0]["timestamp"].endswith("09:15:00")
    assert df15.iloc[0]["high"] == df5.iloc[0:3]["high"].max()
    assert len(df1d) == df5["timestamp"].str[:10].nunique()

    with pytest.raises(ValueError):
        resample_ohlcv(df5, "1m")
