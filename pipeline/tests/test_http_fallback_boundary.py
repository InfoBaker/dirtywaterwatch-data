"""HTTP-boundary regressions using synthetic credentials and real Requests adapters only."""
import io
import json
import ssl
from urllib.parse import quote, quote_plus
from unittest.mock import Mock

import pytest
import requests
from urllib3.exceptions import NewConnectionError, ReadTimeoutError
from urllib3.response import HTTPResponse
from urllib3.util.ssl_match_hostname import CertificateError

import common
from test_http_fallback import URL, getter, http, response


@pytest.fixture
def monitored_channel():
    # The LA county page now has a dedicated feed and is deliberately no longer monitored.
    # Keep these transport/writer regressions independent of register migrations.
    return {'id': 'ca-test-page', 'state': 'CA', 'operator_id': None, 'agency': 'Test agency',
            'name': 'Test agency notices', 'permit': None, 'channel_kind': 'local_health_page',
            'urls': ['http://agency.example.gov/notices'], 'method': 'html', 'legal_basis': None,
            'basis_kind': 'voluntary', 'monitored': True, 'unmonitored_reason': None,
            'publishes': 'status', 'records': False, 'note': None, 'checked': '2026-11-28',
            'barrier': None}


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


# A complete plain 403 is retried through the next tier (decision 66; tests below); every other case here is final.
FINAL_ANSWERS = [(status, challenge, interrupted) for status in (403, 429, 503) for challenge in (False, True)
                 for interrupted in (False, True) if status != 403 or challenge or interrupted]


@pytest.mark.parametrize('status,challenge,interrupted', FINAL_ANSWERS)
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
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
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


