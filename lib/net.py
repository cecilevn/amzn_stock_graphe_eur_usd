"""HTTP GET with a few retries on transient network failures.

Why this exists (added 2026-12-22): the scheduled runs of 2026-12-19 and
2026-12-20 failed on a single read timeout — api.nasdaq.com one day,
data-api.ecb.europa.eu the next — and a manual re-run a few hours later
went through untouched. One timeout was enough to fail the whole run,
because nothing retried. This retries only failures that are plausibly
transient (timeouts, dropped connections, HTTP 5xx/429), a few times with
a growing pause. Anything else (4xx, a well-formed but unexpected body,
an anti-bot page) is not retried: waiting won't change it.
"""

from __future__ import annotations

import time

import requests

DEFAULT_ATTEMPTS = 3
# Pause before attempt 2, then attempt 3. Kept short: the job is a cron
# run, a few extra seconds are free, but minutes would only delay the
# fallback to the next source.
DEFAULT_BACKOFF_SECONDS = (5, 15)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def get_with_retry(url: str, *, attempts: int = DEFAULT_ATTEMPTS, backoff=DEFAULT_BACKOFF_SECONDS, sleep=time.sleep, **kwargs) -> requests.Response:
    """`requests.get(url, **kwargs)`, retried on transient failures.

    Returns the response (status not yet checked for non-retryable
    errors: the caller still calls `raise_for_status()`). Re-raises the
    last error once every attempt has failed.
    """
    last_error: Exception | None = None
    for attempt in range(attempts):
        if attempt:
            pause = backoff[min(attempt - 1, len(backoff) - 1)]
            print(f"  retrying {url} in {pause}s (attempt {attempt + 1}/{attempts}) after: {last_error!r}")
            sleep(pause)
        try:
            resp = requests.get(url, **kwargs)
        except (requests.Timeout, requests.ConnectionError) as error:
            last_error = error
            continue
        if resp.status_code in RETRYABLE_STATUS:
            last_error = requests.HTTPError(f"HTTP {resp.status_code} from {url}", response=resp)
            continue
        return resp
    assert last_error is not None
    raise last_error
