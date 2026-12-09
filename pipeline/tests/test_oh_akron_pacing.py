"""Akron's map, three follow-ups (2026-12-09).

1. A gone document is asked once a week. A document only sites that left the map list, once it answers gone (HTTP 404
   or 410, or a page in its place), is remembered in the reader's state and asked again at most once a week
   (GONE_ASK_AGAIN_HOURS, 168), not every hourly run. One that answers again is read and forgotten; one a site on the
   map lists is asked every run and fails as before; Toledo's documents (no left_map option) are unchanged.
2. The mass-drop limit is share-based: more absent at once than the smaller of four and a fifth of the sites on the
   map (rounded down, never below one) is held for a check.
3. A state file in the shape the reader keeps today (missing_since, held_for_check, _left_map_at) keeps every mark: the
   24-hour clock of CSO32 to CSO35 ends when it would have.

Saved layer answers (the 28-site map of 2026-11-28) and fixed clock times throughout."""
import copy
import json

import pytest
import requests

from ingest import oh_akron_cso as AK
from ingest import oh_akron_history as A
from ingest import oh_cso_history as H
from tests.test_oh_akron_held_and_gone import (CUYAHOGA, FIVE, FIVE_KEYS, LOG32, PDFS, RACK32, T0, T1, T1_1H, T1_25H,
                                                T1_26H, T1_3D, Answer, Site, confirm, full, main_poll, only,  # noqa: F401
                                                saved_sites, without)

RACKS = [PDFS + f'Rack{n}.pdf' for n in (32, 33, 34, 35)]


def plus_hours(t, h):
    from datetime import datetime, timedelta
    return (datetime.fromisoformat(t.replace('Z', '+00:00')) + timedelta(hours=h)).isoformat().replace('+00:00', 'Z')


class Counting:
    """A stand-in session that counts its requests and answers with what `answer` gives for the address."""
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def get(self, url, *a, **kw):
        self.calls.append(url)
        got = self.answer(url)
        if isinstance(got, Exception):
            raise got
        return got


def stored(tmp_path):
    path = tmp_path / 'akron.json'
    H.store_reports(path, {RACK32: A.parse_log(LOG32, RACK32, T0)}, T0)
    return path, H.held(path)


LEFT = [(RACK32, 'log', {'left_map': True, 'pause': False})]


# 1. A gone document is asked once a week

def test_a_gone_document_of_a_site_that_left_is_asked_once_a_week(tmp_path, monkeypatch):
    monkeypatch.setattr(A, 'save_raw', lambda *a, **kw: None)
    path, before = stored(tmp_path)
    site = Counting(lambda url: Answer(url, 404, b''))
    rows, meta = A.refresh_documents(LEFT, path, T1_25H, site)
    assert site.calls == [RACK32] and list(meta['gone']) == [RACK32] and meta['errors'] == {}
    memory = json.loads(path.read_text())['gone_documents']
    assert memory == {RACK32: {'note': 'HTTPError: HTTP 404 at www.akronwaterwaysrenewed.com',
                               'gone_since': T1_25H, 'last_asked_at': T1_25H}}
    for hours in (1, 24, 167):
        rows, meta = A.refresh_documents(LEFT, path, plus_hours(T1_25H, hours), site)
        assert site.calls == [RACK32] and meta['gone'] == {} and meta['errors'] == {}
        assert meta['gone_not_asked'] == {RACK32: {'note': 'HTTPError: HTTP 404 at www.akronwaterwaysrenewed.com',
                                                   'gone_since': T1_25H, 'last_asked_at': T1_25H,
                                                   'ask_again_after': plus_hours(T1_25H, 168)}}
        assert rows == before and len(rows) == 1
    week = plus_hours(T1_25H, 168)
    rows, meta = A.refresh_documents(LEFT, path, week, site)
    assert site.calls == [RACK32, RACK32] and list(meta['gone']) == [RACK32]
    assert json.loads(path.read_text())['gone_documents'][RACK32] == {
        'note': 'HTTPError: HTTP 404 at www.akronwaterwaysrenewed.com', 'gone_since': T1_25H, 'last_asked_at': week}
    assert rows == before and json.loads(path.read_text())['annual_reports'][RACK32]['fetched_at'] == T0


