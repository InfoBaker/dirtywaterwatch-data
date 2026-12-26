"""The residential tier (2026-12-06): Webshare's rotating residential plan, tried third and only for allow-listed hosts,
under a day's and a run's byte caps, with conditional reads, an interval for a file with no validator, and one sticky
session for an APEX report's whole read. Refresh 47651192570: www.tn.gov and dataviewers.tdec.tn.gov were refused by the
runner and both other tiers. Synthetic credentials only; no live network.
"""
import io
import json
import re
import tempfile
from email.message import Message
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
from urllib3.response import HTTPResponse

import common
from test_http_fallback import PLAIN_403, getter, http, response, routes  # noqa: F401 (fixture)

DC = 'http://synthetic-user:synthetic-pass@192.0.2.90:18888'
ISP = 'http://synthetic-user:synthetic-pass@192.0.2.91:18889'
BASE, PASSWORD = 'synthbase', 'synth-res-pass'
PDF_URL = 'https://www.tn.gov/content/dam/tn/environment/water/watershed-planning/wr_wq_fish-advisories.pdf'
TDEC = 'https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34140'
SESSION_URL = TDEC + ':1234567890123:::::'
CSV_URL = TDEC + ':1234567890123:CSV::::'
SECRETS = ('synthetic-api-value', 'synthetic-user', 'synthetic-pass', BASE, PASSWORD, 'p.webshare.io', '192.0.2.',
           '18888', '18889', ':80')
FIX = common.ROOT / 'pipeline' / 'tests' / 'fixtures'


@pytest.fixture
def res(http, monkeypatch, tmp_path):
    h, state = http
    state.proxies, state.spares = {'proxy-datacenter': DC, 'proxy-isp': ISP}, {}
    state.residential_login = (BASE, PASSWORD)
    hosts = tmp_path / 'hosts.json'
    hosts.write_text(json.dumps({'hosts': {
        'www.tn.gov': {'reason': 'refused by the runner and both tiers (synthetic)', 'session': False},
        'dataviewers.tdec.tn.gov': {'reason': 'an APEX report refused by both tiers (synthetic)', 'session': True},
        'hourly.example.gov': {'reason': 'a host with its own interval', 'min_interval_hours': 1},
        'noreason.example.gov': {'session': False},
    }}))
    monkeypatch.setattr(h, 'RESIDENTIAL_HOSTS', hosts)
    monkeypatch.setattr(h, 'RESIDENTIAL_DIR', tmp_path / 'state')
    monkeypatch.setattr(h, '_announced_here', set())
    # Webshare's statistics (one call a run): none used today unless a test says otherwise; never the network
    monkeypatch.setattr(h.ProxyState, '_webshare_today', lambda self: 0)
    h._hosts_cache.clear()
    h.take_barriers('tn-test')
    return h, state


def lines(capsys):
    return [line for line in capsys.readouterr().out.splitlines() if line.startswith('fallback:')]


def residential_users(get):
    """The username of each residential call (the sticky session's), in order."""
    out = []
    for c in get.call_args_list:
        proxy = (c.kwargs.get('proxies') or {}).get('https') or ''
        if 'p.webshare.io' in proxy:
            out.append(re.match(r'http://([^:]+):', proxy).group(1))
    return out


def refused(n=3):
    return [response(403, PLAIN_403, url=PDF_URL) for _ in range(n)]


def no_leak(text):
    for secret in SECRETS:
        assert secret not in text, secret


# ------------------------------------------------------------------ the tier order and the allow list

def test_an_allowed_host_is_read_through_residential_after_both_tiers_refuse(res, capsys):
    h, state = res
    get = getter(*refused(), response(body=b'%PDF-1.7 list', url=PDF_URL))
    got = common.http_get(PDF_URL, get=get, source_id='tn-test')
    assert got.status_code == 200 and got.content == b'%PDF-1.7 list'
    assert routes(get) == ['direct', '18888', '18889', '80']
    [user] = residential_users(get)
    assert re.fullmatch(BASE + r'-us-\d{9}', user)          # Webshare's sticky form: {base}-{country}-{session}
    assert h.take_route('tn-test') == 'proxy-residential'
    [line] = lines(capsys)
    assert line.startswith('fallback: www.tn.gov plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP 403; '
                           'proxy-residential HTTP 200 (read); residential 0.01 MB, 0.01 MB of 20 MB today')
    no_leak(line)


def test_a_host_not_on_the_list_never_uses_residential(res, capsys):
    h, state = res
    url = 'https://agency.example.gov/r.csv'
    get = getter(*[response(403, PLAIN_403, url=url) for _ in range(3)], response(url=url))
    assert common.http_get(url, get=get).status_code == 403
    assert routes(get) == ['direct', '18888', '18889']
    assert lines(capsys) == ['fallback: agency.example.gov plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP 403; '
                             'ended unread']
    assert not (h.RESIDENTIAL_DIR / 'ledger.json').exists()


def test_a_listed_host_without_a_written_reason_is_not_allowed(res):
    h, state = res
    url = 'https://noreason.example.gov/r.csv'
    get = getter(*[response(403, PLAIN_403, url=url) for _ in range(3)], response(url=url))
    assert common.http_get(url, get=get).status_code == 403
    assert routes(get) == ['direct', '18888', '18889']
    assert h.residential_hosts().keys() == {'www.tn.gov', 'dataviewers.tdec.tn.gov', 'hourly.example.gov'}


def test_a_missing_allow_list_allows_no_host(res, tmp_path, monkeypatch):
    h, state = res
    monkeypatch.setattr(h, 'RESIDENTIAL_HOSTS', tmp_path / 'absent.json')
    get = getter(*refused(), response(url=PDF_URL))
    assert common.http_get(PDF_URL, get=get).status_code == 403
    assert routes(get) == ['direct', '18888', '18889']


@pytest.mark.parametrize('second,expected', [
    (lambda: response(url=PDF_URL), ['direct', '18888']),                        # the data centre read it
    (lambda: response(404, b'gone', url=PDF_URL), ['direct', '18888']),         # an answer that is not a 403
    (lambda: response(202, b'', {'x-amzn-waf-action': 'challenge'}, url=PDF_URL), ['direct', '18888']),  # a bot check
])
def test_residential_comes_only_after_both_tiers_fail(res, second, expected):
    h, state = res
    get = getter(response(403, PLAIN_403, url=PDF_URL), second(), response(url=PDF_URL), response(url=PDF_URL))
    common.http_get(PDF_URL, get=get, source_id='tn-test')
    assert routes(get) == expected


def test_no_connection_then_refusals_reach_residential(res, capsys):
    # the runner on 2026-12-06: www.tn.gov reset the connection; the data centre failed TLS, then 403; the ISP 403
    h, state = res
    get = getter(requests.ConnectTimeout(), requests.ConnectTimeout(), *refused(1), response(body=b'pdf', url=PDF_URL))
    assert common.http_get(PDF_URL, get=get).content == b'pdf'
    assert routes(get) == ['direct', '18888', '18889', '80']
    assert lines(capsys)[0].startswith('fallback: www.tn.gov no connection (timeout); proxy-datacenter no connection '
                                       '(timeout); proxy-isp HTTP 403; proxy-residential HTTP 200 (read)')


def test_a_spent_run_budget_skips_residential_too(res):
    h, state = res
    state.limit = 0
    get = getter(*refused(1), response(url=PDF_URL))
    assert common.http_get(PDF_URL, get=get).status_code == 403
    assert routes(get) == ['direct']


def test_no_residential_plan_says_so(res, capsys):
    h, state = res
    state.residential_login = None
    get = getter(*refused(), response(url=PDF_URL))
    assert common.http_get(PDF_URL, get=get).status_code == 403
    assert lines(capsys)[0].startswith('fallback: www.tn.gov plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP 403; '
                                       'proxy-residential no plan; ended unread')


# ------------------------------------------------------------------ a read kept off the tier (get(residential=False))

def test_a_read_kept_off_the_residential_tier_ends_after_the_isp_tier(res, capsys):
    h, state = res
    get = getter(*refused(), response(body=b'%PDF-1.7 list', url=PDF_URL))
    got = common.http_get(PDF_URL, get=get, source_id='tn-test', residential=False)
    assert got.status_code == 403 and routes(get) == ['direct', '18888', '18889']     # the allowed host's tier unused
    assert residential_users(get) == [] and not (h.RESIDENTIAL_DIR / 'ledger.json').exists()
    assert lines(capsys) == ['fallback: www.tn.gov plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP 403; '
                             'ended unread']
    assert all('residential' not in c.kwargs for c in get.call_args_list)   # the switch never reaches a request
    assert h._residential_ok.get() is True                                  # and holds for that read only


