"""Direct tidal outfalls: two branches, observed-source length rule, no travel time."""
import copy
from datetime import UTC, datetime
import pytest
from build import reaches as R


def network():
    # Source coordinates in this unit fixture are synthetic, never published.
    lines=[{'comid':1,'coords':[[-75,40.02],[-75,40]]},
           {'comid':2,'coords':[[-75,40],[-75,39.98]]},
           {'comid':3,'coords':[[-75,39.98],[-75,39.96]]}]
    attrs={i:{'comid':i,'hydroseq':400-i*100,'gnis_name':'Delaware River','tidal':1,
              'wbareacomid':1,'wbarea_ftype':460,'fcode':55800} for i in [1,2,3]}
    return lines,attrs


def test_integrates_complete_signed_excursions_and_excludes_partial_cycles():
    from build import tidal_outfalls as T
    rows=[{'Time':f'2026-11-01 {h:02d}:00','Velocity_Major':v} for h,v in enumerate([50,0,100,0,-200,0,50])]
    r=T.excursions(rows)
    assert [x['direction'] for x in r]==['flood','ebb']
    assert [x['km'] for x in r]==pytest.approx([3.6,7.2])
    assert r[0]['start']=='2026-11-01T01:00:00+00:00'


def test_branches_start_at_outfall_and_each_obeys_cap():
    from build import tidal_outfalls as T
    lines,attrs=network()
    r=T.branches(lines[1:],lines[:2],attrs,2,-75,39.99,1.5,40)
    assert len(r['stops'])==2
    assert {s['direction'] for s in r['segments']}=={'upstream','downstream'}
    assert all(s['tidal_river'] for s in r['segments'])
    for direction in ['upstream','downstream']:
        segs=[s for s in r['segments'] if s['direction']==direction]
        assert segs[0]['coords'][0]==[-75,39.99]
        assert segs[-1]['km_end']==pytest.approx(1.5,abs=.001)
    assert r['length_km']==pytest.approx(3.0)
    assert all(b['hours_typical'] is None for b in R.travel(r['segments'],1))


@pytest.mark.parametrize('change,reason',[({'wbarea_ftype':390},'lake_or_reservoir'),
    ({'wbarea_ftype':436},'lake_or_reservoir'),({'wbarea_ftype':493},'estuary'),
    ({'fcode':56600},'estuary'),({'wbarea_ftype':466},'tidal_water'),
    ({'tidal':0},'head_of_tide'),({'tidal':None},'attributes unavailable')])
def test_stop_rules_on_both_branches(change,reason):
    from build import tidal_outfalls as T
    lines,attrs=network();attrs[1].update(change);attrs[3].update(change)
    r=T.branches(lines[1:],lines[:2],attrs,2,-75,39.99,10,40)
    assert {s['cut_reason'] for s in r['stops']}=={reason}
    assert {s['comid'] for s in r['segments']}=={2}


def test_rule_scope_and_cache_reversal(monkeypatch,tmp_path):
    from build import tidal_outfalls as T
    rules={'reach':{'tidal_outfalls':{'enabled':True,'rivers':[{'id':'delaware','members':['delaware-river-nj'],
                                                             'each_way_km':2,'version':1}]}}}
    assert T.entry({'water_slug':'delaware-river-nj'},rules)['each_way_km']==2
    assert T.entry({'water_slug':'delaware-river-ks'},rules) is None
    old={'key':'NJ-001','water_slug':'delaware-river-nj','segments':[],'cut_reason':'tidal_at_outfall','length_km':0}
    record={**old,'model':'tidal_outfall','segments':[{'coords':[[0,0],[1,1]]}],
            'tidal_outfall':T.entry(old,rules),'tidal_outfall_off':old}
    assert T.read_record(record,{'reach':{}})==old
    assert T.read_record(record,rules)==record
    monkeypatch.setattr(R,'load_rules',lambda:rules)
    assert R.tidal_due(old,True,datetime.now(UTC))
    assert not R.tidal_due(record,True,datetime.now(UTC))


