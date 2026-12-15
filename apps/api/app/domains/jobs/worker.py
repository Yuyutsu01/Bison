"""
Background Job Worker Module.

Executes backtest simulations asynchronously, decoupling calculation loads from the FastAPI server.
Coordinates lifecycle transitions, live progress reporting, cooperative cancellation,
error classification, and atomic persistence of quantitative simulation results.

Execution model:
- The CPU-bound simulation runs in a worker thread (asyncio.to_thread) so the event loop
  stays responsive for API requests.
- While it runs, a monitor loop persists progress and watches for a CANCELLING status set by
  the cancel endpoint; cancellation is signalled to the engine through a threading.Event and
  honoured inside the bar loop.
- Results are written in one transaction; on any failure that transaction is rolled back and
  only the FAILED status is recorded, so partial results never leak into the database.
"""

import asyncio
import logging
import threading
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, Optional


from app.db.session import AsyncSessionLocal as AsyncSessionMaker
from app.db.models import (
    BacktestRunModel, StrategyVersionModel, TradeModel,
    OrderModel, ExecutionModel, PortfolioModel, PositionModel,
    PortfolioSnapshotModel, RiskEventModel, TransactionCostModel,
    CostProfileVersionModel, DatasetModel
)
from app.domains.strategies.schemas import StrategyDSL
from app.domains.market_data.service import load_series
from app.domains.backtesting.configuration import BacktestConfiguration, RunIdentityCalculator, ENGINE_VERSION
from app.domains.backtesting.orchestrator import BacktestOrchestrator
from app.domains.backtesting.state_machine import (
    BacktestStatus, BacktestStateMachine, JobCancelledError, RawPricesUnavailableError,
    StrategyNotFoundError
)
from app.domains.costs.models import CostProfileVersion, AssetClass, BrokerageModel
from app.domains.costs.seed import DEFAULT_COST_PROFILE_VERSION_ID

logger = logging.getLogger("bison.worker")

MONITOR_INTERVAL_SECONDS = 0.5


