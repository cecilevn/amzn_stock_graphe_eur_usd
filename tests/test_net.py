"""lib/net.py retries (added 2026-12-22, see its docstring for why)."""

import pytest
import requests

from lib import net


class FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code


def _scripted_get(monkeypatch, outcomes):
    calls = []

    def fake_get(url, **kwargs):
        calls.append(url)
        outcome = outcomes[len(calls) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(net.requests, "get", fake_get)
    return calls


def test_retries_after_timeout_then_succeeds(monkeypatch):
    ok = FakeResponse(200)
    calls = _scripted_get(monkeypatch, [requests.ReadTimeout("slow"), ok])
    pauses = []
    assert net.get_with_retry("https://x", sleep=pauses.append) is ok
    assert len(calls) == 2
    assert pauses == [5]


def test_retries_on_server_error(monkeypatch):
    ok = FakeResponse(200)
    calls = _scripted_get(monkeypatch, [FakeResponse(503), FakeResponse(502), ok])
    pauses = []
    assert net.get_with_retry("https://x", sleep=pauses.append) is ok
    assert pauses == [5, 15]


def test_gives_up_after_last_attempt(monkeypatch):
    calls = _scripted_get(monkeypatch, [requests.ReadTimeout("slow")] * 3)
    with pytest.raises(requests.ReadTimeout):
        net.get_with_retry("https://x", sleep=lambda s: None)
    assert len(calls) == 3


def test_does_not_retry_client_error(monkeypatch):
    """A 4xx won't change by waiting: returned at once for the caller's
    raise_for_status()."""
    not_found = FakeResponse(404)
    calls = _scripted_get(monkeypatch, [not_found])
    assert net.get_with_retry("https://x", sleep=lambda s: None) is not_found
    assert len(calls) == 1
