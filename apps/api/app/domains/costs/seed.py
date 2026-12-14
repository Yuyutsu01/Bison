"""
Default Indian Transaction Cost Profile Seeding.

Inserts a small set of well-known NSE cost profiles on startup (idempotent).
The DEFAULT_EQUITY_INTRADAY_V1 version id matches the engine's built-in fallback profile,
so transaction cost rows always reference a cost_profile_versions row (required by the FK).
"""

from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CostProfileModel, CostProfileVersionModel

DEFAULT_COST_PROFILE_VERSION_ID = "DEFAULT_EQUITY_INTRADAY_V1"

DEFAULT_PROFILES: List[Dict[str, Any]] = [
    {
        "id": "DEFAULT_EQUITY_INTRADAY",
        "name": "NSE Equity Intraday",
        "description": "Discount-broker intraday equity: 0.03% brokerage capped at Rs 20/order, 0.025% STT on sell.",
        "asset_class": "EQUITY_INTRADAY",
        "version": {
            "id": DEFAULT_COST_PROFILE_VERSION_ID,
            "brokerage_model": "PERCENTAGE_WITH_CAP",
            "brokerage_rate": 0.0003, "brokerage_cap": 20.0, "brokerage_flat": 20.0,
            "stt_buy_rate": 0.0, "stt_sell_rate": 0.00025,
            "exchange_charge_rate": 0.0000345, "sebi_fee_rate": 0.000001,
            "stamp_duty_rate": 0.00003, "gst_rate": 0.18,
        },
    },
    {
        "id": "DEFAULT_EQUITY_DELIVERY",
        "name": "NSE Equity Delivery",
        "description": "Zero-brokerage delivery: 0.1% STT on both legs, 0.015% stamp duty on buy.",
        "asset_class": "EQUITY_DELIVERY",
        "version": {
            "id": "DEFAULT_EQUITY_DELIVERY_V1",
            "brokerage_model": "FLAT_PER_ORDER",
            "brokerage_rate": 0.0, "brokerage_cap": 0.0, "brokerage_flat": 0.0,
            "stt_buy_rate": 0.001, "stt_sell_rate": 0.001,
            "exchange_charge_rate": 0.0000297, "sebi_fee_rate": 0.000001,
            "stamp_duty_rate": 0.00015, "gst_rate": 0.18,
        },
    },
    {
        "id": "DEFAULT_INDEX_FUTURES",
        "name": "NSE Index Futures",
        "description": "Flat Rs 20/order, 0.02% STT on sell, 0.00173% exchange turnover, 0.002% stamp duty on buy.",
        "asset_class": "INDEX_FUTURES",
        "version": {
            "id": "DEFAULT_INDEX_FUTURES_V1",
            "brokerage_model": "FLAT_PER_ORDER",
            "brokerage_rate": 0.0, "brokerage_cap": 20.0, "brokerage_flat": 20.0,
            "stt_buy_rate": 0.0, "stt_sell_rate": 0.0002,
            "exchange_charge_rate": 0.0000173, "sebi_fee_rate": 0.000001,
            "stamp_duty_rate": 0.00002, "gst_rate": 0.18,
        },
    },
]


async def seed_default_cost_profiles(db: AsyncSession) -> int:
    """Creates any missing default profiles. Returns the number of profiles inserted."""
    inserted = 0
    for spec in DEFAULT_PROFILES:
        exists = await db.execute(select(CostProfileModel.id).where(CostProfileModel.id == spec["id"]))
        if exists.scalar() is not None:
            continue
        ver = spec["version"]
        profile = CostProfileModel(
            id=spec["id"],
            name=spec["name"],
            description=spec["description"],
            asset_class=spec["asset_class"],
        )
        profile.versions.append(CostProfileVersionModel(
            id=ver["id"],
            version=1,
            name=f"{spec['name']} v1",
            effective_from="2000-01-01",
            effective_to="2099-12-31",
            asset_class=spec["asset_class"],
            brokerage_model=ver["brokerage_model"],
            brokerage_rate=ver["brokerage_rate"],
            brokerage_cap=ver["brokerage_cap"],
            brokerage_flat=ver["brokerage_flat"],
            stt_buy_rate=ver["stt_buy_rate"],
            stt_sell_rate=ver["stt_sell_rate"],
            exchange_charge_rate=ver["exchange_charge_rate"],
            sebi_fee_rate=ver["sebi_fee_rate"],
            stamp_duty_rate=ver["stamp_duty_rate"],
            gst_rate=ver["gst_rate"],
        ))
        db.add(profile)
        inserted += 1
    if inserted:
        await db.commit()
    return inserted
