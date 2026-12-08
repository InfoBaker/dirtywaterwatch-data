"""Akron's map: a saved site the layer leaves out for a day has left the map (2026-12-08).

Every refresh from 2026-12-07 18:35Z failed because sites Akron took off its map stayed in the saved sites forever and
made each poll incomplete. A site absent for less than LEFT_AFTER_HOURS still marks the poll incomplete; one absent for
LEFT_AFTER_HOURS or more is recorded as having left the map, keeps its saved details and records, and no longer fails
the poll. Saved layer answers (the 28-site map of 2026-11-28) and fixed clock times throughout."""
import copy
import json
from pathlib import Path

import pytest

from ingest import oh_akron_cso as AK
from ingest import oh_akron_history as A
from ingest import oh_cso_history as H

F = Path(__file__).parent / 'fixtures' / 'oh_akron_toledo'
T0 = '2026-12-07T18:00:00Z'   # the full map
T1 = '2026-12-07T19:00:00Z'   # the first poll without CSO32
T1_1H = '2026-12-07T20:00:00Z'
T1_23H = '2026-12-08T18:00:00Z'
T1_24H = '2026-12-08T19:00:00Z'
T1_25H = '2026-12-08T20:00:00Z'
T1_26H = '2026-12-08T21:00:00Z'


def full():
    return json.loads((F / 'akron-sites.json').read_text())


def without(doc, *names):
    doc = copy.deepcopy(doc)
    doc['features'] = [f for f in doc['features'] if f['attributes']['name'] not in names]
    return doc


def site_attrs(doc, name):
    return next(f['attributes'] for f in doc['features'] if f['attributes']['name'] == name)


def saved_site(path, key):
    state = json.loads(path.read_text())
    return next(r for r in state['last_sites'] if AK.site_key(r) == key), state


def test_site_absent_one_hour_keeps_the_poll_incomplete(tmp_path):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    _, meta = AK.run(without(full(), 'CSO32'), T1, path)
    assert meta['poll']['incomplete'] is True and meta['poll']['retained_missing_sites'] == ['cso32']
    _, meta = AK.run(without(full(), 'CSO32'), T1_1H, path)
    poll = meta['poll']
    assert poll['incomplete'] is True and poll['sites'] == 27
    assert poll['retained_missing_sites'] == ['cso32'] and poll['left_map'] == []
    site, state = saved_site(path, 'cso32')
    assert state['missing_since'] == {'cso32': T1}
    assert '_left_map_at' not in site and site['_lat'] is not None


@pytest.mark.parametrize('now,left', [(T1_23H, False), (T1_24H, True), (T1_25H, True)])
def test_site_absent_a_day_or_more_has_left_the_map(tmp_path, now, left):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), 'CSO32'), T1, path)
    _, meta = AK.run(without(full(), 'CSO32'), now, path)
    poll = meta['poll']
    assert poll['incomplete'] is (not left)
    assert poll['left_map'] == (['cso32'] if left else [])
    assert poll['retained_missing_sites'] == ([] if left else ['cso32'])
    site, state = saved_site(path, 'cso32')
    # The stamp is the first poll that found the site absent, not the poll that crossed the day.
    assert site.get('_left_map_at') == (T1 if left else None)
    assert state['missing_since'] == {'cso32': T1}
    # Its saved details stay: name, receiving water, documents and coordinates as the map last gave them.
    assert site['name'] == 'CSO32' and site['URL1'].endswith('Rack32.pdf')
    assert (site['_lat'], site['_lon']) == (41.117778000000044, -81.52222199999994)
    assert len(state['last_sites']) == 28


def test_four_sites_that_left_are_named_once_in_the_log(tmp_path, capsys):
    path = tmp_path / 'akron.json'
    gone = ('CSO32', 'CSO33', 'CSO34', 'CSO35')
    AK.run(full(), T0, path)
    AK.run(without(full(), *gone), T1, path)
    assert 'left the map' not in capsys.readouterr().out
    _, meta = AK.run(without(full(), *gone), T1_25H, path)
    assert meta['poll']['left_map'] == ['cso32', 'cso33', 'cso34', 'cso35'] and meta['poll']['incomplete'] is False
    lines = [l for l in capsys.readouterr().out.splitlines() if 'left the map' in l]
    assert len(lines) == 1
    assert lines[0].startswith(AK.SOURCE_ID + ': 4 site(s) left the map')
    for key, name in zip(('cso32', 'cso33', 'cso34', 'cso35'), gone):
        assert f'{key} ({name}, absent since {T1})' in lines[0]


