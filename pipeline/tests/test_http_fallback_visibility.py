"""The fallback's public log line, the retry within a tier, and the session note (2026-12-06).

Refresh 47614890814 (2026-12-06): Tennessee's two sources failed with HTTP 403 and the log said nothing about the
proxy tiers. Each host's first engagement in a run now prints one line (host, tier names, status codes, error kinds);
a connection-phase failure tries up to two more proxies of the same tier; a request needing a session cookie a proxy
never carries gets a barrier note. Synthetic credentials only; no live network.
"""
import importlib.util
import io
import json
from email.message import Message
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests
from urllib3.exceptions import NewConnectionError
from urllib3.response import HTTPResponse

import common
from test_http_fallback import PLAIN_403, URL, getter, http, response, routes  # noqa: F401 (fixture)

DC = ['http://synthetic-user:synthetic-pass@192.0.2.90:18888',
      'http://dc-user-2:dc-pass-2@192.0.2.92:18890', 'http://dc-user-3:dc-pass-3@192.0.2.93:18891']
ISP = ['http://synthetic-user:synthetic-pass@192.0.2.91:18889',
       'http://isp-user-2:isp-pass-2@192.0.2.94:18892', 'http://isp-user-3:isp-pass-3@192.0.2.95:18893']
SECRETS = ('synthetic-api-value', 'synthetic-user', 'synthetic-pass', 'dc-user-2', 'dc-pass-2', 'dc-user-3',
           'dc-pass-3', 'isp-user-2', 'isp-pass-2', 'isp-user-3', 'isp-pass-3', '192.0.2.', '18888', '18889',
           '18890', '18891', '18892', '18893')
LINE = 'fallback: agency.example.gov '


@pytest.fixture
def tiers(http, monkeypatch):
    """Three proxies in each tier (the first, then two others tried only after a connection-phase failure)."""
    h, state = http
    state.proxies = {'proxy-datacenter': DC[0], 'proxy-isp': ISP[0]}
    state.spares = {'proxy-datacenter': DC[1:], 'proxy-isp': ISP[1:]}
    monkeypatch.setattr(h, '_announced_here', set(), raising=False)
    return h, state


def lines(capsys):
    return [line for line in capsys.readouterr().out.splitlines() if line.startswith('fallback:')]


