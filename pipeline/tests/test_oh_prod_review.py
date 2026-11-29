"""The eight review findings on eddd44bd (Ohio SSO annual reports and Lima's notices), each a regression test."""
import copy
import json
import sys
import time

import pytest
import requests

from ingest import oh_sso_annual as S
from ingest import oh_lima_cso as L
from ingest import run_limits
from test_oh_sso_budget import NOW, OP, EPA_LINES, Site, Resp as SResp, later, text_pdf, reviewed
from test_oh_lima_middletown import REG, Resp, filled_form
from test_oh_lima_scanned import PAIR, U1, U2, scanned_pdf, SCANNED


@pytest.fixture(autouse=True)
def _no_raw(monkeypatch):
    monkeypatch.setattr(S, 'save_raw', lambda *a, **k: None)
    monkeypatch.setattr(L, 'save_raw', lambda *a, **k: None)
    monkeypatch.setattr(L, 'load_outfall_registry', lambda: REG)


def epa_catalog(*urls):
    return {'operators': [dict(OP, documents=[{'url': u, 'title': f'r{i}.pdf', 'format': 'epa4238'}
                                              for i, u in enumerate(urls)])]}


# ---------------------------------------------------------------- 1. a cached read needs its row file

def test_a_missing_row_file_is_read_again_in_the_same_run(tmp_path):
    url = 'https://example.org/a.pdf'
    site = Site({url: (text_pdf(EPA_LINES), '"a1"', None)})
    state, out = tmp_path / 'state.json', tmp_path / 'events.json'
    assert S.run(epa_catalog(url), state, out, NOW, site, pause=False) == 0
    S.report_file(state, url).unlink()
    assert S.run(epa_catalog(url), state, out, later(hours=1), site, pause=False) == 0
    assert len(site.calls) == 2 and 'If-None-Match' not in site.calls[1][1]   # a plain request, then parsed
    doc = json.loads(out.read_text())
    assert doc['ok'] is True and len(doc['records']) == 2


def test_a_missing_row_file_that_cannot_be_read_again_keeps_the_published_rows(tmp_path):
    url = 'https://example.org/a.pdf'
    site = Site({url: (text_pdf(EPA_LINES), '"a1"', None)})
    state, out = tmp_path / 'state.json', tmp_path / 'events.json'
    S.run(epa_catalog(url), state, out, NOW, site, pause=False)
    published = json.loads(out.read_text())['records']
    S.report_file(state, url).unlink()

    class Down:
        def get(self, *a, **k):
            raise requests.ConnectionError('offline')

    assert S.run(epa_catalog(url), state, out, later(hours=1), Down(), pause=False) == 1
    doc = json.loads(out.read_text())
    assert doc['ok'] is False and doc['partial_at'] and 'saved rows' in doc['error']
    assert sorted(r['event_id'] for r in doc['records']) == sorted(r['event_id'] for r in published)
    assert doc['meta']['rows_recovered'] == [url]


def test_an_unreadable_row_file_is_recovered_and_read_again_next_run(tmp_path):
    url = 'https://example.org/a.pdf'
    site = Site({url: (text_pdf(EPA_LINES), '"a1"', None)})
    state, out = tmp_path / 'state.json', tmp_path / 'events.json'
    S.run(epa_catalog(url), state, out, NOW, site, pause=False)
    S.report_file(state, url).write_text('{"records": [truncated')
    assert S.run(epa_catalog(url), state, out, later(hours=1), site, pause=False) == 1
    doc = json.loads(out.read_text())
    assert doc['ok'] is False and len(doc['records']) == 2
    assert S.run(epa_catalog(url), state, out, later(hours=2), site, pause=False) == 0
    assert 'If-None-Match' not in site.calls[-1][1] and json.loads(out.read_text())['ok'] is True


# ---------------------------------------------------------------- 2. earlier cumulative editions are consolidated