@pytest.mark.parametrize('error', [requests.ConnectionError(NewConnectionError(None, 'reset during connect')),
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
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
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


def test_proxy_success_scrubs_every_response_surface_and_hooks(monkeypatch, http, credential_values):
    # Follow-up 2026-12-06: the proxy's values are taken out of what a reader may log or raise (the URL, the reason, the
    # headers, the hooks' settings), but the body is the source's, byte for byte, its port digits and the address
    # included; the bare port is never taken out of anything (its digits are a source's numbers too).
    payload = ' | '.join(credential_values)
    port = '18888'
    metadata = [v for v in credential_values if v != port]
    body = b'volume,day\n18888,2026-08-01\n192.0.2.90 answered\n'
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
        r = streamed(request, 302 if count == 2 else 200, body, headers)
        r.reason = payload
        # A malicious diagnostic may echo credentials in the response's final URL too.
        r.url += '?diagnostic=' + quote(payload, safe='')
        return r

    adapter = Adapter(answer)
    with requests.Session() as session:
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
        got = common.http_get(URL, get=session.get, hooks={'response': hook})
    assert len(got.history) == 1 and observed
    for item in [got, *got.history, *observed]:
        for value in [item.url, dict(item.headers), item.reason]:
            assert_scrubbed(value, metadata)
        assert item.content == body                      # never rewritten
    assert '[proxy]' in got.headers['X-Diagnostic']
    assert_scrubbed(hook_settings, metadata)


def test_a_body_holding_the_proxy_credentials_is_refused_not_rewritten(http, credential_values):
    h, _ = http
    payload = (' | '.join(credential_values)).encode()
    with pytest.raises(h.ProxyFetchError) as error:
        common.http_get(URL, get=getter(requests.ConnectTimeout(), response(body=payload)))
    assert str(error.value) == 'proxy values in the answer at agency.example.gov'
    assert_scrubbed(common.error_text(error.value), credential_values)


@pytest.mark.parametrize('target', ['host', 'query', 'encoded-query'])
def test_proxy_redirect_credentials_never_reach_next_request(monkeypatch, http, credential_values, target):
    h, _ = http
    destination = {'host': 'http://192.0.2.90:18888/diagnostic',
                   'query': 'https://agency.example.gov/next?password=synthetic/pass+%20%26',
                   'encoded-query': 'https://agency.example.gov/next?proxy=' + quote(credential_values[0], safe='')}[target]
    adapter = Adapter(lambda req, count: (_ for _ in ()).throw(requests.ConnectTimeout()) if count == 1
                      else streamed(req, 302, headers={'Location': destination}))
    with requests.Session() as session:
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
        with pytest.raises(h.ProxyFetchError) as error:
            common.http_get(URL, get=session.get)
    assert len(adapter.calls) == 2
    assert_scrubbed(common.error_text(error.value), credential_values)


@pytest.mark.parametrize('redirect', [False, True])
def test_reread_notification_writers_never_receive_proxy_credentials(
        http, monkeypatch, tmp_path, redirect, monitored_channel):
    from ingest import notification_pages as pages
    _, state = http
    credentials = ['192.0.2.90', '18888', 'synthetic-user', 'synthetic-pass', state.proxies['proxy-datacenter']]
    diagnostic = '<html><p>Proxy diagnostic: ' + ' '.join(credentials) + '</p></html>'
    channel = monitored_channel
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
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
        monkeypatch.setattr(requests, 'get', session.get)
        result = pages.run([channel], store=tmp_path / 'store', raw_saver=raw_writer)
    assert writes
    assert len(adapter.calls) == 2
    # a redirect to the proxy's own address is refused; a page holding the credentials is refused, never rewritten
    # (follow-up 2026-12-06): either way no writer receives them
    assert result['stats']['reachable'] == 0 and not raws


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
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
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
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
        with pytest.raises(h.ProxyFetchError, match='HTTP 200.*incomplete response'):
            common.http_get(URL, get=session.get)
    assert len(adapter.calls) == (2 if proxy else 1)
    assert discover.call_count == (1 if proxy else 0)


def test_proxy_text_encoding_cannot_hide_known_values(http, credential_values):
    h, _ = http
    payload = ' | '.join(credential_values)
    r = response(body=payload.encode('utf-16'), headers={'Content-Type': 'text/plain; charset=utf-16'})
    r.encoding = 'utf-16'
    with pytest.raises(h.ProxyFetchError, match='proxy values in the answer'):
        common.http_get(URL, get=getter(requests.ConnectTimeout(), r))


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
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
        with pytest.raises(h.ProxyFetchError, match='HTTP 200'):
            common.http_get(URL, get=session.get, hooks={'response': hook})
    assert len(adapter.calls) == 2
    discover.assert_called_once_with('proxy-datacenter')


def test_proxy_inferred_utf16_text_is_refused(http, credential_values):
    h, _ = http
    payload = ' | '.join(credential_values)
    with pytest.raises(h.ProxyFetchError, match='proxy values in the answer'):
        common.http_get(URL, get=getter(requests.ConnectTimeout(), response(body=payload.encode('utf-16'))))


def test_proxy_lowercase_url_encoding_is_refused(http, credential_values):
    import re
    h, _ = http
    payload = ' | '.join(re.sub(r'%[0-9A-F]{2}', lambda m: m[0].lower(), v) for v in credential_values)
    with pytest.raises(h.ProxyFetchError, match='proxy values in the answer'):
        common.http_get(URL, get=getter(requests.ConnectTimeout(), response(body=payload.encode())))


def test_a_body_with_the_proxy_port_and_address_comes_through_byte_for_byte(http, credential_values):
    # TDEC's CSV through the ISP tier (follow-up 2026-12-06): a value equal to a proxy's port stays the value
    body = 'id,volume\n1,18888\n2,118888\n3,192.0.2.90\n'.encode('utf-16')
    got = common.http_get(URL, get=getter(requests.ConnectTimeout(), response(body=body)))
    assert got.content == body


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


@pytest.mark.parametrize('redirect', [False, True])
@pytest.mark.parametrize('session_factory', [False, True])
def test_final_proxy_session_isolation(http, monkeypatch, tmp_path, redirect, session_factory, monitored_channel):
    from email.message import Message
    from types import SimpleNamespace
    from ingest import notification_pages as pages
    channel = monitored_channel
    writes, raws = [], []
    monkeypatch.setattr(pages, 'write_json', lambda path, doc: writes.append(json.dumps(doc)))
    def raw_writer(source, body, ext):
        raws.append(body)
        return tmp_path / 'raw.html'
    def answer(request, count):
        if count == 1:
            raise requests.ConnectTimeout()
        if count == 2:
            headers = {'Set-Cookie': 'diagnostic=agency-session-token; Path=/'}
            if redirect:
                headers['Location'] = '/next'
            r = streamed(request, 302 if redirect else 200, b'<html>Agency report</html>', headers)
            msg = Message()
            msg['Set-Cookie'] = headers['Set-Cookie']
            r.raw._original_response = SimpleNamespace(msg=msg, isclosed=lambda: True)
            return r
        return streamed(request, body=('<html>Agency report ' + request.headers.get('Cookie', '') + '</html>').encode())
    adapter = Adapter(answer)
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    if session_factory:
        session_class = requests.Session
        monkeypatch.setattr(requests, 'Session', lambda: session_class())
    with requests.Session() as session:
        session.trust_env = False
        # no auth here: on plain http a request carrying credentials gets no proxy attempt (re-read 2026-11-30)
        monkeypatch.setattr(requests, 'get', session.get)
        for _ in range(2):
            result = pages.run([channel], store=tmp_path / 'store', raw_saver=raw_writer)
            assert result['stats']['reachable'] == 1
        surfaces = [session.cookies.get_dict(), session.headers, session.auth, adapter.calls[-1].headers,
                    *writes, *raws]
        assert session.cookies.get_dict() == {}
        assert session.auth is None
    assert len(adapter.calls) == (4 if redirect else 3)
    assert writes and len(raws) == 2
    # the cookie the source set through the proxy never reaches the caller's session; a page that echoes it is the
    # source's own and is kept byte for byte (follow-up 2026-12-06: bodies are never rewritten)
    for surface in surfaces[:4]:
        assert_scrubbed(surface, ['agency-session-token'])
    assert all(raw.startswith(b'<html>Agency report') for raw in raws)


class WireSocket:
    def __init__(self, failure, prefix=b''):
        self.failure, self.prefix, self.sent = failure, prefix, []

    def sendall(self, data):
        self.sent.append(data)

    def makefile(self, *args, **kwargs):
        return self

    def readline(self, *args):
        if self.prefix:
            prefix, self.prefix = self.prefix, b''
            return prefix
        raise self.failure

    def flush(self):
        pass

    def settimeout(self, timeout):
        pass

    def close(self):
        pass


@pytest.mark.parametrize('failure,prefix', [
    (TimeoutError('synthetic header stall'), b'HTTP/1.1 403 Forbidden\r\n'),
    (TimeoutError('synthetic read stall'), b''),
    (ConnectionResetError('synthetic reset after send'), b''),
    (ssl.SSLError('synthetic TLS error after send'), b''),
])
def test_final_sent_request_failure(http, monkeypatch, failure, prefix):
    import urllib3.util.connection
    _, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    wire = WireSocket(failure, prefix)
    connect = Mock(return_value=wire)
    monkeypatch.setattr(urllib3.util.connection, 'create_connection', connect)
    with requests.Session() as session:
        session.trust_env = False
        with pytest.raises(requests.RequestException):
            common.http_get('http://agency.example.gov/report', get=session.get)
    assert len(wire.sent) == 1
    connect.assert_called_once()
    discover.assert_not_called()


@pytest.mark.parametrize('message', ['certificate has expired', 'hostname mismatch', 'untrusted issuer'])
def test_final_certificate_verification(http, monkeypatch, message):
    from urllib3.exceptions import MaxRetryError, SSLError
    _, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    error = requests.exceptions.SSLError(MaxRetryError(None, URL, SSLError(ssl.SSLCertVerificationError(message))))
    get = getter(error, response())
    with pytest.raises(requests.exceptions.SSLError):
        common.http_get(URL, get=get)
    get.assert_called_once()
    discover.assert_not_called()


@pytest.mark.parametrize('failure', [TimeoutError('synthetic connect timeout'),
                                      ConnectionRefusedError('synthetic refusal'),
                                      ConnectionResetError('synthetic reset during connect')])
def test_final_connect_failure(http, monkeypatch, failure):
    import urllib3.util.connection
    h, _ = http
    connect = Mock(side_effect=failure)
    monkeypatch.setattr(urllib3.util.connection, 'create_connection', connect)
    fallback = Mock(return_value=response())
    monkeypatch.setattr(h, '_proxy_get', fallback)
    with requests.Session() as session:
        session.trust_env = False
        assert common.http_get(URL, get=session.get).status_code == 200
    connect.assert_called_once()
    fallback.assert_called_once()


@pytest.mark.parametrize('failure,terminal', [
    (ssl.SSLError('synthetic handshake failure'), False),
    # a handshake that stalls: urllib3 reports a read timeout, but nothing was sent; a connect timeout
    (TimeoutError('synthetic handshake stall'), False),
    (ssl.SSLCertVerificationError('certificate has expired'), True),
    (ssl.SSLCertVerificationError('untrusted issuer'), True),
    (CertificateError('hostname mismatch'), True),
])
def test_final_tls_handshake(http, monkeypatch, failure, terminal):
    import urllib3.connection
    import urllib3.util.connection
    h, _ = http
    wire = WireSocket(None)
    monkeypatch.setattr(urllib3.util.connection, 'create_connection', lambda *a, **kw: wire)
    handshake = Mock(side_effect=failure)
    monkeypatch.setattr(urllib3.connection, 'ssl_wrap_socket', handshake)
    fallback = Mock(return_value=response())
    monkeypatch.setattr(h, '_proxy_get', fallback)
    with requests.Session() as session:
        session.trust_env = False
        if terminal:
            with pytest.raises(requests.exceptions.SSLError):
                common.http_get(URL, get=session.get)
        else:
            assert common.http_get(URL, get=session.get).status_code == 200
    assert not wire.sent
    handshake.assert_called_once()
    assert fallback.call_count == (0 if terminal else 1)


# ------------------------------------------------------------------ a stall before or after the request is sent
# Local servers on 127.0.0.1 only. urllib3 reports a socket timeout after the TCP connect as a read timeout, also while
# a proxy has not answered the CONNECT request or the TLS handshake has not finished: such a stall comes at the connect
# timeout, before the request is sent, and is a connection-phase failure. A stall after the request is sent stays
# final.

CONNECT_S, READ_S = 1.0, 2.0
STALLS = {
    # phase: (through a proxy, the scheme, the request reaches the server, a connection-phase failure)
    'proxy never answers the CONNECT request': (True, 'https', False, True),
    'TLS handshake unanswered through the tunnel': (True, 'https', False, True),
    'TLS handshake unanswered': (False, 'https', False, True),
    'request unanswered through the tunnel': (True, 'https', True, False),
    'https request unanswered': (False, 'https', True, False),
    'http request unanswered': (False, 'http', True, False),
    'http request unanswered through a proxy': (True, 'http', True, False),
}


@pytest.fixture(scope='module')
def tls_pair(tmp_path_factory):
    """A throwaway certificate and key for agency.example.gov and 127.0.0.1 (the client does not verify it)."""
    import datetime
    import ipaddress
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'agency.example.gov')])
    now = datetime.datetime.now(datetime.UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName('agency.example.gov'),
                                                        x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]),
                           critical=False)
            .sign(key, hashes.SHA256()))
    folder = tmp_path_factory.mktemp('stall-tls')
    (folder / 'cert.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (folder / 'key.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                       serialization.NoEncryption()))
    return str(folder / 'cert.pem'), str(folder / 'key.pem')


