# AMZN in dollars and in euros

A chart of Amazon's stock price since its IPO (1997-05-15), in USD and
converted to EUR at the rate of the day, updated automatically on trading
days.

**Live chart:** [cecilevn.github.io/amzn_stock_graphe_eur_usd](https://cecilevn.github.io/amzn_stock_graphe_eur_usd/)

## Sources

**Historical file (1997–2026, frozen, never re-touched):**

- USD prices: [Yahoo Finance](https://finance.yahoo.com), via the GitHub repo
  [`Karthik0809/Amazon-Stock-Dashboard`](https://github.com/Karthik0809/Amazon-Stock-Dashboard) (MIT license)
- FX 1997–1998 (ECU): Federal Reserve H.10 historical archive —
  [dat96_ec.htm](https://www.federalreserve.gov/releases/h10/hist/dat96_ec.htm)
- FX 1999–2026 (Euro): Federal Reserve H.10 data — see the
  [H.10 historical data index](https://www.federalreserve.gov/releases/h10/hist/)
  (the specific historical euro-area page has since been superseded by the Fed's
  current-rate page and no longer serves the archive)

**Ongoing daily updates:**

- Prices: [Yahoo Finance](https://finance.yahoo.com) via
  [yfinance](https://github.com/ranaroussi/yfinance), falling back to
  [Nasdaq's](https://www.nasdaq.com) own historical-quote endpoint, then to
  [Stooq](https://stooq.com), each only tried when every source before it
  fails. (Stooq was first until 2026-12-22, see below.)
- FX rate: [European Central Bank](https://data.ecb.europa.eu/) reference
  rate, via their Statistical Data Warehouse API

## Known issue: Stooq is currently blocked

Since at least 2026-08-30, Stooq's CSV endpoint returns a JavaScript
proof-of-work challenge page instead of data (an anti-bot mechanism, not
a rate limit or outage) — confirmed both from a residential IP and from
GitHub Actions runners. `fetch_stooq` raises on it and every scheduled
run currently falls back to yfinance.

This removed the intended redundancy: yfinance is documented above as
breaking a couple of times a year, which was an acceptable risk
*because* Stooq was the reliable primary source. With Stooq down, a
yfinance hiccup on 2026-09-03 and again on 2026-09-04 (an unsettled
session reported as a NaN close, caught and rejected rather than
corrupting the data — see `_reject_non_finite` in `lib/prices.py`)
stopped updates outright instead of failing over, exactly as this
section warned.

As of 2026-09-04, `fetch_new_prices` now falls back a second time, to
Nasdaq's undocumented historical-quote API (`api.nasdaq.com`, no key,
tested working) — same risk class as yfinance (an unofficial endpoint
that could itself start challenging bots or change shape without
notice), but an independent one, so the same day's yfinance hiccup and
Stooq's block don't have to coincide to be survived. If all three
sources fail, `update.py` still raises `SourceError: all price sources
failed`. Since 2026-12-22 that is a warning on the run, not a job
failure, until the 5-business-day staleness check fires (see the next
section).

## Changes of 2026-12-22: fewer false failure alerts

Three scheduled runs in a row (2026-12-18, -19, -20) failed and sent a
failure notification, yet each time a manual re-run a few hours later
worked with no code change. The logs showed four separate causes, each
fixed below. If you work on this again, these are the reasons.

1. **yfinance's unsettled latest session** (`lib/prices.py`,
   `_drop_unsettled_last_session`). Around 01:50 UTC, Yahoo still reports
   the previous session's close as NaN; at 09:40 UTC the same call
   works. A single NaN used to make the whole yfinance answer count as
   failed. Now, a NaN on the *latest* session only drops that row; it
   is fetched by the next run. A NaN on any earlier session still fails
   the source, so no NaN is ever written to `amzn_stock_history.csv`.
2. **Retries on timeouts** (`lib/net.py`, used for Nasdaq and the ECB).
   `api.nasdaq.com` (2026-12-18/19) and `data-api.ecb.europa.eu`
   (2026-12-20) each timed out once and failed the run on their own.
   Requests are now retried up to 3 times (pauses of 5 s, then 15 s) on
   timeouts, dropped connections and HTTP 429/5xx only — never on an
   anti-bot page or a 4xx, which waiting doesn't fix.
3. **Stooq tried last instead of first** (`fetch_new_prices`). It has
   been blocked on every run since 2026-08-30 (see below), so trying it
   first only wasted a request. It is kept as a last resort in case the
   block is lifted.
4. **The job fails only when the history is stale** (`update.py`). This
   is what `amzn_stock_SPEC.md` asks for: fail when `history.csv` has
   gained no session for 5 business days. Before, any fetch error
   failed the job straight away. Now a source failing on one run prints
   a GitHub **warning** on the run's page (no failure email) and the next
   working run catches up on every missing session. A source that stays
   down still fails the job after 5 business days, and any other error
   (corrupted history, integrity check, bug) still fails it at once.
   When the ECB fails, nothing is appended and `index.html` is left
   as it was, since new sessions can't be converted to euros.

What to check if failures come back: open the failed run, step "Fetch
new sessions and regenerate the chart". Warnings on successful runs
(yellow annotations in the run summary) show which source is struggling
before it turns into a staleness failure.

## Disclaimer

This is a personal, non-commercial, informational project. Data is provided
as-is, with no guarantee of accuracy or timeliness, and does not constitute
financial advice. See [LICENSE](LICENSE) for the code license (MIT).
