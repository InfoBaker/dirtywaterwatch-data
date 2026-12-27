"""Public-source GET fallback. Credentials live only in memory, never in errors or feed metadata.

The ingestion supervisor shares ProxyState across reader processes; standalone reads use one local state.
Default/premium (data centre) and isp plans are the first two tiers; a residential plan is the third, for the hosts on
its allow list only (below); unknown plans fail closed.
A read is retried through those tiers, in order, after a proven connection-phase failure (decision 65) or a complete
plain HTTP 403 answer that no recognizer calls a bot check (decision 66); a bot check is never retried. After a plain
403, a proxy's bot check is a barrier note that leaves the host's direct reads alone, and a host whose 403 no tier
read is not tried through the proxies again in the run (one worker at a time tries a host). Only a GET is retried, and
a proxied request never carries the caller's credentials (auth, Authorization, Proxy-Authorization, cookies).
A proxied answer's body reaches the reader byte for byte (follow-up 2026-12-06); the proxy's credentials, address and
URL are taken out of what a reader may log or raise (its URL, reason, headers and cookies), never its bare port (four
digits that are a source's numbers too, which neither corrupt a body nor refuse a redirect any longer), and an answer
whose body holds the proxy's credentials is refused rather than rewritten. Log lines and errors carry fixed words only.

Within a tier, a connection-phase failure (no connection, a tunnel the proxy could not open, a connect timeout) tries
another proxy of the same tier, three tries in all (2026-12-06; the ISP tier read www.tn.gov from the Mac on its third
try on 2026-11-30); a tier's HTTP answer and a bot check are never retried. A proxy that does not answer the CONNECT
request within the connect timeout, and a TLS handshake that stalls, are connect timeouts too, although urllib3
reports them as read timeouts (_stalled_connecting; refresh 51370710637: cts.gaepd.org's data-centre proxy stalled at
20 s on every request and the ISP tier was never tried); a read timeout after the request was sent ends the tries,
directly or through a proxy. A proxied request waits at most PROXY_CONNECT_S (20 s) to connect, whatever the caller's
timeout, so a host whose proxies stall costs at most that per proxy tried (_proxy_timeout). Each host's first engagement in a run
prints one line (_Trace): host, tier names, status codes and error kinds, never an address, path, header or body.
A request that needs a session cookie a proxy never carries gets a barrier note saying so (_session_note).
After a failed direct connection, threads of one process take the host's fallback one at a time (_host_lock; a
reader's thread pool, as notification_pages has), so the next rechecks the run's memory of proxies that failed to
connect before trying any; across reader processes there is no such lease, which is accepted because the refresh runs
readers one at a time (re-read 2026-12-06).

The residential tier (proxy-residential, 2026-12-06): Webshare's rotating residential plan, tried third, after the
data-centre and ISP tiers have each ended with a plain 403, no connection or no proxy, and only for a host on the allow
list data/residential-proxy-hosts.json, each with its written reason (www.tn.gov and dataviewers.tdec.tn.gov: refresh
47651192570, both refused by the other tiers). The plan is 1 GB a month in all, so its bytes are capped by a day's total
(WEBSHARE_RESIDENTIAL_DAY_BYTES, 20 MB) and a run's (WEBSHARE_RESIDENTIAL_RUN_BYTES, 6 MB): body bytes as read, plus
REQUEST_OVERHEAD per request and FRAMING per body byte, counted before they are read (a request's overhead first, even
when its answer is then refused for its length); the day's total is kept in data/build/proxy-residential/ledger.json
(saved with the pipeline state, which a failed run does not save), so at its first residential use a run also asks
Webshare's own statistics for the plan's bytes since 00:00Z (one call) and counts the larger (the line says when only
the ledger could count). A read that would pass a cap ends unread and the host's line says "cap reached". Its reads are
conditional: the ETag and Last-Modified a host gave are sent back, and a 304 returns the copy kept from that read (a 200
to the caller; the host has just said the file is unchanged); a file whose host gave neither is not read through the
tier again within the host's min_interval_hours (6 by default; TDEC's 24): the request raises Deferred, and the reader
keeps its previous records. A file's memory is kept per source and stable address (an APEX session id left out, so a new
session's CSV is the same file). Each read uses Webshare's sticky session form ({base}-us-{n}: one exit address for all
its requests and redirects; apidocs.webshare.io/proxy-connection), five sessions at most when a handshake fails. A bot
check through the tier is a barrier as on any tier. Every residential engagement prints its own line, with the bytes it
counted and the day's total. A caller's get(residential=False) (any false value) keeps a request off the tier: after
the data-centre and ISP tiers it ends as they ended, with no verdict on an allowed host for the run (its other readers
keep every tier), and a residential session's later request is not sent (ProxyFetchError).

A caller's request budget (get(request_budget=...): an object with take() and spent; the ECHO readers'
echo_pacing.Requests, 2026-12-09): the caller takes a request for the read it asks for, and the transport takes one
for every further request it sends to the source for that read: each proxy tier's request (every tier, every redirect
hop) and each redirect hop Requests follows on the direct read (a session host's pinned read has no direct request,
so its first request is counted twice). A request the budget cannot pay for is not sent: no further tier is engaged
after a plain 403 or no connection, and the caller gets the direct answer or error, as when every tier fails, but the
host gets no verdict for the run (other readers may still try its tiers); a direct redirect hop it cannot pay for ends
the read with RequestBudgetSpent. Without a budget the transport is as before.

Hosts read directly only (DIRECT_ONLY_HOSTS, each with its written reason): no proxy tier is ever engaged for them,
whatever the answer or the error and whether or not a proxy plan is configured, and their answers are checked for a bot
check even where no plan is configured (a read with no plan otherwise returns the direct answer unchecked). A bot check
there raises BotCheck with the barrier note "bot check at <host>"; a plain 403, any other answer and a connection
failure reach the caller as the direct read gave them. rules.ks.gov (the Kansas Register): read from the Mac's own
runner, which the Register answers, on the rule that a bot check is never solved and never gone round by changing
addresses (2026-12-26); GitHub's runner meets its CAPTCHA (HTTP 405, "Human Verification"). soa.jccal.org (Jefferson County,
Alabama's sewer overflow advisory list, ingest/al_jefferson_county_soa.py): the same rule (2026-12-26).

A host listed there with "session": true (an Oracle APEX report, whose CSV is given only in the session its page opens,
to the same address with the session's cookie) keeps the exit of whichever proxy tier read the session's first page (a
data-centre or ISP proxy, whose address is fixed, or the residential session) and the cookies the host set through it:
every later GET of the feed to that host goes straight to that exit carrying those cookies (https only; never the
caller's), and prints its own line ("session"), until the feed is written (take_barriers) or a request fails. Any other
host keeps the rule above: a cookie set through a proxy stays with that attempt.
"""
from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import os
import random
import re
import secrets
import socket
import ssl
import threading
import time
from contextvars import ContextVar
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import (parse_qsl, quote, quote_plus, unquote, unquote_plus, urlencode, urljoin, urlsplit,
                          urlunsplit)

import requests
# Readers may replace the public factory before common.http_get lazily imports this module.
from requests.sessions import Session as _REQUESTS_SESSION
from urllib3.connection import HTTPSConnection
from urllib3.exceptions import ConnectTimeoutError, ReadTimeoutError
from urllib3.util.ssl_match_hostname import CertificateError

API = 'https://proxy.webshare.io/api/v2/'
TIERS = ('proxy-datacenter', 'proxy-isp')
# hosts read directly only, with the reason (module docstring): never a proxy tier, every answer checked for a bot check
DIRECT_ONLY_HOSTS = {
    'rules.ks.gov': 'the Kansas Register is read from the Mac\'s own runner only; a bot check there is never solved or '
                    'gone round by another address',
    'soa.jccal.org': 'Jefferson County\'s advisory list is read with our user agent, no token and no cookie; its page '
                     'carries a bot-protection script, and a bot check, sign-in or refusal there stops the run as a '
                     'barrier, never tried through another address or proxy plan',
}
STATS_DEADLINE_S = 30     # Webshare's day total: the whole answer within this many seconds (plus one idle read), else None
STATS_MAX_BYTES = 65536   # and no larger than this (the answer is a few hundred bytes)
TRIES = 3            # proxies of one tier tried after connection-phase failures (one, then up to two others)
# Residential sessions tried after connection-phase failures: a failed handshake costs almost nothing, and on
# 2026-12-06 www.tn.gov failed TLS through about half of the residential exits tried (the others read it).
RES_TRIES = 5
CANDIDATES = 25      # valid proxies of a plan read at discovery, from which TRIES are drawn
# The longest a proxied request waits to connect (the TCP connect, the proxy's answer to the CONNECT request, the TLS
# handshake), whatever the caller's timeout: through Webshare's proxies each took at most 3 s (cts.gaepd.org,
# 2026-12-23). Callers that pass one timeout of 90 to 300 s would otherwise wait that long for each proxy that stalls.
PROXY_CONNECT_S = 20
MAX_HOSTS = 5000     # hosts a run gives a line or remembers as unreachable; beyond, the run goes on without either
UNREACHABLE = 'no proxy connects, not retried again this run'
DEFAULT_LIMIT = 300_000_000
CHUNK = 64 * 1024
_REQUESTS_GET = requests.get
ROOT = Path(__file__).resolve().parent.parent
# The residential tier (module docstring). Webshare's backbone address and username form are its own documentation's
# (apidocs.webshare.io/proxy-connection): p.webshare.io, port 80 with a username and password, {base}-{country}-{n}.
RESIDENTIAL = 'proxy-residential'
RESIDENTIAL_HOST = 'p.webshare.io'
RESIDENTIAL_PORT = 80
RESIDENTIAL_COUNTRY = 'us'
RESIDENTIAL_HOSTS = ROOT / 'data' / 'residential-proxy-hosts.json'      # the allow list, with a reason per host
RESIDENTIAL_DIR = ROOT / 'data' / 'build' / 'proxy-residential'          # its ledger and file memory (pipeline state)
DAY_BYTES = 20_000_000     # a UTC day's residential bytes (WEBSHARE_RESIDENTIAL_DAY_BYTES)
RUN_BYTES = 6_000_000      # a run's (WEBSHARE_RESIDENTIAL_RUN_BYTES): one supervisor's life, or one reader alone
INTERVAL_HOURS = 6         # a file whose host gives no validator is read through the tier at most once in this
# Bytes counted per residential request beyond its body: Webshare counts every byte up and down (its activity object's
# "bytes"), so the request, the answer's headers and the TLS handshake through the tunnel (certificates included). On
# 2026-12-06 it counted 7,096 to 8,748 bytes for a small answer, a 58,368-byte page as 67,516 and TDEC's 2,098,151-byte
# CSV as 2,109,297; the TLS records' framing grows with the body, so FRAMING more per body byte (a body sent compressed
# is counted as read, larger than on the wire: www.tn.gov's 590,047-byte list came as 544,414).
REQUEST_OVERHEAD = 12_000
FRAMING = 0.005
CACHE_MAX = 10_000_000     # the largest body kept for a 304; a larger file is governed by the interval instead
# The shortest proxy username or password discovery accepts. An answer's body is refused when it holds one
# (_secret_values), so a shorter value, which ordinary text could hold by chance, is never used: that proxy is skipped.
SECRET_MIN = 6
FILES_MAX = 200            # file memories kept (the oldest read go first); a memory unread for 30 days is dropped
LEDGER_DAYS = 62
_RANK = {'proxy-datacenter': 1, 'proxy-isp': 2, RESIDENTIAL: 3}
_route = ContextVar('fetch_route', default=None)
_barriers = ContextVar('fetch_barriers', default=None)
_withheld = ContextVar('session_withheld', default=None)
_pins = ContextVar('residential_sessions', default=None)   # source_id -> {host: {'session': n, 'jar': cookies}}
_request_budget = ContextVar('request_budget', default=None)   # the caller's request budget for this read (get)
_residential_ok = ContextVar('residential_ok', default=True)    # get(residential=False): this read keeps off the tier
_files_lock = threading.Lock()
_hosts_cache = {}
_state = None
_announced_here = set()   # hosts whose line this process printed when the shared service was lost
_announce_lock = threading.Lock()   # reserves a host in _announced_here: only the reservation's winner prints
_host_locks = {}                    # host -> lock held around the fallback after a failed direct connection
_host_locks_guard = threading.Lock()


class ProxyFetchError(requests.RequestException):
    """Only a fixed kind and the original source host may leave this module."""


class BotCheck(ProxyFetchError):
    pass


class RequestBudgetSpent(ProxyFetchError):
    """A request the caller's request budget could not pay for: not sent (module docstring)."""


class Deferred(ProxyFetchError):
    """Not read this run: the residential tier read this file within the host's minimum interval and the host gave no
    validator to ask with. Not a failure: the reader keeps its previous records as they are."""


def mask_secret(value):
    """A workflow command, not a visible log line. log_redact must pass it unchanged."""
    if value is not None and os.environ.get('GITHUB_ACTIONS') == 'true':
        value = str(value).replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
        if value:
            print('::add-mask::' + value, flush=True)


def take_route(source_id=None):
    routes = dict(_route.get() or {})
    route = routes.pop(source_id, None)
    if source_id is not None and route is None:
        route = routes.pop(None, None)  # sequential single-feed readers need no explicit scope
    _route.set(routes)
    return route