def _json_safe(value: Any) -> Any:
    """Recursively converts Decimals/Enums into JSON-serialisable primitives."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    return value


def _enum_str(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value)


def _to_domain_cost_profile(cpv_model: CostProfileVersionModel) -> CostProfileVersion:
    return CostProfileVersion(
        id=cpv_model.id,
        profile_id=cpv_model.cost_profile_id,
        name=cpv_model.name,
        version=cpv_model.version,
        effective_from=cpv_model.effective_from,
        effective_to=cpv_model.effective_to,
        asset_class=AssetClass(cpv_model.asset_class),
        brokerage_model=BrokerageModel(cpv_model.brokerage_model),
        brokerage_rate=cpv_model.brokerage_rate,
        brokerage_cap=cpv_model.brokerage_cap,
        brokerage_flat=cpv_model.brokerage_flat,
        stt_buy_rate=cpv_model.stt_buy_rate,
        stt_sell_rate=cpv_model.stt_sell_rate,
        exchange_charge_rate=cpv_model.exchange_charge_rate,
        sebi_fee_rate=cpv_model.sebi_fee_rate,
        stamp_duty_rate=cpv_model.stamp_duty_rate,
        gst_rate=cpv_model.gst_rate
    )


async def _monitor_progress(run_id: str, state: Dict[str, Any], cancel_event: threading.Event) -> None:
    """Persists live progress and propagates CANCELLING requests to the simulation thread."""
    async with AsyncSessionMaker() as mon:
        run = await mon.get(BacktestRunModel, run_id, populate_existing=True)
        if run is None:
            return
        if run.status == BacktestStatus.CANCELLING.value:
            cancel_event.set()
        run.processed_bars = int(state["processed"])
        run.total_bars = int(state["total"])
        run.progress = float(min(state["pct"], 99.0))
        await mon.commit()


async def execute_backtest_job(backtest_run_id: str) -> None:
    """
    Executes backtest job asynchronously with state management and atomic persistence.
    """
    logger.info(f"Worker received backtest job: {backtest_run_id}")

    async with AsyncSessionMaker() as db:
        backtest_run = await db.get(BacktestRunModel, backtest_run_id)
        if not backtest_run:
            logger.error(f"Backtest run {backtest_run_id} not found in database.")
            return

        # Check if already cancelled before starting
        if backtest_run.status == BacktestStatus.CANCELLED.value:
            logger.info(f"Backtest {backtest_run_id} was already cancelled before execution.")
            return

        try:
            # 1. State Transition: QUEUED -> RUNNING
            BacktestStateMachine.validate_transition(backtest_run.status, BacktestStatus.RUNNING.value)
            backtest_run.status = BacktestStatus.RUNNING.value
            backtest_run.started_at = datetime.utcnow()
            await db.commit()

            # 2. Load Strategy Version DSL
            version_model = await db.get(StrategyVersionModel, backtest_run.strategy_version_id)
            if not version_model:
                raise StrategyNotFoundError(f"Associated Strategy Version '{backtest_run.strategy_version_id}' not found.")

            dsl = StrategyDSL(**version_model.dsl_json)

            # 3. Load or Build BacktestConfiguration
            config_dict = backtest_run.configuration_json or {}
            config = BacktestConfiguration(
                strategy_version_id=backtest_run.strategy_version_id,
                dataset_id=config_dict.get("dataset_id", "DEFAULT_NIFTY_5M"),
                instrument_id=config_dict.get("instrument_id", dsl.instrument.symbol),
                timeframe=config_dict.get("timeframe", dsl.instrument.timeframe.value),
                initial_capital=backtest_run.initial_capital,
                slippage_type=config_dict.get("slippage_type", "ZERO"),
                slippage_value=config_dict.get("slippage_value", 0.0),
                cost_profile_version_id=backtest_run.cost_profile_version_id,
                start_datetime=config_dict.get("start_datetime"),
                end_datetime=config_dict.get("end_datetime"),
                price_adjustment=config_dict.get("price_adjustment", "adjusted"),
                engine_version=config_dict.get("engine_version", ENGINE_VERSION)
            )

            # 4. Resolve Cost Profile Version (explicit selection, else seeded default)
            cost_version_domain: Optional[CostProfileVersion] = None
            cpv_id = backtest_run.cost_profile_version_id or DEFAULT_COST_PROFILE_VERSION_ID
            cpv_model = await db.get(CostProfileVersionModel, cpv_id)
            if cpv_model:
                cost_version_domain = _to_domain_cost_profile(cpv_model)

            # 5. Load Market Data for the strategy's instrument and timeframe. This happens
            # before the commit below so the read stays inside the read transaction.
            start = datetime.fromisoformat(config.start_datetime) if config.start_datetime else None
            end = datetime.fromisoformat(config.end_datetime) if config.end_datetime else None
            series = await load_series(
                db, dsl.instrument.symbol, config.timeframe, start, end,
                adjust=config.price_adjustment == "adjusted"
            )
            if config.price_adjustment == "raw" and series.is_adjusted:
                raise RawPricesUnavailableError(
                    f"Raw prices requested, but the {series.instrument_symbol} {series.timeframe} "
                    f"series from '{series.source}' is pre-adjusted by its provider; raw prices "
                    "are not available. Use price_adjustment='adjusted'."
                )
            df = series.df

            # Stage-two identity: config plus the content hash of the exact frame used.
            backtest_run.run_identity = RunIdentityCalculator.calculate_run_identity(
                config,
                strategy_dsl_version=version_model.version,
                dataset_content_hash=series.content_hash,
            )
            dataset = DatasetModel(
                name=f"{series.instrument_symbol} {series.timeframe} {series.range_start:%Y-%m-%d} to {series.range_end:%Y-%m-%d}",
                symbol=series.instrument_symbol,
                timeframe=series.timeframe,
                instrument_id=series.instrument_id,
                source=series.source,
                is_adjusted=series.is_adjusted,
                range_start=series.range_start,
                range_end=series.range_end,
                content_hash=series.content_hash,
                row_count=len(df),
            )
            db.add(dataset)
            await db.flush()
            backtest_run.dataset_id = dataset.id
            data_info = {
                "data_source": series.source,
                "is_adjusted": series.is_adjusted,
                "adjustment_applied": series.adjustment_applied,
                "range_start": series.range_start.isoformat(sep=" "),
                "range_end": series.range_end.isoformat(sep=" "),
                "missing_candles": series.report.missing_candles,
                "expected_bars": series.report.expected_bars,
            }

            # Close the read transaction so the progress monitor can write (SQLite single-writer).
            await db.commit()

            # 6. Execute Simulation in a worker thread with live progress + cancellation
            state: Dict[str, Any] = {"processed": 0, "total": len(df), "pct": 0.0}
            cancel_event = threading.Event()

            def on_progress(processed: int, total: int, pct: float) -> None:
                state.update(processed=processed, total=total, pct=pct)

            sim_task = asyncio.ensure_future(asyncio.to_thread(
                BacktestOrchestrator.run_simulation,
                df=df,
                strategy=dsl,
                config=config,
                cost_profile_version=cost_version_domain,
                progress_callback=on_progress,
                cancellation_check=cancel_event.is_set
            ))
            while not sim_task.done():
                await asyncio.wait({sim_task}, timeout=MONITOR_INTERVAL_SECONDS)
                if not sim_task.done():
                    try:
                        await _monitor_progress(backtest_run_id, state, cancel_event)
                    except Exception as mon_err:  # progress reporting must never kill the job
                        logger.warning(f"Progress monitor error for {backtest_run_id}: {mon_err}")
            orchestration_out = sim_task.result()

            # A cancel request may have landed after the last bar; honour it.
            await db.refresh(backtest_run)
            if backtest_run.status == BacktestStatus.CANCELLING.value:
                raise JobCancelledError("Backtest execution cancelled by user.")

            res = orchestration_out["result"]
            metrics = dict(orchestration_out["metrics"])
            metrics["total_transaction_costs"] = round(res.total_transaction_costs, 2)
            metrics["profit_factor"] = res.profit_factor
            metrics["timeframe"] = config.timeframe
            metrics["symbol"] = dsl.instrument.symbol
            metrics["data"] = data_info

            # 7. Atomic Persistence of Quantitative Results
            backtest_run.final_capital = res.final_capital
            backtest_run.total_net_pnl = res.total_net_pnl
            backtest_run.total_trades = res.total_trades
            backtest_run.winning_trades = res.winning_trades
            backtest_run.losing_trades = res.losing_trades
            backtest_run.win_rate = res.win_rate
            backtest_run.profit_factor = res.profit_factor
            backtest_run.sharpe_ratio = res.sharpe_ratio
            backtest_run.max_drawdown_percent = res.max_drawdown_percent
            backtest_run.equity_curve_json = [_json_safe(eq.__dict__) for eq in res.equity_curve]
            backtest_run.execution_metrics_json = _json_safe(metrics)
            backtest_run.processed_bars = metrics.get("bars_processed", len(df))
            backtest_run.total_bars = len(df)
            backtest_run.progress = 100.0
            backtest_run.completed_at = datetime.utcnow()
            backtest_run.status = BacktestStatus.COMPLETED.value

            for t in res.trades:
                db.add(TradeModel(
                    backtest_run_id=backtest_run.id,
                    trade_identifier=t.trade_id,
                    symbol=t.symbol,
                    side=t.side,
                    entry_time=t.entry_time,
                    entry_price=t.entry_price,
                    exit_time=t.exit_time,
                    exit_price=t.exit_price,
                    quantity=t.quantity,
                    gross_pnl=t.gross_pnl,
                    net_pnl=t.net_pnl,
                    total_costs=t.total_costs,
                    exit_reason=t.exit_reason,
                    entry_indicators_json=_json_safe(t.entry_indicators),
                    exit_indicators_json=_json_safe(t.exit_indicators)
                ))

            for o in res.orders:
                db.add(OrderModel(
                    id=o.id,
                    backtest_run_id=backtest_run.id,
                    strategy_version_id=backtest_run.strategy_version_id,
                    signal_id=o.signal_id,
                    instrument_id=o.instrument_id,
                    symbol=o.symbol,
                    side=_enum_str(o.side),
                    order_type=_enum_str(o.order_type),
                    quantity=float(o.quantity),
                    status=_enum_str(o.status),
                    execution_policy=_enum_str(o.execution_policy),
                    created_at=o.created_at,
                    eligible_at=o.eligible_at,
                    idempotency_key=o.idempotency_key,
                    rejection_reason=o.rejection_reason,
                    metadata_json=_json_safe(o.metadata)
                ))

            for e in res.executions:
                db.add(ExecutionModel(
                    id=e.id,
                    order_id=e.order_id,
                    backtest_run_id=backtest_run.id,
                    instrument_id=e.instrument_id,
                    symbol=e.symbol,
                    timestamp=e.timestamp,
                    side=_enum_str(e.side),
                    quantity=float(e.quantity),
                    reference_price=float(e.reference_price),
                    execution_price=float(e.execution_price),
                    slippage=float(e.slippage),
                    status=_enum_str(e.status),
                    metadata_json=_json_safe(e.metadata)
                ))

            if res.portfolio:
                port = res.portfolio
                port_model = PortfolioModel(
                    id=port.id,
                    backtest_run_id=backtest_run.id,
                    initial_capital=float(port.initial_capital),
                    cash=float(port.cash),
                    equity=float(port.equity),
                    realized_pnl=float(port.realized_pnl),
                    unrealized_pnl=float(port.unrealized_pnl),
                    total_pnl=float(port.total_pnl),
                    gross_exposure=float(port.gross_exposure),
                    net_exposure=float(port.net_exposure)
                )
                db.add(port_model)
                for p in res.positions:
                    db.add(PositionModel(
                        id=p.id,
                        portfolio_id=port.id,
                        instrument_id=p.instrument_id,
                        symbol=p.symbol,
                        side=_enum_str(p.side),
                        quantity=float(p.quantity),
                        average_entry_price=float(p.average_entry_price),
                        current_price=float(p.current_price),
                        realized_pnl=float(p.realized_pnl),
                        unrealized_pnl=float(p.unrealized_pnl),
                        status=_enum_str(p.status),
                        opened_at=p.opened_at,
                        last_updated_at=p.last_updated_at,
                        holding_bars=p.holding_bars
                    ))

            for snap in res.snapshots:
                db.add(PortfolioSnapshotModel(
                    backtest_run_id=backtest_run.id,
                    timestamp=snap.timestamp,
                    cash=float(snap.cash),
                    equity=float(snap.equity),
                    gross_exposure=float(snap.gross_exposure),
                    net_exposure=float(snap.net_exposure),
                    realized_pnl=float(snap.realized_pnl),
                    unrealized_pnl=float(snap.unrealized_pnl),
                    total_pnl=float(snap.total_pnl),
                    open_position_count=snap.open_position_count
                ))

            for ev in res.risk_events:
                db.add(RiskEventModel(
                    id=ev.id,
                    backtest_run_id=backtest_run.id,
                    position_id=ev.position_id,
                    symbol=ev.symbol,
                    event_type=_enum_str(ev.event_type),
                    timestamp=ev.timestamp,
                    trigger_price=float(ev.trigger_price),
                    reason=ev.reason,
                    metadata_json=_json_safe(ev.metadata)
                ))

            for tc in res.transaction_costs:
                db.add(TransactionCostModel(
                    id=tc.id,
                    execution_id=tc.execution_id,
                    backtest_run_id=backtest_run.id,
                    cost_profile_version_id=tc.cost_profile_version_id,
                    turnover=float(tc.turnover),
                    brokerage=float(tc.brokerage),
                    stt=float(tc.stt),
                    exchange_charges=float(tc.exchange_charges),
                    sebi_fees=float(tc.sebi_fees),
                    stamp_duty=float(tc.stamp_duty),
                    gst=float(tc.gst),
                    other_charges=float(tc.other_charges),
                    total_cost=float(tc.total_cost)
                ))

            # Commit Entire Atomic Unit of Work
            await db.commit()
            logger.info(f"Backtest {backtest_run_id} completed successfully.")

        except JobCancelledError:
            logger.warning(f"Backtest {backtest_run_id} was cancelled.")
            await _mark_terminal(db, backtest_run_id, BacktestStatus.CANCELLED,
                                 "JOB_CANCELLED", "Backtest execution cancelled by user.")

        except Exception as e:
            logger.error(f"Backtest {backtest_run_id} failed with error: {str(e)}", exc_info=True)
            await _mark_terminal(db, backtest_run_id, BacktestStatus.FAILED,
                                 getattr(e, "error_code", "INTERNAL_ENGINE_ERROR"), str(e))


async def _mark_terminal(db, run_id: str, status: BacktestStatus, code: str, message: str) -> None:
    """Discards any partially-added results and records a terminal failure/cancel state."""
    await db.rollback()
    run = await db.get(BacktestRunModel, run_id, populate_existing=True)
    if run is None:
        return
    run.status = status.value
    run.error_code = code
    run.error_message = message[:2000]
    now = datetime.utcnow()
    if status == BacktestStatus.CANCELLED:
        run.cancelled_at = now
    else:
        run.failed_at = now
    await db.commit()
