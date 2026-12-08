"""Akron's map, two follow-ups to the sites that left it (2026-12-08).

1. More than LEAVING_AT_ONCE_MAX saved sites absent at once is held as a broken or partial publish: none of them is
   recorded as having left, however long, and the poll stays incomplete (the feed fails) until each is back on the map
   or a person confirms its absence in the committed list (data/reference/oh-akron-left-map-confirmed.json). The four
   Cuyahoga River sites that left on 2026-12-07 (CSO32 to CSO35) still leave after a day with no check.
2. A document only sites that left the map list may disappear with them: its stored records stay and the feed does
   not fail. A missing document that a site still on the map lists is still an error, and so is any other failure.

Saved layer answers (the 28-site map of 2026-11-28) and fixed clock times throughout."""
import copy
import json
from pathlib import Path

import pytest
import requests

from ingest import oh_akron_cso as AK
from ingest import oh_akron_history as A
from ingest import oh_cso_history as H

F = Path(__file__).parent / 'fixtures' / 'oh_akron_toledo'
T0 = '2026-12-07T18:00:00Z'   # the full map
T1 = '2026-12-07T19:00:00Z'   # the first poll without the sites
T1_1H = '2026-12-07T20:00:00Z'
T1_25H = '2026-12-08T20:00:00Z'
T1_26H = '2026-12-08T21:00:00Z'
T1_3D = '2026-12-10T19:00:00Z'
CUYAHOGA = ('CSO32', 'CSO33', 'CSO34', 'CSO35')
FIVE = CUYAHOGA + ('CSO37',)
FIVE_KEYS = ['cso32', 'cso33', 'cso34', 'cso35', 'cso37']
PDFS = 'https://www.akronwaterwaysrenewed.com/sites/default/files/overflow/pdfs/'
SCADA = PDFS + 'RacksDailyTotalsSCADASites.pdf'


def full():
    return json.loads((F / 'akron-sites.json').read_text())


def without(doc, *names):
    doc = copy.deepcopy(doc)
    doc['features'] = [f for f in doc['features'] if f['attributes']['name'] not in names]
    return doc


def only(doc, *names):
    doc = copy.deepcopy(doc)
    doc['features'] = [f for f in doc['features'] if f['attributes']['name'] in names]
    return doc


def saved_sites(path):
    state = json.loads(path.read_text())
    return {AK.site_key(r): r for r in state['last_sites']}, state


@pytest.fixture
def confirm(tmp_path, monkeypatch):
    """Point the reader at a confirmation list of the test's own: confirm({key: absent_since, ...})."""
    path = tmp_path / 'confirmed.json'
    monkeypatch.setattr(AK, 'CONFIRMED_PATH', path, raising=False)

    def write(entries, raw=None):
        doc = raw if raw is not None else {'confirmed': [
            {'site': k, 'absent_since': v, 'checked': '2026-12-08', 'basis': 'The map and the city page read.'}
            for k, v in entries.items()]}
        path.write_text(doc if isinstance(doc, str) else json.dumps(doc))
    write({})
    return write


# 1. A large drop is held for a check

def test_the_four_cuyahoga_sites_leave_after_a_day_with_no_check(tmp_path, confirm):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    _, meta = AK.run(without(full(), *CUYAHOGA), T1, path)
    assert meta['poll']['held_for_check'] == [] and meta['poll']['incomplete'] is True
    _, meta = AK.run(without(full(), *CUYAHOGA), T1_25H, path)
    poll = meta['poll']
    assert poll['left_map'] == ['cso32', 'cso33', 'cso34', 'cso35'] and poll['held_for_check'] == []
    assert poll['incomplete'] is False and poll['retained_missing_sites'] == []
    assert json.loads(path.read_text())['held_for_check'] == {}


