from datetime import date

from update import business_days_since


def test_zero_gap_same_day():
    assert business_days_since(date(2026, 8, 10), date(2026, 8, 10)) == 0


def test_counts_weekdays_only():
    # Monday to the following Monday: Tue, Wed, Thu, Fri, Mon = 5 weekdays.
    assert business_days_since(date(2026, 8, 3), date(2026, 8, 10)) == 5


def test_weekend_gap_does_not_count():
    # Friday to Monday: no weekday in between.
    assert business_days_since(date(2026, 8, 7), date(2026, 8, 10)) == 1


# --- run_update: when the job fails (changed 2026-12-22, see update.py) ---

import shutil
from datetime import timedelta
from pathlib import Path

import pytest
import requests

import update
from lib.fx import FxRates
from lib.history import count_data_rows, read_last_date
from lib.prices import PriceRow, SourceError

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def workdir(tmp_path):
    history = tmp_path / "history.csv"
    shutil.copy(REPO_ROOT / "amzn_stock_history.csv", history)
    output = tmp_path / "index.html"
    output.write_text("previous page")
    return history, REPO_ROOT / "amzn_stock_template.html", output


def _fx_around(last):
    return FxRates({last - timedelta(days=d): 1.07 for d in range(0, 10)})


def _raise(error):
    def fetch(*args):
        raise error
    return fetch


def test_price_failure_is_a_warning_while_history_is_fresh(monkeypatch, workdir, capsys):
    history, template, output = workdir
    last = read_last_date(history)
    monkeypatch.setattr(update, "fetch_new_prices", _raise(SourceError("all price sources failed")))
    monkeypatch.setattr(update, "fetch_ecb_rates", lambda start, end: _fx_around(last))

    assert update.run_update(history, template, output, today=last + timedelta(days=1)) is True
    assert "::warning::price fetch failed" in capsys.readouterr().out
    assert read_last_date(history) == last


def test_ecb_failure_appends_nothing_and_keeps_index(monkeypatch, workdir, capsys):
    history, template, output = workdir
    last = read_last_date(history)
    rows_before = count_data_rows(history)
    new_day = last + timedelta(days=1)
    monkeypatch.setattr(update, "fetch_new_prices", lambda since: ([PriceRow(new_day, 300.0)], "yfinance"))
    monkeypatch.setattr(update, "fetch_ecb_rates", _raise(requests.ReadTimeout("ecb slow")))

    assert update.run_update(history, template, output, today=new_day) is True
    assert "::warning::ECB rate fetch failed" in capsys.readouterr().out
    assert count_data_rows(history) == rows_before  # no session converted without a rate
    assert output.read_text() == "previous page"


def test_fetch_failure_still_fails_the_job_once_history_is_stale(monkeypatch, workdir):
    history, template, output = workdir
    last = read_last_date(history)
    monkeypatch.setattr(update, "fetch_new_prices", _raise(SourceError("all price sources failed")))
    monkeypatch.setattr(update, "fetch_ecb_rates", lambda start, end: _fx_around(last))

    assert update.run_update(history, template, output, today=last + timedelta(days=14)) is False


def test_new_sessions_are_appended_when_sources_work(monkeypatch, workdir):
    history, template, output = workdir
    last = read_last_date(history)
    new_day = last + timedelta(days=1)
    monkeypatch.setattr(update, "fetch_new_prices", lambda since: ([PriceRow(new_day, 300.0)], "yfinance"))
    monkeypatch.setattr(update, "fetch_ecb_rates", lambda start, end: _fx_around(new_day))

    assert update.run_update(history, template, output, today=new_day) is True
    assert read_last_date(history) == new_day
    assert output.read_text() != "previous page"
