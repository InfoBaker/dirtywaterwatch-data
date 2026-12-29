"""PA DEP's report server: a read that timed out or could not connect is asked again 30 minutes after it failed, the
wait doubling with each further failure to seven days; a refusal, a page that is not the report or a report that fails
its checks keeps the longer waits (6 h for a recent month, 24 h for an older one). Three timeouts or connection
failures in a row stop a step's asks for that run. Each failure carries its own request's time. The violations reader
lists its yearly reports not read as the eDMR reader lists its monthly ones (2026-12-28: twelve monthly reports and
the 2026 violations report timed out within five minutes and were then held for six hours)."""
import json
from datetime import datetime, timedelta, timezone

import pytest
import requests

import common
from export.build import public_feed_meta
from ingest import pa_dep_common as C, pa_dep_edmr as E, pa_dep_wms as W
from test_pa_dep import FIX, erecords, wrecords
from test_source_tally import NOW, T, make_project, sections

T0 = datetime(2026, 12, 28, 23, 36, 44, tzinfo=timezone.utc)


class Clock:
    at = T0
    step = timedelta(0)          # how far each request moves the clock


class Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.at if tz else Clock.at.replace(tzinfo=None)


class Good:
    content = (FIX / 'wms.csv').read_bytes()

    def raise_for_status(self):
        pass


class Refused:
    content = b''

    def __init__(self, status):
        self.status = status

    def raise_for_status(self):
        r = requests.Response()
        r.status_code = self.status
        raise requests.HTTPError(f'{self.status} Client Error', response=r)


class NotAReport(Good):
    content = b'<html><body>Please wait</body></html>'       # invented page


@pytest.fixture
def dep(tmp_path, monkeypatch):
    monkeypatch.setattr(C, 'BUILD_DIR', tmp_path)
    monkeypatch.setattr(C, 'save_raw', lambda *a: None)
    monkeypatch.setattr(C.time, 'sleep', lambda *a: None)
    monkeypatch.setattr(C, 'datetime', Frozen)
    Clock.at, Clock.step = T0, timedelta(0)
    state = type('Dep', (), {})()
    state.calls, state.answer = [], (lambda url: Good())

    def get(url, **kw):
        state.calls.append(url)
        Clock.at += Clock.step
        out = state.answer(url)
        if isinstance(out, Exception):
            raise out
        return out
    monkeypatch.setattr(C.requests, 'get', get)

    def run(jobs, at, budget=12, validate=lambda k, r: None):
        Clock.at = at
        state.calls.clear()
        return C.partitions('test', jobs, W.REQUIRED, lambda x: x, validate, budget=budget)
    state.run = run
    return state


def test_a_timeout_is_asked_again_30_minutes_on_and_the_wait_doubles_to_the_cap(dep):
    jobs = [('edmr-2026-12-155', 'u1', 21600)]
    dep.answer = lambda url: requests.ReadTimeout()
    r = dep.run(jobs, T0)
    (f,) = r['failures']
    assert (f['cause'], f['attempts'], f['failed_at']) == ('timeout', 1, T0.isoformat())
    assert f['next_retry_at'] == (T0 + timedelta(minutes=30)).isoformat() and not r['complete']
    # 20 minutes on: not asked, still listed as a failure
    r = dep.run(jobs, T0 + timedelta(minutes=20))
    assert dep.calls == [] and [x['partition'] for x in r['failures']] == ['edmr-2026-12-155']
    # the next run, 31 minutes on, asks again; a second timeout waits an hour
    at = T0 + timedelta(minutes=31)
    r = dep.run(jobs, at)
    assert dep.calls == ['u1'] and r['failures'][0]['attempts'] == 2
    assert r['failures'][0]['next_retry_at'] == (at + timedelta(hours=1)).isoformat()
    assert [C.retry_delay('timeout', n, 21600) for n in range(1, 10)] == [1800 * 2 ** (n - 1) for n in range(1, 10)]
    assert C.retry_delay('timeout', 10, 21600) == C.retry_delay('timeout', 40, 21600) == 604800
    assert C.retry_delay('connection', 1, 2592000) == 1800                      # an older month too
    # a connection error is the same class; a good read clears the entry
    dep.answer = lambda url: requests.ConnectionError()
    r = dep.run(jobs, at + timedelta(hours=2))
    assert r['failures'][0]['cause'] == 'connection' and r['failures'][0]['attempts'] == 3
    dep.answer = lambda url: Good()
    r = dep.run(jobs, at + timedelta(hours=5))
    assert r['complete'] and r['failures'] == []


