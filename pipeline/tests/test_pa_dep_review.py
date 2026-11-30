"""Independent review regressions using saved source records."""
import copy
import json
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
import pytest
import common
from build import status as S
from ingest import pa_dep_common as C, pa_dep_wms as W, pa_dep_edmr as E, pa_dep_link as L
from test_pa_dep import FIX, FETCHED, wrows, wrecords, erows, erecords, reg, echo_for


def test_explicit_category_correction_keeps_citation_but_absence_keeps_spill(tmp_path, monkeypatch):
    old = wrecords()
    row = next(r for r in wrows() if r['VIOLATION_ID'] == '8266412')
    corrected = {**row, 'VIOLATION_TYPE': '92A.41(A)13A',
                 'VIOLATION_TYPE_DESCRIPTION': 'Failure to notify anticipated bypass'}
    monkeypatch.setattr(C, 'BUILD_DIR', tmp_path / 'cache')
    monkeypatch.setattr(C, 'save_raw', lambda *a: None)
    monkeypatch.setattr(W, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(common, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(W, 'registry', lambda: {})
    monkeypatch.setattr(L, 'targets', lambda: [])
    import csv
    with (tmp_path / 'wms-2026.csv').open('w') as f:
        writer = csv.DictWriter(f, fieldnames=list(corrected)); writer.writeheader(); writer.writerow(corrected)
    common.write_events(W.SOURCE_ID, old)
    assert W.main(['--file-dir', str(tmp_path)]) == 0
    saved = json.loads((tmp_path / (W.SOURCE_ID + '.json')).read_text())['records']
    result = next(r for r in saved if r['source_record_id'] == '8266412')
    assert result['event_type'] == 'unknown'
    assert result['raw']['row'] == corrected
    assert result['source_url'] == W.report_url(2026)
    assert S.event_intervals(result, 'PA', datetime.now(timezone.utc)) == []
    assert next(r for r in saved if r['source_record_id'] == '8295391')['event_type'] == next(r for r in old if r['source_record_id'] == '8295391')['event_type']


def test_shortened_month_retains_measurements_then_corrects_same_measurement():
    old = next(r for r in erecords() if r['npdes_permit'] == 'PA0025224')
    rows = [r for r in erows() if r['Permit_Number'] == 'PA0025224']
    shortened = E.normalize(rows[:1], '2026-11-29T20:00:00Z', {old['event_id']: old}, {}, reg())[0]
    assert len(shortened['raw']['rows']) == 12
    assert shortened['raw']['duration_text'] == '1 hours (Total Monthly)'
    monthly = next(r for r in rows if r['Parameter_Code'] == '81381' and r['Statistical_Base_Code'] == 'Total Monthly')
    corrected = {**monthly, 'DMR_Value': '2', 'DMR_Received_Date': '11/29/2026', '_url': 'http://example.test/corrected'}
    result = E.normalize([corrected], '2026-11-30T20:00:00Z', {old['event_id']: shortened}, {}, reg())[0]
    assert result['event_id'] == old['event_id']
    assert len(result['raw']['rows']) == 12
    assert result['raw']['duration_text'] == '2 hours (Total Monthly)'
    assert 'http://example.test/corrected' in result['raw']['source_urls']
    stale = E.normalize(rows, '2026-12-01T20:00:00Z', {old['event_id']: result}, {}, reg())[0]
    assert stale['raw']['duration_text'] == '2 hours (Total Monthly)'


def test_violation_8295391_has_72_hour_caution():
    row = next(r for r in wrows() if r['VIOLATION_ID'] == '8295391')
    record = W.normalize([row], FETCHED, {}, {})[0]
    intervals = S.event_intervals(record, 'PA', datetime.fromisoformat(FETCHED.replace('Z', '+00:00')))
    yellow = [i for i in intervals if i['color'] == 'yellow']
    assert len(yellow) == 1
    assert yellow[0]['end'] == datetime.fromisoformat('2026-11-20T05:00:00+00:00')
    assert not any(i['color'] == 'red' for i in intervals)


def test_newer_partition_corrects_cross_year_row_and_stale_replay_cannot_undo():
    row = next(r for r in wrows() if r['VIOLATION_ID'] == '8266412')
    older = {**row, 'VIOLATION_DATE': '12/31/2025', '_read_at': '2026-01-02T00:00:00Z'}
    newer = {**row, 'VIOLATION_DATE': '01/01/2026', '_read_at': FETCHED, '_url': W.report_url(2026)}
    for rows in ([older, newer], [newer, older]):
        records = W.normalize(rows + [wrows()[-1]], FETCHED, {}, {})
        record = next(r for r in records if r['source_record_id'] == '8266412')
        assert record['started_at'] == '2026-01-01T00:00:00-05:00'
        assert record['source_url'] == W.report_url(2026)
        assert len(records) == 2
        replay = W.normalize([older], '2026-12-01T00:00:00Z', {record['event_id']: record}, {})[0]
        assert replay == record


def test_failed_history_backoff_reserves_current_refresh_and_progresses(tmp_path, monkeypatch):
    monkeypatch.setattr(C, 'BUILD_DIR', tmp_path)
    monkeypatch.setattr(C, 'save_raw', lambda *a: None)
    monkeypatch.setattr(C.time, 'sleep', lambda *a: None)
    now = datetime.now(timezone.utc)
    common.write_json(tmp_path / 'test/current.json', {'key': 'current', 'url': 'current',
        'read_at': (now - timedelta(days=1)).isoformat(), 'rows': [], 'returned_rows': 0})
    calls = []
    class Response:
        content = (FIX / 'wms.csv').read_bytes()
        def raise_for_status(self): pass
    def get(url, **kw):
        calls.append(url)
        if url.startswith('bad'): raise ValueError('upstream token=secret')
        return Response()
    monkeypatch.setattr(C.requests, 'get', get)
    jobs = [(f'bad-{i}', f'bad-{i}', 2592000) for i in range(15)] + [('current', 'current', 21600)]
    first = C.partitions('test', jobs, W.REQUIRED, lambda x:x, lambda k,r:None, budget=12)
    assert 'current' in calls
    failed = {c for c in calls if c.startswith('bad')}
    calls.clear()
    second = C.partitions('test', jobs, W.REQUIRED, lambda x:x, lambda k,r:None, budget=12)
    assert not failed.intersection(calls)
    assert set(calls) == {f'bad-{i}' for i in range(15)} - failed
    assert not first['complete'] and not second['complete']
    assert 'secret' not in ''.join(p.read_text() for p in tmp_path.rglob('*.json'))


@pytest.mark.parametrize('month', [1, 2])
def test_recent_months_cross_year_boundary(monkeypatch, month):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None): return cls(2027, month, 1, tzinfo=tz)
    monkeypatch.setattr(E, 'datetime', Frozen)
    outfalls = reg()
    monkeypatch.setattr(E, 'outfall_registry', lambda: outfalls)
    monkeypatch.setattr(C, 'partitions', lambda sid,jobs,*a,**kw:jobs)
    jobs = E.fetch_snapshot(SimpleNamespace(since=2026, from_raw=False, file_dir=None, refresh=False, budget=12))
    ages = {key:age for key,url,age in jobs}
    recent = [(2027, month), (2027 if month == 2 else 2026, month-1 if month == 2 else 12), (2026, month+10)]
    for year,m in recent:
        assert ages[f'edmr-{year}-{m:02}-162'] == 21600
    # older months: read again 30 to 37 days after their last read, a fixed offset per partition (2026-11-29)
    assert ages[f'edmr-2026-{month+9:02}-162'] == E.reread_age(f'edmr-2026-{month+9:02}-162')
    assert 30 * 86400 <= ages[f'edmr-2026-{month+9:02}-162'] < 38 * 86400


def test_conflicting_closures_stay_separate_within_inspection():
    dep = next(r for r in wrecords() if r['source_record_id'] == '8266412')
    other = copy.deepcopy(dep)
    other['source_record_id'] = 'second-citation'; other['event_id'] = W.SOURCE_ID + ':second-citation'
    other['raw']['source_end_date'] = '08/01/2026'
    echo = echo_for(dep)
    L.link_records([dep, other], [echo])
    assert dep['duplicate_of'] == echo['event_id']
    assert other['duplicate_of'] is None
    L.link_records([dep, other], [])
    assert all(r['duplicate_of'] is None for r in (dep, other))


def test_degraded_wms_facility_join_cannot_withdraw_saved_bypass():
    old = next(r for r in wrecords() if r['source_record_id'] == '8266412')
    row = {**old['raw']['row'], 'FACILITY_KIND': '', 'FACILITY': '', 'PERMIT': ''}
    result = W.normalize([row], '2026-11-29T00:00:00Z', {old['event_id']: old}, {})[0]
    assert result['event_type'] == old['event_type']
    assert result['npdes_permit'] == old['npdes_permit']
    assert result['discharger_name'] == old['discharger_name']


def test_invalid_month_keeps_parse_error_instead_of_failing_feed():
    row = {**erows()[0], 'Monitoring_Period_Begin_Date': 'bad'}
    record = E.normalize([row], FETCHED, {}, {}, reg())[0]
    assert record['parse_error'] and record['sampled_at'] is None


def test_monthly_coordinates_cannot_place_on_different_unnamed_water(tmp_path, monkeypatch):
    record = next(r for r in erecords() if r['npdes_permit'] == 'PA0025224')
    # If only a different water is near the outfall, preserve the named registry water as unplaced.
    monkeypatch.setattr(S.Resolver, 'by_point', lambda *a, **kw: (0, 'different-creek-pa'))
    (tmp_path / (E.SOURCE_ID + '.json')).write_text(json.dumps({'source_id': E.SOURCE_ID, 'ok': True, 'records': [record]}))
    built, _ = S.build(events_dir=tmp_path, waters={'different-creek-pa': {'slug': 'different-creek-pa',
        'name': 'Different Creek', 'state': 'PA', 'kind': 'stream'}}, outfalls=[], registry={},
        reaches={}, flows=({}, {}), placement_cache=False, write=False,
        now=datetime.fromisoformat(FETCHED.replace('Z', '+00:00')))
    assert built['placements'][record['event_id']]['water_slugs'] == []


def test_identity_ignores_other_rows_and_url_cache_busters():
    row = next(r for r in wrows() if r['VIOLATION_ID'] == '8266412')
    expected = W.normalize([row], FETCHED, {}, {})[0]['event_id']
    for suffix in ('&t=1', '&v=2', '&ts=3', '&_=4'):
        record = W.normalize([{**row, '_url': W.report_url(2026) + suffix}], FETCHED, {}, {})[0]
        assert record['event_id'] == expected
    other = {**row, 'VIOLATION_ID': 'another-row', 'PERMIT': 'PA9999999'}
    assert W.normalize([other, row], FETCHED, {}, {})[1]['event_id'] == expected


@pytest.mark.parametrize('field', ['VIOLATION_TYPE', 'VIOLATION_TYPE_DESCRIPTION'])
def test_missing_classification_is_not_explicit_withdrawal(field):
    old = next(r for r in wrecords() if r['source_record_id'] == '8266412')
    row = {**old['raw']['row'], field: ''}
    result = W.normalize([row], '2026-11-29T00:00:00Z', {old['event_id']: old}, {})[0]
    assert result['event_type'] == old['event_type']
    assert not result['raw'].get('_withdrawn_by_correction')


def test_absent_monthly_record_keeps_named_water_guard(tmp_path, monkeypatch):
    old = erecords()
    for r in old: r['raw'].pop('_placement', None)  # saved before this change
    monkeypatch.setattr(E, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(common, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(E, 'registry', lambda: {})
    monkeypatch.setattr(E, 'outfall_registry', lambda: {})  # a partial registry join
    monkeypatch.setattr(E, 'fetch_snapshot', lambda args: {'partitions': [], 'complete': False,
        'pending': ['unread'], 'failures': [], 'replay': True, 'requested_partitions': 1})
    common.write_events(E.SOURCE_ID, old)
    assert E.main([]) == 1
    saved = json.loads((tmp_path / (E.SOURCE_ID + '.json')).read_text())['records']
    assert len(saved) == len(old)
    assert all(r['raw'].get('_placement') == E.placement(r['waterbody_text'])['_placement'] for r in saved)
    assert [r['raw']['rows'] for r in saved] == [r['raw']['rows'] for r in old]


def test_unnamed_tributary_does_not_become_its_named_parent_water(tmp_path):
    record = next(r for r in erecords() if r['npdes_permit'] == 'PA0025224')
    assert record['waterbody_text'] == 'Unnamed Trib To Mill Creek'
    (tmp_path / (E.SOURCE_ID + '.json')).write_text(json.dumps({'source_id': E.SOURCE_ID, 'ok': True, 'records': [record]}))
    built, _ = S.build(events_dir=tmp_path, waters={'mill-creek-pa': {'slug': 'mill-creek-pa',
        'name': 'Mill Creek', 'state': 'PA', 'kind': 'stream'}}, outfalls=[], registry={},
        reaches={}, flows=({}, {}), placement_cache=False, write=False,
        now=datetime.fromisoformat(FETCHED.replace('Z', '+00:00')))
    assert built['placements'][record['event_id']]['water_slugs'] == []
    assert 'tributary' in built['placements'][record['event_id']]['unplaced_reason']


def test_rereading_known_superseded_wms_row_later_cannot_restore_it():
    old = next(r for r in wrecords() if r['source_record_id'] == '8266412')
    corrected_row = {**old['raw']['row'], 'VIOLATION_DATE': '03/08/2026'}
    corrected = W.normalize([corrected_row], '2026-11-29T00:00:00Z', {old['event_id']: old}, {})[0]
    replay = W.normalize([old['raw']['row']], '2026-11-30T00:00:00Z', {old['event_id']: corrected}, {})[0]
    assert replay['started_at'] == corrected['started_at']
    assert replay['source_url'] == corrected['source_url']


def test_rereading_same_day_superseded_measurement_cannot_restore_value():
    old = next(r for r in erecords() if r['npdes_permit'] == 'PA0025224')
    row = next(r for r in old['raw']['rows'] if r['Parameter_Code']=='81381' and r['Statistical_Base_Code']=='Total Monthly')
    corrected = E.normalize([{**row, 'DMR_Value':'2'}], '2026-11-29T00:00:00Z', {old['event_id']:old}, {}, reg())[0]
    replay = E.normalize([row], '2026-11-30T00:00:00Z', {old['event_id']:corrected}, {}, reg())[0]
    assert replay['raw']['duration_text'] == '2 hours (Total Monthly)'


def test_category_correction_replaces_the_whole_source_row():
    old = next(r for r in wrecords() if r['source_record_id']=='8266412')
    row = {**old['raw']['row'], 'VIOLATION_TYPE':'92A.41(A)13A',
           'VIOLATION_TYPE_DESCRIPTION':'Failure to notify anticipated bypass',
           'VIOLATION_DATE':'03/08/2026', 'PERMIT':'PA9999999', '_url':'http://example.test/correction'}
    corrected = W.normalize([row], '2026-11-29T00:00:00Z', {old['event_id']:old}, {})[0]
    assert corrected['event_id'] == old['event_id']
    assert corrected['started_at'] == '2026-03-08T00:00:00-05:00'
    assert corrected['npdes_permit'] == 'PA9999999'
    assert corrected['source_url'] == row['_url']
    assert corrected['event_type'] == 'unknown'