HEIGHTS = {'id': 'heights', 'name': 'Cleveland Heights', 'default_format': 'heights',
           'cumulative_editions': {'match': r'^SSO Report - ', 'note': 'Each edition restates the matrix.'}}
ISSUES = [{'page': p, 'reason': 'No labelled site on this matrix row', 'cells': 3} for p in range(1, 40)]


def edition(period, cells, volume=None):
    rows = S.normalize([dict(site=s, site_name='Example site', date=d, page=1, indication='B',
                             record_kind='overflow', source_text=f'{s} | {d} | B',
                             **({'volume': volume, 'unit': 'MG'} if volume and s == 'CH-1' else {}))
                        for s, d in cells], HEIGHTS, f'https://example.org/DocumentCenter/View/{period}', NOW)
    for r in rows:
        r['raw'].update(report_period=period, matrix_review_issues=copy.deepcopy(ISSUES))
    return rows


def test_earlier_cumulative_editions_are_consolidated_keeping_every_identity_and_unstated_value(tmp_path):
    path = tmp_path / 'state.json'
    old1 = 'https://example.org/DocumentCenter/View/2026-08'
    old2 = 'https://example.org/DocumentCenter/View/2026-09'
    new = 'https://example.org/DocumentCenter/View/2026-10'
    for url, rows in ((old1, edition('2026-08', [('CH-1', '8/1/2026'), ('CH-2', '8/2/2026')], volume='0.5')),
                      (old2, edition('2026-09', [('CH-1', '8/1/2026'), ('CH-3', '9/3/2026')])),
                      (new, edition('2026-10', [('CH-1', '8/1/2026'), ('CH-3', '9/3/2026')]))):
        holder = {'annual_reports': {}}
        S.H.store_reports_state(holder, {url: rows}, NOW)
        S.save_report(path, url, holder['annual_reports'][url])
    S.write_json(path, {'documents': {u: {'checked_at': NOW, 'seen_at': NOW, 'parse': 'read'}
                                      for u in (old1, old2, new)}})
    docs = [{'url': new, 'operator': HEIGHTS, 'format': 'heights', 'title': 'SSO Report - October 2026'}]
    rows, _ = S.refresh_documents(docs, path, later(hours=1), Site({}), pause=False,
                                  superseded={old1: 'heights', old2: 'heights'})
    assert not S.report_file(path, old1).exists() and not S.report_file(path, old2).exists()
    got = {r['event_id']: r for r in S.combine(rows)}
    ids = {r['event_id'] for r in got.values()}
    assert len(ids) == 3                                                 # CH-1, CH-2 (only in August), CH-3
    ch1 = next(r for r in got.values() if r['outfall_id'] == 'CH-1')
    assert ch1['source_url'] == new and ch1['volume_text'] == '0.5 MG'   # newest wins; unstated volume retained
    archive = S.report_dir(path) / 'editions-heights.json'
    text = archive.read_text()
    assert text.count('No labelled site on this matrix row') == 39          # issues stored once, not per row
    assert 'heights' in json.loads(path.read_text())['archives']
    assert old1 not in json.loads(path.read_text())['documents']


def test_a_saved_single_state_with_earlier_editions_is_consolidated(tmp_path):
    path = tmp_path / 'state.json'
    old = 'https://example.org/DocumentCenter/View/2026-08'
    new = 'https://example.org/DocumentCenter/View/2026-10'
    S.H.store_reports(path, {old: edition('2026-08', [('CH-1', '8/1/2026'), ('CH-2', '8/2/2026')]),
                             new: edition('2026-10', [('CH-1', '8/1/2026')])}, NOW)
    docs = [{'url': new, 'operator': HEIGHTS, 'format': 'heights', 'title': 'SSO Report - October 2026'}]
    rows, _ = S.refresh_documents(docs, path, later(hours=1), Site({}), pause=False, superseded={old: 'heights'})
    assert {r['outfall_id'] for r in S.combine(rows)} == {'CH-1', 'CH-2'}
    assert not S.report_file(path, old).exists() and (S.report_dir(path) / 'editions-heights.json').exists()


