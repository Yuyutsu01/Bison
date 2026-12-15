import pytest
import pytest_asyncio
from fastapi.testclient import TestClient

from app.db.models import InstrumentModel
from app.db.session import get_db
from app.domains.market_data.reference import seed_reference_instruments
from app.main import app


@pytest_asyncio.fixture
async def seeded(session_factory):
    async with session_factory() as s:
        await seed_reference_instruments(s)
        s.add(InstrumentModel(
            symbol="NIFTY29DEC2624000CE", exchange="NSE", segment="OPT",
            name="NIFTY 29DEC26 24000 CE", underlying_symbol="NIFTY",
            option_type="CE", strike=24000.0, lot_size=65,
        ))
        await s.commit()
    return session_factory


@pytest.fixture
def client(seeded, monkeypatch):
    monkeypatch.setenv("BISON_MARKET_DATA", "fixtures")

    async def _get_db():
        async with seeded() as s:
            yield s

    app.dependency_overrides[get_db] = _get_db
    yield TestClient(app)
    app.dependency_overrides.pop(get_db, None)


def test_list_indices_first(client):
    rows = client.get("/api/v1/instruments").json()
    assert {r["symbol"] for r in rows[:3]} == {"NIFTY", "BANKNIFTY", "FINNIFTY"}
    assert all(r["segment"] == "INDEX" for r in rows[:3])
    assert rows[3]["segment"] == "EQ"
    assert rows[0]["timeframes"] == ["5m", "15m", "1h", "1d"]


def test_search_by_prefix(client):
    rows = client.get("/api/v1/instruments", params={"q": "rel"}).json()
    assert rows[0]["symbol"] == "RELIANCE"


def test_segment_filter(client):
    rows = client.get("/api/v1/instruments", params={"segment": "OPT"}).json()
    assert rows and all(r["option_type"] for r in rows)
    assert rows[0]["strike"] == 24000.0 and rows[0]["expiry"] is None


def test_limit_bounds(client):
    assert client.get("/api/v1/instruments", params={"limit": 0}).status_code == 422
    assert client.get("/api/v1/instruments", params={"limit": 2}).json().__len__() == 2


def test_coverage_unknown_404(client):
    assert client.get("/api/v1/instruments/NOPE/coverage").status_code == 404


def test_coverage_fixture_mode(client):
    rows = client.get("/api/v1/instruments/NIFTY50/coverage").json()
    assert rows and all(r["source"] == "fixture" for r in rows)
    assert {"timeframe", "is_adjusted", "first_ts", "last_ts", "row_count"} <= rows[0].keys()


def test_candles_alias_symbol(client):
    resp = client.get("/api/v1/instruments/NIFTY50/candles", params={"timeframe": "1d", "limit": 5})
    assert resp.status_code == 200
    assert 0 < len(resp.json()) <= 5


def test_candles_unknown_404_and_no_data_404(client):
    assert client.get("/api/v1/instruments/NOPE/candles").status_code == 404
    resp = client.get("/api/v1/instruments/NIFTY/candles",
                      params={"start": "1990-01-01", "end": "1990-01-05"})
    assert resp.status_code == 404 and "available" in resp.json()["detail"]


def test_segment_list_filter(client):
    rows = client.get("/api/v1/instruments", params={"q": "nifty", "segment": "EQ,INDEX"}).json()
    assert rows and {r["segment"] for r in rows} <= {"EQ", "INDEX"}