def test_a_gone_document_that_answers_again_is_read_and_forgotten(tmp_path, monkeypatch):
    monkeypatch.setattr(A, 'save_raw', lambda *a, **kw: None)
    path, _ = stored(tmp_path)
    A.refresh_documents(LEFT, path, T1_25H, Site(lambda url: Answer(url, 410, b'')))
    week = plus_hours(T1_25H, 168)
    site = Counting(lambda url: Answer(url, 200, b'%PDF-1.4 back'))
    rows, meta = A.refresh_documents(LEFT, path, week, site, parsers={'log': lambda b, u, n: A.parse_log(LOG32, u, n)})
    assert site.calls == [RACK32] and meta['fetched'] == [RACK32] and meta['gone'] == {} and meta['errors'] == {}
    state = json.loads(path.read_text())
    assert 'gone_documents' not in state and state['annual_reports'][RACK32]['fetched_at'] == week


def test_force_asks_a_remembered_document(tmp_path, monkeypatch):
    monkeypatch.setattr(A, 'save_raw', lambda *a, **kw: None)
    path, _ = stored(tmp_path)
    site = Counting(lambda url: Answer(url, 404, b''))
    A.refresh_documents(LEFT, path, T1_25H, site)
    A.refresh_documents(LEFT, path, T1_26H, site, force=True)
    assert site.calls == [RACK32, RACK32]


def test_a_failure_other_than_gone_on_the_weekly_ask_is_an_error_and_is_asked_again_next_run(tmp_path, monkeypatch):
    monkeypatch.setattr(A, 'save_raw', lambda *a, **kw: None)
    path, before = stored(tmp_path)
    A.refresh_documents(LEFT, path, T1_25H, Site(lambda url: Answer(url, 404, b'')))
    week = plus_hours(T1_25H, 168)
    site = Counting(lambda url: requests.ReadTimeout('timed out'))
    rows, meta = A.refresh_documents(LEFT, path, week, site)
    assert list(meta['errors']) == [RACK32] and meta['gone'] == {} and rows == before
    assert json.loads(path.read_text())['gone_documents'][RACK32]['last_asked_at'] == T1_25H
    rows, meta = A.refresh_documents(LEFT, path, plus_hours(week, 1), site)
    assert site.calls == [RACK32, RACK32] and list(meta['errors']) == [RACK32]


def test_a_remembered_document_a_site_on_the_map_lists_again_is_asked_and_fails_as_before(tmp_path, monkeypatch):
    monkeypatch.setattr(A, 'save_raw', lambda *a, **kw: None)
    path, before = stored(tmp_path)
    A.refresh_documents(LEFT, path, T1_25H, Site(lambda url: Answer(url, 404, b'')))
    site = Counting(lambda url: Answer(url, 404, b''))
    for hours in (1, 2):
        rows, meta = A.refresh_documents([(RACK32, 'log', {'pause': False})], path, plus_hours(T1_25H, hours), site)
        assert list(meta['errors']) == [RACK32] and meta['gone'] == {} and meta['gone_not_asked'] == {}
        assert rows == before
    assert site.calls == [RACK32, RACK32] and 'gone_documents' not in json.loads(path.read_text())


def test_toledo_documents_are_asked_every_run_and_its_state_gains_no_key(tmp_path, monkeypatch):
    """Toledo's reader (ingest/oh_toledo_cso.py) passes documents with no left_map option: a missing one is an error on
    every run, asked every run, and its state file is written only by the document store, never by the memory."""
    monkeypatch.setattr(A, 'save_raw', lambda *a, **kw: None)
    path = tmp_path / 'toledo.json'
    url = 'https://example.org/toledo/daily.pdf'
    path.write_text(json.dumps({'annual_reports': {}}))
    site = Counting(lambda u: Answer(u, 404, b''))
    for now in (T1, T1_1H, T1_25H):
        _, meta = A.refresh_documents([(url, 'daily', {'pause': False})], path, now, site,
                                      parsers={'daily': lambda b, u, n: []})
        assert list(meta['errors']) == [url] and meta['gone'] == {} and meta['gone_not_asked'] == {}
    assert site.calls == [url] * 3 and json.loads(path.read_text()) == {'annual_reports': {}}