def test_collection_names_the_superseded_editions(tmp_path):
    op = dict(HEIGHTS, indexes=[{'url': 'https://example.org/cd/', 'match': r'SSO Report'}],
              documents=[{'url': 'https://example.org/DocumentCenter/View/24779/October-2026?bidId=',
                          'title': 'heights-2026-10.pdf', 'format': 'heights', 'report_period': '2026-10'}])
    page = '<a href="/DocumentCenter/View/24661">SSO Report - September 2026</a>'

    class Index:
        def get(self, url, **kw):
            return SResp(page.encode())

    _, meta = S.collect_documents({'operators': [op]}, tmp_path / 'i.json', NOW, Index(), pause=False)
    assert meta['superseded_editions'] == {'https://example.org/DocumentCenter/View/24661': 'heights'}


def test_row_files_store_a_repeated_review_list_once(tmp_path):
    path = tmp_path / 'state.json'
    url = 'https://example.org/DocumentCenter/View/2026-10'
    holder = {'annual_reports': {}}
    rows = edition('2026-10', [('CH-1', '8/1/2026'), ('CH-2', '8/2/2026'), ('CH-3', '8/3/2026')])
    S.H.store_reports_state(holder, {url: rows}, NOW)
    S.save_report(path, url, holder['annual_reports'][url])
    assert S.report_file(path, url).read_text().count('No labelled site on this matrix row') == 39
    assert S.load_report(path, url)['records'] == holder['annual_reports'][url]['records']


# ---------------------------------------------------------------- 3. index checks inside the run budget

def test_slow_indexes_stay_within_the_run_budget_and_the_run_is_partial(tmp_path, monkeypatch):
    monkeypatch.setattr(S, 'MIN_INDEX_S', 0.2)
    calls = []

    class Slow:
        def get(self, url, **kw):
            calls.append(url)
            time.sleep(10)

    op = dict(OP, default_format='epa4238', documents=[{'url': 'https://example.org/known.pdf', 'title': 'k.pdf'}],
              indexes=[{'url': 'https://example.org/a/', 'match': 'SSO'}, {'url': 'https://example.org/b/', 'match': 'SSO'}])
    out = tmp_path / 'events.json'
    began = time.monotonic()
    assert S.run({'operators': [op]}, tmp_path / 'state.json', out, NOW, Slow(), budget=1.5, pause=False) == 1
    assert time.monotonic() - began < 3.5 and calls == ['https://example.org/a/']
    doc = json.loads(out.read_text())
    assert doc['ok'] is False and doc['meta']['indexes_unchecked'] == ['https://example.org/a/', 'https://example.org/b/']
    assert '2 index pages not checked' in doc['error'] and doc['meta']['still_to_read'] == ['https://example.org/known.pdf']


def test_a_stop_during_index_checks_writes_partial_events_with_counts(tmp_path):
    class Stop:
        def get(self, url, **kw):
            raise S.Stopped('stopped by a signal')

    op = dict(OP, default_format='epa4238', documents=[{'url': 'https://example.org/known.pdf', 'title': 'k.pdf'}],
              indexes=[{'url': 'https://example.org/a/', 'match': 'SSO'}])
    out = tmp_path / 'events.json'
    assert S.run({'operators': [op]}, tmp_path / 'state.json', out, NOW, Stop(), pause=False) == 1
    doc = json.loads(out.read_text())
    assert doc['meta']['indexes_unchecked'] == ['https://example.org/a/']
    assert doc['meta']['still_to_read'] == ['https://example.org/known.pdf'] and 'stopped' in doc['error']


# ---------------------------------------------------------------- 4. saved fetch failures retry the next day

