"""Public-source GET fallback. Credentials live only in memory, never in errors or feed metadata.

The ingestion supervisor shares ProxyState across reader processes; standalone reads use one local state.
Only default/premium (data centre) and isp plans are eligible. Residential and unknown plans fail closed.
"""
from __future__ import annotations

import os
import re
import socket
import threading
import time
from contextvars import ContextVar
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit

import requests

API = 'https://proxy.webshare.io/api/v2/'
TIERS = ('proxy-datacenter', 'proxy-isp')
RETRY_STATUSES = {403, 429, 503}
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
    session = getattr(getter, '__self__', None)
    if getter is _REQUESTS_GET or isinstance(session, requests.Session):
        hooks = dict(kwargs.get('hooks') or (session.hooks if isinstance(session, requests.Session) else {}))
        prior = hooks.get('response') or []
        prior = [prior] if callable(prior) else list(prior)

        def guard(response, **unused):
            _validate_response_urls(response)
            if shared is not None:
                _challenge(response, b'', shared, host)
                _challenge(response, response.content, shared, host)
            return response

        hooks['response'] = [guard, *prior]
        opts['hooks'] = hooks
    response = getter(url, **opts)
    for item in [*getattr(response, 'history', ()), response]:
        _validate_response_urls(item)
    return response


def _permanent_dns(error):
    todo, seen = [error], set()
    while todo:
        e = todo.pop()
        if id(e) in seen:
            continue
        seen.add(id(e))
        if isinstance(e, socket.gaierror) and e.errno in {socket.EAI_NONAME, getattr(socket, 'EAI_NODATA', None)}:
            return True
        if isinstance(e, BaseException):
            todo.extend(x for x in e.args if isinstance(x, BaseException))
            todo.extend(x for x in (e.__cause__, e.__context__, getattr(e, 'reason', None)) if x is not None)
    return bool(re.search(r'NXDOMAIN|name or service not known|nodename nor servname|no such host', str(error), re.I))


def _retry_error(error):
    return (_kind(error) in {'timeout', 'reset', 'refused', 'dns', 'unreachable', 'HTTP 403', 'HTTP 429', 'HTTP 503'}
            and not _permanent_dns(error))


_BOT = re.compile(
    rb'<title[^>]*>[^<]*(?:just a moment|captcha|human verification|attention required|security check)|'
    rb'just a moment\.\.\.|incapsula incident id|/_Incapsula_Resource|'
    rb'cf-chl-|/cdn-cgi/challenge-platform/|'
    rb'(?:verify|verifying|confirm) (?:that )?you are (?:a )?human|'
    rb'(?:complete|solve|enter) (?:the |a )?captcha|'
    rb'please complete (?:the |a )?security check|'
    rb'enable javascript and cookies to continue|awswaf.*challenge|'
    rb'aws-waf-(?:captcha|challenge)|AwsWafIntegration|'
    rb'awswaf\.com/(?:[^\s"<>]*/)?(?:captcha|challenge)\.js', re.I | re.S)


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
        if tag not in {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'wbr'}:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.stack:
            del self.stack[len(self.stack) - 1 - self.stack[::-1].index(tag):]

    def handle_data(self, data):
        if 'title' in self.stack:
            self.title.append(data)
        elif not {'head', 'script', 'style', 'noscript', 'form', 'nav', 'header', 'footer'}.intersection(self.stack):
            self.outside.append(data)

    def is_gate(self):
        if not self.widget:
            return False
        if re.search(r'human verification|attention required|access denied|security check',
                     ' '.join(self.title), re.I):
            return True
        # A widget alone is not a barrier. Short pages consisting of the challenge and its instructions are;
        # ordinary forms have message/contact controls, and substantive agency pages have surrounding text.
        return not self.contact_fields and len(' '.join(self.outside).split()) <= 40


def _bot(response, body=b'', *, complete=True):
    headers = response.headers
    complete = complete and len(body) <= 131072
    body = body[:131072]
    if (headers.get('cf-mitigated', '').lower() == 'challenge'
            or headers.get('x-amzn-waf-action', '').lower() in {'challenge', 'captcha'}
            or bool(_BOT.search(body))):
        return True
    # Dominance requires the complete page: a later contact field or agency content can change the meaning.
    if not complete or not re.search(rb'captcha|turnstile|challenge-form', body, re.I):
        return False
    page = _ChallengePage()
    page.feed(body.decode('utf-8', errors='replace'))
    return page.is_gate()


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
        self.warned = False
        self.lock = threading.RLock()

    def barrier(self, host, mark=False):
        with self.lock:
            if mark:
                self.blocked.add(host)
            return host in self.blocked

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


def _challenge(r, body, shared, source_host, *, complete=True):
    if _bot(r, body, complete=complete):
        host = _host(r.url) if r.url else source_host
        shared.barrier(host, True)
        shared.barrier(source_host, True)
        r.close()
        raise BotCheck(f'bot check at {host}') from None


