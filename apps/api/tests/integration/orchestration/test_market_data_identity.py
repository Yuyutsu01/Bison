"""
Integration tests for two-stage run identity, date ranges and dataset provenance (fixture mode).
"""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.main import app
from app.db.models import BacktestRunModel, DatasetModel
from app.domains.market_data import service as md_service

client = TestClient(app)
sync_engine = create_engine("sqlite:///./bison.db")


@pytest.fixture
def auth_user():
    email = f"identity_{uuid.uuid4().hex[:8]}@bison.com"
    data = client.post("/api/v1/auth/register", json={
        "email": email, "password": "Password123!", "full_name": "Identity Tester"
    }).json()
    return {"headers": {"Authorization": f"Bearer {data['access_token']}"}, "user_id": data["user_id"]}


def _make_strategy(auth_user, symbol="NIFTY"):
    resp = client.post("/api/v1/strategies", headers=auth_user["headers"], json={
        "name": f"{symbol} identity strategy",
        "instrument": {"symbol": symbol, "exchange": "NSE", "timeframe": "5m"},
        "entry": {"operator": "AND", "conditions": [{
            "left": {"type": "indicator", "name": "EMA", "parameters": {"period": 20}},
            "operator": "CROSS_ABOVE",
            "right": {"type": "indicator", "name": "EMA", "parameters": {"period": 50}},
        }]},
        "risk": {"stop_loss_percent": 1.0, "target_percent": 2.0},
        "position_sizing": {"type": "FIXED_QUANTITY", "value": 50},
    })
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["id"]


@pytest.fixture
def strategy_id(auth_user):
    return _make_strategy(auth_user)


def _submit(auth_user, strategy_id, **extra):
    return client.post("/api/v1/backtests", headers=auth_user["headers"], json={
        "strategy_id": strategy_id, "initial_capital": 100000.0, **extra
    })


def _queued_run(auth_user, strategy_id, **extra):
    """Submits a run. TestClient executes the background worker job before returning, so the run is terminal."""
    resp = _submit(auth_user, strategy_id, **extra)
    assert resp.status_code == 202, resp.text
    return resp.json()["id"]


def _load(run_id):
    with Session(sync_engine) as db:
        run = db.get(BacktestRunModel, run_id)
        db.expunge(run)
        return run


def test_submit_sets_config_identity_not_run_identity(auth_user, strategy_id):
    run_id = _submit(auth_user, strategy_id, initial_capital=111111.0).json()["id"]
    with Session(sync_engine) as db:
        run = db.get(BacktestRunModel, run_id)
        assert run.config_identity is not None and len(run.config_identity) == 64
        int(run.config_identity, 16)
    resp = _submit(auth_user, strategy_id, initial_capital=111112.0)
    assert resp.json()["run_identity"] is None


def test_duplicate_active_run_blocked_by_config_identity(auth_user, strategy_id):
    with Session(sync_engine) as db:
        from app.db.models import StrategyVersionModel
        from app.domains.backtesting.configuration import BacktestConfiguration, RunIdentityCalculator
        ver = db.query(StrategyVersionModel).filter_by(strategy_id=strategy_id).first()
        config = BacktestConfiguration(
            strategy_version_id=ver.id, instrument_id="NIFTY", timeframe="5m", initial_capital=123456.0
        )
        ident = RunIdentityCalculator.calculate_config_identity(config, strategy_dsl_version=ver.version)
        run = BacktestRunModel(
            user_id=auth_user["user_id"], strategy_version_id=ver.id, initial_capital=123456.0,
            configuration_json=config.model_dump(), config_identity=ident, status="QUEUED",
        )
        db.add(run)
        db.commit()
        seeded = run.id
    first = _submit(auth_user, strategy_id, initial_capital=123456.0).json()
    second = _submit(auth_user, strategy_id, initial_capital=123456.0).json()
    assert first["id"] == second["id"] == seeded


def test_worker_sets_run_identity_and_dataset(auth_user, strategy_id):
    run_id = _queued_run(auth_user, strategy_id, initial_capital=100001.0)
    run = _load(run_id)
    assert run.status == "COMPLETED", run.error_message
    assert run.run_identity and len(run.run_identity) == 64
    with Session(sync_engine) as db:
        ds = db.get(DatasetModel, run.dataset_id)
        assert ds.content_hash and len(ds.content_hash) == 64
        assert ds.row_count > 0 and ds.symbol == "NIFTY"
    data = run.execution_metrics_json["data"]
    assert data["data_source"] == "fixture"
    assert set(data) == {"data_source", "is_adjusted", "adjustment_applied", "range_start",
                         "range_end", "missing_candles", "expected_bars"}
    detail = client.get(f"/api/v1/backtests/{run_id}", headers=auth_user["headers"]).json()
    assert detail["data"]["data_source"] == "fixture"


def test_same_range_same_run_identity(auth_user, strategy_id):
    ids = []
    for _ in range(2):
        rid = _queued_run(auth_user, strategy_id, initial_capital=100002.0)
        ids.append(_load(rid))
    assert all(r.status == "COMPLETED" for r in ids)
    assert ids[0].id != ids[1].id
    assert ids[0].run_identity == ids[1].run_identity
    assert ids[0].config_identity == ids[1].config_identity


def test_changed_data_changes_run_identity_not_config_identity(auth_user, strategy_id, monkeypatch):
    first_id = _queued_run(auth_user, strategy_id, initial_capital=100003.0)
    first = _load(first_id)

    real = md_service.load_series

    async def patched(*args, **kwargs):
        series = await real(*args, **kwargs)
        df = series.df.copy()
        df.loc[df.index[10], "close"] = df.loc[df.index[10], "close"] + 1.0
        from app.domains.market_data.hashing import content_hash
        series.df = df
        series.content_hash = content_hash(df)
        return series

    monkeypatch.setattr("app.domains.jobs.worker.load_series", patched)
    second_id = _queued_run(auth_user, strategy_id, initial_capital=100003.0)
    second = _load(second_id)

    assert first.status == second.status == "COMPLETED"
    assert first.config_identity == second.config_identity
    assert first.run_identity != second.run_identity


def test_date_range_validation(auth_user, strategy_id):
    resp = _submit(auth_user, strategy_id, start_date="2025-02-01", end_date="2025-01-01")
    assert resp.status_code == 422


def test_unknown_symbol_fails_run_with_code(auth_user):
    sid = _make_strategy(auth_user, symbol="UNKNOWN")
    run_id = _queued_run(auth_user, sid, initial_capital=100004.0)
    run = _load(run_id)
    assert run.status == "FAILED"
    assert run.error_code == "INSTRUMENT_NOT_FOUND"
    assert run.run_identity is None and run.dataset_id is None


def test_raw_prices_on_pre_adjusted_series_fails_run(auth_user, strategy_id):
    run_id = _queued_run(auth_user, strategy_id, initial_capital=100005.0, price_adjustment="raw")
    run = _load(run_id)
    assert run.status == "FAILED"
    assert run.error_code == "RAW_PRICES_UNAVAILABLE"
    assert "pre-adjusted" in run.error_message
    assert run.run_identity is None and run.dataset_id is None
