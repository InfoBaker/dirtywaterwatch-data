"""Saved Central Marin row 357081, Jan. 1, 2026; retrieved Nov. 28, 2026.

Source: data.ca.gov resource 7f2c5c3b-914a-490c-b85d-ac2dba0737cf.
"""
import copy
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from build import charts as C, status as S
from export import build as X, csv as CSV
from ingest import ca_esmr as M

ROW = json.loads((Path(__file__).parent / 'fixtures/ca_esmr_central_marin.json').read_text())
NOW = datetime(2026, 2, 5, tzinfo=UTC)


def normalized():
    return M.normalize([copy.deepcopy(ROW)], 'saved-2026')[0]


def chart_data(records):
    return SimpleNamespace(events=records, superseded={}, duplicates={}, effective={}, dropped={},
        origin=lambda e: ('CA', None), operator_short=lambda e: 'Central Marin', water_links=lambda e: [],
        slugs=lambda e: [], status={}, waters={})


def snapshot(folder, rows):
    folder.mkdir(exist_ok=True)
    (folder/'package.json').write_text(json.dumps({'success': True, 'result': {'resources': [
        {'name': '2026 eSMR Analytical Data', 'id': 'saved-2026', 'last_modified': '2026-11-04'}]}}))
    (folder/'2026-candidates.json').write_text(json.dumps({'success': True, 'result': {'records': rows}}))


def test_saved_daily_flow_keeps_sample_date_without_incident_start():
    e = normalized()[0]
    assert e['event_id'] == 'ca-swrcb-esmr:213889:001:sample:2026-01-01'
    assert e['sampled_at'] == '2026-01-01'
    assert e['started_at'] is None
    assert e['ended_at'] is None and e['reported_at'] is None and e['published_at'] is None
    public = X.public_event(e)
    assert public['sampled_at'] == '2026-01-01' and public['started_at'] is None
    links = CSV.SiteLinks([public], [], [], [], as_of=NOW.isoformat())
    ctx = CSV._Context([], [], {}, links)
    row, _ = CSV.event_row(public, ctx)
    assert row[CSV.SAMPLED] == '2026-01-01' and row[CSV.STARTED] == ''


@pytest.mark.parametrize('legacy', [False, True])
def test_monitoring_never_gets_incident_windows_or_assumed_end(legacy):
    e = normalized()[0]
    if legacy:
        e['started_at'] = e['sampled_at']
        e['raw'].pop('monitoring_only', None)
    e['published_at'] = '2026-01-02'  # must not become a fallback incident start
    assert S.event_intervals(e, 'CA', NOW) == []
    assert S.end_assumed(e, NOW, S.load_rules()) is None


def test_saved_daily_flow_is_excluded_explicitly_from_incident_charts():
    e = normalized()[0]
    e['published_at'] = '2026-01-02'
    data = chart_data([e])
    buckets, stats, _ = C.gather(data)
    assert not any(b.events for b in buckets.values())
    assert data.dropped[e['event_id']] == 'monitoring_only'
    assert stats['monitoring_only'] == 1


@pytest.mark.parametrize('changes', [{'result': 0}, {'qa_codes': 'R'}])
def test_explicit_correction_keeps_identity_and_history_without_positive_value(tmp_path, monkeypatch, changes):
    events = tmp_path/'events'; events.mkdir()
    monkeypatch.setattr(M, 'EVENTS_DIR', events)
    folder = tmp_path/'snapshot'
    snapshot(folder, [ROW])
    args = ['--snapshot-dir', str(folder)]
    assert M.main(args) == 0
    path = events/f'{M.SOURCE_ID}.json'
    old = json.loads(path.read_text())['records'][0]
    corrected = {**ROW, **changes}
    snapshot(folder, [corrected])
    assert M.main(args) == 0
    e = json.loads(path.read_text())['records'][0]
    assert e['event_id'] == old['event_id']
    assert e['raw']['rows'] == [corrected]
    assert not e['raw'].get('_retained_not_in_latest_read')
    assert e['volume_gal'] is None and e['volume_text'] is None
    assert e['raw']['discharged'] is False
    assert e['raw']['correction_history'][0]['rows'] == [ROW]
    assert e['raw']['correction_history'][0]['source_url'] == old['source_url']
    assert S.event_intervals(e, 'CA', NOW) == []
    assert S.end_assumed(e, NOW, S.load_rules()) is None
    buckets, _, _ = C.gather(chart_data([e]))
    assert not any(b.events or b.totals for b in buckets.values())
    assert M.main(args) == 0
    assert json.loads(path.read_text())['records'][0]['raw']['correction_history'] == e['raw']['correction_history']
    snapshot(folder, [])  # absence on a narrowed read preserves corrected evidence
    assert M.main(args) == 0
    retained = json.loads(path.read_text())['records'][0]
    assert retained['raw']['rows'] == [corrected]
    assert retained['raw']['correction_history'] == e['raw']['correction_history']
    (folder/'2026-candidates.json').write_text('{}')
    assert M.main(args) == 1
    failed = json.loads(path.read_text())
    assert failed['records'] == [retained] and failed['ok'] is False


