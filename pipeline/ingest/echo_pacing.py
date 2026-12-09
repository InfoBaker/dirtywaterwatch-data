"""Pacing for the readers that ask EPA ECHO: when a cached answer is renewed, and how long to wait after an answer
that says "too many requests". Used by in_echo_cso_monthly, wv_echo_cso_monthly and nj_echo_monthly (both), and
echo_cso_dmr_monthly and echo_dmr_cso_states (the waits).

Spread renewals
  Indiana's and West Virginia's readers keep each answer for a week (CACHE_DAYS 7). Every answer used to be renewed on
  the same day, so once a week a run asked ECHO for all of them at once: on 2026-12-09 (refresh 48199942388) Indiana's
  reader spent 216 s on 120 requests and ECHO answered HTTP 429 three times for one pair. Each cache key now has a
  renewal day of its own: its offset is the first eight bytes of the SHA-1 of the key, modulo the cycle, so it never
  depends on the run, the order or the other keys. An answer is renewed on the first of its key's days after the day
  it was fetched: in the steady state about a seventh of the keys renew each day and each key once a week; a key
  fetched on another day (new, or asked again after a failure) is renewed within a week and from then on keeps its day.
  An answer cached before the spread (one with no spread mark) is renewed on the first of its key's days on or after
  the day the old rule would have renewed it. So the first runs after the change ask about a seventh a day as well, at
  the cost of keeping those answers up to six days longer, once. One the old rule had already left overdue before the
  spread began (the reader keeps that day as spread_since: in practice a pair whose last asks failed) is renewed at
  once, as the old rule would have, so its failure is still retried every run and still makes the run not ok.
  New Jersey's reader uses the same days on a 30-day cycle (it renewed all 25 permits on the first run of each
  month); its copies from before the spread renew on their permit's day from the change on (nj_echo_monthly).

Too many requests (HTTP 429), and unavailable with a Retry-After (HTTP 503)
  A reader's retry loop calls Throttle.pause(error, attempt) after a failed try. On HTTP 429 it waits what the answer's
  Retry-After asks (seconds, or an HTTP date), and without that header THROTTLE_BACKOFF_S (15, 30 and 60 s for the
  first, second and third try), longer than the 3, 6 and 9 s the readers wait after any other failure (unchanged).
  An HTTP 503 whose Retry-After can be read is waited out the same way, under the same caps (follow-up 2026-12-09); a
  503 without one waits 3, 6 and 9 s, as any other failure.
  The caps, so one bad answer cannot stall the refresh (which stops a feed at 600 s):
    RETRY_AFTER_CAP_S (60 s): the longest single wait. An answer asking for longer is not waited out: the reader asks
      ECHO nothing more this run (the pairs it did not ask keep their earlier answers; the next hourly run asks again).
    RUN_THROTTLE_CAP_S (180 s): the most a run waits on 429 and 503 answers in all; a wait that would pass it is not
      made and the reader asks nothing more this run, as above.
  Once a run stops, Throttle.stop says why in fixed words (never the answer's text). A pair whose request failed keeps
  its earlier answer and makes the run not ok, as before; one the stop leaves unasked keeps its earlier answer, and one
  with no earlier answer is failed, so the run is not ok (a run that did not get everything it should have read is
  never ok; review 2026-12-09 P1).
  Retry-After is read as ASCII digits or an HTTP date and nothing else; a number of more than RETRY_AFTER_DIGITS
  digits is longer than every cap and is never converted (a long one would overflow; review 2026-12-09 P2), and a
  value that cannot be read is treated as no header.

The request budget (Requests)
  Indiana's (120) and West Virginia's (25) budgets count every HTTP try, retries included (review 2026-12-09 P2: they
  counted pairs, so 120 could mean 360 requests): the reader takes one request to start a pair and fetch one for each
  retry. When the budget is spent before a retry, the retry is not made and the pair is failed: it keeps its earlier
  answer and the run is not ok. A pair the budget leaves unasked reads its earlier answer; one with none is failed.
  The shared transport counts the rest (its re-read, P2): fetch hands the budget to http_get (request_budget), which
  takes one request for each further request it sends for a try (a proxy tier's after a plain 403 or no connection,
  each redirect hop) and sends none the budget cannot pay for; the 403 proxy retry itself stays (decision 66). A
  failed try is not waited on when the budget leaves no request after it (its re-read, P3): no retry and no next pair
  can follow.
"""
from __future__ import annotations