@pytest.mark.parametrize('answer, cause', [
    (lambda url: Refused(403), 'http-403'),
    (lambda url: Refused(503), 'http-503'),
    (lambda url: NotAReport(), 'read-failed'),
])
def test_a_refusal_or_a_page_that_is_not_the_report_keeps_the_longer_waits(dep, answer, cause):
    jobs = [('recent', 'u-recent', 21600), ('older', 'u-older', 2592000)]
    dep.answer = answer
    r = dep.run(jobs, T0)
    by = {f['partition']: f for f in r['failures']}
    assert {f['cause'] for f in by.values()} == {cause}
    assert by['recent']['next_retry_at'] == (T0 + timedelta(hours=6)).isoformat()
    assert by['older']['next_retry_at'] == (T0 + timedelta(hours=24)).isoformat()
    dep.run(jobs, T0 + timedelta(minutes=31))
    assert dep.calls == []                                            # a refused host is not asked sooner


def test_a_report_that_fails_its_checks_keeps_the_longer_waits(dep):
    def validate(key, rows):
        raise ValueError('DEP eDMR row is outside requested month')
    r = dep.run([('recent', 'u', 21600)], T0, validate=validate)
    assert r['failures'][0]['cause'] == 'read-failed'
    assert r['failures'][0]['next_retry_at'] == (T0 + timedelta(hours=6)).isoformat()


def test_three_timeouts_in_a_row_stop_the_steps_asks(dep, tmp_path, monkeypatch):
    jobs = [(f'p{i}', f'u{i}', 21600) for i in range(6)]
    dep.answer = lambda url: requests.ConnectTimeout()
    r = dep.run(jobs, T0)
    assert dep.calls == ['u0', 'u1', 'u2'] and r['reads'] == 3 and r['held'] == 3
    assert len(r['failures']) == 6 and not r['complete']
    third = next(f for f in r['failures'] if f['partition'] == 'p2')
    held = [f for f in r['failures'] if f.get('not_asked')]
    assert [f['partition'] for f in held] == ['p3', 'p4', 'p5']
    assert {(f['cause'], f['next_retry_at'], f['attempts']) for f in held} == {('timeout', third['next_retry_at'], 0)}
    assert C.failure_reason(held[0]) == ("Not asked after DEP's report server did not answer 3 requests in a row. "
                                         "We ask again after 00:06 UTC on Dec. 29.")
    # every one is asked again at the next run after the retry time
    r = dep.run(jobs, T0 + timedelta(minutes=31))
    assert dep.calls == ['u0', 'u1', 'u2'] and r['held'] == 3        # still down: three asks again, not six


def test_the_budget_counts_partitions_held_and_leaves_the_rest_for_later_runs(dep):
    jobs = [(f'p{i}', f'u{i}', 21600) for i in range(6)]
    dep.answer = lambda url: requests.ConnectTimeout()
    r = dep.run(jobs, T0, budget=4)
    assert dep.calls == ['u0', 'u1', 'u2'] and r['held'] == 1 and r['pending'] == ['p4', 'p5']


@pytest.mark.parametrize('between', [lambda url: Good(), lambda url: Refused(403)])
def test_a_good_read_or_another_failure_between_timeouts_restarts_the_count(dep, between):
    jobs = [(f'p{i}', f'u{i}', 21600) for i in range(6)]
    dep.answer = lambda url: between(url) if url in ('u2', 'u4') else requests.ReadTimeout()
    r = dep.run(jobs, T0)
    assert dep.calls == [f'u{i}' for i in range(6)] and r['held'] == 0


def test_each_failure_carries_its_own_requests_time(dep):
    jobs = [(f'p{i}', f'u{i}', 21600) for i in range(2)]
    Clock.step = timedelta(seconds=23)
    dep.answer = lambda url: requests.ConnectTimeout()
    r = dep.run(jobs, T0)
    times = [datetime.fromisoformat(f['failed_at']) for f in r['failures']]
    assert times == [T0 + timedelta(seconds=23), T0 + timedelta(seconds=46)]
    assert [f['next_retry_at'] for f in r['failures']] == [(t + timedelta(minutes=30)).isoformat() for t in times]


