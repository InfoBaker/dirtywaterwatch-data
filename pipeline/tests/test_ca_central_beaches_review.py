"""Astra regressions using trimmed Nov. 28, 2026 county/state captures."""
import copy
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from build import beach_reason, status
from ingest import ca_beachwatch as BW
from ingest import ca_county_beach_common as C
from ingest import ca_county_beach_link as L
from ingest import ca_san_mateo_beaches as M
from ingest import ca_santa_barbara_beaches as B
from ingest import ca_ventura_beaches as V

FIX = Path(__file__).parent / 'fixtures' / 'ca_central_beaches'
AT = '2026-11-28T18:00:00+00:00'


def fixture(name):
    return json.loads((FIX / name).read_text())


def intervals(record, at=AT):
    return status.event_intervals(record, 'CA', datetime.fromisoformat(at), rules=status.load_rules())


def test_invalid_archive_removals_never_reconfirm_current_advisories():
    rows = fixture('review-records.json')['ventura_removal_errors']
    assert len(rows) == 4 and sum(r['posted'] == '07/23/2024' for r in rows) == 2
    previous = []
    original_windows = None
    for hour in range(3):
        at = (datetime.fromisoformat(AT) + timedelta(hours=hour)).isoformat()
        records = V.build(rows, {}, at, previous)
        assert len(records) == 4
        for r in records:
            assert r['raw']['parse_error'] and r['raw']['row'] in rows
            assert r['ended_at'] is None and r['reported_at'] is None
            assert not any(iv['color'] == 'red' and iv['start'] <= datetime.fromisoformat(at)
                           and (iv['end'] is None or iv['end'] > datetime.fromisoformat(at))
                           for iv in intervals(r, at))
        windows = {r['event_id']: [(iv['start'], iv['end'], iv['color']) for iv in intervals(r, at)] for r in records}
        if original_windows is not None:
            assert windows == original_windows
        original_windows, previous = windows, records


def saved_pair():
    d = fixture('review-records.json')
    county = V.build(d['ventura_pair'], {'23000': d['ventura_point']}, AT, [])
    state = BW.build_record(d['beachwatch_56302'], AT, '2026-03-06')
    return state, county


def test_precise_state_window_survives_linking_saved_56302_pair():
    state, county = saved_pair()
    before = [(iv['start'], iv['end']) for iv in intervals(state)]
    assert before == [(datetime.fromisoformat('2019-09-10T14:30:00-07:00'),
                       datetime.fromisoformat('2019-09-11T17:00:00-07:00'))]
    for _ in range(2):
        assert L.link([state], county)['duplicates'] == 1
        canonical = [r for r in [state, *county] if not r.get('duplicate_of')]
        assert len(canonical) == 1
        assert [(iv['start'], iv['end']) for iv in intervals(canonical[0])] == before
        assert county[0]['duplicate_of'] == state['event_id']
    # An unavailable state copy cannot leave the county permanently suppressed.
    L.link([], county)
    assert not county[0].get('duplicate_of')


def test_precision_link_is_saved_and_preserves_feed_health(tmp_path, monkeypatch):
    from export.detail import links_of
    state, county = saved_pair()
    # Migrate the link direction already written by the original reader.
    state['duplicate_of'] = county[0]['event_id']
    state['raw'].update(_county_linker=L.MARKER, copy_of={'event_id': county[0]['event_id']})
    headers = {}
    for sid, records in [(L.BEACHWATCH, [state]), (V.SOURCE_ID, county)]:
        headers[sid] = dict(source_id=sid, ok=False, error='unavailable', fetched_at=AT,
                            last_ok_at='2026-11-28T17:00:00+00:00', count=len(records))
        (tmp_path / f'{sid}.json').write_text(json.dumps(dict(headers[sid], records=records)))
    monkeypatch.setattr(L, 'EVENTS_DIR', tmp_path)
    for _ in range(2):
        assert L.main() == 0
        saved = {}
        for sid in headers:
            document = json.loads((tmp_path / f'{sid}.json').read_text())
            assert {key: document[key] for key in headers[sid]} == headers[sid]
            saved[sid] = document['records'][0]
        assert not saved[L.BEACHWATCH].get('duplicate_of')
        assert saved[V.SOURCE_ID]['duplicate_of'] == state['event_id']
        assert links_of(list(saved.values()))[state['event_id']]['linked_records'][0]['event_id'] == county[0]['event_id']