def test_main_asks_the_documents_of_sites_that_left_once_a_week(tmp_path, monkeypatch, confirm, capsys):
    gone = {url: Answer(url, 404, b'') for url in RACKS}
    first_absent, day_later = '2026-12-08T19:00:00Z', '2026-12-09T20:00:00Z'
    main_poll(monkeypatch, tmp_path, full(), T0)
    main_poll(monkeypatch, tmp_path, without(full(), *CUYAHOGA), first_absent, gone)
    code, feed, calls = main_poll(monkeypatch, tmp_path, without(full(), *CUYAHOGA), day_later, gone)
    assert code == 0 and all(url in calls for url in RACKS) and sorted(feed['meta']['history']['gone']) == RACKS
    capsys.readouterr()
    hour_later = plus_hours(day_later, 1)
    code, feed, calls = main_poll(monkeypatch, tmp_path, without(full(), *CUYAHOGA), hour_later, gone)
    assert code == 0 and feed['ok'] is True and not any(url in calls for url in RACKS)
    history = feed['meta']['history']
    assert history['gone'] == {} and history['errors'] == {} and sorted(history['gone_not_asked']) == RACKS
    out = capsys.readouterr().out
    for url in RACKS:
        assert (f'a document only sites that left the map list was gone when last asked (HTTPError: HTTP 404 at '
                f'www.akronwaterwaysrenewed.com, {day_later}); not asked again before {plus_hours(day_later, 168)}; '
                f'its stored records kept: {url}') in out
    code, feed, calls = main_poll(monkeypatch, tmp_path, without(full(), *CUYAHOGA), plus_hours(day_later, 168), gone)
    assert code == 0 and all(url in calls for url in RACKS)


# 2. The mass-drop limit is share-based

@pytest.mark.parametrize('on_map, limit', [(28, 4), (24, 4), (20, 4), (19, 3), (15, 3), (14, 2), (10, 2), (9, 1),
                                           (5, 1), (4, 1), (1, 1), (0, 1)])
def test_the_limit_is_four_or_a_fifth_of_the_map_never_below_one(on_map, limit):
    assert AK.leaving_limit(on_map) == limit


def ten():
    """A small map: the first ten sites of the saved 28."""
    return only(full(), *[f['attributes']['name'] for f in full()['features'][:10]])


def ten_keys():
    return [AK.site_key(f['attributes']) for f in ten()['features']]


def test_on_a_map_of_ten_three_gone_at_once_are_held(tmp_path, confirm):
    path = tmp_path / 'akron.json'
    AK.run(ten(), T0, path)
    names = [f['attributes']['name'] for f in ten()['features']]
    _, meta = AK.run(without(ten(), *names[:3]), T1, path)
    assert meta['poll']['leaving_limit'] == 2 and meta['poll']['held_for_check'] == sorted(ten_keys()[:3])
    _, meta = AK.run(without(ten(), *names[:3]), T1_3D, path)
    assert meta['poll']['left_map'] == [] and meta['poll']['incomplete'] is True


def test_on_a_map_of_ten_two_gone_at_once_leave_after_a_day(tmp_path, confirm):
    path = tmp_path / 'akron.json'
    AK.run(ten(), T0, path)
    names = [f['attributes']['name'] for f in ten()['features']]
    AK.run(without(ten(), *names[:2]), T1, path)
    _, meta = AK.run(without(ten(), *names[:2]), T1_25H, path)
    assert meta['poll']['held_for_check'] == [] and meta['poll']['left_map'] == sorted(ten_keys()[:2])
    assert meta['poll']['incomplete'] is False