import hashlib
import math
import re
import time
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime

RETRY_AFTER_CAP_S = 60
RUN_THROTTLE_CAP_S = 180
THROTTLED = (429, 503)         # the answers whose Retry-After is waited out (a 503 only when it gives one)
THROTTLE_BACKOFF_S = (15, 30, 60)
RETRY_AFTER_DIGITS = 6         # more digits than this (11.5 days or longer) is longer than every cap, never converted
RETRY_AFTER_DATE_CHARS = 64    # an HTTP date is 29 characters; a longer value is not one
_DELAY = re.compile(r"[0-9]+")  # RFC 9110's DIGIT, ASCII only: str.isdigit also takes superscripts, which int refuses


# ------------------------------------------------------------------------------------------------- spread renewals

def offset(key: str, cycle: int) -> int:
    """The key's renewal day within the cycle: stable across runs, machines and Python versions."""
    return int.from_bytes(hashlib.sha1(key.encode()).digest()[:8], "big") % cycle


def renewal_day(key: str, on_or_after: date, cycle: int) -> date:
    """The first of the key's renewal days on or after on_or_after. A cycle under one day renews every run."""
    if cycle < 1:
        return date.min
    return on_or_after + timedelta(days=(offset(key, cycle) - on_or_after.toordinal()) % cycle)


def renew_on(key: str, fetched: date, cycle: int, spread: bool = True, old_due: date | None = None,
             started: date | None = None) -> date:
    """The UTC day from which a cached answer is renewed. spread: the answer was cached under this rule (the first of
    the key's days after the day it was fetched). Otherwise it was cached before the spread: the first of the key's
    days on or after old_due, the day the old rule would have renewed it (default: fetched + cycle + 1, Indiana's rule
    of an answer kept while it is at most `cycle` days old); but old_due itself when that is before `started`, the day
    the reader began to spread (the old rule had already left the answer overdue: renewed at once, as it would have)."""
    if cycle < 1:
        return date.min
    if spread:
        return renewal_day(key, fetched + timedelta(days=1), cycle)
    due = old_due or fetched + timedelta(days=cycle + 1)
    if started is not None and due < started:
        return due
    return renewal_day(key, due, cycle)


# --------------------------------------------------------------------------------------------- too many requests

def retry_after_s(value, now: datetime | None = None) -> float | None:
    """Seconds a Retry-After header asks for: delay-seconds (ASCII digits) or an HTTP date (RFC 9110 10.2.3); a date
    already past is 0; a number of more than RETRY_AFTER_DIGITS digits (leading zeros aside) is math.inf, longer than
    every cap, and never converted. None when there is no header or it cannot be read (a sign, a decimal point, an
    exponent, "inf", "nan", inner spaces, other scripts' digits): never an exception."""
    if value is None:
        return None
    try:
        text = str(value).strip()
    except Exception:                       # an object whose str() fails is no header the reader can read
        return None
    if not text:
        return None
    if _DELAY.fullmatch(text):
        digits = text.lstrip("0") or "0"
        if len(digits) > RETRY_AFTER_DIGITS:
            return math.inf
        return float(int(digits))
    if len(text) > RETRY_AFTER_DATE_CHARS:
        return None
    try:
        when = parsedate_to_datetime(text)
        if when is None:
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        return max(0.0, (when - (now or datetime.now(UTC))).total_seconds())
    except (TypeError, ValueError, IndexError, AttributeError, ArithmeticError):
        # ArithmeticError: a date whose offset puts it past the calendar's ends overflows when it is compared
        return None