def test_five_sites_gone_at_once_are_held_past_a_day(tmp_path, confirm, capsys):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    _, meta = AK.run(without(full(), *FIVE), T1, path)
    assert meta['poll']['held_for_check'] == FIVE_KEYS
    for now in (T1_25H, T1_3D):
        capsys.readouterr()
        _, meta = AK.run(without(full(), *FIVE), now, path)
        poll = meta['poll']
        assert poll['incomplete'] is True and poll['left_map'] == []
        assert poll['retained_missing_sites'] == FIVE_KEYS and poll['held_for_check'] == FIVE_KEYS
        sites, state = saved_sites(path)
        assert not any('_left_map_at' in sites[k] for k in FIVE_KEYS)
        # The absence clocks keep the first absent poll, so a later confirmation stamps that time, not a new one.
        assert state['missing_since'] == {k: T1 for k in FIVE_KEYS}
        assert state['held_for_check'] == {k: T1 for k in FIVE_KEYS}
        assert len(state['last_sites']) == 28
        (line,) = [l for l in capsys.readouterr().out.splitlines() if 'held for a check' in l]
        assert line.startswith(AK.SOURCE_ID + ': 5 saved site(s) absent from the map; 5 held for a check (more than 4')
        assert 'in data/reference/oh-akron-left-map-confirmed.json: ' in line
        for key, name in zip(FIVE_KEYS, FIVE):
            assert f'{key} ({name}, absent since {T1})' in line


def test_most_of_the_map_gone_for_a_day_is_held(tmp_path, confirm):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(only(full(), 'CSO3', 'CSO4', 'CSO6'), T1, path)
    _, meta = AK.run(only(full(), 'CSO3', 'CSO4', 'CSO6'), T1_25H, path)
    poll = meta['poll']
    assert poll['sites'] == 3 and poll['incomplete'] is True and poll['left_map'] == []
    assert len(poll['held_for_check']) == 25 == len(poll['retained_missing_sites'])


def test_sites_gone_in_two_steps_count_together(tmp_path, confirm):
    """Three sites gone, then two more an hour later: five absent at once, so all five are held, the first three too."""
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), 'CSO32', 'CSO33', 'CSO34'), T1, path)
    _, meta = AK.run(without(full(), *FIVE), T1_1H, path)
    assert meta['poll']['held_for_check'] == FIVE_KEYS
    _, meta = AK.run(without(full(), *FIVE), T1_25H, path)
    assert meta['poll']['left_map'] == [] and meta['poll']['held_for_check'] == FIVE_KEYS


def test_sites_that_already_left_do_not_count_toward_a_later_absence(tmp_path, confirm):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), *CUYAHOGA), T1, path)
    AK.run(without(full(), *CUYAHOGA), T1_25H, path)
    _, meta = AK.run(without(full(), *FIVE), T1_26H, path)
    assert meta['poll']['held_for_check'] == [] and meta['poll']['retained_missing_sites'] == ['cso37']
    _, meta = AK.run(without(full(), *FIVE), '2026-12-09T21:00:00Z', path)
    assert meta['poll']['left_map'] == FIVE_KEYS and meta['poll']['incomplete'] is False


def test_a_confirmed_removal_lets_the_sites_leave(tmp_path, confirm):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), *FIVE), T1, path)
    AK.run(without(full(), *FIVE), T1_25H, path)
    confirm({k: T1 for k in FIVE_KEYS})
    _, meta = AK.run(without(full(), *FIVE), T1_26H, path)
    poll = meta['poll']
    assert poll['left_map'] == FIVE_KEYS and poll['held_for_check'] == [] and poll['incomplete'] is False
    sites, state = saved_sites(path)
    assert all(sites[k]['_left_map_at'] == T1 for k in FIVE_KEYS) and state['held_for_check'] == {}


def test_a_confirmed_site_still_waits_out_the_day(tmp_path, confirm):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    confirm({k: T1 for k in FIVE_KEYS})
    _, meta = AK.run(without(full(), *FIVE), T1, path)
    _, meta = AK.run(without(full(), *FIVE), T1_1H, path)
    poll = meta['poll']
    assert poll['held_for_check'] == [] and poll['left_map'] == [] and poll['incomplete'] is True
    _, meta = AK.run(without(full(), *FIVE), T1_25H, path)
    assert meta['poll']['left_map'] == FIVE_KEYS and meta['poll']['incomplete'] is False


def test_a_partly_confirmed_drop_keeps_the_rest_held(tmp_path, confirm):
    """Confirming two of five lets those two leave; the other three stay held although three is under the limit."""
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), *FIVE), T1, path)
    confirm({'cso32': T1, 'cso33': T1})
    _, meta = AK.run(without(full(), *FIVE), T1_25H, path)
    assert meta['poll']['left_map'] == ['cso32', 'cso33']
    assert meta['poll']['held_for_check'] == ['cso34', 'cso35', 'cso37'] and meta['poll']['incomplete'] is True
    _, meta = AK.run(without(full(), *FIVE), T1_3D, path)
    assert meta['poll']['held_for_check'] == ['cso34', 'cso35', 'cso37'] and meta['poll']['incomplete'] is True