def take_barriers(source_id=None):
    barriers = dict(_barriers.get() or {})
    messages = barriers.pop(source_id, ())
    if source_id is not None and not messages:
        messages = barriers.pop(None, ())
    _barriers.set(barriers)
    # The feed is written (write_events): the sessions its proxied reads opened end with it.
    withheld = dict(_withheld.get() or {})
    if withheld.pop(source_id, None) is None and source_id is not None:
        withheld.pop(None, None)
    _withheld.set(withheld)
    pins = dict(_pins.get() or {})       # and so do its residential sessions
    if pins.pop(source_id, None) is None and source_id is not None:
        pins.pop(None, None)
    _pins.set(pins)
    return sorted(messages)


def _remember_route(source_id, tier):
    """The feed's route: the highest tier any of its reads needed (residential, then ISP, then data centre)."""
    routes = dict(_route.get() or {})
    if _RANK.get(routes.get(source_id), 0) < _RANK.get(tier, 0):
        routes[source_id] = tier
    _route.set(routes)


def _kind(error):
    from common import error_category
    tunnel = re.search(r'Tunnel connection failed:\s*(\d{3})\b', str(error), re.I)
    return f'HTTP {tunnel.group(1)}' if tunnel else error_category(error)


def _host(url):
    from common import url_host
    return url_host(url) or '[host]'


def _charge(host):
    """One request to the source from the caller's request budget, before it is sent: RequestBudgetSpent when the
    budget has none left. Nothing without a budget."""
    budget = _request_budget.get()
    if budget is not None and not budget.take():
        raise RequestBudgetSpent(f'request budget spent at {_safe_host(host)}')


def _budget_spent():
    """The caller's request budget has no request left for another try (False without one)."""
    budget = _request_budget.get()
    return budget is not None and bool(budget.spent)


def _valid_host(host):
    """A host name fit for the public line and the broker's memory: letters, digits, dots and hyphens, at most 253
    characters (a DNS name's limit)."""
    return isinstance(host, str) and 0 < len(host) <= 253 and re.fullmatch(r'[a-zA-Z0-9.-]+', host) is not None


def validate_url(url):
    """Public source URLs must never carry userinfo, even an empty '@' or ':@'."""
    try:
        target = urlsplit(url)
        valid = (target.scheme in {'http', 'https'} and target.hostname
                 and target.username is None and target.password is None)
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise ProxyFetchError('invalid public source URL') from None


def _validate_response_urls(response):
    try:
        if getattr(response, 'url', None):
            validate_url(response.url)
        if getattr(response, 'is_redirect', False):
            # Check the raw Location before Requests can normalize away empty userinfo.
            validate_url(urljoin(response.url, response.headers['Location']))
    except ProxyFetchError:
        response.close()
        raise


def _direct_get(getter, url, kwargs, shared=None, host=None):
    opts = dict(kwargs)
    received = []
    session = getattr(getter, '__self__', None)
    if getter is _REQUESTS_GET or isinstance(session, _REQUESTS_SESSION):
        hooks = dict(kwargs.get('hooks') or (session.hooks if isinstance(session, _REQUESTS_SESSION) else {}))
        prior = hooks.get('response') or []
        prior = [prior] if callable(prior) else list(prior)

        def guard(response, **unused):
            received.append(response)
            _validate_response_urls(response)
            if shared is not None:
                response = _read_direct(response, shared, host)
            if response.is_redirect and opts.get('allow_redirects', True):
                _charge(host or _host(url))     # the hop Requests sends next
            return response

        hooks['response'] = [guard, *prior]
        opts['hooks'] = hooks
    try:
        response = getter(url, **opts)
    except ProxyFetchError:
        raise
    except (requests.RequestException, OSError):
        if shared is not None and received:
            # A redirect, response hook or body read may fail after a status line. That is still an answer.
            raise ProxyFetchError(f'HTTP {received[-1].status_code} at {host}; incomplete response') from None
        raise
    for item in [*getattr(response, 'history', ()), response]:
        _validate_response_urls(item)
    return response


def _error_chain(error):
    todo, seen = [error], set()
    while todo:
        e = todo.pop()
        if not isinstance(e, BaseException) or id(e) in seen:
            continue
        seen.add(id(e))
        yield e
        todo.extend(e.args)
        todo.extend((e.__cause__, e.__context__, getattr(e, 'reason', None),
                     getattr(e, 'original_error', None)))


def _in_connect(e):
    """The exception was raised inside urllib3's HTTPS connection establishment: the TCP connect, a proxy's answer to
    the CONNECT request, or the TLS handshake. Nothing has been sent to the source yet."""
    tb = e.__traceback__
    while tb is not None:
        if tb.tb_frame.f_code is HTTPSConnection.connect.__code__:
            return True
        tb = tb.tb_next
    return False


def _stalled_connecting(e):
    """A read timeout whose own cause is a socket timeout raised during connection establishment. urllib3 reports such
    a timeout as a read timeout (ReadTimeoutError "Read timed out. (read timeout=<the connect timeout>)", raised from
    the socket timeout) when it comes after the TCP connect: a proxy that does not answer the CONNECT request, or a TLS
    handshake that stalls (directly or through the tunnel). It comes at the connect timeout, before any request
    reaches the source, so it is a connection-phase failure. Requests' ReadTimeout carries urllib3's as its argument.
    Only the read timeout's own cause counts: a read timeout after the request was sent stays one, even when another
    exception in its chain (one it was raised while handling) stalled in connect."""
    if isinstance(e, requests.ReadTimeout):
        return any(isinstance(a, ReadTimeoutError) and _stalled_connecting(a) for a in e.args)
    return (isinstance(e, ReadTimeoutError) and isinstance(e.__cause__, TimeoutError)
            and _in_connect(e.__cause__))


def _retry_error(error):
    """Require evidence of connection establishment; missing a Response proves nothing.

    Requests/urllib3 identify TCP setup failures by type. TLS errors can also arise after sending,
    so only a traceback through HTTPS connection establishment proves a retryable handshake failure.
    Opaque/custom getter errors fail closed. Certificate verification and read timeouts are terminal, except a
    timeout urllib3 calls a read timeout whose own cause was raised while the connection was being established
    (_stalled_connecting: the proxy's CONNECT answer or the TLS handshake), which is a connect timeout. Every read
    timeout in the chain must be one of those.
    """
    errors = list(_error_chain(error))
    if (_kind(error) not in {'timeout', 'reset', 'refused', 'dns', 'unreachable', 'tls'}
            or any(getattr(e, 'response', None) is not None for e in errors)):
        return False
    for e in errors:
        if isinstance(e, (ssl.SSLCertVerificationError, ssl.CertificateError, CertificateError)):
            return False
        if isinstance(e, (requests.ReadTimeout, ReadTimeoutError)) and not _stalled_connecting(e):
            return False
        if isinstance(e, socket.gaierror) and e.errno in {socket.EAI_NONAME, getattr(socket, 'EAI_NODATA', None)}:
            return False
        if re.search(r'CERTIFICATE_VERIFY_FAILED|certificate verify failed|NXDOMAIN|'
                     r'name or service not known|nodename nor servname|no such host', str(e), re.I):
            return False
    for e in errors:
        if isinstance(e, (requests.ConnectTimeout, ConnectTimeoutError, socket.gaierror)) or _in_connect(e):
            return True
    return False


_BOT = re.compile(
    rb'<title[^>]*>[^<]*(?:just a moment|captcha|human verification|attention required|security check)|'
    rb'just a moment\.\.\.|incapsula incident id|'
    rb'cf-chl-|_cf_chl_opt|/cdn-cgi/challenge-platform/h/[a-z]/orchestrate/(?:chl_page|jsch|managed)|'
    rb'(?:verify|verifying|confirm) (?:that )?you are (?:a )?human|'
    rb'(?:complete|solve|enter) (?:the |a )?captcha|'
    rb'please complete (?:the |a )?security check|'
    rb'enable javascript and cookies to continue|awswaf.*challenge|'
    rb'aws-waf-(?:captcha|challenge)|AwsWafIntegration|'
    rb'awswaf\.com/(?:[^\s"<>]*/)?(?:captcha|challenge)\.js', re.I | re.S)
# Cloudflare's JavaScript detections (/cdn-cgi/challenge-platform/scripts/jsd/main.js) and Incapsula's
# /_Incapsula_Resource script are added to every page those services serve, ordinary pages included, so neither
# marks a gate: run 46224585867 (2026-11-29) read them as bot checks on full agency pages (Metropolitan Council,
# Nevada OSE, Missouri DNR, Austin Water, Exeter). Cloudflare's challenge is recognized above (its title,
# _cf_chl_opt, cf-chl- and its orchestrate script); Incapsula's interstitial loads that resource in an iframe,
# which an ordinary page does not, so the iframe is a gate at any page size.
_INCAPSULA_GATE = re.compile(rb'<iframe\b[^>]*\bsrc\s*=\s*["\']?[^"\'\s>]*/_Incapsula_Resource', re.I | re.S)
# Review 2026-11-30: phrases are judged on the visible text too (tags and comments removed, white space collapsed), so
# markup inside a sentence cannot hide a challenge. The interstitial of older Cloudflare and of DDoS-Guard is a gate
# only with its title ("Checking your browser..."), the sentence in the visible text and a short page (at most 40
# visible words) together; the title alone, or a help page quoting the words, is not.
_TEXT_HINT = re.compile(rb'checking|human|captcha|security|enable|moment|incapsula', re.I)
_BROWSER_CHECK = re.compile(r'checking your browser before accessing', re.I)
_BOT_TEXT = re.compile(
    r'just a moment\.\.\.|incapsula incident id|(?:verify|verifying|confirm) (?:that )?you are (?:a )?human|'
    r'(?:complete|solve|enter) (?:the |a )?captcha|please complete (?:the |a )?security check|'
    r'enable javascript and cookies to continue', re.I)
# A 403 showing any of these looks like a challenge; one that fails the strict tests is in doubt and is not retried
# through a proxy (the caller gets the direct 403).
_DOUBT_TEXT = re.compile(
    r'checking your browser|browser (?:check|verification)|enable javascript|javascript is (?:required|disabled)|'
    r'captcha|are you (?:a )?(?:human|robot)|not a robot|human verification|verify(?:ing)? (?:that )?you are|'
    r'security check|request is being verified|one moment,? please', re.I)
_DOUBT_RAW = re.compile(rb'captcha|turnstile|challenge-form|challenge-platform|cf-chl|_incapsula_resource|awswaf|aws-waf',
                        re.I)


