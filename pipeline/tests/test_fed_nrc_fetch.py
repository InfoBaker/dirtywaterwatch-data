"""How the NRC reader asks nrc.uscg.mil for its annual workbooks (production run 46224585867, 2026-11-29).

That run read 2014, 2015 and 2017; the ten other years failed at connection setup ("reset") and waited a week.
Runner probes the same morning: full downloads succeed, then new TLS handshakes fail (curl exit 35) after several
large files in quick succession, while small pages answer every time. Bodies that started always arrived whole.
"""
from datetime import UTC, datetime, timedelta
import json
import re

import pytest
import requests
from test_fed_nrc import N, workbook

T0 = datetime(2026, 11, 29, 5, tzinfo=UTC)


@pytest.fixture(autouse=True)
def no_raw_copies(monkeypatch):
    monkeypatch.setattr(N, 'save_raw', lambda *a: None)


def files(tmp_path):
    return tmp_path / 'events.json', tmp_path / 'state.json'


def fresh_state(state, since=2020):
    state.write_text(json.dumps({'backfill_requested': True, 'years': {}}))
    return ['--since-year', str(since)]


def test_missing_years_are_bounded_per_run_current_year_first(tmp_path):
    out, state = files(tmp_path)
    opts = fresh_state(state, 2020)
    calls = []

    def fetch(year, headers):
        calls.append(year)
        return 200, workbook(), {}
    assert N.run(opts, fetch=fetch, now=T0, out_path=out, state_path=state, sleep=lambda s: None) == 1
    assert calls == [2026, 2020]
    data = json.loads(out.read_text())
    assert data['ok'] is False and data['meta']['missing_years'] == [2021, 2022, 2023, 2024, 2025]
    assert '5 annual files not read yet' in data['error']
    N.run(opts, fetch=fetch, now=T0 + timedelta(hours=1), out_path=out, state_path=state, sleep=lambda s: None)
    assert calls == [2026, 2020, 2021, 2022]
    for hour in (2, 3):
        N.run(opts, fetch=fetch, now=T0 + timedelta(hours=hour), out_path=out, state_path=state, sleep=lambda s: None)
    assert calls[4:] == [2023, 2024, 2025]
    data = json.loads(out.read_text())
    assert data['ok'] is True and data['meta']['missing_years'] == [] and data['error'] is None


def test_transport_failure_is_retried_next_run_with_backoff_and_stops_the_run(tmp_path):
    out, state = files(tmp_path)
    opts = fresh_state(state, 2025)
    state.write_text(json.dumps({'backfill_requested': True, 'years': {
        '2026': {'complete': True, 'checked_at': T0.isoformat()}}}))
    out.write_text(json.dumps({'records': [], 'ok': True, 'last_ok_at': '2026-11-29T05:00:00Z'}))
    calls = []

    def fetch(year, headers):
        calls.append(year)
        raise requests.ConnectionError('Connection aborted. ConnectionResetError(54, Connection reset by peer)')

    def at(hours):
        return N.run(opts, fetch=fetch, now=T0 + timedelta(hours=hours), out_path=out, state_path=state,
                     sleep=lambda s: None)
    assert at(0) == 1 and calls == [2025]
    year = json.loads(state.read_text())['years']['2025']
    assert year['transport_failures'] == 1 and 'reset' in year['error']
    assert datetime.fromisoformat(year['retry_after']) - T0 <= timedelta(hours=1)
    at(1)                     # the next hourly run
    assert calls == [2025, 2025]
    at(2)                     # second failure: two hours
    assert calls == [2025, 2025]
    at(3)
    assert calls == [2025, 2025, 2025]
    assert json.loads(state.read_text())['years']['2025']['transport_failures'] == 3
    # never longer than a day for a host that does not answer
    year = json.loads(state.read_text())['years']['2025']
    year['transport_failures'] = 12
    saved = json.loads(state.read_text()); saved['years']['2025'] = year; state.write_text(json.dumps(saved))
    at(30)
    retry = datetime.fromisoformat(json.loads(state.read_text())['years']['2025']['retry_after'])
    assert retry - (T0 + timedelta(hours=30)) <= timedelta(hours=24)


def test_transport_failure_ends_the_run_without_trying_other_years(tmp_path):
    out, state = files(tmp_path)
    opts = fresh_state(state, 2024)
    calls = []

    def fetch(year, headers):
        calls.append(year)
        raise requests.ConnectionError('Connection reset by peer')
    N.run(opts, fetch=fetch, now=T0, out_path=out, state_path=state, sleep=lambda s: None)
    assert calls == [2026]