@pytest.mark.parametrize('absent_since', [T0, T1_1H])
def test_a_confirmation_of_another_absence_does_not_apply(tmp_path, confirm, absent_since):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), *FIVE), T1, path)
    confirm({k: absent_since for k in FIVE_KEYS})
    _, meta = AK.run(without(full(), *FIVE), T1_25H, path)
    assert meta['poll']['held_for_check'] == FIVE_KEYS and meta['poll']['left_map'] == []
    assert 'confirmations_unreadable' not in meta['poll']


def test_a_confirmation_with_the_same_instant_in_another_form_applies(tmp_path, confirm):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), *FIVE), T1, path)
    confirm({k: '2026-12-07T14:00:00-05:00' for k in FIVE_KEYS})
    _, meta = AK.run(without(full(), *FIVE), T1_25H, path)
    assert meta['poll']['left_map'] == FIVE_KEYS and meta['poll']['incomplete'] is False


def test_a_held_site_back_on_the_map_is_released_and_the_rest_stay_held(tmp_path, confirm):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), *FIVE), T1, path)
    _, meta = AK.run(without(full(), *CUYAHOGA), T1_25H, path)
    poll = meta['poll']
    assert poll['held_for_check'] == ['cso32', 'cso33', 'cso34', 'cso35'] and poll['left_map'] == []
    sites, state = saved_sites(path)
    assert 'cso37' not in state['held_for_check'] and 'cso37' not in state['missing_since']
    _, meta = AK.run(full(), T1_26H, path)
    assert meta['poll']['incomplete'] is False and meta['poll']['held_for_check'] == []
    assert json.loads(path.read_text())['held_for_check'] == {}


@pytest.mark.parametrize('order', ['older first', 'newer first'])
def test_every_confirmed_absence_of_a_site_counts_in_any_order(tmp_path, confirm, order):
    """Review P2 (2026-12-08): a site confirmed for an earlier absence and again for the current one is released by
    the current confirmation whichever entry the list gives first."""
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), *FIVE), T1, path)
    pairs = [(k, since) for k in FIVE_KEYS for since in ('2026-11-30T09:00:00Z', T1)]
    if order == 'newer first':
        pairs = [(k, since) for k in FIVE_KEYS for since in (T1, '2026-11-30T09:00:00Z')]
    confirm({}, raw={'confirmed': [{'site': k, 'absent_since': since, 'checked': '2026-12-08',
                                    'basis': 'The map and the city page read.'} for k, since in pairs]})
    assert AK.confirmed_departures()['cso32'] == {AK.instant(T1), AK.instant('2026-11-30T09:00:00Z')}
    _, meta = AK.run(without(full(), *FIVE), T1_25H, path)
    poll = meta['poll']
    assert poll['left_map'] == FIVE_KEYS and poll['held_for_check'] == [] and poll['incomplete'] is False


@pytest.mark.parametrize('answer', ['truncated', 'empty'])
def test_a_degraded_first_absence_starts_no_hold_and_no_clock(tmp_path, confirm, answer):
    """Review P2 (2026-12-08): from a full saved map, a truncated or empty answer that omits more than four sites is no
    evidence they are absent, so it creates neither a hold nor an absence clock for them, however long it lasts."""
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    doc = without(full(), *FIVE)
    if answer == 'empty':
        doc['features'] = []
    else:
        doc['exceededTransferLimit'] = True
    for now in (T1, T1_25H):
        _, meta = AK.run(doc, now, path)
        poll = meta['poll']
        assert poll['incomplete'] is True and poll['held_for_check'] == [] and poll['left_map'] == []
        assert set(FIVE_KEYS) <= set(poll['retained_missing_sites'])
        sites, state = saved_sites(path)
        assert state['held_for_check'] == {} and state['missing_since'] == {}
        assert not any('_left_map_at' in site for site in sites.values())


def test_a_truncated_answer_changes_no_hold(tmp_path, confirm):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), *FIVE), T1, path)
    doc = without(full(), *FIVE)
    doc['exceededTransferLimit'] = True
    _, meta = AK.run(doc, T1_25H, path)
    assert meta['poll']['held_for_check'] == FIVE_KEYS and meta['poll']['left_map'] == []


