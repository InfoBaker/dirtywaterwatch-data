"""HTTP-boundary regressions using synthetic credentials and real Requests adapters only."""
import io
import json
from urllib.parse import quote, quote_plus
from unittest.mock import Mock

import pytest
import requests
from urllib3.exceptions import ReadTimeoutError
from urllib3.response import HTTPResponse

import common
from test_http_fallback import URL, getter, http, response


class Adapter(requests.adapters.BaseAdapter):
    def __init__(self, answer):
        self.answer = answer
        self.calls = []

    def send(self, request, **kwargs):
        self.calls.append(request)
        return self.answer(request, len(self.calls))

    def close(self):
        pass


def streamed(request, status=200, body=b'OK', headers=None, interrupted=False):
    r = requests.Response()
    r.status_code, r.url, r.request = status, request.url, request
    r.headers.update(headers or {})
    r.raw = HTTPResponse(body=io.BytesIO(body), preload_content=False)
    if interrupted:
        def stream(*args, **kwargs):
            yield body
            raise ReadTimeoutError(None, request.url, 'synthetic interrupted body')
        r.raw.stream = stream
        reads = iter([body])
        def read(*args, **kwargs):
            try:
                return next(reads)
            except StopIteration:
                raise ReadTimeoutError(None, request.url, 'synthetic interrupted body')
        r.raw.read = read
    return r


@pytest.mark.parametrize('status', [403, 429, 503])
@pytest.mark.parametrize('challenge', [False, True])
@pytest.mark.parametrize('interrupted', [False, True])
@pytest.mark.parametrize('proxy', [False, True])
def test_http_response_is_final_even_when_body_breaks(http, monkeypatch, status, challenge, interrupted, proxy):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    body = b'<title>Just a moment...</title>/cdn-cgi/challenge-platform/' if challenge else b'Request refused'

    def answer(request, count):
        if proxy and count == 1:
            raise requests.ConnectTimeout()
        if count > (2 if proxy else 1):
            return streamed(request)
        return streamed(request, status, body, interrupted=interrupted)

    adapter = Adapter(answer)
    with requests.Session() as session:
        session.mount('https://', adapter)
        if challenge:
            with pytest.raises(h.BotCheck):
                common.http_get(URL, get=session.get)
            assert state.barrier('agency.example.gov')
            assert h.take_barriers() == ['bot check at agency.example.gov']
        else:
            got = common.http_get(URL, get=session.get)
            assert got.status_code == status
            with pytest.raises(requests.RequestException) as error:
                got.raise_for_status()
            assert f'HTTP {status}' in common.error_text(error.value)
    assert len(adapter.calls) == (2 if proxy else 1)
    assert discover.call_count == (1 if proxy else 0)


@pytest.mark.parametrize('body', [
    b'<title>Access denied</title><div id="widget"></div><script>turnstile.render("#widget", {});</script>',
    b'<title>Access denied</title><div class="cf-turnstile"></div><!--' + b'x' * 131072 + b'-->',
])
def test_reread_turnstile_gates_are_barriers(http, monkeypatch, body):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    get = getter(response(403, body), response())
    with pytest.raises(h.BotCheck):
        common.http_get(URL, get=get)
    assert get.call_count == 1
    discover.assert_not_called()
    assert h.take_barriers() == ['bot check at agency.example.gov']


@pytest.mark.parametrize('error', [requests.exceptions.SSLError('synthetic TLS handshake failure'),
                                  requests.ConnectionError('connection reset before response'),
                                  requests.ConnectTimeout()])
def test_no_response_transport_failures_allow_proxy(http, error):
    get = getter(error, response())
    assert common.http_get(URL, get=get).status_code == 200
    assert get.call_count == 2


def test_timeout_after_direct_redirect_never_discovers_proxy(http, monkeypatch):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)

    def answer(request, count):
        if count == 1:
            return streamed(request, 302, headers={'Location': '/next'})
        raise requests.ConnectTimeout()

    adapter = Adapter(answer)
    with requests.Session() as session:
        session.mount('https://', adapter)
        with pytest.raises(requests.RequestException):
            common.http_get(URL, get=session.get)
    assert len(adapter.calls) == 2
    discover.assert_not_called()


