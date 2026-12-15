"""
Bison FastAPI Server Entry Point.

Configures OpenAPI docs, CORS middleware, API routers, startup hooks, and health checks.
"""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.db.base import Base
from app.db.timescale import ensure_timescale
from app.db.session import async_engine, AsyncSessionLocal
from app.domains.auth.routes import router as auth_router
from app.domains.strategies.routes import router as strategy_router
from app.domains.instruments.routes import router as instrument_router
from app.domains.backtesting.routes import router as backtest_router
from app.domains.costs.routes import router as cost_router
from app.domains.costs.seed import seed_default_cost_profiles
from app.domains.market_data.reference import (
    OUTDATED_SCHEMA_MESSAGE, missing_instrument_columns, seed_reference_instruments,
)

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("bison.api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Creates tables (if missing) and seeds reference data before serving requests."""
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await ensure_timescale(conn)
    await seed_reference_data(AsyncSessionLocal, async_engine)
    yield


async def seed_reference_data(session_factory, engine) -> None:
    """Seed cost profiles and reference instruments; explain an outdated instruments table."""
    async with session_factory() as db:
        inserted = await seed_default_cost_profiles(db)
        if inserted:
            logger.info(f"Seeded {inserted} default cost profile(s).")
        try:
            seeded = await seed_reference_instruments(db)
        except Exception as exc:
            async with engine.connect() as conn:
                missing = await missing_instrument_columns(conn)
            if missing:
                message = OUTDATED_SCHEMA_MESSAGE.format(missing=", ".join(missing))
                logger.error(message)
                raise RuntimeError(message) from exc
            raise
        if seeded:
            logger.info(f"Seeded {seeded} reference instrument(s).")


app = FastAPI(
    title="Bison Algorithmic Trading Platform API",
    description="Production-grade event-driven backtesting and quantitative strategy API for Indian market traders.",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS: explicit origin list from env; bearer tokens are sent in headers so credentials are not needed.
_cors_env = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
_cors_origins = [o.strip() for o in _cors_env.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.get("/health", tags=["System"])
def health_check():
    return {"status": "ok", "service": "bison-api"}


@app.get("/ready", tags=["System"])
async def ready_check():
    try:
        async with async_engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ready", "database": "connected"}
    except Exception as exc:  # pragma: no cover - depends on infra
        logger.error(f"Readiness check failed: {exc}")
        return {"status": "degraded", "database": "unavailable"}


# Include Domain API Routers
app.include_router(auth_router, prefix="/api/v1")
app.include_router(strategy_router, prefix="/api/v1")
app.include_router(instrument_router, prefix="/api/v1")
app.include_router(backtest_router, prefix="/api/v1")
app.include_router(cost_router, prefix="/api/v1")