def test_saved_sso_fetch_failure_is_retried_the_next_day_and_a_read_error_weekly(tmp_path):
    a, b = 'https://example.org/a.pdf', 'https://example.org/b.pdf'
    path = tmp_path / 'state.json'
    S.write_json(path, {'annual_reports': {}, 'operator_report_failures': {
        a: {'checked_at': NOW, 'error': 'ConnectTimeout: timeout at example.org'},
        b: {'checked_at': NOW, 'error': 'ValueError: EPA 4238 event table is absent or image-only; review required'}}})
    site = Site({a: (text_pdf(EPA_LINES), None, None), b: (text_pdf(EPA_LINES), None, None)})
    docs = [{'url': a, 'operator': OP, 'format': 'epa4238'}, {'url': b, 'operator': OP, 'format': 'epa4238'}]
    S.refresh_documents(docs, path, later(hours=25), site, pause=False)
    assert [u for u, _ in site.calls] == [a]


def test_saved_lima_fetch_failure_is_retried_the_next_day_and_a_read_error_weekly(tmp_path):
    path, state = tmp_path / 'events.json', tmp_path / 'state.json'
    info1 = {'kind': 'initial', 'notice_day': '2026-09-12', 'label': '12 Sept 2026-4 Hour Overflow'}
    info2 = {'kind': 'supplemental', 'notice_day': '2026-09-12', 'label': '12 Sept 2026-7 Day Supplemental'}
    week = '2026-12-05T15:00:00+00:00'
    state.write_text(json.dumps({'notices': {}, 'attempts': {
        '1': {'attempted_at': NOW, 'next_retry_at': week, 'error': 'ConnectTimeout: timeout at www.limaohio.gov',
              'url': U1, 'notice': info1},
        '2': {'attempted_at': NOW, 'next_retry_at': week, 'error': 'PdfReadError: failed', 'url': U2, 'notice': info2}}}))
    calls = []

    def get(url):
        calls.append(url)
        r = Resp(PAIR)
        if url != L.URL:
            r.content = scanned_pdf() if url == U1 else filled_form('supplemental')
        return r

    L.run(path, state, later(hours=25), get=get)
    assert calls == [L.URL, U1]


# ---------------------------------------------------------------- 5. alias folding keeps distinct documents apart

def test_same_document_key_folds_only_safe_aliases():
    k = S.same_document_key
    assert k('https://example.org/Reports%2F2025.pdf') != k('https://example.org/reports/2025.pdf')
    assert k('https://example.org/Reports%2F2025.pdf') != k('https://example.org/Reports/2025.pdf')
    assert k('https://example.org/Reports/2025.pdf') != k('https://example.org/reports/2025.pdf')
    assert k('https://example.org/a%3Fb.pdf') != k('https://example.org/a?b.pdf')
    assert k('https://example.org/Water Recovery/2025.pdf') == k('https://example.org/Water%20Recovery/2025.pdf')
    assert k('https://example.org/%7Euser/r.pdf') == k('https://example.org/~user/r.pdf')
    assert k('https://example.org/DocumentCenter/View/24779') == k('https://example.org/DocumentCenter/View/24779/Oct?bidId=')


# ---------------------------------------------------------------- 6. Lima's budget bounds the notice in progress

def test_lima_budget_bounds_the_whole_run_including_a_notice_in_progress(tmp_path):
    path, state = tmp_path / 'events.json', tmp_path / 'state.json'
    links = ''.join(f'<a href="/DocumentCenter/View/{20 + i}">{1 + i} Oct 2026-7 Day Supplemental</a>' for i in range(5))
    form = filled_form('supplemental')

    def get(url):
        time.sleep(0.4)
        r = Resp(links)
        if url != L.URL:
            r.content = form
        return r

    began = time.monotonic()
    assert L.run(path, state, NOW, get=get, budget=1.0) == 1
    assert time.monotonic() - began < 1.4                                 # the run, not only its starts, is bounded
    doc = json.loads(path.read_text())
    assert doc['ok'] is False and doc['meta']['still_to_read'] == 4 and len(doc['records']) == 1
    assert L.run(path, state, later(hours=1), get=get, budget=30) == 0
    assert len(json.loads(path.read_text())['records']) == 5


