"""Saved agency records across delayed, corrected and degraded refreshes."""
import copy
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import pytest
from common import DATA_DIR, write_events
from build import status as S
from ingest import oh_akron_cso as AK, oh_akron_history as A
from ingest import oh_toledo_cso as T, oh_cso_history as H

F = Path(__file__).parent / 'fixtures' / 'oh_akron_toledo'
NOW = '2026-11-28T20:00:00Z'
AK_BASE = 'https://www.akronwaterwaysrenewed.com/sites/default/files/overflow/pdfs/'
DAILY_URL = AK_BASE + 'BasinsDailyTotals.pdf'
LOG_URL = AK_BASE + 'Basin14.pdf'
TOLEDO_URL = 'https://cdn.toledo.oh.gov/uploads/documents/Public-Utilities/CSO/Combined-Sewer-Overflow-Report-09-05-26.pdf'


def basin_day():
    return next(r for r in A.parse_daily_totals((F / 'akron-BasinsDailyTotals.txt').read_text(), DAILY_URL, NOW)
                if r['raw']['site'] == 'basin14' and r['started_at'] == '2026-01-01')


def test_daily_then_delayed_logs_then_outage_preserves_published_ids(tmp_path):
    path = tmp_path / 'akron.json'
    daily = basin_day()
    H.store_reports(path, {DAILY_URL: [daily]}, NOW)
    first, _ = AK.run(None, NOW, path)
    logs = A.parse_log((F / 'akron-Basin14.txt').read_text(), LOG_URL, NOW)
    H.store_reports(path, {LOG_URL: logs}, NOW)
    second, _ = AK.run(None, NOW, path)
    by_id = {r['event_id']: r for r in second}
    assert {r['event_id'] for r in first} <= by_id.keys()
    linked = by_id[daily['event_id']]
    assert linked['source_record_id'] == daily['source_record_id']
    assert linked['duplicate_of'] in by_id and linked['source_url'] == DAILY_URL
    counted = [r for r in second if not r.get('duplicate_of')]
    assert len(counted) == len(logs)
    assert len(chart_counts(second)[0]) == len(logs)
    assert sum(len(r['raw'].get('daily_reports', [])) for r in counted) == 1
    assert all(r['volume_gal'] is None for r in counted)
    assert all(r['reported_at'] is None for r in second)
    third, _ = AK.run(None, '2026-11-29T20:00:00Z', path)
    assert third == second


@pytest.mark.parametrize('kind', ['akron_daily', 'akron_annual', 'toledo_cso', 'toledo_sso'])
def test_parsed_day_only_rows_get_72_hours_then_unresolved(kind):
    rows = {
        'akron_daily': lambda: [basin_day()],
        'akron_annual': lambda: A.parse_annual((F / 'akron-matrix.pdf').read_bytes(), A.ANNUAL_URL, NOW),
        'toledo_cso': lambda: T.parse_daily((F / 'toledo-daily.txt').read_text(), TOLEDO_URL, NOW),
        'toledo_sso': lambda: T.parse_sso((F / 'toledo-sso.txt').read_text(), T.SSO_URL, NOW),
    }[kind]()
    rules = json.loads((DATA_DIR / 'rules.json').read_text())
    for row in rows:
        assert row['ended_at'] is None and row['reported_at'] is None
        start = datetime.fromisoformat(row['started_at']).replace(tzinfo=ZoneInfo('America/New_York'))
        ivs = S.event_intervals(row, 'OH', datetime.fromisoformat(NOW.replace('Z', '+00:00')), rules=rules)
        assert S.status_at(ivs, start + timedelta(hours=71, minutes=59))[0] == 'yellow'
        assert S.status_at(ivs, start + timedelta(hours=72))[0] == 'unresolved'
        assert ivs[0]['rule'] == 'day_start_caution'


