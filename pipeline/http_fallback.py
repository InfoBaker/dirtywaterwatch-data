"""Public-source GET fallback. Credentials live only in memory, never in errors or feed metadata.

The ingestion supervisor shares ProxyState across reader processes; standalone reads use one local state.
Only default/premium (data centre) and isp plans are eligible. Residential and unknown plans fail closed.
A read is retried through those tiers, in order, after a proven connection-phase failure (decision 65) or a complete
plain HTTP 403 answer that no recognizer calls a bot check (decision 66); a bot check is never retried. After a plain
403, a proxy's bot check is a barrier note that leaves the host's direct reads alone, and a host whose 403 no tier
read is not tried through the proxies again in the run (one worker at a time tries a host). Only a GET is retried, and
a proxied request never carries the caller's credentials (auth, Authorization, Proxy-Authorization, cookies).
"""
from __future__ import annotations

import codecs
import copy
import io
import os
import re
import secrets
import socket
import ssl
import threading
import time
from contextvars import ContextVar
from html.parser import HTMLParser
from urllib.parse import parse_qsl, quote, quote_plus, unquote, unquote_plus, urljoin, urlsplit

import requests
# Readers may replace the public factory before common.http_get lazily imports this module.
from requests.sessions import Session as _REQUESTS_SESSION
from urllib3.connection import HTTPSConnection
from urllib3.exceptions import ConnectTimeoutError, ReadTimeoutError
from urllib3.util.ssl_match_hostname import CertificateError

API = 'https://proxy.webshare.io/api/v2/'
TIERS = ('proxy-datacenter', 'proxy-isp')
DEFAULT_LIMIT = 300_000_000
CHUNK = 64 * 1024
_REQUESTS_GET = requests.get
_route = ContextVar('fetch_route', default=None)
_barriers = ContextVar('fetch_barriers', default=None)
_state = None


class ProxyFetchError(requests.RequestException):
    """Only a fixed kind and the original source host may leave this module."""


class BotCheck(ProxyFetchError):
    pass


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
    return sorted(messages)


def _remember_route(source_id, tier):
    routes = dict(_route.get() or {})
    if routes.get(source_id) != 'proxy-isp':
        routes[source_id] = tier
    _route.set(routes)


def _kind(error):
    from common import error_category
    tunnel = re.search(r'Tunnel connection failed:\s*(\d{3})\b', str(error), re.I)
    return f'HTTP {tunnel.group(1)}' if tunnel else error_category(error)


def _host(url):
    from common import url_host
    return url_host(url) or '[host]'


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


def _retry_error(error):
    """Require evidence of connection establishment; missing a Response proves nothing.

    Requests/urllib3 identify TCP setup failures by type. TLS errors can also arise after sending,
    so only a traceback through HTTPS connection establishment proves a retryable handshake failure.
    Opaque/custom getter errors fail closed. Certificate verification and read timeouts are terminal.
    """
    errors = list(_error_chain(error))
    if (_kind(error) not in {'timeout', 'reset', 'refused', 'dns', 'unreachable', 'tls'}
            or any(getattr(e, 'response', None) is not None for e in errors)):
        return False
    for e in errors:
        if isinstance(e, (ssl.SSLCertVerificationError, ssl.CertificateError, CertificateError,
                          requests.ReadTimeout, ReadTimeoutError)):
            return False
        if isinstance(e, socket.gaierror) and e.errno in {socket.EAI_NONAME, getattr(socket, 'EAI_NODATA', None)}:
            return False
        if re.search(r'CERTIFICATE_VERIFY_FAILED|certificate verify failed|NXDOMAIN|'
                     r'name or service not known|nodename nor servname|no such host', str(e), re.I):
            return False
    for e in errors:
        if isinstance(e, (requests.ConnectTimeout, ConnectTimeoutError, socket.gaierror)):
            return True
        tb = e.__traceback__
        while tb is not None:
            if tb.tb_frame.f_code is HTTPSConnection.connect.__code__:
                return True
            tb = tb.tb_next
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
        self.proxies = {}
        self.blocked = set()
        self.refusals = {}
        self.warned = False
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.trying = {}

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

    def _pages(self, path, params=None):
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
                    for name in ('proxy_address', 'port', 'username', 'password'):
                        mask_secret(proxy.get(name))
            yield from doc['results']
            url = urljoin(url, doc['next']) if doc.get('next') else None
            params = None

    def proxy(self, tier):
        with self.lock:
            if not self.loaded:
                self.loaded = True  # API failures too: do not retry discovery for every feed.
                try:
                    plans = list(self._pages('subscription/plan/'))
                    for plan in plans:
                        if plan.get('status') != 'active':
                            continue
                        subtype = plan.get('proxy_subtype')
                        route = ('proxy-datacenter' if subtype in {'default', 'premium'} else
                                 'proxy-isp' if subtype == 'isp' else None)
                        if route is None or route in self.proxies:
                            continue
                        # One selected proxy per tier, never cycle through addresses after a refusal.
                        for p in self._pages('proxy/list/', {'mode': 'direct', 'plan_id': plan['id']}):
                            if p.get('valid') is not True:
                                continue
                            host = str(p['proxy_address'])
                            port = int(p['port'])
                            if not re.fullmatch(r'[a-zA-Z0-9.-]+', host) or not 1 <= port <= 65535:
                                continue
                            user, password = quote(str(p['username']), safe=''), quote(str(p['password']), safe='')
                            mask_secret(user)
                            mask_secret(password)
                            address = f'http://{user}:{password}@{host}:{port}'
                            mask_secret(address)
                            self.proxies[route] = address
                            break
                except Exception:  # no discovery error, address, credential or response body escapes
                    print('proxy discovery unavailable; available routes only', flush=True)
            return self.proxies.get(tier)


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


