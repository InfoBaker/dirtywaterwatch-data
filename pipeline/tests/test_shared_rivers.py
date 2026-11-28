"""Cross-bank attribution is local, preserves provenance and uses measured widths."""
import copy
import json
from datetime import UTC, datetime
import pytest
from build import status as S
from common import event


def water(slug, state, x, y0=39.8, y1=40.1):
    return {"slug": slug, "name": "Delaware River", "state": state, "kind": "river",
            "bbox": [x, y0, x, y1], "geometry": {"type": "LineString", "coordinates": [[x,y0],[x,y1]]}}

@pytest.fixture
def setup(monkeypatch):
    from build import shared_rivers as B
    waters = {s: water(s, st, x, a, b) for s,st,x,a,b in [
        ('delaware-river-nj','NJ',-75.0,39.8,40.1),('delaware-river-pa','PA',-75.01,39.8,40.1),
        ('delaware-river-ny','NY',-75.0,41,42),('delaware-river-ks','KS',-95.0,39.8,40.1)]}
    group = {"id":"delaware", "enabled":True,"members":list(waters)[:3],
             "widths":[{"lon":-75.0,"lat":40.0,"width_m":1200}],
             "width_search_m":2000,"geometry_tolerance_m":34}
    monkeypatch.setattr(B, 'load_groups', lambda: [group])
    S._GEOM_CACHE.clear(); S._REACH_WATERS.clear()
    return B, waters, group


def test_facing_is_local_and_excludes_namesake(setup):
    B,w,g=setup
    hits=B.SharedRivers(w).facing('delaware-river-nj', -75,40)
    assert [x['water_slug'] for x in hits]==['delaware-river-pa']
    assert 800 < hits[0]['distance_m'] < 900
    assert hits[0]['width_m']==1200


def test_missing_width_far_point_and_disabled_do_not_spread(setup):
    B,w,g=setup
    assert B.SharedRivers(w).facing('delaware-river-nj',-75,39.8)==[]
    g['widths'][0]['width_m']=500
    assert B.SharedRivers(w).facing('delaware-river-nj',-75,40)==[]
    g['enabled']=False
    assert B.SharedRivers(w).facing('delaware-river-nj',-75,40)==[]


def test_report_point_and_outfall_keep_state_and_source(setup):
    B,w,g=setup
    e=event(source_id='nj-test',source_record_id='1',event_type='cso',status='ended',
            npdes_permit='NJ0000001',outfall_id='001',water_slugs=['delaware-river-nj'])
    original=copy.deepcopy(e)
    row={'npdes_permit':'NJ0000001','outfall':'001','water_slug':'delaware-river-nj','lat':40,'lon':-75}
    p={'water_slugs':['delaware-river-nj'],'unknown_slugs':[]}
    out=B.SharedRivers(w,[row]).place(e,p)
    assert out['water_slugs']==['delaware-river-nj','delaware-river-pa']
    assert out['shared_river'][0]['point_basis']=='outfall_registry'
    assert e==original and p['water_slugs']==['delaware-river-nj']
    e.update(lat=40,lon=-75,outfall_id=None)
    assert B.SharedRivers(w).place(e,p)['shared_river'][0]['point_basis']=='report_point'
    assert B.SharedRivers(w).place(original,p)==p  # no point and no registry match


def test_status_lists_counts_and_attaches_reach_without_changing_window(setup,tmp_path):
    B,w,g=setup
    e=event(source_id='nj-test',source_record_id='1',event_type='cso',status='ended',
            npdes_permit='NJ0000001',outfall_id='001',water_slugs=['delaware-river-nj'],lat=40,lon=-75,
            started_at='2026-11-27T01:00:00Z',ended_at='2026-11-27T02:00:00Z')
    (tmp_path/'nj-test.json').write_text(json.dumps({'source_id':'nj-test','ok':True,'records':[e]}))
    from build import reaches as R
    sg=R.segment(1,{'gnis_name':'Delaware River','tidal':1},[[-75,40],[-75,39.99]],0,1,True)
    r={'key':'NJ0000001-001','permit':'NJ0000001','outfall':'001','water_slug':'delaware-river-nj',
       'lat':40,'lon':-75,'segments':[sg],'length_km':1,'river':'Delaware River','cut_reason':'cap_km'}
    rules=copy.deepcopy(S.load_rules());rules['rain_likely']['enabled']=False
    rules['red']['by_state'].update(NJ={"hours":48},PA={"hours":0})
    st,_=S.build(now=datetime(2026,11,28,tzinfo=UTC),write=False,events_dir=tmp_path,waters=w,
                outfalls=[],registry={},reaches={r['key']:r},flows=({},{}),rules=rules,
                discharger_towns={},discharger_waters={},placement_cache=False)
    assert st['placements'][e['event_id']]['water_slugs']==['delaware-river-nj','delaware-river-pa']
    for slug in ['delaware-river-pa','delaware-river-nj']:
        assert e['event_id'] in st['waters'][slug]['events']
        assert r['key'] in st['waters'][slug]['reaches']
        assert st['waters'][slug]['status']=='red'
    assert S.event_state(e)=='NJ'


