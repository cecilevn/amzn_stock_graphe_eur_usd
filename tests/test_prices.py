from datetime import date, datetime

import pytest

from lib import prices


def _fail(message):
    def fetch(since):
        raise prices.SourceError(message)
    return fetch


def test_fetch_new_prices_tries_yfinance_first(monkeypatch):
    """Order changed 2026-12-22 (Stooq demoted to last, see lib/prices.py):
    when yfinance works, Stooq and Nasdaq are not even called."""
    monkeypatch.setattr(prices, "fetch_yfinance", lambda since: [prices.PriceRow(date(2026, 8, 4), 280.0)])
    monkeypatch.setattr(prices, "fetch_nasdaq", _fail("nasdaq: must not be called"))
    monkeypatch.setattr(prices, "fetch_stooq", _fail("stooq: must not be called"))

    rows, source = prices.fetch_new_prices(date(2026, 8, 3))
    assert source == "yfinance"
    assert rows == [prices.PriceRow(date(2026, 8, 4), 280.0)]


def test_fetch_new_prices_no_new_session_is_not_an_error(monkeypatch):
    """Regression: yfinance genuinely having nothing newer than `since`
    yet must not be treated as a fetch failure (this crashed a real
    workflow run before the fix)."""
    monkeypatch.setattr(prices, "fetch_yfinance", lambda since: [])
    monkeypatch.setattr(prices, "fetch_nasdaq", _fail("nasdaq: must not be called"))

    rows, source = prices.fetch_new_prices(date(2026, 8, 11))
    assert rows == []
    assert source == "yfinance"


def test_fetch_new_prices_falls_back_to_nasdaq_when_yfinance_fails(monkeypatch):
    monkeypatch.setattr(prices, "fetch_yfinance", _fail("yfinance: non-finite close"))
    monkeypatch.setattr(prices, "fetch_nasdaq", lambda since: [prices.PriceRow(date(2026, 8, 4), 280.0)])
    monkeypatch.setattr(prices, "fetch_stooq", _fail("stooq: must not be called"))

    rows, source = prices.fetch_new_prices(date(2026, 8, 3))
    assert source == "nasdaq"
    assert rows == [prices.PriceRow(date(2026, 8, 4), 280.0)]


def test_fetch_new_prices_falls_back_to_stooq_last(monkeypatch):
    monkeypatch.setattr(prices, "fetch_yfinance", _fail("yfinance: network error"))
    monkeypatch.setattr(prices, "fetch_nasdaq", _fail("nasdaq: network error"))
    monkeypatch.setattr(prices, "fetch_stooq", lambda since: [prices.PriceRow(date(2026, 8, 4), 280.0)])

    rows, source = prices.fetch_new_prices(date(2026, 8, 3))
    assert source == "stooq"


def test_fetch_new_prices_raises_when_all_sources_fail(monkeypatch):
    monkeypatch.setattr(prices, "fetch_yfinance", _fail("yfinance: network error"))
    monkeypatch.setattr(prices, "fetch_nasdaq", _fail("nasdaq: network error"))
    monkeypatch.setattr(prices, "fetch_stooq", _fail("stooq: blocked"))

    with pytest.raises(prices.SourceError, match="all price sources failed"):
        prices.fetch_new_prices(date(2026, 8, 11))


def test_reject_non_finite_raises_on_nan_close():
    """Regression: yfinance sometimes reports a NaN close for a session
    that hasn't settled yet. Writing that to history.csv crashes the
    render step and gets committed anyway — must be treated as a failure
    of that source instead."""
    with pytest.raises(prices.SourceError, match="non-finite close"):
        prices._reject_non_finite([prices.PriceRow(date(2026, 8, 4), float("nan"))], "yfinance")


def _fake_yf_history(monkeypatch, records):
    import yfinance as yf

    class FakeHist:
        def iterrows(self):
            return iter(records)

    monkeypatch.setattr(yf, "Ticker", lambda symbol: type("T", (), {"history": lambda self, **kw: FakeHist()})())


def test_fetch_yfinance_skips_unsettled_latest_session(monkeypatch):
    """Changed 2026-12-22: a NaN close on the *latest* session (Yahoo not
    settled yet, seen 2026-12-18/19 at ~01:50 UTC) drops only that row,
    instead of failing the source and losing the settled rows before it."""
    _fake_yf_history(monkeypatch, [
        (datetime(2026, 8, 4), {"Close": 280.0}),
        (datetime(2026, 8, 5), {"Close": float("nan")}),
    ])
    assert prices.fetch_yfinance(date(2026, 8, 3)) == [prices.PriceRow(date(2026, 8, 4), 280.0)]


def test_fetch_yfinance_only_unsettled_session_returns_no_rows(monkeypatch):
    _fake_yf_history(monkeypatch, [(datetime(2026, 8, 4), {"Close": float("nan")})])
    assert prices.fetch_yfinance(date(2026, 8, 3)) == []


def test_fetch_yfinance_still_raises_on_nan_before_latest_session(monkeypatch):
    """A NaN that is not the latest session is not "unsettled": still a
    failure of the source, never written to history.csv."""
    _fake_yf_history(monkeypatch, [
        (datetime(2026, 8, 4), {"Close": float("nan")}),
        (datetime(2026, 8, 5), {"Close": 281.0}),
    ])
    with pytest.raises(prices.SourceError, match="non-finite close"):
        prices.fetch_yfinance(date(2026, 8, 3))


def test_fetch_yfinance_empty_history_returns_no_rows(monkeypatch):
    import yfinance as yf

    class FakeEmptyHist:
        def iterrows(self):
            return iter(())

    monkeypatch.setattr(yf, "Ticker", lambda symbol: type("T", (), {"history": lambda self, **kw: FakeEmptyHist()})())
    assert prices.fetch_yfinance(date(2026, 8, 11)) == []


def _fake_nasdaq_response(rows):
    class FakeResponse:
        text = "{}"

        def raise_for_status(self):
            pass

        def json(self):
            return {"data": {"tradesTable": {"rows": rows}}}

    return FakeResponse()


def test_fetch_nasdaq_parses_dollar_amounts_and_us_dates(monkeypatch):
    monkeypatch.setattr(
        prices,
        "get_with_retry",
        lambda url, params, headers, timeout: _fake_nasdaq_response(
            [{"date": "09/03/2026", "close": "$258.90"}, {"date": "09/02/2026", "close": "$254.98"}]
        ),
    )
    rows = prices.fetch_nasdaq(date(2026, 9, 2))
    assert rows == [prices.PriceRow(date(2026, 9, 3), 258.90)]


def test_fetch_nasdaq_raises_on_unexpected_body(monkeypatch):
    class FakeResponse:
        text = "<!DOCTYPE html>not json"

        def raise_for_status(self):
            pass

        def json(self):
            raise ValueError("not json")

    monkeypatch.setattr(prices, "get_with_retry", lambda url, params, headers, timeout: FakeResponse())
    with pytest.raises(prices.SourceError, match="unexpected response body"):
        prices.fetch_nasdaq(date(2026, 9, 2))