@pytest.fixture
def credential_values(http):
    _, state = http
    host, port, user, password = '192.0.2.90', '18888', 'synthetic/user +', 'synthetic/pass+ &'
    raw_url = f'http://{user}:{password}@{host}:{port}'
    url = f'http://{quote(user, safe="")}:{quote(password, safe="")}@{host}:{port}'
    state.proxies['proxy-datacenter'] = url
    raw = [host, port, user, password, raw_url, url]
    values = set(raw)
    for value in raw:
        values.update([quote(value, safe=''), quote(value), quote_plus(value)])
    return sorted(values, key=len, reverse=True)


def assert_scrubbed(value, credentials):
    text = value.decode('utf-8') if isinstance(value, bytes) else str(value)
    for credential in credentials:
        assert credential not in text


def test_proxy_success_scrubs_every_response_surface_and_hooks(http, credential_values):
    payload = ' | '.join(credential_values)
    observed = []
    hook_settings = []

    def hook(r, **kwargs):
        observed.append(r)
        hook_settings.append(kwargs)

    def answer(request, count):
        if count == 1:
            raise requests.ConnectTimeout()
        headers = {'X-Diagnostic': payload, 'Content-Type': 'text/plain; charset=utf-8'}
        if count == 2:
            headers['Location'] = '/next'
        r = streamed(request, 302 if count == 2 else 200, payload.encode(), headers)
        r.reason = payload
        # A malicious diagnostic may echo credentials in the response's final URL too.
        r.url += '?diagnostic=' + quote(payload, safe='')
        return r

    adapter = Adapter(answer)
    with requests.Session() as session:
        session.mount('https://', adapter)
        got = common.http_get(URL, get=session.get, hooks={'response': hook})
    assert len(got.history) == 1 and observed
    for item in [got, *got.history, *observed]:
        for value in [item.url, dict(item.headers), item.reason, item.content, item.text]:
            assert_scrubbed(value, credential_values)
    assert '[proxy]' in got.text
    assert_scrubbed(hook_settings, credential_values)


@pytest.mark.parametrize('target', ['host', 'query', 'encoded-query'])
def test_proxy_redirect_credentials_never_reach_next_request(http, credential_values, target):
    h, _ = http
    destination = {'host': 'http://192.0.2.90:18888/diagnostic',
                   'query': 'https://agency.example.gov/next?password=synthetic/pass+%20%26',
                   'encoded-query': 'https://agency.example.gov/next?proxy=' + quote(credential_values[0], safe='')}[target]
    adapter = Adapter(lambda req, count: (_ for _ in ()).throw(requests.ConnectTimeout()) if count == 1
                      else streamed(req, 302, headers={'Location': destination}))
    with requests.Session() as session:
        session.mount('https://', adapter)
        session.mount('http://', adapter)
        with pytest.raises(h.ProxyFetchError) as error:
            common.http_get(URL, get=session.get)
    assert len(adapter.calls) == 2
    assert_scrubbed(common.error_text(error.value), credential_values)


@pytest.mark.parametrize('redirect', [False, True])
def test_reread_notification_writers_never_receive_proxy_credentials(http, monkeypatch, tmp_path, redirect):
    from ingest import notification_pages as pages
    _, state = http
    credentials = ['192.0.2.90', '18888', 'synthetic-user', 'synthetic-pass', state.proxies['proxy-datacenter']]
    diagnostic = '<html><p>Proxy diagnostic: ' + ' '.join(credentials) + '</p></html>'
    channel = next(row for row in pages.load_register(common.ROOT / 'data/notice-channels')['channels']
                   if row['id'] == 'ca-lacounty-beach-grades')
    writes, raws = [], []
    def writer(path, document):
        writes.append(json.dumps(document))
        assert_scrubbed(writes[-1], credentials)
    def raw_writer(source, body, ext):
        raws.append(body)
        assert_scrubbed(body, credentials)
        return tmp_path / 'raw.html'
    monkeypatch.setattr(pages, 'write_json', writer)

    def answer(request, count):
        if count == 1:
            raise requests.ConnectTimeout()
        if redirect and count == 2:
            return streamed(request, 302, headers={'Location':
                'http://192.0.2.90:18888/report?username=synthetic-user&password=synthetic-pass'})
        return streamed(request, 200, diagnostic.encode(), {'Content-Type': 'text/html'})

    adapter = Adapter(answer)
    with requests.Session() as session:
        session.mount('http://', adapter)
        monkeypatch.setattr(requests, 'get', session.get)
        result = pages.run([channel], store=tmp_path / 'store', raw_saver=raw_writer)
    assert writes
    assert len(adapter.calls) == 2
    if redirect:
        assert result['stats']['reachable'] == 0 and not raws
    else:
        assert result['stats']['reachable'] == 1 and raws
        assert b'[proxy]' in raws[0]