def stalled(phase, tls_pair):
    """The exception Requests raises for one stall, with what the local server received."""
    import socket
    import threading
    import warnings
    proxied, scheme, sent, _ = STALLS[phase]
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen(4)
    listener.settimeout(5)
    port, held, seen = listener.getsockname()[1], [], []

    def serve():
        try:
            conn, _ = listener.accept()
        except OSError:
            return
        held.append(conn)
        conn.settimeout(5)
        try:
            if scheme == 'http':
                seen.append(conn.recv(4096).split(b'\r\n', 1)[0])        # the request line, then no answer
                return
            if proxied:
                seen.append(conn.recv(4096).split(b'\r\n', 1)[0])        # the CONNECT line
                conn.sendall(b'HTTP/1.1 200 Connection established\r\n\r\n')
                if phase == 'TLS handshake unanswered through the tunnel':
                    return
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*tls_pair)
            wrapped = context.wrap_socket(conn, server_side=True)
            held.append(wrapped)
            seen.append(wrapped.recv(4096).split(b'\r\n', 1)[0])          # the request line, then no answer
        except OSError:
            pass

    # a proxy that never answers and a handshake never answered need no server: the connection waits in the
    # listener's backlog and what the client sends stays unread
    silent = phase in ('proxy never answers the CONNECT request', 'TLS handshake unanswered')
    worker = None if silent else threading.Thread(target=serve, daemon=True)
    if worker:
        worker.start()
    host = 'agency.example.gov' if proxied else f'127.0.0.1:{port}'
    try:
        with requests.Session() as session, warnings.catch_warnings():
            warnings.simplefilter('ignore')
            session.trust_env = False
            try:
                session.get(f'{scheme}://{host}/report', timeout=(CONNECT_S, READ_S), verify=False,
                            proxies={scheme: f'http://127.0.0.1:{port}'} if proxied else None)
            except requests.RequestException as error:
                return error, seen
        raise AssertionError('the stalled server answered')
    finally:
        if worker:
            worker.join(READ_S + 5)
        for conn in held:
            conn.close()
        listener.close()