def _credential_values(address):
    """The exact proxy values in this attempt, including their wire and URL-encoded forms."""
    parts = urlsplit(address)
    user, password = unquote(parts.username or ''), unquote(parts.password or '')
    host, port = parts.hostname or '', str(parts.port or '')
    raw_url = f'{parts.scheme}://{user}:{password}@{host}:{port}'
    raw = {address, raw_url, host, port, user, password, parts.username, parts.password} - {'', None}
    values = set(raw)
    for value in raw:
        values.update((quote(value, safe=''), quote(value), quote_plus(value)))
    values.update(re.sub(r'%[0-9A-Fa-f]{2}', lambda m: m[0].lower(), value) for value in list(values))
    return values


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
    """Return a detached response: raw streams, requests and cookies must not retain the original values."""
    scrub = _scrubber(values)
    safe = requests.Response()
    safe.status_code, safe.url, safe.reason = r.status_code, scrub(r.url), scrub(r.reason)
    safe._body_incomplete = getattr(r, '_body_incomplete', False)
    safe.encoding, safe.elapsed = r.encoding, r.elapsed
    safe.headers.update({scrub(k): scrub(v) for k, v in r.headers.items()})
    body = r.content
    encoding = r.encoding
    if encoding is None:
        if body.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
            encoding = 'utf-32'
        elif body.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            encoding = 'utf-16'
    if encoding:
        try:
            body = scrub(body.decode(encoding)).encode(encoding)
        except (LookupError, UnicodeError):
            pass
    # Bytes are authoritative for binary downloads. Include the response's text encoding for text readers.
    replacements = {}
    for encoding in {'utf-8', 'utf-16-le', 'utf-16-be', 'utf-32-le', 'utf-32-be', r.encoding or 'utf-8'}:
        try:
            for value in values:
                replacements[value.encode(encoding)] = '[proxy]'.encode(encoding)
        except (LookupError, UnicodeError):
            continue
    pattern = re.compile(b'|'.join(re.escape(v) for v in sorted(replacements, key=len, reverse=True)))
    safe._content = pattern.sub(lambda m: replacements[m.group()], body)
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


