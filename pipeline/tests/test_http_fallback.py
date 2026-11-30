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


@pytest.fixture
def http(monkeypatch):
    import http_fallback as h
    monkeypatch.setenv('WEBSHARE_API', 'synthetic-api-value')
    monkeypatch.delenv('WEBSHARE_SOCKET', raising=False)
    monkeypatch.delenv('GITHUB_ACTIONS', raising=False)
    monkeypatch.setattr(h.time, 'sleep', lambda _: None)
    manager = h.ProxyState(limit=300_000_000)
    manager.loaded = True
    manager.proxies = {'proxy-datacenter': 'http://synthetic-user:synthetic-pass@192.0.2.90:18888',
                       'proxy-isp': 'http://synthetic-user:synthetic-pass@192.0.2.91:18889'}
    monkeypatch.setattr(h, '_state', manager)
    h.take_route()
    h.take_barriers()
    return h, manager


def getter(*answers):
    return Mock(side_effect=answers)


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
    assert len(calls) == 3
    assert {c[1]['params']['plan_id'] for c in calls[1:]} == {1, 2}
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
    assert ('Cookie' in sent[2].headers) is (not cross_host)
    assert ('Authorization' in sent[2].headers) is (not cross_host)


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
