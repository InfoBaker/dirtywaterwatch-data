"""Synthetic transport tests; no live network or real proxy credentials."""
import io
import json
import socket
from pathlib import Path
from unittest.mock import Mock

import pytest
import requests
from urllib3.exceptions import NewConnectionError

import common
from ingest.generic import csv_json

URL = 'https://agency.example.gov/reports.csv'


def response(code=200, body=b'id\n1\n', headers=None, url=URL):
    r = requests.Response()
    r.status_code, r.url = code, url
    r.headers.update(headers or {})
    r._content = body
    r.raw = Mock()
    stream = io.BytesIO(body)
    r.raw.read.side_effect = lambda n, **kw: stream.read(n)
    return r


# An invented page of the form AWS WAF serves for its CAPTCHA action (the script address and ids are placeholders).
AWS_WAF_CAPTCHA = (b'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Human Verification</title>'
                   b'<script type="text/javascript" src="https://example.token.awswaf.com/example/jsapi.js"></script>'
                   b'<script>window.awsWafCookieDomainList = [];</script></head><body><div id="captcha-container">'
                   b'</div><noscript><h1>JavaScript is disabled</h1>In order to continue, we need to verify that '
                   b"you're not a robot. This requires JavaScript. Enable JavaScript and then reload the page."
                   b'</noscript></body></html>')


@pytest.fixture
def http(monkeypatch, tmp_path):
    import http_fallback as h
    monkeypatch.setenv('WEBSHARE_API', 'synthetic-api-value')
    monkeypatch.delenv('WEBSHARE_SOCKET', raising=False)
    monkeypatch.delenv('GITHUB_ACTIONS', raising=False)
    monkeypatch.setattr(h.time, 'sleep', lambda _: None)
    # hermetic: no host on the residential allow list (its tests give their own) and its state in the test's folder
    monkeypatch.setattr(h, 'RESIDENTIAL_HOSTS', tmp_path / 'no-residential-hosts.json')
    monkeypatch.setattr(h, 'RESIDENTIAL_DIR', tmp_path / 'proxy-residential')
    h._hosts_cache.clear()
    manager = h.ProxyState(limit=300_000_000)
    manager.loaded = True
    manager.proxies = {'proxy-datacenter': 'http://synthetic-user:synthetic-pass@192.0.2.90:18888',
                       'proxy-isp': 'http://synthetic-user:synthetic-pass@192.0.2.91:18889'}
    monkeypatch.setattr(h, '_state', manager)
    h.take_route()
    h.take_barriers()
    # every feed's memory, not only the unscoped one: a route a test left under its source id would outrank a later
    # test's (the residential tier ranks above the ISP tier)
    for memory in (h._route, h._barriers, h._withheld, h._pins):
        memory.set({})
    yield h, manager
    for memory in (h._route, h._barriers, h._withheld, h._pins):   # and none left for the next test file
        memory.set({})


def getter(*answers):
    """A synthetic GET; the transport retries only a getter it knows is a GET (review 2026-11-30, P2-3)."""
    get = Mock(side_effect=answers)
    get.http_method = 'GET'
    return get


def test_direct_datacenter_isp_order_and_meta(http, tmp_path):
    h, state = http
    get = getter(requests.ConnectTimeout(), requests.ConnectTimeout(), response())
    got = common.http_get(URL, get=get, timeout=17)
    assert got.url == URL and got.content == b'id\n1\n'
    assert ['proxies' in c.kwargs for c in get.call_args_list] == [False, True, True]
    assert get.call_args_list[1].kwargs['proxies']['https'] == state.proxies['proxy-datacenter']
    assert get.call_args_list[2].kwargs['proxies']['https'] == state.proxies['proxy-isp']
    path = tmp_path / 'feed.json'
    common.write_events('test', [], meta={'url': URL}, path=path)
    doc = json.loads(path.read_text())
    assert doc['meta'] == {'url': URL, 'fetch_route': 'proxy-isp'}
    assert doc['fetched_at'] == doc['last_ok_at']
    common.write_events('next', [], path=path)
    assert 'fetch_route' not in json.loads(path.read_text())['meta']


@pytest.mark.parametrize('code,body,headers', [
    (403, b'<title>Just a moment...</title>', {}),
    (200, b'ok', {'cf-mitigated': 'challenge'}),
    (202, b'', {'x-amzn-waf-action': 'challenge'}),
    (429, b'<title>CAPTCHA verification</title>', {}),
    (503, b'Please verify you are human', {}),
    # Orrville's and Wooster's archive hosts, 2026-11-29: a verification page that reloads itself
    (200, b'<html><head><title>One moment, please...</title></head><body>Loader Please wait while your request is '
          b'being verified...</body></html>', {}),
    # AWS WAF's CAPTCHA action: HTTP 405 and a "Human Verification" page (rules.ks.gov to GitHub's runner, probe of
    # 2026-12-24: 2,547 bytes), with the action header and without it; a bot check, never a refusal to retry
    (405, AWS_WAF_CAPTCHA, {'x-amzn-waf-action': 'captcha'}),
    (405, AWS_WAF_CAPTCHA, {}),
])
def test_bot_check_stops_all_requests(http, code, body, headers):
    h, state = http
    get = getter(response(code, body, headers))
    with pytest.raises(h.BotCheck, match='bot check at agency.example.gov'):
        common.http_get(URL, get=get)
    assert get.call_count == 1
    with pytest.raises(h.BotCheck):
        common.http_get(URL, get=get)
    assert get.call_count == 1


def test_proxy_bot_check_does_not_try_isp(http):
    h, state = http
    get = getter(requests.ConnectTimeout(), response(202, b'', {'x-amzn-waf-action': 'challenge'}))
    with pytest.raises(h.BotCheck):
        common.http_get(URL, get=get)
    assert get.call_count == 2


@pytest.mark.parametrize('answer', [requests.Timeout('original'), response(403), response(200)])
def test_no_key_is_exact_original_call(http, monkeypatch, answer):
    monkeypatch.delenv('WEBSHARE_API')
    get = getter(answer)
    if isinstance(answer, Exception):
        with pytest.raises(requests.Timeout) as err:
            common.http_get(URL, get=get, timeout=(10, 20))
        assert err.value is answer
    else:
        assert common.http_get(URL, get=get, timeout=(10, 20)) is answer
    get.assert_called_once_with(URL, timeout=(10, 20))


@pytest.mark.parametrize('error', [requests.ConnectionError(socket.gaierror(socket.EAI_NONAME, 'Name or service not known'))])
def test_permanent_dns_does_not_fallback(http, error):
    get = getter(error)
    with pytest.raises(type(error)):
        common.http_get(URL, get=get)
    assert get.call_count == 1


def test_temporary_dns_falls_back(http):
    get = getter(requests.ConnectionError(socket.gaierror(socket.EAI_AGAIN, 'Temporary failure')), response())
    assert common.http_get(URL, get=get).status_code == 200
    assert get.call_count == 2


@pytest.mark.parametrize('status', [400, 401, 404, 500, 502, 522])
def test_other_status_is_not_retried(http, status):
    get = getter(response(status))
    assert common.http_get(URL, get=get).status_code == status
    assert get.call_count == 1


def test_cap_bounds_body_and_stops_further_proxy_attempts(http, capsys):
    h, state = http
    state.limit = 4
    get = getter(requests.ConnectTimeout(), response(body=b'1234567890'))
    with pytest.raises(h.ProxyFetchError, match='proxy byte cap'):
        common.http_get(URL, get=get)
    assert state.used == 4
    get2 = getter(requests.ConnectTimeout())
    with pytest.raises(requests.Timeout):
        common.http_get(URL, get=get2)
    assert get2.call_count == 1
    assert capsys.readouterr().out.count('proxy byte cap reached') == 1


def test_proxy_errors_are_reduced_before_feed_and_log(http, tmp_path):
    h, state = http
    secret_error = ('HTTPSConnectionPool(host=\'192.0.2.90\', port=18888): '
                    'connection refused http://synthetic-user:synthetic-pass@192.0.2.90:18888/private')
    get = getter(requests.ConnectTimeout(), requests.exceptions.ProxyError(NewConnectionError(None, secret_error)),
                 requests.exceptions.ProxyError(NewConnectionError(None, secret_error)))
    with pytest.raises(h.ProxyFetchError) as err:
        common.http_get(URL, get=get)
    path = tmp_path / 'failed.json'
    text = common.error_text(err.value)
    common.write_events('x', [], ok=False, error=text, meta={'errors': [text]}, path=path)
    output = path.read_text() + text + common.safe_traceback(err.value)
    for secret in ('synthetic-user', 'synthetic-pass', '192.0.2.90', '18888', '/private'):
        assert secret not in output
    assert 'refused' in text


def test_generic_csv_uses_shared_transport(http):
    sess = Mock()
    sess.get = getter(requests.ConnectionError(NewConnectionError(None, 'connection refused')), response())
    got = csv_json.fetch({'platform': 'csv', 'url': URL}, sess)
    assert csv_json.parse({'platform': 'csv'}, got.content) == [{'id': '1'}]
    assert http[0].take_route() == 'proxy-datacenter'


def test_discovery_filters_active_plans_and_caches(http, monkeypatch):
    h, _ = http
    calls = []
    def api(url, **kwargs):
        calls.append((url, kwargs))
        if 'subscription' in url:
            return response(body=json.dumps({'results': [
                {'id': 1, 'status': 'active', 'proxy_subtype': 'default'},
                {'id': 2, 'status': 'active', 'proxy_subtype': 'isp'},
                {'id': 3, 'status': 'active', 'proxy_subtype': 'residential'},
                {'id': 4, 'status': 'cancelled', 'proxy_subtype': 'isp'},
                {'id': 5, 'status': 'active', 'proxy_subtype': 'datacenter_and_isp'},
            ], 'next': None}).encode())
        return response(body=json.dumps({'results': [{'proxy_address': '192.0.2.92', 'port': 18080,
            'username': 'synthetic-user', 'password': 'synthetic-pass', 'valid': True}], 'next': None}).encode())
    monkeypatch.setattr(h.requests, 'get', api)
    state = h.ProxyState()
    assert state.proxy('proxy-datacenter') and state.proxy('proxy-isp')
    assert state.proxy('proxy-datacenter')
    # 2026-12-06: the residential plan is the third tier (allow-listed hosts only), listed in backbone mode, one entry
    assert len(calls) == 4
    assert {c[1]['params']['plan_id'] for c in calls[1:]} == {1, 2, 3}
    assert [c[1]['params'] for c in calls[1:] if c[1]['params']['plan_id'] == 3] == [
        {'mode': 'backbone', 'plan_id': 3, 'page': 1, 'page_size': 1}]
    assert state.residential_login == ('synthetic', 'synthetic-pass')
    assert all(c[1]['headers']['Authorization'] == 'Token synthetic-api-value' for c in calls)