def log_filter():
    spec = importlib.util.spec_from_file_location('visibility_log_redact', common.ROOT / 'scripts/log_redact.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------------ the line

def test_a_plain_403_read_on_the_third_isp_proxy_prints_one_line(tiers, capsys):
    # The Mac on 2026-11-30: data centre 403, the ISP tier no connection twice, then 200.
    h, state = tiers
    get = getter(response(403, PLAIN_403), response(403, PLAIN_403), requests.ConnectTimeout(),
                 requests.ConnectTimeout(), response(body=b'read'))
    got = common.http_get(URL, get=get, source_id='tn-test')
    assert got.content == b'read'
    assert routes(get) == ['direct', '18888', '18889', '18892', '18893']
    assert h.take_route('tn-test') == 'proxy-isp'
    assert lines(capsys) == [LINE + 'plain 403; proxy-datacenter HTTP 403; '
                             'proxy-isp no connection (timeout) x2, then HTTP 200 (read)']


def test_a_403_no_tier_reads_ends_unread(tiers, capsys):
    get = getter(response(403, PLAIN_403), response(403, PLAIN_403), response(403, PLAIN_403))
    assert common.http_get(URL, get=get).status_code == 403
    assert lines(capsys) == [LINE + 'plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP 403; ended unread']


def test_a_connection_failure_read_through_the_data_centre(tiers, capsys):
    get = getter(requests.ConnectTimeout(), response())
    assert common.http_get(URL, get=get).status_code == 200
    assert lines(capsys) == [LINE + 'no connection (timeout); proxy-datacenter HTTP 200 (read)']


def test_a_proxy_challenge_after_a_403_is_named_in_the_line(tiers, capsys):
    h, _ = tiers
    get = getter(response(403, PLAIN_403), response(403, PLAIN_403), response(202, b'', {'x-amzn-waf-action': 'challenge'}))
    assert common.http_get(URL, get=get, source_id='tn-test').status_code == 403
    assert routes(get) == ['direct', '18888', '18889']
    assert lines(capsys) == [LINE + 'plain 403; proxy-datacenter HTTP 403; proxy-isp bot check; ended unread']
    assert h.take_barriers('tn-test') == ['bot check at agency.example.gov']


@pytest.mark.parametrize('first,expected', [
    (lambda: response(403, b'<html><title>Blocked</title><p>Enable JavaScript to continue</p></html>'),
     'HTTP 403; not retried (looks like a challenge)'),
    (lambda: response(403, PLAIN_403), 'plain 403; not retried (not a GET)'),
])
def test_a_403_that_is_not_retried_says_why(tiers, capsys, first, expected):
    get = Mock(side_effect=[first(), response()])
    if 'GET' not in expected:
        get.http_method = 'GET'
    assert common.http_get(URL, get=get).status_code == 403
    assert get.call_count == 1
    assert lines(capsys) == [LINE + expected]


def test_a_request_with_a_private_header_on_http_says_why(tiers, capsys):
    get = getter(response(403, PLAIN_403, url='http://agency.example.gov/r'), response())
    assert common.http_get('http://agency.example.gov/r', get=get, headers={'X-Api-Key': 'k'}).status_code == 403
    assert lines(capsys) == [LINE + 'plain 403; not retried (private header, cookie or parameter on http)']


def test_a_spent_budget_says_so(tiers, capsys):
    h, state = tiers
    state.limit = 0
    assert common.http_get(URL, get=getter(response(403, PLAIN_403))).status_code == 403
    assert lines(capsys) == [LINE + 'plain 403; not retried (byte cap reached)']


def test_no_eligible_tier_says_so(tiers, capsys):
    h, state = tiers
    state.proxies, state.spares = {}, {}
    assert common.http_get(URL, get=getter(response(403, PLAIN_403))).status_code == 403
    assert lines(capsys) == [LINE + 'plain 403; not retried (no proxy tier available)']
    with pytest.raises(requests.Timeout):
        common.http_get('https://other.example.gov/x', get=getter(requests.ConnectTimeout()))
    assert lines(capsys) == ['fallback: other.example.gov no connection (timeout); not retried (no proxy tier available)']


def test_one_line_per_host_per_run(tiers, capsys):
    h, state = tiers
    for _ in range(3):   # a host a tier read is tried again on each request: still one line
        assert common.http_get(URL, get=getter(response(403, PLAIN_403), response(body=b'read'))).content == b'read'
    common.http_get('https://agency.example.gov/two.csv', get=getter(requests.ConnectTimeout(), response()))
    other = getter(response(403, PLAIN_403), response(403, PLAIN_403), response(403, PLAIN_403))
    common.http_get('https://other.example.gov/x', get=other)
    common.http_get('https://other.example.gov/y', get=getter(response(403, PLAIN_403)))   # remembered: no request
    assert lines(capsys) == [LINE + 'plain 403; proxy-datacenter HTTP 200 (read)',
                             'fallback: other.example.gov plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP 403; '
                             'ended unread']


def test_one_line_per_host_across_reader_processes(tiers, capsys):
    from proxy_run import connect, serve
    import tempfile
    from pathlib import Path
    h, state = tiers
    with tempfile.TemporaryDirectory(dir='/tmp') as directory:
        with serve(state, Path(directory) / 'proxy.sock'):
            first, second = (connect(str(Path(directory) / 'proxy.sock')) for _ in range(2))
            assert first.announce('agency.example.gov') is True
            assert second.announce('agency.example.gov') is False
            assert second.announce('other.example.gov') is True
            assert first.proxy('proxy-isp', 2) == ISP[2] and second.proxy('proxy-isp') == ISP[0]
            h._state = second
            common.http_get(URL, get=getter(response(403, PLAIN_403), response()))
    assert lines(capsys) == []   # the other process already printed this host's line


def test_a_lost_broker_still_prints_one_line_per_host(tiers, capsys):
    h, state = tiers
    broker = Mock(wraps=state)
    broker.announce.side_effect = h.ProxyFetchError('proxy service unavailable')
    h._state = broker
    for _ in range(2):
        common.http_get(URL, get=getter(response(403, PLAIN_403), response()))
    assert lines(capsys) == [LINE + 'plain 403; proxy-datacenter HTTP 200 (read)']


def test_no_line_without_the_proxy_key(tiers, monkeypatch, capsys):
    monkeypatch.delenv('WEBSHARE_API')
    assert common.http_get(URL, get=getter(response(403, PLAIN_403))).status_code == 403
    assert capsys.readouterr().out == ''


def test_the_line_never_carries_a_secret_path_query_header_or_body(tiers, capsys, tmp_path):
    h, state = tiers
    url = 'https://agency.example.gov/private-path/reports.csv?token=query-secret&page=2'
    leak = ' '.join(SECRETS).encode() + b' private-path query-secret body-secret'
    secret_error = ("HTTPSConnectionPool(host='192.0.2.92', port=18890): connection refused "
                    "http://dc-user-2:dc-pass-2@192.0.2.92:18890/private-path?token=query-secret")
    get = getter(
        response(403, PLAIN_403, {'X-Diagnostic': 'header-secret'}, url=url),
        requests.exceptions.ProxyError(NewConnectionError(None, secret_error)),
        requests.exceptions.ProxyError('Tunnel connection failed: 502 header-secret ' + secret_error),
        response(403, leak, {'X-Diagnostic': 'header-secret 192.0.2.93:18891'}, url=url),
        requests.exceptions.ProxyError('Tunnel connection failed: 407 ' + secret_error))
    got = common.http_get(url, get=get, source_id='tn-test', headers={'User-Agent': 'agent-secret'})
    assert got.status_code == 403
    out = capsys.readouterr().out
    assert out.splitlines() == [LINE + 'plain 403; proxy-datacenter no connection (refused), then tunnel HTTP 502, '
                                'then HTTP 403; proxy-isp tunnel HTTP 407; ended unread']
    for secret in SECRETS + ('private-path', 'query-secret', 'token', 'header-secret', 'body-secret', 'agent-secret',
                             'X-Diagnostic', '/reports.csv'):
        assert secret not in out
    redact = log_filter()
    for line in out.splitlines(keepends=True):     # the line passes the public log's filter unchanged
        assert redact.redact_line(line.encode()) == line.encode()


def test_the_line_uses_only_fixed_words_for_errors(tiers, capsys):
    # A read timeout is not a connection-phase failure: not retried, and named by its kind only.
    get = getter(response(403, PLAIN_403), requests.ReadTimeout('read timed out at 192.0.2.90:18888 synthetic-pass'))
    assert common.http_get(URL, get=get).status_code == 403
    assert routes(get) == ['direct', '18888']
    assert lines(capsys) == [LINE + 'plain 403; proxy-datacenter read timeout; ended unread']


# ------------------------------------------------------------------ the retry within a tier

def test_three_tries_per_tier_after_connection_failures(tiers, capsys):
    h, state = tiers
    get = getter(response(403, PLAIN_403), *[requests.ConnectTimeout()] * 6)
    assert common.http_get(URL, get=get).status_code == 403
    assert routes(get) == ['direct', '18888', '18890', '18891', '18889', '18892', '18893']
    assert lines(capsys) == [LINE + 'plain 403; proxy-datacenter no connection (timeout) x3; '
                             'proxy-isp no connection (timeout) x3; ended unread; '
                             'no proxy connects, not retried again this run']
    later = getter(response(403, PLAIN_403), response())
    assert common.http_get(URL, get=later).status_code == 403 and later.call_count == 1   # the memory still holds


def test_no_connection_on_every_proxy_after_no_direct_connection(tiers):
    h, state = tiers
    get = getter(*[requests.ConnectTimeout()] * 7)
    with pytest.raises(h.ProxyFetchError, match='timeout at agency.example.gov'):
        common.http_get(URL, get=get)
    assert routes(get) == ['direct', '18888', '18890', '18891', '18889', '18892', '18893']


def test_the_retry_draws_on_the_tier_only_after_a_connection_failure(tiers, monkeypatch):
    h, state = tiers
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    get = getter(response(403, PLAIN_403), requests.ConnectTimeout(), response(403, PLAIN_403), response())
    assert common.http_get(URL, get=get).status_code == 200
    assert routes(get) == ['direct', '18888', '18890', '18889']
    assert [c.args for c in discover.call_args_list] == [('proxy-datacenter',), ('proxy-datacenter', 1),
                                                         ('proxy-isp',)]


@pytest.mark.parametrize('answer,expected,line', [
    # a 403 moves on to the next tier; any other answer ends the retry; neither tries another proxy of the tier
    (lambda: response(403, PLAIN_403), ['direct', '18888', '18889'], 'proxy-datacenter HTTP 403; proxy-isp HTTP 403'),
    (lambda: response(404, b'missing'), ['direct', '18888'], 'proxy-datacenter HTTP 404'),
    (lambda: response(202, b''), ['direct', '18888'], 'proxy-datacenter HTTP 202'),
    (lambda: response(500, b'error'), ['direct', '18888'], 'proxy-datacenter HTTP 500'),
])
def test_a_tiers_answer_is_never_retried_within_the_tier(tiers, capsys, answer, expected, line):
    get = getter(response(403, PLAIN_403), answer(), response(403, PLAIN_403), response(), response())
    assert common.http_get(URL, get=get).status_code == 403
    assert routes(get) == expected
    assert lines(capsys) == [LINE + f'plain 403; {line}; ended unread']


@pytest.mark.parametrize('challenge', [
    lambda: response(403, b'<title>Just a moment...</title>'),
    lambda: response(202, b'', {'x-amzn-waf-action': 'challenge'}),
    lambda: response(200, b'<html><head><title>One moment, please...</title></head><body>Please wait while your '
                          b'request is being verified...</body></html>'),
])
@pytest.mark.parametrize('first', ['direct-403', 'no-connection'])
def test_a_challenge_is_never_retried_at_any_tier(tiers, capsys, challenge, first):
    h, state = tiers
    head = response(403, PLAIN_403) if first == 'direct-403' else requests.ConnectTimeout()
    get = getter(head, challenge(), response(), response(), response())
    if first == 'direct-403':
        assert common.http_get(URL, get=get).status_code == 403
        assert not state.barrier('agency.example.gov')
    else:
        with pytest.raises(h.BotCheck):
            common.http_get(URL, get=get)
    assert routes(get) == ['direct', '18888']     # no other proxy of the tier, no other tier
    start = 'plain 403' if first == 'direct-403' else 'no connection (timeout)'
    assert lines(capsys) == [LINE + f'{start}; proxy-datacenter bot check; ended unread']


def test_a_challenge_after_connection_failures_in_the_tier_ends_it(tiers):
    h, state = tiers
    get = getter(response(403, PLAIN_403), requests.ConnectTimeout(), response(403, b'<title>Just a moment...</title>'),
                 response(), response())
    assert common.http_get(URL, get=get, source_id='tn-test').status_code == 403
    assert routes(get) == ['direct', '18888', '18890']
    assert h.take_barriers('tn-test') == ['bot check at agency.example.gov']


@pytest.mark.parametrize('status,expected', [
    (502, ['direct', '18888', '18890']),     # the proxy could not open the tunnel: another proxy may
    (503, ['direct', '18888', '18890']),
    (407, ['direct', '18888']),              # the proxy refused the tunnel: its own answer, not retried
    (403, ['direct', '18888']),
])
def test_a_tunnel_the_proxy_could_not_open_is_retried_but_a_refused_one_is_not(tiers, capsys, status, expected):
    h, state = tiers
    error = requests.exceptions.ProxyError(f'Tunnel connection failed: {status} at {DC[0]}')
    get = getter(requests.ConnectTimeout(), error, response(), response())
    if status >= 500:
        assert common.http_get(URL, get=get).status_code == 200
    else:
        with pytest.raises(h.ProxyFetchError, match=f'HTTP {status} at agency.example.gov'):
            common.http_get(URL, get=get)
    assert routes(get) == expected
    tail = 'then HTTP 200 (read)' if status >= 500 else 'ended unread'
    assert lines(capsys) == [LINE + f'no connection (timeout); proxy-datacenter tunnel HTTP {status}' +
                             (f', {tail}' if status >= 500 else f'; {tail}')]


def test_a_single_proxy_tier_is_not_retried(http, monkeypatch, capsys):
    # A tier with one proxy has no other to try: the next tier, as before.
    monkeypatch.setattr(http[0], '_announced_here', set(), raising=False)
    get = getter(response(403, PLAIN_403), requests.ConnectTimeout(), response())
    assert common.http_get(URL, get=get).status_code == 200
    assert routes(get) == ['direct', '18888', '18889']
    assert lines(capsys) == [LINE + 'plain 403; proxy-datacenter no connection (timeout); proxy-isp HTTP 200 (read)']


def test_the_retry_stays_within_the_byte_budget(tiers, capsys):
    h, state = tiers
    state.limit = 4
    get = getter(response(403, PLAIN_403), response(body=b'1234567890'), response())
    assert common.http_get(URL, get=get).status_code == 403
    assert routes(get) == ['direct', '18888'] and state.used == 4
    assert lines(capsys) == [LINE + 'plain 403; proxy-datacenter byte cap; ended unread']
    state.limit, state.used = 10, 0
    get = getter(requests.ConnectTimeout(), requests.ConnectTimeout(), response(body=b'1234567890'), response())
    with pytest.raises(h.ProxyFetchError, match='proxy byte cap'):
        common.http_get('https://next.example.gov/x', get=get)
    assert routes(get) == ['direct', '18888', '18890'] and state.used == 10


def test_a_proxied_202_is_not_a_read(tiers, capsys):
    # The ISP tier answered TDEC's page 202 with an empty body from the Mac (2026-11-30): never a document.
    h, state = tiers
    direct = response(403, PLAIN_403)
    assert common.http_get(URL, get=getter(direct, response(403, PLAIN_403), response(202, b''))) is direct
    assert lines(capsys)[-1].endswith('proxy-isp HTTP 202; ended unread')
    with pytest.raises(h.ProxyFetchError, match='HTTP 202 at other.example.gov'):
        common.http_get('https://other.example.gov/x', get=getter(requests.ConnectTimeout(), response(202, b'')))
    assert h.take_route() is None


def test_discovery_keeps_three_proxies_per_tier_drawn_from_the_valid_ones(http, monkeypatch, capsys):
    h, _ = http
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    rows = [{'proxy_address': f'192.0.2.{n}', 'port': 18000 + n, 'username': f'synthetic-user-{n}',
             'password': f'synthetic-pass-{n}', 'valid': n != 13} for n in range(10, 40)]

    def api(url, **kwargs):
        if 'subscription' in url:
            return response(body=json.dumps({'results': [
                {'id': 2, 'status': 'active', 'proxy_subtype': 'isp'},
                {'id': 3, 'status': 'active', 'proxy_subtype': 'residential'}], 'next': None}).encode())
        assert kwargs['params']['plan_id'] == 2
        return response(body=json.dumps({'results': rows, 'next': None}).encode())

    drawn = []

    def sample(found, k):
        drawn.append(list(found))
        return list(reversed(found))[:k]
    monkeypatch.setattr(h.requests, 'get', api)
    monkeypatch.setattr(h.random, 'sample', sample)
    state = h.ProxyState()
    first = state.proxy('proxy-isp')
    assert len(drawn[0]) == h.CANDIDATES and 'synthetic-user-13' not in ' '.join(drawn[0])
    assert first == drawn[0][-1]
    assert [state.proxy('proxy-isp', n) for n in (1, 2)] == [drawn[0][-2], drawn[0][-3]]
    assert state.proxy('proxy-isp', 3) is None and state.proxy('proxy-isp', True) is None
    assert state.proxy('proxy-datacenter') is None and state.proxy('proxy-datacenter', 1) is None
    masks = capsys.readouterr().out
    for row in rows[:h.CANDIDATES + 1]:
        assert f"::add-mask::{row['password']}\n" in masks


def test_discovery_with_fewer_valid_proxies_keeps_what_there_is(http, monkeypatch):
    h, _ = http
    rows = [{'proxy_address': '192.0.2.21', 'port': 18021, 'username': 'synthetic-user', 'password': 'synthetic-pass',
             'valid': True}]
    replies = [response(body=json.dumps({'results': [{'id': 1, 'status': 'active', 'proxy_subtype': 'default'}]}).encode()),
               response(body=json.dumps({'results': rows}).encode())]
    monkeypatch.setattr(h.requests, 'get', getter(*replies))
    state = h.ProxyState()
    assert state.proxy('proxy-datacenter').endswith('@192.0.2.21:18021')
    assert state.proxy('proxy-datacenter', 1) is None and state.spares['proxy-datacenter'] == []


# ------------------------------------------------------------------ the session note (TDEC's events report)

TDEC = 'https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34140'
APEX_PAGE = b'<html><head><title>Events Report</title></head><body><p>Interactive report</p></body></html>'


def streamed(request, status=200, body=b'', headers=None):
    headers = dict(headers or {})
    headers.setdefault('Content-Length', str(len(body)))
    r = requests.Response()
    r.status_code, r.url, r.request = status, request.url, request
    r.headers.update(headers)
    msg = Message()
    for name, value in headers.items():
        msg[name] = value
    r.raw = HTTPResponse(body=io.BytesIO(body), preload_content=False, headers=headers,
                         original_response=SimpleNamespace(msg=msg, isclosed=lambda: True))
    return r


class Apex(requests.adapters.BaseAdapter):
    """An APEX report behind a load balancer that refuses the runner: every direct request 403; through a proxy the
    page opens a session (a redirect that sets its cookie), and a CSV request without that cookie gets a new session's
    page (HTML), as APEX answers one."""
    def __init__(self, direct=None, proxied_page=None):
        self.calls, self.direct, self.proxied_page = [], direct, proxied_page

    def send(self, request, **kwargs):
        proxied = '192.0.2.' in str((kwargs.get('proxies') or {}).get('https'))
        self.calls.append((proxied, request.url, request.headers.get('Cookie')))
        if not proxied:
            if self.direct:
                return self.direct(request)
            return streamed(request, 403, PLAIN_403)
        if self.proxied_page:
            return self.proxied_page(request)
        if request.url.endswith('f?p=2005:34140'):
            return streamed(request, 302, b'', {'Location': TDEC + ':1234567890123:::::',
                                                'Set-Cookie': 'ORA_WWV_APP_2005=ORA_WWV-synthetic; Path=/; Secure'})
        if ':CSV::::' in request.url and request.headers.get('Cookie') is None:
            return streamed(request, 200, APEX_PAGE)
        return streamed(request, 200, APEX_PAGE)

    def close(self):
        pass


def run_tdec(monkeypatch, tmp_path, adapter):
    from ingest.generic import runner
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    out = tmp_path / 'tn-tdec-events-report.json'
    assert runner.run('tn-tdec-events-report', out=str(out)) == 1
    return json.loads(out.read_text())


def test_tdec_session_read_through_a_proxy_names_the_cookie_in_the_feed_error(tiers, monkeypatch, tmp_path, capsys):
    h, state = tiers
    adapter = Apex()
    doc = run_tdec(monkeypatch, tmp_path, adapter)
    assert doc['ok'] is False
    assert doc['error'].startswith('session cookie at dataviewers.tdec.tn.gov is never sent through a proxy; ')
    assert 'an HTML page, not a CSV' in doc['error']
    # the cookie isolation holds: the cookie followed the attempt's own redirect, never a later proxied request
    proxied = [(url, cookie) for through, url, cookie in adapter.calls if through]
    assert proxied[:2] == [(TDEC, None), (TDEC + ':1234567890123:::::', 'ORA_WWV_APP_2005=ORA_WWV-synthetic')]
    assert [cookie for url, cookie in proxied if ':CSV::::' in url] == [None]
    assert all(cookie is None for through, url, cookie in adapter.calls if not through)
    assert lines(capsys) == ['fallback: dataviewers.tdec.tn.gov plain 403; proxy-datacenter HTTP 200 (read)']


def test_tdec_page_refused_on_every_route_keeps_the_403_and_the_challenge(tiers, monkeypatch, tmp_path, capsys):
    # Run 47614890814 (5 s): the session page itself was refused on every route; the cookie never came into it.
    h, state = tiers
    answers = iter([lambda q: streamed(q, 403, PLAIN_403),
                    lambda q: streamed(q, 202, b'', {'x-amzn-waf-action': 'challenge'})])
    doc = run_tdec(monkeypatch, tmp_path, Apex(proxied_page=lambda q: next(answers)(q)))
    assert doc['error'] == ('bot check at dataviewers.tdec.tn.gov; '
                            'HTTPError: HTTP 403 at dataviewers.tdec.tn.gov')
    assert lines(capsys) == ['fallback: dataviewers.tdec.tn.gov plain 403; proxy-datacenter HTTP 403; '
                             'proxy-isp bot check; ended unread']


def test_tdec_page_read_directly_and_csv_refused_names_the_cookie(tiers, monkeypatch, tmp_path):
    def direct(request):
        if request.url.endswith('f?p=2005:34140'):
            return streamed(request, 302, b'', {'Location': TDEC + ':1234567890123:::::',
                                                'Set-Cookie': 'ORA_WWV_APP_2005=ORA_WWV-synthetic; Path=/'})
        if request.url.endswith(':1234567890123:::::'):
            return streamed(request, 200, APEX_PAGE)
        return streamed(request, 403, PLAIN_403)
    adapter = Apex(direct=direct)
    doc = run_tdec(monkeypatch, tmp_path, adapter)
    assert doc['error'].startswith('session cookie at dataviewers.tdec.tn.gov is never sent through a proxy; ')
    csv = [(through, cookie) for through, url, cookie in adapter.calls if ':CSV::::' in url]
    assert csv[0] == (False, 'ORA_WWV_APP_2005=ORA_WWV-synthetic')     # the direct request carries the session
    assert all(cookie is None for through, cookie in csv[1:]) and csv[1][0]   # a proxied one never does


def test_no_session_note_without_a_session(tiers, monkeypatch, capsys):
    h, state = tiers
    # a proxied read that set a cookie without opening a session by redirect, then another refused request
    def proxied(request):
        return streamed(request, 200, b'report', {'Set-Cookie': 'AWSALB=synthetic; Path=/'})
    adapter = Apex(proxied_page=proxied)
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    with requests.Session() as session:
        session.trust_env = False
        for path in ('/a', '/b'):
            assert common.http_get(TDEC + path, get=session.get, source_id='tn-x').content == b'report'
    assert h.take_barriers('tn-x') == []
    assert lines(capsys) == ['fallback: dataviewers.tdec.tn.gov plain 403; proxy-datacenter HTTP 200 (read)']
    common.http_get(URL, get=getter(response(403, PLAIN_403), response()), source_id='plain')
    assert h.take_barriers('plain') == []


def test_the_session_ends_with_the_feed(tiers, monkeypatch, tmp_path):
    h, state = tiers
    adapter = Apex()
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    with requests.Session() as session:
        session.trust_env = False
        common.http_get(TDEC, get=session.get, source_id='tn-a')
        common.http_get(TDEC + ':1234567890123:CSV::::', get=session.get, source_id='tn-a')
        common.write_events('tn-a', [], path=tmp_path / 'a.json')
        assert json.loads((tmp_path / 'a.json').read_text())['error'] == (
            'session cookie at dataviewers.tdec.tn.gov is never sent through a proxy')
        common.http_get(TDEC + ':1234567890123:CSV::::', get=session.get, source_id='tn-a')
    assert h.take_barriers('tn-a') == []     # the session the earlier feed opened ended with its write


# ------------------------------------------------------------------ review 2026-12-06 (gpt-6-luna): fix round

# P2-1: a proxied 202 is not a read only when it is a recognized challenge or its body is empty.
@pytest.mark.parametrize('first', ['direct-403', 'no-connection'])
def test_a_proxied_202_challenge_is_a_bot_check(tiers, capsys, first):
    h, state = tiers
    head = response(403, PLAIN_403) if first == 'direct-403' else requests.ConnectTimeout()
    get = getter(head, response(202, b'', {'x-amzn-waf-action': 'challenge'}), response())
    if first == 'direct-403':
        assert common.http_get(URL, get=get, source_id='tn-test') is head
        assert h.take_barriers('tn-test') == ['bot check at agency.example.gov']
    else:
        with pytest.raises(h.BotCheck):
            common.http_get(URL, get=get)
    assert routes(get) == ['direct', '18888']
    assert lines(capsys)[0].endswith('proxy-datacenter bot check; ended unread')


@pytest.mark.parametrize('body', [b'', b' \r\n'])
@pytest.mark.parametrize('first', ['direct-403', 'no-connection'])
def test_a_proxied_202_with_an_empty_body_is_not_a_read(tiers, capsys, first, body):
    h, state = tiers
    head = response(403, PLAIN_403) if first == 'direct-403' else requests.ConnectTimeout()
    get = getter(head, response(202, body), response())
    if first == 'direct-403':
        assert common.http_get(URL, get=get, source_id='tn-test') is head
    else:
        with pytest.raises(h.ProxyFetchError, match='HTTP 202 at agency.example.gov'):
            common.http_get(URL, get=get, source_id='tn-test')
    assert routes(get) == ['direct', '18888'] and h.take_route('tn-test') is None
    assert lines(capsys)[0].endswith('proxy-datacenter HTTP 202; ended unread')


@pytest.mark.parametrize('first', ['direct-403', 'no-connection'])
def test_a_proxied_202_with_a_body_is_read(tiers, capsys, first):
    h, state = tiers
    head = response(403, PLAIN_403) if first == 'direct-403' else requests.ConnectTimeout()
    get = getter(head, response(202, b'{"status": "queued", "rows": []}'), response())
    got = common.http_get(URL, get=get, source_id='tn-test')
    assert got.status_code == 202 and got.content == b'{"status": "queued", "rows": []}'
    assert routes(get) == ['direct', '18888'] and h.take_route('tn-test') == 'proxy-datacenter'
    assert lines(capsys)[0].endswith('proxy-datacenter HTTP 202 (read)')


# P2-2: a per-run memory of proxies that failed to connect, per host and tier, shared through the broker.
def test_a_second_request_to_a_down_host_makes_no_proxied_tries(tiers, monkeypatch, capsys):
    h, state = tiers
    sleeps = []
    monkeypatch.setattr(h.time, 'sleep', sleeps.append)
    first = getter(*[requests.ConnectTimeout()] * 7)
    with pytest.raises(h.ProxyFetchError, match='timeout at agency.example.gov'):
        common.http_get(URL, get=first)
    assert len(routes(first)) == 7 and sleeps == [2] * 6           # the first request's cost, as built
    for answer in (requests.ConnectTimeout(), response(403, PLAIN_403)):
        later = getter(answer, response(), response())
        if isinstance(answer, Exception):
            with pytest.raises(requests.Timeout):                 # the direct error, as with no proxy at all
                common.http_get(URL + '?page=2', get=later)
        else:
            assert common.http_get(URL, get=later).status_code == 403
        assert routes(later) == ['direct']                       # no proxied try, no pause
    assert sleeps == [2] * 6
    assert lines(capsys) == [LINE + 'no connection (timeout); proxy-datacenter no connection (timeout) x3; '
                             'proxy-isp no connection (timeout) x3; ended unread; '
                             'no proxy connects, not retried again this run']
    other = getter(requests.ConnectTimeout(), response())
    assert common.http_get('https://other.example.gov/x', get=other).status_code == 200   # memory is per host


def test_a_proxy_that_failed_to_connect_is_not_tried_again_for_the_host(tiers):
    h, state = tiers
    first = getter(response(403, PLAIN_403), requests.ConnectTimeout(), response(body=b'read'))
    assert common.http_get(URL, get=first).content == b'read'
    assert routes(first) == ['direct', '18888', '18890']
    later = getter(response(403, PLAIN_403), response(body=b'read'))
    assert common.http_get(URL, get=later).content == b'read'
    assert routes(later) == ['direct', '18890']                  # straight to the proxy that connected
    assert state.unreachable('agency.example.gov') == {'proxy-datacenter': [0]}


def test_a_tier_none_of_whose_proxies_connects_is_skipped(tiers, capsys):
    h, state = tiers
    first = getter(requests.ConnectTimeout(), *[requests.ConnectTimeout()] * 3, response(body=b'read'))
    assert common.http_get(URL, get=first).content == b'read'
    later = getter(requests.ConnectTimeout(), response(body=b'read'))
    assert common.http_get(URL, get=later).content == b'read'
    assert routes(later) == ['direct', '18889']                  # the data-centre tier is skipped
    assert lines(capsys) == [LINE + 'no connection (timeout); proxy-datacenter no connection (timeout) x3; '
                             'proxy-isp HTTP 200 (read)']


def test_a_host_found_unreachable_after_its_line_says_so_once(tiers, capsys):
    h, state = tiers
    first = getter(requests.ConnectTimeout(), *[requests.ConnectTimeout()] * 3, response(body=b'read'))
    common.http_get(URL, get=first)
    second = getter(requests.ConnectTimeout(), *[requests.ConnectTimeout()] * 3)
    with pytest.raises(h.ProxyFetchError):
        common.http_get(URL, get=second)
    assert routes(second) == ['direct', '18889', '18892', '18893']
    third = getter(requests.ConnectTimeout())
    with pytest.raises(requests.Timeout):
        common.http_get(URL, get=third)
    assert lines(capsys) == [LINE + 'no connection (timeout); proxy-datacenter no connection (timeout) x3; '
                             'proxy-isp HTTP 200 (read)',
                             LINE + 'no proxy connects, not retried again this run']


def test_the_connection_memory_is_shared_through_the_broker(tiers):
    from proxy_run import connect, serve
    import tempfile
    from pathlib import Path
    h, state = tiers
    with tempfile.TemporaryDirectory(dir='/tmp') as directory:
        with serve(state, Path(directory) / 'proxy.sock'):
            first, second = (connect(str(Path(directory) / 'proxy.sock')) for _ in range(2))
            assert first.unreachable('agency.example.gov') == {}
            done = [first.no_connection('agency.example.gov', tier, n) for tier in h.TIERS for n in range(3)]
            assert done == [False] * 5 + [True]                  # True once: every proxy of every tier
            assert second.no_connection('agency.example.gov', 'proxy-isp', 2) is False
            assert second.unreachable('agency.example.gov') == {'proxy-datacenter': [0, 1, 2], 'proxy-isp': [0, 1, 2]}
            assert second.no_connection('agency.example.gov', 'proxy-residential', 0) is False
            assert second.no_connection('bad host', 'proxy-isp', 0) is False
            assert second.unreachable('other.example.gov') == {}
            h._state = second
            later = getter(requests.ConnectTimeout(), response())
            with pytest.raises(requests.Timeout):
                common.http_get(URL, get=later)
            assert routes(later) == ['direct']


def test_the_connection_memory_is_bounded(tiers, monkeypatch):
    h, state = tiers
    monkeypatch.setattr(h, 'MAX_HOSTS', 1)
    assert state.no_connection('one.example.gov', 'proxy-isp', 0) is False
    assert state.no_connection('two.example.gov', 'proxy-isp', 0) is False
    assert state.unreachable('one.example.gov') == {'proxy-isp': [0]} and state.unreachable('two.example.gov') == {}


# P3: no second line after a transient broker error; oversized hosts; a bounded announced set.
def test_a_recovered_broker_does_not_print_a_host_twice(tiers, capsys):
    h, state = tiers
    broker = Mock(wraps=state)
    broker.announce.side_effect = [h.ProxyFetchError('proxy service unavailable'), True, True]
    h._state = broker
    for _ in range(3):
        common.http_get(URL, get=getter(response(403, PLAIN_403), response()))
    assert lines(capsys) == [LINE + 'plain 403; proxy-datacenter HTTP 200 (read)']


def test_a_host_longer_than_253_characters_is_not_announced(tiers, capsys):
    h, state = tiers
    host = '.'.join(['a' * 63] * 4) + '.gov'                     # 259 characters
    url = f'https://{host}/reports.csv'
    get = getter(response(403, PLAIN_403, url=url), response(url=url))
    assert common.http_get(url, get=get).status_code == 200
    assert lines(capsys) == []
    assert state.announce(host) is False and state.announce('bad host\n') is False
    assert h._safe_host(host) == '[host]' and h._safe_host('a' * 253) == 'a' * 253


def test_the_announced_set_is_bounded_with_one_line(tiers, monkeypatch, capsys):
    h, state = tiers
    monkeypatch.setattr(h, 'MAX_HOSTS', 2)
    assert [state.announce(f'h{n}.example.gov') for n in range(4)] == [True, True, False, False]
    assert capsys.readouterr().out == 'fallback: 2 hosts reported this run; no line for further hosts\n'


# Re-read 2026-12-06: threads of one process (notification_pages' pool of six) share hosts.
def test_two_threads_failing_to_connect_to_one_host_try_its_proxies_once_in_all(tiers, capsys):
    import threading
    h, state = tiers
    calls, guard = [], threading.Lock()
    entered, second_proxied = threading.Event(), threading.Event()

    def get(url, **kwargs):
        with guard:
            calls.append(kwargs['proxies']['https'].rsplit(':', 1)[-1] if 'proxies' in kwargs else 'direct')
            first_proxied = calls.count('direct') == 1 and len(calls) == 2
        if 'proxies' in kwargs:
            if first_proxied:
                entered.set()
                second_proxied.wait(0.5)   # without the lock the other thread reaches a proxy meanwhile
            else:
                second_proxied.set()
        raise requests.ConnectTimeout()
    get.http_method = 'GET'
    results = {}

    def worker(name):
        try:
            common.http_get(URL, get=get)
        except Exception as error:   # noqa: BLE001
            results[name] = type(error).__name__

    first = threading.Thread(target=worker, args=('first',))
    first.start()
    assert entered.wait(5)
    second = threading.Thread(target=worker, args=('second',))
    second.start()
    first.join(10)
    second.join(10)
    proxied = [c for c in calls if c != 'direct']
    assert sorted(proxied) == ['18888', '18889', '18890', '18891', '18892', '18893']   # each proxy once in all
    assert calls.count('direct') == 2
    assert results == {'first': 'ProxyFetchError', 'second': 'ConnectTimeout'}
    assert len(lines(capsys)) == 1


def test_two_threads_with_the_broker_failing_print_a_host_once(tiers, monkeypatch, capsys):
    import threading
    h, state = tiers

    class Contested(set):
        """Membership checks meet at a barrier: without the reservation lock both threads check before either adds."""
        barrier = threading.Barrier(2, timeout=0.5)

        def __contains__(self, item):
            found = super().__contains__(item)
            try:
                self.barrier.wait()
            except threading.BrokenBarrierError:
                pass
            return found

    monkeypatch.setattr(h, '_announced_here', Contested())
    broker = Mock(wraps=state)
    broker.announce.side_effect = h.ProxyFetchError('proxy service unavailable')

    def report():
        trace = h._Trace('agency.example.gov', 'plain 403')
        trace.finish('ended unread')
        h._report(broker, trace)

    threads = [threading.Thread(target=report) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert lines(capsys) == [LINE + 'plain 403; ended unread']


# ------------------------------------------------------------------ a stall before the request is sent
# Refresh 51370710637: cts.gaepd.org gave the runner no connection, and its data-centre proxy did not answer the CONNECT
# request within the reader's connect timeout. urllib3 called that a read timeout, so the tries ended there on every
# request and the ISP tier was never tried. The stalls below are real ones from local servers on 127.0.0.1.

from test_http_fallback_boundary import stalled, tls_pair  # noqa: E402,F401 (fixture)


def test_a_proxy_that_never_answers_the_connect_request_tries_the_tier_then_the_next(tiers, tls_pair):
    h, state = tiers
    stall = [stalled('proxy never answers the CONNECT request', tls_pair)[0] for _ in range(3)]
    first = getter(requests.ConnectTimeout(), *stall, response(body=b'read'))
    assert common.http_get(URL, get=first, source_id='ga-test').content == b'read'
    assert routes(first) == ['direct', '18888', '18890', '18891', '18889']
    assert h.take_route('ga-test') == 'proxy-isp'
    assert state.unreachable('agency.example.gov') == {'proxy-datacenter': [0, 1, 2]}
    later = getter(requests.ConnectTimeout(), response(body=b'read'))
    assert common.http_get(URL, get=later).content == b'read'
    assert routes(later) == ['direct', '18889']        # the stalled proxies are not tried again in the run


def test_a_handshake_stalled_through_the_tunnel_tries_another_proxy_of_the_tier(tiers, tls_pair):
    h, state = tiers
    get = getter(requests.ConnectTimeout(), stalled('TLS handshake unanswered through the tunnel', tls_pair)[0],
                 response(body=b'read'))
    assert common.http_get(URL, get=get).content == b'read'
    assert routes(get) == ['direct', '18888', '18890']


@pytest.mark.parametrize('phase', ['request unanswered through the tunnel', 'http request unanswered through a proxy'])
def test_a_proxied_request_left_unanswered_after_it_was_sent_ends_the_tries(tiers, tls_pair, phase):
    h, state = tiers
    get = getter(requests.ConnectTimeout(), stalled(phase, tls_pair)[0], response(body=b'read'))
    with pytest.raises(h.ProxyFetchError, match='timeout at agency.example.gov'):
        common.http_get(URL, get=get)
    assert routes(get) == ['direct', '18888']
    assert state.unreachable('agency.example.gov') == {}
    with pytest.raises(h.ProxyFetchError):          # nothing remembered: the next request tries the proxy again
        common.http_get(URL, get=getter(requests.ConnectTimeout(), stalled(phase, tls_pair)[0]))


@pytest.mark.parametrize('phase,falls_back', [('TLS handshake unanswered', True), ('https request unanswered', False)])
def test_a_direct_handshake_that_stalls_goes_to_the_proxies_and_an_unanswered_request_does_not(
        tiers, tls_pair, phase, falls_back):
    get = getter(stalled(phase, tls_pair)[0], response(body=b'read'))
    if falls_back:
        assert common.http_get(URL, get=get).content == b'read'
        assert routes(get) == ['direct', '18888']
    else:
        with pytest.raises(requests.ReadTimeout):
            common.http_get(URL, get=get)
        assert routes(get) == ['direct']