@pytest.mark.parametrize('injected', [False, True])
def test_timeout_after_proxy_redirect_never_tries_next_tier(http, monkeypatch, injected):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)

    def answer(request, count):
        if count in {1, 3}:
            raise requests.ConnectTimeout()
        if count == 2:
            return streamed(request, 302, headers={'Location': '/next'})
        return streamed(request)

    adapter = Adapter(answer)
    with requests.Session() as session:
        session.mount('https://', adapter)
        get = session.get
        if injected:
            get = getter(requests.ConnectTimeout(), response(302, headers={'Location': '/next'}),
                         requests.ConnectTimeout(), response())
        with pytest.raises(h.ProxyFetchError, match='HTTP 302'):
            common.http_get(URL, get=get)
    assert (get.call_count if injected else len(adapter.calls)) == 3
    assert discover.call_count == 1


@pytest.mark.parametrize('proxy', [False, True])
def test_interrupted_success_is_never_returned_as_success_or_retried(http, monkeypatch, proxy):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    def answer(request, count):
        if proxy and count == 1:
            raise requests.ConnectTimeout()
        return streamed(request, 200, b'partial', interrupted=True)
    adapter = Adapter(answer)
    with requests.Session() as session:
        session.mount('https://', adapter)
        with pytest.raises(h.ProxyFetchError, match='HTTP 200.*incomplete response'):
            common.http_get(URL, get=session.get)
    assert len(adapter.calls) == (2 if proxy else 1)
    assert discover.call_count == (1 if proxy else 0)


def test_proxy_text_encoding_cannot_hide_known_values(http, credential_values):
    payload = ' | '.join(credential_values)
    r = response(body=payload.encode('utf-16'), headers={'Content-Type': 'text/plain; charset=utf-16'})
    r.encoding = 'utf-16'
    got = common.http_get(URL, get=getter(requests.ConnectTimeout(), r))
    assert_scrubbed(got.text, credential_values)
    assert_scrubbed(got.content.decode('utf-16'), credential_values)


def test_proxy_response_hook_failure_cannot_enable_another_tier(http, monkeypatch):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    def answer(request, count):
        if count == 1:
            raise requests.ConnectTimeout()
        return streamed(request)
    def hook(r, **kwargs):
        raise requests.Timeout('synthetic hook timeout after response')
    adapter = Adapter(answer)
    with requests.Session() as session:
        session.mount('https://', adapter)
        with pytest.raises(h.ProxyFetchError, match='HTTP 200'):
            common.http_get(URL, get=session.get, hooks={'response': hook})
    assert len(adapter.calls) == 2
    discover.assert_called_once_with('proxy-datacenter')


def test_proxy_inferred_utf16_text_is_scrubbed(http, credential_values):
    payload = ' | '.join(credential_values)
    got = common.http_get(URL, get=getter(requests.ConnectTimeout(), response(body=payload.encode('utf-16'))))
    assert_scrubbed(got.text, credential_values)
    assert_scrubbed(got.content.decode('utf-16'), credential_values)


def test_proxy_lowercase_url_encoding_is_scrubbed(http, credential_values):
    import re
    payload = ' | '.join(re.sub(r'%[0-9A-F]{2}', lambda m: m[0].lower(), v) for v in credential_values)
    got = common.http_get(URL, get=getter(requests.ConnectTimeout(), response(body=payload.encode())))
    assert_scrubbed(got.text, payload.split(' | '))


@pytest.mark.parametrize('error', [requests.HTTPError('synthetic HTTP error'),
                                  requests.exceptions.InvalidURL('synthetic invalid URL')])
def test_nontransport_errors_without_response_do_not_enable_proxy(http, monkeypatch, error):
    _, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    get = getter(error, response())
    with pytest.raises(type(error)):
        common.http_get(URL, get=get)
    get.assert_called_once()
    discover.assert_not_called()
