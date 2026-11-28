"""Trimmed county rows and synthetic revisions exercise evidence semantics."""
import copy
import json
from pathlib import Path
import pytest
from ingest import ca_ventura_beaches as V
from ingest import ca_santa_barbara_beaches as B
from ingest import ca_slo_beaches as S
from ingest import ca_san_mateo_beaches as M
from ingest import ca_county_beach_link as L
FIX = Path(__file__).parent / 'fixtures' / 'ca_central_beaches'
AT, LATER = '2026-11-28T18:00:00Z', '2026-11-29T18:00:00Z'
def doc(name): return json.loads((FIX / name).read_text())
def vrow(): return dict(posted='11/24/2026', removed='*', days='*', beach='Faria County Park', indicator='Ent.', station_id='7000')

def test_ventura_history():
    rows = V.parse((FIX / 'ventura.html').read_text()); rs = V.build(rows, {}, AT, [])
    rain = next(r for r in rs if r['event_type'] == 'rain_advisory')
    assert rain['started_at'] == '2026-11-13T00:00:00-08:00'
    assert rain['ended_at'] == '2026-11-23T00:00:00-08:00' and rain['time_precision'] == 'day'
    sewage = next(r for r in rs if r['raw'].get('sewage_cause'))
    assert sewage['event_type'] == 'beach_closure' and sewage['raw']['cause'] == 'Sewage Release'
    assert sewage['volume_gal'] is None and sewage['reported_at'] is None
    assert any(r['raw'].get('parse_error') for r in rs)
    again = V.build(list(reversed(rows)), {}, LATER, rs)
    assert {r['event_id'] for r in rs} == {r['event_id'] for r in again}
    assert all(r['raw']['_first_seen_at'] == AT for r in again)

def test_ventura_lift_and_point():
    row = vrow(); points = {'7000': dict(lat=34.3273, lon=-119.3976, name='Faria County Park')}
    before = V.build([row], points, AT, []); row['removed'] = '11/28/2026'
    after = V.build([row], points, LATER, before)
    assert len(after) == 1 and after[0]['event_id'] == before[0]['event_id']
    assert after[0]['status'] == 'advisory_lifted' and after[0]['lat'] == 34.3273
    assert after[0]['raw']['coordinate_source_url'] == V.POINTS
    assert after[0]['waterbody_text'] == 'Faria County Park'

def test_sb_status_date_is_not_issue_date():
    rows = B.parse(doc('sb.json'), doc('sb-layer.json')); rs = B.build(rows, AT, [])
    r = next(r for r in rs if r['event_type'] == 'rain_advisory')
    assert r['started_at'] is None and r['ended_at'] is None and r['reported_at'] is None
    assert r['source_updated_at'] == '2026-11-23T00:00:00-08:00'
    assert r['raw']['row']['attributes']['StatusDate'] == 1795424400000
    assert r['lat'] == pytest.approx(34.96691544930781) and 'November 18' in r['raw']['cause']
    assert len(B.build(rows, LATER, rs)) == len(rs)
    rows[0]['status'] = 'OPEN'; old = next(x for x in B.build(rows, LATER, rs) if x['event_id'] == r['event_id'])
    assert old['ended_at'] is None and old['raw']['_unlisted_since'] == LATER

def test_slo_domain_volume_and_unknown_dates():
    d, layer = doc('slo.json'), doc('slo-layer.json'); a = d['features'][0]['attributes']
    a.update(Status='Beach Closed', AdvisoryMessage='Beach Closed', AdvisoryNotes='Approximately 500 gallons of sewage reached Oceano Beach.')
    r = S.build(S.parse(d, layer), AT, [])[0]
    assert r['event_type'] == 'beach_closure' and r['raw']['sewage_cause']
    assert r['volume_gal'] == 500 and r['estimate_flag'] == 'estimated'
    assert 'confirmed sewage release' in r['raw']['cause']
    assert r['started_at'] is None and r['ended_at'] is None and r['published_at'] is None
    assert r['source_updated_at'] is None and r['raw']['layer_updated_at']
    assert r['lat'] is not None and r['lon'] is not None
    a.update(Status='Rain Advisory', AdvisoryMessage='Countywide Rain Advisory')
    assert S.build(S.parse(d, layer), AT, [])[0]['event_type'] == 'rain_advisory'