def _read_proxy(r, shared, host, values, mark=True):
    """Bound decoded body bytes before buffering, including refusals and redirect bodies.

    Reservations precede reads. Failed reads keep their reservation (conservative). A stream with no stated
    length that exactly fills the budget fails closed; no extra read is made just to find its EOF.
    """
    _validate_response_urls(r)
    _validate_proxy_redirect(r, values)
    # Challenge metadata must not be allowed to echo a diagnostic proxy host.
    r.url = _scrubber(values)(r.url)
    _challenge(r, b'', shared, host, mark=mark)
    chunks, size = [], 0
    length = r.headers.get('Content-Length')
    length = int(length) if length and length.isdigit() and not r.headers.get('Content-Encoding') else None
    while length is None or size < length:
        amount = shared.claim(min(CHUNK, length - size) if length is not None else CHUNK)
        if not amount:
            raise ProxyFetchError(f'proxy byte cap at {host}')
        try:
            chunk = r.raw.read(amount, decode_content=True)
        except Exception:
            return _incomplete_response(r, host)
        shared.refund(amount - len(chunk))
        if not chunk:
            break
        chunks.append(chunk)
        size += len(chunk)
        if size <= 131072 + CHUNK:
            _challenge(r, b''.join(chunks), shared, host, complete=False, mark=mark)
    r._content = b''.join(chunks)
    r._content_consumed = True
    _challenge(r, r._content, shared, host, mark=mark)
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


def _proxy_kwargs(getter, url, kwargs):
    """What a proxied request may carry, or None when the request must not go through a proxy at all.

    Every scheme: only the public headers; no auth, cookies, data, json or files. Plain http (the proxy reads it all):
    a request that would carry any other header (a session's cookies and auth included) or a query parameter named
    like a credential gets no proxy attempt. https keeps its query (the tunnel hides it from the proxy).
    """
    fields = {k: kwargs[k] for k in ('headers', 'params', 'auth', 'cookies') if kwargs.get(k) is not None}
    caller = getattr(getter, '__self__', None)
    try:
        if isinstance(caller, _REQUESTS_SESSION):
            prepared = caller.prepare_request(requests.Request('GET', url, **fields))
        elif getter is _REQUESTS_GET or getter is requests.get:
            with _REQUESTS_SESSION() as session:
                prepared = session.prepare_request(requests.Request('GET', url, **fields))
        else:
            prepared = requests.Request('GET', url, **fields).prepare()
    except Exception:   # a request Requests cannot prepare is not replayed through a proxy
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