@pytest.mark.parametrize('raw', [
    '{not json',
    {'confirmed': 'cso32'},
    {'confirmed': [{'site': 'cso32', 'absent_since': T1}]},                       # no date checked, no basis
    {'confirmed': [{'site': '', 'absent_since': T1, 'checked': '2026-12-08', 'basis': 'x'}]},
    {'confirmed': [{'site': 'cso32', 'absent_since': '2026-12-07T19:00:00', 'checked': '2026-12-08', 'basis': 'x'}]},
])
def test_an_unreadable_confirmation_list_confirms_nothing(tmp_path, confirm, raw):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), *FIVE), T1, path)
    confirm({}, raw=raw)
    with pytest.raises(ValueError):
        AK.confirmed_departures()
    _, meta = AK.run(without(full(), *FIVE), T1_25H, path)
    assert meta['poll']['held_for_check'] == FIVE_KEYS and meta['poll']['confirmations_unreadable']


def test_the_committed_confirmation_list_reads():
    confirmed = AK.confirmed_departures(AK.CONFIRMED_PATH)
    assert isinstance(confirmed, dict)
    assert AK.CONFIRMED_PATH.name in (Path(AK.ROOT) / 'data' / 'reference' / 'README.md').read_text()


# main(): the feed fails visibly while a drop is held, and clears once confirmed

class Answer:
    def __init__(self, url, status=200, content=b'%PDF-1.4 stand-in', text=''):
        self.url, self.status_code, self.content, self.text = url, status, content, text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f'{self.status_code} Client Error: Not Found for url: {self.url}', response=self)


ANNUAL = 'https://www.akronwaterwaysrenewed.com/sites/default/files/docs/CSO%20Annual%20Report%202025.pdf'


def main_poll(monkeypatch, tmp_path, doc, now, answers=None):
    """main() on a saved layer answer at a fixed clock. The city page and every document answer through a stand-in
    session (answers: {url: Answer or exception} overrides); the document parsers read nothing."""
    answers = answers or {}
    monkeypatch.setattr(AK, 'STATE_PATH', tmp_path / 'akron.json')
    monkeypatch.setattr(AK, 'fetch', lambda sess: copy.deepcopy(doc))
    monkeypatch.setattr(AK, 'now_iso', lambda: now)
    monkeypatch.setattr(AK, 'save_raw', lambda *a, **kw: None)
    monkeypatch.setattr(A, 'save_raw', lambda *a, **kw: None)
    monkeypatch.setattr(A.time, 'sleep', lambda s: None)
    monkeypatch.setattr(H, 'pdf_text', lambda b: '')
    for name in ('parse_log', 'parse_daily_totals', 'parse_annual'):
        monkeypatch.setattr(A, name, lambda *a, **kw: [])
    calls = []

    class Session:
        def __init__(self):
            self.headers = {}

        def get(self, url, *a, **kw):
            calls.append(url)
            if url == AK.PAGE_URL:
                return Answer(url, text=f'<a href="{ANNUAL}">Annual report</a>')
            got = answers.get(url, Answer(url))
            if isinstance(got, Exception):
                raise got
            return got

    monkeypatch.setattr(AK.requests, 'Session', Session)
    writes = []
    monkeypatch.setattr(AK, 'write_events', lambda sid, rows, **kw: writes.append(kw) or 'feed.json')
    return AK.main([]), writes[-1], calls


def test_main_fails_while_five_sites_are_held_and_clears_once_confirmed(tmp_path, monkeypatch, confirm):
    code, feed, _ = main_poll(monkeypatch, tmp_path, full(), T0)
    assert code == 0 and feed['ok'] is True
    main_poll(monkeypatch, tmp_path, without(full(), *FIVE), T1)
    code, feed, _ = main_poll(monkeypatch, tmp_path, without(full(), *FIVE), T1_25H)
    assert code == 1 and feed['ok'] is False
    assert '5 saved sites the map leaves out are held for a check (more than 4 went at once)' in feed['error']
    assert 'incomplete' in feed['error'] and feed['meta']['poll']['held_for_check'] == FIVE_KEYS
    confirm({k: T1 for k in FIVE_KEYS})
    code, feed, _ = main_poll(monkeypatch, tmp_path, without(full(), *FIVE), T1_26H)
    assert code == 0 and feed['ok'] is True and feed['error'] is None
    assert feed['meta']['poll']['left_map'] == FIVE_KEYS