def _read_proxy(r, shared, host):
    """Bound decoded body bytes before buffering, including refusals and redirect bodies.

    Reservations precede reads. Failed reads keep their reservation (conservative). A stream with no stated
    length that exactly fills the budget fails closed; no extra read is made just to find its EOF.
    """
    _validate_response_urls(r)
    _challenge(r, b'', shared, host)
    chunks, size = [], 0
    length = r.headers.get('Content-Length')
    length = int(length) if length and length.isdigit() and not r.headers.get('Content-Encoding') else None
    while length is None or size < length:
        amount = shared.claim(min(CHUNK, length - size) if length is not None else CHUNK)
        if not amount:
            raise ProxyFetchError(f'proxy byte cap at {host}')
        chunk = r.raw.read(amount, decode_content=True)
        shared.refund(amount - len(chunk))
        if not chunk:
            break
        chunks.append(chunk)
        size += len(chunk)
        if size <= 131072 + CHUNK:
            _challenge(r, b''.join(chunks), shared, host, complete=False)
    r._content = b''.join(chunks)
    r._content_consumed = True
    _challenge(r, r._content, shared, host)
    return r


def _session_proxy_get(session, url, kwargs, address, shared, host):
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
        try:
            _read_proxy(r, shared, host)
            requests.cookies.extract_cookies_to_jar(session.cookies, request, r.raw)
        finally:
            r.close()
        r = requests.hooks.dispatch_hook('response', request.hooks, r, **settings)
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


def _proxy_get(get, url, kwargs, address, shared, host):
    session = getattr(get, '__self__', None)
    if isinstance(session, requests.Session):
        return _session_proxy_get(session, url, kwargs, address, shared, host)
    if get is _REQUESTS_GET:
        with requests.Session() as session:
            return _session_proxy_get(session, url, kwargs, address, shared, host)
    # Injectable non-Requests getters keep their interface (used by reader fixtures).
    opts = {**kwargs, 'proxies': {'http': address, 'https': address}, 'stream': True, 'allow_redirects': False}
    follow = kwargs.get('allow_redirects', True)
    history = []
    for _ in range(31):
        r = get(url, **opts)
        try:
            _read_proxy(r, shared, host)
        finally:
            r.close()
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


def _get(url, *, get=None, source_id=None, **kwargs):
    """Keep the caller's getter/session, headers, cookies, timeout and status handling.

    URL validation applies even without proxy configuration. With configuration, a recognized challenge is
    a barrier. Only proxy failures are replaced with fixed, secret-free errors.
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
    if r is not None:
        for previous in r.history:
            _challenge(previous, previous.content, shared, host)
        _challenge(r, r.content, shared, host)
        if r.status_code not in RETRY_STATUSES:
            return r
    if not shared.available():
        if direct_error is not None:
            raise direct_error
        return r
    last_kind = None
    for tier in TIERS:
        address = shared.proxy(tier)
        if not address or not shared.available():
            continue
        if r is not None:
            r.close()
        time.sleep(2)
        try:
            got = _proxy_get(getter, url, kwargs, address, shared, host)
        except (BotCheck, ProxyFetchError):
            raise
        except Exception as e:  # discard all provider/library words before any caller sees them
            last_kind = _kind(e)
            retry = _retry_error(e)
            if not retry:
                raise ProxyFetchError(f'{last_kind} at {host}') from None
            continue
        if got.status_code in RETRY_STATUSES:
            last_kind = f'HTTP {got.status_code}'
            continue
        if got.status_code >= 400:
            # Preserve status inspection (e.g. 404 ends paging) while bounding any raised error.
            code = got.status_code
            safe = requests.Response()
            safe.status_code, safe.url = code, got.url
            safe.reason = f'HTTP {code}'
            safe._content, safe._content_consumed = f'HTTP {code}'.encode(), True

            def raise_status():
                raise ProxyFetchError(f'HTTP {code} at {host}') from None

            safe.raise_for_status = raise_status
            return safe
        _remember_route(source_id, tier)
        return got
    if last_kind:
        raise ProxyFetchError(f'{last_kind} at {host}') from None
    if direct_error is not None:
        raise direct_error
    return r


def get(url, *, get=None, source_id=None, **kwargs):
    """The shared transport, retaining barriers even when a legacy reader discards exception detail."""
    try:
        return _get(url, get=get, source_id=source_id, **kwargs)
    except BotCheck as error:
        # Only the fixed barrier wording can be carried to a later feed write.
        match = re.search(r'bot check at ([a-zA-Z0-9.-]+)', str(error))
        message = f'bot check at {match.group(1)}' if match else 'bot check at [host]'
        barriers = dict(_barriers.get() or {})
        barriers[source_id] = {*barriers.get(source_id, ()), message}
        _barriers.set(barriers)
        raise