# ---------------------------------------------------------------- 7. Lima turns SIGTERM into a partial write

def test_lima_stop_mid_run_checkpoints_and_writes_partial_events(tmp_path):
    path, state = tmp_path / 'events.json', tmp_path / 'state.json'
    path.write_text(json.dumps({'records': [], 'ok': True, 'last_ok_at': NOW}))
    links = ''.join(f'<a href="/DocumentCenter/View/{20 + i}">{1 + i} Oct 2026-7 Day Supplemental</a>' for i in range(4))
    calls = []

    def get(url):
        calls.append(url)
        if len(calls) == 3:
            raise L.Stopped('stopped by a signal')
        r = Resp(links)
        if url != L.URL:
            r.content = filled_form('supplemental')
        return r

    assert L.run(path, state, NOW, get=get) == 1
    doc = json.loads(path.read_text())
    assert doc['ok'] is False and doc['partial_at'] and 'stopped' in doc['error']
    assert doc['meta']['still_to_read'] == 3 and len(doc['records']) == 1
    assert len(json.loads(state.read_text())['attempts']) == 1


def test_lima_main_turns_sigterm_into_stopped(monkeypatch):
    seen = []
    monkeypatch.setattr(L, 'run', lambda *a, **k: seen.append(run_limits.signal.getsignal(run_limits.signal.SIGTERM)) or 0)
    previous = run_limits.signal.getsignal(run_limits.signal.SIGTERM)
    try:
        assert L.main([]) == 0
        assert seen and seen[0] is run_limits._stop
    finally:
        run_limits.signal.signal(run_limits.signal.SIGTERM, previous)


# ---------------------------------------------------------------- 8. a failed recheck keeps the confirmed scan

def test_a_failed_recheck_of_a_scanned_notice_keeps_the_scan(tmp_path):
    path, state = tmp_path / 'events.json', tmp_path / 'state.json'
    down = {'on': False}

    def get(url):
        if down['on'] and url == U1:
            raise requests.ConnectTimeout('connection timed out')
        r = Resp(PAIR)
        if url != L.URL:
            r.content = scanned_pdf() if url == U1 else filled_form('supplemental')
        return r

    assert L.run(path, state, NOW, get=get) == 0
    down['on'] = True
    assert L.run(path, state, later(days=7, hours=1), get=get) == 1
    doc = json.loads(path.read_text())
    assert doc['meta']['scanned_notices'][0]['url'] == U1
    assert doc['records'][0]['raw']['unread_notices'][0]['url'] == U1
    assert [r['source_record_id'] for r in doc['records']] == ['2026-09-12:002']    # no read-failure placeholder
    down['on'] = False
    assert L.run(path, state, later(days=8, hours=2), get=get) == 0
    assert not json.loads(path.read_text())['meta']['errors']


def _save_editions(path, *items):
    for url, rows in items:
        holder = {'annual_reports': {}}
        S.H.store_reports_state(holder, {url: rows}, NOW)
        S.save_report(path, url, holder['annual_reports'][url])


def test_consolidation_over_two_runs_keeps_every_editions_citation(tmp_path):
    path = tmp_path / 'state.json'
    old1, old2 = 'https://example.org/DocumentCenter/View/2026-08', 'https://example.org/DocumentCenter/View/2026-09'
    _save_editions(path, (old1, edition('2026-08', [('CH-1', '8/1/2026')])))
    S.write_json(path, {'documents': {old1: {'checked_at': NOW, 'parse': 'read', 'rows_saved': True}}})
    S.refresh_documents([], path, later(hours=1), Site({}), pause=False, superseded={old1: 'heights'})
    _save_editions(path, (old2, edition('2026-09', [('CH-1', '8/1/2026')])))
    rows, _ = S.refresh_documents([], path, later(hours=2), Site({}), pause=False,
                                  superseded={old1: 'heights', old2: 'heights'})
    (row,) = rows
    assert row['source_url'] == old2 and row['raw']['also_in_editions'] == [old1]


