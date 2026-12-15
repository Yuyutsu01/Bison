import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db.base import Base
from app.db.timescale import ensure_timescale
import app.db.models  # noqa: F401

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="needs TimescaleDB"
)


@pytest.mark.asyncio
async def test_candles_is_hypertable():
    engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await ensure_timescale(conn)
            count = (await conn.execute(text(
                "select count(*) from timescaledb_information.hypertables "
                "where hypertable_name='candles'"
            ))).scalar()
        assert count == 1
    finally:
        await engine.dispose()