def test_precise_but_stale_open_state_action_cannot_hide_current_county_evidence():
    d = fixture('review-records.json')
    county = V.build([dict(d['ventura_pair'][0], removed='*')], {'23000': d['ventura_point']}, AT, [])
    state = BW.build_record(dict(d['beachwatch_56302'], DateOpened=None, TimeOpened=None), AT, '2026-03-06')
    assert state['time_precision'] == 'minute'
    L.link([state], county)
    assert not state.get('duplicate_of') and not county[0].get('duplicate_of')
    assert state['raw']['related_record']['event_id'] == county[0]['event_id']
    assert any(iv['color'] == 'red' and iv['end'] > datetime.fromisoformat(AT) for iv in intervals(county[0]))


@pytest.mark.parametrize('at,expected', [('2019-09-10T14:00:00-07:00', False),
                                       ('2019-09-10T15:00:00-07:00', True),
                                       ('2019-09-11T18:00:00-07:00', False)])
def test_published_markers_keep_saved_precise_window(tmp_path, monkeypatch, at, expected):
    from test_ca_county_beaches_review import status_build
    state, county = saved_pair()
    L.link([state], county)
    built, _ = status_build(tmp_path, monkeypatch, [state, *county], at)
    assert built['placements'][county[0]['event_id']]['duplicate_of'] == state['event_id']
    assert not any(p['event_id'] == county[0]['event_id'] for p in built['advisory_points'])
    assert any(p['event_id'] == state['event_id'] and p['status'] == 'red'
               for p in built['advisory_points']) is expected


@pytest.mark.parametrize('legacy', [False, True])
def test_ventura_partial_collision_reads_keep_published_ids(legacy):
    a = fixture('review-records.json')['ventura_pair'][0]
    b = dict(a, beach='Second beach')
    previous = V.build([a], {}, AT, [])
    if legacy:
        key = C.digest(a['station_id'], C.day(a['posted']))
        previous[0].update(source_record_id=key, event_id=f'{V.SOURCE_ID}:{key}')
    first_id = previous[0]['event_id']
    ids = None
    for rows in ([a, b], [a], [b, a]):
        previous = V.build(rows, {}, AT, previous)
        assert len(previous) == 2
        assert next(r['event_id'] for r in previous if r['outfall_name'] == a['beach']) == first_id
        current = {r['event_id'] for r in previous}
        assert ids is None or ids == current
        ids = current


def test_san_mateo_optional_li_end_tags_preserve_all_17_observations():
    body = (FIX / 'sm.html').read_text()
    previous = []
    ids = None
    for hour, html in enumerate((body, body.replace('</li>', ''), body)):
        at = (datetime.fromisoformat(AT) + timedelta(hours=hour)).isoformat()
        rows, published, sampled = M.parse(html)
        previous = M.build(rows, published, sampled, {}, at, previous)
        assert len(previous) == 17
        current = {r['event_id'] for r in previous}
        assert ids is None or current == ids
        ids = current
        assert all(not r['raw'].get('_unlisted_since') for r in previous)
        assert all(any(iv['color'] == 'red' for iv in intervals(r, at)) for r in previous)


def test_san_mateo_nonempty_unparsed_list_is_rejected():
    body = (FIX / 'sm.html').read_text().replace('<li>', '<span>').replace('</li>', '</span>')
    with pytest.raises(ValueError, match='list'):
        M.parse(body)


def test_san_mateo_degraded_read_keeps_saved_records_and_success(tmp_path, monkeypatch):
    from common import write_events
    body = (FIX / 'sm.html').read_text()
    rows, published, sampled = M.parse(body)
    records = M.build(rows, published, sampled, {}, AT, [])
    path = tmp_path / 'sm.json'
    write_events(M.SOURCE_ID, records, path=path)
    before = json.loads(path.read_text())
    monkeypatch.setattr(M, 'fetch', lambda: {'html': body.replace('<li>', '<span>').replace('</li>', '</span>')})
    assert M.main(['--out', str(path)]) == 1
    after = json.loads(path.read_text())
    assert after['records'] == before['records']
    assert after['last_ok_at'] == before['last_ok_at'] and after['ok'] is False


@pytest.mark.parametrize('boundary,precision,should_link', [
    ('end', 'minute', False), ('start', 'minute', False), ('end', 'day', True),
    ('end', 'mixed', False),
])
def test_snapshot_link_respects_explicit_time_and_boundary_precision(boundary, precision, should_link):
    county = B.build(B.parse(fixture('sb.json'), fixture('sb-layer.json')), AT, [])[:1]
    state = copy.deepcopy(county[0])
    state.update(source_id=L.BEACHWATCH, event_id='state:timed', time_precision='day' if precision == 'mixed' else precision,
                 started_at='2026-11-27T00:00:00-08:00', ended_at='2026-11-28T08:00:00-08:00',
                 raw={'advisory': {'County': 'Santa Barbara', 'Beach_Name': state['outfall_name']}})
    if precision == 'mixed':
        state['raw']['ended_at_precision'] = 'minute'
    if boundary == 'start':
        state.update(started_at='2026-11-28T12:00:00-08:00', ended_at='2026-11-29T08:00:00-08:00')
    L.link([state], county)
    assert bool(county[0].get('duplicate_of')) is should_link