def test_returning_site_clears_its_marks_and_its_clock_starts_again(tmp_path):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), 'CSO32'), T1, path)
    AK.run(without(full(), 'CSO32'), T1_25H, path)
    back = full()
    site_attrs(back, 'CSO32').update(status='1', updatetime='2026-12-08 15:50:00')
    recs, meta = AK.run(back, T1_26H, path)
    poll = meta['poll']
    assert poll['incomplete'] is False and poll['left_map'] == [] and poll['retained_missing_sites'] == []
    site, state = saved_site(path, 'cso32')
    assert '_left_map_at' not in site and state['missing_since'] == {}
    # Polled normally again: its overflow opens a record.
    assert poll['opened'] == 1 and any(r['outfall_name'] == 'CSO32' and r['status'] == 'ongoing' for r in recs)
    # Gone again later: a new absence, so a new clock, and one hour is not a day.
    later = '2026-12-09T03:00:00Z'
    AK.run(without(full(), 'CSO32'), later, path)
    _, meta = AK.run(without(full(), 'CSO32'), '2026-12-09T04:00:00Z', path)
    assert meta['poll']['incomplete'] is True and meta['poll']['retained_missing_sites'] == ['cso32']
    assert json.loads(path.read_text())['missing_since'] == {'cso32': later}


def test_records_of_a_site_that_left_stay_published(tmp_path):
    path = tmp_path / 'akron.json'
    log_url = 'https://www.akronwaterwaysrenewed.com/sites/default/files/overflow/pdfs/Rack32.pdf'
    log = A.parse_log('Rack 32 Overflow Report\nOutfall Number: 3PF00000032  Receiving Water: Cuyahoga River\n'
                      '7/13/2026 11:30 0 Overflow Stop\n7/13/2026 11:14 1 Overflow Start\n', log_url, T0)
    H.store_reports(path, {log_url: log}, T0)
    first = full()
    site_attrs(first, 'CSO32').update(status='1', updatetime='2026-12-07 12:40:00')
    AK.run(first, T0, path)
    quiet = full()
    site_attrs(quiet, 'CSO32').update(status='0', updatetime='2026-12-07 13:40:00')
    before, _ = AK.run(quiet, '2026-12-07T18:30:00Z', path)
    AK.run(without(full(), 'CSO32'), T1, path)
    after, meta = AK.run(without(full(), 'CSO32'), T1_25H, path)
    assert meta['poll']['left_map'] == ['cso32']
    ids = lambda rows: sorted(r['event_id'] for r in rows)
    assert len(before) == 2 and ids(after) == ids(before)
    mapped = next(r for r in after if r['time_precision'] == 'poll')
    assert mapped['status'] == 'ended' and mapped['ended_at'] is None
    assert mapped['raw']['observed_end']['at'] == '2026-12-07T13:40:00-05:00'
    for r in after:
        assert (r['lat'], r['lon']) == (41.117778000000044, -81.52222199999994)
    logged = next(r for r in after if r['time_precision'] == 'minute')
    assert logged['started_at'] == '2026-07-13T11:14:00-04:00' and logged['ended_at'] == '2026-07-13T11:30:00-04:00'
    # The outage read (no answer) keeps them too.
    held, _ = AK.run(None, '2026-12-08T21:00:00Z', path)
    assert ids(held) == ids(before)


def test_ongoing_overflow_at_a_site_that_left_gets_no_invented_end(tmp_path):
    path = tmp_path / 'akron.json'
    first = full()
    site_attrs(first, 'CSO32').update(status='1', updatetime='2026-12-07 12:40:00')
    AK.run(first, T0, path)
    AK.run(without(full(), 'CSO32'), T1, path)
    recs, meta = AK.run(without(full(), 'CSO32'), T1_25H, path)
    assert meta['poll']['left_map'] == ['cso32'] and meta['poll']['incomplete'] is False
    (r,) = recs
    assert r['status'] == 'ongoing' and r['ended_at'] is None
    assert r['started_at'] == '2026-12-07T12:40:00-05:00'
    assert r['raw']['left_layer_at'] == T1 and r['raw']['_last_seen_in_source'] == T0
    assert 'observed_end' not in r['raw'] and 'end_bounds' not in r['raw']
    state = json.loads(path.read_text())
    assert state['open'] == {'cso32': r['source_record_id']}


@pytest.mark.parametrize('answer', ['truncated', 'empty'])
def test_truncated_or_empty_answer_is_no_evidence_a_site_left(tmp_path, answer):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)

    def degraded():
        if answer == 'empty':
            doc = full()
            doc['features'] = []
            return doc
        doc = without(full(), 'CSO32')
        doc['exceededTransferLimit'] = True
        return doc

    AK.run(degraded(), T1, path)
    _, meta = AK.run(degraded(), T1_25H, path)
    poll = meta['poll']
    assert poll['incomplete'] is True and poll['left_map'] == []
    assert 'cso32' in poll['retained_missing_sites']
    site, state = saved_site(path, 'cso32')
    assert '_left_map_at' not in site and state['missing_since'] == {}


def overflowing_at_t0(path):
    first = full()
    site_attrs(first, 'CSO32').update(status='1', updatetime='2026-12-07 12:40:00')
    AK.run(first, T0, path)