class _VisibleText(HTMLParser):
    """The title and the text a reader sees: tags, comments, scripts, styles and templates removed."""
    HIDDEN = {'script', 'style', 'template'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden, self.in_title, self.title, self.text = 0, False, [], []

    def handle_starttag(self, tag, attrs):
        if tag in self.HIDDEN:
            self.hidden += 1
        elif tag == 'title':
            self.in_title = True

    def handle_endtag(self, tag):
        if tag in self.HIDDEN:
            self.hidden = max(0, self.hidden - 1)
        elif tag == 'title':
            self.in_title = False

    def handle_data(self, data):
        if not self.hidden:
            (self.title if self.in_title else self.text).append(data)


def _visible(body):
    """(title, text), each with white space collapsed, from the first 128 KiB of a body."""
    page = _VisibleText()
    page.feed(body[:131072].decode('utf-8', errors='replace'))
    page.close()
    return ' '.join(' '.join(page.title).split()), ' '.join(' '.join(page.text).split())


def _browser_check(title, text):
    return bool(re.match(r'checking your browser\b', title, re.I) and _BROWSER_CHECK.search(text)
                and len(text.split()) <= 40)


def _doubtful(body):
    """A 403 that looks like a challenge without passing a strict test, or one longer than the recognizer's window
    (128 KiB): its tail was never judged (re-read 2026-11-30)."""
    if len(body) > 131072 or _DOUBT_RAW.search(body):
        return True
    title, text = _visible(body)
    return bool(_DOUBT_TEXT.search(f'{title} {text}'))
# The verification page of Orrville's and Wooster's archive hosts (2026-11-29; review 2026-11-30): the title "One
# moment, please...", the text "Please wait while your request is being verified..." and a script that reloads the
# page. A gate only together, on a small complete page (its text outside scripts at most 40 words): either alone, or
# the words quoted on an ordinary page, is not.
_WAIT = re.compile(rb'please wait while your request is being verified', re.I)


class _ChallengePage(HTMLParser):
    """Distinguish a page dominated by a challenge from a useful page with a contact widget."""
    def __init__(self):
        super().__init__()
        self.stack = []
        self.outside = []
        self.title = []
        self.widget = False
        self.contact_fields = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        marker = ' '.join(attrs.get(k) or '' for k in ('id', 'class', 'name', 'action', 'src'))
        if tag != 'script' and re.search(
                r'g-recaptcha|h-captcha|cf-turnstile|frc-captcha|captcha|challenge-form', marker, re.I):
            self.widget = True
        if (tag == 'textarea' and not re.search(r'captcha|turnstile', marker, re.I)) or (tag == 'input' and (
                attrs.get('type') in {'email', 'tel'} or attrs.get('name') in {'message', 'subject'})):
            self.contact_fields = True
        if tag == 'body' and 'head' in self.stack:   # HTML lets <body> close the head implicitly
            del self.stack[self.stack.index('head'):]
        if tag not in {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'wbr'}:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.stack:
            del self.stack[len(self.stack) - 1 - self.stack[::-1].index(tag):]

    def handle_data(self, data):
        if 'script' in self.stack and re.search(r'\bturnstile\s*\.\s*render\s*\(', data, re.I):
            self.widget = True
        if 'title' in self.stack:
            self.title.append(data)
        elif not {'head', 'script', 'style', 'noscript', 'form', 'nav', 'header', 'footer'}.intersection(self.stack):
            self.outside.append(data)

    def is_gate(self, complete=True):
        if not self.widget:
            return False
        if re.search(r'human verification|attention required|access denied|security check',
                     ' '.join(self.title), re.I):
            return True
        # A widget alone is not a barrier. Short pages consisting of the challenge and its instructions are;
        # ordinary forms have message/contact controls, and substantive agency pages have surrounding text.
        return complete and not self.contact_fields and len(' '.join(self.outside).split()) <= 40


def _bot(response, body=b'', *, complete=True):
    headers = response.headers
    complete = complete and len(body) <= 131072
    gate = bool(_INCAPSULA_GATE.search(body))   # the whole body: an interstitial may carry a large inline payload
    body = body[:131072]
    if (headers.get('cf-mitigated', '').lower() == 'challenge'
            or headers.get('x-amzn-waf-action', '').lower() in {'challenge', 'captcha'}
            or gate or bool(_BOT.search(body))):
        return True
    if complete and _WAIT.search(body):
        page = _ChallengePage()
        page.feed(body.decode('utf-8', errors='replace'))
        text = ' '.join(' '.join(page.outside).split())
        if (page.title and re.match(r'\s*one moment,\s*please\b', page.title[0], re.I)
                and _WAIT.search(text.encode()) and len(text.split()) <= 40):
            return True
    # Explicit gate titles plus widgets remain recognizable in a prefix; dominance needs a complete page.
    if complete and _TEXT_HINT.search(body):
        title, text = _visible(body)
        if _BOT_TEXT.search(f'{title} {text}') or _browser_check(title, text):
            return True
    if not re.search(rb'captcha|turnstile|challenge-form', body, re.I):
        return False
    page = _ChallengePage()
    page.feed(body.decode('utf-8', errors='replace'))
    return page.is_gate(complete)


# ------------------------------------------------------------------ the residential tier's files (pipeline state)

def _env_bytes(name, default):
    try:
        return max(0, int(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return default


def _today():
    return datetime.now(UTC).strftime('%Y-%m-%d')


def _atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f'.{path.name}.{os.getpid()}.{threading.get_ident()}.tmp')
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _read_ledger(day_cap):
    """The day ledger. A missing file starts empty; an unreadable one counts today as spent (the tier rests until the
    next UTC day rather than guess what was used), and is replaced at the next write."""
    path = RESIDENTIAL_DIR / 'ledger.json'
    try:
        doc = json.loads(path.read_text())
        days = doc['days']
        if not isinstance(days, dict) or not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0
                                                 for v in days.values()):
            raise ValueError('ledger')
        return {'days': dict(days)}
    except FileNotFoundError:
        return {'days': {}}
    except (OSError, ValueError, KeyError, TypeError):
        print('residential byte ledger unreadable; today counted as spent', flush=True)
        return {'days': {_today(): day_cap}}


def _write_ledger(ledger):
    days = dict(sorted(ledger['days'].items())[-LEDGER_DAYS:])
    ledger['days'] = days
    _atomic_write(RESIDENTIAL_DIR / 'ledger.json', json.dumps({'days': days}, indent=1, sort_keys=True).encode())


def residential_hosts():
    """{host: entry} from the allow list: a host is listed only with its written reason (an entry without one is
    ignored). Read again when the file changes; a missing or unreadable list allows no host."""
    path = RESIDENTIAL_HOSTS
    try:
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size)
        if _hosts_cache.get('key') != key:
            doc = json.loads(path.read_text())
            hosts = {}
            for name, entry in (doc.get('hosts') or {}).items():
                if (_valid_host(name) and isinstance(entry, dict) and isinstance(entry.get('reason'), str)
                        and entry['reason'].strip()):
                    hosts[name.lower()] = entry
            _hosts_cache.clear()
            _hosts_cache.update(key=key, hosts=hosts)
        return _hosts_cache['hosts']
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def _allowed(host):
    return residential_hosts().get(host.lower()) if _valid_host(host) else None


def _interval_hours(entry):
    value = entry.get('min_interval_hours', INTERVAL_HOURS)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else \
        INTERVAL_HOURS


def _stable_address(url):
    """The address without its session-varying parts, so a file's memory outlives a session (Luna review 2026-12-06,
    P2): an Oracle APEX address (its path ends in /f) keeps the session id in p=App:Page:Session:..., so the third field
    of p is left out (TDEC's CSV is f?p=2005:34140:<session>:CSV::::); a query parameter named session (APEX's newer
    addresses) is left out; the fragment is dropped."""
    parts = urlsplit(url)
    apex = parts.path.rstrip('/').rsplit('/', 1)[-1] == 'f'
    query = []
    for name, value in parse_qsl(parts.query, keep_blank_values=True):
        if name.lower() == 'session':
            continue
        if apex and name == 'p':
            fields = value.split(':')
            if len(fields) >= 3:
                fields[2] = ''
            value = ':'.join(fields)
        query.append((name, value))
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, urlencode(query), ''))


def _file_key(url, source_id=None):
    """The memory's key: the source and the file's stable address (_stable_address)."""
    return hashlib.sha256(f'{source_id}\n{_stable_address(url)}'.encode('utf-8', 'surrogatepass')).hexdigest()[:32]


def _files():
    try:
        doc = json.loads((RESIDENTIAL_DIR / 'files.json').read_text())
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _body_path(key):
    return RESIDENTIAL_DIR / 'bodies' / f'{key}.bin'


def _save_files(doc):
    """Keep the FILES_MAX most recently read memories, none unread for 30 days, and only their kept bodies."""
    now = time.time()
    live = {k: v for k, v in doc.items() if isinstance(v, dict) and re.fullmatch(r'[0-9a-f]{32}', k)
            and now - float(v.get('read_at_epoch') or 0) < 30 * 86400}
    keep = dict(sorted(live.items(), key=lambda kv: -float(kv[1].get('read_at_epoch') or 0))[:FILES_MAX])
    _atomic_write(RESIDENTIAL_DIR / 'files.json', json.dumps(keep, indent=1, sort_keys=True).encode())
    bodies = RESIDENTIAL_DIR / 'bodies'
    if bodies.is_dir():
        for path in bodies.glob('*.bin'):
            if not keep.get(path.stem, {}).get('body'):
                path.unlink(missing_ok=True)


def _clean_header(value):
    """A validator as it may be sent back: printable ASCII on one line, at most 200 characters."""
    return value if isinstance(value, str) and 0 < len(value) <= 200 and re.fullmatch(r'[\x20-\x7e]+', value) else None


def _if_none_match(etag):
    """The ETag as the host gave it and, when it ends in the content coding Apache's mod_deflate or mod_brotli adds to a
    compressed answer ('"900df-659dfeda73000-gzip"'), also as it was before that suffix: Apache compares a request's
    tags with the file's own, so the suffixed tag alone never matches (www.tn.gov, 2026-12-06: it answered 200 with the
    whole file again; If-Modified-Since is ignored whenever If-None-Match is sent, RFC 9110 13.1.3)."""
    m = re.fullmatch(r'(W/)?"([^"]+)-(?:gzip|br|deflate|zstd)"', etag)
    return f'{etag}, {m.group(1) or ""}"{m.group(2)}"' if m else etag


def _remember_file(key, host, got):
    """After a complete 200 through the tier: its validators and, with one, its body (up to CACHE_MAX), or only the
    time of the read (the interval)."""
    etag, modified = _clean_header(got.headers.get('ETag')), _clean_header(got.headers.get('Last-Modified'))
    body = got.content or b''
    keep = bool(etag or modified) and len(body) <= CACHE_MAX
    with _files_lock:
        doc = _files()
        doc[key] = {'host': host, 'read_at': datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'),
                    'read_at_epoch': time.time(), 'etag': etag if keep else None,
                    'last_modified': modified if keep else None, 'body': keep, 'size': len(body),
                    'content_type': _clean_header(got.headers.get('Content-Type'))}
        try:
            if keep:
                _atomic_write(_body_path(key), body)
            _save_files(doc)
        except OSError:
            pass   # no memory: the next read is a full one, still under the caps


def _kept_copy(key):
    """(memory, body) for a file whose validators can be sent back, else (memory or None, None)."""
    with _files_lock:
        memory = _files().get(key)
        if not isinstance(memory, dict):
            return None, None
        if not memory.get('body') or not (memory.get('etag') or memory.get('last_modified')):
            return memory, None
        try:
            return memory, _body_path(key).read_bytes()
        except OSError:
            return memory, None


def _touch_file(key, got):
    """A 304: the kept copy is current; its validators follow the host's latest."""
    with _files_lock:
        doc = _files()
        memory = doc.get(key)
        if not isinstance(memory, dict):
            return
        memory['read_at'] = datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')
        memory['read_at_epoch'] = time.time()
        for header, name in (('ETag', 'etag'), ('Last-Modified', 'last_modified')):
            if _clean_header(got.headers.get(header)):
                memory[name] = _clean_header(got.headers.get(header))
        try:
            _save_files(doc)
        except OSError:
            pass


def _from_copy(got, memory, body):
    """The kept copy as the 200 it was, for a 304 to the tier's own conditional request."""
    safe = requests.Response()
    safe.status_code, safe.url, safe.reason = 200, got.url, 'OK'
    if memory.get('content_type'):
        safe.headers['Content-Type'] = memory['content_type']
    for header, name in (('ETag', 'etag'), ('Last-Modified', 'last_modified')):
        if memory.get(name):
            safe.headers[header] = memory[name]
    safe.headers['Content-Length'] = str(len(body))
    safe.encoding = requests.utils.get_encoding_from_headers(safe.headers)
    safe._content, safe._content_consumed = body, True
    safe.raw = io.BytesIO(body)
    safe.history, safe.request, safe.elapsed = list(getattr(got, 'history', ())), got.request, got.elapsed
    safe.cookies = got.cookies
    return safe