def test_a_read_kept_off_the_tier_is_read_through_the_isp_tier_as_before(res):
    h, state = res
    get = getter(*refused(2), response(body=b'pdf', url=PDF_URL))
    assert common.http_get(PDF_URL, get=get, source_id='tn-test', residential=False).content == b'pdf'
    assert routes(get) == ['direct', '18888', '18889'] and h.take_route('tn-test') == 'proxy-isp'


def test_a_residential_session_is_not_used_by_a_read_kept_off_the_tier(res):
    h, state = res
    pin = {'tier': h.RESIDENTIAL, 'session': 123456789, 'jar': requests.cookies.RequestsCookieJar()}
    h._set_pin('tn-test', 'dataviewers.tdec.tn.gov', pin)
    get = getter(response(url=CSV_URL))
    with pytest.raises(h.ProxyFetchError, match='residential tier not asked at dataviewers.tdec.tn.gov'):
        common.http_get(CSV_URL, get=get, source_id='tn-test', residential=False)
    assert get.call_count == 0 and h._pin_of('tn-test', 'dataviewers.tdec.tn.gov') is pin   # nothing sent; kept


TDEC_PAGE = 'https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34251:::NO::P34251_ROW_ID:1'
TDEC_CAFO = 'https://dataviewers.tdec.tn.gov/dataviewers/f?p=2005:34001'


def read_through_every_tier(url, source_id):
    """A default read of an allowed host that the runner, the data centre and the ISP refuse: its routes."""
    get = getter(*[response(403, PLAIN_403, url=url) for _ in range(3)], response(body=b'report', url=url))
    got = common.http_get(url, get=get, source_id=source_id)
    return routes(get), got.status_code


def test_a_read_kept_off_the_tier_leaves_no_verdict_and_the_hosts_other_readers_keep_every_tier(res, capsys):
    h, state = res
    get = getter(*[response(403, PLAIN_403, url=TDEC_PAGE) for _ in range(3)])
    assert common.http_get(TDEC_PAGE, get=get, source_id='tn-pages', residential=False).status_code == 403
    assert routes(get) == ['direct', '18888', '18889'] and state.refused('dataviewers.tdec.tn.gov') is None
    assert lines(capsys) == ['fallback: dataviewers.tdec.tn.gov plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP '
                             '403; ended unread']
    # TDEC's Events Report and the permits report later in the same run: every tier, the residential one included
    assert read_through_every_tier(TDEC, 'tn-tdec-events-report') == (['direct', '18888', '18889', '80'], 200)
    assert read_through_every_tier(TDEC_CAFO, 'tn-tdec-cafo') == (['direct', '18888', '18889', '80'], 200)


def test_a_default_read_every_tier_refused_still_leaves_its_verdict(res):
    h, state = res
    get = getter(*[response(403, PLAIN_403, url=TDEC_PAGE) for _ in range(4)])
    assert common.http_get(TDEC_PAGE, get=get, source_id='tn-pages').status_code == 403
    assert routes(get) == ['direct', '18888', '18889', '80'] and state.refused('dataviewers.tdec.tn.gov') == ''
    assert read_through_every_tier(TDEC, 'tn-tdec-events-report') == (['direct'], 403)    # the run's verdict


def test_a_read_kept_off_the_tier_on_a_host_not_allowed_it_still_leaves_its_verdict(res):
    h, state = res
    url = 'https://agency.example.gov/r.csv'
    get = getter(*[response(403, PLAIN_403, url=url) for _ in range(3)])
    assert common.http_get(url, get=get, source_id='tn-test', residential=False).status_code == 403
    assert routes(get) == ['direct', '18888', '18889'] and state.refused('agency.example.gov') == ''
    later = getter(response(403, PLAIN_403, url=url), response(url=url))
    assert common.http_get(url, get=later, source_id='other').status_code == 403 and routes(later) == ['direct']


@pytest.mark.parametrize('value', [False, None, 0, ''])
def test_a_false_value_keeps_the_read_off_the_tier(res, value):
    h, state = res
    get = getter(*refused(), response(body=b'pdf', url=PDF_URL))
    assert common.http_get(PDF_URL, get=get, source_id='tn-test', residential=value).status_code == 403
    assert routes(get) == ['direct', '18888', '18889']


@pytest.mark.parametrize('value', [True, 'default'])
def test_true_or_no_value_keeps_the_residential_tier(res, value):
    h, state = res
    get = getter(*refused(), response(body=b'pdf', url=PDF_URL))
    kw = {} if value == 'default' else {'residential': value}
    assert common.http_get(PDF_URL, get=get, source_id='tn-test', **kw).content == b'pdf'
    assert routes(get) == ['direct', '18888', '18889', '80']


def test_without_the_proxy_service_the_switch_is_not_passed_to_the_request(res, monkeypatch):
    monkeypatch.delenv('WEBSHARE_API', raising=False)
    get = getter(response(url=PDF_URL))
    assert common.http_get(PDF_URL, get=get, source_id='tn-test', residential=False).status_code == 200
    assert 'residential' not in get.call_args.kwargs


def test_a_residential_connection_failure_tries_another_session(res):
    h, state = res
    get = getter(*refused(), requests.ConnectTimeout(), response(body=b'pdf', url=PDF_URL))
    assert common.http_get(PDF_URL, get=get).content == b'pdf'
    first, second = residential_users(get)
    assert first != second                          # another session id: another exit address


def test_a_residential_403_ends_unread_with_the_first_refusal(res, capsys):
    h, state = res
    direct = response(403, PLAIN_403, url=PDF_URL)
    get = getter(direct, *refused(3))
    assert common.http_get(PDF_URL, get=get, source_id='tn-test') is direct
    assert lines(capsys)[0].startswith('fallback: www.tn.gov plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP 403; '
                                       'proxy-residential HTTP 403; ended unread; residential 0.01 MB')
    # the run remembers the host: a later 403 from it is answered at once
    later = getter(response(403, PLAIN_403, url=PDF_URL))
    assert common.http_get(PDF_URL, get=later).status_code == 403 and later.call_count == 1


# ------------------------------------------------------------------ the caps

def test_the_day_cap_ends_the_read_before_any_request(res, capsys):
    h, state = res
    state.res_caps = (1000, 6_000_000)
    state.residential_claim(1000)
    get = getter(*refused(), response(url=PDF_URL))
    assert common.http_get(PDF_URL, get=get).status_code == 403
    assert routes(get) == ['direct', '18888', '18889']
    assert lines(capsys)[0] == ('fallback: www.tn.gov plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP 403; '
                                'proxy-residential cap reached (day); ended unread; '
                                'residential 0.00 MB, 0.00 MB of 0.001 MB today')


def test_the_run_cap_ends_the_read(res, capsys):
    h, state = res
    state.res_caps = (20_000_000, 50_000)
    state.res_run = 50_000
    get = getter(*refused(), response(url=PDF_URL))
    assert common.http_get(PDF_URL, get=get).status_code == 403
    assert 'proxy-residential cap reached (run); ended unread' in lines(capsys)[0]


def test_a_stated_length_past_the_cap_is_never_read(res, capsys):
    h, state = res
    state.res_caps = (20_000_000, 100_000)
    big = response(body=b'x' * 200_000, headers={'Content-Length': '200000'}, url=PDF_URL)
    get = getter(*refused(), big)
    assert common.http_get(PDF_URL, get=get).status_code == 403
    assert big.raw.read.call_count == 0                       # the body was never read
    assert 'proxy-residential cap reached (run); ended unread' in lines(capsys)[0]
    # but its request and headers crossed the proxy: their overhead is counted (Luna review 2026-12-06, P1)
    assert state.residential_status()['run'] == h.REQUEST_OVERHEAD
    assert json.loads((h.RESIDENTIAL_DIR / 'ledger.json').read_text())['days'][h._today()] == h.REQUEST_OVERHEAD