def test_unmodeled_report_keeps_origin_window(setup,tmp_path):
    B,w,g=setup
    e=event(source_id='nj-test',source_record_id='2',event_type='cso',status='ended',
            water_slugs=['delaware-river-nj'],lat=40,lon=-75,
            started_at='2026-11-27T01:00:00Z',ended_at='2026-11-27T02:00:00Z')
    (tmp_path/'nj-test.json').write_text(json.dumps({'source_id':'nj-test','ok':True,'records':[e]}))
    rules=copy.deepcopy(S.load_rules());rules['rain_likely']['enabled']=False
    rules['red']['by_state'].update(NJ={'hours':48},PA={'hours':0})
    st,_=S.build(now=datetime(2026,11,28,tzinfo=UTC),write=False,events_dir=tmp_path,waters=w,
                outfalls=[],registry={},reaches={},flows=({},{}),rules=rules,
                discharger_towns={},discharger_waters={},placement_cache=False)
    a,b=st['waters']['delaware-river-nj'],st['waters']['delaware-river-pa']
    assert a['status']==b['status']
    assert b['events']==[e['event_id']]
    assert b['reasons'][0]['rule']==a['reasons'][0]['rule']


def test_no_receiving_water_and_no_release_never_spread(setup):
    B,w,g=setup
    e={'lat':40,'lon':-75}
    for field in ['no_receiving_water','no_release']:
        p={'water_slugs':['delaware-river-nj'],field:True}
        assert B.SharedRivers(w).place(e,p)==p


def test_export_preserves_shared_geometry_evidence(setup):
    from export import build as E
    e=event(source_id='nj-test',source_record_id='3',event_type='cso',status='ended',
            water_slugs=['delaware-river-nj'],lat=40,lon=-75)
    B,w,g=setup
    pl=B.SharedRivers(w).place(e,{'water_slugs':e['water_slugs']})
    from types import SimpleNamespace
    rec=E.public_record(e,pl,SimpleNamespace(note=lambda text,*args:text))
    assert rec['shared_river']==pl['shared_river']
    assert rec['state']=='NJ'


@pytest.mark.parametrize('precision',['month','year'])
def test_coarse_records_are_listed_without_a_stretch_or_colour(setup,tmp_path,precision):
    B,w,g=setup
    e=event(source_id='nj-test',source_record_id=precision,event_type='cso',status='ongoing',
            water_slugs=['delaware-river-nj'],lat=40,lon=-75,time_precision=precision,
            started_at='2026-11-01')
    (tmp_path/'nj-test.json').write_text(json.dumps({'source_id':'nj-test','ok':True,'records':[e]}))
    rules=copy.deepcopy(S.load_rules());rules['rain_likely']['enabled']=False
    st,_=S.build(now=datetime(2026,11,28,tzinfo=UTC),write=False,events_dir=tmp_path,waters=w,
                outfalls=[],registry={},reaches={},flows=({},{}),rules=rules,
                discharger_towns={},discharger_waters={},placement_cache=False)
    assert st['waters']['delaware-river-pa']['status']==('monthly' if precision=='month' else 'grey')
    assert st['waters']['delaware-river-pa']['events']==[e['event_id']]
    assert not st['waters']['delaware-river-pa']['reaches']


def test_membership_switch_does_not_leave_cached_cross_bank_waters(setup):
    B,w,g=setup
    r={'key':'switch-test','water_slug':'delaware-river-nj','segments':[{
        'gnis_name':'Delaware River','comid':1,'coords':[[-75,40],[-75,39.999]]}]}
    assert 'delaware-river-pa' in S.reach_waters(r,w)
    g['enabled']=False
    assert 'delaware-river-pa' not in S.reach_waters(r,w)