class ProxyState:
    """In-memory discovery, host barriers, and atomic body-byte reservations for one ingestion run."""
    host_wait = 30      # seconds a worker waits for another worker's verdict on the same host
    host_lease = 900    # seconds after which a worker's claim on a host counts as abandoned
    def __init__(self, limit=None, key=None):
        self.key = key if key is not None else os.environ.get('WEBSHARE_API', '')
        mask_secret(self.key)
        try:
            self.limit = max(0, int(limit if limit is not None else os.environ.get('WEBSHARE_MAX_BYTES', DEFAULT_LIMIT)))
        except (TypeError, ValueError):
            self.limit = DEFAULT_LIMIT
        self.used = 0
        self.loaded = False
        self.proxies = {}       # tier -> the first proxy tried
        self.spares = {}        # tier -> other proxies of the tier, tried only after a connection-phase failure
        self.blocked = set()
        self.refusals = {}
        self.announced = set()
        self.announce_full = False
        self.unreachable_at = {}   # host -> {tier: {attempt, ...}}: proxies that failed to connect to it this run
        self.warned = False
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.trying = {}
        self.residential_login = None   # (username base, password) of the active residential plan, from discovery
        self.residential_plan = None    # its plan id, for Webshare's statistics (never printed)
        self.res_counted_by = None      # 'webshare' when the day's total includes Webshare's own count, else 'ledger'
        self.res_caps = (_env_bytes('WEBSHARE_RESIDENTIAL_DAY_BYTES', DAY_BYTES),
                         _env_bytes('WEBSHARE_RESIDENTIAL_RUN_BYTES', RUN_BYTES))
        self.res_run = 0
        self.res_ledger = None          # {'days': {YYYY-MM-DD: bytes}}, read at first use
        self.res_broken = False         # the ledger could not be saved: the tier is off for the run

    def announce(self, host):
        """True the first time a host's fallback line is due in this run: one line per host per run, whatever later
        requests to it meet. Only a valid host name; at most MAX_HOSTS hosts, then one line says the run stops
        announcing new ones."""
        with self.lock:
            if not _valid_host(host) or host in self.announced:
                return False
            if len(self.announced) >= MAX_HOSTS:
                if not self.announce_full:
                    self.announce_full = True
                    print(f'fallback: {MAX_HOSTS} hosts reported this run; no line for further hosts', flush=True)
                return False
            self.announced.add(host)
            return True

    def unreachable(self, host):
        """{tier: [attempt, ...]}: the proxies of each tier that failed to connect to the host this run."""
        with self.lock:
            return {tier: sorted(tries) for tier, tries in self.unreachable_at.get(host, {}).items()}

    def no_connection(self, host, tier, attempt):
        """Remember that the tier's proxy for this attempt failed to connect to the host (review 2026-12-06, P2-2).
        True once per host: when this makes every proxy of every tier unreachable for it."""
        with self.lock:
            if (not _valid_host(host) or tier not in TIERS or isinstance(attempt, bool) or not isinstance(attempt, int)
                    or not 0 <= attempt < TRIES):
                return False
            if host not in self.unreachable_at and len(self.unreachable_at) >= MAX_HOSTS:
                return False
            tiers = self.unreachable_at.setdefault(host, {})
            before = self._all_unreachable(tiers)
            tiers.setdefault(tier, set()).add(attempt)
            return not before and self._all_unreachable(tiers)

    def _all_unreachable(self, tiers):
        counts = {tier: 1 + len(self.spares.get(tier) or []) for tier, address in self.proxies.items() if address}
        return bool(counts) and all(set(range(n)) <= tiers.get(tier, set()) for tier, n in counts.items())

    def barrier(self, host, mark=False):
        with self.lock:
            if mark:
                self.blocked.add(host)
            return host in self.blocked

    def refused(self, host, note=None):
        """Hosts whose plain 403 no eligible tier read this run: None (not known), '' or the bot-check note a tier met.
        Later 403s from the host return at once; its direct reads go on."""
        with self.cond:
            if note is not None:
                self.refusals[host] = self.refusals.get(host) or note
                self.cond.notify_all()
            return self.refusals.get(host)

    def try_host(self, host):
        """Check and claim a host's plain-403 retry in one step: {'claim': token} (go ahead, then release_host with
        that token), {'refused': '' or a bot-check note} when no tier read it this run, or {'busy': True} when another
        worker still holds it after host_wait seconds (the caller returns its direct 403). A claim older than
        host_lease was abandoned."""
        with self.cond:
            deadline = time.monotonic() + self.host_wait
            while True:
                if host in self.refusals:
                    return {'refused': self.refusals[host]}
                held = self.trying.get(host)
                if held is None or time.monotonic() - held[1] >= self.host_lease:
                    token = secrets.token_hex(16)
                    self.trying[host] = (token, time.monotonic())
                    return {'claim': token}
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return {'busy': True}
                self.cond.wait(min(remaining, 1.0))

    def release_host(self, host, token, note=None):
        """Remove the caller's own claim only (an expired owner cannot clear its successor's) and keep a verdict."""
        with self.cond:
            if (self.trying.get(host) or (None,))[0] == token:
                del self.trying[host]
            if note is not None:
                self.refusals[host] = self.refusals.get(host) or note
            self.cond.notify_all()

    def available(self):
        with self.lock:
            if self.used >= self.limit:
                if not self.warned:
                    print('proxy byte cap reached; proxy retries disabled for this run', flush=True)
                    self.warned = True
                return False
            return True

    def claim(self, amount):
        with self.lock:
            if not self.available():
                return 0
            size = min(max(0, amount), self.limit - self.used)
            self.used += size
            return size

    def refund(self, amount):
        with self.lock:
            self.used = max(0, self.used - max(0, amount))

    # ---- the residential tier's bytes: a run's in memory, a UTC day's in the ledger file saved with the state

    def _ledger(self):
        """The day ledger, read at the run's first residential use, when today's total also takes Webshare's own count
        if that is larger (Luna review 2026-12-06, P1: the ledger reaches R2 only with a successful run's state, so a
        run that spent the day's allowance and then failed would let the next spend it again)."""
        if self.res_ledger is None:
            self.res_ledger = _read_ledger(self.res_caps[0])
            counted = self._webshare_today()
            self.res_counted_by = 'ledger' if counted is None else 'webshare'
            today = _today()
            if counted is not None and counted > int(self.res_ledger['days'].get(today, 0)):
                self.res_ledger['days'][today] = counted
                self._save_ledger()
        return self.res_ledger

    def _webshare_today(self):
        """Today's (UTC) bytes on the residential plan by Webshare's own statistics, or None when they cannot be read:
        one call per run, GET stats/aggregate/ with the plan's id from 00:00Z to now, its bandwidth_total
        (apidocs.webshare.io/proxystats/aggregate; the whole plan's use, every machine's). Only that number is kept,
        and nothing of the answer is printed."""
        if not self.key:
            return None
        try:
            self.proxy(TIERS[0], 0)        # discovery, for the plan's id
            if not self.residential_plan:
                return None
            now = datetime.now(UTC).replace(microsecond=0)
            start = now.replace(hour=0, minute=0, second=0)
            r = requests.get(urljoin(API, 'stats/aggregate/'),
                             params={'plan_id': self.residential_plan, 'timestamp__gte': start.isoformat(),
                                     'timestamp__lte': now.isoformat()},
                             headers={'Authorization': 'Token ' + self.key}, timeout=(15, 15), allow_redirects=False,
                             stream=True)
            try:
                total = None
                if r.status_code == 200:
                    # a bounded read (re-read 2026-12-06, P2): requests' read timeout limits idle time only, so an
                    # answer that trickles in could hold the lock residential_status() keeps around this call
                    deadline, body = time.monotonic() + STATS_DEADLINE_S, bytearray()
                    while True:
                        if time.monotonic() > deadline or len(body) > STATS_MAX_BYTES:
                            return None
                        chunk = r.raw.read(8192, decode_content=True)
                        if not chunk:
                            break
                        body += chunk
                    total = json.loads(bytes(body)).get('bandwidth_total')
            finally:
                r.close()
        except Exception:  # no address, account value or answer text escapes
            return None
        if isinstance(total, bool) or not isinstance(total, (int, float)) or not 0 <= total < 1e13:
            return None
        return int(total)

    def _save_ledger(self):
        try:
            _write_ledger(self.res_ledger)
            return True
        except OSError:
            if not self.res_broken:
                print('residential byte ledger could not be saved; residential tier off for this run', flush=True)
            self.res_broken = True
            return False

    def residential_status(self):
        """{'day', 'day_cap', 'run', 'run_cap', 'stop'}: bytes counted today (UTC) and this run, and which cap is
        reached ('run', 'day') or None."""
        with self.lock:
            day_cap, run_cap = self.res_caps
            used = int(self._ledger()['days'].get(_today(), 0))
            stop = ('run' if self.res_broken or self.res_run >= run_cap else 'day' if used >= day_cap else None)
            return {'day': used, 'day_cap': day_cap, 'run': self.res_run, 'run_cap': run_cap, 'stop': stop,
                    'counted_by': self.res_counted_by}

    def residential_claim(self, amount):
        """Reserve up to `amount` residential bytes under both caps; the bytes granted (0 at a cap). The day's total
        is saved before the bytes are granted, so a run that dies keeps its count."""
        with self.lock:
            if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0 or self.res_broken:
                return 0
            day_cap, run_cap = self.res_caps
            ledger, today = self._ledger(), _today()
            used = int(ledger['days'].get(today, 0))
            size = max(0, min(amount, run_cap - self.res_run, day_cap - used))
            if size:
                ledger['days'][today] = used + size
                if not self._save_ledger():
                    ledger['days'][today] = used
                    return 0
                self.res_run += size
            return size

    def residential_refund(self, amount):
        with self.lock:
            if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
                return
            ledger, today = self._ledger(), _today()
            self.res_run = max(0, self.res_run - amount)
            ledger['days'][today] = max(0, int(ledger['days'].get(today, 0)) - amount)
            self._save_ledger()

    def residential(self, session):
        """The residential plan's address for one sticky session (Webshare's username {base}-{country}-{session}: the
        same session id routes to the same exit address), or None without an active residential plan."""
        if isinstance(session, bool) or not isinstance(session, int) or not 0 < session < 10 ** 9:
            return None
        with self.lock:
            self.proxy(TIERS[0], 0)   # discovery, once per run
            if not self.residential_login:
                return None
            base, password = self.residential_login
            return (f'http://{base}-{RESIDENTIAL_COUNTRY}-{session}:{quote(password, safe="")}'
                    f'@{RESIDENTIAL_HOST}:{RESIDENTIAL_PORT}')

    def _backbone(self, plan_id):
        """(username base, password) of a residential plan: the first entry of its backbone list (one entry of one
        page; a residential plan is listed in backbone mode only: apidocs.webshare.io/proxy-list/list). The port (80)
        and the host (p.webshare.io) are Webshare's public ones, never masked: a mask of '80' would hide every 80 in
        the log."""
        for p in self._pages('proxy/list/', {'mode': 'backbone', 'plan_id': plan_id, 'page': 1, 'page_size': 1},
                             mask=('username', 'password')):
            user, password = str(p.get('username') or ''), str(p.get('password') or '')
            base = user.split('-')[0]
            mask_secret(base)
            if (re.fullmatch(r'[A-Za-z0-9_]{%d,64}' % SECRET_MIN, base)
                    and re.fullmatch(r'[\x21-\x7e]{%d,128}' % SECRET_MIN, password)):
                return base, password
            return None
        return None

    def _pages(self, path, params=None, mask=('proxy_address', 'port', 'username', 'password')):
        url = urljoin(API, path)
        seen = set()
        while url:
            # Never forward the API token to a pagination redirect or an unrelated endpoint.
            if not url.startswith(API) or url in seen:
                raise ValueError('invalid discovery pagination')
            seen.add(url)
            r = requests.get(url, params=params, headers={'Authorization': 'Token ' + self.key},
                             timeout=(15, 30), allow_redirects=False)
            try:
                if r.status_code != 200:
                    raise ValueError('discovery refused')
                doc = r.json()
            finally:
                r.close()
            if path == 'proxy/list/':
                for proxy in doc['results']:
                    for name in mask:
                        mask_secret(proxy.get(name))
            yield from doc['results']
            url = urljoin(url, doc['next']) if doc.get('next') else None
            params = None

    def proxy(self, tier, attempt=0):
        """The tier's proxy for this try: attempt 0 is the tier's first proxy; 1 and 2, tried only after a
        connection-phase failure, are others of the same tier; None when the tier has no such proxy."""
        with self.lock:
            if not self.loaded:
                self.loaded = True  # API failures too: do not retry discovery for every feed.
                try:
                    plans = list(self._pages('subscription/plan/'))
                    for plan in plans:
                        if plan.get('status') != 'active':
                            continue
                        subtype = plan.get('proxy_subtype')
                        if subtype == 'residential':
                            # the third tier, for allow-listed hosts only (module docstring); never a direct proxy
                            if self.residential_login is None:
                                try:
                                    self.residential_login = self._backbone(plan['id'])
                                    self.residential_plan = plan['id'] if self.residential_login else None
                                except Exception:
                                    self.residential_login = None
                            continue
                        route = ('proxy-datacenter' if subtype in {'default', 'premium'} else
                                 'proxy-isp' if subtype == 'isp' else None)
                        if route is None or route in self.proxies:
                            continue
                        # Up to TRIES proxies per tier, drawn from the plan's first valid ones. A refusal never moves
                        # on to another address of the tier; only a connection-phase failure does (_fallback).
                        found = []
                        for p in self._pages('proxy/list/', {'mode': 'direct', 'plan_id': plan['id']}):
                            if p.get('valid') is not True:
                                continue
                            host = str(p['proxy_address'])
                            port = int(p['port'])
                            if not re.fullmatch(r'[a-zA-Z0-9.-]+', host) or not 1 <= port <= 65535:
                                continue
                            if min(len(str(p['username'])), len(str(p['password']))) < SECRET_MIN:
                                continue      # a credential the body check could not safely cover is never used
                            user, password = quote(str(p['username']), safe=''), quote(str(p['password']), safe='')
                            mask_secret(user)
                            mask_secret(password)
                            address = f'http://{user}:{password}@{host}:{port}'
                            mask_secret(address)
                            if address not in found:
                                found.append(address)
                            if len(found) >= CANDIDATES:
                                break
                        if found:
                            chosen = random.sample(found, min(TRIES, len(found)))
                            self.proxies[route], self.spares[route] = chosen[0], chosen[1:]
                except Exception:  # no discovery error, address, credential or response body escapes
                    print('proxy discovery unavailable; available routes only', flush=True)
            if not isinstance(attempt, int) or isinstance(attempt, bool) or not 0 <= attempt < TRIES:
                return None
            if attempt == 0:
                return self.proxies.get(tier)
            spares = self.spares.get(tier) or []
            return spares[attempt - 1] if attempt <= len(spares) else None


def state():
    global _state
    if _state is None:
        if os.environ.get('WEBSHARE_SOCKET'):
            from proxy_run import connect
            _state = connect(os.environ['WEBSHARE_SOCKET'])
        else:
            _state = ProxyState()
    return _state


def _challenge(r, body, shared, source_host, *, complete=True, mark=True):
    """Raise BotCheck for a challenge; mark=True also stops every later request to the host in this run."""
    if _bot(r, body, complete=complete):
        host = _host(r.url) if r.url else source_host
        if mark:
            shared.barrier(host, True)
            shared.barrier(source_host, True)
        r.close()
        raise BotCheck(f'bot check at {host}') from None


def _status_response(r, host):
    """Preserve HTTP refusal semantics without retaining provider text or a partial body."""
    code = r.status_code
    safe = requests.Response()
    safe.status_code, safe.url = code, r.url
    safe.reason = f'HTTP {code}'
    safe._content, safe._content_consumed = f'HTTP {code}'.encode(), True

    def raise_status():
        raise ProxyFetchError(f'HTTP {code} at {host}') from None

    safe.raise_for_status = raise_status
    return safe


def _incomplete_response(r, host):
    r.close()
    if r.status_code >= 400:
        safe = _status_response(r, host)
        safe._body_incomplete = True   # the recognizers never saw the whole body: never a plain refusal
        return safe
    # Never let a truncated 2xx payload appear to be a successful collection.
    raise ProxyFetchError(f'HTTP {r.status_code} at {host}; incomplete response') from None