@pytest.mark.parametrize('phase', list(STALLS))
def test_a_stall_before_the_request_is_sent_is_a_connect_timeout_and_one_after_stays_final(http, tls_pair, phase):
    h, _ = http
    proxied, scheme, sent, connecting = STALLS[phase]
    error, seen = stalled(phase, tls_pair)
    assert isinstance(error, requests.ReadTimeout)              # urllib3's word for every one of them
    assert bool(seen and seen[-1].startswith(b'GET ')) is sent
    assert h._retry_error(error) is connecting
    assert h._connection_failure(error, []) is connecting
    assert h._error_outcome(error, []) == ('no connection (timeout)' if connecting else 'read timeout')


PLAIN_403 = (b'<html>\r\n<head><title>403 Forbidden</title></head>\r\n<body>\r\n'
             b'<center><h1>403 Forbidden</h1></center>\r\n</body>\r\n</html>\r\n')


@pytest.mark.parametrize('first', ['direct-403', 'no-connection'])
def test_plain_403_moves_to_the_next_tier_through_real_adapters(http, monkeypatch, first):
    # Decision 66: direct 403 -> data centre -> ISP; after a connection failure, a data-centre 403 moves on too.
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)

    def answer(request, count):
        if count == 1 and first == 'no-connection':
            raise requests.ConnectTimeout()
        if count <= 2:
            return streamed(request, 403, PLAIN_403, {'Set-Cookie': 'refusal=synthetic-pass; Path=/'})
        return streamed(request, 200, b'<html>Agency report</html>', {'Set-Cookie': 'diagnostic=synthetic-pass'})

    adapter = Adapter(answer)
    with requests.Session() as session:
        session.trust_env = False
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
        got = common.http_get(URL, get=session.get, source_id='tn-test')
        assert session.cookies.get_dict() == {}       # proxy attempts never write the caller's session
    assert got.status_code == 200 and got.content == b'<html>Agency report</html>'
    assert len(adapter.calls) == 3
    assert [c.args for c in discover.call_args_list] == [('proxy-datacenter',), ('proxy-isp',)]
    assert h.take_route('tn-test') == 'proxy-isp'
    # the data-centre refusal and the ISP answer both count toward the shared budget
    assert state.used == len(PLAIN_403) + len(b'<html>Agency report</html>')