def test_disabled_catalogue_excludes_other_rivers_with_the_same_name():
    from build import shared_rivers as B
    members={s for g in B.load_groups() for s in g['members']}
    assert not members & {'delaware-river-ks','hudson-river-ga','saint-croix-river-me',
                         'chattooga-river-lafayette-ga','menominee-river-jamestown-wi'}
    assert [g['id'] for g in B.load_groups() if g['enabled']]==['delaware-river']


@pytest.fixture
def southern_delaware(monkeypatch):
    from pathlib import Path
    from build import shared_rivers as B
    data = json.loads((Path(__file__).parent / 'fixtures/delaware-southern-bank.json').read_text())
    S._GEOM_CACHE.clear()
    S._REACH_WATERS.clear()
    monkeypatch.setattr(B, '_GROUP_CACHE', (None, []))
    return data, B.SharedRivers(data['waters'])


def test_saved_southern_nldi_segment_status_belongs_to_de_not_pa(southern_delaware, tmp_path):
    from build import reaches as R
    data, shared = southern_delaware
    line = data['segment']
    assert line['comid'] == 24903444
    lon, lat = line['coords'][0]
    # Synthetic active notice on real saved geometry; no source dates are inferred.
    e = event(source_id='nj-test', source_record_id='southern-reach', event_type='cso', status='ongoing',
              water_slugs=['delaware-river-nj'], npdes_permit='NJ0000001', outfall_id='001',
              lon=lon, lat=lat, started_at='2026-11-27T01:00:00Z')
    r = {'key':'NJ0000001-001', 'permit':'NJ0000001', 'outfall':'001',
         'water_slug':'delaware-river-nj', 'model':'tidal_outfall', 'lon':lon, 'lat':lat,
         'segments':[R.segment(line['comid'], {'gnis_name':'Delaware River','tidal':1},
                               line['coords'], 0, R.seg_km(line['coords']), True)],
         'cut_reason':'tidal_excursion', 'river':'Delaware River', 'length_km':R.seg_km(line['coords'])}
    found = S.reach_waters(r, data['waters'], shared)
    assert 'delaware-river-pa' not in found
    assert 'delaware-river-de' in found
    assert S.reach_waters(r, data['waters'], shared) == found
    (tmp_path/'nj-test.json').write_text(json.dumps({'source_id':'nj-test','ok':True,'records':[e]}))
    rules = copy.deepcopy(S.load_rules())
    rules['rain_likely']['enabled'] = False
    st, _ = S.build(now=datetime(2026,11,28,tzinfo=UTC), write=False, events_dir=tmp_path,
                    waters=data['waters'], outfalls=[], registry={}, reaches={r['key']:r}, flows=({},{}),
                    rules=rules, discharger_towns={}, discharger_waters={}, placement_cache=False)
    assert e['event_id'] in st['waters']['delaware-river-de']['events']
    assert r['key'] in st['waters']['delaware-river-de']['reaches']
    assert st['waters']['delaware-river-de']['status'] == 'red'
    pa = st['waters'].get('delaware-river-pa', {})
    assert e['event_id'] not in pa.get('events', [])
    assert r['key'] not in pa.get('reaches', [])
    assert pa.get('status', 'grey') == 'grey'
    assert e['event_id'] == 'nj-test:southern-reach' and e['ended_at'] is None


@pytest.mark.parametrize('permit', ['NJ0024023', 'NJ0021598', 'NJ0024635'])
def test_saved_southern_outlet_and_reciprocal_de_geometry_have_width_coverage(southern_delaware, permit):
    from shapely.geometry import Point
    from shapely.ops import nearest_points
    data, shared = southern_delaware
    outlet = next(o for o in data['outfalls'] if o['npdes_permit'] == permit)
    assert outlet['outfall'] == '001'
    hits = shared.facing(outlet['water_slug'], outlet['lon'], outlet['lat'])
    assert {h['water_slug'] for h in hits} == {'delaware-river-de'}
    # Reciprocal point comes from the saved DE geometry, not a hand-placed coordinate.
    point = nearest_points(S.water_geometry('delaware-river-de',data['waters']),
                           Point(outlet['lon'],outlet['lat']))[0]
    hits = shared.facing('delaware-river-de', point.x, point.y)
    assert {h['water_slug'] for h in hits} == {'delaware-river-nj'}