def test_main_passes_once_the_four_cuyahoga_sites_have_left(tmp_path, monkeypatch, confirm):
    main_poll(monkeypatch, tmp_path, full(), T0)
    code, _, _ = main_poll(monkeypatch, tmp_path, without(full(), *CUYAHOGA), T1)
    assert code == 1
    code, feed, _ = main_poll(monkeypatch, tmp_path, without(full(), *CUYAHOGA), T1_25H)
    assert code == 0 and feed['ok'] is True and feed['meta']['poll']['left_map'] == ['cso32', 'cso33', 'cso34', 'cso35']


def test_main_fails_on_an_unreadable_confirmation_list(tmp_path, monkeypatch, confirm):
    confirm({}, raw={'confirmed': [{'site': 'cso32'}]})
    code, feed, _ = main_poll(monkeypatch, tmp_path, full(), T0)
    assert code == 1 and 'list of confirmed removals is unreadable' in feed['error']


# 2. Documents of sites that left the map

def left_state(tmp_path):
    """The saved sites once CSO32 to CSO35 have left the map (CSO6 still on it shares their daily totals)."""
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), *CUYAHOGA), T1, path)
    AK.run(without(full(), *CUYAHOGA), T1_25H, path)
    return path, json.loads(path.read_text())['last_sites']


def test_discover_marks_the_documents_only_sites_that_left_list(tmp_path):
    _, sites = left_state(tmp_path)
    docs = {url: (kind, options) for url, kind, options in A.discover(f'<a href="{ANNUAL}">x</a>', AK.PAGE_URL, sites)}
    marked = sorted(url for url, (_, options) in docs.items() if options.get('left_map'))
    assert marked == [PDFS + f'Rack{n}.pdf' for n in (32, 33, 34, 35)]
    assert docs[SCADA] == ('daily_total', {}) and docs[PDFS + 'Rack06.pdf'] == ('log', {})
    assert docs[ANNUAL] == ('annual', {})


def test_discover_marks_nothing_while_sites_are_only_missing(tmp_path):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), *CUYAHOGA), T1, path)
    sites = json.loads(path.read_text())['last_sites']
    assert not any(options for _, _, options in A.discover('', AK.PAGE_URL, sites))


RACK32 = PDFS + 'Rack32.pdf'
LOG32 = ('Rack 32 Overflow Report\nOutfall Number: 3PF00000032  Receiving Water: Cuyahoga River\n'
         '7/13/2026 11:30 0 Overflow Stop\n7/13/2026 11:14 1 Overflow Start\n')


class Site:
    def __init__(self, answer):
        self.answer = answer

    def get(self, url, *a, **kw):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer(url)


GONE = {'404': lambda url: Answer(url, 404, b'<html>Page not found</html>'),
        '410': lambda url: Answer(url, 410, b''),
        'page in its place': lambda url: Answer(url, 200, b'<!DOCTYPE html><html><title>Page not found</title>')}


def stored_rack32(tmp_path):
    path = tmp_path / 'akron.json'
    H.store_reports(path, {RACK32: A.parse_log(LOG32, RACK32, T0)}, T0)
    return path, H.held(path)


@pytest.mark.parametrize('answer', list(GONE))
def test_a_gone_document_of_a_site_that_left_keeps_its_records_and_is_no_error(tmp_path, monkeypatch, answer):
    monkeypatch.setattr(A, 'save_raw', lambda *a, **kw: None)
    path, before = stored_rack32(tmp_path)
    rows, meta = A.refresh_documents([(RACK32, 'log', {'left_map': True, 'pause': False})], path, T1_25H,
                                     Site(GONE[answer]))
    assert meta['errors'] == {} and list(meta['gone']) == [RACK32]
    assert meta['gone'][RACK32] == {'404': 'HTTPError: HTTP 404 at www.akronwaterwaysrenewed.com',
                                    '410': 'HTTPError: HTTP 410 at www.akronwaterwaysrenewed.com',
                                    'page in its place': 'an answer that is not a PDF in its place at '
                                                         'www.akronwaterwaysrenewed.com'}[answer]
    assert rows == before and len(rows) == 1
    assert rows[0]['started_at'] == '2026-07-13T11:14:00-04:00' and rows[0]['ended_at'] == '2026-07-13T11:30:00-04:00'
    assert json.loads(path.read_text())['annual_reports'][RACK32]['fetched_at'] == T0