def test_a_damaged_archive_is_never_overwritten_by_consolidation(tmp_path):
    path = tmp_path / 'state.json'
    old = 'https://example.org/DocumentCenter/View/2026-08'
    _save_editions(path, (old, edition('2026-08', [('CH-1', '8/1/2026')])))
    S.archive_file(path, 'heights').write_text('{"records": [cut')
    S.write_json(path, {'archives': {'heights': {'editions': ['https://example.org/DocumentCenter/View/2026-07']}}})
    S.refresh_documents([], path, later(hours=1), Site({}), pause=False, superseded={old: 'heights'})
    assert S.report_file(path, old).exists()
    assert S.archive_file(path, 'heights').read_text() == '{"records": [cut'


def test_consolidation_stops_when_the_run_has_no_time_left(tmp_path):
    path = tmp_path / 'state.json'
    old = 'https://example.org/DocumentCenter/View/2026-08'
    _save_editions(path, (old, edition('2026-08', [('CH-1', '8/1/2026')])))
    S.refresh_documents([], path, later(hours=1), Site({}), pause=False, superseded={old: 'heights'}, budget=1)
    assert S.report_file(path, old).exists() and not S.archive_file(path, 'heights').exists()


def test_a_notice_never_read_is_tried_like_a_new_one_not_as_a_weekly_recheck(tmp_path, monkeypatch):
    monkeypatch.setattr(L, 'REVISIT_BUDGET_S', 0)          # no weekly recheck starts in this run
    path, state = tmp_path / 'events.json', tmp_path / 'state.json'
    info = {'kind': 'supplemental', 'notice_day': '2026-09-12', 'label': '12 Sept 2026-7 Day Supplemental'}
    state.write_text(json.dumps({'notices': {}, 'attempts': {'2': {
        'attempted_at': NOW, 'next_retry_at': '2026-11-29T15:00:00+00:00',
        'error': 'ConnectTimeout: timeout at www.limaohio.gov', 'url': U2, 'notice': info}}}))
    calls = []

    def get(url):
        calls.append(url)
        r = Resp(PAIR.split('</a>')[1] + '</a>')
        if url != L.URL:
            r.content = filled_form('supplemental')
        return r

    assert L.run(path, state, later(hours=25), get=get) == 0 and calls == [L.URL, U2]


# ---------------------------------------------------------------- re-read of a8f77637

def test_a_reread_after_a_lost_row_file_keeps_published_identities_it_omits(tmp_path):
    url = 'https://example.org/a.pdf'
    site = Site({url: (text_pdf(EPA_LINES), '"a1"', None)})
    state, out = tmp_path / 'state.json', tmp_path / 'events.json'
    S.run(epa_catalog(url), state, out, NOW, site, pause=False)
    S.report_file(state, url).unlink()
    site.docs[url] = (text_pdf(EPA_LINES[:3]), '"a2"', None)          # the reread omits site 302
    assert S.run(epa_catalog(url), state, out, later(hours=1), site, pause=False) == 1
    doc = json.loads(out.read_text())
    assert sorted(r['outfall_id'] for r in doc['records']) == ['301', '302']
    assert 'omitted 1 saved record' in json.dumps(doc['meta']['errors']) and doc['ok'] is False
    saved = S.load_report(state, url)
    assert saved['retained_missing_ids'] and len(saved['records']) == 2


