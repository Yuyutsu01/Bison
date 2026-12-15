"""TimescaleDB setup helpers."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


async def ensure_timescale(conn: AsyncConnection) -> None:
    """Enable the extension and make `candles` a hypertable. No-op outside PostgreSQL."""
    if conn.dialect.name != "postgresql":
        return
    await conn.execute(text("CREATE EXTENSION IF NOT EXISTS timescaledb"))
    await conn.execute(text(
        "SELECT create_hypertable('candles','ts', if_not_exists => TRUE, migrate_data => TRUE)"
    ))