def test_success_clears_the_backoff(tmp_path):
    out, state = files(tmp_path)
    opts = ['--since-year', '2026']
    state.write_text(json.dumps({'years': {'2026': {'error': 'ConnectionError: reset at nrc.uscg.mil',
        'transport_failures': 2, 'last_attempt_at': '2026-11-29T00:00:00Z',
        'retry_after': '2026-11-29T04:00:00+00:00'}}}))
    N.run(opts, fetch=lambda y, h: (200, workbook(), {}), now=T0, out_path=out, state_path=state)
    year = json.loads(state.read_text())['years']['2026']
    assert year['complete'] and not {'error', 'retry_after', 'transport_failures'} & set(year)


def test_unreadable_answer_still_waits_a_week(tmp_path):
    out, state = files(tmp_path)
    opts = fresh_state(state, 2026)
    calls = []

    def fetch(year, headers):
        calls.append(year)
        return 200, b'<html>Service unavailable</html>', {}
    N.run(opts, fetch=fetch, now=T0, out_path=out, state_path=state, sleep=lambda s: None)
    year = json.loads(state.read_text())['years']['2026']
    assert 'transport_failures' not in year
    assert datetime.fromisoformat(year['retry_after']) - T0 == timedelta(days=7)
    N.run(opts, fetch=fetch, now=T0 + timedelta(hours=5), out_path=out, state_path=state, sleep=lambda s: None)
    assert calls == [2026]


def test_saved_week_long_clock_for_a_reset_is_shortened(tmp_path):
    # The production state after run 46224585867: ten years waiting until 2026-12-06 for a connection reset.
    out, state = files(tmp_path)
    out.write_text(json.dumps({'records': [], 'ok': False, 'last_ok_at': None}))
    state.write_text(json.dumps({'backfill_requested': True, 'years': {
        str(y): {'last_attempt_at': '2026-11-29T04:37:40Z', 'error': 'ConnectionError: reset at nrc.uscg.mil',
                 'retry_after': '2026-12-06T04:37:40.187716+00:00'} for y in (2025, 2026)}}))
    calls = []

    def fetch(year, headers):
        calls.append(year)
        return 200, workbook(), {}
    N.run(['--since-year', '2025'], fetch=fetch, now=datetime(2026, 11, 29, 5, 30, tzinfo=UTC),
          out_path=out, state_path=state, sleep=lambda s: None)
    assert calls == [2026, 2025]


class Server:
    """An IIS-like static file: ranges, If-Range, ETag and conditional requests."""

    def __init__(self, body, etag='"v1"', fail=(), modified='Thu, 18 Apr 2024 13:37:23 GMT'):
        self.body, self.etag, self.fail, self.seen, self.modified = body, etag, list(fail), [], modified

    def get(self, url, headers=None, timeout=None, **kwargs):
        headers = dict(headers or {})
        self.seen.append({k: v for k, v in headers.items() if k != 'User-Agent'})
        if self.fail and self.fail[0] == len(self.seen):
            self.fail.pop(0)
            raise requests.exceptions.ChunkedEncodingError('Connection broken: IncompleteRead')
        base = {k: v for k, v in {'ETag': self.etag, 'Last-Modified': self.modified,
                                  'Accept-Ranges': 'bytes'}.items() if v}
        if self.etag and headers.get('If-None-Match') == self.etag:
            return answer(304, b'', base)
        m = re.fullmatch(r'bytes=(\d+)-(\d+)', headers.get('Range', ''))
        if not m or ('If-Range' in headers and headers['If-Range'] not in (self.etag, self.modified)):
            return answer(200, self.body, {**base, 'Content-Length': str(len(self.body))})
        start, end = int(m.group(1)), min(int(m.group(2)), len(self.body) - 1)
        return answer(206, self.body[start:end + 1],
                      {**base, 'Content-Range': f'bytes {start}-{end}/{len(self.body)}'})


def answer(code, content, headers):
    r = requests.models.Response()
    r.status_code, r._content, r._content_consumed = code, content, True
    r.headers.update(headers)
    r.url = N.url(2016)
    return r


