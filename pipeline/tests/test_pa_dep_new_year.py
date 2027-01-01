"""PA DEP yearly violations report at the year change: on 2027-01-01 DEP's server answered the 2027 report with its
columns and no row. The current year's report may hold no row (a good read, no gap, no fault); a past year's empty
report and an answer that is not the report stay faults. A failure saved on the current year in the words of an empty
report is asked again at the next run. A saved empty report whose year has become past is asked again at once; in
January the year before is read at the current year's interval."""
import json
from datetime import datetime, timezone

import pytest

import common
from ingest import pa_dep_common as C, pa_dep_wms as W
from test_pa_dep import FIX, wrecords

HEADER_ONLY = ('﻿' + ','.join(sorted(W.REQUIRED)) + '\r\n\r\n').encode()   # columns and no row
NEW_YEAR = datetime(2027, 1, 1, 14, 0, tzinfo=timezone.utc)
DECEMBER = datetime(2026, 12, 15, 14, 0, tzinfo=timezone.utc)


class Clock:
    at = NEW_YEAR


class Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return Clock.at.astimezone(tz) if tz else Clock.at.replace(tzinfo=None)


class Answer:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        pass


@pytest.fixture
def dep(tmp_path, monkeypatch):
    monkeypatch.setattr(C, 'BUILD_DIR', tmp_path)
    monkeypatch.setattr(C, 'save_raw', lambda *a: None)
    monkeypatch.setattr(C.time, 'sleep', lambda *a: None)
    monkeypatch.setattr(C, 'datetime', Frozen)
    monkeypatch.setattr(W, 'datetime', Frozen)
    Clock.at = NEW_YEAR
    state = type('Dep', (), {})()
    state.calls, state.answers = [], {}

    def get(url, **kw):
        state.calls.append(url)
        year = next(y for y in range(2020, 2030) if f'P_VIOL_BEGIN_DATE=01%2F01%2F{y}' in url)
        return Answer(state.answers[year])
    monkeypatch.setattr(C.requests, 'get', get)
    return state


def jobs(*years):
    return [(f'wms-{y}', W.report_url(y), 21600) for y in years]


def run(years):
    return C.partitions(W.SOURCE_ID, jobs(*years), W.REQUIRED, lambda r: r, W.validate, ask_again=W.saved_as_empty)


def saved(tmp_path, entries):
    d = tmp_path / W.SOURCE_ID
    d.mkdir(exist_ok=True)
    (d / '_failures.json').write_text(json.dumps(entries))


def empty_failure(key, **kw):
    return {'partition': key, 'error': W.EMPTY, 'cause': 'read-failed', 'attempts': 1,
            'failed_at': '2027-01-01T08:06:19+00:00', 'next_retry_at': '2027-01-01T20:06:19+00:00', **kw}


def test_the_current_years_empty_report_is_a_good_read(dep, tmp_path):
    dep.answers[2027] = HEADER_ONLY
    r = run([2027])
    assert r['failures'] == [] and r['complete'] is True and r['reads'] == 1
    (snap,) = r['partitions']
    assert snap['key'] == 'wms-2027' and snap['rows'] == [] and snap['returned_rows'] == 0
    assert json.loads((tmp_path / W.SOURCE_ID / '_failures.json').read_text()) == {}


def test_a_past_years_empty_report_is_a_fault(dep):
    dep.answers[2026] = HEADER_ONLY
    r = run([2026])
    (f,) = r['failures']
    assert f['partition'] == 'wms-2026' and f['error'] == W.EMPTY and f['cause'] == 'read-failed'


def test_in_december_that_years_report_may_be_empty_and_the_next_year_is_not_asked(dep):
    Clock.at = DECEMBER
    W.validate('wms-2026', [])
    with pytest.raises(ValueError, match='unexpectedly empty'):
        W.validate('wms-2025', [])


@pytest.mark.parametrize('content, words', [
    (b'<html><body>Please wait</body></html>', 'missing required columns'),          # invented page
    (b'VIOLATION_ID,PERMIT\r\n1,PA0000000\r\n', 'missing required columns'),        # invented short columns
])
def test_an_answer_that_is_not_the_report_is_a_fault_for_the_current_year(dep, content, words):
    dep.answers[2027] = content
    r = run([2027])
    (f,) = r['failures']
    assert f['partition'] == 'wms-2027' and words in f['error']


def test_the_empty_failure_saved_on_the_current_year_is_asked_at_the_first_run(dep, tmp_path):
    saved(tmp_path, {'wms-2027': empty_failure('wms-2027')})
    dep.answers[2027] = HEADER_ONLY
    r = run([2027])
    assert len(dep.calls) == 1 and r['failures'] == [] and r['complete'] is True
    assert json.loads((tmp_path / W.SOURCE_ID / '_failures.json').read_text()) == {}


@pytest.mark.parametrize('key, entry', [
    ('wms-2026', empty_failure('wms-2026')),                                         # a past year
    ('wms-2027', empty_failure('wms-2027', error='timeout at cedatareporting.pa.gov', cause='timeout')),
    ('wms-2027', empty_failure('wms-2027', error='DEP CSV is missing required columns')),
])
def test_any_other_saved_failure_keeps_its_retry_time(dep, tmp_path, key, entry):
    saved(tmp_path, {key: entry})
    r = run([int(key[4:])])
    assert dep.calls == [] and [f['partition'] for f in r['failures']] == [key]