@pytest.mark.parametrize('answer', ['truncated', 'empty'])
def test_degraded_answer_omitting_an_active_site_stamps_no_left_layer_at(tmp_path, answer):
    """Review P2 (2026-12-08): a truncated or empty answer is no evidence the overflowing site left the layer, so its
    ongoing record gets no left_layer_at from it; the next complete answer without the site stamps that poll's time."""
    path = tmp_path / 'akron.json'
    overflowing_at_t0(path)
    doc = without(full(), 'CSO32')
    if answer == 'empty':
        doc['features'] = []
    else:
        doc['exceededTransferLimit'] = True
    (r,), meta = AK.run(doc, T1, path)
    assert meta['poll']['incomplete'] is True
    assert r['status'] == 'ongoing' and r['ended_at'] is None and 'left_layer_at' not in r['raw']
    assert 'left_layer_at' not in json.loads(path.read_text())['events'][r['source_record_id']]
    (r,), meta = AK.run(without(full(), 'CSO32'), T1_1H, path)
    assert r['raw']['left_layer_at'] == T1_1H and r['status'] == 'ongoing' and r['ended_at'] is None
    assert json.loads(path.read_text())['missing_since'] == {'cso32': T1_1H}


def test_missing_geometry_answer_still_stamps_an_absent_active_site(tmp_path):
    """An answer whose rows lack geometry still lists every site it has, so a site it omits is absent: the poll is
    incomplete for the geometry, and the absence clock and left_layer_at start at that poll."""
    path = tmp_path / 'akron.json'
    overflowing_at_t0(path)
    doc = without(full(), 'CSO32')
    for feature in doc['features']:
        feature.pop('geometry')
    (r,), meta = AK.run(doc, T1, path)
    assert meta['poll']['incomplete'] is True and meta['poll']['retained_missing_sites'] == ['cso32']
    assert r['raw']['left_layer_at'] == T1 and r['status'] == 'ongoing' and r['ended_at'] is None
    assert json.loads(path.read_text())['missing_since'] == {'cso32': T1}


def test_degraded_geometry_still_fails_while_a_site_has_left(tmp_path):
    path = tmp_path / 'akron.json'
    AK.run(full(), T0, path)
    AK.run(without(full(), 'CSO32'), T1, path)
    doc = without(full(), 'CSO32')
    doc['features'][0].pop('geometry')
    _, meta = AK.run(doc, T1_25H, path)
    assert meta['poll']['left_map'] == ['cso32'] and meta['poll']['incomplete'] is True


def test_fresh_state_reads_the_present_map_cleanly(tmp_path):
    _, meta = AK.run(without(full(), 'CSO32', 'CSO33', 'CSO34', 'CSO35'), T0, tmp_path / 'akron.json')
    poll = meta['poll']
    assert poll['sites'] == 24 and poll['incomplete'] is False
    assert poll['retained_missing_sites'] == [] and poll['left_map'] == []


def main_poll(monkeypatch, tmp_path, doc, now):
    """main() on a saved layer answer at a fixed clock, with the city page and its documents answering."""
    monkeypatch.setattr(AK, 'STATE_PATH', tmp_path / 'akron.json')
    monkeypatch.setattr(AK, 'fetch', lambda sess: copy.deepcopy(doc))
    monkeypatch.setattr(AK, 'now_iso', lambda: now)
    monkeypatch.setattr(AK, 'save_raw', lambda *a, **kw: None)
    monkeypatch.setattr(A, 'refresh_documents', lambda docs, path, now, sess: (H.held(path), {'errors': {}}))

    class Page:
        text = '<a href="/sites/default/files/docs/CSO%20Annual%20Report%202025.pdf">Annual report</a>'

        def raise_for_status(self):
            pass

    class Session:
        def __init__(self):
            self.headers = {}

        def get(self, *a, **kw):
            return Page()

    monkeypatch.setattr(AK.requests, 'Session', Session)
    writes = []
    monkeypatch.setattr(AK, 'write_events', lambda sid, rows, **kw: writes.append(kw) or 'feed.json')
    return AK.main([]), writes[-1]


def test_main_fails_an_hour_into_an_absence_and_passes_once_the_site_has_left(tmp_path, monkeypatch):
    code, feed = main_poll(monkeypatch, tmp_path, full(), T0)
    assert code == 0 and feed['ok'] is True
    code, feed = main_poll(monkeypatch, tmp_path, without(full(), 'CSO32'), T1)
    assert code == 1 and feed['ok'] is False and 'incomplete' in feed['error']
    code, feed = main_poll(monkeypatch, tmp_path, without(full(), 'CSO32'), T1_1H)
    assert code == 1 and feed['ok'] is False and feed['meta']['poll']['retained_missing_sites'] == ['cso32']
    code, feed = main_poll(monkeypatch, tmp_path, without(full(), 'CSO32'), T1_25H)
    assert code == 0 and feed['ok'] is True and feed['error'] is None
    assert feed['meta']['poll']['left_map'] == ['cso32'] and feed['meta']['poll']['incomplete'] is False
