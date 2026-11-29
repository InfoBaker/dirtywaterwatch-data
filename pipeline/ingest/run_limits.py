"""Time limits and stop handling shared by readers that work through many documents in one hourly run.

The hourly refresh stops a feed at its cap with SIGTERM, then SIGKILL 10 s later (scripts/timed.sh). A reader that
keeps its own budget, bounds each request by what is left of it, and turns SIGTERM into Stopped can write what it
holds, marked partial with what is left, before the cap. Used by ingest/oh_sso_annual.py and ingest/oh_lima_cso.py.
"""
from __future__ import annotations

import signal
import threading
import time
from contextlib import contextmanager

import requests


class DocumentTimeout(BaseException):
    """A step ran past its deadline. A BaseException, so a library's broad `except Exception` (the proxy fallback's)
    cannot swallow it and carry on."""


class Stopped(BaseException):
    """The run was told to stop (SIGTERM, the feed cap): write what is held, then exit."""


@contextmanager
def hard_deadline(seconds, what):
    """Bound a blocking step (a stalled or trickling host, a slow parse) by a timer signal where one is available
    (the main thread on Linux and macOS); elsewhere the step runs unbounded."""
    if seconds <= 0:
        raise DocumentTimeout(f'{what} had no time left within the limit')
    if threading.current_thread() is not threading.main_thread() or not hasattr(signal, 'setitimer'):
        yield
        return

    def fire(signum, frame):
        raise DocumentTimeout(f'{what} took longer than {seconds:.0f} s')

    previous = signal.signal(signal.SIGALRM, fire)
    began = time.monotonic()
    earlier, interval = signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        if earlier:         # an interval timer set before this one goes on with what is left of it
            signal.setitimer(signal.ITIMER_REAL, max(earlier - (time.monotonic() - began), 0.001), interval)


@contextmanager
def stop_held():
    """Hold SIGTERM across a write that must finish (a checkpoint, the events file): a stop that arrives meanwhile is
    raised as Stopped (stop_on_term) as soon as the write is done. Where signals cannot be blocked the write runs as
    before."""
    if not hasattr(signal, 'pthread_sigmask') or threading.current_thread() is not threading.main_thread():
        yield
        return
    old = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old)


def _stop(signum, frame):
    raise Stopped('stopped by a signal')


def stop_on_term():
    """SIGTERM raises Stopped in the main thread (scripts/timed.sh sends it at the feed cap)."""
    signal.signal(signal.SIGTERM, _stop)


def _names(cls):
    out = {cls.__name__}
    for sub in cls.__subclasses__():
        out |= _names(sub)
    return out


# the kinds error_text gives a failed request (requests' exceptions and the shared fallback's proxy error): a saved
# error of one of these kinds is a fetch failure, retried the next day; any other kind is a read error of the bytes
FETCH_ERROR_KINDS = _names(requests.RequestException) | {'ProxyFetchError', 'ProxyError', 'BotCheck'}


def is_fetch_error(text) -> bool:
    """True for a saved error text ("ConnectTimeout: timeout at host") from a request that got no document."""
    kind = str(text or '').split(':', 1)[0].strip()
    return kind in FETCH_ERROR_KINDS
