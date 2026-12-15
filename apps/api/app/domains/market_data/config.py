"""Market data configuration read from the environment."""

import os
from typing import Literal


def market_data_mode() -> Literal["db", "fixtures"]:
    """BISON_MARKET_DATA = db | fixtures; defaults to fixtures on SQLite, else db."""
    explicit = os.getenv("BISON_MARKET_DATA", "").strip().lower()
    if explicit in ("db", "fixtures"):
        return explicit  # type: ignore[return-value]
    if explicit:
        raise ValueError(f"BISON_MARKET_DATA must be 'db' or 'fixtures', got '{explicit}'.")
    url = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./bison.db")
    return "fixtures" if url.startswith("sqlite") else "db"


def max_missing_pct() -> float:
    """Maximum share (percent) of expected bars allowed to be missing before a run fails."""
    return float(os.getenv("BISON_MAX_MISSING_PCT", "20"))