def _read_direct(r, shared, host):
    _challenge(r, b'', shared, host)
    chunks, sample = [], b''
    try:
        for chunk in r.iter_content(CHUNK):
            chunks.append(chunk)
            if len(sample) < 131072:
                sample = (sample + chunk)[:131072]
                _challenge(r, sample, shared, host, complete=False)
    except ProxyFetchError:
        raise
    except (requests.RequestException, OSError):
        return _incomplete_response(r, host)
    r._content, r._content_consumed = b''.join(chunks), True
    _challenge(r, r._content, shared, host)
    return r


def _credential_values(address, residential=False):
    """The exact proxy values in this attempt, including their wire and URL-encoded forms: the credentials, the proxy's
    address and address:port, and the whole proxy URL. Never the bare port (follow-up 2026-12-06): four digits that
    turn up in a source's own numbers, an APEX session id or a redirect's query, where taking them out corrupted data
    and refused redirects; a port with its address is still taken out. residential: the username's base as well, the
    part every session's username shares (its address and port, p.webshare.io:80, are Webshare's public ones)."""
    parts = urlsplit(address)
    user, password = unquote(parts.username or ''), unquote(parts.password or '')
    host, number = parts.hostname or '', str(parts.port or '')
    raw_url = f'{parts.scheme}://{user}:{password}@{host}:{number}'
    raw = {address, raw_url, host, f'{host}:{number}' if host and number else '', user, password, parts.username,
           parts.password} - {'', None}
    if residential:
        raw.add(user.split('-')[0])
    raw -= {''}
    values = set(raw)
    for value in raw:
        values.update((quote(value, safe=''), quote(value), quote_plus(value)))
    values.update(re.sub(r'%[0-9A-Fa-f]{2}', lambda m: m[0].lower(), value) for value in list(values))
    return values


def _secret_values(address):
    """The proxy's credentials as they could appear in an answer's body: the username (and a residential session's
    username base) and the password, with their URL-encoded forms, in the encodings a text body may use. A body that
    holds one is refused, never rewritten (_read_proxy). Every credential discovery accepts is checked: discovery
    takes none shorter than SECRET_MIN (Luna review 2026-12-06, P1), so nothing accepted escapes the check, and a short
    value that would match ordinary text is never in use."""
    parts = urlsplit(address)
    user, password = unquote(parts.username or ''), unquote(parts.password or '')
    raw = {user, password, user.split('-')[0] if parts.hostname == RESIDENTIAL_HOST else ''} - {''}
    texts = set(raw)
    for value in raw:
        texts.update((quote(value, safe=''), quote_plus(value)))
    texts.update(re.sub(r'%[0-9A-Fa-f]{2}', lambda m: m[0].lower(), value) for value in list(texts))
    found = set()
    for encoding in ('utf-8', 'utf-16-le', 'utf-16-be', 'utf-32-le', 'utf-32-be'):
        found.update(value.encode(encoding) for value in texts)
    return found


def _scrubber(values):
    pattern = re.compile('|'.join(re.escape(v) for v in sorted(values, key=len, reverse=True)))
    return lambda value: pattern.sub('[proxy]', value) if value is not None else None


def _validate_proxy_redirect(r, values):
    if not r.is_redirect:
        return
    target = urljoin(r.url, r.headers['Location'])
    validate_url(target)
    parts = urlsplit(target)
    # Include netloc (port too) and decode nested query encoding before any redirect request is prepared.
    for surface in (parts.netloc, parts.query):
        pending, seen = [surface], set()
        while pending:
            surface = pending.pop()
            if surface in seen:
                continue
            seen.add(surface)
            if any(value in surface for value in values):
                raise ProxyFetchError('proxy values in redirect target') from None
            pending.extend((unquote(surface), unquote_plus(surface)))


def _scrub_response(r, values):
    """Return a detached response: raw streams, requests and cookies must not retain the original values. The proxy's
    values are taken out of what a reader may log or raise (the URL, the reason, the headers, the cookies, the request's
    URL and headers); the body is the source's, byte for byte, never rewritten (follow-up 2026-12-06: taking a port's
    digits out of TDEC's CSV would have turned its numbers into "[proxy]"). A refusal's body never reaches a reader
    anyway (_status_response keeps only its status)."""
    scrub = _scrubber(values)
    safe = requests.Response()
    safe.status_code, safe.url, safe.reason = r.status_code, scrub(r.url), scrub(r.reason)
    safe._body_incomplete = getattr(r, '_body_incomplete', False)
    safe.encoding, safe.elapsed = r.encoding, r.elapsed
    safe.headers.update({scrub(k): scrub(v) for k, v in r.headers.items()})
    safe._content = r.content
    safe._content_consumed = True
    safe.raw = io.BytesIO(safe._content)
    safe.history = [_scrub_response(item, values) for item in getattr(r, 'history', ())]
    safe.cookies = requests.cookies.cookiejar_from_dict({scrub(k): scrub(v) for k, v in r.cookies.items()})
    if r.request is not None:
        safe.request = requests.PreparedRequest()
        safe.request.method, safe.request.url = r.request.method, scrub(r.request.url)
        safe.request.headers = requests.structures.CaseInsensitiveDict(
            {scrub(k): scrub(v) for k, v in r.request.headers.items()})
    return safe


class _Meter:
    """The residential tier's count for one engagement: each byte is reserved under the tier's caps (the broker's day
    ledger and run total) and the run's whole proxy budget; each request adds REQUEST_OVERHEAD. stop says which cap
    ended a read ('day', 'run' or 'budget')."""
    def __init__(self, shared):
        self.shared, self.used, self.stop = shared, 0, None

    def claim(self, amount):
        got = self.shared.residential_claim(int(amount))
        if not got:
            self.stop = self.shared.residential_status().get('stop') or 'run'
            return 0
        general = self.shared.claim(got)
        if general < got:
            self.shared.residential_refund(got - general)
        if not general:
            self.stop = 'budget'
        self.used += general
        return general

    def refund(self, amount):
        amount = max(0, int(amount))
        if amount:
            self.shared.refund(amount)
            self.shared.residential_refund(amount)
            self.used = max(0, self.used - amount)

    def settle(self, size):
        """After a whole body: its TLS framing (FRAMING of its bytes), counted as far as the caps allow."""
        extra = int(size * FRAMING)
        if extra > 0:
            self.claim(extra)

    def hop(self, length=None):
        """Count a request's overhead (its request and answer headers have crossed the proxy already, so they are
        counted first, whatever follows); False at a cap, or when the body's stated length would pass one: that body is
        never read (Luna review 2026-12-06, P1: the overhead of a refused oversized answer went uncounted)."""
        if self.claim(REQUEST_OVERHEAD) < REQUEST_OVERHEAD:   # a part granted stays counted
            self.stop = self.stop or self.shared.residential_status().get('stop') or 'run'
            return False
        if length is not None:
            status = self.shared.residential_status()
            run_room, day_room = status['run_cap'] - status['run'], status['day_cap'] - status['day']
            if length + int(length * FRAMING) > min(run_room, day_room):
                self.stop = 'run' if run_room <= day_room else 'day'
                return False
        return True


def _read_proxy(r, shared, host, values, mark=True, meter=None, secrets=()):
    """Bound decoded body bytes before buffering, including refusals and redirect bodies.

    Reservations precede reads. Failed reads keep their reservation (conservative). A stream with no stated
    length that exactly fills the budget fails closed; no extra read is made just to find its EOF. meter: what the
    bytes are counted against (the run's budget; the residential tier's _Meter adds its caps, a request's overhead, and
    ends a read whose stated length would pass them before any of its body is read).
    """
    meter = meter if meter is not None else shared
    _validate_response_urls(r)
    _validate_proxy_redirect(r, values)
    # Challenge metadata must not be allowed to echo a diagnostic proxy host.
    r.url = _scrubber(values)(r.url)
    _challenge(r, b'', shared, host, mark=mark)
    chunks, size = [], 0
    length = r.headers.get('Content-Length')
    length = int(length) if length and length.isdigit() and not r.headers.get('Content-Encoding') else None
    if hasattr(meter, 'hop') and not meter.hop(length):
        raise ProxyFetchError(f'proxy byte cap at {host}')
    while length is None or size < length:
        amount = meter.claim(min(CHUNK, length - size) if length is not None else CHUNK)
        if not amount:
            raise ProxyFetchError(f'proxy byte cap at {host}')
        try:
            chunk = r.raw.read(amount, decode_content=True)
        except Exception:
            return _incomplete_response(r, host)
        meter.refund(amount - len(chunk))
        if not chunk:
            break
        chunks.append(chunk)
        size += len(chunk)
        if size <= 131072 + CHUNK:
            _challenge(r, b''.join(chunks), shared, host, complete=False, mark=mark)
    # The body is whole: let urllib3 see its end, so the connection goes back to the pool clean. A stated length met
    # (above all Content-Length: 0, an APEX redirect's) leaves http.client's answer open, and the redirect's next hop on
    # the kept-alive connection then failed with "Connection aborted (ResponseNotReady)" (TDEC through a residential
    # exit, 2026-12-06, logged as "HTTP 302, then reset"). Nothing is left to read, so this costs no byte.
    drain = getattr(r.raw, 'drain_conn', None)
    if callable(drain):
        try:
            drain()
        except Exception:
            pass
    if hasattr(meter, 'settle'):
        meter.settle(size)
    r._content = b''.join(chunks)
    r._content_consumed = True
    _challenge(r, r._content, shared, host, mark=mark)
    # The body is passed on byte for byte (follow-up 2026-12-06), so one that holds this attempt's proxy credentials (a
    # proxy's own page, never a source's over https) is refused instead of handed to a reader that may save or print it.
    # A refusal's body (400 and over) never reaches a reader: _status_response keeps only its status.
    if secrets and r.status_code < 400 and any(secret in r._content for secret in secrets):
        r.close()
        raise ProxyFetchError(f'proxy values in the answer at {host}') from None
    return r


# Re-read 2026-11-30: the only headers a proxied request carries, those a public read needs. If-Range goes with Range
# (a ranged read joined across versions without it would be wrong); Connection is Requests' own default.
_PUBLIC_HEADERS = frozenset({'accept', 'accept-language', 'accept-encoding', 'user-agent', 'if-none-match',
                             'if-modified-since', 'if-range', 'range', 'referer', 'cache-control', 'connection'})
# A query parameter whose name looks like a credential (case-insensitive, also as the last part of a longer name).
_SECRET_PARAM = re.compile(r'(?:^|[_.-])(?:key|apikey|api_key|token|access_token|auth|sig|signature|password|secret)$',
                           re.I)


def _public_headers(headers):
    return {k: v for k, v in (headers or {}).items() if str(k).lower() in _PUBLIC_HEADERS}


def _prepared(getter, url, kwargs):
    """The request as the caller's own getter would prepare it (session headers, cookie jar, auth, netrc, params), or
    None when Requests cannot prepare it."""
    fields = {k: kwargs[k] for k in ('headers', 'params', 'auth', 'cookies') if kwargs.get(k) is not None}
    caller = getattr(getter, '__self__', None)
    try:
        if isinstance(caller, _REQUESTS_SESSION):
            return caller.prepare_request(requests.Request('GET', url, **fields))
        if getter is _REQUESTS_GET or getter is requests.get:
            with _REQUESTS_SESSION() as session:
                return session.prepare_request(requests.Request('GET', url, **fields))
        return requests.Request('GET', url, **fields).prepare()
    except Exception:
        return None


def _proxy_kwargs(getter, url, kwargs):
    """What a proxied request may carry, or None when the request must not go through a proxy at all.

    Every scheme: only the public headers; no auth, cookies, data, json or files. Plain http (the proxy reads it all):
    a request that would carry any other header (a session's cookies and auth included) or a query parameter named
    like a credential gets no proxy attempt. https keeps its query (the tunnel hides it from the proxy).
    """
    prepared = _prepared(getter, url, kwargs)
    if prepared is None:   # a request Requests cannot prepare is not replayed through a proxy
        return None
    if urlsplit(prepared.url).scheme != 'https':
        if {str(k).lower() for k in prepared.headers} - _PUBLIC_HEADERS:
            return None
        if any(_SECRET_PARAM.search(name) for name, _ in parse_qsl(urlsplit(prepared.url).query,
                                                                   keep_blank_values=True)):
            return None
    send = {k: v for k, v in kwargs.items() if k not in {'auth', 'cookies', 'data', 'json', 'files'}}
    if send.get('headers') is not None:
        send['headers'] = _public_headers(send['headers'])
    return send