def test_limited_feed_does_not_cover_unreviewed_san_francisco_permit(tmp_path, monkeypatch):
    from tests.test_ca_esmr import ROWS
    monkeypatch.setattr(M, 'EVENTS_DIR', tmp_path/'events')
    snapshot(tmp_path, [ROW, *ROWS])
    records, meta = M.collect(snapshot_dir=tmp_path)
    profile = S.source_profile(M.SOURCE_ID, {'states': ['CA']}, records, False, meta)
    assert profile['statewide'] is False
    assert 'CA0038628' in profile['permits']
    assert 'CA0037664' not in profile['permits']
    events = tmp_path/'events'; events.mkdir()
    (events/f'{M.SOURCE_ID}.json').write_text(json.dumps({'source_id': M.SOURCE_ID, 'ok': False,
        'last_ok_at': '2026-01-01T00:00:00Z', 'meta': meta, 'records': records}))
    waters = {slug: {'slug': slug, 'name': slug, 'state': 'CA', 'kind': 'bay'}
              for slug in ['reviewed-ca', 'unreviewed-ca']}
    outfalls = [{'npdes_permit': permit, 'outfall': '001', 'state': 'CA', 'water_slug': slug}
                for permit, slug in [('CA0038628', 'reviewed-ca'), ('CA0037664', 'unreviewed-ca')]]
    st, _ = S.build(now=NOW, write=False, events_dir=events, waters=waters, outfalls=outfalls,
                    registry={}, reaches={}, flows=({}, {}))
    assert M.SOURCE_ID in st['waters']['reviewed-ca']['covered_by']
    assert st['waters']['reviewed-ca']['stale']
    assert st['waters']['reviewed-ca']['status'] == 'grey'
    assert all(not p.get('end_assumed_at') for p in st['placements'].values())
    assert M.SOURCE_ID not in st['waters'].get('unreviewed-ca', {}).get('covered_by', [])
    assert not st['waters'].get('unreviewed-ca', {}).get('stale', False)


@pytest.mark.parametrize('changes', [{'result': 0}, {'qa_codes': 'R'}])
def test_monthly_total_correction_removes_volume_and_monthly_mark(tmp_path, monkeypatch, changes):
    from tests.test_ca_esmr import ROWS
    row = copy.deepcopy(ROWS[2])
    assert row['units'] == 'MGM'
    monkeypatch.setattr(M, 'EVENTS_DIR', tmp_path/'events')
    folder = tmp_path/'snapshot'; snapshot(folder, [row])
    args = ['--snapshot-dir', str(folder)]
    assert M.main(args) == 0
    path = M.EVENTS_DIR/f'{M.SOURCE_ID}.json'
    old = json.loads(path.read_text())['records'][0]
    assert old['volume_gal'] > 0 and S.monthly_mark(old)['discharged']
    snapshot(folder, [{**row, **changes}])
    assert M.main(args) == 0
    e = json.loads(path.read_text())['records'][0]
    assert e['event_id'] == old['event_id']
    assert e['volume_gal'] is None and e['volume_text'] is None
    assert S.monthly_mark(e) is None
    buckets, _, _ = C.gather(chart_data([e]))
    assert not any(b.events or b.totals for b in buckets.values())
    assert e['raw']['correction_history'][0]['rows'] == [row]


def test_rejected_zero_month_does_not_clear_last_positive_month():
    from tests.test_ca_esmr import ROWS
    row = copy.deepcopy(ROWS[2])
    zero = {**row, 'sampling_date': '2026-02-01', 'result': 0, 'qa_codes': 'R'}
    _, meta = M.normalize([row, zero], 'saved')
    assert meta['latest_month_by_outfall']['CA0038440|003'] == {'month': '2026-01', 'discharged': True}


def test_legacy_export_keeps_only_the_sample_date():
    e = normalized()[0]
    e['started_at'] = e['sampled_at']
    e['raw'].pop('monitoring_only', None)
    assert X.public_event(e)['started_at'] is None
    assert X.public_event(e)['sampled_at'] == ROW['sampling_date']