def test_the_reader_clears_the_saved_gap_and_keeps_every_record(dep, tmp_path, monkeypatch):
    events = tmp_path / 'events'
    events.mkdir()
    monkeypatch.setattr(W, 'EVENTS_DIR', events)
    monkeypatch.setattr(common, 'EVENTS_DIR', events)
    monkeypatch.setattr(W, 'registry', lambda: {})
    import ingest.pa_dep_link as L
    monkeypatch.setattr(L, 'targets', lambda: [])
    held = wrecords()
    common.write_events(W.SOURCE_ID, held)
    # The state as it stood on 2027-01-01: the 2026 report read, the 2027 report saved as failed and standing.
    d = tmp_path / W.SOURCE_ID
    d.mkdir()
    rows = C.csv_rows((FIX / 'wms.csv').read_bytes(), W.REQUIRED)
    (d / 'wms-2026.json').write_text(json.dumps({'key': 'wms-2026', 'url': W.report_url(2026),
                                                 'read_at': '2027-01-01T12:00:00+00:00', 'rows': rows,
                                                 'returned_rows': len(rows)}))
    saved(tmp_path, {'wms-2027': empty_failure('wms-2027')})
    path = events / (W.SOURCE_ID + '.json')
    doc = json.loads(path.read_text())
    doc['ok'] = False
    doc['meta'] = {'gap_ledger': {'wms-2027': {'url': W.report_url(2027), 'cause': 'read-failed',
                                               'barrier': C.BARRIER, 'source_side': False,
                                               'first_seen': '2027-01-01T08:06:19Z',
                                               'last_seen': '2027-01-01T12:49:52Z', 'runs': 3}}}
    path.write_text(json.dumps(doc))
    dep.answers[2027] = HEADER_ONLY
    code = W.main(['--since', '2026'])
    out = json.loads(path.read_text())
    assert code == 0 and out['ok'] is True and out['error'] is None
    assert len(dep.calls) == 1                                  # the 2027 report, asked again; 2026 read 2 h ago
    assert {r['event_id'] for r in out['records']} == {r['event_id'] for r in held}
    assert out['meta']['barriers'] == [] and 'wms-2027' not in (out['meta'].get('gap_ledger') or {})
    assert json.loads((d / '_failures.json').read_text()) == {}
    assert json.loads((d / 'wms-2027.json').read_text())['rows'] == []


def cache(tmp_path, year, read_at, rows):
    d = tmp_path / W.SOURCE_ID
    d.mkdir(exist_ok=True)
    (d / f'wms-{year}.json').write_text(json.dumps({'key': f'wms-{year}', 'url': W.report_url(year), 'read_at': read_at,
                                                    'rows': rows, 'returned_rows': len(rows)}))


def snapshot():
    import argparse
    return W.fetch_snapshot(argparse.Namespace(since=2026, from_raw=False, file_dir=None, refresh=False))


def fixture_rows():
    return C.csv_rows((FIX / 'wms.csv').read_bytes(), W.REQUIRED)


def test_an_empty_report_saved_on_dec_31_is_asked_on_jan_1_and_is_a_fault_if_still_empty(dep, tmp_path):
    Clock.at = datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc)
    cache(tmp_path, 2026, '2027-01-01T04:30:00+00:00', [])          # 23:30 on Dec. 31 in Pennsylvania
    cache(tmp_path, 2027, '2027-01-01T05:30:00+00:00', [])
    dep.answers[2026] = HEADER_ONLY
    r = snapshot()
    assert [c for c in dep.calls if '2026' in c] and r['complete'] is False
    (f,) = r['failures']
    assert f['partition'] == 'wms-2026' and f['error'] == W.EMPTY
    # the next run, before its retry time: still listed as a failure, never a complete read
    dep.calls.clear()
    Clock.at = datetime(2027, 1, 1, 6, 30, tzinfo=timezone.utc)
    r = snapshot()
    assert dep.calls == [] and [x['partition'] for x in r['failures']] == ['wms-2026'] and r['complete'] is False


def test_an_empty_report_saved_on_dec_31_is_good_once_it_has_rows(dep, tmp_path):
    Clock.at = datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc)
    cache(tmp_path, 2026, '2027-01-01T04:30:00+00:00', [])
    cache(tmp_path, 2027, '2027-01-01T05:30:00+00:00', [])
    dep.answers[2026] = (FIX / 'wms.csv').read_bytes()
    r = snapshot()
    assert r['failures'] == [] and r['complete'] is True
    snap = next(p for p in r['partitions'] if p['key'] == 'wms-2026')
    assert len(snap['rows']) == len(fixture_rows())


def test_an_empty_past_year_replayed_from_the_cache_is_not_complete(dep, tmp_path):
    import argparse
    cache(tmp_path, 2026, '2027-01-01T04:30:00+00:00', [])
    cache(tmp_path, 2027, '2027-01-01T05:30:00+00:00', [])
    r = W.fetch_snapshot(argparse.Namespace(since=2026, from_raw=True, file_dir=None, refresh=False))
    assert dep.calls == [] and r['pending'] == ['wms-2026'] and r['complete'] is False


def test_the_year_before_is_read_at_the_short_interval_in_january_only(dep, tmp_path):
    Clock.at = datetime(2027, 1, 20, 14, 0, tzinfo=timezone.utc)
    cache(tmp_path, 2026, '2027-01-20T07:00:00+00:00', fixture_rows())     # seven hours old
    cache(tmp_path, 2027, '2027-01-20T13:00:00+00:00', [])
    dep.answers[2026] = (FIX / 'wms.csv').read_bytes()
    snapshot()
    assert [c for c in dep.calls if '01%2F01%2F2026' in c]
    dep.calls.clear()
    Clock.at = datetime(2027, 2, 2, 14, 0, tzinfo=timezone.utc)
    cache(tmp_path, 2026, '2027-01-26T14:00:00+00:00', fixture_rows())     # seven days old
    cache(tmp_path, 2027, '2027-02-02T13:00:00+00:00', [])
    r = snapshot()
    assert dep.calls == [] and r['complete'] is True