def _session_proxy_get(session, url, kwargs, address, shared, host, values, received, mark=True, marks=None,
                       meter=None, carry=False, secrets=()):
    """Read at the adapter boundary: Session.send consumes redirect bodies even with stream=True.

    Prepare requests and resolve redirects using Requests itself (cookie jars, auth stripping, params and
    redirect method rules). Only the body read moves earlier, so even a redirect cannot evade the budget.
    marks['session'] is set when a redirect of this attempt set a cookie (a source opening a session, as an Oracle
    APEX page does): the cookie stays in this attempt's session and never reaches the caller's. carry: the first hop
    may carry a cookie too, because the attempt's session holds only the cookies the host set earlier in this read
    through the same residential exit (a residential session, https only; never the caller's).
    """
    request_keys = {'params', 'headers', 'cookies', 'auth', 'hooks', 'data', 'json', 'files'}
    request = session.prepare_request(requests.Request('GET', url, **{k: v for k, v in kwargs.items()
                                                                   if k in request_keys}))
    proxies = {'http': address, 'https': address}
    history = []
    for _ in range(session.max_redirects + 1):
        validate_url(request.url)
        if shared.barrier(_host(request.url)):
            raise BotCheck(f'bot check at {_host(request.url)}')
        settings = session.merge_environment_settings(request.url, proxies.copy(), True,
                                                       kwargs.get('verify'), kwargs.get('cert'))
        settings['timeout'] = kwargs.get('timeout')
        # Only the public headers at every hop: netrc and Requests' redirect handling can add others back. A later
        # hop may carry a cookie the source set during this attempt.
        keep = _PUBLIC_HEADERS | ({'cookie'} if history or carry else set())
        for name in [k for k in request.headers if k.lower() not in keep]:
            del request.headers[name]
        _charge(host)
        r = session.get_adapter(request.url).send(request, **settings)
        received.append(r.status_code)
        try:
            read = _read_proxy(r, shared, host, values, mark, meter, secrets)
            held = len(session.cookies)
            requests.cookies.extract_cookies_to_jar(session.cookies, request, r.raw)
            if marks is not None and read.is_redirect and len(session.cookies) > held:
                marks['session'] = True
        finally:
            r.close()
        r = _scrub_response(read, values)
        hook_settings = {**settings, 'proxies': {k: _scrubber(values)(v)
                                               for k, v in settings['proxies'].items()}}
        r = requests.hooks.dispatch_hook('response', request.hooks, r, **hook_settings)
        _validate_response_urls(r)
        _validate_proxy_redirect(r, values)
        r = _scrub_response(r, values)
        r.history = list(history)
        if not kwargs.get('allow_redirects', True) or not r.is_redirect:
            return r
        history.append(r)
        request = next(session.resolve_redirects(r, request, stream=True, timeout=settings['timeout'],
                                                verify=settings['verify'], cert=settings['cert'],
                                                proxies=proxies, yield_requests=True), None)
        if request is None:
            return r
    raise ProxyFetchError(f'redirects at {host}')


def _proxy_timeout(timeout):
    """The caller's timeout for a proxied request, with its connect part at most PROXY_CONNECT_S: a single timeout T
    over it becomes (PROXY_CONNECT_S, T), a pair (C, R) with C over it (PROXY_CONNECT_S, R), and none (PROXY_CONNECT_S,
    None), no read limit as the caller asked. A timeout within the limit, and a form this module does not know (a
    urllib3 Timeout object), are the caller's own."""
    if isinstance(timeout, (tuple, list)) and len(timeout) == 2:
        connect, read = timeout
    elif timeout is None or (isinstance(timeout, (int, float)) and not isinstance(timeout, bool)):
        connect = read = timeout
    else:
        return timeout
    if not isinstance(connect, bool) and isinstance(connect, (int, float)) and connect <= PROXY_CONNECT_S:
        return timeout
    return (PROXY_CONNECT_S, read)


def _proxy_get(get, url, kwargs, address, shared, host, values, received, mark=True, marks=None, meter=None,
               jar=None):
    """One proxied GET carrying only the public headers (_proxy_kwargs decides whether it may go at all), its connect
    wait at most PROXY_CONNECT_S (_proxy_timeout); a source that needs more refuses the proxy and the caller gets its
    direct answer. jar (the residential tier): the cookies
    the host set in this read through the same exit; an https request carries them, and the cookies this attempt is
    given are added to it. The caller's own cookies never enter it."""
    kwargs = {k: v for k, v in kwargs.items() if k not in {'auth', 'cookies', 'data', 'json', 'files'}}
    if kwargs.get('headers') is not None:
        kwargs['headers'] = _public_headers(kwargs['headers'])
    kwargs['timeout'] = _proxy_timeout(kwargs.get('timeout'))
    secrets = _secret_values(address)
    caller = getattr(get, '__self__', None)
    if isinstance(caller, _REQUESTS_SESSION) or get is _REQUESTS_GET:
        with _REQUESTS_SESSION() as session:
            if isinstance(caller, _REQUESTS_SESSION):
                # Copy outbound configuration only. Pools and all response/redirect state belong to this attempt.
                for name in _REQUESTS_SESSION.__attrs__:
                    if name not in {'adapters', 'auth', 'cookies'}:
                        setattr(session, name, copy.deepcopy(getattr(caller, name)))
            session.headers = requests.structures.CaseInsensitiveDict(_public_headers(session.headers))
            carry = jar is not None and len(jar) > 0 and urlsplit(url).scheme == 'https'
            if carry:
                session.cookies = requests.cookies.merge_cookies(session.cookies, jar)
            try:
                return _session_proxy_get(session, url, kwargs, address, shared, host, values, received, mark, marks,
                                          meter, carry, secrets)
            finally:
                if jar is not None:
                    requests.cookies.merge_cookies(jar, session.cookies)
    # Injectable non-Requests getters keep their interface (used by reader fixtures).
    opts = {**kwargs, 'proxies': {'http': address, 'https': address}, 'stream': True, 'allow_redirects': False}
    follow = kwargs.get('allow_redirects', True)
    history = []
    for _ in range(31):
        _charge(host)
        r = get(url, **opts)
        received.append(r.status_code)
        try:
            read = _read_proxy(r, shared, host, values, mark, meter, secrets)
        finally:
            r.close()
        r = _scrub_response(read, values)
        if not follow or not r.is_redirect:
            r.history = history
            return r
        history.append(r)
        next_url = urljoin(r.url or url, r.headers['Location'])
        validate_url(next_url)
        if shared.barrier(_host(next_url)):
            raise BotCheck(f'bot check at {_host(next_url)}')
        if _host(next_url) != _host(url):
            # Public sources only: do not forward explicit origin authorization across hosts.
            opts.pop('auth', None)
            opts['headers'] = {k: v for k, v in (opts.get('headers') or {}).items()
                               if k.lower() not in {'authorization', 'cookie'}}
        opts.pop('params', None)
        url = next_url
    raise ProxyFetchError(f'redirects at {host}')


def _is_get(getter):
    """Only a GET is replayed through a proxy (review 2026-11-30): requests.get, a Session's own get, or a getter
    marked http_method = 'GET'. Any other getter gets the direct answer."""
    if getter is _REQUESTS_GET or getter is requests.get:
        return True
    if isinstance(getattr(getter, '__self__', None), _REQUESTS_SESSION):
        return getattr(getter, '__name__', None) == 'get'
    return getattr(getter, 'http_method', None) == 'GET'


def _plain_refusal(r):
    """A complete HTTP 403 that the recognizers (already applied) did not call a bot check: the one HTTP answer a
    proxy tier may retry (decision 66, runner probe 46329861323: a plain 403 of 118 bytes from www.tn.gov)."""
    return (r.status_code == 403 and not getattr(r, '_body_incomplete', False)
            and not _doubtful(r.content or b''))


def _barrier_note(error):
    """Only the fixed barrier wording can be carried to a later feed write."""
    match = re.search(r'bot check at ([a-zA-Z0-9.-]+)', str(error))
    return f'bot check at {match.group(1)}' if match else 'bot check at [host]'


def _note_barrier(source_id, note):
    barriers = dict(_barriers.get() or {})
    barriers[source_id] = {*barriers.get(source_id, ()), note}
    _barriers.set(barriers)


def _safe_host(host):
    return host if _valid_host(host) else '[host]'


class _Trace:
    """What the fallback did for one host, as one public log line (the data repository's Actions log is public): the
    host, the tier names, status codes and error kinds only; never a proxy address, port or credential, the URL's path
    or query, a header or a body. The line goes to standard output with the readers' own, so scripts/log_redact.py
    filters it as it does theirs.

    fallback: www.tn.gov plain 403; proxy-datacenter HTTP 403; proxy-isp no connection (timeout) x2, then HTTP 200 (read)
    fallback: www.tn.gov plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP 403; proxy-residential HTTP 304 (not
        modified) (read); residential 0.01 MB, 0.61 MB of 20 MB today

    The residential tier adds its outcomes "cap reached (day)" or "(run)", "interval" (not read this run, the previous
    records kept), "HTTP 304 (not modified)" and "no plan", and the bytes it counted; a later request of a residential
    session starts "session". Every engagement of the residential tier prints its line, not only a host's first.
    """
    def __init__(self, host, start):
        self.host, self.start = _safe_host(host), start
        self.tiers = []      # [(tier, [outcome, ...])] in the order tried
        self.end = None      # 'read', or how it ended without one
        self.silent = False  # this request's verdict came from another engagement, which prints the host's line
        self.unreachable = False  # this engagement found that no proxy of any tier connects to the host
        self.residential = None   # (bytes counted, the tier's status after) when the residential tier was engaged
        self.always = False       # a later request of a proxy session: its line is printed as well

    def tried(self, tier, outcome):
        if not self.tiers or self.tiers[-1][0] != tier:
            self.tiers.append((tier, []))
        self.tiers[-1][1].append(outcome)

    def finish(self, end):
        if self.end is None:
            self.end = end

    def line(self):
        parts = [f'fallback: {self.host} {self.start}']
        for tier, outcomes in self.tiers:
            runs = []
            for outcome in outcomes:
                if runs and runs[-1][0] == outcome:
                    runs[-1][1] += 1
                else:
                    runs.append([outcome, 1])
            parts.append(f'{tier} ' + ', then '.join(o + (f' x{n}' if n > 1 else '') for o, n in runs))
        if self.end == 'read' and self.tiers:
            parts[-1] += ' (read)'
        else:
            parts.append(self.end if self.end and self.end != 'read' else 'ended unread')
        if self.unreachable:
            parts.append(UNREACHABLE)
        if self.residential is not None:
            used, status = self.residential
            if isinstance(status, dict):
                parts.append(f'residential {used / 1e6:.2f} MB, {status["day"] / 1e6:.2f} MB of '
                             f'{status["day_cap"] / 1e6:g} MB today'
                             + (" (the ledger's count: Webshare's statistics unavailable)"
                                if status.get('counted_by') == 'ledger' else ''))
            else:
                parts.append(f'residential {used / 1e6:.2f} MB')
        return '; '.join(parts)


def _host_lock(host):
    """The lock threads of this process hold around a host's connection-failure fallback (at most MAX_HOSTS hosts;
    beyond, none)."""
    with _host_locks_guard:
        lock = _host_locks.get(host)
        if lock is None:
            if len(_host_locks) >= MAX_HOSTS:
                return contextlib.nullcontext()
            lock = _host_locks[host] = threading.RLock()
        return lock


def _report(shared, trace):
    """Print the host's line once per run (shared through the broker; this process's own memory if it is lost, and
    a host this process printed is never printed again, even when a recovered broker has not seen it: review
    2026-12-06, P3). A host that is not a valid name of at most 253 characters is not announced. When an engagement
    after the host's line finds that no proxy connects to the host, one short line says so (once: the broker's
    no_connection answers True once per host)."""
    if trace is None or trace.silent or not _valid_host(trace.host):
        return
    try:
        first = shared.announce(trace.host)
    except ProxyFetchError:
        first = None
    with _announce_lock:     # check and reserve in one step: two threads never both print a host
        if first is None:
            first = len(_announced_here) < MAX_HOSTS
        first = first is True and trace.host not in _announced_here
        if first and len(_announced_here) < MAX_HOSTS:
            _announced_here.add(trace.host)
    if first or trace.residential is not None or trace.always:
        print(trace.line(), flush=True)
    elif trace.unreachable:
        print(f'fallback: {trace.host} {UNREACHABLE}', flush=True)


def _tunnel_status(error):
    """The status a proxy answered the tunnel request with (Requests' "Tunnel connection failed: 502 ..."), or None."""
    for e in _error_chain(error):
        match = re.search(r'Tunnel connection failed:\s*(\d{3})\b', str(e), re.I)
        if match:
            return int(match.group(1))
    return None


def _connection_failure(error, received):
    """A failure before any answer from the source: no connection to the proxy or through it (a connect timeout, a
    refusal, a TLS handshake), or a tunnel the proxy could not open (5xx). Another proxy of the tier may get through.
    A tunnel the proxy refused (403, 407) is the proxy's own answer and is not retried."""
    if received:
        return False
    status = _tunnel_status(error)
    return 500 <= status <= 599 if status is not None else _retry_error(error)


def _error_outcome(error, received):
    """The fixed words for a proxied try that raised: a status, an error kind, never the exception's text."""
    status = _tunnel_status(error)
    if status is not None and not received:
        return f'tunnel HTTP {status}'
    if _connection_failure(error, received):
        return f'no connection ({_kind(error)})'
    kind = 'read timeout' if any(isinstance(e, (requests.ReadTimeout, ReadTimeoutError))
                                 for e in _error_chain(error)) else _kind(error)
    return f'HTTP {received[-1]}, then {kind}' if received else kind