@pytest.mark.parametrize('first', ['direct-403', 'no-connection'])
def test_403_on_every_tier_keeps_403_semantics_through_real_adapters(http, monkeypatch, first):
    h, state = http

    def answer(request, count):
        if count == 1 and first == 'no-connection':
            raise requests.ConnectTimeout()
        if count == 1:
            return streamed(request, 403, PLAIN_403)
        r = streamed(request, 403, b'synthetic-pass at 192.0.2.90:18888', {'X-Diagnostic': 'synthetic-user'})
        r.reason = 'synthetic-user'
        return r

    adapter = Adapter(answer)
    with requests.Session() as session:
        session.trust_env = False
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
        got = common.http_get(URL, get=session.get, source_id='tn-test')
    assert got.status_code == 403
    assert len(adapter.calls) == 3
    with pytest.raises(requests.RequestException) as error:
        got.raise_for_status()
    assert 'HTTP 403' in common.error_text(error.value)
    assert_scrubbed(' '.join([got.text, str(dict(got.headers)), str(got.reason), common.error_text(error.value)]),
                    ['synthetic-user', 'synthetic-pass', '192.0.2.90', '18888'])
    if first == 'direct-403':
        assert got.content == PLAIN_403              # the direct answer, as a direct 403 is returned today
    assert h.take_route('tn-test') is None and h.take_barriers('tn-test') == []
    assert not state.barrier('agency.example.gov')