def test_upstream_cache_and_rate_reserve(monkeypatch,tmp_path):
    from build import tidal_outfalls as T
    monkeypatch.setattr(T,'NAV_DIR',tmp_path)
    calls=[]
    monkeypatch.setattr(R,'nldi_get',lambda url:calls.append(url) or {'features':[{'id':2,'geometry':{'type':'LineString','coordinates':[[-75,40],[-75,39.98]]}}]})
    monkeypatch.setitem(R.MODE,'walk',False);monkeypatch.setitem(R.RATE,'nav_remaining',500)
    assert T.upstream(2,5)==T.upstream(2,5)
    assert len(calls)==1 and '/navigation/UM/' in calls[0]
    monkeypatch.setitem(R.RATE,'nav_remaining',10)
    with pytest.raises(R.RateLimited):T.upstream(3,5)
    assert len(calls)==1


def test_export_describes_both_directions_and_both_stops():
    from build import tidal_outfalls as T
    from export import build as E
    lines,attrs=network();r=T.branches(lines[1:],lines[:2],attrs,2,-75,39.99,1.5,40)
    p=E.tidal_path_props(r)
    assert p['model']=='tidal_outfall'
    assert len(p['stops'])==2
    assert 'tidal' in p['line_text'].lower()
    assert 'upstream' in p['stops'][0]['label'].lower()
    assert 'downstream' in p['stops'][1]['label'].lower()


def test_cache_is_not_written_when_rate_limited(monkeypatch,tmp_path):
    from build import tidal_outfalls as T
    monkeypatch.setattr(T,'NAV_DIR',tmp_path)
    monkeypatch.setitem(R.MODE,'walk',False);monkeypatch.setitem(R.RATE,'nav_remaining',500)
    def denied(url):raise R.RateLimited('429')
    monkeypatch.setattr(R,'nldi_get',denied)
    with pytest.raises(R.RateLimited):T.upstream(99,5)
    assert not list(tmp_path.iterdir())


def test_real_noaa_philadelphia_peak_cycle():
    import json
    from pathlib import Path
    from build import tidal_outfalls as T
    rows=json.loads((Path(__file__).parent/'fixtures/noaa-delaware-current-predictions.json').read_text())['current_predictions']['cp']
    cycles=T.excursions(rows)
    assert max(x['km'] for x in cycles)==pytest.approx(22.73956409,abs=1e-7)
    assert max(cycles,key=lambda x:x['km'])['direction']=='ebb'


def test_nonchannel_direct_outfall_stays_unmodeled(monkeypatch):
    from build import tidal_outfalls as T
    monkeypatch.setattr(T,'upstream',lambda *args:pytest.fail('must not navigate an estuary'))
    o={'lat':40,'lon':-75};rec={'start_comid':2,'cut_reason':'tidal_at_outfall'}
    for a in [{'tidal':1,'wbareacomid':1,'wbarea_ftype':493}, {'tidal':1,'fcode':56600},
              {'tidal':1,'wbareacomid':1,'wbarea_ftype':None}]:
        assert T.trace(o,rec,[],{2:a},40,{'each_way_km':23})==rec


def test_excluded_tidal_start_does_not_remain_due_forever(monkeypatch):
    from build import tidal_outfalls as T
    rule={'id':'delaware','members':['delaware-river-nj'],'each_way_km':23}
    rules={'reach':{'tidal_outfalls':{'enabled':True,'rivers':[rule]}}}
    d={'water_slug':'delaware-river-nj','cut_reason':'tidal_at_outfall','tidal_outfall_checked':rule}
    assert not T.due(d,rules)


def test_unknown_upstream_attributes_stop_after_known_start_in_nldi_order():
    from build import tidal_outfalls as T
    lines,attrs=network();attrs.pop(1)
    r=T.branches(lines[1:],list(reversed(lines[:2])),attrs,2,-75,39.99,10,40)
    arm=[s for s in r['segments'] if s['direction']=='upstream']
    assert len(arm)==1 and arm[0]['comid']==2
    assert r['stops'][0]['cut_reason']=='attributes unavailable'