def test_positive_then_explicit_zero_then_outage_keeps_correction(tmp_path):
    path = tmp_path / 'toledo.json'
    text = (F / 'toledo-daily.txt').read_text()
    positive = T.parse_daily(text, TOLEDO_URL, NOW)
    H.store_reports(path, {TOLEDO_URL: positive}, NOW)
    correction = T.parse_daily(text.replace('109', '0').replace('0.4234', '0.0000'), TOLEDO_URL, '2026-11-29T20:00:00Z')
    assert len(correction) == 1
    H.store_reports(path, {TOLEDO_URL: correction}, '2026-11-29T20:00:00Z')
    class Down:
        headers = {}
        def get(self, *args, **kwargs):
            raise T.requests.ConnectionError('offline')
    rows, meta = T.refresh(path, '2026-11-30T20:00:00Z', Down())
    assert meta['errors'] and len(rows) == 1
    row = rows[0]
    assert row['event_id'] == positive[0]['event_id']
    assert row['source_record_id'] == positive[0]['source_record_id']
    assert row['volume_gal'] == 0 and row['raw']['duration_minutes'] == '0'
    assert row['source_url'] == TOLEDO_URL and '0.0000' in row['raw']['source_text']
    assert row['ended_at'] is None and row['reported_at'] is None
    assert S.no_release(row)
    placement = S.Resolver({}, []).resolve(row)
    assert placement['no_release'] and placement['water_slugs'] == []


@pytest.mark.parametrize('degraded', ['omitted_sites', 'missing_geometry', 'transfer_limit'])
def test_full_layer_then_degraded_layer_then_outage_retains_coordinates(tmp_path, degraded):
    path = tmp_path / 'akron.json'
    daily = A.parse_daily_totals((F / 'akron-BasinsDailyTotals.txt').read_text(), DAILY_URL, NOW)
    H.store_reports(path, {DAILY_URL: daily}, NOW)
    full = json.loads((F / 'akron-sites.json').read_text())
    first, _ = AK.run(full, NOW, path)
    coords = {r['event_id']: (r['lat'], r['lon']) for r in first}
    assert coords and all(lat is not None for lat, lon in coords.values())
    partial = copy.deepcopy(full)
    if degraded == 'omitted_sites':
        partial['features'] = partial['features'][:1]
    elif degraded == 'missing_geometry':
        for feature in partial['features']:
            feature.pop('geometry', None)
    else:
        partial['exceededTransferLimit'] = True
    second, meta = AK.run(partial, '2026-11-29T20:00:00Z', path)
    assert {r['event_id']: (r['lat'], r['lon']) for r in second} == coords
    assert meta['poll']['incomplete'] is True
    third, meta = AK.run(None, '2026-11-30T20:00:00Z', path)
    assert {r['event_id']: (r['lat'], r['lon']) for r in third} == coords
    assert meta['poll']['incomplete'] is True


def chart_counts(rows):
    from types import SimpleNamespace
    from build import charts as C
    data = SimpleNamespace(events=rows, superseded={}, effective={}, dropped={}, status={}, waters={}, files={},
        duplicates={r['event_id']: r['duplicate_of'] for r in rows if r.get('duplicate_of')},
        origin=lambda r: ('OH', None), operator_short=lambda r: 'City utility', water_links=lambda r: [])
    buckets, stats, _ = C.gather(data)
    return [r for b in buckets.values() if b.kind == 'state' for r in b.events], stats


def test_zero_correction_contributes_no_chart_discharge():
    text = (F / 'toledo-daily.txt').read_text()
    zero = T.parse_daily(text.replace('109', '0').replace('0.4234', '0.0000'), TOLEDO_URL, NOW)[0]
    counted, stats = chart_counts([zero])
    assert counted == [] and stats['no_release'] == 1
    # Zero volume alone, or a threshold, does not establish zero discharge.
    positive_duration = T.parse_daily(text.replace('0.4234', '0.0000'), TOLEDO_URL, NOW)[0]
    threshold = T.parse_daily(text.replace('109', '0').replace('0.4234', '<0.0005'), TOLEDO_URL, NOW)[0]
    tiny_positive = T.parse_daily(text.replace('109', '0').replace('0.4234', '0.0000001'), TOLEDO_URL, NOW)[0]
    for row in (positive_duration, threshold, tiny_positive):
        assert S.no_release(row) is None
        assert len(chart_counts([row])[0]) == 1