def test_monthly_chart_uses_sample_month_without_incident_start():
    from tests.test_ca_esmr import read
    e = next(e for e in read() if e['time_precision'] == 'month')
    assert e['started_at'] is None
    data = chart_data([e])
    data.now, data.history, data.by_id = NOW, {}, {e['event_id']: e}
    buckets, _, _ = C.gather(data)
    bucket = next(b for b in buckets.values() if b.kind == 'discharger')
    doc = C.build_entity(bucket, data, {}, {}, 'Monthly monitoring')
    assert doc['counts']['events'] == 0
    chart = doc['charts']['reported_totals'][0]
    assert chart['x'] == ['2026-01']
    assert any(s['values'] == [e['volume_gal']] for s in chart['series'])


def test_monthly_chart_keeps_pacific_month_at_last_day_clock():
    from tests.test_ca_esmr import ROWS
    row = {**ROWS[2], 'sampling_date': '2026-01-31', 'sampling_time': '23:59:00'}
    e = M.normalize([row], 'saved')[0][0]
    assert C.month_key(C.total_date(e)) == '2026-01'


def test_first_refresh_failure_restricts_legacy_coverage_without_losing_records(tmp_path, monkeypatch):
    from tests.test_ca_esmr import read
    monkeypatch.setattr(M, 'EVENTS_DIR', tmp_path)
    records = [*normalized(), *read()]
    path = tmp_path/f'{M.SOURCE_ID}.json'
    path.write_text(json.dumps({'source_id': M.SOURCE_ID, 'ok': True, 'records': records,
                               'last_ok_at': '2026-01-01T00:00:00Z', 'meta': {}}))
    def fail(*args, **kwargs):
        raise ValueError('Incomplete resource page')
    monkeypatch.setattr(M, 'collect', fail)
    assert M.main([]) == 1
    saved = json.loads(path.read_text())
    assert saved['records'] == records
    assert saved['last_ok_at'] == '2026-01-01T00:00:00Z'
    assert saved['meta']['statewide'] is False


def test_legacy_sample_date_cannot_absorb_an_echo_incident():
    sample = normalized()[0]
    sample['started_at'] = sample['sampled_at']
    sample['raw'].pop('monitoring_only', None)
    incident = copy.deepcopy(sample)
    incident.update(source_id='echo-cso-events', event_id='echo-cso-events:test', source_record_id='test')
    incident['raw'] = {}
    assert S.find_duplicates([sample, incident]) == {}


@pytest.mark.parametrize('mode', ['sample', 'month'])
@pytest.mark.parametrize('reread', ['zero_only', 'positive_only', 'null_volume', 'correct_volume'])
def test_partial_group_only_corrects_the_matching_measurement(tmp_path, monkeypatch, mode, reread):
    from tests.test_ca_esmr import ROWS
    duration, volume = copy.deepcopy(ROWS[:2])
    duration['result'] = 0
    if mode == 'month':
        for row in (duration, volume):
            row['calculated_method'] = 'Monthly Discharge'
    monkeypatch.setattr(M, 'EVENTS_DIR', tmp_path/'events')
    folder = tmp_path/'snapshot'
    snapshot(folder, [duration, volume])
    args = ['--snapshot-dir', str(folder)]
    assert M.main(args) == 0
    path = M.EVENTS_DIR/f'{M.SOURCE_ID}.json'
    old = json.loads(path.read_text())['records'][0]
    rows = {'zero_only': [duration], 'positive_only': [volume],
            'null_volume': [duration, {**volume, 'result': None}],
            'correct_volume': [{**volume, 'result': 0}]}[reread]
    snapshot(folder, rows)
    assert M.main(args) == 0
    e = json.loads(path.read_text())['records'][0]
    assert e['event_id'] == old['event_id']
    assert duration in e['raw']['rows']
    if reread == 'correct_volume':
        assert e['volume_gal'] is None and not e['raw']['discharged']
        assert volume not in e['raw']['rows']
    else:
        assert e['volume_gal'] == 59600000
        assert e['raw']['discharged'] and e['raw']['result_state'] == 'positive'
        assert volume in e['raw']['rows']
        if mode == 'month':
            assert S.monthly_mark(e)['discharged']
    assert S.event_intervals(e, 'CA', NOW) == []
    assert M.main(args) == 0
    again = json.loads(path.read_text())['records'][0]
    assert again['raw']['rows'] == e['raw']['rows']
    assert again['raw'].get('correction_history') == e['raw'].get('correction_history')


