"""Regression cases from the independent review; source excerpts omit contact blocks."""
from copy import deepcopy
from datetime import datetime
import json
from types import SimpleNamespace

import pytest
from build import status as S
from ingest import ca_ibwc_notices as I
from ingest import ca_swrcb_private_laterals as L
from test_ca_ibwc_notices import doc, source_text, NOW
from test_ca_private_laterals import current, history


@pytest.mark.parametrize('source', [I.SOURCE_ID, L.CURRENT, L.HISTORY])
def test_day_only_no_end_uses_72_hours(source):
    if source == I.SOURCE_ID:
        e = I.parse(doc(5566), source_text(5566), NOW)[0]
        assert e['source_record_id'] == '5566-1'
    else:
        row = current(SPILL_START_TIME='') if source == L.CURRENT else history(
            START_DT='08/07/2026', EST_END_DT='')
        e = L.build([row], NOW, [], historical=source == L.HISTORY)[0][0]
    iv = S.event_intervals(e, 'CA', datetime.fromisoformat(NOW.replace('Z', '+00:00')))
    assert iv[0]['color'] == 'yellow'
    assert iv[0]['end'] == datetime.fromisoformat('2026-08-10T00:00:00-07:00')
    assert iv[1]['color'] == 'unresolved'
    assert iv[1]['start'] == iv[0]['end']


def test_changed_saved_document_keeps_identity_and_marks_saved_facts_for_review():
    saved = I.merge(I.parse(doc(), source_text(5339), NOW), [])
    changed = I.parse(doc(), source_text(5339).replace('36,000', '3,600'), NOW)
    result = I.merge(changed, saved)
    assert len(result) == 1 and result[0]['event_id'] == saved[0]['event_id']
    assert result[0]['parse_error']
    assert result[0]['volume_gal'] == 36000  # unreviewed prose cannot erase a saved fact
    assert result[0]['raw']['pending_notices'][0]['source_url'] == doc()['source_url']
    assert I.merge([], saved) == saved


def test_reviewed_same_document_correction_withdraws_end_and_cannot_be_rolled_back(monkeypatch):
    original = I.parse(doc(), source_text(5339), NOW)
    saved = I.merge(original, [])
    specs = deepcopy(I.evidence())
    corrected_text = source_text(5339).replace('36,000', '3,600').replace(
        'The dry-weather transboundary flow stopped at 6:30 a.m.',
        'Correction: the previously reported end time is withdrawn.')
    spec = specs['5339']; spec['evidence'] = [corrected_text]
    spec['events'][0].update(volume_gal=3600, volume_text='Approximately 3,600 gallons',
                             ended_at=None, withdrawn_fields=['ended_at'])
    monkeypatch.setattr(I, 'evidence', lambda: specs)
    revised_doc = {**doc(), 'modified_gmt': '2026-02-12T10:00:00',
                   'source_url': doc()['source_url'] + '?t=123&v=2&ts=99'}
    corrected = I.parse(revised_doc, corrected_text, NOW)
    result = I.merge(corrected, saved)
    assert len(result) == 1 and result[0]['event_id'] == saved[0]['event_id']
    assert result[0]['volume_gal'] == 3600 and result[0]['ended_at'] is None
    assert result[0]['status'] == 'unknown'
    assert result[0]['source_url'] == doc()['source_url']
    assert result[0]['raw']['_field_sources']['ended_at']['source_updated_at'] == '2026-02-12T10:00:00Z'
    iv = S.event_intervals(result[0], 'CA', datetime.fromisoformat(NOW.replace('Z', '+00:00')))
    assert all(x['color'] != 'red' for x in iv)
    assert I.merge(original, result)[0]['volume_gal'] == 3600
    assert I.merge(original, result)[0]['ended_at'] is None


def test_partial_lateral_row_keeps_omitted_cells():
    saved = L.build([current(SPILL_END_DATE='08/07/2026', SPILL_END_TIME='12:00')], NOW, [])[0]
    partial = {'SPILL_ID': '990001', 'EST_TOT_SPILL_VOL': '50'}
    result = L.build([partial], NOW, saved)[0][0]
    assert result['started_at'] == saved[0]['started_at']
    assert result['ended_at'] == saved[0]['ended_at']
    assert result['volume_gal'] == 50