def test_annual_only_positive_then_zero_then_outage(tmp_path, monkeypatch):
    path = tmp_path / 'akron.json'
    content = (F / 'akron-matrix.pdf').read_bytes()
    key = '075:annual:2025-02-13'
    positive = next(r for r in A.parse_annual(content, A.ANNUAL_URL, NOW)
                    if r['source_record_id'] == key)
    assert positive['volume_gal'] == 25200
    H.store_reports(path, {A.ANNUAL_URL: [positive]}, NOW)
    first, _ = AK.run(None, NOW, path)
    assert len(chart_counts(first)[0]) == 1

    # Change precisely the saved matrix's duration/volume cells, then parse again.
    extract = A.matrix_text
    monkeypatch.setattr(A, 'matrix_text', lambda page: extract(page).replace('0.7 0.0252', '0 0'))
    later = '2026-11-29T20:00:00Z'
    correction = next(r for r in A.parse_annual(content, A.ANNUAL_URL, later, include_zero=True)
                      if r['source_record_id'] == key)
    assert correction['raw']['zero_cell'] and correction['volume_gal'] == 0
    H.store_reports(path, {A.ANNUAL_URL: [correction]}, later)
    second, _ = AK.run(None, later, path)
    third, _ = AK.run(None, '2026-11-30T20:00:00Z', path)
    assert second == third and len(second) == 1
    row = second[0]
    assert (row['event_id'], row['source_record_id']) == (positive['event_id'], key)
    assert row['volume_gal'] == 0 and row['raw']['duration_h'] == '0'
    assert row['raw']['source_text'] == correction['raw']['source_text']
    assert row['fetched_at'] == later and row['source_url'] == A.ANNUAL_URL
    assert row['raw']['annual_zero_correction']['page'] == correction['raw']['page']
    assert row['reported_at'] is None and row['ended_at'] is None
    assert S.no_release(row)
    placement = S.Resolver({}, []).resolve(row)
    assert placement['no_release'] and placement['water_slugs'] == []
    assert chart_counts(second)[0] == []
    # Build near the source day so historical colour cannot escape the check by aging out.
    events = tmp_path / 'events'
    write_events(AK.SOURCE_ID, second, path=events / 'akron.json')
    waters = S.load_waters()
    status, history = S.build(events_dir=events, write=False, placement_cache=False,
                             now=datetime.fromisoformat('2025-02-14T20:00:00Z'),
                             waters={'cuyahoga-river-oh': waters['cuyahoga-river-oh']})
    assert status['placements'][row['event_id']]['no_release']
    assert not any(history['intervals'].values())


def test_annual_row_omission_retains_positive_and_unpublished_zero_stays_absent(tmp_path):
    path = tmp_path / 'akron.json'
    rows = A.parse_annual((F / 'akron-matrix.pdf').read_bytes(), A.ANNUAL_URL, NOW, include_zero=True)
    positive = next(r for r in rows if r['source_record_id'] == '075:annual:2025-02-13')
    zero = next(r for r in rows if r['raw']['zero_cell'])
    H.store_reports(path, {A.ANNUAL_URL: [positive, zero]}, NOW)
    first, _ = AK.run(None, NOW, path)
    assert [r['event_id'] for r in first] == [positive['event_id']]
    assert H.store_reports(path, {A.ANNUAL_URL: [zero]}, '2026-11-29T20:00:00Z')
    second, _ = AK.run(None, '2026-11-30T20:00:00Z', path)
    assert second == first and second[0]['volume_gal'] == 25200