def test_active_export_has_two_stops_and_no_arrival_times():
    from build import tidal_outfalls as T
    from export import build as E
    lines,attrs=network();r=T.branches(lines[1:],lines[:2],attrs,2,-75,39.99,1.5,40)
    r.update(key='NJ0000001-001',permit='NJ0000001',outfall='001',water_slug='delaware-river-nj')
    bands=[{'hours_typical':None,'hours_fast':None,'hours_leading_edge':None,
            'reached_fast':None,'reached_typical':None} for _ in r['segments']]
    st={'reach_events_active':[{'reach':r['key'],'event_id':'nj-test:1','status':'yellow','rule':'yellow.default_hours',
                               'short':'Caution','hours_since_start':10,'segments':bands}],
        'reaches':{r['key']:{'status':'yellow','water_slug':'delaware-river-nj'}},
        'waters':{'delaware-river-nj':{'reaches':[r['key']]},'delaware-river-pa':{'reaches':[r['key']]}}}
    features,paths=E.reach_features(st,{}, {r['key']:r})
    stops=[f for f in features if f['properties']['feature']=='stop']
    segs=[f for f in features if f['properties']['feature']=='segment']
    assert len(stops)==2 and len(paths[0]['properties']['stops'])==2
    assert {s['properties']['direction'] for s in segs}=={'upstream','downstream'}
    assert all(s['properties']['arrival_hours_typical'] is None for s in segs)
    assert paths[0]['id']==r['key']
    assert paths[0]['properties']['waters']==['delaware-river-nj','delaware-river-pa']


def test_trace_driver_enables_only_listed_river_and_keeps_key(monkeypatch):
    from build import tidal_outfalls as T
    lines,attrs=network()
    rule={'id':'delaware','name':'Delaware River','members':['delaware-river-nj'],'each_way_km':1.5}
    rules={'reach':{'tidal_outfalls':{'enabled':True,'rivers':[rule]},'tidal_river':{'enabled':True}}}
    monkeypatch.setattr(R,'load_rules',lambda:rules)
    monkeypatch.setitem(R.MODE,'walk',False)
    def start(o,rec,*args):rec['start_comid']=2;return lines[1:]
    monkeypatch.setattr(R,'_start_nldi',start)
    monkeypatch.setattr(R,'fetch_attrs',lambda ids:{i:attrs[i] for i in ids})
    calls=[]
    monkeypatch.setattr(T,'upstream',lambda *args:calls.append(args) or lines[:2])
    o={'key':'NJ0000001-001','permit':'NJ0000001','outfall':'001','lat':39.99,'lon':-75,'water_slug':'delaware-river-nj'}
    r=R.trace(o,40)
    assert r['key']==o['key'] and r['model']=='tidal_outfall' and len(r['stops'])==2
    assert T.read_record(r,{'reach':{}})['cut_reason']=='tidal_at_outfall'
    other=R.trace({**o,'water_slug':'delaware-river-ks'},40)
    assert other['cut_reason']=='tidal_at_outfall' and len(calls)==1


def test_tidal_reach_does_not_alias_a_tributary_outlet_with_same_number():
    from build import status as S
    r={'key':'PA0026689-008','model':'tidal_outfall','water_slug':'delaware-river-pa',
       'lat':39.977222,'lon':-75.103333}
    e={'event_id':'pa-phila-csocast:test','npdes_permit':'PA0026689','outfall_id':'T_08',
       'lat':40.0284406,'lon':-75.11260212}
    index={S.reach_lookup_key(e):r}
    assert S.event_reaches(e,{'water_slugs':['tacony-creek-pa']},index)==[]
    # Even when the text names the same river, a distant report point must use its own trace.
    point={**r,'key':'pt-source','lat':e['lat'],'lon':e['lon']}
    index[('event',e['event_id'])]=point
    assert S.event_reaches(e,{'water_slugs':['delaware-river-pa']},index)==[(point,None)]


def test_unnamed_outlet_order_uses_downstream_arm_only():
    from build import tidal_outfalls as T
    from build import status as S
    lines,attrs=network()
    a=T.branches(lines[1:],lines[:2],attrs,2,-75,39.995,5,40)
    b=T.branches(lines[1:],lines[:2],attrs,2,-75,39.985,5,40)
    a['key']='upper';b['key']='lower'
    assert S.most_upstream([b,a]) is a
    assert {s['direction'] for s in a['segments']}=={'upstream','downstream'}