def test_a_body_with_no_length_stops_at_the_cap(res, capsys):
    h, state = res
    state.res_caps = (20_000_000, 100_000)
    get = getter(*refused(), response(body=b'x' * 300_000, url=PDF_URL))
    assert common.http_get(PDF_URL, get=get).status_code == 403
    assert 'proxy-residential cap reached (run); ended unread' in lines(capsys)[0]
    assert state.residential_status()['run'] == 100_000      # what was reserved stays counted


def test_the_day_total_is_saved_and_read_by_the_next_run(res, monkeypatch):
    h, state = res
    get = getter(*refused(), response(body=b'y' * 5000, url=PDF_URL))
    common.http_get(PDF_URL, get=get)
    counted = h.REQUEST_OVERHEAD + 5000 + int(5000 * h.FRAMING)      # the request, the body and its TLS framing
    ledger = json.loads((h.RESIDENTIAL_DIR / 'ledger.json').read_text())
    assert ledger == {'days': {h._today(): counted}}
    nxt = h.ProxyState(limit=300_000_000)             # the next run: a new supervisor, the same saved state
    assert nxt.residential_status() == {'day': counted, 'day_cap': 20_000_000, 'run': 0, 'run_cap': 6_000_000,
                                        'stop': None, 'counted_by': 'webshare'}
    monkeypatch.setattr(h, '_today', lambda: '2099-01-01')
    assert nxt.residential_status()['day'] == 0           # a new UTC day starts empty


def test_the_caps_follow_the_environment(res, monkeypatch):
    h, state = res
    monkeypatch.setenv('WEBSHARE_RESIDENTIAL_DAY_BYTES', '5000000')
    monkeypatch.setenv('WEBSHARE_RESIDENTIAL_RUN_BYTES', 'nonsense')
    assert h.ProxyState(limit=1).res_caps == (5_000_000, h.RUN_BYTES)


def test_an_unreadable_ledger_counts_today_as_spent(res, capsys):
    h, state = res
    (h.RESIDENTIAL_DIR).mkdir(parents=True)
    (h.RESIDENTIAL_DIR / 'ledger.json').write_text('{not json')
    fresh = h.ProxyState(limit=1)
    assert fresh.residential_status()['stop'] == 'day'
    assert 'residential byte ledger unreadable; today counted as spent' in capsys.readouterr().out


def test_a_ledger_that_cannot_be_saved_turns_the_tier_off(res, monkeypatch, capsys):
    h, state = res
    def fail(*a, **k):
        raise OSError('read-only')
    monkeypatch.setattr(h, '_write_ledger', fail)
    assert state.residential_claim(100) == 0
    assert state.residential_status()['stop'] == 'run'
    assert 'residential byte ledger could not be saved' in capsys.readouterr().out


# ------------------------------------------------------------------ conditional reads and the interval

def test_validators_are_sent_back_and_a_304_returns_the_kept_copy(res, capsys):
    h, state = res
    validators = {'ETag': '"abc-123"', 'Last-Modified': 'Wed, 26 Aug 2026 14:00:00 GMT',
                  'Content-Type': 'application/pdf'}
    first = getter(*refused(), response(body=b'%PDF list v1', headers=validators, url=PDF_URL))
    assert common.http_get(PDF_URL, get=first, source_id='tn-test').content == b'%PDF list v1'
    assert 'If-None-Match' not in (first.call_args_list[-1].kwargs.get('headers') or {})
    h.take_barriers('tn-test')
    state.refusals.clear()
    second = getter(*refused(), response(304, b'', {'ETag': '"abc-123"'}, url=PDF_URL))
    got = common.http_get(PDF_URL, get=second, source_id='tn-test')
    sent = second.call_args_list[-1].kwargs['headers']
    assert sent['If-None-Match'] == '"abc-123"' and sent['If-Modified-Since'] == 'Wed, 26 Aug 2026 14:00:00 GMT'
    assert all('If-None-Match' not in (c.kwargs.get('headers') or {}) for c in second.call_args_list[:-1])
    assert got.status_code == 200 and got.content == b'%PDF list v1'
    assert got.headers['Content-Type'] == 'application/pdf'
    got.raise_for_status()
    out = lines(capsys)
    assert 'proxy-residential HTTP 304 (not modified) (read)' in out[-1]
    no_leak('\n'.join(out))


def test_an_apache_compressed_etag_is_also_sent_without_its_suffix(res):
    # www.tn.gov on 2026-12-06: '"900df-659dfeda73000-gzip"' sent back alone answered 200 with the whole list again
    h, state = res
    tag = '"900df-659dfeda73000-gzip"'
    first = getter(*refused(), response(body=b'v1', headers={'ETag': tag, 'Content-Encoding': 'gzip'}, url=PDF_URL))
    common.http_get(PDF_URL, get=first)
    state.refusals.clear()
    second = getter(*refused(), response(304, b'', url=PDF_URL))
    assert common.http_get(PDF_URL, get=second).content == b'v1'
    assert second.call_args_list[-1].kwargs['headers']['If-None-Match'] == f'{tag}, "900df-659dfeda73000"'
    assert h._if_none_match('W/"abc-br"') == 'W/"abc-br", W/"abc"'
    assert h._if_none_match('"plain"') == '"plain"' and h._if_none_match('"-gzip"') == '"-gzip"'


def test_a_changed_file_answers_200_and_replaces_the_copy(res):
    h, state = res
    first = getter(*refused(), response(body=b'v1', headers={'ETag': '"1"'}, url=PDF_URL))
    common.http_get(PDF_URL, get=first)
    state.refusals.clear()
    second = getter(*refused(), response(body=b'v2', headers={'ETag': '"2"'}, url=PDF_URL))
    assert common.http_get(PDF_URL, get=second).content == b'v2'
    state.refusals.clear()
    third = getter(*refused(), response(304, b'', url=PDF_URL))
    assert common.http_get(PDF_URL, get=third).content == b'v2'
    assert third.call_args_list[-1].kwargs['headers']['If-None-Match'] == '"2"'


def test_the_callers_own_validators_pass_through(res):
    h, state = res
    common.http_get(PDF_URL, get=getter(*refused(), response(body=b'v1', headers={'ETag': '"1"'}, url=PDF_URL)))
    state.refusals.clear()
    get = getter(*refused(), response(304, b'', url=PDF_URL))
    got = common.http_get(PDF_URL, get=get, headers={'If-None-Match': '"mine"'})
    assert got.status_code == 304                          # the caller asked: the caller gets the 304 itself
    assert get.call_args_list[-1].kwargs['headers']['If-None-Match'] == '"mine"'


def test_a_file_with_no_validator_is_not_read_again_within_the_interval(res, capsys, monkeypatch):
    h, state = res
    common.http_get(PDF_URL, get=getter(*refused(), response(body=b'pdf', url=PDF_URL)), source_id='tn-test')
    state.refusals.clear()
    capsys.readouterr()
    get = getter(*refused(), response(body=b'pdf again', url=PDF_URL))
    with pytest.raises(h.Deferred, match='not read this run at www.tn.gov'):
        common.http_get(PDF_URL, get=get, source_id='tn-test')
    assert routes(get) == ['direct', '18888', '18889']       # the cheap tiers are still asked first
    assert lines(capsys) == ['fallback: www.tn.gov plain 403; proxy-datacenter HTTP 403; proxy-isp HTTP 403; '
                             'proxy-residential interval; not read this run (previous records kept); '
                             'residential 0.00 MB, 0.01 MB of 20 MB today']
    # six hours later it is read again
    real = h.time.time
    monkeypatch.setattr(h.time, 'time', lambda: real() + 6 * 3600 + 1)
    state.refusals.clear()
    assert common.http_get(PDF_URL, get=getter(*refused(), response(body=b'new', url=PDF_URL))).content == b'new'


def test_a_host_sets_its_own_interval(res, monkeypatch):
    h, state = res
    url = 'https://hourly.example.gov/list.pdf'
    common.http_get(url, get=getter(*[response(403, PLAIN_403, url=url) for _ in range(3)], response(url=url)))
    real = h.time.time
    monkeypatch.setattr(h.time, 'time', lambda: real() + 3601)
    state.refusals.clear()
    get = getter(*[response(403, PLAIN_403, url=url) for _ in range(3)], response(body=b'again', url=url))
    assert common.http_get(url, get=get).content == b'again'


