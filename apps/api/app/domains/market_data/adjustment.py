"""Split/bonus price-adjustment maths."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

import pandas as pd

_PRICE_COLS = ("open", "high", "low", "close")


def price_factor(action_type: str, ratio_from: float, ratio_to: float) -> float:
    """Multiplier for prices before the ex-date. BONUS a:b = a new shares per b held."""
    if action_type == "SPLIT":
        return ratio_to / ratio_from
    if action_type == "BONUS":
        return ratio_to / (ratio_from + ratio_to)
    raise ValueError(f"Unknown action type: {action_type}")


IST_OFFSET = timedelta(hours=5, minutes=30)


def adjust_prices(
    df: pd.DataFrame, actions: list[tuple[date, float]],
    fetched_at: Optional[pd.Series] = None,
) -> tuple[pd.DataFrame, int]:
    """Scale bars before each ex-date by its factor (factors compound).

    With `fetched_at` (naive IST fetch time per bar, aligned to `df`), only bars
    fetched before the ex-date are scaled: a provider that adjusts at fetch time
    (Yahoo) has already applied the action to bars fetched on/after it.
    Returns the adjusted copy and the number of bars changed.
    """
    out = df.copy()
    if out.empty:
        return out, 0
    days = pd.to_datetime(out["timestamp"]).dt.date
    fetched = pd.to_datetime(fetched_at) if fetched_at is not None else None
    cols = [c for c in _PRICE_COLS if c in out.columns]
    changed = pd.Series(False, index=out.index)
    for ex_date, factor in actions:
        mask = days < ex_date
        if fetched is not None:
            mask &= (fetched < pd.Timestamp(datetime.combine(ex_date, datetime.min.time()))).to_numpy()
        if not mask.any():
            continue
        changed |= mask
        out[cols] = out[cols].astype(float)
        out.loc[mask, cols] = out.loc[mask, cols] * factor
        if "volume" in out.columns:
            out["volume"] = out["volume"].astype(float)
            out.loc[mask, "volume"] = out.loc[mask, "volume"] / factor
    return out, int(changed.sum())


def apply_adjustments(df: pd.DataFrame, actions: list[tuple[date, float]]) -> pd.DataFrame:
    """Return a copy with bars before each ex-date scaled by its factor (factors compound)."""
    return adjust_prices(df, actions)[0]