@pytest.fixture
def direct(monkeypatch):
    monkeypatch.delenv('WEBSHARE_API', raising=False)
    monkeypatch.delenv('WEBSHARE_SOCKET', raising=False)
    monkeypatch.setattr(N, 'CHUNK_BYTES', 10)


def test_ranged_parts_resume_an_interrupted_body(direct):
    blob = bytes(range(35))
    server = Server(blob, fail=[2])          # the second part breaks once mid-body
    waits = []
    code, content, headers = N.fetch_year(2016, {}, get=server.get, sleep=waits.append)
    assert (code, content) == (200, blob) and headers['ETag'] == '"v1"'
    assert [s.get('Range') for s in server.seen] == ['bytes=0-9', 'bytes=10-19', 'bytes=10-19',
                                                      'bytes=20-29', 'bytes=30-34']
    assert all(s.get('If-Range') == '"v1"' for s in server.seen[1:])
    assert waits and all(w <= 30 for w in waits)


def test_connection_reset_at_setup_is_tried_again_after_a_pause(direct):
    server = Server(bytes(35))
    calls = []

    def get(url, headers=None, **kw):
        calls.append(headers.get('Range'))
        if len(calls) == 1:
            raise requests.ConnectionError('Connection aborted. ConnectionResetError(54, Connection reset by peer)')
        return server.get(url, headers=headers, **kw)
    waits = []
    assert N.fetch_year(2016, {}, get=get, sleep=waits.append)[:2] == (200, bytes(35))
    assert calls[:2] == ['bytes=0-9', 'bytes=0-9'] and waits == [10]


def test_interrupted_part_gives_up_after_bounded_retries(direct):
    server = Server(bytes(35), fail=[2, 3, 4, 5])
    with pytest.raises(requests.RequestException) as e:
        N.fetch_year(2016, {}, get=server.get, sleep=lambda s: None)
    assert N.transient(e.value)
    assert len(server.seen) == 1 + 1 + N.BODY_RETRIES


def test_file_changed_between_parts_takes_the_whole_new_file(direct):
    server = Server(bytes(35))
    first = server.get

    def get(url, headers=None, **kw):
        r = first(url, headers=headers, **kw)
        server.body, server.etag = b'new file, whole', '"v2"'   # replaced after the first part
        return r
    code, content, headers = N.fetch_year(2016, {}, get=get, sleep=lambda s: None)
    assert (code, content, headers['ETag']) == (200, b'new file, whole', '"v2"')


def test_conditional_and_unranged_answers(direct):
    server = Server(bytes(35))
    assert N.fetch_year(2016, {'If-None-Match': '"v1"'}, get=server.get)[0] == 304
    assert server.seen[0]['If-None-Match'] == '"v1"' and server.seen[0]['Range'] == 'bytes=0-9'

    def unranged(url, headers=None, **kw):
        return answer(200, b'whole', {'ETag': '"v1"'})
    assert N.fetch_year(2016, {}, get=unranged)[:2] == (200, b'whole')


def test_reads_go_through_the_shared_transport(monkeypatch):
    seen = []

    def offline(*a, **k):
        raise AssertionError('a test never reads the network')
    monkeypatch.setattr(requests, 'get', offline)
    monkeypatch.setattr(requests.Session, 'get', offline)

    def shared(url, *, get=None, source_id=None, **kwargs):
        seen.append((url, source_id))
        return answer(200, b'whole', {})
    monkeypatch.setattr(N, 'http_get', shared)
    N.fetch_year(2016, {})
    assert seen == [(N.url(2016), N.SOURCE_ID)]


def test_default_run_reuses_one_connection_for_every_part(tmp_path, monkeypatch):
    out, state = files(tmp_path)
    getters = []

    def fetch_year(year, headers, *, get=None, sleep=None):
        getters.append(get)
        return 200, workbook(), {}
    monkeypatch.setattr(N, 'fetch_year', fetch_year)
    N.run(fresh_state(state, 2025), now=T0, out_path=out, state_path=state, sleep=lambda s: None)
    assert len(getters) == 2 and getters[0].__self__ is getters[1].__self__
    assert isinstance(getters[0].__self__, requests.Session)


@pytest.mark.parametrize('error,want', [
    (requests.ConnectionError('Connection aborted. ConnectionResetError(54)'), True),
    (requests.exceptions.SSLError('EOF occurred in violation of protocol'), True),
    (requests.ConnectTimeout('timed out'), True),
    (requests.exceptions.ChunkedEncodingError('IncompleteRead'), True),
    (requests.exceptions.SSLError('certificate verify failed: CERTIFICATE_VERIFY_FAILED'), False),
    (ValueError('NRC workbook is incomplete or empty'), False),
])
def test_transient_kinds(error, want):
    assert N.transient(error) is want