@pytest.mark.parametrize('module,key', [(B, 'sb'), (S, 'slo')])
def test_arcgis_rejects_truncation_and_unknown_status(module, key):
    d, layer = doc(key+'.json'), doc(key+'-layer.json'); d['exceededTransferLimit'] = True
    with pytest.raises(ValueError): module.parse(d, layer)
    d.pop('exceededTransferLimit'); d['features'][0]['attributes']['Beach_status' if module is B else 'Status'] = 'Unknown new status'
    with pytest.raises(ValueError): module.parse(d, layer)

def test_sm_body_dates_and_disappearance():
    rows, published, sampled = M.parse((FIX / 'sm.html').read_text())
    assert len(rows) == 17 and published == '2026-11-25T00:00:00-08:00' and sampled == '2026-11-23T00:00:00-08:00'
    rs = M.build(rows, published, sampled, {}, AT, [])
    assert all(r['started_at'] is None and r['ended_at'] is None and r['sampled_at'] == sampled for r in rs)
    assert all(r['raw']['county'] == 'San Mateo' for r in rs)
    assert len(M.build(rows, published, sampled, {}, LATER, rs)) == 17
    missing = next(r for r in M.build(rows[1:], published, sampled, {}, LATER, rs) if r['raw'].get('_unlisted_since'))
    assert missing['ended_at'] is None
    with pytest.raises(ValueError): M.parse('<p>Service unavailable</p>')

@pytest.mark.parametrize('module', [V, B, S, M])
def test_down_retains_history(module, tmp_path, monkeypatch):
    from common import write_events, event
    out = tmp_path / 'events.json'; write_events(module.SOURCE_ID, [event(source_id=module.SOURCE_ID, source_record_id='saved', event_type='beach_advisory', raw={'state':'CA'})], path=out)
    before = json.loads(out.read_text())
    monkeypatch.setattr(module, 'fetch', lambda: (_ for _ in ()).throw(ConnectionError('unavailable')))
    assert module.main(['--out', str(out)]) == 1
    after = json.loads(out.read_text())
    assert after['records'] == before['records'] and after['last_ok_at'] == before['last_ok_at'] and after['ok'] is False

def test_ventura_link_and_conflicting_end():
    county = V.build([vrow()], {}, AT, []); state = copy.deepcopy(county[0])
    state.update(source_id=L.BEACHWATCH, event_id='state:one', raw={'advisory':{'County':'Ventura','Station_Name':'7000'}})
    assert L.link([state], county)['duplicates'] == 1 and state['duplicate_of'] == county[0]['event_id']
    state['ended_at'] = L.day('11/27/2026')
    assert L.link([state], county)['duplicates'] == 0 and state['raw']['related_record']
    state['event_type'] = 'sso'
    assert L.link([state], county)['duplicates'] == 0

def test_ventura_collisions_are_order_independent_and_station_conflicts_unplaced():
    a = vrow(); b = dict(a, beach='Second beach')
    first = V.build([a,b], {}, AT, []); second = V.build([b,a], {}, AT, [])
    assert {r['outfall_name']:r['event_id'] for r in first} == {r['outfall_name']:r['event_id'] for r in second}
    r = V.build([dict(a,station_id='36000',beach='Kiddie Beach')], {'36000':dict(name='Hobie Beach',lat=34.1,lon=-119.2)}, AT, [])[0]
    assert r['lat'] is None and r['raw']['coordinate_conflict']