def _stop_outcome(error):
    """A ProxyFetchError's fixed meaning (this module's own wording only)."""
    text = str(error)
    if isinstance(error, RequestBudgetSpent):
        return 'request budget spent'
    if 'byte cap' in text:
        return 'byte cap'
    if 'redirect' in text or 'invalid public source URL' in text:
        return 'redirect refused'
    if 'incomplete' in text:
        return 'incomplete answer'
    if 'unavailable' in text:
        return 'proxy service unavailable'
    if 'proxy values in the answer' in text:
        return 'answer refused (proxy values)'
    match = re.match(r'HTTP (\d{3}) ', text)
    return f'HTTP {match.group(1)}' if match else 'stopped'


def _answer(got):
    code = got.status_code
    if getattr(got, '_body_incomplete', False):
        return f'HTTP {code} (incomplete)'
    if code == 403 and _doubtful(got.content or b''):
        return f'HTTP {code} (looks like a challenge)'
    return f'HTTP {code}'


def _remember_withheld(source_id, host):
    hosts = dict(_withheld.get() or {})
    hosts[source_id] = {*hosts.get(source_id, ()), host}
    _withheld.set(hosts)


def _session_note(getter, url, kwargs, host, source_id):
    """A request that needs a proxy and depends on a session cookie, which a proxy never carries (the caller's cookies
    stay with the caller, and a cookie a source sets through a proxy stays with that attempt): the caller's request
    carries a cookie for the host, or a proxied read in this feed opened a session at the host (a redirect that set a
    cookie, as an Oracle APEX report's first page does) that the caller's session never received. The note says so,
    so a feed whose next step fails names the cause rather than a bare 403 (TDEC's events report, 2026-12-06)."""
    withheld = _withheld.get() or {}
    needs = host in withheld.get(source_id, ()) or host in withheld.get(None, ())
    if not needs:
        prepared = _prepared(getter, url, kwargs)
        needs = prepared is not None and any(str(k).lower() == 'cookie' for k in prepared.headers)
    if needs:
        _note_barrier(source_id, f'session cookie at {_safe_host(host)} is never sent through a proxy')


# ------------------------------------------------------------------ the residential tier

def _pin_of(source_id, host):
    pins = _pins.get() or {}
    for scope in (source_id, None):
        pin = (pins.get(scope) or {}).get(host)
        if pin:
            return pin
    return None


def _set_pin(source_id, host, pin):
    pins = dict(_pins.get() or {})
    pins[source_id] = {**(pins.get(source_id) or {}), host: pin}
    _pins.set(pins)


def _drop_pin(source_id, host):
    pins = dict(_pins.get() or {})
    for scope in (source_id, None):
        if host in (pins.get(scope) or {}):
            pins[scope] = {k: v for k, v in pins[scope].items() if k != host}
    _pins.set(pins)


def _status_after(shared):
    try:
        return shared.residential_status()
    except ProxyFetchError:
        return None


def _session_number():
    return secrets.randbelow(900_000_000) + 100_000_000   # Webshare's sticky session id: numeric


def _plan_read(getter, url, kwargs, source_id, entry, host, trace):
    """(key, memory, kept body, request kwargs) for a residential read of a file, keyed by its source and stable
    address: with the host's validators sent back when a copy is kept; raises Deferred (the trace saying "interval")
    when the host gave none and the file was read within the host's interval."""
    prepared = _prepared(getter, url, kwargs)
    own = prepared is not None and any(str(k).lower() in {'if-none-match', 'if-modified-since'}
                                       for k in prepared.headers)
    key = _file_key(prepared.url, source_id) if prepared is not None and not own else None
    memory, kept = _kept_copy(key) if key else (None, None)
    send = dict(kwargs)
    if kept is not None:
        headers = dict(send.get('headers') or {})
        if memory.get('etag'):
            headers['If-None-Match'] = _if_none_match(memory['etag'])
        if memory.get('last_modified'):
            headers['If-Modified-Since'] = memory['last_modified']
        send['headers'] = headers
    elif memory is not None and not (memory.get('etag') or memory.get('last_modified')):
        hours = _interval_hours(entry)
        age = time.time() - float(memory.get('read_at_epoch') or 0)
        if 0 <= age < hours * 3600:
            trace.tried(RESIDENTIAL, 'interval')
            trace.finish('not read this run (previous records kept)')
            raise Deferred(f'not read this run at {host}: read through the residential proxy within '
                           f'{hours:g} hours') from None
    return key, memory, kept, send


def _redirect_then_no_connection(error, received):
    """A residential try whose answers were all redirects and whose next hop failed to connect (the TDEC report on
    2026-12-06: its 302, then a reset): nothing was read, so another session may begin the read again."""
    return bool(received) and all(300 <= code < 400 for code in received) and _retry_error(error)


def _residential(getter, url, kwargs, shared, host, source_id, refusal, trace, entry, session_caller):
    """The third tier, after the data-centre and ISP tiers each ended with a plain 403, no connection or no proxy, for
    an allow-listed host (module docstring). Returns {'got': the read}, {'answer': a status the caller keeps},
    {'note': a bot-check note} (a refusal in hand), {'refusal': its own plain 403} or {} (not read), with 'tried'
    when a request went out and 'spent' when the caller's request budget ended it. Raises Deferred within the host's
    interval, and BotCheck and ProxyFetchError as the other tiers do when no refusal is in hand.

    Each try is one sticky session (one exit address for the request and its redirects); a connection-phase failure,
    or one on a redirect's next hop before anything was read, tries another session, RES_TRIES in all. A file whose host gave validators is asked conditionally, and its 304 returns
    the copy kept from that read; a file whose host gave neither is not read again within the interval."""
    meter, result = _Meter(shared), {}
    try:
        try:
            status = shared.residential_status()
        except ProxyFetchError:
            trace.tried(RESIDENTIAL, 'proxy service unavailable')
            return result
        if status['stop']:
            trace.tried(RESIDENTIAL, f"cap reached ({status['stop']})")
            return result
        key, memory, kept, send = _plan_read(getter, url, kwargs, source_id, entry, host, trace)
        for attempt in range(RES_TRIES):
            if _budget_spent():
                trace.tried(RESIDENTIAL, 'request budget spent')
                result['spent'] = True
                return result
            number = _session_number()
            address = shared.residential(number)
            if not address:
                trace.tried(RESIDENTIAL, 'no plan')
                return result
            values = _credential_values(address, residential=True)
            time.sleep(2)
            received, marks, jar = [], {}, requests.cookies.RequestsCookieJar()
            result['tried'] = True
            try:
                got = _proxy_get(getter, url, send, address, shared, host, values, received, mark=refusal is None,
                                 marks=marks, meter=meter, jar=jar)
            except RequestBudgetSpent:
                trace.tried(RESIDENTIAL, 'request budget spent')
                result['spent'] = True
                return result
            except BotCheck as error:
                trace.tried(RESIDENTIAL, 'bot check')
                if refusal is None:
                    trace.finish('ended unread')
                    raise
                result['note'] = _barrier_note(error)
                _note_barrier(source_id, result['note'])
                return result
            except ProxyFetchError as error:
                trace.tried(RESIDENTIAL, f'cap reached ({meter.stop})' if meter.stop else _stop_outcome(error))
                if refusal is not None:
                    return result
                trace.finish('ended unread')
                raise
            except Exception as e:  # discard all provider/library words before any caller sees them
                trace.tried(RESIDENTIAL, _error_outcome(e, received))
                if _connection_failure(e, received) or _redirect_then_no_connection(e, received):
                    continue          # another session: another exit address
                if refusal is not None:
                    return result
                trace.finish('ended unread')
                raise ProxyFetchError(f"{f'HTTP {received[-1]}' if received else _kind(e)} at {host}") from None
            if got.status_code == 304 and kept is not None:
                trace.tried(RESIDENTIAL, 'HTTP 304 (not modified)')
                _touch_file(key, got)
                got = _from_copy(got, memory, kept)
            else:
                trace.tried(RESIDENTIAL, _answer(got))
                if _plain_refusal(got):
                    result['refusal'] = _status_response(got, host)
                    return result
                empty_202 = got.status_code == 202 and not (got.content or b'').strip()
                if got.status_code >= 400 or empty_202:
                    if refusal is not None:
                        return result
                    trace.finish('ended unread')
                    if empty_202:
                        raise ProxyFetchError(f'HTTP 202 at {host}') from None
                    result['answer'] = _status_response(got, host)
                    return result
                if key and got.status_code == 200 and not getattr(got, '_body_incomplete', False):
                    _remember_file(key, host, got)
            _remember_route(source_id, RESIDENTIAL)
            if (session_caller and entry.get('session') is True and len(jar) > 0
                    and urlsplit(url).scheme == 'https'):
                _set_pin(source_id, host, {'tier': RESIDENTIAL, 'session': number, 'jar': jar})   # the read goes on
            elif session_caller and marks.get('session'):
                _remember_withheld(source_id, host)
            trace.finish('read')
            result['got'] = got
            return result
        return result             # no session connected
    finally:
        trace.residential = (meter.used, _status_after(shared))


def _pinned_get(getter, url, kwargs, shared, host, source_id, pin):
    """A later GET of a read whose session a proxy tier opened (an allow-listed host with "session": true; the tier
    that read its first page, data centre, ISP or residential): straight to the same exit with the cookies the host
    set in it, no other route tried, since another address would not be the session's. A failure ends the session,
    and the read fails with a bounded error."""
    tier = pin['tier']
    residential = tier == RESIDENTIAL
    trace, received, ok = _Trace(host, 'session'), [], False
    trace.always = True
    meter = _Meter(shared) if residential else None
    try:
        send = _proxy_kwargs(getter, url, kwargs)
        if residential:
            status = shared.residential_status()
            stop = status['stop']
            address = shared.residential(pin['session']) if send is not None else None
        else:
            stop = None if shared.available() else 'budget'
            address = shared.proxy(tier, pin['attempt']) if send is not None else None
        if send is None or not address:
            trace.tried(tier, 'no plan' if send is not None else 'not sent')
            trace.finish('ended unread')
            raise ProxyFetchError(f'proxy service unavailable at {host}')
        if stop:
            trace.tried(tier, f'cap reached ({stop})')
            trace.finish('ended unread')
            raise ProxyFetchError(f'proxy byte cap at {host}')
        key = memory = kept = None
        if residential:   # a session's later file has its own memory too (its CSV), keyed without the session id
            key, memory, kept, send = _plan_read(getter, url, send, source_id, _allowed(host) or {}, host, trace)
        values = _credential_values(address, residential=residential)
        for attempt in range(TRIES):   # a failed connection tries the same exit again (its address is the session's)
            received = []
            try:
                got = _proxy_get(getter, url, send, address, shared, host, values, received, mark=True, meter=meter,
                                 jar=pin['jar'])
                break
            except BotCheck:
                trace.tried(tier, 'bot check')
                trace.finish('ended unread')
                raise
            except ProxyFetchError as error:
                trace.tried(tier, f'cap reached ({meter.stop})' if meter is not None and meter.stop else
                            _stop_outcome(error))
                trace.finish('ended unread')
                raise
            except Exception as e:  # discard all provider/library words before any caller sees them
                trace.tried(tier, _error_outcome(e, received))
                lost = _connection_failure(e, received) or _redirect_then_no_connection(e, received)
                if lost and attempt + 1 < TRIES:
                    time.sleep(2)
                    continue
                trace.finish('session lost, ended unread' if lost else 'ended unread')
                raise ProxyFetchError(f"{f'HTTP {received[-1]}' if received else _kind(e)} at {host}") from None
        fresh = not (got.status_code == 304 and kept is not None)
        if not fresh:
            trace.tried(tier, 'HTTP 304 (not modified)')
            _touch_file(key, got)
            got = _from_copy(got, memory, kept)
        else:
            trace.tried(tier, _answer(got))
        empty_202 = got.status_code == 202 and not (got.content or b'').strip()
        if got.status_code >= 400 or empty_202:
            trace.finish('ended unread')
            if empty_202:
                raise ProxyFetchError(f'HTTP 202 at {host}') from None
            return _status_response(got, host)
        if key and fresh and got.status_code == 200 and not getattr(got, '_body_incomplete', False):
            _remember_file(key, host, got)
        _remember_route(source_id, tier)
        trace.finish('read')
        ok = True
        return got
    finally:
        if not ok:
            _drop_pin(source_id, host)
        if residential:
            trace.residential = (meter.used, _status_after(shared))
        _report(shared, trace)


PEEK_BYTES = 131072      # the prefix of a streamed answer a direct-only host's bot check reads (_bot's own limit)


def _peek(r):
    """(the first PEEK_BYTES of an answer's body, whether that is the whole body). A body already read (a redirect
    hop, a test's answer) is taken as it is; a streamed one is read only that far. A body read to its end here becomes
    the answer's content, which Requests then serves to content, text and iter_content alike; otherwise the chunks read
    are put back in front of the rest for the first read, so the caller's iter_content (and content) gives every byte
    as sent, decoded when asked, with its own byte cap applying while the rest is received. Every later read is
    Requests' own: the content once it has been read, else Requests' StreamConsumedError."""
    body = getattr(r, '_content', False)
    if isinstance(body, (bytes, bytearray)):
        return bytes(body[:PEEK_BYTES]), len(body) <= PEEK_BYTES
    own = r.iter_content
    it = own(1 << 16)
    head, size, whole = [], 0, True
    for chunk in it:
        head.append(chunk)
        size += len(chunk)
        if size >= PEEK_BYTES:
            whole = False
            break
    if whole:
        r._content = b''.join(head)
        return r._content[:PEEK_BYTES], len(r._content) <= PEEK_BYTES

    first = [True]

    def replay(chunk_size=1, decode_unicode=False):
        if not first[0] or isinstance(getattr(r, '_content', False), (bytes, bytearray)):
            return own(chunk_size, decode_unicode)
        first[0] = False

        def chunks():
            yield from head
            yield from it
        return requests.utils.stream_decode_response_unicode(chunks(), r) if decode_unicode else chunks()
    r.iter_content = replay
    return b''.join(head)[:PEEK_BYTES], False