@pytest.mark.parametrize('answer', list(GONE))
def test_a_gone_document_of_a_site_on_the_map_is_an_error(tmp_path, monkeypatch, answer):
    monkeypatch.setattr(A, 'save_raw', lambda *a, **kw: None)
    path, before = stored_rack32(tmp_path)
    rows, meta = A.refresh_documents([(RACK32, 'log', {'pause': False})], path, T1_25H, Site(GONE[answer]))
    assert list(meta['errors']) == [RACK32] and meta['gone'] == {} and rows == before


@pytest.mark.parametrize('failure', [
    requests.ConnectionError('offline'),
    requests.ReadTimeout('timed out'),
    lambda url: Answer(url, 503, b''),
    lambda url: Answer(url, 200, b'%PDF-1.4 a changed layout'),
])
def test_other_failures_of_a_site_that_left_are_still_errors(tmp_path, monkeypatch, failure):
    monkeypatch.setattr(A, 'save_raw', lambda *a, **kw: None)
    path, before = stored_rack32(tmp_path)
    def unreadable(b, u, n):
        raise ValueError('Akron log has no status table')
    parsers = {'log': unreadable}
    rows, meta = A.refresh_documents([(RACK32, 'log', {'left_map': True, 'pause': False})], path, T1_25H,
                                     Site(failure), parsers=parsers)
    assert list(meta['errors']) == [RACK32] and meta['gone'] == {} and rows == before


def test_main_passes_when_the_documents_of_sites_that_left_are_gone(tmp_path, monkeypatch, confirm, capsys):
    racks = [PDFS + f'Rack{n}.pdf' for n in (32, 33, 34, 35)]
    gone = {url: Answer(url, 404, b'') for url in racks}
    log32 = A.parse_log(LOG32, RACK32, T0)
    first_absent, day_later = '2026-12-08T19:00:00Z', '2026-12-09T20:00:00Z'   # each past the documents' 24 hours
    main_poll(monkeypatch, tmp_path, full(), T0)
    H.store_reports(tmp_path / 'akron.json', {RACK32: log32}, T0)
    # Gone while the sites are only missing (not yet left): errors, and the poll is incomplete.
    code, feed, _ = main_poll(monkeypatch, tmp_path, without(full(), *CUYAHOGA), first_absent, gone)
    assert code == 1 and sorted(feed['meta']['history']['errors']) == racks
    assert feed['meta']['history']['gone'] == {}
    capsys.readouterr()
    code, feed, calls = main_poll(monkeypatch, tmp_path, without(full(), *CUYAHOGA), day_later, gone)
    assert feed['meta']['poll']['left_map'] == ['cso32', 'cso33', 'cso34', 'cso35']
    assert all(url in calls for url in racks)
    assert code == 0 and feed['ok'] is True and feed['error'] is None
    assert sorted(feed['meta']['history']['gone']) == racks and feed['meta']['history']['errors'] == {}
    out = capsys.readouterr().out
    assert all(f'no longer answers (HTTPError: HTTP 404 at www.akronwaterwaysrenewed.com); its stored records kept: '
               f'{url}' in out for url in racks)
    held = H.held(tmp_path / 'akron.json')
    assert [r['started_at'] for r in held if r['source_url'] == RACK32] == ['2026-07-13T11:14:00-04:00']


@pytest.mark.parametrize('url', [SCADA, PDFS + 'Rack06.pdf'])
def test_main_fails_when_a_document_a_site_on_the_map_lists_is_gone(tmp_path, monkeypatch, confirm, url):
    main_poll(monkeypatch, tmp_path, full(), T0)
    main_poll(monkeypatch, tmp_path, without(full(), *CUYAHOGA), T1)
    code, feed, _ = main_poll(monkeypatch, tmp_path, without(full(), *CUYAHOGA), T1_25H, {url: Answer(url, 404, b'')})
    assert code == 1 and feed['ok'] is False
    assert url in feed['meta']['history']['errors'] and feed['meta']['history']['gone'] == {}
    assert feed['meta']['poll']['incomplete'] is False
