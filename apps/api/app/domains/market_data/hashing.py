"""Content hash of a candle frame, so a run can prove which exact data it used."""

from __future__ import annotations

import hashlib

import pandas as pd

_COLUMNS = ["timestamp", "open", "high", "low", "close", "volume"]


def content_hash(df: pd.DataFrame) -> str:
    cols = _COLUMNS + (["oi"] if "oi" in df.columns else [])
    csv = df[cols].to_csv(index=False, float_format="%.6f", date_format="%Y-%m-%d %H:%M:%S")
    return hashlib.sha256(csv.encode("utf-8")).hexdigest()