def test_the_budget_and_the_reserved_half_for_recent_months_are_unchanged(dep, tmp_path):
    # eight recent months read 7 h ago (due) and ten older months never read: half the budget goes to the recent
    # months, oldest read first, then the unread history
    for i in range(8):
        common.write_json(tmp_path / 'test' / f'r{i}.json', {'key': f'r{i}', 'url': f'r{i}', 'rows': [], 'returned_rows': 0,
                          'read_at': (T0 - timedelta(hours=7, minutes=i)).isoformat()})
    jobs = [(f'r{i}', f'r{i}', 21600) for i in range(8)] + [(f'o{i}', f'o{i}', 2592000) for i in range(10)]
    r = dep.run(jobs, T0)
    assert dep.calls == ['r7', 'r6', 'r5', 'r4', 'r3', 'r2'] + [f'o{i}' for i in range(6)]
    assert r['reads'] == 12 and r.get('held', 0) == 0 and sorted(r['pending']) == ['o6', 'o7', 'o8', 'o9', 'r0', 'r1']


def wms_failure(key='wms-2026', error='timeout at cedatareporting.pa.gov', cause='timeout', **kw):
    return {'partition': key, 'error': error, 'cause': cause, 'attempts': 1,
            'failed_at': '2026-12-28T23:41:18+00:00', 'next_retry_at': '2026-12-29T00:11:18+00:00', **kw}


def wms_snap(failures):
    return {'partitions': [], 'pending': [], 'failures': failures, 'replay': False, 'requested_partitions': 3,
            'reads': 1, 'held': 0, 'complete': not failures}