@pytest.mark.parametrize('missing', ['upstream_row', 'upstream_tidal', 'upstream_area_type', 'downstream_row', 'start_row', 'start_tidal', 'start_area_type', 'start_name'])
def test_partial_attribute_refresh_preserves_saved_reach_and_retries(monkeypatch, tmp_path, missing):
    from datetime import timedelta
    from build import tidal_outfalls as T
    lines, attrs = network()
    rule = {'id':'delaware','name':'Delaware River','members':['delaware-river-nj'],'each_way_km':10}
    rules = {'reach':{'tidal_outfalls':{'enabled':True,'rivers':[rule]},'tidal_river':{'enabled':True}}}
    monkeypatch.setattr(R, 'load_rules', lambda:rules)
    monkeypatch.setattr(R, 'REACH_DIR', tmp_path)
    monkeypatch.setitem(R.MODE, 'walk', False)
    def start(o, rec, *args):
        rec['start_comid'] = 2
        return lines[1:]
    monkeypatch.setattr(R, '_start_nldi', start)
    monkeypatch.setattr(R, 'fetch_attrs', lambda ids:{i:attrs[i] for i in ids if i in attrs})
    monkeypatch.setattr(T, 'upstream', lambda *args:list(reversed(lines[:2])))
    o = {'key':'NJ0000001-001','permit':'NJ0000001','outfall':'001', 'lat':39.99,'lon':-75,
         'water_slug':'delaware-river-nj'}
    saved = R.trace(o, 40)
    assert len(saved['segments']) == 4 and saved['length_km'] == pytest.approx(6.672, abs=.001)
    R.write_json(tmp_path / f"{o['key']}.json", saved)
    monkeypatch.setattr(R, 'load_reaches', lambda:{o['key']:R.read_json(tmp_path / f"{o['key']}.json")})
    if missing == 'upstream_row':
        attrs.pop(1)
    elif missing == 'upstream_tidal':
        attrs[1]['tidal'] = None
    elif missing == 'upstream_area_type':
        attrs[1]['wbarea_ftype'] = None
    elif missing == 'downstream_row':
        attrs.pop(3)
    elif missing == 'start_row':
        attrs.pop(2)
    elif missing == 'start_tidal':
        attrs[2]['tidal'] = None
    elif missing == 'start_name':
        attrs[2].pop('gnis_name')
    else:
        attrs[2]['wbarea_ftype'] = None
    _, cached = R.run_traces([o], 40, R.Budget(0,0), force=True, log=lambda msg:None)
    after = cached[o['key']]
    assert after['segments'] == saved['segments']
    for field in ['key','water_slug','stops','length_km','tidal_outfall','tidal_outfall_off','fetched_at']:
        assert after[field] == saved[field]
    assert 'attributes unavailable' in after['last_attempt']['error']
    attempt = datetime.fromisoformat(after['last_attempt']['at'].replace('Z','+00:00'))
    assert R.plan([o], cached, attempt + timedelta(hours=1), True)[0] == []
    assert R.plan([o], cached, attempt + timedelta(days=1, seconds=1), True)[0] == [o]
    assert R.read_json(tmp_path / f"{o['key']}.json") == after
    attrs.clear(); attrs.update(network()[1])
    _, retried = R.run_traces([o],40,R.Budget(0,0),force=True,log=lambda msg:None)
    assert retried[o['key']]['segments'] == saved['segments']
    assert 'last_attempt' not in retried[o['key']]


# ------------------------------------------------------------------ run as a module (python -m build.reaches)

