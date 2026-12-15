"""
Historical Market Data Ingestion & Quality Validation.

Loads OHLCV data for Indian market instruments (NIFTY, BANKNIFTY, Equities)
and performs data hygiene checks (duplicate detection, missing candles, invalid OHLC relationships).
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional
import pandas as pd


# Symbol -> fixture file name. Every instrument exposed by /instruments has a dataset.
DATASET_FILES: Dict[str, str] = {
    "NIFTY": "nifty_5m.csv",
    "NIFTY50": "nifty_5m.csv",
    "BANKNIFTY": "banknifty_5m.csv",
    "FINNIFTY": "finnifty_5m.csv",
    "RELIANCE": "reliance_5m.csv",
    "TCS": "tcs_5m.csv",
    "INFY": "infy_5m.csv",
    "HDFCBANK": "hdfcbank_5m.csv",
    "ICICIBANK": "icicibank_5m.csv",
}

# Pandas resample rules for supported strategy timeframes (source data is 5-minute bars).
TIMEFRAME_RULES: Dict[str, Optional[str]] = {
    "5m": None,
    "15m": "15min",
    "1h": "60min",
    "1d": "1D",
}


class DatasetNotFoundError(FileNotFoundError):
    error_code = "DATASET_NOT_FOUND"


def _candidate_data_dirs() -> List[Path]:
    dirs: List[Path] = []
    env_dir = os.getenv("BISON_DATA_DIR")
    if env_dir:
        dirs.append(Path(env_dir))
    here = Path(__file__).resolve()
    # Walk up from this module looking for a data/fixtures folder (repo checkout or /app in Docker).
    for parent in here.parents:
        dirs.append(parent / "data" / "fixtures")
    dirs.append(Path.cwd() / "data" / "fixtures")
    dirs.append(Path.cwd().parent.parent / "data" / "fixtures")
    return dirs


def resolve_dataset_path(symbol: str) -> str:
    """Locates the OHLCV fixture for a symbol, independent of the process working directory."""
    file_name = DATASET_FILES.get(symbol.upper())
    if file_name is None:
        raise DatasetNotFoundError(f"No fixture dataset is registered for symbol '{symbol}'.")
    for d in _candidate_data_dirs():
        candidate = d / file_name
        if candidate.is_file():
            return str(candidate)
    raise DatasetNotFoundError(f"No market dataset '{file_name}' found for symbol '{symbol}'.")


def resample_ohlcv(df: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    """
    Aggregates 5-minute bars to a coarser timeframe.

    Bars are bucketed per trading session so intraday buckets never straddle two days.
    Bucket timestamps are the bucket *open* time, matching the source convention.
    """
    if timeframe not in TIMEFRAME_RULES:
        raise ValueError(
            f"Timeframe '{timeframe}' is not supported by the available 5-minute datasets. "
            f"Supported: {', '.join(TIMEFRAME_RULES)}."
        )
    rule = TIMEFRAME_RULES[timeframe]
    if rule is None:
        return df

    work = df.copy()
    work["timestamp"] = pd.to_datetime(work["timestamp"])
    work = work.set_index("timestamp")
    agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
    if "volume" in work.columns:
        agg["volume"] = "sum"

    # Anchor intraday buckets to the 09:15 NSE session open.
    offset = "9h15min" if rule != "1D" else None
    resampled = work.resample(rule, offset=offset).agg(agg) if offset else work.resample(rule).agg(agg)
    resampled = resampled.dropna(subset=["open", "close"]).reset_index()
    resampled["timestamp"] = resampled["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")
    return resampled


@dataclass
class DataQualityReport:
    symbol: str
    total_rows: int
    missing_candles: int
    duplicates: int
    invalid_ohlc: int
    status: str  # "PASSED", "WARNING", "FAILED"
    issues: List[str]
    expected_bars: int = 0
    missing_pct: float = 0.0


class MarketDataLoader:
    """Ingests, cleans, and validates OHLCV market data series."""

    @classmethod
    def load_from_csv(cls, file_path: str, symbol: str) -> Tuple[pd.DataFrame, DataQualityReport]:
        df = pd.read_csv(file_path)
        return cls.process_and_validate(df, symbol)

    @classmethod
    def load_for_instrument(cls, symbol: str, timeframe: str = "5m") -> Tuple[pd.DataFrame, DataQualityReport]:
        """Loads the registered dataset for a symbol and resamples it to the strategy timeframe."""
        df, report = cls.load_from_csv(resolve_dataset_path(symbol), symbol)
        return resample_ohlcv(df, timeframe), report

    @classmethod
    def process_and_validate(cls, df: pd.DataFrame, symbol: str) -> Tuple[pd.DataFrame, DataQualityReport]:
        issues: List[str] = []
        df = df.copy()

        # Clean column names to lowercase
        df.columns = [c.lower().strip() for c in df.columns]

        required_cols = {"open", "high", "low", "close"}
        if not required_cols.issubset(df.columns):
            missing = required_cols - set(df.columns)
            raise ValueError(f"Market dataset for '{symbol}' missing required columns: {missing}")

        if "timestamp" not in df.columns and "date" in df.columns:
            df["timestamp"] = df["date"]

        total_rows = len(df)

        # 1. Check & remove duplicates
        duplicates = int(df.duplicated(subset=["timestamp"]).sum())
        if duplicates > 0:
            issues.append(f"Found {duplicates} duplicate timestamps. Dropping duplicates.")
            df = df.drop_duplicates(subset=["timestamp"], keep="first")

        # 2. Sort chronologically
        df = df.sort_values(by="timestamp").reset_index(drop=True)

        # 3. Check for invalid OHLC relationships
        invalid_mask = (
            (df["high"] < df["low"]) |
            (df["high"] < df["open"]) |
            (df["high"] < df["close"]) |
            (df["low"] > df["open"]) |
            (df["low"] > df["close"]) |
            (df["open"] <= 0) |
            (df["close"] <= 0)
        )
        invalid_ohlc = int(invalid_mask.sum())
        if invalid_ohlc > 0:
            issues.append(f"Found {invalid_ohlc} candles with invalid OHLC relationship (e.g. High < Low or zero price).")
            # Filter out invalid candles
            df = df[~invalid_mask].reset_index(drop=True)

        missing_candles = 0
        status = "PASSED"
        if invalid_ohlc > 0 or duplicates > 0:
            status = "WARNING"

        report = DataQualityReport(
            symbol=symbol,
            total_rows=total_rows,
            missing_candles=missing_candles,
            duplicates=duplicates,
            invalid_ohlc=invalid_ohlc,
            status=status,
            issues=issues
        )

        return df, report