def _session_proxy_get(session, url, kwargs, address, shared, host, values, received, mark=True):
    """Read at the adapter boundary: Session.send consumes redirect bodies even with stream=True.

    Prepare requests and resolve redirects using Requests itself (cookie jars, auth stripping, params and
    redirect method rules). Only the body read moves earlier, so even a redirect cannot evade the budget.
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
        keep = _PUBLIC_HEADERS | ({'cookie'} if history else set())
        for name in [k for k in request.headers if k.lower() not in keep]:
            del request.headers[name]
        r = session.get_adapter(request.url).send(request, **settings)
        received.append(r.status_code)
        try:
            read = _read_proxy(r, shared, host, values, mark)
            requests.cookies.extract_cookies_to_jar(session.cookies, request, r.raw)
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


def _proxy_get(get, url, kwargs, address, shared, host, values, received, mark=True):
    """One proxied GET carrying only the public headers (_proxy_kwargs decides whether it may go at all); a source
    that needs more refuses the proxy and the caller gets its direct answer."""
    kwargs = {k: v for k, v in kwargs.items() if k not in {'auth', 'cookies', 'data', 'json', 'files'}}
    if kwargs.get('headers') is not None:
        kwargs['headers'] = _public_headers(kwargs['headers'])
    caller = getattr(get, '__self__', None)
    if isinstance(caller, _REQUESTS_SESSION) or get is _REQUESTS_GET:
        with _REQUESTS_SESSION() as session:
            if isinstance(caller, _REQUESTS_SESSION):
                # Copy outbound configuration only. Pools and all response/redirect state belong to this attempt.
                for name in _REQUESTS_SESSION.__attrs__:
                    if name not in {'adapters', 'auth', 'cookies'}:
                        setattr(session, name, copy.deepcopy(getattr(caller, name)))
            session.headers = requests.structures.CaseInsensitiveDict(_public_headers(session.headers))
            return _session_proxy_get(session, url, kwargs, address, shared, host, values, received, mark)
    # Injectable non-Requests getters keep their interface (used by reader fixtures).
    opts = {**kwargs, 'proxies': {'http': address, 'https': address}, 'stream': True, 'allow_redirects': False}
    follow = kwargs.get('allow_redirects', True)
    history = []
    for _ in range(31):
        r = get(url, **opts)
        received.append(r.status_code)
        try:
            read = _read_proxy(r, shared, host, values, mark)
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


def _get(url, *, get=None, source_id=None, **kwargs):
    """Keep the caller's getter/session, headers, cookies, timeout and status handling.

    URL validation applies even without proxy configuration. Only proven connection-phase failures and a plain 403
    permit fallback. Challenge recognition runs first and labels barriers; a bot check is never retried. When no tier
    reads the address, the caller gets the first refusal (the direct answer itself when it was one), else the error.
    """
    getter = get or requests.get
    validate_url(url)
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
        send = _proxy_kwargs(getter, url, kwargs) if is_get else None
        if send is None:
            raise direct_error
        outcome = {}
        try:
            return _fallback(getter, url, send, shared, host, source_id, None, direct_error, outcome)
        finally:
            if outcome.get('refused') is not None:
                try:
                    shared.refused(host, outcome['refused'])
                except ProxyFetchError:
                    pass
    for previous in getattr(r, 'history', ()):
        _challenge(previous, previous.content, shared, host)
    _challenge(r, r.content, shared, host)
    if not is_get or not _plain_refusal(r):
        return r
    send = _proxy_kwargs(getter, url, kwargs)
    if send is None:
        return r
    # Decision 66: a plain 403 tries the tiers, and the caller never gets a worse answer than this one.
    try:
        verdict = shared.try_host(host)
    except ProxyFetchError:
        return r
    if not isinstance(verdict, dict) or not verdict.get('claim'):
        # no tier read this host in this run, or another worker still holds it
        note = verdict.get('refused') if isinstance(verdict, dict) else None
        if note:
            _note_barrier(source_id, note)
        return r
    outcome = {}
    try:
        return _fallback(getter, url, send, shared, host, source_id, r, None, outcome)
    except ProxyFetchError:           # a lost broker, a spent budget, an unsafe redirect: today's answer
        return r
    finally:
        try:
            shared.release_host(host, verdict['claim'], outcome.get('refused'))
        except ProxyFetchError:
            pass


def _fallback(getter, url, kwargs, shared, host, source_id, refusal, direct_error, outcome):
    """The proxy tiers in order, after no connection (refusal None) or a plain direct 403 (refusal: that answer).

    Once a plain 403 is in hand (the direct answer or a tier's), a later tier's bot check becomes a barrier note that
    does not stop the host's direct reads, and the refusal is returned. Whenever the tiers end without a read once a
    plain 403 is in hand, whatever each tier answered, outcome['refused'] is set ('' or the note) for the run's memory.
    """
    if not shared.available():
        if direct_error is not None:
            raise direct_error
        return refusal
    last_kind = None
    values = set()
    tried = False

    def unread(note=''):
        if tried:
            outcome['refused'] = note
        return refusal

    for tier in TIERS:
        address = shared.proxy(tier)
        if not address or not shared.available():
            continue
        time.sleep(2)
        values.update(_credential_values(address))
        received = []
        tried = True
        try:
            got = _proxy_get(getter, url, kwargs, address, shared, host, values, received, mark=refusal is None)
        except BotCheck as error:
            if refusal is None:
                raise
            note = _barrier_note(error)
            _note_barrier(source_id, note)
            return unread(note)
        except ProxyFetchError:
            if refusal is not None:
                return unread()
            raise
        except Exception as e:  # discard all provider/library words before any caller sees them
            last_kind = f'HTTP {received[-1]}' if received else _kind(e)
            retry = not received and _retry_error(e)
            if not retry:
                if refusal is not None:
                    return unread()
                raise ProxyFetchError(f'{last_kind} at {host}') from None
            continue
        if _plain_refusal(got):
            if refusal is None:
                refusal = _status_response(got, host)
            continue
        if got.status_code >= 400:
            # Preserve status inspection (e.g. 404 ends paging) while bounding any raised error.
            return unread() if refusal is not None else _status_response(got, host)
        _remember_route(source_id, tier)
        return got
    if refusal is not None:
        return unread()
    if last_kind:
        raise ProxyFetchError(f'{last_kind} at {host}') from None
    if direct_error is not None:
        raise direct_error
    return refusal


def get(url, *, get=None, source_id=None, **kwargs):
    """The shared transport, retaining barriers even when a legacy reader discards exception detail."""
    try:
        return _get(url, get=get, source_id=source_id, **kwargs)
    except BotCheck as error:
        _note_barrier(source_id, _barrier_note(error))
        raise
