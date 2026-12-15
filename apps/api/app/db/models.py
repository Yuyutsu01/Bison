"""
SQLAlchemy Relational ORM Models.

Defines persistence schema for Users, Strategies, Strategy Versions, Instruments, Datasets,
Backtest Runs, Executed Trades, Orders, Simulated Executions, Portfolios, Positions,
Portfolio Snapshots, Risk Events, Cost Profiles, Cost Profile Versions, and Transaction Costs.
"""

import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Integer, Float, Boolean, DateTime, Date, ForeignKey, JSON, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from app.db.base import Base


def generate_uuid() -> str:
    return str(uuid.uuid4())


class UserModel(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    strategies = relationship("StrategyModel", back_populates="user", cascade="all, delete-orphan")
    backtests = relationship("BacktestRunModel", back_populates="user", cascade="all, delete-orphan")


class StrategyModel(Base):
    __tablename__ = "strategies"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    current_version = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("UserModel", back_populates="strategies")
    versions = relationship("StrategyVersionModel", back_populates="strategy", cascade="all, delete-orphan")


class StrategyVersionModel(Base):
    __tablename__ = "strategy_versions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    strategy_id = Column(String(36), ForeignKey("strategies.id"), nullable=False)
    version = Column(Integer, nullable=False)
    dsl_json = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    strategy = relationship("StrategyModel", back_populates="versions")
    backtest_runs = relationship("BacktestRunModel", back_populates="strategy_version")


class InstrumentModel(Base):
    __tablename__ = "instruments"
    __table_args__ = (
        UniqueConstraint("exchange", "symbol", "expiry", "strike", "option_type", name="uq_instrument_contract"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    symbol = Column(String(50), index=True, nullable=False)
    exchange = Column(String(20), default="NSE", nullable=False)
    segment = Column(String(20), default="EQ", nullable=False)  # EQ | INDEX | FUT | OPT
    name = Column(String(255), nullable=False)
    isin = Column(String(20), nullable=True)
    underlying_symbol = Column(String(50), nullable=True, index=True)
    expiry = Column(Date, nullable=True)
    strike = Column(Float, nullable=True)
    option_type = Column(String(2), nullable=True)  # CE | PE
    lot_size = Column(Integer, default=1)
    tick_size = Column(Float, default=0.05)
    is_active = Column(Boolean, default=True, nullable=False)
    provider_tokens = Column(JSON, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class InstrumentAliasModel(Base):
    __tablename__ = "instrument_aliases"

    alias = Column(String(100), primary_key=True)  # stored upper-case
    instrument_id = Column(String(36), ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False, index=True)


class CandleModel(Base):
    """OHLCV bar. `ts` is naive IST wall clock of the bar open time."""
    __tablename__ = "candles"

    instrument_id = Column(String(36), ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True)
    timeframe = Column(String(10), primary_key=True)
    ts = Column(DateTime, primary_key=True)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    volume = Column(Float, nullable=False, default=0.0)
    oi = Column(Float, nullable=True)
    source = Column(String(30), nullable=False)
    ingested_at = Column(DateTime, default=datetime.utcnow)


class CandleSeriesModel(Base):
    """One row per (instrument, timeframe): which source owns the series and its extent."""
    __tablename__ = "candle_series"

    instrument_id = Column(String(36), ForeignKey("instruments.id", ondelete="CASCADE"), primary_key=True)
    timeframe = Column(String(10), primary_key=True)
    source = Column(String(30), nullable=False)
    is_adjusted = Column(Boolean, default=False, nullable=False)
    first_ts = Column(DateTime, nullable=True)
    last_ts = Column(DateTime, nullable=True)
    row_count = Column(Integer, default=0)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class TradingHolidayModel(Base):
    __tablename__ = "trading_holidays"

    exchange = Column(String(20), primary_key=True)
    date = Column(Date, primary_key=True)
    description = Column(String(255), nullable=True)


class CorporateActionModel(Base):
    __tablename__ = "corporate_actions"
    __table_args__ = (
        UniqueConstraint("instrument_id", "ex_date", "action_type", name="uq_corporate_action"),
    )

    id = Column(String(36), primary_key=True, default=generate_uuid)
    instrument_id = Column(String(36), ForeignKey("instruments.id", ondelete="CASCADE"), nullable=False, index=True)
    ex_date = Column(Date, nullable=False)
    action_type = Column(String(10), nullable=False)  # SPLIT | BONUS
    ratio_from = Column(Float, nullable=False)
    ratio_to = Column(Float, nullable=False)
    price_factor = Column(Float, nullable=False)
    raw_purpose = Column(Text, nullable=True)


class IngestionRunModel(Base):
    __tablename__ = "ingestion_runs"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    provider = Column(String(30), nullable=False)
    data_type = Column(String(30), nullable=False)
    symbols = Column(JSON, nullable=True)
    range_start = Column(DateTime, nullable=True)
    range_end = Column(DateTime, nullable=True)
    rows_written = Column(Integer, default=0)
    status = Column(String(20), default="RUNNING", nullable=False)  # RUNNING | COMPLETED | FAILED
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, default=datetime.utcnow)
    finished_at = Column(DateTime, nullable=True)


class DatasetModel(Base):
    __tablename__ = "datasets"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(255), nullable=False)
    symbol = Column(String(50), nullable=False)
    timeframe = Column(String(20), nullable=False)
    file_path = Column(String(512), nullable=True)
    row_count = Column(Integer, default=0)
    instrument_id = Column(String(36), ForeignKey("instruments.id"), nullable=True)
    source = Column(String(30), nullable=True)
    is_adjusted = Column(Boolean, nullable=True)
    range_start = Column(DateTime, nullable=True)
    range_end = Column(DateTime, nullable=True)
    content_hash = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class BacktestRunModel(Base):
    __tablename__ = "backtest_runs"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    strategy_version_id = Column(String(36), ForeignKey("strategy_versions.id"), nullable=False)
    cost_profile_version_id = Column(String(36), ForeignKey("cost_profile_versions.id"), nullable=True)
    dataset_id = Column(String(36), ForeignKey("datasets.id"), nullable=True)
    status = Column(String(50), default="CREATED", index=True)  # CREATED, QUEUED, RUNNING, CANCELLING, CANCELLED, COMPLETED, FAILED
    configuration_json = Column(JSON, nullable=True)
    run_identity = Column(String(64), nullable=True, index=True)
    config_identity = Column(String(64), nullable=True, index=True)
    engine_version = Column(String(50), default="bison-backtest-engine-v0.8.0")
    progress = Column(Float, default=0.0)
    processed_bars = Column(Integer, default=0)
    total_bars = Column(Integer, default=0)
    initial_capital = Column(Float, default=100000.0)
    final_capital = Column(Float, nullable=True)
    total_net_pnl = Column(Float, nullable=True)
    total_trades = Column(Integer, default=0)
    winning_trades = Column(Integer, default=0)
    losing_trades = Column(Integer, default=0)
    win_rate = Column(Float, nullable=True)
    profit_factor = Column(Float, nullable=True)
    sharpe_ratio = Column(Float, nullable=True)
    max_drawdown_percent = Column(Float, nullable=True)
    equity_curve_json = Column(JSON, nullable=True)
    execution_metrics_json = Column(JSON, nullable=True)
    error_code = Column(String(50), nullable=True)
    error_message = Column(Text, nullable=True)
    attempt_number = Column(Integer, default=1)
    max_attempts = Column(Integer, default=3)
    created_at = Column(DateTime, default=datetime.utcnow)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    failed_at = Column(DateTime, nullable=True)
    cancelled_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("UserModel", back_populates="backtests")
    strategy_version = relationship("StrategyVersionModel", back_populates="backtest_runs")
    trades = relationship("TradeModel", back_populates="backtest_run", cascade="all, delete-orphan")
    orders = relationship("OrderModel", back_populates="backtest_run", cascade="all, delete-orphan")
    executions = relationship("ExecutionModel", back_populates="backtest_run", cascade="all, delete-orphan")
    portfolio = relationship("PortfolioModel", back_populates="backtest_run", uselist=False, cascade="all, delete-orphan")
    snapshots = relationship("PortfolioSnapshotModel", back_populates="backtest_run", cascade="all, delete-orphan")
    risk_events = relationship("RiskEventModel", back_populates="backtest_run", cascade="all, delete-orphan")
    transaction_costs = relationship("TransactionCostModel", back_populates="backtest_run", cascade="all, delete-orphan")
    cost_profile_version = relationship("CostProfileVersionModel", back_populates="backtest_runs")


class TradeModel(Base):
    __tablename__ = "trades"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    backtest_run_id = Column(String(36), ForeignKey("backtest_runs.id"), nullable=False)
    trade_identifier = Column(String(50), nullable=False)
    symbol = Column(String(50), nullable=False)
    side = Column(String(20), nullable=False)
    entry_time = Column(String(50), nullable=False)
    entry_price = Column(Float, nullable=False)
    exit_time = Column(String(50), nullable=True)
    exit_price = Column(Float, nullable=True)
    quantity = Column(Float, nullable=False)
    gross_pnl = Column(Float, default=0.0)
    net_pnl = Column(Float, default=0.0)
    total_costs = Column(Float, default=0.0)
    exit_reason = Column(String(100), nullable=True)
    entry_indicators_json = Column(JSON, nullable=True)
    exit_indicators_json = Column(JSON, nullable=True)

    backtest_run = relationship("BacktestRunModel", back_populates="trades")


class OrderModel(Base):
    __tablename__ = "orders"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    backtest_run_id = Column(String(36), ForeignKey("backtest_runs.id"), nullable=False)
    strategy_version_id = Column(String(36), ForeignKey("strategy_versions.id"), nullable=False)
    signal_id = Column(String(64), nullable=False)
    instrument_id = Column(String(64), nullable=False)
    symbol = Column(String(50), nullable=False)
    side = Column(String(20), nullable=False)
    order_type = Column(String(20), default="MARKET")
    quantity = Column(Float, nullable=False)
    status = Column(String(30), default="CREATED")
    execution_policy = Column(String(30), default="NEXT_BAR_OPEN")
    created_at = Column(String(50), nullable=False)
    eligible_at = Column(String(50), nullable=False)
    idempotency_key = Column(String(64), nullable=False, index=True)
    rejection_reason = Column(Text, nullable=True)
    metadata_json = Column(JSON, nullable=True)

    backtest_run = relationship("BacktestRunModel", back_populates="orders")
    executions = relationship("ExecutionModel", back_populates="order", cascade="all, delete-orphan")


class ExecutionModel(Base):
    __tablename__ = "executions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    order_id = Column(String(36), ForeignKey("orders.id"), nullable=False)
    backtest_run_id = Column(String(36), ForeignKey("backtest_runs.id"), nullable=False)
    instrument_id = Column(String(64), nullable=False)
    symbol = Column(String(50), nullable=False)
    timestamp = Column(String(50), nullable=False)
    side = Column(String(20), nullable=False)
    quantity = Column(Float, nullable=False)
    reference_price = Column(Float, nullable=False)
    execution_price = Column(Float, nullable=False)
    slippage = Column(Float, default=0.0)
    status = Column(String(20), default="SUCCESS")
    metadata_json = Column(JSON, nullable=True)

    order = relationship("OrderModel", back_populates="executions")
    backtest_run = relationship("BacktestRunModel", back_populates="executions")
    transaction_cost = relationship("TransactionCostModel", back_populates="execution", uselist=False, cascade="all, delete-orphan")


class PortfolioModel(Base):
    __tablename__ = "portfolios"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    backtest_run_id = Column(String(36), ForeignKey("backtest_runs.id"), nullable=False, unique=True)
    initial_capital = Column(Float, nullable=False)
    cash = Column(Float, nullable=False)
    equity = Column(Float, nullable=False)
    realized_pnl = Column(Float, default=0.0)
    unrealized_pnl = Column(Float, default=0.0)
    total_pnl = Column(Float, default=0.0)
    gross_exposure = Column(Float, default=0.0)
    net_exposure = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.utcnow)

    backtest_run = relationship("BacktestRunModel", back_populates="portfolio")
    positions = relationship("PositionModel", back_populates="portfolio", cascade="all, delete-orphan")


class PositionModel(Base):
    __tablename__ = "positions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    portfolio_id = Column(String(36), ForeignKey("portfolios.id"), nullable=False)
    instrument_id = Column(String(64), nullable=False)
    symbol = Column(String(50), nullable=False)
    side = Column(String(20), nullable=False)
    quantity = Column(Float, nullable=False)
    average_entry_price = Column(Float, nullable=False)
    current_price = Column(Float, nullable=False)
    realized_pnl = Column(Float, default=0.0)
    unrealized_pnl = Column(Float, default=0.0)
    status = Column(String(20), default="OPEN")
    opened_at = Column(String(50), nullable=False)
    last_updated_at = Column(String(50), nullable=False)
    holding_bars = Column(Integer, default=0)

    portfolio = relationship("PortfolioModel", back_populates="positions")


class PortfolioSnapshotModel(Base):
    __tablename__ = "portfolio_snapshots"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    backtest_run_id = Column(String(36), ForeignKey("backtest_runs.id"), nullable=False)
    timestamp = Column(String(50), nullable=False)
    cash = Column(Float, nullable=False)
    equity = Column(Float, nullable=False)
    gross_exposure = Column(Float, default=0.0)
    net_exposure = Column(Float, default=0.0)
    realized_pnl = Column(Float, default=0.0)
    unrealized_pnl = Column(Float, default=0.0)
    total_pnl = Column(Float, default=0.0)
    open_position_count = Column(Integer, default=0)

    backtest_run = relationship("BacktestRunModel", back_populates="snapshots")


class RiskEventModel(Base):
    __tablename__ = "risk_events"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    backtest_run_id = Column(String(36), ForeignKey("backtest_runs.id"), nullable=False)
    position_id = Column(String(36), nullable=True)
    symbol = Column(String(50), nullable=False)
    event_type = Column(String(50), nullable=False)
    timestamp = Column(String(50), nullable=False)
    trigger_price = Column(Float, nullable=False)
    reason = Column(Text, nullable=False)
    metadata_json = Column(JSON, nullable=True)

    backtest_run = relationship("BacktestRunModel", back_populates="risk_events")


class CostProfileModel(Base):
    __tablename__ = "cost_profiles"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    asset_class = Column(String(50), default="EQUITY_INTRADAY")
    created_at = Column(DateTime, default=datetime.utcnow)

    versions = relationship("CostProfileVersionModel", back_populates="profile", cascade="all, delete-orphan")


class CostProfileVersionModel(Base):
    __tablename__ = "cost_profile_versions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    cost_profile_id = Column(String(36), ForeignKey("cost_profiles.id"), nullable=False)
    version = Column(Integer, nullable=False)
    name = Column(String(255), nullable=False)
    effective_from = Column(String(50), nullable=False)
    effective_to = Column(String(50), nullable=False)
    asset_class = Column(String(50), nullable=False)
    brokerage_model = Column(String(50), default="PERCENTAGE_WITH_CAP")
    brokerage_rate = Column(Float, default=0.0003)
    brokerage_cap = Column(Float, default=20.0)
    brokerage_flat = Column(Float, default=20.0)
    stt_buy_rate = Column(Float, default=0.0)
    stt_sell_rate = Column(Float, default=0.00025)
    exchange_charge_rate = Column(Float, default=0.0000345)
    sebi_fee_rate = Column(Float, default=0.000001)
    stamp_duty_rate = Column(Float, default=0.00003)
    gst_rate = Column(Float, default=0.18)
    created_at = Column(DateTime, default=datetime.utcnow)

    profile = relationship("CostProfileModel", back_populates="versions")
    backtest_runs = relationship("BacktestRunModel", back_populates="cost_profile_version")
    transaction_costs = relationship("TransactionCostModel", back_populates="cost_profile_version")


class TransactionCostModel(Base):
    __tablename__ = "transaction_costs"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    execution_id = Column(String(36), ForeignKey("executions.id"), nullable=False, unique=True)
    backtest_run_id = Column(String(36), ForeignKey("backtest_runs.id"), nullable=False)
    cost_profile_version_id = Column(String(36), ForeignKey("cost_profile_versions.id"), nullable=False)
    turnover = Column(Float, nullable=False)
    brokerage = Column(Float, nullable=False)
    stt = Column(Float, nullable=False)
    exchange_charges = Column(Float, nullable=False)
    sebi_fees = Column(Float, nullable=False)
    stamp_duty = Column(Float, nullable=False)
    gst = Column(Float, nullable=False)
    other_charges = Column(Float, default=0.0)
    total_cost = Column(Float, nullable=False)

    execution = relationship("ExecutionModel", back_populates="transaction_cost")
    backtest_run = relationship("BacktestRunModel", back_populates="transaction_costs")
    cost_profile_version = relationship("CostProfileVersionModel", back_populates="transaction_costs")
