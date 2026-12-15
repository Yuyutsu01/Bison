"""Split/bonus price-adjustment maths."""

from __future__ import annotations

from datetime import date

import pandas as pd

_PRICE_COLS = ("open", "high", "low", "close")


def price_factor(action_type: str, ratio_from: float, ratio_to: float) -> float:
    """Multiplier for prices before the ex-date. BONUS a:b = a new shares per b held."""
    if action_type == "SPLIT":
        return ratio_to / ratio_from
    if action_type == "BONUS":
        return ratio_to / (ratio_from + ratio_to)
    raise ValueError(f"Unknown action type: {action_type}")


def apply_adjustments(df: pd.DataFrame, actions: list[tuple[date, float]]) -> pd.DataFrame:
    """Return a copy with bars before each ex-date scaled by its factor (factors compound)."""
    out = df.copy()
    if out.empty:
        return out
    days = pd.to_datetime(out["timestamp"]).dt.date
    for ex_date, factor in actions:
        mask = days < ex_date
        cols = [c for c in _PRICE_COLS if c in out.columns]
        out[cols] = out[cols].astype(float)
        out.loc[mask, cols] = out.loc[mask, cols] * factor
        if "volume" in out.columns:
            out["volume"] = out["volume"].astype(float)
            out.loc[mask, "volume"] = out.loc[mask, "volume"] / factor
    return out