def test_older_resource_read_cannot_undo_a_measurement_correction(tmp_path, monkeypatch):
    from tests.test_ca_esmr import ROWS
    volume = copy.deepcopy(ROWS[1])
    monkeypatch.setattr(M, 'EVENTS_DIR', tmp_path/'events')
    folder = tmp_path/'snapshot'
    snapshot(folder, [volume])
    args = ['--snapshot-dir', str(folder)]
    assert M.main(args) == 0
    corrected = {**volume, '_id': 900001, 'smr_document_id': 4000000, 'result': 0}
    snapshot(folder, [corrected])
    package = json.loads((folder/'package.json').read_text())
    package['result']['resources'][0]['last_modified'] = '2026-11-20'
    (folder/'package.json').write_text(json.dumps(package))
    assert M.main(args) == 0
    path = M.EVENTS_DIR/f'{M.SOURCE_ID}.json'
    corrected_record = json.loads(path.read_text())['records'][0]
    assert not corrected_record['raw']['discharged']
    snapshot(folder, [volume])
    assert M.main(args) == 0
    e = json.loads(path.read_text())['records'][0]
    assert e['event_id'] == corrected_record['event_id']
    assert e['volume_gal'] is None and not e['raw']['discharged']
    assert e['raw']['rows'] == [corrected]
    assert e['raw']['correction_history'] == corrected_record['raw']['correction_history']


def test_superseded_document_cannot_undo_correction_in_same_resource_version(tmp_path, monkeypatch):
    from tests.test_ca_esmr import ROWS
    volume = copy.deepcopy(ROWS[1])
    monkeypatch.setattr(M, 'EVENTS_DIR', tmp_path/'events')
    folder = tmp_path/'snapshot'
    args = ['--snapshot-dir', str(folder)]
    snapshot(folder, [volume])
    assert M.main(args) == 0
    corrected = {**volume, '_id': 900001, 'smr_document_id': 4000000, 'result': 0}
    snapshot(folder, [corrected])
    assert M.main(args) == 0
    snapshot(folder, [volume])
    assert M.main(args) == 0
    e = json.loads((M.EVENTS_DIR/f'{M.SOURCE_ID}.json').read_text())['records'][0]
    assert e['raw']['rows'] == [corrected]
    assert e['volume_gal'] is None and not e['raw']['discharged']


def test_partial_read_keeps_original_measurement_citations(tmp_path, monkeypatch):
    from tests.test_ca_esmr import ROWS
    duration, volume = copy.deepcopy(ROWS[:2])
    duration['result'] = 0
    monkeypatch.setattr(M, 'EVENTS_DIR', tmp_path/'events')
    folder = tmp_path/'snapshot'
    args = ['--snapshot-dir', str(folder)]
    snapshot(folder, [duration, volume])
    assert M.main(args) == 0
    path = M.EVENTS_DIR/f'{M.SOURCE_ID}.json'
    old = json.loads(path.read_text())['records'][0]
    snapshot(folder, [duration])
    assert M.main(args) == 0
    e = json.loads(path.read_text())['records'][0]
    assert e['raw']['measurement_sources'] == old['raw']['measurement_sources']
    assert all(s['fetched_at'] == old['fetched_at'] for s in e['raw']['measurement_sources'])
    assert not e['raw'].get('correction_history')


@pytest.mark.parametrize('read_index', [0, 1])
def test_absent_conflicting_total_is_not_resolved_by_partial_read(tmp_path, monkeypatch, read_index):
    from tests.test_ca_esmr import ROWS
    a = copy.deepcopy(ROWS[1])
    b = {**a, '_id': 900002, 'smr_document_id': 4000001, 'result': 123}
    monkeypatch.setattr(M, 'EVENTS_DIR', tmp_path/'events')
    folder = tmp_path/'snapshot'
    args = ['--snapshot-dir', str(folder)]
    snapshot(folder, [a, b])
    assert M.main(args) == 0
    snapshot(folder, [[a, b][read_index]])
    assert M.main(args) == 0
    e = json.loads((M.EVENTS_DIR/f'{M.SOURCE_ID}.json').read_text())['records'][0]
    assert a in e['raw']['rows'] and b in e['raw']['rows']
    assert e['volume_gal'] is None and e['raw']['volume_note']
    assert e['raw']['discharged']


def test_saved_binding_does_not_depend_on_cache_query_or_narrative(tmp_path, monkeypatch):
    from tests.test_ca_esmr import ROWS
    volume = copy.deepcopy(ROWS[1])
    monkeypatch.setattr(M, 'EVENTS_DIR', tmp_path/'events')
    folder = tmp_path/'snapshot'
    args = ['--snapshot-dir', str(folder)]
    snapshot(folder, [volume])
    assert M.main(args) == 0
    path = M.EVENTS_DIR/f'{M.SOURCE_ID}.json'
    saved = json.loads(path.read_text())
    saved['records'][0]['source_url'] += '?t=1&v=2&ts=3'
    path.write_text(json.dumps(saved))
    corrected = {**volume, 'result': 0, 'comments': 'Corrected monitoring result.',
                 '_id': 900001, 'smr_document_id': 4000000}
    snapshot(folder, [corrected])
    assert M.main(args) == 0
    e = json.loads(path.read_text())['records'][0]
    assert e['event_id'] == saved['records'][0]['event_id']
    assert e['raw']['rows'] == [corrected] and not e['raw']['discharged']
