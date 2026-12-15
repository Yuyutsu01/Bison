from app.db.base import Base
import app.db.models  # noqa: F401


def test_market_data_tables_registered():
    for t in ["instruments", "instrument_aliases", "candles", "candle_series",
              "trading_holidays", "corporate_actions", "ingestion_runs", "datasets"]:
        assert t in Base.metadata.tables


def test_candle_primary_key():
    pk = [c.name for c in Base.metadata.tables["candles"].primary_key.columns]
    assert pk == ["instrument_id", "timeframe", "ts"]


def test_backtest_runs_has_config_identity():
    assert "config_identity" in Base.metadata.tables["backtest_runs"].c


def test_instrument_contract_unique_on_exchange_symbol():
    from sqlalchemy import UniqueConstraint
    t = Base.metadata.tables["instruments"]
    cons = {c.name: [col.name for col in c.columns]
            for c in t.constraints if isinstance(c, UniqueConstraint)}
    assert cons["uq_instrument_contract"] == ["exchange", "symbol"]