def test_the_posted_streams_reader_keeps_its_records_within_the_interval(res, monkeypatch, tmp_path, capsys):
    from ingest import tn_tdec_posted_streams as M
    h, state = res
    monkeypatch.setattr(common, 'EVENTS_DIR', tmp_path / 'events')
    path = tmp_path / 'events' / f'{M.SOURCE_ID}.json'
    path.parent.mkdir()
    before = {'source_id': M.SOURCE_ID, 'ok': False, 'records': [{'event_id': 'kept'}], 'meta': {}}
    path.write_text(json.dumps(before))

    def deferred(*a, **k):
        raise h.Deferred('not read this run at www.tn.gov: read through the residential proxy within 6 hours')
    monkeypatch.setattr(M, 'http_get', deferred)
    assert M.main([]) == 0
    assert json.loads(path.read_text()) == before
    assert 'not read this run (read through the residential proxy within its interval); 1 records kept' in \
        capsys.readouterr().out


# ------------------------------------------------------------------ a bot check stays a barrier

def test_a_bot_check_through_residential_is_a_barrier_note(res, capsys):
    h, state = res
    direct = response(403, PLAIN_403, url=PDF_URL)
    get = getter(direct, *refused(2), response(202, b'', {'x-amzn-waf-action': 'challenge'}, url=PDF_URL))
    assert common.http_get(PDF_URL, get=get, source_id='tn-test') is direct
    assert h.take_barriers('tn-test') == ['bot check at www.tn.gov']
    assert 'proxy-residential bot check; ended unread' in lines(capsys)[0]
    later = getter(response(403, PLAIN_403, url=PDF_URL))
    common.http_get(PDF_URL, get=later, source_id='tn-test')
    assert later.call_count == 1                                       # never tried again this run
    assert h.take_barriers('tn-test') == ['bot check at www.tn.gov']


def test_a_bot_check_through_residential_after_no_connection_stops_the_host(res):
    h, state = res
    get = getter(requests.ConnectTimeout(), requests.ConnectTimeout(), requests.ConnectTimeout(),
                 response(200, b'<title>Just a moment...</title>', url=PDF_URL))
    with pytest.raises(h.BotCheck, match='bot check at www.tn.gov'):
        common.http_get(PDF_URL, get=get)
    with pytest.raises(h.BotCheck):
        common.http_get(PDF_URL, get=getter(response(url=PDF_URL)))


# ------------------------------------------------------------------ the sticky session (TDEC's events report)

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


APEX_PAGE = b'<html><head><title>Events Report</title></head><body><p>Interactive report</p></body></html>'


class Apex(requests.adapters.BaseAdapter):
    """TDEC's report behind a load balancer that refuses the runner, the data centre and the ISP tier; through a
    residential exit the page opens a session (a redirect setting its cookie) bound to that exit, and the CSV is given
    only to the same exit with the cookie (else a new session's page, as APEX answers)."""
    def __init__(self, csv=None):
        self.calls, self.csv, self.exit = [], csv or (FIX / 'tn_tdec_events.csv').read_bytes(), None

    def send(self, request, **kwargs):
        proxy = str((kwargs.get('proxies') or {}).get('https'))
        user = re.match(r'http://([^:]+):', proxy).group(1) if 'p.webshare.io' in proxy else None
        self.calls.append(('residential' if user else 'proxy' if '192.0.2.' in proxy else 'direct', user,
                           request.url, request.headers.get('Cookie')))
        if user is None:
            return streamed(request, 403, PLAIN_403)
        if request.url.endswith('f?p=2005:34140'):
            self.exit = user
            return streamed(request, 302, b'', {'Location': SESSION_URL,
                                                'Set-Cookie': 'ORA_WWV_APP_2005=ORA_WWV-synthetic; Path=/; Secure'})
        if request.url == CSV_URL and user == self.exit and request.headers.get('Cookie') == \
                'ORA_WWV_APP_2005=ORA_WWV-synthetic':
            return streamed(request, 200, self.csv, {'Content-Type': 'text/csv'})
        return streamed(request, 200, APEX_PAGE)

    def close(self):
        pass


def run_tdec(monkeypatch, tmp_path, adapter, expect=0):
    from ingest.generic import runner
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    monkeypatch.setattr(runner, 'STATE_DIR', tmp_path / 'generic')
    monkeypatch.setattr(runner, 'save_raw', lambda sid, c, ext: tmp_path / 'raw.json')
    monkeypatch.setattr(runner, 'ROOT', tmp_path)
    out = tmp_path / 'tn-tdec-events-report.json'
    assert runner.run('tn-tdec-events-report', out=str(out)) == expect
    return json.loads(out.read_text()) if out.exists() else None


def test_the_tdec_session_is_read_through_one_residential_exit(res, monkeypatch, tmp_path, capsys):
    h, state = res
    adapter = Apex()
    doc = run_tdec(monkeypatch, tmp_path, adapter)
    assert doc['ok'] is True and doc['count'] > 0 and doc['error'] is None
    assert doc['meta']['fetch_route'] == 'proxy-residential'
    kinds = [(kind, url) for kind, user, url, cookie in adapter.calls]
    assert kinds == [('direct', TDEC), ('proxy', TDEC), ('proxy', TDEC), ('residential', TDEC),
                     ('residential', SESSION_URL), ('residential', CSV_URL)]   # the CSV goes straight to the session
    users = {user for kind, user, url, cookie in adapter.calls if kind == 'residential'}
    assert len(users) == 1                                                     # one sticky session id throughout
    cookies = [(url, cookie) for kind, user, url, cookie in adapter.calls if kind == 'residential']
    assert cookies == [(TDEC, None), (SESSION_URL, 'ORA_WWV_APP_2005=ORA_WWV-synthetic'),
                       (CSV_URL, 'ORA_WWV_APP_2005=ORA_WWV-synthetic')]
    assert all(cookie is None for kind, user, url, cookie in adapter.calls if kind != 'residential')
    out = lines(capsys)
    assert out[0].startswith('fallback: dataviewers.tdec.tn.gov plain 403; proxy-datacenter HTTP 403; '
                             'proxy-isp HTTP 403; proxy-residential HTTP 200 (read); residential ')
    assert out[1].startswith('fallback: dataviewers.tdec.tn.gov session; proxy-residential HTTP 200 (read); '
                             'residential ')
    no_leak('\n'.join(out) + json.dumps(doc))
    assert h._pin_of(None, 'dataviewers.tdec.tn.gov') is None                 # the session ended with the feed


def test_the_tdec_read_within_the_interval_keeps_the_last_records(res, monkeypatch, tmp_path, capsys):
    h, state = res
    first = run_tdec(monkeypatch, tmp_path, Apex())
    state.refusals.clear()
    capsys.readouterr()
    adapter = Apex()
    second = run_tdec(monkeypatch, tmp_path, adapter)
    assert second == first                                      # the file is as the last read wrote it
    assert [kind for kind, *rest in adapter.calls] == ['direct', 'proxy', 'proxy']
    printed = capsys.readouterr().out
    assert f'tn-tdec-events-report: not read this run (read through the residential proxy within its interval); ' \
           f'{first["count"]} records kept from the last read' in printed
    assert 'proxy-residential interval; not read this run (previous records kept)' in printed


def test_a_lost_session_exit_fails_the_read_and_ends_the_session(res, monkeypatch, tmp_path, capsys):
    h, state = res

    class Lost(Apex):
        def send(self, request, **kwargs):
            if request.url == CSV_URL:
                self.calls.append(('residential', None, request.url, None))
                raise requests.ConnectTimeout('synthetic')
            return super().send(request, **kwargs)
    doc = run_tdec(monkeypatch, tmp_path, Lost(), expect=1)
    assert doc['ok'] is False and 'at dataviewers.tdec.tn.gov' in doc['error']
    out = lines(capsys)
    assert out[1] == ('fallback: dataviewers.tdec.tn.gov session; proxy-residential no connection (timeout) x3; '
                      'session lost, ended unread; residential 0.00 MB, ' + out[1].split('residential 0.00 MB, ')[1])
    assert h._pin_of(None, 'dataviewers.tdec.tn.gov') is None