def test_the_violations_reader_lists_a_report_not_read_and_stands_after_three_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(W, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(common, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(W, 'registry', lambda: {})
    common.write_events(W.SOURCE_ID, wrecords())
    snaps = iter([wms_snap([wms_failure()]) for _ in range(4)] + [wms_snap([])])
    monkeypatch.setattr(W, 'fetch_snapshot', lambda args: next(snaps))
    import ingest.pa_dep_link as L
    monkeypatch.setattr(L, 'targets', lambda: [])
    path = tmp_path / (W.SOURCE_ID + '.json')
    runs = []
    for _ in range(5):
        code = W.main([])
        runs.append((code, json.loads(path.read_text())))
    assert [c for c, _ in runs] == [1, 1, 0, 0, 0]
    doc = runs[0][1]
    assert doc['ok'] is False and doc['meta']['gap_ledger']['wms-2026']['cause'] == 'timeout'
    (b,) = doc['meta']['barriers']
    assert b['barrier'] == 'DEP report not read' and b['items'][0]['label'] == '2026 violations report'
    assert b['items'][0]['reason'] == "DEP's report server did not answer in time. We ask again after 00:11 UTC on Dec. 29."
    assert b['note'] == ("1 of DEP's yearly violations reports was not read. Each is listed with what happened and when "
                         "we ask again.")
    assert doc['error'] == ("Some of DEP's yearly violations reports were not read. DEP's report server did not answer "
                            "in time (new): 2026 violations report. We ask again after 00:11 UTC on Dec. 29.")
    standing = runs[2][1]
    assert standing['ok'] is False and standing['error'].endswith("on Dec. 29.")          # named while it stands
    done = runs[4][1]
    assert done['ok'] is True and done['error'] is None and done['meta']['barriers'] == []


def test_an_entry_held_from_before_the_cause_was_kept_takes_its_class_from_the_error():
    old = {'partition': 'edmr-2026-11-181', 'error': 'timeout at cedatareporting.pa.gov', 'attempts': 1,
           'failed_at': '2026-12-28T23:36:44.332895+00:00', 'next_retry_at': '2026-12-29T05:36:44.332895+00:00'}
    g = E.failure_gap(old)
    assert (g['cause'], g['label'], g['barrier']) == ('timeout', 'November 2026, SCRO', 'DEP report not read')
    assert g['reason'] == "DEP's report server did not answer in time. We ask again after 05:36 UTC on Dec. 29."
    assert C.cause_of({'error': 'HTTP 403 at cedatareporting.pa.gov'}) == 'http-403'
    assert C.cause_of({'error': 'DEP CSV is missing required columns'}) == 'read-failed'


def test_the_tally_shows_both_readers_barriers(tmp_path):
    from ingest import standing_gaps as G
    edmr = G.reconcile(None, [E.failure_gap({'partition': 'edmr-2026-12-155', 'cause': 'timeout',
                                              'next_retry_at': '2026-12-29T00:06:44+00:00'})], '2026-12-28T23:41:18Z')
    wms = G.reconcile(None, [W.failure_gap(wms_failure())], '2026-12-28T23:41:39Z')
    metas = [G.meta_fields(edmr, {C.BARRIER: C.barrier_note('monthly regional reports')}),
             G.meta_fields(wms, {C.BARRIER: C.barrier_note('yearly violations reports')})]
    root = tmp_path / 'proj'
    obl = make_project(root)
    sources = json.loads((root / 'out/sources.json').read_text())
    feed = dict(sources['feeds'][0])
    sources['feeds'][0]['meta'] = public_feed_meta(metas[0])
    sources['feeds'].append({**feed, 'source_id': 'ma-feed-c', 'meta': public_feed_meta(metas[1])})
    (root / 'out/sources.json').write_text(json.dumps(sources))
    (root / 'data/sources/ma-feed-c.yaml').write_text('id: "ma-feed-c"\nname: "Feed C name"\nrole: "events"\n'
                                                     'event_types: ["sso"]\nstates: ["MA"]\nenabled: true\n'
                                                     'url: "https://example.org/c"\n')
    assert T.main(['--root', str(root), '--now', NOW, '--obl-dir', str(obl)]) == 0
    ma = sections((root / 'docs/source-tally.md').read_text())['MA']
    assert ("- Feed A name: DEP report not read (since 2026-12-28): 1 of DEP's monthly regional reports "
            "was not read. Each is listed with what happened and when we ask again.") in ma
    assert ("- Feed C name: DEP report not read (since 2026-12-28): 1 of DEP's yearly violations reports "
            "was not read. Each is listed with what happened and when we ask again.") in ma


@pytest.mark.parametrize('exc, cause', [
    (requests.exceptions.ProxyError(), 'proxy'),
    (requests.exceptions.SSLError(), 'tls'),
])
def test_a_proxy_or_certificate_refusal_keeps_the_longer_waits_and_does_not_stop_the_step(dep, exc, cause):
    jobs = [(f'p{i}', f'u{i}', 21600) for i in range(4)]
    dep.answer = lambda url: exc
    r = dep.run(jobs, T0)
    assert dep.calls == ['u0', 'u1', 'u2', 'u3'] and r['held'] == 0
    assert {(f['cause'], f['next_retry_at']) for f in r['failures']} == {(cause, (T0 + timedelta(hours=6)).isoformat())}
    assert C.failure_what(r['failures'][0]) in ("The request to DEP's report server could not be sent",
                                                "The secure connection to DEP's report server failed")


def test_a_page_that_is_not_the_report_is_not_called_a_report(dep):
    dep.answer = lambda url: NotAReport()
    r = dep.run([('recent', 'u', 21600)], T0)
    assert C.failure_reason(r['failures'][0]) == ("DEP's report server did not return a report we could read. We ask "
                                                  "again after 05:36 UTC on Dec. 29.")


@pytest.mark.parametrize('error, cause', [
    ('timeout at cedatareporting.pa.gov', 'timeout'),
    ('unreachable at cedatareporting.pa.gov', 'connection'),
    ('dns at cedatareporting.pa.gov', 'connection'),
    ('refused at cedatareporting.pa.gov', 'connection'),
    ('reset at cedatareporting.pa.gov', 'connection'),
    ('tls at cedatareporting.pa.gov', 'tls'),
    ('HTTP 403 at cedatareporting.pa.gov', 'http-403'),
    ('DEP CSV is missing required columns', 'read-failed'),
])
def test_an_entry_written_before_causes_were_kept_takes_its_class_from_its_error(error, cause):
    assert C.cause_of({'error': error}) == cause


def test_a_held_entry_says_nothing_about_the_run_that_lists_it_again():
    item = {'partition': 'p3', 'cause': 'timeout', 'not_asked': True, 'next_retry_at': '2026-12-29T00:06:44+00:00'}
    assert 'this run' not in C.failure_reason(item)


@pytest.mark.parametrize('module', [W, E])
def test_a_replay_that_cannot_read_a_report_fails_every_run_even_once_standing(module, tmp_path, monkeypatch):
    monkeypatch.setattr(module, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(common, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(module, 'registry', lambda: {})
    if module is E:
        monkeypatch.setattr(E, 'outfall_registry', lambda rows=None: {})
    common.write_events(module.SOURCE_ID, wrecords() if module is W else erecords())
    key = 'wms-2026' if module is W else 'edmr-2026-12-155'
    snap = {**wms_snap([wms_failure(key, 'DEP CSV is missing required columns', 'read-failed')]), 'replay': True}
    monkeypatch.setattr(module, 'fetch_snapshot', lambda args: snap)
    import ingest.pa_dep_link as L
    monkeypatch.setattr(L, 'targets', lambda: [])
    assert [module.main([]) for _ in range(4)] == [1, 1, 1, 1]


def test_the_error_names_what_happened_once_per_group_and_fits_its_field():
    from ingest import standing_gaps as G
    fails = [{'partition': f'edmr-{y}-{m:02}-{r}', 'cause': 'timeout', 'next_retry_at': '2026-12-29T00:06:44+00:00'}
             for y in (2024, 2025, 2026) for m in range(1, 13) for r in ('155', '162', '181', '196', '229', '580')]
    fails.append({'partition': 'edmr-2026-12-155x', 'cause': 'http-403', 'next_retry_at': '2026-12-29T05:36:44+00:00'})
    v = G.reconcile(None, [E.failure_gap(f) for f in fails], '2026-12-28T23:41:18Z')
    text = C.failure_summary(fails, E.failure_gap, v, 900)
    assert len(text) <= 900 and text.count("DEP's report server did not answer in time (new): ") == 1
    assert " more. We ask again after 00:06 UTC on Dec. 29." in text
    assert "DEP's report server refused the request (HTTP 403) (new): edmr-2026-12-155x. We ask again after 05:36" in text
    small = C.failure_summary(fails[:2], E.failure_gap, v)
    assert small == ("DEP's report server did not answer in time (new): January 2024, SERO; January 2024, NERO. We ask "
                     "again after 00:06 UTC on Dec. 29.")


def test_failures_with_their_own_retry_times_are_one_group_and_the_whole_error_fits(tmp_path, monkeypatch):
    # twelve months refused with an error, each asked a minute after the one before: one group, the earliest ask
    fails = [{'partition': f'edmr-2026-{m:02}-155', 'cause': 'http-503', 'attempts': 1,
              'failed_at': f'2026-12-28T18:{m:02}:00+00:00', 'next_retry_at': f'2026-12-29T00:{m:02}:00+00:00'}
             for m in range(1, 13)]
    monkeypatch.setattr(E, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(common, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(E, 'registry', lambda: {})
    monkeypatch.setattr(E, 'outfall_registry', lambda rows=None: {})
    common.write_events(E.SOURCE_ID, erecords())
    snap = {**wms_snap(fails), 'requested_partitions': 216, 'reads': 12,
            'pending': [f'edmr-2024-{m:02}-{r}' for m in range(1, 13) for r in ('155', '162', '181')]}
    monkeypatch.setattr(E, 'fetch_snapshot', lambda args: snap)
    E.main([])
    err = json.loads((tmp_path / (E.SOURCE_ID + '.json')).read_text())['error']
    assert len(err) <= 1000 and err.count("DEP's report server returned an error (HTTP 503) (new): ") == 1
    assert err.endswith("December 2026, SERO. We ask again after 00:01 UTC on Dec. 29 at the earliest.")
    assert err.startswith("36 of DEP's monthly reports are left for the next runs; Some of DEP's monthly reports were not "
                          "read. ")
    many = [{**f, 'partition': f'edmr-{y}-{m:02}-{r}'} for y in (2024, 2025, 2026) for m in range(1, 13)
            for r in ('155', '162', '181', '196', '229', '580') for f in fails[:1]]
    from ingest import standing_gaps as G
    v = G.reconcile(None, [E.failure_gap(f) for f in many], '2026-12-28T23:41:18Z')
    assert len(C.failure_summary(many, E.failure_gap, v, 120)) <= 120


@pytest.mark.parametrize('status, words', [
    ('404', "DEP's report server did not find the report (HTTP 404)"),
    ('410', "DEP's report server did not find the report (HTTP 410)"),
    ('403', "DEP's report server refused the request (HTTP 403)"),
])
def test_a_report_not_at_its_address_is_not_called_a_refusal(status, words):
    item = {'partition': 'edmr-2026-12-155', 'cause': f'http-{status}', 'next_retry_at': '2026-12-29T05:36:44+00:00'}
    assert C.failure_reason(item) == words + ". We ask again after 05:36 UTC on Dec. 29."
    assert E.failure_gap(item)['source_side'] is (status in ('404', '410'))