# The refresh runs `python -m build.reaches`: the file is then the module __main__, while tidal_outfalls imports
# build.reaches by its package name. A fresh interpreter, started from pipeline/ as the Makefile starts it, runs the
# module the way -m does (runpy, run_name "__main__"), with the build folder under the test's folder and every
# transport replaced: NLDI's answers carry the rate header the case gives, and upstream-main navigation answers 429.
# When the running module's load_waters call arrives, its inputs are replaced with two candidates: a Delaware River
# outlet (the tidal-outfall rule applies) and an ordinary one after it.
MAIN_RUN = r'''
import json, sys, runpy, warnings
from pathlib import Path
import common
common.BUILD_DIR = Path(sys.argv[1])
remaining = sys.argv[2]
import requests
from export.removals import RemovalList
from build.removal_inputs import ACTIVE
ACTIVE.set(RemovalList([]))                  # no removal list read: this run publishes nothing
from build import status as S
from build import rain_sso
asked = []


class Answer:
    def __init__(self, url):
        self.status_code = 429 if "/navigation/UM/" in url else 200
        self.headers = {"X-RateLimit-Remaining": remaining}

    def json(self):
        return {"features": [{"id": 1, "geometry": {"type": "LineString", "coordinates": [[-75, 40.02], [-75, 40]]}}]}

    def raise_for_status(self):
        pass


def get(self, url, **kw):
    asked.append(url)
    return Answer(url)


requests.Session.get = get
attrs = {1: {"comid": 1, "hydroseq": 300, "gnis_name": "Delaware River", "tidal": 1, "wbareacomid": 1,
             "wbarea_ftype": 460, "fcode": 55800}}
cands = [{"key": "xx0000001-001", "permit": "XX0000001", "outfall": "001", "water_slug": "delaware-river-pa",
          "lat": 40.01, "lon": -75.0, "name": None, "sources": ["test"]},
         {"key": "xx0000002-001", "permit": "XX0000002", "outfall": "001", "water_slug": None,
          "lat": 41.01, "lon": -76.0, "name": None, "sources": ["test"]}]


def inputs():
    G = sys._getframe(1).f_globals          # the running module's own namespace
    G["NLDI_PAUSE_S"] = 0

    def start(o, rec, npdes_id, prev, dist):
        rec.update(method="test", start_comid=1)
        return G["lines_of"](G["nldi_get"](f"{G['NLDI']}/comid/{o['permit']}/navigation/DM/flowlines?distance={dist}"))

    def index(cands, skipped, cached, live, run):
        (common.BUILD_DIR / "run.json").write_text(json.dumps(run))
        return {"counts": {"total": len(cands)}}

    G.update(registry_outfalls=lambda: [], candidate_outfalls=lambda **kw: [dict(c) for c in cands],
             retire_closed=lambda *a: [], retire_stale=lambda *a, **kw: {}, event_points=lambda: [],
             stretch_points=lambda: [], tidal_due_points=lambda *a: [], run_shorelines=lambda *a, **kw: {},
             write_index=index, build_gauges=lambda: {}, _start_nldi=start, _start_walk=start,
             fetch_attrs=lambda comids: {c: attrs[c] for c in comids if c in attrs},
             river_trace=lambda lines, attrs, cap, tidal: {"segments": [], "cut_reason": "tidal_at_outfall",
                                                           "length_km": 0.0, "river": "Delaware River"})
    return {}


S.load_waters = inputs
S.with_outline_areas = lambda waters, shore: waters
S.EVENTS_DIR = common.BUILD_DIR / "no-events"
rain_sso.trace_points = lambda waters: []
sys.argv = ["build.reaches", "--no-flows"]
warnings.simplefilter("ignore", RuntimeWarning)
code = 0
try:
    runpy.run_module("build.reaches", run_name="__main__", alter_sys=True)
except SystemExit as e:
    code = e.code
print("ASKED " + json.dumps(asked))
print("EXIT " + json.dumps(code))
'''


@pytest.mark.parametrize("remaining,reason", [("50", "deferred to preserve the NLDI request reserve"),
                                              ("500", "NLDI 429 for")])
def test_run_as_a_module_stops_tracing_on_the_tidal_outfall_rate_limit(tmp_path, remaining, reason):
    # 50 left: the run's own count is under the reserve, so upstream-main is never asked; 500 left: it is asked
    # and answers 429. Either way RateLimited reaches the handler meant for it and the run's tracing stops there:
    # no failed trace is saved for the Delaware outlet and the next outlet is left for a later run.
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path
    env = {k: v for k, v in os.environ.items()
           if k not in ("WEBSHARE_API", "WEBSHARE_SOCKET", "GITHUB_ACTIONS", "PYTHONPATH")}
    p = subprocess.run([sys.executable, "-B", "-c", MAIN_RUN, str(tmp_path), remaining],
                       cwd=Path(R.__file__).parent.parent, env=env, capture_output=True, text=True, timeout=120)
    out = {ln.split(" ", 1)[0]: json.loads(ln.split(" ", 1)[1]) for ln in p.stdout.splitlines()
           if ln.startswith(("ASKED ", "EXIT "))}
    assert out.get("EXIT") == 0, p.stdout + p.stderr
    um = [u for u in out["ASKED"] if "/navigation/UM/" in u]
    assert len(um) == (0 if remaining == "50" else 1), out["ASKED"]
    assert not any("XX0000002" in u for u in out["ASKED"]), out["ASKED"]
    assert not (tmp_path / "reaches" / "xx0000001-001.json").exists()
    run = json.loads((tmp_path / "run.json").read_text())
    assert run["stopped"].startswith("NLDI rate limit") and reason in run["stopped"], run
    assert run["traced"] == 0 and run["left"] == 2