def test_the_limit_counts_the_sites_still_on_the_map(tmp_path, confirm):
    """21 sites (limit 4); two leave after a day, leaving 19 (limit 3): then four gone at once are held."""
    names = [f['attributes']['name'] for f in full()['features'][:21]]
    doc = only(full(), *names)
    path = tmp_path / 'akron.json'
    AK.run(doc, T0, path)
    AK.run(without(doc, *names[:2]), T1, path)
    _, meta = AK.run(without(doc, *names[:2]), T1_25H, path)
    assert len(meta['poll']['left_map']) == 2 and meta['poll']['leaving_limit'] == 4
    _, meta = AK.run(without(doc, *names[:6]), T1_26H, path)
    assert meta['poll']['leaving_limit'] == 3 and len(meta['poll']['held_for_check']) == 4


def test_on_a_map_of_four_one_may_leave_and_two_are_held(tmp_path, confirm):
    names = [f['attributes']['name'] for f in full()['features'][:4]]
    doc = only(full(), *names)
    path = tmp_path / 'akron.json'
    AK.run(doc, T0, path)
    AK.run(without(doc, names[0]), T1, path)
    _, meta = AK.run(without(doc, names[0]), T1_25H, path)
    assert meta['poll']['leaving_limit'] == 1 and len(meta['poll']['left_map']) == 1
    _, meta = AK.run(without(doc, *names[:3]), T1_26H, path)
    assert meta['poll']['leaving_limit'] == 1 and len(meta['poll']['held_for_check']) == 2


def test_main_names_the_limit_it_applied(tmp_path, monkeypatch, confirm, capsys):
    names = [f['attributes']['name'] for f in ten()['features']]
    main_poll(monkeypatch, tmp_path, ten(), T0)
    capsys.readouterr()
    code, feed, _ = main_poll(monkeypatch, tmp_path, without(ten(), *names[:3]), T1_25H)
    assert code == 1 and '3 saved sites the map leaves out are held for a check (more than 2 went at once)' in \
        feed['error']
    assert '3 held for a check (more than 2 went at once)' in capsys.readouterr().out


def test_a_degraded_answer_beside_an_existing_hold_starts_no_new_hold(tmp_path, confirm):
    """Review P2 (2026-12-08), the case with a hold already in place: five sites held, then a truncated answer that also
    leaves out a sixth gives the sixth neither a hold nor an absence clock."""
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), *FIVE), T1, path)
    doc = without(full(), *FIVE, 'CSO29')
    doc['exceededTransferLimit'] = True
    _, meta = AK.run(doc, T1_1H, path)
    _, state = saved_sites(path)
    assert meta['poll']['held_for_check'] == FIVE_KEYS and 'cso29' not in state['held_for_check']
    assert 'cso29' not in state['missing_since'] and state['held_for_check'] == {k: T1 for k in FIVE_KEYS}


# 3. A state file in today's shape keeps its marks

LIVE_ABSENT = '2026-12-08T19:05:00Z'      # about when the live clock of CSO32 to CSO35 started


def live_shape(path, held=None, left=None):
    """A state file as the reader on data main keeps it: the 28 saved sites, the absence clocks, the holds, a stored
    document and no key this change adds."""
    sites = AK.rows_of(full())
    for s in sites:
        if left and AK.site_key(s) in left:
            s['_left_map_at'] = left[AK.site_key(s)]
    missing = {k: LIVE_ABSENT for k in ('cso32', 'cso33', 'cso34', 'cso35')}
    missing.update({k: v for k, v in (held or {}).items()})
    missing.update({k: v for k, v in (left or {}).items()})
    state = {'events': {}, 'open': {}, 'last_sites': sites, 'missing_since': missing, 'held_for_check': held or {},
             'last_poll': {'at': '2026-12-09T09:05:00Z', 'sites': 24, 'incomplete': True,
                           'retained_missing_sites': sorted(missing), 'left_map': [], 'held_for_check': sorted(held or {}),
                           'overflowing': 0, 'opened': 0, 'continued': 0, 'ended': 0}}
    path.write_text(json.dumps(state))
    H.store_reports(path, {RACK32: A.parse_log(LOG32, RACK32, T0)}, T0)
    return json.loads(path.read_text())