def test_a_due_document_whose_row_file_is_damaged_is_merged_with_its_published_rows(tmp_path):
    url = 'https://example.org/a.pdf'
    site = Site({url: (text_pdf(EPA_LINES), '"a1"', None)})
    state, out = tmp_path / 'state.json', tmp_path / 'events.json'
    S.run(epa_catalog(url), state, out, NOW, site, pause=False)
    S.report_file(state, url).write_text('{"records": [cut')
    site.docs[url] = (text_pdf(EPA_LINES[:3]), '"a2"', None)
    S.run(epa_catalog(url), state, out, later(days=8), site, pause=False)
    assert sorted(r['outfall_id'] for r in json.loads(out.read_text())['records']) == ['301', '302']
    assert list(S.report_dir(state).glob('*.unreadable-*'))                  # the damaged file is kept aside


def two_editions(volume_old, volume_new):
    old = 'https://example.org/DocumentCenter/View/2026-08'
    new = 'https://example.org/DocumentCenter/View/2026-09'
    a = edition('2026-08', [('CH-1', '8/1/2026')], volume=volume_old)
    b = edition('2026-09', [('CH-1', '8/1/2026')], volume=volume_new)
    return old, new, a, b


def test_a_newer_edition_shows_its_value_and_keeps_the_older_one_on_the_record(tmp_path):
    old, new, a, b = two_editions('0.5', '0.7')
    (row,) = S.combine(a + b)
    assert row['volume_text'] == '0.7 MG' and row['source_url'] == new
    assert {'field': 'volume_text', 'value': '0.5 MG', 'edition': old, 'report_period': '2026-08'} in \
        row['raw']['earlier_edition_values']
    assert {'field': 'volume_gal', 'value': 500000.0, 'edition': old, 'report_period': '2026-08'} in \
        row['raw']['earlier_edition_values']


def test_a_value_the_newer_edition_leaves_unstated_keeps_the_older_one(tmp_path):
    old, new, a, b = two_editions('0.5', None)
    (row,) = S.combine(a + b)
    assert row['volume_text'] == '0.5 MG' and not row['raw'].get('earlier_edition_values')


def test_earlier_values_survive_consolidation_into_the_archive(tmp_path):
    path = tmp_path / 'state.json'
    old, new, a, b = two_editions('0.5', '0.7')
    _save_editions(path, (old, a), (new, b))
    S.refresh_documents([], path, later(hours=1), Site({}), pause=False, superseded={old: 'heights', new: 'heights'})
    (row,) = S.read_report_file(S.archive_file(path, 'heights'))['records']
    assert row['volume_text'] == '0.7 MG'
    assert any(v['value'] == '0.5 MG' and v['edition'] == old for v in row['raw']['earlier_edition_values'])


def test_an_archive_with_a_missing_shared_value_or_rows_is_unreadable(tmp_path):
    path = tmp_path / 'state.json'
    url = 'https://example.org/DocumentCenter/View/2026-10'
    holder = {'annual_reports': {}}
    S.H.store_reports_state(holder, {url: edition('2026-10', [('CH-1', '8/1/2026'), ('CH-2', '8/2/2026')])}, NOW)
    S.save_report(path, url, holder['annual_reports'][url])
    f = S.report_file(path, url)
    packed = json.loads(f.read_text())
    broken = dict(packed, shared={})
    f.write_text(json.dumps(broken))
    assert S.read_report_file(f) is None                      # a $shared reference that does not resolve
    cut = dict(packed, records=packed['records'][:1])
    f.write_text(json.dumps(cut))
    assert S.read_report_file(f) is None                      # fewer rows than the file says it holds