def test_ventura_reason_can_be_in_beach_column_or_indicator():
    r = V.build([dict(vrow(),beach='All Ventura County Beaches',indicator='Rainfall Advisory',station_id='')], {}, AT, [])[0]
    assert r['event_type'] == 'rain_advisory'
    r = V.build([dict(vrow(),beach='Sewage Release Advisory',indicator='',station_id='*')], {}, AT, [])[0]
    assert r['event_type'] == 'beach_closure' and r['raw']['sewage_cause']


def test_snapshot_link_contains_observations_and_requires_same_county_and_point():
    rs = B.build(B.parse(doc('sb.json'),doc('sb-layer.json')),AT,[]); r=rs[0]
    other=copy.deepcopy(r);other.update(source_id=L.BEACHWATCH,event_id='state:rain',started_at=L.day('11/18/2026'),ended_at=L.day('11/30/2026'),raw={'advisory':{'County':'Santa Barbara','Beach_Name':r['outfall_name']}})
    assert L.link([other], rs)['snapshot_duplicates']==1 and r['duplicate_of']=='state:rain'
    other['lon'] += .01
    assert L.link([other], rs)['snapshot_related']==1 and r['duplicate_of'] is None
    other['raw']['advisory']['County']='Ventura'
    assert not L.link([other],rs) and 'related_record' not in r['raw']


def test_slo_observation_window_is_labelled_and_source_dates_stay_null():
    from build import status
    from datetime import datetime
    rules=status.load_rules()
    if S.SOURCE_ID not in rules['beach_reason']['sources']:
        pytest.skip('shared patch tested in a temporary copy')
    d=doc('slo.json');d['features'][0]['attributes'].update(Status='Beach Closed',AdvisoryMessage='Beach Closed')
    r=S.build(S.parse(d,doc('slo-layer.json')),AT,[])[0]
    ivs=status.event_intervals(r,'CA',datetime.fromisoformat(LATER.replace('Z','+00:00')),rules=rules)
    assert ivs and ivs[0]['start']==datetime.fromisoformat(AT.replace('Z','+00:00'))
    assert r['started_at'] is None and r['published_at'] is None
    assert 'observation' in ivs[0]['rule_applied']['rationale'].lower()

def test_ventura_same_station_dates_with_close_published_points_is_one_action():
    county=V.build([vrow()],{'7000':dict(lat=34.3273,lon=-119.3976,name='Faria County Park')},AT,[])
    state=copy.deepcopy(county[0]); state.update(source_id=L.BEACHWATCH,event_id='state:point',lat=34.3274,raw={'advisory':{'County':'Ventura','Station_Name':'7000'}})
    assert L.link([state],county)['duplicates']==1
    assert state['raw']['_coordinate_comparison']['computed_by']=='DirtyWaterWatch'
    assert state['raw']['_coordinate_comparison']['distance_m']>0
    assert state['lat']==34.3274 and county[0]['lat']==34.3273
    state['lat']=34.4
    assert L.link([state],county)['duplicates']==0 and state['raw']['related_record']

def test_ventura_source_legend_ratio_is_a_bacteria_reason_and_star_is_not_a_reason():
    from build import status,beach_reason
    rules=status.load_rules()
    if V.SOURCE_ID not in rules['beach_reason']['sources']:
        pytest.skip('shared patch tested in a temporary copy')
    row=dict(vrow(),indicator='Ratio')
    r=V.build([row],{},AT,[])[0]
    assert beach_reason.judge(r,rules)['stated']
    row.update(beach='Sewage Release Advisory',indicator='*',station_id='*')
    r=V.build([row],{},AT,[])[0]
    assert r['raw']['cause']=='Sewage Release Advisory' and beach_reason.judge(r,rules)['stated']

def test_sm_observation_ids_are_path_safe_and_keep_county_names():
    rows,published,sampled=M.parse((FIX/'sm.html').read_text())
    rs=M.build(rows,published,sampled,{},AT,[])
    assert all(not any(ch in r['event_id'] for ch in ' #()/') for r in rs)
    assert any(r['outfall_name']=='Linda Mar #5 (Linda Mar Blvd.)' for r in rs)