@pytest.mark.parametrize('text,affirmative', [
    ('Sewage was prevented from entering Test Creek.', False),
    ('Sewage may enter Test Creek.', False),
    ('Sewage could have entered Test Creek.', False),
    ('Sewage might have reached Test Creek.', False),
    ('Sewage is expected to enter Test Creek.', False),
    ('If a pump fails, sewage enters Test Creek.', False),
    ('Sewage generally enters Test Creek during storms.', False),
    ('Sewage was prevented from entering Other Creek. Sewage entered Test Creek in May.', True),
    ('Sewage may enter Other Creek. Sewage entered Test Creek on May 7.', True),
    ('No equipment failed when sewage entered Test Creek in May.', True),
    ('Sewage was not prevented from entering Test Creek.', True),
])
def test_arrival_qualifiers_are_local_to_the_statement(text, affirmative):
    from shapely.geometry import mapping, LineString
    water = {'slug': 'test-creek-ca', 'name': 'Test Creek', 'kind': 'river', 'state': 'CA',
             'bbox': [-122.1,38,-122,38], 'geometry': mapping(LineString([(-122.1,38),(-122,38)]))}
    e = L.build([history(REACH_SURFACE='No', FINAL_SPILL_DEST_EXPL=text)], NOW, [], historical=True)[0][0]
    assert e['raw']['reached_water'] == ('text' if affirmative else False)
    p = S.Resolver({'test-creek-ca': water}, [], {}, {}, {}).resolve(e)
    assert p['water_slugs'] == (['test-creek-ca'] if affirmative else [])
    # Only placed waters contribute colour intervals in the build.
    intervals = [iv for slug in p['water_slugs'] for iv in S.event_intervals(
        e, 'CA', datetime.fromisoformat(NOW.replace('Z', '+00:00')), water)]
    assert bool(intervals) is affirmative


def test_failed_pdf_is_not_retried_hourly_or_on_each_daily_listing(tmp_path, monkeypatch):
    out = tmp_path/'events.json'; state = tmp_path/'state.json'; calls = []
    document = {**doc(), 'date': '2026-02-10T20:58:36'}
    def get(url):
        calls.append(url)
        if 'wp-json' in url:
            return SimpleNamespace(raise_for_status=lambda: None, headers={}, json=lambda: [document])
        raise RuntimeError('unreadable historical PDF')
    monkeypatch.setattr(I.time, 'sleep', lambda _: None)
    assert I.run(out=out, state_path=state, get=get, now=NOW) == 1
    n = len(calls)
    I.run(out=out, state_path=state, get=get, now='2026-11-28T20:00:00Z')
    assert len(calls) == n
    I.run(out=out, state_path=state, get=get, now='2026-11-29T20:00:00Z')
    assert calls.count(doc()['source_url']) == 1
    assert json.loads(state.read_text())['failures']['5339']['retry_at']
    I.run(out=out, state_path=state, get=get, now='2026-12-06T20:00:00Z')
    assert calls.count(doc()['source_url']) == 2


def test_degraded_lateral_cell_never_erases_saved_time(tmp_path):
    saved = L.build([current(SPILL_END_DATE='08/07/2026', SPILL_END_TIME='12:00')], NOW, [])[0]
    bad = current(SPILL_END_DATE='unreadable', SPILL_END_TIME='')
    result = L.build([bad], NOW, saved)[0][0]
    assert result['ended_at'] == saved[0]['ended_at']
    assert result['parse_error']
    cleared = L.build([current(SPILL_END_DATE='', SPILL_END_TIME='')], NOW, saved)[0][0]
    assert cleared['ended_at'] is None  # an explicit replacement cell may withdraw it


def test_historical_lateral_failure_has_a_retry_clock(tmp_path, monkeypatch):
    out = tmp_path/'events.json'; calls = []
    def get(*args, **kwargs):
        calls.append(args)
        raise RuntimeError('unreadable history')
    monkeypatch.setattr(L.requests, 'get', get)
    assert L.run_file(True, out, fetched_at=NOW) == 1
    assert L.run_file(True, out, fetched_at='2026-11-28T20:00:00Z') == 1
    assert len(calls) == 1
    assert json.loads(out.read_text())['meta']['retry_at']
    L.run_file(True, out, fetched_at='2026-12-06T20:00:00Z')
    assert len(calls) == 2


@pytest.mark.parametrize('narrative', ['Sewage in May entered Test Creek.',
    'In May sewage entered Test Creek.'])
def test_month_is_never_an_arrival_qualifier(narrative):
    e = L.build([history(REACH_SURFACE='No', FINAL_SPILL_DEST_EXPL=narrative)], NOW, [], historical=True)[0][0]
    assert e['raw']['reached_water'] == 'text'


def test_older_lateral_file_cannot_reverse_a_correction(tmp_path, monkeypatch):
    import csv
    import io
    saved = L.build([current(EST_TOT_SPILL_VOL='50')], NOW, [])[0]
    out = tmp_path/'events.json'
    out.write_text(json.dumps({'records':saved,'ok':True,'meta':{
        'file_last_modified':'Fri, 27 Nov 2026 12:00:00 GMT'}}))
    row = current(EST_TOT_SPILL_VOL='100')
    buf = io.StringIO(); writer = csv.DictWriter(buf,fieldnames=list(row),delimiter='\t')
    writer.writeheader();writer.writerow(row)
    monkeypatch.setattr(L.requests, 'get', lambda *a,**k: SimpleNamespace(status_code=200,
        headers={'Last-Modified':'Thu, 26 Nov 2026 12:00:00 GMT'},content=buf.getvalue().encode(),
        raise_for_status=lambda:None))
    monkeypatch.setattr(L,'save_raw',lambda *a:None)
    L.run_file(False,out,fetched_at=NOW)
    data=json.loads(out.read_text())
    assert data['records'][0]['volume_gal'] == 50
    assert data['meta']['file_last_modified'] == 'Fri, 27 Nov 2026 12:00:00 GMT'