@pytest.mark.parametrize('reason', [None, 'Beach closed due to a sewage release.',
                                  'Beach closed because bacteria exceeded state standards.'])
def test_santa_barbara_closure_requires_affirmative_reason(reason):
    document = fixture('sb.json')
    document['features'] = [document['features'][1]]
    a = document['features'][0]['attributes']
    original_notes = a['Notes']
    a['Beach_status'] = 'Closed'
    if reason:
        a['Notes'] = reason + ' ' + original_notes
    r = B.build(B.parse(document, fixture('sb-layer.json')), AT, [])[0]
    assert r['raw']['row']['attributes']['Notes'] == a['Notes']
    assert r['event_type'] == 'beach_closure' and r['started_at'] is None
    assert beach_reason.judge(r, status.load_rules())['stated'] is bool(reason)
    assert bool(intervals(r)) is bool(reason)


@pytest.mark.parametrize('notes,stated', [
    ('Beach closed due to a sewage spill; do not enter the water.', True),
    ('If bacteria exceed state standards, warning signs will be posted.', False),
    ('Beach closed due to sewage. No increased oil was observed.', True),
    ('No increased oil was observed. Beach closed due to bacteria.', True),
    ('Beach closed due to a sewage spill, but no oil was observed.', True),
    ('Beach closed due to a sewage spill and do not enter the water.', True),
    ('Beach closed due to a sewage spill, do not enter the water.', True),
    ('Beach closed due to a sewage spill with no reopening date announced.', True),
    ('Beach closed due to bacteria, not sewage.', True),
    ('On May 12, Jalama Beach was closed due to a sewage spill.', True),
    ('Beach closed due to bacteria on May 12.', True),
    ('Beach closed due to a harmful algal bloom; do not swim.', True),
    ('Jalama Beach is closed because bacteria exceeded state standards.', True),
    ('No swimming due to elevated bacteria.', True),
    ('Bacteria exceed state standards.', True),
    ('Bacteria do not exceed state standards.', False),
    ('High bacteria levels were not detected.', False),
    ('High bacteria levels were detected at Jalama Beach.', True),
    ('Sewage reached the water; no oil was observed.', True),
    ('No sewage spill was reported.', False),
    ('Beach is not closed due to sewage.', False),
    ('Beach closed for maintenance. If bacteria exceed standards, signs are posted.', False),
    ('Sampling is done weekly for bacteria. Beach closed for maintenance.', False),
    ('Warning signs are posted when bacteria exceed state standards.', False),
    ('If a sample is taken and bacteria exceed state standards, signs are posted.', False),
    ('If a sample is taken but bacteria exceed state standards, signs are posted.', False),
    ('Beach closed due to sewage if a spill occurs.', False),
    ('Beach closed due to bacteria when standards are exceeded.', False),
    ('Beaches may close due to sewage spills.', False),
    ('Other Beach is closed due to sewage. Jalama Beach is closed for maintenance.', False),
    ('Beach closed. Sampling for sewage contamination is done weekly.', False),
    ('No sewage spill was reported, but bacteria exceed state standards.', True),
    ('If bacteria exceed standards, the beach will close; beach closed due to sewage.', True),
])
def test_saved_jalama_reason_is_an_affirmative_local_statement(notes, stated):
    document = fixture('sb.json')
    document['features'] = [next(f for f in document['features']
                                 if f['attributes']['Beach_Name'] == 'Jalama Beach')]
    a = document['features'][0]['attributes']
    a.update(Beach_status='Closed', Notes=notes)
    record = B.build(B.parse(document, fixture('sb-layer.json')), AT, [])[0]
    assert record['raw']['row']['attributes']['Notes'] == notes
    assert record['outfall_name'] == 'Jalama Beach'
    assert record['started_at'] is None and record['ended_at'] is None
    assert beach_reason.judge(record, status.load_rules())['stated'] is stated
    assert any(iv['color'] == 'red' for iv in intervals(record)) is stated
    if notes == 'Beach closed due to bacteria, not sewage.':
        assert record['raw']['sewage_cause'] is False
