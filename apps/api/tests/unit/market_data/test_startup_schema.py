import logging

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
import app.db.models  # noqa: F401
from app.main import seed_reference_data
from app.domains.market_data.reference import missing_instrument_columns

pytestmark = pytest.mark.asyncio


async def _engine(old_shape: bool):
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as conn:
        if old_shape:  # pre-007 instruments table, as left behind by an older create_all
            await conn.execute(text(
                "CREATE TABLE instruments (id VARCHAR(36) PRIMARY KEY, symbol VARCHAR(50) NOT NULL, "
                "name VARCHAR(255) NOT NULL, exchange VARCHAR(20), asset_type VARCHAR(50), "
                "lot_size INTEGER, tick_size FLOAT)"
            ))
        await conn.run_sync(Base.metadata.create_all)
    return engine


async def test_old_instruments_table_fails_with_readable_error(caplog):
    engine = await _engine(old_shape=True)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.connect() as conn:
        assert "segment" in await missing_instrument_columns(conn)
    with caplog.at_level(logging.ERROR, logger="bison.api"):
        with pytest.raises(RuntimeError, match="Upgrading an existing database"):
            await seed_reference_data(sf, engine)
    assert "Upgrading an existing database" in caplog.text
    await engine.dispose()


async def test_fresh_db_seeds():
    engine = await _engine(old_shape=False)
    sf = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with engine.connect() as conn:
        assert await missing_instrument_columns(conn) == []
    await seed_reference_data(sf, engine)
    await engine.dispose()