def _direct_only_get(getter, url, kwargs, source_id):
    """A host of DIRECT_ONLY_HOSTS: the direct read alone, never a proxy tier. Every answer (each redirect hop too) is
    checked for a bot check on its headers and the first PEEK_BYTES of its body (_peek: a streamed body is never read
    whole here, so the caller's byte cap applies while it is received), which raises BotCheck with the barrier note
    "bot check at <host>"; any other answer or error reaches the caller as the direct read gave it."""
    host = _host(url)
    r = _direct_get(getter, url, kwargs)
    for item in [*getattr(r, 'history', ()), r]:
        body, whole = _peek(item)
        if _bot(item, body, complete=whole):
            r.close()
            _note_barrier(source_id, f'bot check at {host}')
            raise BotCheck(f'bot check at {host}') from None
    return r


def _get(url, *, get=None, source_id=None, **kwargs):
    """Keep the caller's getter/session, headers, cookies, timeout and status handling.

    URL validation applies even without proxy configuration. Only proven connection-phase failures and a plain 403
    permit fallback. Challenge recognition runs first and labels barriers; a bot check is never retried. When no tier
    reads the address, the caller gets the first refusal (the direct answer itself when it was one), else the error.
    """
    getter = get or requests.get
    validate_url(url)
    if _host(url) in DIRECT_ONLY_HOSTS:
        return _direct_only_get(getter, url, kwargs, source_id)
    if not (os.environ.get('WEBSHARE_API') or os.environ.get('WEBSHARE_SOCKET')):
        return _direct_get(getter, url, kwargs)
    shared, host = state(), _host(url)
    try:
        blocked = shared.barrier(host)
    except ProxyFetchError:
        # Losing the optional supervisor must not disable the original direct read.
        shared = ProxyState(limit=0, key='')
        shared.warned = True   # no budget was spent: do not log the cap for every refusal
        blocked = False
    if blocked:
        raise BotCheck(f'bot check at {host}')
    pin = _pin_of(source_id, host)
    if pin is not None and _is_get(getter) and urlsplit(url).scheme == 'https':
        if pin['tier'] == RESIDENTIAL and not _residential_ok.get():
            raise ProxyFetchError(f'residential tier not asked at {_safe_host(host)}')   # nothing sent
        return _pinned_get(getter, url, kwargs, shared, host, source_id, pin)
    direct_error, r = None, None
    try:
        r = _direct_get(getter, url, kwargs, shared, host)
    except ProxyFetchError:
        raise
    except (requests.RequestException, OSError) as e:
        if not _retry_error(e):
            raise
        direct_error = e
    is_get = _is_get(getter)
    if r is None:
        trace = _Trace(host, f'no connection ({_kind(direct_error)})')
        try:
            if not is_get:
                trace.finish('not retried (not a GET)')
                raise direct_error
            _session_note(getter, url, kwargs, host, source_id)
            send = _proxy_kwargs(getter, url, kwargs)
            if send is None:
                trace.finish('not retried (private header, cookie or parameter on http)')
                raise direct_error
            outcome = {}
            try:
                # One thread of this process at a time: the next waits, then _fallback rereads the run's memory of
                # proxies that failed to connect to the host before trying any.
                with _host_lock(host):
                    return _fallback(getter, url, send, shared, host, source_id, None, direct_error, outcome, trace)
            finally:
                if outcome.get('refused') is not None:
                    try:
                        shared.refused(host, outcome['refused'])
                    except ProxyFetchError:
                        pass
        finally:
            _report(shared, trace)
    for previous in getattr(r, 'history', ()):
        _challenge(previous, previous.content, shared, host)
    _challenge(r, r.content, shared, host)
    if r.status_code != 403:
        return r
    plain = _plain_refusal(r)
    trace = _Trace(host, 'plain 403' if plain else 'HTTP 403')
    try:
        if not plain:
            trace.finish('not retried (incomplete answer)' if getattr(r, '_body_incomplete', False) else
                         'not retried (looks like a challenge)')
            return r
        if not is_get:
            trace.finish('not retried (not a GET)')
            return r
        _session_note(getter, url, kwargs, host, source_id)
        send = _proxy_kwargs(getter, url, kwargs)
        if send is None:
            trace.finish('not retried (private header, cookie or parameter on http)')
            return r
        if _budget_spent():
            # the caller's request budget pays for no proxy request: today's answer, and no verdict on the host
            trace.finish('not retried (request budget spent)')
            return r
        # Decision 66: a plain 403 tries the tiers, and the caller never gets a worse answer than this one.
        try:
            verdict = shared.try_host(host)
        except ProxyFetchError:
            trace.finish('not retried (proxy service unavailable)')
            return r
        if not isinstance(verdict, dict) or not verdict.get('claim'):
            # no tier read this host in this run, or another worker still holds it: that engagement prints the line
            trace.silent = True
            note = verdict.get('refused') if isinstance(verdict, dict) else None
            if note:
                _note_barrier(source_id, note)
            return r
        outcome = {}
        try:
            return _fallback(getter, url, send, shared, host, source_id, r, None, outcome, trace)
        except Deferred:                  # the residential tier's interval: the reader keeps its records
            raise
        except ProxyFetchError as error:  # a lost broker, a spent budget, an unsafe redirect: today's answer
            trace.finish(f'{_stop_outcome(error)}, ended unread')
            return r
        finally:
            try:
                shared.release_host(host, verdict['claim'], outcome.get('refused'))
            except ProxyFetchError:
                pass
    finally:
        _report(shared, trace)


def _fallback(getter, url, kwargs, shared, host, source_id, refusal, direct_error, outcome, trace=None):
    """The proxy tiers in order, after no connection (refusal None) or a plain direct 403 (refusal: that answer).

    Within a tier, a connection-phase failure tries another proxy of the tier (TRIES in all); any answer from the
    source (a 403, a 202, another status) or a bot check ends the tier. Once a plain 403 is in hand (the direct answer
    or a tier's), a later tier's bot check becomes a barrier note that does not stop the host's direct reads, and the
    refusal is returned. Whenever the tiers end without a read once a plain 403 is in hand, whatever each tier
    answered, outcome['refused'] is set ('' or the note) for the run's memory. A proxied 202 with an empty body is not
    a read (AWS WAF's challenge answers so; one it labels is a bot check already); a 202 with a body is (review
    2026-12-06, P2-1). A proxy that failed to connect to the host is not tried for it again in the run, so a tier none
    of whose proxies connects is skipped, and a host no proxy connects to costs only its direct read (P2-2; shared
    through the broker). trace records each try for the host's line. Once the caller's request budget is spent, no
    further try is made and the caller gets the refusal or the error, with no verdict on the host (module docstring).
    """
    trace = trace if trace is not None else _Trace(host, '')
    if not shared.available():
        trace.finish('not retried (byte cap reached)')
        if direct_error is not None:
            raise direct_error
        return refusal
    last_kind = None
    values = set()
    tried = capped = skipped = spent = False
    unreachable = shared.unreachable(host)
    unreachable = ({tier: set(tries) for tier, tries in unreachable.items() if isinstance(tries, (list, set, tuple))}
                   if isinstance(unreachable, dict) else {})
    session_caller = isinstance(getattr(getter, '__self__', None), _REQUESTS_SESSION)
    session_host = (_allowed(host) or {}).get('session') is True

    def unread(note=''):
        if tried:
            outcome['refused'] = note
        trace.finish('byte cap reached, ended unread' if capped else 'ended unread')
        return refusal

    for tier in TIERS:
        for attempt in range(TRIES):
            if attempt in unreachable.get(tier, ()):
                skipped = True        # this proxy failed to connect to the host earlier in the run
                continue
            address = shared.proxy(tier) if attempt == 0 else shared.proxy(tier, attempt)
            if not address:
                break
            if not shared.available():
                capped = True
                break
            if _budget_spent():
                spent = True
                break
            time.sleep(2)
            values.update(_credential_values(address))
            received, marks = [], {}
            jar = requests.cookies.RequestsCookieJar() if session_host else None
            tried = True
            try:
                got = _proxy_get(getter, url, kwargs, address, shared, host, values, received,
                                 mark=refusal is None, marks=marks, jar=jar)
            except RequestBudgetSpent:        # a redirect hop the caller's budget could not pay for
                trace.tried(tier, 'request budget spent')
                spent = True
                break
            except BotCheck as error:
                trace.tried(tier, 'bot check')
                if refusal is None:
                    trace.finish('ended unread')
                    raise
                note = _barrier_note(error)
                _note_barrier(source_id, note)
                return unread(note)
            except ProxyFetchError as error:
                trace.tried(tier, _stop_outcome(error))
                if refusal is not None:
                    return unread()
                trace.finish('ended unread')
                raise
            except Exception as e:  # discard all provider/library words before any caller sees them
                last_kind = f'HTTP {received[-1]}' if received else _kind(e)
                trace.tried(tier, _error_outcome(e, received))
                if _connection_failure(e, received):
                    try:
                        if shared.no_connection(host, tier, attempt) is True:
                            trace.unreachable = True
                    except ProxyFetchError:
                        pass
                    continue          # another proxy of this tier, then the next tier
                if refusal is not None:
                    return unread()
                trace.finish('ended unread')
                raise ProxyFetchError(f'{last_kind} at {host}') from None
            trace.tried(tier, _answer(got))
            if _plain_refusal(got):
                if refusal is None:
                    refusal = _status_response(got, host)
                break                 # a tier's answer is not retried within the tier: on to the next tier
            empty_202 = got.status_code == 202 and not (got.content or b'').strip()
            if got.status_code >= 400 or empty_202:
                # Preserve status inspection (e.g. 404 ends paging) while bounding any raised error.
                if refusal is not None:
                    return unread()
                trace.finish('ended unread')
                if empty_202:
                    raise ProxyFetchError(f'HTTP 202 at {host}') from None
                return _status_response(got, host)
            _remember_route(source_id, tier)
            if session_caller and session_host and len(jar) > 0 and urlsplit(url).scheme == 'https':
                _set_pin(source_id, host, {'tier': tier, 'attempt': attempt, 'jar': jar})   # the read goes on here
            elif session_caller and marks.get('session'):
                _remember_withheld(source_id, host)
            trace.finish('read')
            return got
    # Every tier ended with a plain 403, no connection or no proxy: the residential tier, for an allow-listed host,
    # unless the caller keeps this read off it (get(residential=False))
    kept_off = not _residential_ok.get() and not capped and _allowed(host) is not None
    entry = None if capped or spent or not _residential_ok.get() else _allowed(host)
    if entry is not None and _budget_spent():
        entry, spent = None, True         # the caller's budget pays for no residential request: not engaged
    if entry is not None:
        res = _residential(getter, url, kwargs, shared, host, source_id, refusal, trace, entry, session_caller)
        if 'got' in res or 'answer' in res:
            return res.get('got', res.get('answer'))
        tried = tried or bool(res.get('tried'))
        spent = bool(res.get('spent'))
        if res.get('note') is not None:
            return unread(res['note'])
        if refusal is None and res.get('refusal') is not None:
            refusal = res['refusal']
    if spent:
        # the caller's request budget ended the tries: today's answer or error, and no verdict on the host for the
        # run (outcome left unset), since its tiers were not all tried
        trace.finish('request budget spent, ended unread')
        if refusal is not None:
            return refusal
        if last_kind:
            raise ProxyFetchError(f'{last_kind} at {host}') from None
        if direct_error is not None:
            raise direct_error
        return refusal
    if not tried and entry is None:
        trace.finish('not retried (byte cap reached)' if capped else
                     'not retried (no proxy connected to this host earlier in the run)' if skipped else
                     'not retried (no proxy tier available)')
    if refusal is not None:
        if kept_off:
            # the read was kept off the tier the host is allowed: no verdict on the host for the run (outcome left
            # unset), as when the request budget ends the tries, so the host's other readers keep every tier
            trace.finish('ended unread')
            return refusal
        return unread()
    trace.finish('byte cap reached, ended unread' if capped else 'ended unread')
    if last_kind:
        raise ProxyFetchError(f'{last_kind} at {host}') from None
    if direct_error is not None:
        raise direct_error
    return refusal


def get(url, *, get=None, source_id=None, request_budget=None, residential=True, **kwargs):
    """The shared transport, retaining barriers even when a legacy reader discards exception detail. request_budget:
    the caller's request budget (module docstring), charged for every request the transport sends beyond the
    caller's own. residential: False (or any false value) keeps this read off the residential tier (module
    docstring)."""
    token = _request_budget.set(request_budget)
    allowed = _residential_ok.set(bool(residential))       # a falsy value keeps the read off the tier
    try:
        return _get(url, get=get, source_id=source_id, **kwargs)
    except BotCheck as error:
        _note_barrier(source_id, _barrier_note(error))
        raise
    finally:
        _residential_ok.reset(allowed)
        _request_budget.reset(token)