@pytest.mark.parametrize('words,want', [('reset at nrc.uscg.mil', True), ('tls at nrc.uscg.mil', True),
    ('timeout at nrc.uscg.mil', True), ('HTTP 200 at nrc.uscg.mil; incomplete response', True),
    ('HTTP 503 at nrc.uscg.mil', True), ('HTTP 403 at nrc.uscg.mil', False), ('redirects at nrc.uscg.mil', False)])
def test_shared_transport_errors_are_classified_by_their_fixed_words(words, want):
    from http_fallback import ProxyFetchError, BotCheck
    assert N.transient(ProxyFetchError(words)) is want
    assert N.transient(BotCheck('bot check at nrc.uscg.mil')) is False


def test_server_errors_are_transient_but_refusals_are_not():
    def status(code):
        r = answer(code, b'', {})
        return requests.HTTPError(f'{code}', response=r)
    assert N.transient(status(503)) and N.transient(status(429))
    assert not N.transient(status(404)) and not N.transient(status(403))


# Review of 2ef51176 (2026-11-29), five findings.

def test_last_modified_alone_never_joins_parts(direct):
    # 1. A date cannot tell two versions written in the same second apart: without a strong ETag, one request.
    blob = bytes(range(35))
    server = Server(blob, etag=None)
    code, content, headers = N.fetch_year(2016, {}, get=server.get, sleep=lambda s: None)
    assert (code, content) == (200, blob)
    assert server.seen[0]['Range'] == 'bytes=0-9'
    assert len(server.seen) == 2 and 'Range' not in server.seen[1] and 'If-Range' not in server.seen[1]


def test_weak_etag_never_joins_parts(direct):
    server = Server(bytes(35), etag='W/"v1"')
    assert N.fetch_year(2016, {}, get=server.get, sleep=lambda s: None)[1] == bytes(35)
    assert len(server.seen) == 2 and 'If-Range' not in server.seen[1]


@pytest.mark.parametrize('failures', [40, 10**6])
def test_backoff_never_overflows_after_many_failures(tmp_path, failures):
    # 2. 50 minutes * 2**39 does not fit a timedelta; the cap applies to the exponent first.
    out, state = files(tmp_path)
    state.write_text(json.dumps({'years': {'2026': {'error': 'ConnectionError: reset at nrc.uscg.mil',
        'transport_failures': failures, 'last_attempt_at': '2026-11-28T00:00:00Z',
        'retry_after': '2026-11-28T00:00:00+00:00'}}}))

    def fetch(year, headers):
        raise requests.ConnectionError('Connection reset by peer')
    assert N.run(['--since-year', '2026'], fetch=fetch, now=T0, out_path=out, state_path=state) == 1
    year = json.loads(state.read_text())['years']['2026']
    assert year['transport_failures'] == failures + 1
    assert datetime.fromisoformat(year['retry_after']) - T0 == N.TRANSIENT_MAX


def busy(code, after):
    def get(url, headers=None, **kw):
        return answer(code, b'busy', {'Retry-After': after})
    return get


@pytest.mark.parametrize('code', [429, 503])
def test_long_retry_after_ends_the_read_without_in_run_retries(direct, code):
    # 3. A server asking for two minutes is not asked again in 10 and 20 seconds.
    calls, waits = [], []
    get = busy(code, '120')

    def counted(url, headers=None, **kw):
        calls.append(1)
        return get(url, headers=headers, **kw)
    with pytest.raises(requests.RequestException) as e:
        N.fetch_year(2016, {}, get=counted, sleep=waits.append)
    assert len(calls) == 1 and waits == [] and e.value.retry_after == 120


def test_short_retry_after_is_waited_within_the_run(direct):
    server = Server(bytes(35)); calls = []

    def get(url, headers=None, **kw):
        calls.append(1)
        if len(calls) == 1:
            return answer(503, b'busy', {'Retry-After': '5'})
        return server.get(url, headers=headers, **kw)
    waits = []
    assert N.fetch_year(2016, {}, get=get, sleep=waits.append)[1] == bytes(35)
    assert waits == [10]


