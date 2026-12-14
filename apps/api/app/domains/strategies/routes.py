"""
Strategy Management REST API Routes.

Handles strategy creation, visual validation, versioning, and retrieval.
"""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc
from sqlalchemy.orm import selectinload

from app.db.session import get_db
from app.db.models import StrategyModel, StrategyVersionModel, BacktestRunModel
from app.core.security import get_current_user_id
from app.db.maintenance import purge_backtest_runs
from app.domains.strategies.schemas import StrategyDSL
from app.domains.strategies.validator import StrategyValidator

router = APIRouter(prefix="/strategies", tags=["Strategies"])


class ValidationResponse(BaseModel):
    is_valid: bool
    errors: List[str]


class StrategyResponse(BaseModel):
    id: str
    name: str
    description: str | None
    current_version: int
    created_at: str
    symbol: str | None = None
    timeframe: str | None = None
    entry_rule_count: int = 0
    exit_rule_count: int = 0


class StrategyDetailResponse(BaseModel):
    id: str
    name: str
    description: str | None
    current_version: int
    dsl: StrategyDSL


@router.post("/validate", response_model=ValidationResponse)
async def validate_strategy(dsl: StrategyDSL):
    errors = StrategyValidator.validate(dsl)
    return ValidationResponse(is_valid=len(errors) == 0, errors=errors)


@router.post("", response_model=StrategyResponse, status_code=status.HTTP_201_CREATED)
async def create_strategy(
    dsl: StrategyDSL,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db)
):
    errors = StrategyValidator.validate(dsl)
    if errors:
        raise HTTPException(status_code=422, detail={"message": "Strategy validation failed", "errors": errors})

    strategy = StrategyModel(
        user_id=user_id,
        name=dsl.name,
        description=dsl.description,
        current_version=1
    )
    db.add(strategy)
    await db.flush()

    version = StrategyVersionModel(
        strategy_id=strategy.id,
        version=1,
        dsl_json=dsl.model_dump()
    )
    db.add(version)
    await db.commit()
    await db.refresh(strategy)

    return StrategyResponse(
        id=strategy.id,
        name=strategy.name,
        description=strategy.description,
        current_version=strategy.current_version,
        created_at=strategy.created_at.isoformat(),
        symbol=dsl.instrument.symbol,
        timeframe=dsl.instrument.timeframe.value,
        entry_rule_count=len(dsl.entry.conditions),
        exit_rule_count=len(dsl.exit.conditions),
    )


@router.get("", response_model=List[StrategyResponse])
async def list_strategies(
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(StrategyModel)
        .options(selectinload(StrategyModel.versions))
        .where(StrategyModel.user_id == user_id)
        .order_by(desc(StrategyModel.created_at))
    )
    strategies = result.scalars().all()
    out = []
    for s in strategies:
        latest = max(s.versions, key=lambda v: v.version) if s.versions else None
        dsl = (latest.dsl_json or {}) if latest else {}
        inst = dsl.get("instrument") or {}
        out.append(StrategyResponse(
            id=s.id,
            name=s.name,
            description=s.description,
            current_version=s.current_version,
            created_at=s.created_at.isoformat(),
            symbol=inst.get("symbol"),
            timeframe=inst.get("timeframe"),
            entry_rule_count=len((dsl.get("entry") or {}).get("conditions") or []),
            exit_rule_count=len((dsl.get("exit") or {}).get("conditions") or []),
        ))
    return out


@router.get("/{strategy_id}", response_model=StrategyDetailResponse)
async def get_strategy(
    strategy_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db)
):
    result = await db.execute(
        select(StrategyModel)
        .options(selectinload(StrategyModel.versions))
        .where(StrategyModel.id == strategy_id, StrategyModel.user_id == user_id)
    )
    strategy = result.scalars().first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found.")

    latest_version = max(strategy.versions, key=lambda v: v.version)
    return StrategyDetailResponse(
        id=strategy.id,
        name=strategy.name,
        description=strategy.description,
        current_version=strategy.current_version,
        dsl=StrategyDSL(**latest_version.dsl_json)
    )


@router.post("/{strategy_id}/versions", response_model=StrategyDetailResponse)
async def create_strategy_version(
    strategy_id: str,
    dsl: StrategyDSL,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db)
):
    errors = StrategyValidator.validate(dsl)
    if errors:
        raise HTTPException(status_code=422, detail={"message": "Strategy validation failed", "errors": errors})

    result = await db.execute(
        select(StrategyModel).where(StrategyModel.id == strategy_id, StrategyModel.user_id == user_id)
    )
    strategy = result.scalars().first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found.")

    new_version_num = strategy.current_version + 1
    strategy.current_version = new_version_num
    strategy.name = dsl.name
    strategy.description = dsl.description
    dsl.version = new_version_num

    version = StrategyVersionModel(
        strategy_id=strategy.id,
        version=new_version_num,
        dsl_json=dsl.model_dump()
    )
    db.add(version)
    await db.commit()

    return StrategyDetailResponse(
        id=strategy.id,
        name=strategy.name,
        description=strategy.description,
        current_version=strategy.current_version,
        dsl=dsl
    )


@router.delete("/{strategy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_strategy(
    strategy_id: str,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db)
):
    """Deletes a strategy, all of its versions, and every backtest run executed against them."""
    result = await db.execute(
        select(StrategyModel)
        .options(selectinload(StrategyModel.versions))
        .where(StrategyModel.id == strategy_id, StrategyModel.user_id == user_id)
    )
    strategy = result.scalars().first()
    if not strategy:
        raise HTTPException(status_code=404, detail="Strategy not found.")

    version_ids = [v.id for v in strategy.versions]
    if version_ids:
        runs = (await db.execute(
            select(BacktestRunModel.id, BacktestRunModel.status)
            .where(BacktestRunModel.strategy_version_id.in_(version_ids))
        )).all()
        if any(r.status in ("QUEUED", "RUNNING", "CANCELLING") for r in runs):
            raise HTTPException(
                status_code=409,
                detail="Strategy has an active backtest. Cancel it before deleting the strategy."
            )
        await purge_backtest_runs(db, [r.id for r in runs])

    await db.delete(strategy)
    await db.commit()