def test_the_live_state_keeps_its_clocks_and_the_four_leave_when_the_day_is_up(tmp_path, confirm):
    path = tmp_path / 'akron.json'
    before = live_shape(path)
    _, meta = AK.run(without(full(), *CUYAHOGA), '2026-12-09T18:05:00Z', path)
    sites, state = saved_sites(path)
    assert state['missing_since'] == before['missing_since'] and state['held_for_check'] == {}
    assert meta['poll']['incomplete'] is True and meta['poll']['left_map'] == [] and meta['poll']['leaving_limit'] == 4
    assert not any('_left_map_at' in s for s in sites.values())
    _, meta = AK.run(without(full(), *CUYAHOGA), '2026-12-09T19:05:00Z', path)
    sites, state = saved_sites(path)
    assert meta['poll']['left_map'] == ['cso32', 'cso33', 'cso34', 'cso35'] and meta['poll']['incomplete'] is False
    assert all(sites[k]['_left_map_at'] == LIVE_ABSENT for k in ('cso32', 'cso33', 'cso34', 'cso35'))
    assert state['missing_since'] == before['missing_since'] and state['annual_reports'] == before['annual_reports']


def test_holds_and_departures_in_the_stored_state_are_kept(tmp_path, confirm):
    """Five sites held since T1 and one that left on 2026-12-01, beside the live four: every stored mark keeps its
    instant. (Nine absent at once is over the limit, so the four are held as well, from this poll on, as before.)"""
    path = tmp_path / 'akron.json'
    held = {'cso27': T1, 'cso28': T1, 'cso29': T1, 'cso37': T1, 'cso3': T1}
    before = live_shape(path, held=held, left={'cso6': '2026-12-01T10:00:00Z'})
    doc = without(full(), *CUYAHOGA, 'CSO27', 'CSO28', 'CSO29', 'CSO37', 'CSO3', 'CSO6')
    first = '2026-12-09T18:05:00Z'
    for now in (first, '2026-12-10T18:05:00Z'):
        _, meta = AK.run(doc, now, path)
        sites, state = saved_sites(path)
        assert state['held_for_check'] == {**held, **{k: first for k in ('cso32', 'cso33', 'cso34', 'cso35')}}
        assert state['missing_since'] == before['missing_since']
        assert sites['cso6']['_left_map_at'] == '2026-12-01T10:00:00Z' and meta['poll']['left_map'] == ['cso6']
        assert not any('_left_map_at' in sites[k] for k in [*held, 'cso32', 'cso33', 'cso34', 'cso35'])
        assert len(state['last_sites']) == 28 and state['annual_reports'] == before['annual_reports']


def test_main_keeps_the_live_marks_through_the_document_step(tmp_path, monkeypatch, confirm):
    before = live_shape(tmp_path / 'akron.json')
    gone = {url: Answer(url, 404, b'') for url in RACKS}
    code, feed, _ = main_poll(monkeypatch, tmp_path, without(full(), *CUYAHOGA), '2026-12-09T18:05:00Z', gone)
    assert code == 1 and feed['meta']['poll']['retained_missing_sites'] == ['cso32', 'cso33', 'cso34', 'cso35']
    assert sorted(feed['meta']['history']['errors']) == RACKS          # still listed by sites only missing: errors
    state = json.loads((tmp_path / 'akron.json').read_text())
    assert state['missing_since'] == before['missing_since'] and state['held_for_check'] == {}
    assert 'gone_documents' not in state
    code, feed, calls = main_poll(monkeypatch, tmp_path, without(full(), *CUYAHOGA), '2026-12-09T19:05:00Z', gone)
    state = json.loads((tmp_path / 'akron.json').read_text())
    assert code == 0 and feed['meta']['poll']['left_map'] == ['cso32', 'cso33', 'cso34', 'cso35']
    assert state['missing_since'] == before['missing_since']
    assert all(s['_left_map_at'] == LIVE_ABSENT for s in state['last_sites'] if AK.site_key(s) in
               ('cso32', 'cso33', 'cso34', 'cso35'))
    assert sorted(state['gone_documents']) == RACKS
    assert [r['started_at'] for r in H.held(tmp_path / 'akron.json') if r['source_url'] == RACK32] == \
        ['2026-07-13T11:14:00-04:00']