def test_retry_after_as_a_date(direct):
    later = (datetime.now(UTC) + timedelta(hours=3)).strftime('%a, %d %b %Y %H:%M:%S GMT')
    with pytest.raises(requests.RequestException) as e:
        N.fetch_year(2016, {}, get=busy(429, later), sleep=lambda s: None)
    assert 3 * 3600 - 120 <= e.value.retry_after <= 3 * 3600


@pytest.mark.parametrize('value', ['soon', '-5', ''])
def test_invalid_retry_after_keeps_the_in_run_retries(direct, value):
    waits = []
    with pytest.raises(requests.RequestException) as e:
        N.fetch_year(2016, {}, get=busy(503, value), sleep=waits.append)
    assert waits == [10, 20] and getattr(e.value, 'retry_after', None) is None


def test_retry_after_sets_the_year_clock_and_ends_the_run(tmp_path, direct):
    out, state = files(tmp_path)
    opts = fresh_state(state, 2025)
    calls = []

    def get(url, headers=None, **kw):
        calls.append(url)
        return answer(503, b'busy', {'Retry-After': '7200'})
    N.run(opts, fetch=lambda y, h: N.fetch_year(y, h, get=get, sleep=lambda s: None), now=T0,
          out_path=out, state_path=state, sleep=lambda s: None)
    years = json.loads(state.read_text())['years']; year = years['2026']
    assert len(calls) == 1 and 'error' not in years.get('2025', {})
    assert datetime.fromisoformat(year['retry_after']) - T0 >= timedelta(hours=2)
    assert year['transport_failures'] == 1 and '503' in year['error']


def test_retry_after_is_read_before_the_shared_transport_replaces_a_refusal(monkeypatch):
    # The proxied path hands back a safe response without headers; the caller's response hook sees the original.
    from http_fallback import ProxyFetchError

    def shared(url, *, get=None, source_id=None, hooks=None, **kwargs):
        original = answer(429, b'busy', {'Retry-After': '3600'})
        for hook in (hooks or {}).get('response', []):
            hook(original)
        safe = answer(429, b'HTTP 429', {})

        def refuse():
            raise ProxyFetchError('HTTP 429 at nrc.uscg.mil')
        safe.raise_for_status = refuse
        return safe
    monkeypatch.setattr(N, 'http_get', shared)
    with pytest.raises(ProxyFetchError) as e:
        N.fetch_year(2016, {}, sleep=lambda s: None)
    assert e.value.retry_after == 3600 and N.transient(e.value)


def test_wrong_part_start_is_retried_inside_the_part_loop(direct):
    # 4. A 206 whose length matches its own Content-Range but not the range asked for.
    server = Server(bytes(range(35))); calls = []

    def get(url, headers=None, **kw):
        calls.append(headers.get('Range'))
        if len(calls) == 2:
            return answer(206, bytes(10), {'ETag': '"v1"', 'Content-Range': 'bytes 0-9/35'})
        return server.get(url, headers=headers, **kw)
    waits = []
    assert N.fetch_year(2016, {}, get=get, sleep=waits.append)[1] == bytes(range(35))
    assert calls[1] == calls[2] == 'bytes=10-19' and waits == [10]


def test_wrong_first_part_start_is_retried_too(direct):
    server = Server(bytes(range(35))); calls = []

    def get(url, headers=None, **kw):
        calls.append(headers.get('Range'))
        if len(calls) == 1:
            return answer(206, bytes(10), {'ETag': '"v1"', 'Content-Range': 'bytes 10-19/35'})
        return server.get(url, headers=headers, **kw)
    assert N.fetch_year(2016, {}, get=get, sleep=lambda s: None)[1] == bytes(range(35))
    assert calls[:2] == ['bytes=0-9', 'bytes=0-9']


def test_refused_connection_is_retried_soon_and_the_text_says_so():
    # 5. A refused connection is a connection-phase failure (decision 65's fallback; a restarting host); an HTTP
    # refusal is not. Code and text agree.
    from http_fallback import ProxyFetchError
    assert N.transient(requests.ConnectionError('Failed to establish a new connection: [Errno 61] Connection refused'))
    assert N.transient(ProxyFetchError('refused at nrc.uscg.mil'))
    assert 'refused' in N.TRANSIENT_KINDS
    doc = ' '.join(N.transient.__doc__.split())
    assert 'a refused connection' in doc and 'an HTTP refusal (403)' in doc