def test_a_session_exit_that_drops_once_is_tried_again(res, monkeypatch, tmp_path, capsys):
    h, state = res
    tries = []

    class Flaky(Apex):
        def send(self, request, **kwargs):
            if request.url == CSV_URL and not tries:
                tries.append(1)
                raise requests.ConnectTimeout('synthetic')
            return super().send(request, **kwargs)
    adapter = Flaky()
    doc = run_tdec(monkeypatch, tmp_path, adapter)
    assert doc['ok'] is True and doc['count'] > 0
    assert len({user for kind, user, url, cookie in adapter.calls if kind == 'residential'}) == 1   # the same exit
    assert lines(capsys)[1].startswith('fallback: dataviewers.tdec.tn.gov session; proxy-residential no connection '
                                       '(timeout), then HTTP 200 (read)')


def test_a_redirect_then_a_failed_connection_begins_again_in_another_session(res, monkeypatch):
    # the TDEC report on 2026-12-06: its 302 through a residential exit, then a reset on the redirect's connection
    h, state = res
    monkeypatch.setattr(h, '_retry_error', lambda error: 'synthetic-reset' in str(error))
    users = []

    class Resetting(Apex):
        def send(self, request, **kwargs):
            proxy = str((kwargs.get('proxies') or {}).get('https'))
            if 'p.webshare.io' in proxy:
                users.append(re.match(r'http://([^:]+):', proxy).group(1))
                if request.url == SESSION_URL and len(set(users)) == 1:
                    raise requests.ConnectionError('synthetic-reset')
            return super().send(request, **kwargs)
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: Resetting())
    with requests.Session() as session:
        session.trust_env = False
        got = common.http_get(TDEC, get=session.get, source_id='tn-test')
    assert got.status_code == 200 and got.url == SESSION_URL
    assert len(set(users)) == 2                                    # the second session read the page
    assert h._pin_of('tn-test', 'dataviewers.tdec.tn.gov')['session'] == int(users[-1].rsplit('-', 1)[1])


class IspApex(Apex):
    """The same report as the ISP tier saw it on 2026-12-06 with a browser user agent: the data centre refused, the
    ISP proxies opened the session (a 302 setting the cookie); the CSV only to the same proxy with the cookie."""
    def send(self, request, **kwargs):
        proxy = str((kwargs.get('proxies') or {}).get('https'))
        through = 'isp' if proxy.endswith(':18889') else 'dc' if proxy.endswith(':18888') else \
            'residential' if 'p.webshare.io' in proxy else 'direct'
        self.calls.append((through, None, request.url, request.headers.get('Cookie')))
        if through != 'isp':
            return streamed(request, 403, PLAIN_403)
        if request.url.endswith('f?p=2005:34140'):
            return streamed(request, 302, b'', {'Location': SESSION_URL,
                                                'Set-Cookie': 'ORA_WWV_APP_2005=ORA_WWV-synthetic; Path=/; Secure'})
        if request.url == CSV_URL and request.headers.get('Cookie') == 'ORA_WWV_APP_2005=ORA_WWV-synthetic':
            return streamed(request, 200, self.csv, {'Content-Type': 'text/csv'})
        return streamed(request, 200, APEX_PAGE)


def test_a_session_opened_through_the_isp_tier_stays_on_that_proxy(res, monkeypatch, tmp_path, capsys):
    h, state = res
    adapter = IspApex()
    doc = run_tdec(monkeypatch, tmp_path, adapter)
    assert doc['ok'] is True and doc['count'] > 0 and doc['meta']['fetch_route'] == 'proxy-isp'
    assert [(kind, url, cookie) for kind, user, url, cookie in adapter.calls] == [
        ('direct', TDEC, None), ('dc', TDEC, None), ('isp', TDEC, None),
        ('isp', SESSION_URL, 'ORA_WWV_APP_2005=ORA_WWV-synthetic'),
        ('isp', CSV_URL, 'ORA_WWV_APP_2005=ORA_WWV-synthetic')]          # no residential byte spent
    assert lines(capsys) == ['fallback: dataviewers.tdec.tn.gov plain 403; proxy-datacenter HTTP 403; '
                             'proxy-isp HTTP 200 (read)',
                             'fallback: dataviewers.tdec.tn.gov session; proxy-isp HTTP 200 (read)']
    assert not (h.RESIDENTIAL_DIR / 'ledger.json').exists()


def test_five_residential_sessions_are_tried_when_handshakes_fail(res):
    h, state = res
    get = getter(*refused(), *[requests.ConnectTimeout() for _ in range(4)], response(body=b'pdf', url=PDF_URL))
    assert common.http_get(PDF_URL, get=get).content == b'pdf'
    assert len(set(residential_users(get))) == 5


def test_a_host_without_session_never_carries_cookies_across_requests(res, monkeypatch):
    h, state = res
    seen = []

    class Site(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):
            proxy = str((kwargs.get('proxies') or {}).get('https'))
            seen.append(('p.webshare.io' in proxy, request.headers.get('Cookie')))
            if 'p.webshare.io' not in proxy:
                return streamed(request, 403, PLAIN_403)
            return streamed(request, 200, b'page', {'Set-Cookie': 'AWSALB=synthetic; Path=/'})

        def close(self):
            pass
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: Site())
    with requests.Session() as session:
        session.trust_env = False
        for path in ('/a', '/b'):
            common.http_get('https://www.tn.gov' + path, get=session.get, source_id='tn-test')
            state.refusals.clear()
    assert [cookie for through, cookie in seen if through] == [None, None]
    assert h._pin_of('tn-test', 'www.tn.gov') is None


def test_the_session_ends_with_the_feed_write(res, monkeypatch, tmp_path):
    h, state = res
    adapter = Apex()
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: adapter)
    with requests.Session() as session:
        session.trust_env = False
        common.http_get(TDEC, get=session.get, source_id='tn-a')
        assert h._pin_of('tn-a', 'dataviewers.tdec.tn.gov') is not None
        assert h._pin_of('tn-b', 'dataviewers.tdec.tn.gov') is None          # another feed's read is not in it
        common.write_events('tn-a', [], path=tmp_path / 'a.json')
        assert h._pin_of('tn-a', 'dataviewers.tdec.tn.gov') is None
    assert json.loads((tmp_path / 'a.json').read_text())['error'] is None    # no session-cookie barrier note


# ------------------------------------------------------------------ secrets and bodies

def test_no_secret_or_proxy_address_in_any_line_or_error(res, monkeypatch, capsys):
    h, state = res
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    leaky = (f'proxy said {BASE}-us-123456789:{PASSWORD}@p.webshare.io:80 failed').encode()
    get = getter(*refused(), requests.ConnectionError(leaky.decode()), response(407, leaky, url=PDF_URL))
    common.http_get(PDF_URL, get=get, source_id='tn-test')
    state.refusals.clear()
    got = common.http_get(PDF_URL, get=getter(requests.ConnectTimeout(), requests.ConnectTimeout(),
                                              requests.ConnectTimeout(), response(500, leaky, url=PDF_URL)))
    assert got.status_code == 500 and got.content == b'HTTP 500'      # the status, never the proxy's words
    with pytest.raises(h.ProxyFetchError) as err:
        got.raise_for_status()
    out = '\n'.join(lines(capsys))
    assert 'proxy-residential' in out
    no_leak(out + str(err.value))


def test_the_port_80_is_never_cut_out_of_a_body(res):
    h, state = res
    body = b'volume,day\n1800,2026-08-01\n80,2026-08-02\n'
    got = common.http_get(PDF_URL, get=getter(*refused(), response(body=body, url=PDF_URL)))
    assert got.content == body


def test_a_body_holding_the_residential_credentials_is_refused(res, capsys):
    h, state = res
    body = f'echo {BASE}-us-1 {PASSWORD} end'.encode()
    direct = response(403, PLAIN_403, url=PDF_URL)
    got = common.http_get(PDF_URL, get=getter(direct, *refused(2), response(body=body, url=PDF_URL)))
    assert got is direct                                        # never the body, never rewritten
    out = lines(capsys)[0]
    assert 'proxy-residential answer refused (proxy values); ended unread' in out
    no_leak(out)


def test_a_csv_holding_the_isp_port_comes_through_the_session_byte_for_byte(res, monkeypatch, tmp_path):
    # follow-up 2026-12-06: TDEC's CSV through the ISP tier; a volume equal to the ISP proxy's port (18889 here)
    h, state = res
    csv = (FIX / 'tn_tdec_events.csv').read_bytes().replace(b'"15000"', b'"18889"', 1)
    assert b'18889' in csv
    adapter = IspApex(csv=csv)
    seen = []
    from ingest.generic import csv_json
    real = csv_json.get

    def keep(sess, url, params=None, *a, **k):
        r = real(sess, url, params, *a, **k)
        seen.append(r.content)
        return r
    monkeypatch.setattr(csv_json, 'get', keep)
    doc = run_tdec(monkeypatch, tmp_path, adapter)
    assert doc['ok'] is True and seen[-1] == csv
    assert any(r['raw'].get('volume_gal') == 18889 or '18889' in json.dumps(r) for r in doc['records'])