def test_mask_commands_survive_log_filter(http, monkeypatch, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location('proxy_log_redact', common.ROOT / 'scripts/log_redact.py')
    log = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(log)
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    http[0].mask_secret('synthetic:%value\nsecond-line')
    output = capsys.readouterr().out
    assert output == '::add-mask::synthetic:%25value%0Asecond-line\n'
    assert log.redact_line(output.encode()) == output.encode()
    assert log.redact_line(b'Authorization: Token synthetic-api-value\n') == b'Authorization: Token [redacted]\n'
    assert b'192.0.2.90' not in log.redact_line(b'ProxyError at http://user:pass@192.0.2.90:18888\n')


def test_redirect_bodies_count_toward_cap(http):
    h, state = http
    state.limit = 8
    get = getter(requests.ConnectTimeout(), response(302, b'1234', {'Location': '/next'}),
                 response(200, b'567890'))
    with pytest.raises(h.ProxyFetchError, match='proxy byte cap'):
        common.http_get(URL, get=get)
    assert state.used == 8
    assert get.call_count == 3


def test_discovery_pagination_never_sends_token_to_other_host(http, monkeypatch):
    h, _ = http
    calls = []
    def api(url, **kw):
        calls.append(url)
        return response(body=json.dumps({'results': [], 'next': 'https://elsewhere.invalid/steal'}).encode())
    monkeypatch.setattr(h.requests, 'get', api)
    state = h.ProxyState()
    assert state.proxy('proxy-isp') is None
    assert state.proxy('proxy-isp') is None
    assert len(calls) == 1


def test_plain_agency_page_with_recaptcha_widget_is_not_a_challenge(http):
    get = getter(response(body=b'<title>Agency reports</title><script src="recaptcha/api.js"></script>'))
    assert common.http_get(URL, get=get).status_code == 200
    assert get.call_count == 1


def test_discovery_failure_remains_cached_and_direct_error_survives(http, monkeypatch, capsys):
    h, _ = http
    api = Mock(side_effect=requests.ConnectionError('synthetic-api-value private-proxy-address'))
    monkeypatch.setattr(h.requests, 'get', api)
    monkeypatch.setattr(h, '_state', h.ProxyState())
    for _ in range(2):
        with pytest.raises(requests.Timeout):
            common.http_get(URL, get=getter(requests.ConnectTimeout()))
    assert api.call_count == 1
    out = capsys.readouterr().out
    assert 'synthetic-api-value' not in out and 'private-proxy-address' not in out


def test_generic_runner_writes_route_and_citation(http, monkeypatch, tmp_path):
    from ingest.generic import runner
    block = {'platform': 'csv', 'url': URL, 'live': True, 'safe_fields': ['id'],
             'record': {'source_record_id': 'id', 'event_type': {'const': 'sso'}, 'source_url': {'const': URL}}}
    monkeypatch.setattr(runner, 'load_source', lambda *args: ({'id': 'test'}, block))
    monkeypatch.setattr(runner, 'STATE_DIR', tmp_path / 'state')
    monkeypatch.setattr(runner, 'ROOT', tmp_path)
    monkeypatch.setattr(runner, 'save_raw', lambda *args: tmp_path / 'raw.json')
    sess = Mock()
    sess.get = getter(requests.ConnectTimeout(), response())
    monkeypatch.setattr(runner, 'session', lambda _: sess)
    out = tmp_path / 'events.json'
    assert runner.run('test', out=str(out)) == 0
    doc = json.loads(out.read_text())
    assert doc['meta']['fetch_route'] == 'proxy-datacenter'
    assert doc['records'][0]['source_url'] == URL
    assert doc['records'][0]['fetched_at']


def test_broker_shares_cache_cap_and_barriers_between_clients(http):
    from proxy_run import serve, connect
    h, state = http
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory(dir='/tmp') as directory:
        _check_broker(state, serve, connect, Path(directory))


def _check_broker(state, serve, connect, tmp_path):
    with serve(state, tmp_path / 'proxy.sock'):
        first, second = connect(str(tmp_path / 'proxy.sock')), connect(str(tmp_path / 'proxy.sock'))
        assert first.proxy('proxy-isp') == second.proxy('proxy-isp')
        state.limit = 9
        assert first.claim(6) == 6
        assert second.claim(6) == 3
        assert not second.available()
        first.barrier('agency.example.gov', True)
        assert second.barrier('agency.example.gov')
    assert not (tmp_path / 'proxy.sock').exists()


def test_unwrapped_proxy_exception_has_no_proxy_host_in_common_error_path():
    error = requests.exceptions.ProxyError(
        "HTTPSConnectionPool(host='192.0.2.90', port=18888): connection refused "
        "http://synthetic-user:synthetic-pass@192.0.2.90:18888/private")
    assert common.error_text(error) == 'ProxyError: refused'


def test_generic_bounded_errors_still_name_bot_barrier(http, monkeypatch, tmp_path):
    from ingest.generic import runner
    block = {'platform': 'csv', 'url': URL, 'live': True, 'bounded_errors': True, 'safe_fields': ['id'],
             'record': {'source_record_id': 'id'}}
    monkeypatch.setattr(runner, 'load_source', lambda *args: ({'id': 'test'}, block))
    sess = Mock()
    sess.get = getter(response(202, b'', {'x-amzn-waf-action': 'challenge'}))
    monkeypatch.setattr(runner, 'session', lambda _: sess)
    out = tmp_path / 'barrier.json'
    assert runner.run('test', out=str(out)) == 1
    assert 'bot check at agency.example.gov' in json.loads(out.read_text())['error']


def test_all_loaded_credentials_get_masked_and_masks_redact_later_lines(http, monkeypatch, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location('mask_filter', common.ROOT / 'scripts/log_redact.py')
    log = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(log)
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    h, _ = http
    rows = [{'proxy_address': f'192.0.2.{n}', 'port': 18080+n, 'username': f'synthetic-user-{n}',
             'password': f'synthetic-pass-{n}', 'valid': True} for n in (21, 22)]
    replies = [response(body=json.dumps({'results': [{'id': 1, 'status': 'active', 'proxy_subtype': 'isp'}]}).encode()),
               response(body=json.dumps({'results': rows}).encode())]
    monkeypatch.setattr(h.requests, 'get', getter(*replies))
    assert h.ProxyState().proxy('proxy-isp')
    masks = capsys.readouterr().out
    for row in rows:
        for name in ('proxy_address', 'port', 'username', 'password'):
            assert f'::add-mask::{row[name]}\n' in masks
    for line in masks.splitlines(keepends=True):
        assert log.redact_line(line.encode()) == line.encode()
    later = log.redact_line(b'connection refused at 192.0.2.21 port 18101 synthetic-user-21\n')
    assert b'192.0.2.21' not in later and b'18101' not in later and b'synthetic-user-21' not in later


def test_interleaved_feeds_keep_their_own_route(http, tmp_path):
    common.http_get(URL, source_id='swim', get=getter(requests.ConnectTimeout(), response()))
    common.http_get(URL, source_id='beach', get=getter(requests.ConnectTimeout(), requests.ConnectTimeout(), response()))
    beach, swim, unrelated = (tmp_path / name for name in ('beach.json', 'swim.json', 'other.json'))
    common.write_events('beach', [], path=beach)
    common.write_events('other', [], path=unrelated)
    common.write_events('swim', [], path=swim)
    assert json.loads(beach.read_text())['meta']['fetch_route'] == 'proxy-isp'
    assert json.loads(swim.read_text())['meta']['fetch_route'] == 'proxy-datacenter'
    assert 'fetch_route' not in json.loads(unrelated.read_text())['meta']


def test_proxy_404_preserves_paging_end_and_safe_raise(http):
    h, _ = http
    got = common.http_get(URL, get=getter(requests.ConnectTimeout(), response(404)))
    assert got.status_code == 404  # feeds may stop paging on 404 rather than fail the feed
    with pytest.raises(h.ProxyFetchError, match='HTTP 404 at agency.example.gov'):
        got.raise_for_status()


@pytest.mark.parametrize('body', [b'Just a moment...', b'Incapsula incident ID: synthetic',
                                  b'<iframe src="/_Incapsula_Resource"></iframe>'])
def test_other_known_browser_checks_stop_before_proxy(http, body):
    h, _ = http
    get = getter(response(403, body))
    with pytest.raises(h.BotCheck):
        common.http_get(URL, get=get)
    assert get.call_count == 1


def test_dead_broker_does_not_stop_direct_reads(http):
    h, _ = http
    broken = Mock()
    broken.barrier.side_effect = h.ProxyFetchError('proxy service unavailable')
    h._state = broken
    get = getter(response())
    assert common.http_get(URL, get=get).status_code == 200
    assert get.call_count == 1


def test_requests_redirect_body_is_capped_before_requests_can_consume_it(monkeypatch, http):
    from urllib3.response import HTTPResponse
    h, state = http
    state.limit = 4
    calls = []
    class Adapter(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):
            calls.append(request.url)
            if len(calls) == 1:
                raise requests.ConnectTimeout()
            r = requests.Response()
            r.status_code, r.url, r.request = 302, request.url, request
            r.headers.update({'Location': '/next', 'Content-Length': '10'})
            r.raw = HTTPResponse(body=io.BytesIO(b'1234567890'), preload_content=False,
                                 headers={'Content-Length': '10'})
            return r
        def close(self):
            pass
    sess = requests.Session()
    adapter = Adapter()
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    with pytest.raises(h.ProxyFetchError, match='proxy byte cap'):
        common.http_get(URL, get=sess.get)
    assert state.used == 4 and len(calls) == 2


@pytest.mark.parametrize('status', [403, 407])
def test_connect_refusal_has_http_kind_without_credentials(http, status):
    h, _ = http
    error = requests.exceptions.ProxyError(
        f'Tunnel connection failed: {status} at http://synthetic-user:synthetic-pass@192.0.2.90:18888')
    answers = [requests.ConnectTimeout(), error]
    get = getter(*answers)
    with pytest.raises(h.ProxyFetchError, match=f'HTTP {status} at agency.example.gov'):
        common.http_get(URL, get=get)
    assert get.call_count == 2


@pytest.mark.parametrize('cross_host', [False, True])
def test_requests_redirects_preserve_cookie_and_auth_rules_and_count_bodies(monkeypatch, http, cross_host):
    from email.message import Message
    from types import SimpleNamespace
    from urllib3.response import HTTPResponse
    h, state = http
    sent = []
    destination = 'https://other.example.gov/next' if cross_host else '/next'
    class Adapter(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):
            sent.append(request)
            if len(sent) == 1:
                raise requests.ConnectTimeout()
            redirect = len(sent) == 2
            data = b'go' if redirect else b'OK'
            headers = {'Content-Length': '2'}
            if redirect:
                headers.update({'Location': destination, 'Set-Cookie': 'sid=synthetic-session; Path=/'})
            r = requests.Response()
            r.status_code, r.url, r.request = 302 if redirect else 200, request.url, request
            r.headers.update(headers)
            msg = Message()
            for name, value in headers.items():
                msg[name] = value
            r.raw = HTTPResponse(body=io.BytesIO(data), preload_content=False, headers=headers,
                                 original_response=SimpleNamespace(msg=msg, isclosed=lambda: True))
            return r
        def close(self):
            pass
    sess = requests.Session()
    sess.auth = ('synthetic-agency-user', 'synthetic-agency-pass')
    adapter = Adapter()
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    got = common.http_get(URL, get=sess.get, params={'page': 1})
    assert got.content == b'OK' and len(got.history) == 1
    assert state.used == 4
    assert sent[1].url.endswith('?page=1') and sent[2].url.endswith('/next')
    assert ('Cookie' in sent[2].headers) is (not cross_host)     # the origin's own cookie from this attempt
    assert 'Authorization' not in sent[1].headers and 'Authorization' not in sent[2].headers   # never the caller's


def test_gzipped_proxy_body_is_decoded_and_budgeted(http):
    import gzip
    from urllib3.response import HTTPResponse
    h, state = http
    data = b'id\n1\n'
    compressed = gzip.compress(data)
    r = response(headers={'Content-Encoding': 'gzip', 'Content-Length': str(len(compressed))})
    r.raw = HTTPResponse(body=io.BytesIO(compressed), preload_content=False, headers=r.headers)
    assert common.http_get(URL, get=getter(requests.ConnectTimeout(), r)).content == data
    assert state.used == len(data)


def test_direct_redirect_challenge_stops_before_following_location(monkeypatch, http):
    from urllib3.response import HTTPResponse
    h, _ = http
    calls = []
    class Adapter(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):
            calls.append(request.url)
            r = requests.Response()
            r.status_code, r.url, r.request = 302, request.url, request
            r.headers.update({'cf-mitigated': 'challenge', 'Location': '/next'})
            r.raw = HTTPResponse(body=io.BytesIO(b''), preload_content=False)
            return r
        def close(self):
            pass
    sess = requests.Session()
    adapter = Adapter()
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    with pytest.raises(h.BotCheck):
        common.http_get(URL, get=sess.get)
    assert len(calls) == 1


def test_terminal_proxy_http_error_exposes_status_but_no_provider_payload(http, tmp_path):
    bad = response(404, b'synthetic-pass at 192.0.2.90:18888', {'X-Proxy-Address': '192.0.2.90'})
    bad.reason = 'synthetic-user'
    got = common.http_get(URL, get=getter(requests.ConnectTimeout(), bad))
    assert got.status_code == 404
    path = tmp_path / 'error.json'
    common.write_events('x', [], ok=False, error=f'download: {got.text}', path=path)
    for value in ('synthetic-user', 'synthetic-pass', '192.0.2.90', '18888'):
        assert value not in path.read_text() + got.text + str(dict(got.headers)) + str(got.reason)


def test_legacy_reader_cannot_lose_bot_barrier_when_it_collapses_errors(http, tmp_path):
    h, _ = http
    with pytest.raises(h.BotCheck):
        common.http_get(URL, get=getter(response(202, b'', {'x-amzn-waf-action': 'challenge'})))
    out = tmp_path / 'feed.json'
    common.write_events('x', [], ok=False, error='all requests failed', path=out)
    assert 'bot check at agency.example.gov' in json.loads(out.read_text())['error']


USERINFO = [':synthetic-password', 'synthetic-user:', ':', '', 'synthetic-user']


@pytest.mark.parametrize('userinfo', USERINFO)
@pytest.mark.parametrize('configured,proxy', [(False, False), (True, False), (True, True)])
def test_userinfo_redirect_never_reaches_request_or_notification_snapshot(
        http, monkeypatch, userinfo, proxy, configured):
    from ingest import notification_pages as pages
    from urllib3.response import HTTPResponse
    if not configured:
        monkeypatch.delenv('WEBSHARE_API')
    calls = []
    destination = f'https://{userinfo}@agency.example.gov/next'

    class Adapter(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):
            calls.append(request.url)
            if proxy and len(calls) == 1:
                raise requests.ConnectTimeout()
            redirect = len(calls) == (2 if proxy else 1)
            r = requests.Response()
            r.status_code, r.url, r.request = 302 if redirect else 200, request.url, request
            r.headers['Content-Length'] = '2'
            if redirect:
                r.headers['Location'] = destination
            r.raw = HTTPResponse(body=io.BytesIO(b'OK'), preload_content=False,
                                 headers={'Content-Length': '2'})
            return r

        def close(self):
            pass

    with requests.Session() as session:
        adapter = Adapter()
        monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
        monkeypatch.setattr(requests, 'get', session.get)
        result = pages.fetch(URL)
    snap, _ = pages.observe(None, result, [], [])
    assert len(calls) == (2 if proxy else 1)
    assert not result['ok']
    assert 'final_url' not in result and 'last_ok' not in snap
    assert destination not in json.dumps([result, snap], default=str)
    assert 'synthetic-password' not in json.dumps([result, snap], default=str)


@pytest.mark.parametrize('userinfo', USERINFO)
@pytest.mark.parametrize('configured', [False, True])
def test_initial_userinfo_rejected_before_getter(http, monkeypatch, userinfo, configured):
    h, _ = http
    if not configured:
        monkeypatch.delenv('WEBSHARE_API')
    get = getter(response())
    with pytest.raises(h.ProxyFetchError):
        common.http_get(f'https://{userinfo}@agency.example.gov/start', get=get)
    get.assert_not_called()


@pytest.mark.parametrize('userinfo', USERINFO)
def test_injectable_proxy_redirect_rejects_all_userinfo(http, userinfo):
    h, _ = http
    get = getter(requests.ConnectTimeout(), response(302, headers={
        'Location': f'https://{userinfo}@agency.example.gov/next'}), response())
    with pytest.raises(h.ProxyFetchError):
        common.http_get(URL, get=get)
    assert get.call_count == 2


def test_response_userinfo_cannot_escape_injected_getter(http):
    h, _ = http
    get = getter(response(url='https://:synthetic-password@agency.example.gov/next'))
    with pytest.raises(h.ProxyFetchError):
        common.http_get(URL, get=get)


@pytest.mark.parametrize('userinfo', USERINFO)
def test_notification_rejects_userinfo_before_any_snapshot_storage(http, monkeypatch, tmp_path, userinfo):
    from ingest import notification_pages as pages
    from test_notification_pages import chan
    h, _ = http
    unsafe = f'https://{userinfo}@agency.example.gov/next'
    fetcher = Mock(return_value={'at': '2026-11-28T12:00:00Z', 'ok': False, 'body': b''})
    writer = Mock()
    monkeypatch.setattr(pages, 'write_json', writer)
    with pytest.raises(h.ProxyFetchError):
        pages.run([chan(urls=[unsafe])], fetcher=fetcher, store=tmp_path)
    fetcher.assert_not_called()
    writer.assert_not_called()


@pytest.mark.parametrize('userinfo', USERINFO)
def test_notification_observe_rejects_userinfo_before_storage(http, userinfo):
    from ingest import notification_pages as pages
    h, _ = http
    unsafe = f'https://{userinfo}@agency.example.gov/next'
    result = {'at': '2026-11-28T12:00:00Z', 'ok': True, 'http_status': 200, 'final_url': unsafe}
    with pytest.raises(h.ProxyFetchError):
        pages.observe(None, result, [], [])


CHALLENGE_FIXTURES = Path(__file__).parent / 'fixtures' / 'http_challenges'


@pytest.mark.parametrize('fixture', sorted(p.name for p in CHALLENGE_FIXTURES.glob('gate-*.html')))
def test_challenge_gate_fixture_stops_before_proxy_discovery(http, monkeypatch, fixture):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    get = getter(response(403, (CHALLENGE_FIXTURES / fixture).read_bytes()), response())
    with pytest.raises(h.BotCheck, match='bot check at agency.example.gov'):
        common.http_get(URL, get=get, source_id='gate')
    assert get.call_count == 1
    discover.assert_not_called()
    assert state.barrier('agency.example.gov')
    assert h.take_barriers('gate') == ['bot check at agency.example.gov']
    with pytest.raises(h.BotCheck):
        common.http_get(URL, get=get, source_id='gate')
    assert get.call_count == 1
    h.take_barriers('gate')


@pytest.mark.parametrize('fixture', sorted(p.name for p in CHALLENGE_FIXTURES.glob('agency-*.html')))
def test_agency_contact_captcha_fixture_is_readable(http, fixture):
    h, state = http
    body = (CHALLENGE_FIXTURES / fixture).read_bytes()
    get = getter(response(body=body))
    assert common.http_get(URL, get=get).content == body
    assert get.call_count == 1
    assert not state.barrier('agency.example.gov')
    assert h.take_barriers() == []


def test_proxy_contact_form_is_not_mistaken_for_gate_mid_stream(http):
    h, state = http
    body = (b'<html><title>Agency reports</title><main><form><div class="g-recaptcha"></div><!--'
            + b' ' * (h.CHUNK * 2)
            + b'--><label>Message<textarea name="message"></textarea></label></form></main></html>')
    get = getter(requests.ConnectTimeout(), response(body=body))
    assert common.http_get(URL, get=get).content == body
    assert not state.barrier('agency.example.gov')


@pytest.mark.parametrize('script', [b'/cdn-cgi/challenge-platform/scripts/jsd/main.js',
                                    b'/_Incapsula_Resource?SWJIYLWA=synthetic'])
@pytest.mark.parametrize('first', ['direct', 'proxy'])
def test_protection_script_on_a_long_page_is_not_a_gate_mid_stream(http, script, first):
    # Run 46224585867: the script tag sits in the head of every page the service serves; the page's text comes later.
    h, state = http
    body = (b'<html><head><title>Overflow reports</title><script src="' + script + b'"></script></head><body><!--'
            + b' ' * (h.CHUNK * 2) + b'--><main>' + b'<p>Overflow at outfall 003 to the river, start and end times listed.</p>' * 10
            + b'</main></body></html>')
    answers = [response(body=body)] if first == 'direct' else [requests.ConnectTimeout(), response(body=body)]
    get = getter(*answers)
    assert common.http_get(URL, get=get).content == body
    assert not state.barrier('agency.example.gov')
    assert h.take_barriers() == []


@pytest.mark.parametrize('script', [b'/cdn-cgi/challenge-platform/scripts/jsd/main.js',
                                    b'/_Incapsula_Resource?SWJIYLWA=synthetic'])
def test_protection_script_on_a_sparse_ordinary_page_is_not_a_gate(http, script):
    # Review 2026-11-29: a short page is not a challenge because its protection service adds a script to it.
    h, state = http
    body = (b'<html><head><title>Alerts</title><script src="' + script + b'"></script></head><body>'
            b'<h1>Water quality alerts</h1><a href="/advisories">View current advisories and sampling locations</a>'
            b'</body></html>')
    get = getter(response(body=body))
    assert common.http_get(URL, get=get).content == body
    assert not state.barrier('agency.example.gov')


@pytest.mark.parametrize('first', ['direct', 'proxy'])
@pytest.mark.parametrize('code', [200, 403])
def test_incapsula_interstitial_is_a_gate_at_any_size(http, first, code):
    # Review 2026-11-29: an interstitial with a large inline payload before its iframe is still a gate.
    h, state = http
    body = (b'<html><head><script src="/_Incapsula_Resource?SWJIYLWA=x"></script><style>'
            + b'.x{margin:0}' * 20000 + b'</style></head><body><iframe id="main-iframe" '
            b'src="/_Incapsula_Resource?CWUDNSAI=x" width="100%" height="100%"></iframe></body></html>')
    assert len(body) > 131072
    answers = [response(code, body)] if first == 'direct' else [requests.ConnectTimeout(), response(code, body)]
    with pytest.raises(h.BotCheck, match='bot check at agency.example.gov'):
        common.http_get(URL, get=getter(*answers))
    assert state.barrier('agency.example.gov')


@pytest.mark.parametrize('routes,expected_route,barrier', [
    (['datacenter'], 'proxy-datacenter', False),
    (['isp', 'datacenter'], 'proxy-isp', False),
    (['barrier'], None, True),
    (['datacenter', 'barrier', 'direct'], 'proxy-datacenter', True),
    (['direct'], None, False),
])
def test_notification_threads_aggregate_transport_into_main_feed(
        http, monkeypatch, tmp_path, routes, expected_route, barrier):
    from ingest import notification_pages as pages
    from test_notification_pages import chan
    h, _ = http
    channels = [chan(id=f'nj-thread-{i}', urls=[f'https://{route}.example.gov/reports'])
                for i, route in enumerate(routes)]

    def transport(url, **kwargs):
        if 'barrier.' in url:
            return response(403, b'<title>Human verification</title>', url=url)
        if 'direct.' in url:
            return response(body=b'<p>Agency reports</p>', url=url)
        if 'proxies' not in kwargs:
            raise requests.ConnectTimeout()
        if 'isp.' in url and kwargs['proxies']['https'].endswith(':18888'):
            raise requests.ConnectTimeout()
        return response(body=b'<p>Agency reports</p>', url=url)

    monkeypatch.setattr(requests, 'get', transport)
    monkeypatch.setattr(pages, 'load_register', lambda _: {'channels': channels})
    monkeypatch.setattr(pages, 'validate_layout', lambda *args: [])
    monkeypatch.setattr(pages, 'validate_register', lambda *args: [])
    run = pages.run
    monkeypatch.setattr(pages, 'run', lambda rows, **kwargs: run(
        rows, store=tmp_path / 'store', save=False, **kwargs))
    documents = []
    monkeypatch.setattr(common, 'write_json', lambda path, doc: documents.append(doc))
    monkeypatch.setattr(pages, 'write_events', lambda source, records, **kwargs: common.write_events(
        source, records, path=tmp_path / 'feed.json', **kwargs))
    assert pages.main([]) == 0
    doc = documents[-1]
    assert doc['meta'].get('fetch_route') == expected_route
    assert ('bot check at barrier.example.gov' in (doc.get('error') or '')) is barrier
    assert doc['meta']['fetched'] == len(routes)
    assert doc['meta']['reachable'] == len(routes) - routes.count('barrier')
    common.write_events('unrelated', [], path=tmp_path / 'unrelated.json')
    assert 'fetch_route' not in documents[-1]['meta']
    assert not documents[-1].get('error')
    assert h.take_route(pages.SOURCE_ID) is None
    assert h.take_barriers(pages.SOURCE_ID) == []


# Decision 66 (2026-11-30): a plain HTTP 403 answer is retried through the eligible proxy tiers in order; a bot check
# never is. Runner probe 46329861323 (2026-11-30): www.tn.gov and dataviewers.tdec.tn.gov answered this 118-byte
# refusal (AWS load balancer) on every address.
PLAIN_403 = (b'<html>\r\n<head><title>403 Forbidden</title></head>\r\n<body>\r\n'
             b'<center><h1>403 Forbidden</h1></center>\r\n</body>\r\n</html>\r\n')
LEAKS = ('synthetic-user', 'synthetic-pass', '192.0.2.90', '192.0.2.91', '18888', '18889')


def routes(get):
    """Which route each call took: direct, or the port of the proxy it was sent through."""
    return [c.kwargs['proxies']['https'].rsplit(':', 1)[-1] if 'proxies' in c.kwargs else 'direct'
            for c in get.call_args_list]


def test_plain_403_is_retried_through_datacenter_and_the_route_is_kept(http, tmp_path):
    h, state = http
    assert len(PLAIN_403) == 118
    get = getter(response(403, PLAIN_403), response())
    got = common.http_get(URL, get=get, source_id='tn-test', timeout=17, headers={'User-Agent': 'synthetic-agent'})
    assert got.status_code == 200 and got.content == b'id\n1\n'
    assert routes(get) == ['direct', '18888']
    assert get.call_args_list[1].kwargs['timeout'] == 17
    assert get.call_args_list[1].kwargs['headers'] == {'User-Agent': 'synthetic-agent'}
    assert state.used == len(b'id\n1\n')            # the shared budget counts the retry
    assert not state.barrier('agency.example.gov')
    path = tmp_path / 'feed.json'
    common.write_events('tn-test', [], meta={'url': URL}, path=path)
    doc = json.loads(path.read_text())
    assert doc['meta'] == {'url': URL, 'fetch_route': 'proxy-datacenter'} and not doc.get('error')


def test_plain_403_from_datacenter_moves_on_to_isp(http):
    h, state = http
    get = getter(response(403, PLAIN_403), response(403, PLAIN_403), response())
    assert common.http_get(URL, get=get, source_id='tn-test').content == b'id\n1\n'
    assert routes(get) == ['direct', '18888', '18889']
    assert h.take_route('tn-test') == 'proxy-isp'
    assert state.used == len(PLAIN_403) + len(b'id\n1\n')


def test_403_on_every_tier_returns_the_direct_refusal_without_provider_text(http, tmp_path, capsys):
    h, state = http
    leak = ' '.join(LEAKS).encode()
    direct = response(403, PLAIN_403, {'Content-Type': 'text/html'})
    datacenter = response(403, leak, {'X-Diagnostic': '192.0.2.90:18888'})
    isp = response(403, leak, {'X-Diagnostic': '192.0.2.91:18889'})
    isp.reason = 'synthetic-pass'
    get = getter(direct, datacenter, isp)
    got = common.http_get(URL, get=get, source_id='tn-test')
    assert got is direct                           # what a direct 403 gives the caller today
    assert got.status_code == 403 and got.content == PLAIN_403 and got.url == URL
    assert routes(get) == ['direct', '18888', '18889']
    with pytest.raises(requests.HTTPError) as err:
        got.raise_for_status()
    text = common.error_text(err.value)
    assert text == 'HTTPError: HTTP 403 at agency.example.gov'
    path = tmp_path / 'feed.json'
    common.write_events('tn-test', [], ok=False, error=text, path=path)
    doc = json.loads(path.read_text())
    assert 'fetch_route' not in doc['meta'] and doc['error'] == text
    assert not state.barrier('agency.example.gov') and h.take_barriers('tn-test') == []
    output = (path.read_text() + text + got.text + str(dict(got.headers)) + str(got.reason)
              + capsys.readouterr().out)
    for secret in LEAKS:
        assert secret not in output


SECRET_ERROR = ("HTTPSConnectionPool(host='192.0.2.90', port=18888): connection refused "
                "http://synthetic-user:synthetic-pass@192.0.2.90:18888/private")


@pytest.mark.parametrize('failures,tiers', [
    ([requests.ConnectTimeout(), requests.ConnectTimeout()], ['18888', '18889']),
    ([requests.exceptions.ProxyError(NewConnectionError(None, SECRET_ERROR))] * 2, ['18888', '18889']),
    # no proof of a connection-phase failure: the next tier is not tried, as after a direct connection failure
    ([requests.ReadTimeout(SECRET_ERROR)], ['18888']),
    ([requests.ConnectTimeout(), requests.exceptions.ProxyError('Tunnel connection failed: 403 ' + SECRET_ERROR)],
     ['18888', '18889']),
])
def test_403_then_failing_tiers_returns_the_direct_refusal(http, tmp_path, capsys, failures, tiers):
    h, state = http
    direct = response(403, PLAIN_403)
    get = getter(direct, *failures)
    got = common.http_get(URL, get=get, source_id='tn-test')
    assert got is direct and got.status_code == 403
    assert routes(get) == ['direct', *tiers]
    path = tmp_path / 'feed.json'
    common.write_events('tn-test', [], ok=False, error=f'HTTP {got.status_code}', path=path)
    output = path.read_text() + got.text + capsys.readouterr().out
    for secret in LEAKS + ('/private',):
        assert secret not in output
    assert 'fetch_route' not in json.loads(path.read_text())['meta']


@pytest.mark.parametrize('status', [404, 410, 429, 500, 502, 503])
def test_403_then_another_proxy_refusal_keeps_the_direct_refusal(http, status):
    # Only a plain 403 moves on; any other refusal through a proxy ends the retry and the caller sees today's 403.
    h, _ = http
    direct = response(403, PLAIN_403)
    get = getter(direct, response(status, b'synthetic-pass at 192.0.2.90', {'Location': '/next'}), response())
    got = common.http_get(URL, get=get, source_id='tn-test', allow_redirects=False)
    assert got is direct
    assert routes(get) == ['direct', '18888']
    assert h.take_route('tn-test') is None


@pytest.mark.parametrize('answer', [
    lambda: response(403, b'<title>Just a moment...</title>'),
    lambda: response(202, b'', {'x-amzn-waf-action': 'challenge'}),
    lambda: response(403, b'<iframe src="/_Incapsula_Resource?CWUDNSAI=x"></iframe>'),
    lambda: response(200, b'<html><head><title>One moment, please...</title></head><body>Please wait while your '
                          b'request is being verified...</body></html>'),
])
def test_proxy_bot_check_after_a_plain_403_returns_the_refusal_and_notes_it(http, tmp_path, answer):
    # Never worse than before decision 66: the caller gets the direct 403, the challenge is a barrier note, and the
    # host's direct reads go on (a reader's own browser-agent retry or backoff still runs).
    h, state = http
    direct = response(403, PLAIN_403)
    get = getter(direct, answer(), response())
    assert common.http_get(URL, get=get, source_id='tn-test') is direct
    assert routes(get) == ['direct', '18888']     # the ISP tier is never asked
    assert not state.barrier('agency.example.gov')
    path = tmp_path / 'feed.json'
    common.write_events('tn-test', [], ok=False, error='HTTPError: HTTP 403 at agency.example.gov', path=path)
    assert json.loads(path.read_text())['error'] == ('bot check at agency.example.gov; '
                                                     'HTTPError: HTTP 403 at agency.example.gov')
    later = getter(response(body=b'other report'))
    assert common.http_get(URL + '?page=2', get=later).content == b'other report'
    assert later.call_count == 1


@pytest.mark.parametrize('code,body,headers', [
    (403, b'<title>Just a moment...</title>', {}),
    (403, b'<p>blocked</p>', {'cf-mitigated': 'challenge'}),
    (403, b'', {'x-amzn-waf-action': 'captcha'}),
    (403, b'<html><body><iframe src="/_Incapsula_Resource?CWUDNSAI=x"></iframe></body></html>', {}),
    (403, b'<html><head><title>One moment, please...</title></head><body>Loader Please wait while your request is '
          b'being verified...</body></html>', {}),
    (403, b'<html><title>Blocked</title><body><p>Please complete the CAPTCHA to continue.</p></body></html>', {}),
    (403, b'<html><title>Access denied</title><body><div class="h-captcha"></div></body></html>', {}),
])
def test_403_bot_check_is_final_before_any_proxy_discovery(http, monkeypatch, code, body, headers):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    get = getter(response(code, body, headers), response())
    with pytest.raises(h.BotCheck, match='bot check at agency.example.gov'):
        common.http_get(URL, get=get, source_id='tn-test')
    assert get.call_count == 1
    discover.assert_not_called()
    assert state.used == 0
    assert h.take_barriers('tn-test') == ['bot check at agency.example.gov']


@pytest.mark.parametrize('headers', [{'x-amzn-waf-action': 'captcha'}, {}])
def test_a_405_human_verification_page_is_final_before_any_proxy_discovery(http, monkeypatch, headers):
    # AWS WAF's CAPTCHA action is a bot check: no tier is asked, no proxy is discovered, the host is not asked again in
    # the run, and the barrier note names the host only
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    get = getter(response(405, AWS_WAF_CAPTCHA, headers), response())
    with pytest.raises(h.BotCheck, match='bot check at agency.example.gov'):
        common.http_get(URL, get=get, source_id='ks-test')
    with pytest.raises(h.BotCheck):
        common.http_get(URL + '?page=2', get=get, source_id='ks-test')
    assert get.call_count == 1
    discover.assert_not_called()
    assert state.used == 0
    assert h.take_barriers('ks-test') == ['bot check at agency.example.gov']


KS_URL = 'https://rules.ks.gov/api/policy-library-public/collections/example/sections'


def test_the_kansas_register_is_read_directly_only_and_never_through_a_proxy_tier(http, monkeypatch):
    # rules.ks.gov (DIRECT_ONLY_HOSTS): a plain 403 and a failed connection reach the reader as the direct read gave
    # them, with a proxy plan configured: no tier is engaged, no proxy discovered, no byte of the budget spent
    h, state = http
    assert 'rules.ks.gov' in h.DIRECT_ONLY_HOSTS and h.DIRECT_ONLY_HOSTS['rules.ks.gov']
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    direct = response(403, PLAIN_403, url=KS_URL)
    get = getter(direct, response(url=KS_URL))
    assert common.http_get(KS_URL, get=get, source_id='ks-test') is direct
    assert routes(get) == ['direct']
    get = getter(requests.ConnectionError('no route'), response(url=KS_URL))
    with pytest.raises(requests.ConnectionError):
        common.http_get(KS_URL, get=get, source_id='ks-test')
    assert routes(get) == ['direct']
    discover.assert_not_called()
    assert state.used == 0


@pytest.mark.parametrize('plan', [True, False])
def test_a_bot_check_at_the_kansas_register_ends_the_read_with_or_without_a_proxy_plan(http, monkeypatch, plan):
    # the Mac's runner has no proxy plan: the Register's answer is still checked, and AWS WAF's CAPTCHA page ends the
    # read with the barrier note naming the host
    h, state = http
    if not plan:
        monkeypatch.delenv('WEBSHARE_API', raising=False)
    get = getter(response(405, AWS_WAF_CAPTCHA, {'x-amzn-waf-action': 'captcha'}, url=KS_URL), response(url=KS_URL))
    with pytest.raises(h.BotCheck, match='bot check at rules.ks.gov'):
        common.http_get(KS_URL, get=get, source_id='ks-test')
    assert get.call_count == 1 and routes(get) == ['direct']
    assert h.take_barriers('ks-test') == ['bot check at rules.ks.gov']
    ok = getter(response(url=KS_URL))
    assert common.http_get(KS_URL, get=ok, source_id='ks-test').status_code == 200


class CountingRaw:
    """A streamed body that counts the bytes read from it (no urllib3 stream: Requests reads it with read)."""

    def __init__(self, body: bytes):
        self._body, self.read_bytes = io.BytesIO(body), 0

    def read(self, n=-1, **kw):
        chunk = self._body.read(n)
        self.read_bytes += len(chunk)
        return chunk

    def close(self):
        pass


def streamed(code, body, headers, url=KS_URL):
    r = requests.Response()
    r.status_code, r.url = code, url
    r.headers.update(headers)
    r.raw = CountingRaw(body)
    return r


def test_a_streamed_register_answer_is_checked_on_its_first_128_kb_and_passed_on_whole(http, monkeypatch):
    # the bot check reads a prefix of a streamed answer, never the whole body before the reader's own byte cap applies;
    # the reader then receives every byte as sent
    h, _state = http
    monkeypatch.delenv('WEBSHARE_API', raising=False)
    body = bytes(range(256)) * 20_000                              # 5,120,000 bytes
    r = streamed(200, body, {'Content-Type': 'application/pdf'})
    got = common.http_get(KS_URL, get=getter(r), source_id='ks-test', stream=True)
    assert got is r and r.raw.read_bytes <= 131072 + 65536
    assert b''.join(got.iter_content(1 << 16)) == body and r.raw.read_bytes == len(body)
    # a streamed CAPTCHA page is still a bot check
    page = streamed(405, AWS_WAF_CAPTCHA, {'Content-Type': 'text/html'})
    with pytest.raises(h.BotCheck, match='bot check at rules.ks.gov'):
        common.http_get(KS_URL, get=getter(page), source_id='ks-test', stream=True)
    assert h.take_barriers('ks-test') == ['bot check at rules.ks.gov']


@pytest.mark.parametrize('size', [1_000, 131_071, 131_072, 300_000])
def test_a_streamed_register_answer_of_any_size_gives_its_content_text_and_chunks_whole(http, monkeypatch, size):
    # an answer the bot check read to its end (128 KB or less) keeps content, text and iter_content; a longer one is
    # replayed from the chunks read; each gives every byte as sent
    monkeypatch.delenv('WEBSHARE_API', raising=False)
    body = (b'{"items": []}' + b' ' * size)[:size]
    r = streamed(200, body, {'Content-Type': 'application/json; charset=utf-8'})
    got = common.http_get(KS_URL, get=getter(r), source_id='ks-test', stream=True)
    assert got.content == body and got.text == body.decode('utf-8')
    assert b''.join(got.iter_content(1 << 16)) == body


@pytest.mark.parametrize('size', [1_000, 300_000])
def test_a_streamed_register_answer_reads_once_and_decodes_like_any_requests_answer(http, monkeypatch, size):
    # a second read of a streamed answer read once already is Requests' own StreamConsumedError, never a shorter body;
    # decode_unicode gives the text, across a character split between chunks, before and after content is read
    monkeypatch.delenv('WEBSHARE_API', raising=False)
    text = ('é' * size)[: size // 2]
    body = text.encode('utf-8')
    once = streamed(200, body, {'Content-Type': 'text/plain; charset=utf-8'})
    got = common.http_get(KS_URL, get=getter(once), source_id='ks-test', stream=True)
    assert b''.join(got.iter_content(1001)) == body
    if len(body) > 131072:
        with pytest.raises(requests.exceptions.StreamConsumedError):
            b''.join(got.iter_content(1001))
    else:
        assert b''.join(got.iter_content(1001)) == body
    words = streamed(200, body, {'Content-Type': 'text/plain; charset=utf-8'})
    words.encoding = 'utf-8'                                     # as Requests' adapter sets it from the header
    got = common.http_get(KS_URL, get=getter(words), source_id='ks-test', stream=True)
    assert ''.join(got.iter_content(1001, decode_unicode=True)) == text
    after = streamed(200, body, {'Content-Type': 'text/plain; charset=utf-8'})
    after.encoding = 'utf-8'
    got = common.http_get(KS_URL, get=getter(after), source_id='ks-test', stream=True)
    assert got.content == body and ''.join(got.iter_content(1001, decode_unicode=True)) == text


def test_the_readers_byte_cap_applies_to_a_streamed_register_answer_while_it_is_received(http, monkeypatch):
    from operations import base
    monkeypatch.delenv('WEBSHARE_API', raising=False)
    r = streamed(200, b'%PDF' + b'x' * 5_000_000, {'Content-Type': 'application/pdf'})
    ctx = base.Context(source_id='ks-test', read_at='2027-01-20T07:41:00Z', meter=base.Meter(5), get=getter(r),
                       sleep=lambda s: None)
    with pytest.raises(base.ReadError) as err:
        base.fetch(ctx, KS_URL, max_bytes=200_000)
    assert err.value.kind == 'too_large' and r.raw.read_bytes <= 200_000 + 2 * 65536


def test_403_retry_is_bounded_by_the_shared_budget(http, capsys):
    h, state = http
    state.limit = 4
    direct = response(403, PLAIN_403)
    get = getter(direct, response(body=b'1234567890'), response())
    assert common.http_get(URL, get=get) is direct
    assert state.used == 4 and routes(get) == ['direct', '18888']
    again = response(403, PLAIN_403)
    get2 = getter(again, response())
    assert common.http_get(URL, get=get2) is again        # the budget is spent: no proxy request
    assert get2.call_count == 1
    assert capsys.readouterr().out.count('proxy byte cap reached') == 1


@pytest.mark.parametrize('proxies,expected', [
    ({}, ['direct']),                                                 # residential or unknown plans only
    ({'proxy-isp': 'http://synthetic-user:synthetic-pass@192.0.2.91:18889'}, ['direct', '18889']),
])
def test_403_retry_uses_only_the_eligible_tiers(http, proxies, expected):
    h, state = http
    state.proxies = dict(proxies)
    direct = response(403, PLAIN_403)
    get = getter(direct, response(403, PLAIN_403), response())
    assert common.http_get(URL, get=get) is direct
    assert routes(get) == expected


def test_403_with_residential_only_discovery_fails_closed(http, monkeypatch):
    h, _ = http
    def api(url, **kwargs):
        if 'subscription' in url:
            return response(body=json.dumps({'results': [
                {'id': 3, 'status': 'active', 'proxy_subtype': 'residential'},
                {'id': 5, 'status': 'active', 'proxy_subtype': 'datacenter_and_isp'}], 'next': None}).encode())
        raise AssertionError('no proxy list is read for an ineligible plan')
    monkeypatch.setattr(h.requests, 'get', api)
    monkeypatch.setattr(h, '_state', h.ProxyState())
    direct = response(403, PLAIN_403)
    get = getter(direct, response())
    assert common.http_get(URL, get=get) is direct
    assert get.call_count == 1


def test_403_with_a_dead_broker_stays_the_direct_answer(http):
    h, _ = http
    broken = Mock()
    broken.barrier.side_effect = h.ProxyFetchError('proxy service unavailable')
    h._state = broken
    direct = response(403, PLAIN_403)
    get = getter(direct, response())
    assert common.http_get(URL, get=get) is direct
    assert get.call_count == 1
    broken.proxy.assert_not_called()


def test_plain_403_does_not_block_the_host_for_later_reads(http):
    h, state = http
    first = getter(response(403, PLAIN_403), response(403, PLAIN_403), response(403, PLAIN_403))
    assert common.http_get(URL, get=first).status_code == 403
    later = getter(response())
    assert common.http_get(URL, get=later).status_code == 200 and later.call_count == 1


@pytest.mark.parametrize('status', [401, 404, 410, 429, 503])
def test_other_refusals_are_still_not_retried(http, monkeypatch, status):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    get = getter(response(status, b'refused'), response())
    assert common.http_get(URL, get=get).status_code == status
    assert get.call_count == 1
    discover.assert_not_called()


@pytest.mark.parametrize('status', [301, 302, 307])
def test_redirect_answers_are_still_not_retried(http, status):
    get = getter(response(status, b'', {'Location': 'https://agency.example.gov/next'}), response())
    assert common.http_get(URL, get=get, allow_redirects=False).status_code == status
    assert get.call_count == 1


def test_a_refused_host_is_not_retried_again_in_the_run(http, tmp_path):
    h, state = http
    first = getter(response(403, PLAIN_403), response(403, PLAIN_403), response(403, PLAIN_403))
    assert common.http_get(URL, get=first, source_id='tn-a').status_code == 403
    assert routes(first) == ['direct', '18888', '18889']
    used = state.used
    again = response(403, PLAIN_403)
    second = getter(again, response())
    assert common.http_get('https://agency.example.gov/other.pdf', get=second, source_id='tn-b') is again
    assert second.call_count == 1 and state.used == used          # at once: no pause, no proxy request
    assert h.take_barriers('tn-b') == []
    readable = getter(response(body=b'page'))
    assert common.http_get(URL, get=readable).content == b'page'  # the host's direct reads go on
    other = getter(response(403, PLAIN_403), response())
    assert common.http_get('https://other.example.gov/x', get=other).status_code == 200   # memory is per host


def test_a_challenged_host_keeps_its_note_for_later_feeds(http):
    h, state = http
    first = getter(response(403, PLAIN_403), response(403, b'<title>Just a moment...</title>'))
    assert common.http_get(URL, get=first, source_id='tn-a').status_code == 403
    assert h.take_barriers('tn-a') == ['bot check at agency.example.gov']
    second = getter(response(403, PLAIN_403), response())
    assert common.http_get(URL, get=second, source_id='tn-b').status_code == 403
    assert second.call_count == 1
    assert h.take_barriers('tn-b') == ['bot check at agency.example.gov']


def test_no_connection_on_every_tier_is_remembered_too(http):
    h, state = http
    first = getter(response(403, PLAIN_403), requests.ConnectTimeout(), requests.ConnectTimeout())
    assert common.http_get(URL, get=first).status_code == 403
    second = getter(response(403, PLAIN_403), response())
    assert common.http_get(URL, get=second).status_code == 403 and second.call_count == 1


def test_a_host_a_tier_read_is_tried_again(http):
    h, state = http
    first = getter(response(403, PLAIN_403), response())
    common.http_get(URL, get=first, source_id='tn-a')
    h.take_route('tn-a')
    second = getter(response(403, PLAIN_403), response(body=b'read'))
    assert common.http_get(URL, get=second).content == b'read'
    assert routes(second) == ['direct', '18888']


# Re-read 2026-11-30 (P2): the memory is set whenever the tiers end without a read, whatever each answered.
@pytest.mark.parametrize('answers', [
    [lambda: response(403, PLAIN_403), lambda: response(404, b'missing')],
    [lambda: response(403, PLAIN_403), lambda: response(500, b'error')],
    [lambda: response(404, b'missing')],
    [lambda: response(429, b'slow down')],
    [lambda: requests.ReadTimeout('synthetic read timeout')],
    [lambda: requests.ConnectTimeout(), lambda: response(410, b'gone')],
])
def test_a_host_no_tier_read_is_remembered_whatever_the_tiers_answered(http, answers):
    h, state = http
    first = getter(response(403, PLAIN_403), *(a() for a in answers))
    assert common.http_get(URL, get=first, source_id='tn-a').status_code == 403
    later = getter(response(403, PLAIN_403), response(body=b'read'))
    assert common.http_get(URL, get=later).status_code == 403
    assert later.call_count == 1


def test_connection_failure_then_tier_403_then_other_status_is_remembered(http):
    h, state = http
    first = getter(requests.ConnectTimeout(), response(403, PLAIN_403), response(404, b'missing'))
    assert common.http_get(URL, get=first).status_code == 403
    later = getter(response(403, PLAIN_403), response(body=b'read'))
    assert common.http_get(URL, get=later).status_code == 403 and later.call_count == 1


def test_refusal_memory_is_shared_through_the_broker(http):
    from proxy_run import serve, connect
    import tempfile
    h, state = http
    with tempfile.TemporaryDirectory(dir='/tmp') as directory:
        with serve(state, Path(directory) / 'proxy.sock'):
            first, second = (connect(str(Path(directory) / 'proxy.sock')) for _ in range(2))
            assert first.refused('agency.example.gov') is None
            assert first.refused('agency.example.gov', '') == ''
            assert second.refused('agency.example.gov', 'bot check at agency.example.gov') == \
                'bot check at agency.example.gov'
            assert first.refused('agency.example.gov') == 'bot check at agency.example.gov'
            assert first.refused('other.example.gov') is None


@pytest.mark.parametrize('lost', ['try_host', 'available', 'proxy'])
def test_a_broker_lost_after_the_direct_403_keeps_the_refusal(http, lost):
    h, state = http
    broker = Mock(wraps=state)
    getattr(broker, lost).side_effect = h.ProxyFetchError('proxy service unavailable')
    h._state = broker
    direct = response(403, PLAIN_403)
    get = getter(direct, response())
    assert common.http_get(URL, get=get) is direct
    assert get.call_count == 1


def test_connection_failure_then_datacenter_403_then_isp_challenge_keeps_the_403(http):
    h, state = http
    get = getter(requests.ConnectTimeout(), response(403, b'synthetic-pass refused'),
                 response(403, b'<title>Just a moment...</title>'))
    got = common.http_get(URL, get=get, source_id='tn-test')
    assert got.status_code == 403 and 'synthetic-pass' not in got.text
    assert routes(get) == ['direct', '18888', '18889']
    assert not state.barrier('agency.example.gov')
    assert h.take_barriers('tn-test') == ['bot check at agency.example.gov']


def test_reader_browser_agent_retry_still_runs_after_a_proxy_challenge(http, monkeypatch):
    from ingest import nh_permittees, ny_sprtk_web
    h, state = http
    page = b'<html><body>' + b'<p>Overflow report table</p>' * 40 + b'</body></html>'
    for module, read in ((nh_permittees, lambda sess: nh_permittees._get(sess, URL, [])),
                         (ny_sprtk_web, lambda sess: ny_sprtk_web.fetch(sess))):
        target = URL if module is nh_permittees else ny_sprtk_web.PAGE_URL
        sess = Mock()
        sess.get = getter(response(403, PLAIN_403, url=target),
                          response(403, b'<title>Just a moment...</title>', url=target),
                          response(body=page, url=target))
        got = read(sess)
        assert (got.content if hasattr(got, 'content') else got.encode()) == page
        assert routes(sess.get) == ['direct', '18888', 'direct']
        assert sess.get.call_args_list[2].kwargs['headers'] == common.BROWSER_HEADERS
        assert not state.barrier(common.url_host(target))
        h.take_barriers()


def test_reader_backoff_still_runs_after_a_proxy_challenge(http):
    from ingest import va_deq_prep
    h, state = http
    url = 'https://agency.example.gov/api/reports'
    sess = Mock()
    sess.get = getter(response(403, PLAIN_403, url=url), response(403, b'<title>Just a moment...</title>', url=url),
                      response(403, PLAIN_403, url=url), response(body=b'{"data": []}', url=url))
    waits, meta = [], {}
    got = va_deq_prep._get(sess, url, {}, meta, sleep=waits.append)
    assert got.content == b'{"data": []}'
    assert routes(sess.get) == ['direct', '18888', 'direct', 'direct']   # the second 403 is remembered
    assert waits == [20, 60] and [m['attempt'] for m in meta['http_403']] == [1, 2]
    assert not state.barrier('agency.example.gov')
    h.take_barriers()


BROWSER_CHECKS = [
    (403, b'<!DOCTYPE html><html><head><title>Checking your browser before accessing agency.example.gov</title></head>'
          b'<body><div class="cf-browser-verification"><h1><span>Checking your browser</span> <span>before accessing'
          b'</span> agency.example.gov.</h1><p>This process is automatic. Your browser will redirect to your requested '
          b'content shortly.</p><p>Please allow up to 5 seconds&hellip;</p></div></body></html>'),
    (503, b'<html><head><title>Checking your browser...</title></head><body><p>Checking <b>your</b> browser '
          b'before\n accessing agency.example.gov</p><script>setTimeout(function(){location.reload()}, 5000)</script>'
          b'</body></html>'),
    (200, b'<html><head><title>Checking your browser</title></head><body><h2>Checking your browser before <!-- x -->'
          b'accessing agency.example.gov</h2><p>Please wait a few seconds.</p></body></html>'),
]


@pytest.mark.parametrize('code,body', BROWSER_CHECKS)
def test_checking_your_browser_page_is_a_bot_check(http, monkeypatch, code, body):
    # Review 2026-11-30 (P1-2, P2-6): the title, the sentence in the visible text (markup removed) and a short page.
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    get = getter(response(code, body), response())
    with pytest.raises(h.BotCheck, match='bot check at agency.example.gov'):
        common.http_get(URL, get=get, source_id='tn-test')
    assert get.call_count == 1
    discover.assert_not_called()
    assert h.take_barriers('tn-test') == ['bot check at agency.example.gov']


HELP_TEXT = (b'<p>Some visitors see a page that says "Checking your browser before accessing" our site. It comes from the '
             b'security service in front of the county web site and clears on its own after a few seconds. If it does '
             b'not, reload the page, allow cookies for this site and try again from another network. Overflow reports '
             b'stay listed on the reports page with their start and end times and the receiving water.</p>')
NOT_CHALLENGES = {
    'long help page': b'<html><head><title>Website help</title></head><body><main><h1>Trouble reaching our reports'
                      b'</h1>' + HELP_TEXT + b'</main></body></html>',
    'short help page': b'<html><head><title>Website help</title></head><body><p>If you see "Checking your browser '
                       b'before accessing" our reports, wait and reload.</p></body></html>',
    'title alone': b'<html><head><title>Checking your browser before accessing agency.example.gov</title></head><body>'
                   b'<main><h1>Overflow reports</h1>' + HELP_TEXT + b'</main></body></html>',
    'title and sentence on a long page': b'<html><head><title>Checking your browser</title></head><body><main>'
                                         + HELP_TEXT + b'</main></body></html>',
}


@pytest.mark.parametrize('name', sorted(NOT_CHALLENGES))
def test_a_page_quoting_checking_your_browser_is_read_but_a_403_is_not_retried(http, name):
    # Not a bot check (a 200 is read, nothing blocked); a 403 that looks like one is in doubt: no proxy attempt.
    h, state = http
    body = NOT_CHALLENGES[name]
    get = getter(response(200, body))
    assert common.http_get(URL, get=get).content == body
    direct = response(403, body)
    get = getter(direct, response(body=b'read'))
    assert common.http_get(URL, get=get) is direct
    assert get.call_count == 1
    assert not state.barrier('agency.example.gov') and h.take_barriers() == []


@pytest.mark.parametrize('body', [
    b'<html><body><p>Please verify you are <b>human</b> to continue.</p></body></html>',
    b'<html><body><p>Please <em>complete the</em> CAPTCHA below.</p></body></html>',
    b'<html><body><p>Enable JavaScript and <span>cookies</span> to continue</p></body></html>',
])
def test_challenge_phrases_split_by_markup_are_bot_checks(http, monkeypatch, body):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    get = getter(response(403, body), response())
    with pytest.raises(h.BotCheck):
        common.http_get(URL, get=get)
    assert get.call_count == 1
    discover.assert_not_called()
    h.take_barriers()


@pytest.mark.parametrize('body', [
    b'<html><head><title>Forbidden</title></head><body><p>Please enable JavaScript to view this site.</p></body></html>',
    b'<html><head><title>Forbidden</title><script src="https://www.google.com/recaptcha/api.js"></script></head>'
    b'<body><main>' + b'<p>Request blocked by the site firewall for this address and path.</p>' * 8 + b'</main></body>'
    b'</html>',
    b'<html><head><title>Access denied</title><script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js"></script>'
    b'</head><body><p>Access denied.</p></body></html>',
])
def test_a_403_that_looks_like_a_challenge_is_not_retried(http, monkeypatch, body):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    direct = response(403, body)
    get = getter(direct, response(body=b'read'))
    assert common.http_get(URL, get=get) is direct
    assert get.call_count == 1
    discover.assert_not_called()
    assert not state.barrier('agency.example.gov') and h.take_barriers() == []


# Review 2026-11-30 (P1-1): no proxied request carries the caller's credentials, on either retry, for either scheme.
CREDENTIALS = ('synthetic-origin-password', 'synthetic-session-token', 'synthetic-proxy-auth', 'synthetic-session-cookie',
               'synthetic-request-cookie', 'synthetic-request-token', 'synthetic-jar-cookie', 'synthetic-request-auth',
               'synthetic-netrc-password')


@pytest.mark.parametrize('scheme', ['http', 'https'])
@pytest.mark.parametrize('first', ['direct-403', 'no-connection'])
def test_proxied_requests_never_carry_the_callers_credentials(http, monkeypatch, tmp_path, scheme, first):
    import base64
    from urllib3.response import HTTPResponse
    h, state = http
    netrc = tmp_path / 'netrc'
    netrc.write_text('machine agency.example.gov login synthetic-netrc password synthetic-netrc-password\n')
    netrc.chmod(0o600)
    monkeypatch.setenv('NETRC', str(netrc))
    url = f'{scheme}://agency.example.gov/feed'
    sent = []

    class Adapter(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):
            sent.append(request)
            if len(sent) == 1 and first == 'no-connection':
                raise requests.ConnectTimeout()
            r = requests.Response()
            r.status_code, r.url, r.request = (403 if len(sent) == 1 else 302 if len(sent) == 2 else 200), request.url, request
            body = PLAIN_403 if r.status_code == 403 else b'feed'
            r.headers.update({'Content-Length': str(len(body))})
            if r.status_code == 302:
                r.headers['Location'] = '/feed2'
            r.raw = HTTPResponse(body=io.BytesIO(body), preload_content=False, headers=dict(r.headers))
            return r

        def close(self):
            pass

    adapter = Adapter()
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    with requests.Session() as session:
        session.auth = ('synthetic-origin', 'synthetic-origin-password')
        session.cookies.set('sid', 'synthetic-session-cookie', domain='agency.example.gov')
        session.headers.update({'Authorization': 'Bearer synthetic-session-token',
                                'Proxy-Authorization': 'Basic synthetic-proxy-auth'})
        call = lambda: common.http_get(url, get=session.get, headers={'Cookie': 'k=synthetic-request-cookie',
                                                                      'authorization': 'Bearer synthetic-request-token'},
                                       cookies={'jar': 'synthetic-jar-cookie'}, auth=('u', 'synthetic-request-auth'))
        if scheme == 'http' and first == 'no-connection':
            with pytest.raises(requests.ConnectTimeout):
                call()
            got = None
        else:
            got = call()
        assert session.auth == ('synthetic-origin', 'synthetic-origin-password')
        assert session.cookies.get('sid') == 'synthetic-session-cookie'
    if scheme == 'http':
        # Re-read 2026-11-30 (P1): on plain http a request carrying any header outside the public set gets no proxy
        # attempt at all: the direct answer.
        assert len(sent) == 1 and (got is None or got.status_code == 403)
        return
    assert got.status_code == 200 and got.content == b'feed'
    assert len(sent) == 3
    for request in sent[1:]:
        assert not {'authorization', 'proxy-authorization', 'cookie'} & {k.lower() for k in request.headers}
        text = request.url + str(dict(request.headers))
        for value in CREDENTIALS + (base64.b64encode(b'u:synthetic-request-auth').decode(),
                                    base64.b64encode(b'synthetic-netrc:synthetic-netrc-password').decode()):
            assert value not in text


def test_injected_getter_proxy_call_carries_no_credentials(http):
    h, state = http
    get = getter(response(403, PLAIN_403), response())
    common.http_get(URL, get=get, auth=('u', 'synthetic-request-auth'), cookies={'jar': 'synthetic-jar-cookie'},
                    headers={'Cookie': 'k=synthetic-request-cookie', 'Authorization': 'Bearer synthetic-request-token',
                             'Proxy-Authorization': 'Basic synthetic-proxy-auth', 'User-Agent': 'synthetic-agent'})
    proxied = get.call_args_list[1].kwargs
    assert 'auth' not in proxied and 'cookies' not in proxied
    assert proxied['headers'] == {'User-Agent': 'synthetic-agent'}


def test_a_reader_needing_credentials_gets_the_direct_answer(http, monkeypatch):
    h, state = http
    direct = response(403, PLAIN_403)
    get = getter(direct, response(401, b'login required'))
    assert common.http_get(URL, get=get, auth=('u', 'synthetic-request-auth')) is direct


# Review 2026-11-30 (P2-3): only a GET is retried through a proxy.
@pytest.mark.parametrize('first', ['direct-403', 'no-connection'])
def test_a_session_post_is_never_retried_through_a_proxy(http, monkeypatch, first):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    calls = []

    class Adapter(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):
            calls.append(request.method)
            if first == 'no-connection':
                raise requests.ConnectTimeout()
            from urllib3.response import HTTPResponse
            r = requests.Response()
            r.status_code, r.url, r.request = 403, request.url, request
            r.raw = HTTPResponse(body=io.BytesIO(PLAIN_403), preload_content=False)
            return r

        def close(self):
            pass

    adapter = Adapter()
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    with requests.Session() as session:
        if first == 'no-connection':
            with pytest.raises(requests.ConnectTimeout):
                common.http_get(URL, get=session.post, data=b'q=1')
        else:
            assert common.http_get(URL, get=session.post, data=b'q=1').status_code == 403
    assert calls == ['POST']
    discover.assert_not_called()


def test_an_unmarked_getter_is_never_retried_through_a_proxy(http):
    h, state = http
    post = Mock(side_effect=[response(403, PLAIN_403), response()])
    direct = common.http_get(URL, get=post)
    assert direct.status_code == 403 and post.call_count == 1
    def requests_post(url, **kwargs):
        raise requests.ConnectTimeout()
    with pytest.raises(requests.ConnectTimeout):
        common.http_get(URL, get=requests_post)


# Review 2026-11-30 (P2-4): the memory is kept after a connection failure too, once a tier answered a plain 403.
@pytest.mark.parametrize('isp,note', [(lambda: response(403, PLAIN_403), None),
                                      (lambda: requests.ConnectTimeout(), None),
                                      (lambda: response(403, b'<title>Just a moment...</title>'),
                                       'bot check at agency.example.gov')])
def test_refused_host_memory_after_a_connection_failure(http, isp, note):
    h, state = http
    first = getter(requests.ConnectTimeout(), response(403, PLAIN_403), isp())
    assert common.http_get(URL, get=first, source_id='tn-a').status_code == 403
    h.take_barriers('tn-a')
    later = getter(response(403, PLAIN_403), response())
    assert common.http_get(URL, get=later, source_id='tn-b').status_code == 403
    assert later.call_count == 1
    assert h.take_barriers('tn-b') == ([note] if note else [])


def test_no_connection_on_every_route_leaves_no_refusal_memory_but_skips_the_routes(http):
    # Review 2026-12-06 (P2-2, coordinator's decision): a proxy that failed to connect to a host is not tried for it
    # again in the run, so a later 403 from a host no proxy connects to costs only its direct read. It is still not
    # remembered as refused (that memory is for a 403 no tier read).
    h, state = http
    first = getter(requests.ConnectTimeout(), requests.ConnectTimeout(), requests.ConnectTimeout())
    with pytest.raises(h.ProxyFetchError):
        common.http_get(URL, get=first)
    assert state.refused('agency.example.gov') is None
    direct = response(403, PLAIN_403)
    later = getter(direct, response(body=b'read'))
    assert common.http_get(URL, get=later) is direct and later.call_count == 1
    other = getter(response(403, PLAIN_403), response(body=b'read'))
    assert common.http_get('https://other.example.gov/x', get=other).content == b'read'   # per host


# Review 2026-11-30 (P2-5): one worker at a time tries a host's plain 403; another waits for its verdict.
def _held_getter(entered, release, calls):
    def get(url, **kwargs):
        calls.append('proxy' if 'proxies' in kwargs else 'direct')
        if 'proxies' in kwargs and not entered.is_set():
            entered.set()
            release.wait(5)
        return response(403, PLAIN_403)
    get.http_method = 'GET'
    return get


def test_a_second_worker_waits_for_the_first_workers_verdict(http):
    import threading
    h, state = http
    entered, release, calls, results = threading.Event(), threading.Event(), [], {}
    get = _held_getter(entered, release, calls)
    worker = lambda name: results.__setitem__(name, common.http_get(URL, get=get).status_code)
    first = threading.Thread(target=worker, args=('first',))
    first.start()
    assert entered.wait(5)
    second = threading.Thread(target=worker, args=('second',))
    second.start()
    threading.Event().wait(0.3)          # the second worker is waiting, not reading through a proxy
    assert calls.count('proxy') == 1
    release.set()
    first.join(5)
    second.join(5)
    assert results == {'first': 403, 'second': 403}
    assert calls.count('proxy') == 2 and calls.count('direct') == 2   # the second took the first's verdict


def test_a_second_worker_that_waits_too_long_gets_the_direct_403(http):
    import threading
    h, state = http
    state.host_wait = 0.1
    entered, release, calls, results = threading.Event(), threading.Event(), [], {}
    get = _held_getter(entered, release, calls)
    first = threading.Thread(target=lambda: results.__setitem__('first', common.http_get(URL, get=get).status_code))
    first.start()
    assert entered.wait(5)
    assert common.http_get(URL, get=get).status_code == 403
    assert calls.count('proxy') == 1
    release.set()
    first.join(5)
    assert results == {'first': 403}


def test_an_abandoned_claim_expires(http):
    h, state = http
    assert 'claim' in state.try_host('agency.example.gov')     # a worker that never released it
    state.host_lease = 0
    get = getter(response(403, PLAIN_403), response(body=b'read'))
    assert common.http_get(URL, get=get).content == b'read'


def test_host_claims_are_atomic_through_the_broker(http):
    from proxy_run import serve, connect
    import tempfile
    h, state = http
    state.host_wait = 0.1
    with tempfile.TemporaryDirectory(dir='/tmp') as directory:
        with serve(state, Path(directory) / 'proxy.sock'):
            first, second = (connect(str(Path(directory) / 'proxy.sock')) for _ in range(2))
            token = first.try_host('agency.example.gov')['claim']
            assert second.try_host('agency.example.gov') == {'busy': True}    # the caller returns the direct 403
            first.release_host('agency.example.gov', token, 'bot check at agency.example.gov')
            assert second.try_host('agency.example.gov') == {'refused': 'bot check at agency.example.gov'}
            token = first.try_host('other.example.gov')['claim']
            first.release_host('other.example.gov', token)
            assert 'claim' in second.try_host('other.example.gov')


def test_an_expired_owner_cannot_release_its_successors_claim(http):
    # Re-read 2026-11-30 (P2): release removes only the caller's own claim.
    h, state = http
    state.host_wait = 0.05
    old = state.try_host('agency.example.gov')['claim']
    state.host_lease = 0
    new = state.try_host('agency.example.gov')['claim']          # the old claim expired
    assert new != old
    state.host_lease = 900
    state.release_host('agency.example.gov', old)                # the expired owner finishes late
    assert state.try_host('agency.example.gov') == {'busy': True}
    state.release_host('agency.example.gov', new)
    assert 'claim' in state.try_host('agency.example.gov')


def test_a_one_moment_please_403_is_never_retried_through_a_proxy(http, monkeypatch):
    # Its recognizer is anchored elsewhere (title, sentence, short page); here only: a 403 like it is never proxied.
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    direct = response(403, b'<html><head><title>One moment, please...</title></head><body><p>Loading</p></body></html>')
    get = getter(direct, response(body=b'read'))
    try:
        assert common.http_get(URL, get=get) is direct
    except h.BotCheck:
        h.take_barriers()
    assert get.call_count == 1
    discover.assert_not_called()


# Review 2026-11-30 (gpt-6-luna, P2): the verification page of Orrville's and Wooster's archive hosts (2026-11-29) is a
# gate only as a whole: the title "One moment, please..." with "Please wait while your request is being verified" on a
# small page (the real one: 12 KB, an inline reload script and eight words of text). The words quoted on an ordinary
# page, or that title on a page with content, never stop the proxy retries.
WAIT_GATE = (b'<!doctype html><html><head><meta charset="utf8"><title>One moment, please...</title><script>'
             + b'var x=1;' * 1200 + b'</script></head><body><svg><title>Loader</title></svg><p>Please wait while your '
             b'request is being verified...</p></body></html>')


@pytest.mark.parametrize('first', ['direct', 'proxy'])
def test_the_one_moment_verification_page_is_a_gate(http, first):
    h, state = http
    answers = [response(200, WAIT_GATE)] if first == 'direct' else [requests.ConnectTimeout(), response(200, WAIT_GATE)]
    with pytest.raises(h.BotCheck, match='bot check at agency.example.gov'):
        common.http_get(URL, get=getter(*answers))


@pytest.mark.parametrize('body', [
    # a help page that quotes the words, with its own title
    b'<html><head><title>Website help</title></head><body><main><h1>Website help</h1><p>If you see "One moment, '
    b'please... Please wait while your request is being verified", reload the page.</p></main></body></html>',
    # the words in an ordinary agency page's text, under the same title
    b'<html><head><title>One moment, please: overflow reports</title></head><body><main><p>Please wait while your '
    b'request is being verified is a message some visitors saw last year.</p>'
    + b'<p>Overflow at outfall 003 to the river on 9/4/2026, start and end times listed in the table.</p>' * 8
    + b'</main></body></html>',
    # the title alone
    b'<html><head><title>One moment, please...</title></head><body><p>Loading the overflow map.</p></body></html>',
])
def test_the_verification_words_on_an_ordinary_page_are_not_a_bot_check(http, body):
    h, state = http
    get = getter(requests.ConnectTimeout(), response(200, body))
    assert common.http_get(URL, get=get).content == body
    assert not state.barrier('agency.example.gov')


# Re-read 2026-11-30 (P1): an allow-list of headers on every proxied request; data and json never go; on plain http a
# request with any other header or a credential-like query parameter gets no proxy attempt.
@pytest.mark.parametrize('first', ['direct-403', 'no-connection'])
def test_https_proxy_requests_carry_only_public_headers_and_keep_params(http, monkeypatch, first):
    from urllib3.response import HTTPResponse
    h, state = http
    sent = []

    class Adapter(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):
            sent.append(request)
            if len(sent) == 1 and first == 'no-connection':
                raise requests.ConnectTimeout()
            r = requests.Response()
            r.status_code, r.url, r.request = (403 if len(sent) == 1 else 200), request.url, request
            body = PLAIN_403 if r.status_code == 403 else b'feed'
            r.raw = HTTPResponse(body=io.BytesIO(body), preload_content=False)
            return r

        def close(self):
            pass

    adapter = Adapter()
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    with requests.Session() as session:
        session.headers['X-Session-Key'] = 'synthetic-session-key'
        got = common.http_get(URL, get=session.get, params={'api_key': 'synthetic-param-key', 'page': 2},
                              data=b'synthetic-body', json={'q': 'synthetic-json'},
                              headers={'X-Api-Key': 'synthetic-header-key', 'X-Requested-With': 'XMLHttpRequest',
                                       'Origin': 'https://agency.example.gov', 'Range': 'bytes=0-9',
                                       'If-None-Match': '"v1"', 'Referer': 'https://agency.example.gov/',
                                       'Accept-Language': 'en'})
    assert got.content == b'feed' and len(sent) == 2
    proxied = sent[1]
    assert {k.lower() for k in proxied.headers} <= {'accept', 'accept-language', 'accept-encoding', 'user-agent',
                                                   'if-none-match', 'if-modified-since', 'if-range', 'range',
                                                   'referer', 'cache-control', 'connection'}
    assert proxied.headers['Range'] == 'bytes=0-9' and proxied.headers['If-None-Match'] == '"v1"'
    assert 'api_key=synthetic-param-key' in proxied.url and 'page=2' in proxied.url   # the tunnel hides the query
    assert not proxied.body
    assert 'synthetic' not in str(dict(proxied.headers))


def test_injected_getter_proxy_call_carries_only_public_headers(http):
    h, state = http
    get = getter(response(403, PLAIN_403), response())
    common.http_get(URL, get=get, data=b'synthetic-body', json={'q': 1}, files={'f': b'x'},
                    headers={'X-Api-Key': 'synthetic-header-key', 'User-Agent': 'synthetic-agent', 'Accept': '*/*'})
    proxied = get.call_args_list[1].kwargs
    assert not {'data', 'json', 'files', 'auth', 'cookies'} & set(proxied)
    assert proxied['headers'] == {'User-Agent': 'synthetic-agent', 'Accept': '*/*'}


HTTP_URL = 'http://agency.example.gov/feed'


@pytest.mark.parametrize('extra', [
    {'headers': {'X-Api-Key': 'synthetic-header-key'}},
    {'headers': {'X-Requested-With': 'XMLHttpRequest'}},
    {'params': {'api_key': 'synthetic'}},
    {'params': {'Signature': 'synthetic'}},
    {'params': {'subscription-key': 'synthetic'}},
    {'params': {'access_token': 'synthetic'}},
    {'url': HTTP_URL + '?token=synthetic'},
    {'url': HTTP_URL + '?X-Amz-Signature=synthetic&page=1'},
    {'url': HTTP_URL + '?KEY=synthetic'},
    {'auth': ('u', 'synthetic')},
    {'cookies': {'sid': 'synthetic'}},
])
@pytest.mark.parametrize('first', ['direct-403', 'no-connection'])
def test_plain_http_with_anything_private_gets_no_proxy_attempt(http, monkeypatch, extra, first):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    extra = dict(extra)
    url = extra.pop('url', HTTP_URL)
    direct = response(403, PLAIN_403, url=url)
    get = getter(direct if first == 'direct-403' else requests.ConnectTimeout(), response(body=b'read', url=url))
    if first == 'direct-403':
        assert common.http_get(url, get=get, **extra) is direct
    else:
        with pytest.raises(requests.ConnectTimeout):
            common.http_get(url, get=get, **extra)
    assert get.call_count == 1
    discover.assert_not_called()


def test_plain_http_session_with_cookies_gets_no_proxy_attempt(http, monkeypatch):
    from urllib3.response import HTTPResponse
    h, state = http
    sent = []

    class Adapter(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):
            sent.append(request)
            r = requests.Response()
            r.status_code, r.url, r.request = 403, request.url, request
            r.raw = HTTPResponse(body=io.BytesIO(PLAIN_403), preload_content=False)
            return r

        def close(self):
            pass

    adapter = Adapter()
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    with requests.Session() as session:
        session.cookies.set('sid', 'synthetic-session-cookie', domain='agency.example.gov')
        assert common.http_get(HTTP_URL, get=session.get).status_code == 403
    assert len(sent) == 1


@pytest.mark.parametrize('params', [{'page': 2, 'monkey': 'x', 'keyword': 'sewage'}, None])
def test_plain_http_with_public_headers_and_params_is_proxied(http, params):
    h, state = http
    get = getter(response(403, PLAIN_403, url=HTTP_URL), response(body=b'read', url=HTTP_URL))
    got = common.http_get(HTTP_URL, get=get, params=params,
                          headers={'User-Agent': 'synthetic-agent', 'Accept': '*/*', 'Range': 'bytes=0-9'})
    assert got.content == b'read' and routes(get) == ['direct', '18888']


# Re-read 2026-11-30 (P2): a 403 longer than the recognizer's window is in doubt: no proxy attempt.
@pytest.mark.parametrize('tail', [b'<p>Please complete the security check.</p>', b'<p>Forbidden.</p>'])
def test_a_403_longer_than_the_recognizer_window_is_not_retried(http, monkeypatch, tail):
    h, state = http
    discover = Mock(wraps=state.proxy)
    monkeypatch.setattr(state, 'proxy', discover)
    body = (b'<html><head><title>Forbidden</title><script>var x = "' + b'a' * (160 * 1024) + b'";</script></head>'
            b'<body>' + tail + b'</body></html>')
    direct = response(403, body)
    get = getter(direct, response(body=b'read'))
    assert common.http_get(URL, get=get) is direct
    assert get.call_count == 1
    discover.assert_not_called()
