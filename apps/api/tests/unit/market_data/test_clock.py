from datetime import datetime


def test_seconds_until_next_ist_time():
    from app.domains.market_data.clock import seconds_until
    assert seconds_until("18:30", datetime(2026, 12, 15, 18, 0)) == 1800
    assert seconds_until("18:30", datetime(2026, 12, 15, 18, 30)) == 24 * 3600
    assert seconds_until("18:30", datetime(2026, 12, 15, 19, 0)) == 23.5 * 3600


def test_ist_now_is_naive_ist():
    from datetime import timezone
    from app.domains.market_data.clock import IST, ist_now
    got = ist_now()
    assert got.tzinfo is None
    expected = datetime.now(timezone.utc).astimezone(IST).replace(tzinfo=None)
    assert abs((expected - got).total_seconds()) < 5