def test_discovery_reads_the_backbone_login_and_never_masks_the_port(http, monkeypatch, capsys):
    h, _ = http
    monkeypatch.setenv('GITHUB_ACTIONS', 'true')
    calls = []

    def api(url, **kwargs):
        calls.append(kwargs.get('params'))
        if 'subscription' in url:
            return response(body=json.dumps({'results': [{'id': 7, 'status': 'active', 'proxy_subtype': 'residential'}],
                                             'next': None}).encode())
        return response(body=json.dumps({'results': [{'username': f'{BASE}-1', 'password': PASSWORD,
                                                      'proxy_address': None, 'port': 80, 'valid': True}],
                                         'next': '?page=2'}).encode())
    monkeypatch.setattr(h.requests, 'get', api)
    state = h.ProxyState()
    address = state.residential(123456789)
    assert address == f'http://{BASE}-us-123456789:{PASSWORD}@p.webshare.io:80'
    assert calls == [None, {'mode': 'backbone', 'plan_id': 7, 'page': 1, 'page_size': 1}]   # one page, one entry
    assert state.proxy('proxy-datacenter') is None                           # never a direct-tier proxy
    masks = capsys.readouterr().out
    assert f'::add-mask::{PASSWORD}\n' in masks and f'::add-mask::{BASE}\n' in masks
    assert '::add-mask::80\n' not in masks
    assert state.residential(0) is None and state.residential(True) is None and state.residential(10 ** 9) is None


def test_the_broker_carries_the_residential_calls(tmp_path, monkeypatch):
    import http_fallback as h
    import proxy_run
    monkeypatch.setattr(h, 'RESIDENTIAL_DIR', tmp_path / 'state')
    state = h.ProxyState(limit=300_000_000, key='')
    state.loaded, state.residential_login = True, (BASE, PASSWORD)
    with tempfile.TemporaryDirectory(dir='/tmp') as directory:   # a Unix socket's path is short on macOS
        path = Path(directory) / 'b.sock'
        with proxy_run.serve(state, path):
            client = proxy_run.connect(str(path))
            assert client.residential(123456789).endswith('@p.webshare.io:80')
            assert client.residential_claim(1000) == 1000
            client.residential_refund(400)
            status = client.residential_status()
            assert status['run'] == 600 and status['day'] == 600 and status['stop'] is None
    assert json.loads((tmp_path / 'state' / 'ledger.json').read_text())['days'][h._today()] == 600


# ------------------------------------------------------------------ found by the live check (2026-12-06)

