"""
Bulk data maintenance helpers.

Deleting a backtest through ORM cascades would lazy-load every child collection, which is
not possible on an AsyncSession. These helpers issue set-based DELETEs in foreign-key order.
"""

from typing import Iterable, List

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    BacktestRunModel, TradeModel, OrderModel, ExecutionModel, PortfolioModel,
    PositionModel, PortfolioSnapshotModel, RiskEventModel, TransactionCostModel
)


async def purge_backtest_runs(db: AsyncSession, run_ids: Iterable[str]) -> int:
    """Deletes the given backtest runs and all of their dependent rows. Caller commits."""
    ids: List[str] = list(run_ids)
    if not ids:
        return 0

    portfolio_ids = select(PortfolioModel.id).where(PortfolioModel.backtest_run_id.in_(ids))
    await db.execute(delete(TransactionCostModel).where(TransactionCostModel.backtest_run_id.in_(ids)))
    await db.execute(delete(ExecutionModel).where(ExecutionModel.backtest_run_id.in_(ids)))
    await db.execute(delete(OrderModel).where(OrderModel.backtest_run_id.in_(ids)))
    await db.execute(delete(PositionModel).where(PositionModel.portfolio_id.in_(portfolio_ids)))
    await db.execute(delete(PortfolioModel).where(PortfolioModel.backtest_run_id.in_(ids)))
    await db.execute(delete(PortfolioSnapshotModel).where(PortfolioSnapshotModel.backtest_run_id.in_(ids)))
    await db.execute(delete(RiskEventModel).where(RiskEventModel.backtest_run_id.in_(ids)))
    await db.execute(delete(TradeModel).where(TradeModel.backtest_run_id.in_(ids)))
    result = await db.execute(delete(BacktestRunModel).where(BacktestRunModel.id.in_(ids)))
    return result.rowcount or 0