def test_a_damaged_archive_is_set_aside_and_recovered_from_published_rows(tmp_path):
    path = tmp_path / 'state.json'
    old = 'https://example.org/DocumentCenter/View/2026-08'
    rows = edition('2026-08', [('CH-1', '8/1/2026'), ('CH-2', '8/2/2026')])
    _save_editions(path, (old, rows))
    S.refresh_documents([], path, later(hours=1), Site({}), pause=False, superseded={old: 'heights'})
    archive = S.archive_file(path, 'heights')
    packed = json.loads(archive.read_text())
    archive.write_text(json.dumps(dict(packed, records=packed['records'][:1])))
    got, meta = S.refresh_documents([], path, later(hours=2), Site({}), pause=False, previous_records=S.combine(rows))
    assert {r['outfall_id'] for r in got} == {'CH-1', 'CH-2'} and meta['rows_recovered'] == ['editions:heights']
    assert list(S.report_dir(path).glob('editions-heights.json.unreadable-*'))


def test_lima_timed_out_weekly_recheck_makes_the_run_partial(tmp_path):
    path, state = tmp_path / 'events.json', tmp_path / 'state.json'
    slow = {'on': False}

    def get(url):
        if slow['on'] and url != L.URL:
            time.sleep(5)
        r = Resp(PAIR)
        if url != L.URL:
            r.content = scanned_pdf() if url == U1 else filled_form('supplemental')
        return r

    assert L.run(path, state, NOW, get=get) == 0
    slow['on'] = True
    began = time.monotonic()
    assert L.run(path, state, later(days=7, hours=1), get=get, budget=0.5) == 1
    assert time.monotonic() - began < 2
    doc = json.loads(path.read_text())
    assert doc['ok'] is False and doc['partial_at'] and doc['meta']['not_read_in_time'] == 1
    assert len(doc['records']) == 1


def test_lima_stop_during_the_index_writes_held_records_partial_with_a_count(tmp_path):
    path, state = tmp_path / 'events.json', tmp_path / 'state.json'

    def get(url):
        r = Resp(PAIR)
        if url != L.URL:
            r.content = scanned_pdf() if url == U1 else filled_form('supplemental')
        return r

    L.run(path, state, NOW, get=get)

    def stop(url):
        raise L.Stopped('stopped by a signal')

    assert L.run(path, state, later(days=7, hours=1), get=stop) == 1
    doc = json.loads(path.read_text())
    assert doc['ok'] is False and doc['partial_at'] and 'stopped' in doc['error']
    assert len(doc['records']) == 1 and doc['meta']['still_to_read'] == 2 and doc['meta']['index_read'] is False


def test_lima_sigterm_during_a_checkpoint_is_held_until_it_is_written(tmp_path, monkeypatch):
    import os
    import signal
    path, state = tmp_path / 'events.json', tmp_path / 'state.json'
    links = ''.join(f'<a href="/DocumentCenter/View/{20 + i}">{1 + i} Oct 2026-7 Day Supplemental</a>' for i in range(3))

    def get(url):
        r = Resp(links)
        if url != L.URL:
            r.content = filled_form('supplemental')
        return r

    real = L.write_json
    sent = {'n': 0}

    def write(p, obj):
        if p == state and sent['n'] == 0:
            sent['n'] = 1
            os.kill(os.getpid(), signal.SIGTERM)       # arrives while the checkpoint is being written
        return real(p, obj)

    monkeypatch.setattr(L, 'write_json', write)
    previous = signal.getsignal(signal.SIGTERM)
    run_limits.stop_on_term()
    try:
        assert L.run(path, state, NOW, get=get) == 1
    finally:
        signal.signal(signal.SIGTERM, previous)
    doc = json.loads(path.read_text())
    assert doc['ok'] is False and 'stopped' in doc['error'] and doc['meta']['still_to_read'] == 2
    assert len(json.loads(state.read_text())['attempts']) == 1 and len(doc['records']) == 1


def test_hard_deadline_restores_an_earlier_interval_timer():
    import signal
    previous = signal.signal(signal.SIGALRM, lambda *a: None)
    try:
        signal.setitimer(signal.ITIMER_REAL, 30)
        with run_limits.hard_deadline(5, 'a step'):
            pass
        remaining, _ = signal.getitimer(signal.ITIMER_REAL)
        assert 25 < remaining <= 30
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