def test_interrupted_proxy_403_after_a_direct_403_ends_the_retry(http, monkeypatch):
    # A 403 whose body did not arrive whole cannot be shown not to be a bot check: no further tier.
    h, state = http

    def answer(request, count):
        if count == 1:
            return streamed(request, 403, PLAIN_403)
        return streamed(request, 403, b'<html>partial', interrupted=True)

    adapter = Adapter(answer)
    with requests.Session() as session:
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
        got = common.http_get(URL, get=session.get)
    assert got.status_code == 403 and got.content == PLAIN_403
    assert len(adapter.calls) == 2


def test_plain_403_after_a_direct_redirect_is_retried_from_the_cited_address(http, monkeypatch):
    h, state = http

    def answer(request, count):
        if count == 1:
            return streamed(request, 302, headers={'Location': '/moved'})
        if count == 2:
            return streamed(request, 403, PLAIN_403)
        if count == 3:
            assert request.url == URL                  # the proxy read starts from the address asked for
            return streamed(request, 302, headers={'Location': '/moved'})
        return streamed(request, 200, b'moved report')

    adapter = Adapter(answer)
    with requests.Session() as session:
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
        got = common.http_get(URL, get=session.get)
    assert got.status_code == 200 and got.content == b'moved report' and len(got.history) == 1
    assert len(adapter.calls) == 4


def test_a_read_timeout_after_the_request_was_sent_stays_final_while_handling_a_connect_stall(http, tls_pair):
    # only a read timeout's own cause decides: a connect stall elsewhere in its chain excuses nothing
    h, _ = http
    first, _ = stalled('proxy never answers the CONNECT request', tls_pair)
    try:
        raise first
    except requests.ReadTimeout:
        after, seen = stalled('request unanswered through the tunnel', tls_pair)
    assert seen and seen[-1].startswith(b'GET ')                    # the request was sent
    assert any(e is first for e in h._error_chain(after))             # the connect stall is in its chain
    assert h._retry_error(after) is False and h._connection_failure(after, []) is False
    assert h._error_outcome(after, []) == 'read timeout'
    assert h._retry_error(first) is True


# ------------------------------------------------------------------ a proxied request's connect wait

@pytest.mark.parametrize('given,proxied', [
    (120, (20, 120)),            # one timeout for both: the connect part is capped, the read part is the caller's
    ((60, 30), (20, 30)),
    ((5, 30), (5, 30)),          # within the cap: the caller's own
    (17, 17),
    (None, (20, None)),          # none given: a connect limit, and no read limit as before
])
def test_a_proxied_request_waits_at_most_twenty_seconds_to_connect(http, given, proxied):
    h, _ = http
    assert h.PROXY_CONNECT_S == 20
    get = getter(requests.ConnectTimeout(), requests.ConnectTimeout(), response())
    kwargs = {} if given is None else {'timeout': given}
    assert common.http_get(URL, get=get, **kwargs).status_code == 200
    assert get.call_args_list[0].kwargs.get('timeout') == given              # the direct read keeps the caller's
    assert [c.kwargs['timeout'] for c in get.call_args_list[1:]] == [proxied, proxied]


def test_a_stalled_proxy_costs_the_capped_connect_wait_not_the_callers_timeout(http, monkeypatch):
    # real stalls: two local proxies that never answer the CONNECT request, a caller timeout of 120 s
    import socket
    import time
    h, state = http
    monkeypatch.setattr(h, 'PROXY_CONNECT_S', CONNECT_S)
    listeners = []
    for _ in range(3):
        sock = socket.socket()
        sock.bind(('127.0.0.1', 0))
        sock.listen(4)
        listeners.append(sock)
    closed = listeners.pop()                  # a port that refuses: the direct read fails at once
    port = closed.getsockname()[1]
    closed.close()
    state.proxies = {tier: f'http://synthetic-user:synthetic-pass@127.0.0.1:{sock.getsockname()[1]}'
                     for tier, sock in zip(('proxy-datacenter', 'proxy-isp'), listeners)}
    state.spares = {}
    try:
        with requests.Session() as session:
            session.trust_env = False
            started = time.monotonic()
            with pytest.raises(h.ProxyFetchError, match='timeout at 127.0.0.1'):
                common.http_get(f'https://127.0.0.1:{port}/report', get=session.get, timeout=120)
            assert time.monotonic() - started < 10                    # two stalls of 1 s, not two of 120 s
        assert state.unreachable('127.0.0.1') == {'proxy-datacenter': [0], 'proxy-isp': [0]}
    finally:
        for sock in listeners:
            sock.close()
