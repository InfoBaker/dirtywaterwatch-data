"""Public-source GET fallback. Credentials live only in memory, never in errors or feed metadata.

The ingestion supervisor shares ProxyState across reader processes; standalone reads use one local state.
Only default/premium (data centre) and isp plans are eligible. Residential and unknown plans fail closed.
A read is retried through those tiers, in order, after a proven connection-phase failure (decision 65) or a complete
plain HTTP 403 answer that no recognizer calls a bot check (decision 66); a bot check is never retried. After a plain
403, a proxy's bot check is a barrier note that leaves the host's direct reads alone, and a host whose 403 no tier
read is not tried through the proxies again in the run.
"""
from __future__ import annotations

import codecs
import copy
import io
import os
import re
import socket
import ssl
import threading
import time
from contextvars import ContextVar
from html.parser import HTMLParser
from urllib.parse import quote, quote_plus, unquote, unquote_plus, urljoin, urlsplit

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
    rb'<title[^>]*>[^<]*(?:just a moment|one moment, please|captcha|human verification|attention required|'
    rb'security check)|please wait while your request is being verified|'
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
# The interstitial of older Cloudflare and of DDoS-Guard ("Checking your browser before accessing <site>"): a gate only
# as the page's title or as most of a short complete page, never because a help page quotes the words.
_BROWSER_CHECK = re.compile(r'checking your browser before accessing', re.I)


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

    def is_browser_check(self, complete=True):
        if _BROWSER_CHECK.search(' '.join(' '.join(self.title).split())):
            return True
        words = ' '.join(self.outside).split()
        return complete and len(words) <= 40 and bool(_BROWSER_CHECK.search(' '.join(words)))


def _bot(response, body=b'', *, complete=True):
    headers = response.headers
    complete = complete and len(body) <= 131072
    gate = bool(_INCAPSULA_GATE.search(body))   # the whole body: an interstitial may carry a large inline payload
    body = body[:131072]
    if (headers.get('cf-mitigated', '').lower() == 'challenge'
            or headers.get('x-amzn-waf-action', '').lower() in {'challenge', 'captcha'}
            or gate or bool(_BOT.search(body))):
        return True
    # Explicit gate titles plus widgets remain recognizable in a prefix; dominance needs a complete page.
    browser_check = re.search(rb'checking\s+your\s+browser\s+before\s+accessing', body, re.I)
    if not browser_check and not re.search(rb'captcha|turnstile|challenge-form', body, re.I):
        return False
    page = _ChallengePage()
    page.feed(body.decode('utf-8', errors='replace'))
    return page.is_gate(complete) or bool(browser_check and page.is_browser_check(complete))


class ProxyState:
    """In-memory discovery, host barriers, and atomic body-byte reservations for one ingestion run."""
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

    def barrier(self, host, mark=False):
        with self.lock:
            if mark:
                self.blocked.add(host)
            return host in self.blocked

    def refused(self, host, note=None):
        """Hosts whose plain 403 no eligible tier read this run: None (not known), '' or the bot-check note a tier met.
        Later 403s from the host return at once; its direct reads go on."""
        with self.lock:
            if note is not None:
                self.refusals[host] = self.refusals.get(host) or note
            return self.refusals.get(host)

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
    caller = getattr(get, '__self__', None)
    if isinstance(caller, _REQUESTS_SESSION) or get is _REQUESTS_GET:
        with _REQUESTS_SESSION() as session:
            if isinstance(caller, _REQUESTS_SESSION):
                # Copy outbound configuration only. Pools and all response/redirect state belong to this attempt.
                for name in _REQUESTS_SESSION.__attrs__:
                    if name != 'adapters':
                        setattr(session, name, copy.deepcopy(getattr(caller, name)))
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


def _plain_refusal(r):
    """A complete HTTP 403 that the recognizers (already applied) did not call a bot check: the one HTTP answer a
    proxy tier may retry (decision 66, runner probe 46329861323: a plain 403 of 118 bytes from www.tn.gov)."""
    return r.status_code == 403 and not getattr(r, '_body_incomplete', False)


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
    if r is None:
        return _fallback(getter, url, kwargs, shared, host, source_id, None, direct_error)
    for previous in getattr(r, 'history', ()):
        _challenge(previous, previous.content, shared, host)
    _challenge(r, r.content, shared, host)
    if not _plain_refusal(r):
        return r
    # Decision 66: a plain 403 tries the tiers, and the caller never gets a worse answer than this one.
    try:
        note = shared.refused(host)
        if note is not None:          # every tier already refused this host in this run
            if note:
                _note_barrier(source_id, note)
            return r
        return _fallback(getter, url, kwargs, shared, host, source_id, r, None)
    except ProxyFetchError:           # a lost broker, a spent budget, an unsafe redirect: today's answer
        return r


def _fallback(getter, url, kwargs, shared, host, source_id, refusal, direct_error):
    """The proxy tiers in order, after no connection (refusal None) or a plain direct 403 (refusal: that answer).

    Once a plain 403 is in hand (the direct answer or a tier's), a later tier's bot check becomes a barrier note that
    does not stop the host's direct reads, and the refusal is returned. After a direct 403 that no tier read (each
    answered 403, a bot check or no connection), the host is remembered for the run.
    """
    direct_refusal = refusal is not None
    if not shared.available():
        if direct_error is not None:
            raise direct_error
        return refusal
    last_kind = None
    values = set()
    tried, unread = False, True
    for tier in TIERS:
        address = shared.proxy(tier)
        if not address:
            continue
        if not shared.available():
            unread = False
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
            if direct_refusal and unread:
                shared.refused(host, note)
            return refusal
        except ProxyFetchError:
            if refusal is not None:
                return refusal
            raise
        except Exception as e:  # discard all provider/library words before any caller sees them
            last_kind = f'HTTP {received[-1]}' if received else _kind(e)
            retry = not received and _retry_error(e)
            if not retry:
                if refusal is not None:
                    return refusal
                raise ProxyFetchError(f'{last_kind} at {host}') from None
            continue
        if _plain_refusal(got):
            if refusal is None:
                refusal = _status_response(got, host)
            continue
        if got.status_code >= 400:
            # Preserve status inspection (e.g. 404 ends paging) while bounding any raised error.
            return refusal if refusal is not None else _status_response(got, host)
        _remember_route(source_id, tier)
        return got
    if refusal is not None:
        if direct_refusal and tried and unread:
            shared.refused(host, '')
        return refusal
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