def _answer(error) -> tuple[int | None, str | None]:
    """(HTTP status, Retry-After header) of the answer a failed request carries, if any."""
    resp = getattr(error, "response", None)
    status = getattr(resp, "status_code", None)
    headers = getattr(resp, "headers", None) or {}
    try:
        items = headers.items()
    except AttributeError:
        return status if isinstance(status, int) else None, None
    header = next((v for k, v in items if str(k).lower() == "retry-after"), None)
    return (status if isinstance(status, int) else None), header


class Throttle:
    """One run's waits on ECHO's 429 answers, and its 503 answers that give a Retry-After (module docstring). A reader
    keeps one per run and calls reset() when a run starts; `stop` is None while the reader may ask, else the fixed
    reason it asks nothing more this run."""

    def __init__(self, run_cap_s: float = RUN_THROTTLE_CAP_S):
        self.run_cap_s = run_cap_s
        self.reset()

    def reset(self) -> None:
        self.waited = 0.0
        self.statuses: set[int] = set()     # the statuses whose waits the run's allowance holds
        self.stop: str | None = None

    @property
    def spent(self) -> bool:
        return self.stop is not None

    def wait_s(self, error, attempt: int, now: datetime | None = None) -> float:
        """Seconds to wait after a failed try (attempt 0, 1, 2), and the run's 429 and 503 allowance updated."""
        status, header = _answer(error)
        if status not in THROTTLED:
            return 3.0 * (attempt + 1)
        try:
            asked = retry_after_s(header, now)
        except Exception:                   # never past the retry handler: an unreadable header is no header
            asked = None
        if status == 503 and asked is None:
            return 3.0 * (attempt + 1)      # a 503 that asks for no pause waits as any other failure
        if asked is not None and asked > RETRY_AFTER_CAP_S:
            pause = (f"{int(asked)} s" if asked < 10 ** RETRY_AFTER_DIGITS else
                     f"more than {10 ** RETRY_AFTER_DIGITS - 1} s")
            self.stop = (f"HTTP {status} asking for a pause of {pause}, longer than the {RETRY_AFTER_CAP_S} s this "
                         "reader waits; nothing more asked this run")
            return 0.0
        wait = asked if asked is not None else float(THROTTLE_BACKOFF_S[min(attempt, len(THROTTLE_BACKOFF_S) - 1)])
        if self.waited + wait > self.run_cap_s:
            codes = " and ".join(str(s) for s in sorted(self.statuses | {status}))
            self.stop = (f"HTTP {codes} answers; the run's {int(self.run_cap_s)} s of waiting on them is spent, "
                         "nothing more asked this run")
            return 0.0
        self.waited += wait
        self.statuses.add(status)
        return wait

    def pause(self, error, attempt: int) -> None:
        """Sleep before the next try (time.sleep, looked up at the call so a test's stand-in applies)."""
        wait = self.wait_s(error, attempt)
        if wait > 0:
            time.sleep(wait)


# ------------------------------------------------------------------------------------------------- the request budget

class Requests:
    """One run's budget of HTTP requests (module docstring): every try counts, a retry included, and every request the
    shared transport sends for a try (http_fallback reads take() and spent). A reader keeps one per run and calls
    reset(limit) when a run starts; limit None is no budget."""

    def __init__(self, limit: int | None = None):
        self.reset(limit)

    def reset(self, limit: int | None) -> None:
        self.limit, self.made = limit, 0

    @property
    def spent(self) -> bool:
        return self.limit is not None and self.made >= self.limit

    def take(self) -> bool:
        """One request from the budget: False (and nothing taken) when it is spent."""
        if self.spent:
            return False
        self.made += 1
        return True