def test_a_redirect_with_no_body_leaves_the_kept_alive_connection_clean(http):
    """TDEC through a residential exit: the 302 (Content-Length: 0), then "reset" on the redirect's hop, which went out
    on the same kept-alive connection while http.client still held the 302 open (ResponseNotReady). A real connection
    pool against a local stand-in proxy, plain http so no tunnel is needed."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    h, state = http
    connections = []

    class Stand(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def do_GET(self):
            connections.append(self.client_address[1])
            if self.path.endswith('/start'):
                self.send_response(302)
                self.send_header('Location', 'http://agency.example.gov/page')
                self.send_header('Set-Cookie', 'S=1; Path=/')
                self.send_header('Content-Length', '0')
                self.end_headers()
            else:
                self.send_response(200)
                self.send_header('Content-Length', '4')
                self.end_headers()
                self.wfile.write(b'page')

        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Stand)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        address = f'http://stand-user:stand-pass@127.0.0.1:{server.server_address[1]}'
        with requests.Session() as session:
            session.trust_env = False
            got = h._proxy_get(session.get, 'http://agency.example.gov/start', {'timeout': 5}, address, state,
                               'agency.example.gov', h._credential_values(address), [], marks={})
        assert got.status_code == 200 and got.content == b'page'
        assert len(connections) == 2 and connections[0] == connections[1]     # the second hop reused the connection
    finally:
        server.shutdown()


def test_stray_windows_bytes_in_a_utf8_csv_are_read_when_the_block_says_so():
    from ingest.generic import csv_json
    body = b'"Event Address","Event City"\n"3649 Missionaire Avenue\xa0","East Ridge"\n"100\x92 East of","X"\n'
    with pytest.raises(UnicodeDecodeError):
        csv_json.parse({'platform': 'csv'}, body)
    rows = csv_json.parse({'platform': 'csv', 'csv': {'encoding': 'utf-8-sig', 'invalid_bytes': 'cp1252'}}, body)
    assert rows == [{'event_address': '3649 Missionaire Avenue\u00a0', 'event_city': 'East Ridge'},
                    {'event_address': '100\u2019 East of', 'event_city': 'X'}]
    good = 'caf\u00e9'.encode()          # a real UTF-8 sequence is still UTF-8
    assert csv_json.decode_csv(good, {'csv': {'invalid_bytes': 'cp1252'}}) == 'caf\u00e9'
    from ingest.generic import runner
    _, block = runner.load_source('tn-tdec-events-report')
    assert block['csv'] == {'encoding': 'utf-8-sig', 'invalid_bytes': 'cp1252'}
    assert block['browser_headers'] is True


def test_the_tennessee_readers_send_a_browser_user_agent(monkeypatch, tmp_path):
    # 2026-12-06: both hosts' load balancer answers 403 to the pipeline's own user agent on every route
    from ingest import tn_tdec_posted_streams as M
    seen = {}

    def fake(url, **kwargs):
        seen.update(kwargs.get('headers') or {})
        raise requests.ConnectionError('synthetic')
    monkeypatch.setattr(M, 'http_get', fake)
    monkeypatch.setattr(common, 'EVENTS_DIR', tmp_path)
    M.main(['--force'])
    assert seen['User-Agent'] == common.BROWSER_HEADERS['User-Agent']


def test_a_redirect_whose_query_holds_a_proxy_port_is_followed(http, monkeypatch):
    # follow-up 2026-12-06: an APEX session id (or any query) may hold a proxy's port digits; only the proxy's address,
    # credentials or URL in a redirect target refuse it
    h, state = http
    target = 'https://agency.example.gov/f?p=2005:34140:1188889012345:::::'
    calls = []

    class Site(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):
            proxied = '192.0.2.' in str((kwargs.get('proxies') or {}).get('https'))
            calls.append((proxied, request.url))
            if not proxied:
                return streamed(request, 403, PLAIN_403)
            if request.url == target:
                return streamed(request, 200, b'report 18888')
            return streamed(request, 302, b'', {'Location': target})

        def close(self):
            pass
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: Site())
    with requests.Session() as session:
        session.trust_env = False
        got = common.http_get('https://agency.example.gov/start', get=session.get)
    assert got.status_code == 200 and got.url == target and got.content == b'report 18888'
    assert calls[-1] == (True, target)


def test_the_repository_allow_list_reads_tdec_once_a_day_and_other_files_at_the_default(monkeypatch):
    import http_fallback as h
    monkeypatch.setattr(h, 'RESIDENTIAL_HOSTS', common.ROOT / 'data' / 'residential-proxy-hosts.json')
    h._hosts_cache.clear()
    hosts = h.residential_hosts()
    assert set(hosts) == {'www.tn.gov', 'dataviewers.tdec.tn.gov'}
    assert h._interval_hours(hosts['dataviewers.tdec.tn.gov']) == 24 and hosts['dataviewers.tdec.tn.gov']['session']
    assert h._interval_hours(hosts['www.tn.gov']) == h.INTERVAL_HOURS == 6 and not hosts['www.tn.gov']['session']
    assert all(entry['reason'].strip() and entry['evidence'].startswith('Refresh 47651192570') for entry in hosts.values())
    h._hosts_cache.clear()


@pytest.mark.parametrize('route,published', [('proxy-datacenter', True), ('proxy-isp', True),
                                             ('proxy-residential', True), ('proxy-other', False)])
def test_the_export_publishes_the_residential_route(route, published):
    from export.build import public_feed_meta
    out = public_feed_meta({'fetch_route': route, 'credit': 'TDEC', 'session_jar': 'never'})
    assert out == ({'credit': 'TDEC', 'fetch_route': route} if published else {'credit': 'TDEC'})


# ------------------------------------------------------------------ Luna review 2026-12-06: the fix round

def test_short_credentials_are_never_used_and_every_accepted_one_is_checked(http, monkeypatch):
    # P1: the body check covers every credential discovery accepts; discovery accepts none shorter than SECRET_MIN
    h, _ = http
    rows = [{'proxy_address': '192.0.2.31', 'port': 18031, 'username': 'synthetic-user', 'password': 'pw4!',
             'valid': True},
            {'proxy_address': '192.0.2.32', 'port': 18032, 'username': 'usr', 'password': 'synthetic-pass',
             'valid': True},
            {'proxy_address': '192.0.2.33', 'port': 18033, 'username': 'synthetic-user', 'password': 'six6six',
             'valid': True}]

    def api(url, **kwargs):
        if 'subscription' in url:
            return response(body=json.dumps({'results': [
                {'id': 1, 'status': 'active', 'proxy_subtype': 'default'},
                {'id': 7, 'status': 'active', 'proxy_subtype': 'residential'}], 'next': None}).encode())
        if kwargs['params'].get('mode') == 'backbone':
            return response(body=json.dumps({'results': [{'username': f'{BASE}-1', 'password': 'pw4!',
                                                          'proxy_address': None, 'port': 80}]}).encode())
        return response(body=json.dumps({'results': rows, 'next': None}).encode())
    monkeypatch.setattr(h.requests, 'get', api)
    state = h.ProxyState()
    assert state.proxy('proxy-datacenter').endswith('@192.0.2.33:18033')        # the only one with long credentials
    assert state.proxy('proxy-datacenter', 1) is None
    assert state.residential_login is None and state.residential(123456789) is None   # a 4-character password
    secrets = h._secret_values('http://synthetic-user:six6six@192.0.2.33:18033')
    assert b'six6six' in secrets and b'synthetic-user' in secrets
    assert 'six6six'.encode('utf-16-le') in secrets


def test_a_body_holding_a_six_character_password_is_refused(http):
    h, state = http
    state.proxies = {'proxy-datacenter': 'http://synthetic-user:six6six@192.0.2.90:18888'}
    url = 'https://agency.example.gov/r.csv'
    with pytest.raises(h.ProxyFetchError, match='proxy values in the answer'):
        common.http_get(url, get=getter(requests.ConnectTimeout(), response(body=b'id,code\n1,six6six\n', url=url)))


def stats_api(calls, total=None, status=200, fail=False):
    def api(url, **kwargs):
        calls.append((url, kwargs.get('params')))
        if fail:
            raise requests.ConnectTimeout('synthetic')
        return response(status, json.dumps({'bandwidth_total': total, 'requests_total': 3}).encode())
    return api


def test_webshare_day_total_is_asked_once_a_run_for_the_plan_from_midnight_utc(http, monkeypatch, tmp_path, capsys):
    # P1: today's residential bytes by Webshare's own statistics, the larger of them and the ledger
    h, state = http
    monkeypatch.setattr(h, 'RESIDENTIAL_DIR', tmp_path / 'state')
    state.residential_login, state.residential_plan = (BASE, PASSWORD), 4242
    calls = []
    monkeypatch.setattr(h.requests, 'get', stats_api(calls, total=1_234_567))
    status = state.residential_status()
    assert status['day'] == 1_234_567 and status['counted_by'] == 'webshare' and status['stop'] is None
    state.residential_status()
    state.residential_claim(1000)
    assert len(calls) == 1                                                   # one call a run
    url, params = calls[0]
    assert url == 'https://proxy.webshare.io/api/v2/stats/aggregate/'
    assert params['plan_id'] == 4242 and params['timestamp__gte'] == f'{h._today()}T00:00:00+00:00'
    assert json.loads((tmp_path / 'state' / 'ledger.json').read_text())['days'][h._today()] == 1_235_567
    out = capsys.readouterr().out
    assert '4242' not in out and 'synthetic-api-value' not in out


def test_a_run_after_a_failed_one_cannot_spend_the_day_again(http, monkeypatch, tmp_path, capsys):
    # the failed run's ledger never reached R2: the restored ledger says nothing was spent, Webshare says 20 MB
    h, state = http
    monkeypatch.setattr(h, 'RESIDENTIAL_DIR', tmp_path / 'state')
    (tmp_path / 'state').mkdir()
    (tmp_path / 'state' / 'ledger.json').write_text(json.dumps({'days': {h._today(): 1000}}))
    hosts = tmp_path / 'hosts.json'
    hosts.write_text(json.dumps({'hosts': {'www.tn.gov': {'reason': 'synthetic'}}}))
    monkeypatch.setattr(h, 'RESIDENTIAL_HOSTS', hosts)
    h._hosts_cache.clear()
    monkeypatch.setattr(h, '_announced_here', set())
    state.proxies, state.spares = {'proxy-datacenter': DC, 'proxy-isp': ISP}, {}
    state.residential_login, state.residential_plan = (BASE, PASSWORD), 4242
    monkeypatch.setattr(h.requests, 'get', stats_api([], total=20_000_000))
    get = getter(*refused(), response(url=PDF_URL))
    assert common.http_get(PDF_URL, get=get).status_code == 403
    assert routes(get) == ['direct', '18888', '18889']                       # no residential request
    assert 'proxy-residential cap reached (day); ended unread; residential 0.00 MB, 20.00 MB of 20 MB today' in \
        lines(capsys)[0]


@pytest.mark.parametrize('api', ['error', 'refused', 'nonsense', 'no plan'])
def test_without_webshare_statistics_the_ledger_counts_and_the_line_says_so(http, monkeypatch, tmp_path, capsys, api):
    h, state = http
    monkeypatch.setattr(h, 'RESIDENTIAL_DIR', tmp_path / 'state')
    hosts = tmp_path / 'hosts.json'
    hosts.write_text(json.dumps({'hosts': {'www.tn.gov': {'reason': 'synthetic'}}}))
    monkeypatch.setattr(h, 'RESIDENTIAL_HOSTS', hosts)
    h._hosts_cache.clear()
    monkeypatch.setattr(h, '_announced_here', set())
    state.proxies, state.spares = {'proxy-datacenter': DC, 'proxy-isp': ISP}, {}
    state.residential_login, state.residential_plan = (BASE, PASSWORD), (None if api == 'no plan' else 4242)
    monkeypatch.setattr(h.requests, 'get', stats_api([], total='lots' if api == 'nonsense' else 5,
                                                     status=403 if api == 'refused' else 200, fail=api == 'error'))
    got = common.http_get(PDF_URL, get=getter(*refused(), response(body=b'pdf', url=PDF_URL)))
    assert got.content == b'pdf'
    line = lines(capsys)[0]
    assert line.endswith("of 20 MB today (the ledger's count: Webshare's statistics unavailable)")
    no_leak(line)
    assert '4242' not in line


def test_a_notice_page_read_through_residential_gives_the_notice_feed_its_route(res, monkeypatch, tmp_path):
    # P2: notification_pages names the highest route its pages needed, residential included
    from ingest import notification_pages as pages
    from test_notification_pages import chan
    h, state = res
    channels = [chan(id='tn-thread-0', urls=['https://www.tn.gov/advisories']),
                chan(id='nj-thread-1', urls=['https://datacenter.example.gov/reports'])]

    def transport(url, **kwargs):
        proxy = str((kwargs.get('proxies') or {}).get('https'))
        if 'datacenter.' in url:
            return response(body=b'<p>Agency reports</p>', url=url) if '192.0.2.' in proxy else \
                response(403, PLAIN_403, url=url)
        if 'p.webshare.io' in proxy:
            return response(body=b'<p>TDEC advisories</p>', url=url)
        return response(403, PLAIN_403, url=url)
    monkeypatch.setattr(requests, 'get', transport)
    monkeypatch.setattr(pages, 'load_register', lambda _: {'channels': channels})
    monkeypatch.setattr(pages, 'validate_layout', lambda *args: [])
    monkeypatch.setattr(pages, 'validate_register', lambda *args: [])
    run = pages.run
    monkeypatch.setattr(pages, 'run', lambda rows, **kwargs: run(rows, store=tmp_path / 'store', save=False, **kwargs))
    documents = []
    monkeypatch.setattr(common, 'write_json', lambda path, doc: documents.append(doc))
    monkeypatch.setattr(pages, 'write_events', lambda source, records, **kwargs: common.write_events(
        source, records, path=tmp_path / 'feed.json', **kwargs))
    assert pages.main([]) == 0
    assert documents[-1]['meta'].get('fetch_route') == 'proxy-residential'
    assert documents[-1]['meta']['reachable'] == 2


def test_two_apex_sessions_share_the_csv_memory_and_the_second_read_is_deferred(res, monkeypatch):
    # P2: the CSV's address holds the session id (f?p=2005:34140:<session>:CSV::::); the memory leaves it out, so a
    # second session's CSV within the host's interval (24 hours for TDEC) is not read again
    h, state = res
    hosts = json.loads(h.RESIDENTIAL_HOSTS.read_text())
    hosts['hosts']['dataviewers.tdec.tn.gov']['min_interval_hours'] = 24
    h.RESIDENTIAL_HOSTS.write_text(json.dumps(hosts))
    h._hosts_cache.clear()
    first, second = TDEC + ':1111111111111:CSV::::', TDEC + ':2222222222222:CSV::::'
    assert h._file_key(first) == h._file_key(second) != h._file_key(TDEC + ':1111111111111:::::')
    assert h._file_key(first, 'tn-a') != h._file_key(first, 'tn-b')               # per source and file
    csv = (FIX / 'tn_tdec_events.csv').read_bytes()
    one = getter(*[response(403, PLAIN_403, url=first) for _ in range(3)], response(body=csv, url=first))
    assert common.http_get(first, get=one, source_id='tn-a').content == csv
    state.refusals.clear()
    real = h.time.time
    monkeypatch.setattr(h.time, 'time', lambda: real() + 23 * 3600)
    two = getter(*[response(403, PLAIN_403, url=second) for _ in range(3)], response(body=csv, url=second))
    with pytest.raises(h.Deferred, match='within 24 hours'):
        common.http_get(second, get=two, source_id='tn-a')
    assert routes(two) == ['direct', '18888', '18889']


def test_a_residential_session_csv_within_its_interval_is_deferred_too(res, monkeypatch, tmp_path, capsys):
    # the session's own later file (the CSV, read straight through the pinned session) keeps the same memory
    h, state = res
    first = run_tdec(monkeypatch, tmp_path, Apex())
    assert first['ok'] is True
    memory = json.loads((h.RESIDENTIAL_DIR / 'files.json').read_text())
    assert len(memory) == 2                       # the report page and the CSV, the CSV keyed without its session
    # the page's memory is lost (another source read it, say), but the CSV's is not: the second session reads the
    # page, then its CSV is deferred, and the feed keeps its records
    page_key = h._file_key(TDEC)
    memory.pop(page_key)
    (h.RESIDENTIAL_DIR / 'files.json').write_text(json.dumps(memory))
    state.refusals.clear()
    capsys.readouterr()
    adapter = Apex()
    second = run_tdec(monkeypatch, tmp_path, adapter)
    assert second == first
    assert [url for kind, user, url, cookie in adapter.calls if kind == 'residential'] == [TDEC, SESSION_URL]
    assert 'fallback: dataviewers.tdec.tn.gov session; proxy-residential interval; not read this run' in \
        capsys.readouterr().out


class _Drip:
    """An answer that never ends: one byte per read."""
    def read(self, n, **kw):
        return b' '


@pytest.mark.parametrize('limit', ['size', 'time'])
def test_a_webshare_answer_that_never_ends_gives_up_within_its_bounds(http, monkeypatch, tmp_path, limit):
    # re-read P2: the day total is read whole within STATS_DEADLINE_S and STATS_MAX_BYTES, else the ledger counts
    h, state = http
    monkeypatch.setattr(h, 'RESIDENTIAL_DIR', tmp_path / 'state')
    state.residential_login, state.residential_plan = (BASE, PASSWORD), 4242
    if limit == 'size':
        monkeypatch.setattr(h, 'STATS_MAX_BYTES', 1000)
    else:
        monkeypatch.setattr(h, 'STATS_DEADLINE_S', -1)

    def api(url, **kwargs):
        assert kwargs.get('stream') is True
        r = response(200, b'')
        r.raw = _Drip()
        return r
    monkeypatch.setattr(h.requests, 'get', api)
    status = state.residential_status()
    assert status['counted_by'] == 'ledger' and status['stop'] is None


# ------------------------------------------------------------------ a stall before the request is sent
# Real stalls from local servers on 127.0.0.1 (test_http_fallback_boundary.stalled): a proxy that never answers the
# CONNECT request, a TLS handshake never answered through the tunnel. urllib3 calls each a read timeout; each is a
# connection-phase failure: another residential session, the same session exit again, a new session after a redirect.

from test_http_fallback_boundary import stalled, tls_pair  # noqa: E402,F401 (fixture)


def test_a_residential_session_that_stalls_before_the_request_tries_another_session(res, tls_pair):
    h, state = res
    stall = stalled('proxy never answers the CONNECT request', tls_pair)[0]
    get = getter(*refused(), stall, response(body=b'pdf', url=PDF_URL))
    assert common.http_get(PDF_URL, get=get, timeout=120).content == b'pdf'
    first, second = residential_users(get)
    assert first != second                                              # another session id: another exit
    assert [c.kwargs['timeout'] for c in get.call_args_list[1:]] == [(20, 120)] * 4    # the capped connect wait


def test_a_session_exit_that_stalls_is_tried_three_times_then_the_session_is_lost(res, monkeypatch, tmp_path,
                                                                                  tls_pair):
    h, state = res
    stall = stalled('TLS handshake unanswered through the tunnel', tls_pair)[0]
    waits = []

    class Stalling(Apex):
        def send(self, request, **kwargs):
            if 'proxies' in kwargs and (kwargs.get('proxies') or {}).get('https'):
                waits.append(kwargs.get('timeout'))
            if request.url == CSV_URL:
                self.calls.append(('residential', None, request.url, None))
                raise stall
            return super().send(request, **kwargs)
    adapter = Stalling()
    doc = run_tdec(monkeypatch, tmp_path, adapter, expect=1)
    assert doc['ok'] is False and 'at dataviewers.tdec.tn.gov' in doc['error']
    assert [url for kind, user, url, cookie in adapter.calls].count(CSV_URL) == 3    # the same exit, three tries
    assert h._pin_of(None, 'dataviewers.tdec.tn.gov') is None
    connect = [w[0] if isinstance(w, tuple) else w for w in waits]
    assert connect and all(c is not None and c <= 20 for c in connect)


def test_a_session_exit_that_stalls_once_reads_on_the_second_try(res, monkeypatch, tmp_path, tls_pair):
    h, state = res
    stall = stalled('proxy never answers the CONNECT request', tls_pair)[0]
    tries = []

    class Once(Apex):
        def send(self, request, **kwargs):
            if request.url == CSV_URL and not tries:
                tries.append(1)
                raise stall
            return super().send(request, **kwargs)
    adapter = Once()
    doc = run_tdec(monkeypatch, tmp_path, adapter)
    assert doc['ok'] is True and doc['count'] > 0
    assert len({user for kind, user, url, cookie in adapter.calls if kind == 'residential'}) == 1   # the same exit


def test_a_redirect_then_a_stalled_handshake_begins_again_in_another_session(res, monkeypatch, tls_pair):
    h, state = res
    stall = stalled('TLS handshake unanswered through the tunnel', tls_pair)[0]
    users = []

    class Stalling(Apex):
        def send(self, request, **kwargs):
            proxy = str((kwargs.get('proxies') or {}).get('https'))
            if 'p.webshare.io' in proxy:
                users.append(re.match(r'http://([^:]+):', proxy).group(1))
                if request.url == SESSION_URL and len(set(users)) == 1:
                    raise stall                       # the second hop's connection stalls before it is sent
            return super().send(request, **kwargs)
    monkeypatch.setattr(requests.Session, 'get_adapter', lambda self, url: Stalling())
    with requests.Session() as session:
        session.trust_env = False
        got = common.http_get(TDEC, get=session.get, source_id='tn-test')
    assert got.status_code == 200 and got.url == SESSION_URL
    assert len(set(users)) == 2                                    # the second session read the page
