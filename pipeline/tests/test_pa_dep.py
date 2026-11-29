"""DEP SSRS precision, scope, revisions, outages and source links."""
import copy
import json
from pathlib import Path
from urllib.parse import parse_qs
import pytest
import common
from build import status as S
from ingest import pa_dep_wms as W, pa_dep_edmr as E, pa_dep_common as C, pa_dep_link as L
FIX = Path(__file__).parent / 'fixtures' / 'pa_dep'
FETCHED = '2026-11-28T20:00:00Z'
def wrows(): return C.csv_rows((FIX/'wms.csv').read_bytes(),W.REQUIRED)
def erows(): return C.csv_rows((FIX/'edmr.csv').read_bytes(),E.REQUIRED)
def reg(): return E.outfall_registry(json.loads((FIX/'outfalls.json').read_text()))
def wrecords(): return W.normalize(wrows(),FETCHED,{}, {})
def erecords(rows=None): return E.normalize(erows() if rows is None else rows,FETCHED,{}, {},reg())

def test_wms_precision_revision_and_missing_evidence():
    a=wrecords();r=next(r for r in a if r['source_record_id']=='8266412')
    assert r['npdes_permit']=='PA0025984' and r['event_type']=='bypass'
    assert r['started_at']=='2026-03-07T00:00:00-05:00'
    assert r['time_precision']=='day' and r['raw']['time_zone']=='America/New_York'
    assert r['raw']['source_end_date']=='07/17/2026'
    assert all(r[k] is None for k in ('ended_at','published_at','reported_at','source_updated_at','volume_gal','waterbody_text','lat','lon'))
    assert r['raw']['_placement']=='named_water_only'
    rows=list(reversed(wrows()));rows[0]['RESOLVED_DATE']='11/28/2026'
    rows[0]['VIOLATION_TYPE_DESCRIPTION']+='; public source wording retained'
    b=W.normalize(rows,'2026-11-29T20:00:00Z',{r['event_id']:r for r in a},{})
    assert {r['event_id'] for r in a}=={r['event_id'] for r in b}
    assert all(r['raw']['_first_seen_at']==FETCHED for r in b)
    assert any('public source wording retained' in r['raw']['row']['VIOLATION_TYPE_DESCRIPTION'] for r in b)
    assert next(r for r in a if r['source_record_id']=='8278655')['started_at'].endswith('-04:00')

@pytest.mark.parametrize('code,kind,description,expected',[
 ('92A.47(C)','Industrial Waste','Sanitary sewer overflow (SSO)','sso'),
 ('CSL201','','Unauthorized discharge of sewage to waters','unknown'),
 ('92A.41(A)13B','Sewage Publicly Owned (Muni)','Unauthorized bypass occurred','bypass'),
 ('92A.1(B)','Collection System','Discharge without permit','unknown'),
 ('92A.41(A)13B','Industrial Waste','Unauthorized bypass occurred',None),
 ('92A.41(A)13A','Collection System','Failure to notify anticipated bypass',None),
 ('CSO-NMC5','Collection System','Elimination of dry weather flow',None),
 ('CSL301','Industrial Waste','Industrial waste discharge',None)])
def test_scope(code,kind,description,expected):
    assert W.classify({**wrows()[0],'VIOLATION_TYPE':code,'FACILITY_KIND':kind,'VIOLATION_TYPE_DESCRIPTION':description})==expected

def test_bad_date_missing_permit_preserved():
    row={**wrows()[0],'PERMIT':'','FACILITY':'','PRMRY_FAC_ID':'','VIOLATION_DATE':'bad'}
    r=W.normalize([row],FETCHED,{}, {})[0]
    assert r['npdes_permit'] is None and r['discharger_name'] is None
    assert r['started_at'] is None and r['parse_error'] and r['event_type']=='unknown'

def test_months_group_statistics_and_never_use_plant_coords_or_period_end():
    records=erecords();assert len(records)==3  # exclude mixed CSO/DSW plant
    st=next(r for r in records if r['npdes_permit']=='PA0025224')
    assert st['source_record_id']=='PA0025224-002-2026-10'
    assert st['time_precision']=='month' and st['ended_at'] is None and st['started_at'] is None
    assert st['sampled_at']=='2026-10-01T00:00:00-04:00'
    assert st['reported_at']=='2026-11-24T00:00:00-05:00'
    assert st['raw']['duration_text']=='1 hours (Total Monthly)'
    assert st['volume_gal'] is None and len(st['raw']['rows'])==12
    assert st['raw']['monitoring_only'] is True
    assert st['waterbody_text']=='Unnamed Trib To Mill Creek' and st['raw']['water_basis']
    assert st['coord_source']=='outfall_layer' and st['lat']!=float(st['raw']['rows'][0]['Latitude'])
    assert S.monthly_mark(st)['discharged'] is True
    assert {r['event_id'] for r in records}=={r['event_id'] for r in erecords(list(reversed(erows())))}

def test_zero_yes_conflict_and_no_discharge():
    records=erecords();t=next(r for r in records if r['npdes_permit']=='PA0027006')
    assert t['volume_gal']==0 and '00 gal' in t['volume_text']
    assert t['raw']['discharged'] is True and t['raw']['conflicts']
    assert S.monthly_mark(t)['discharged'] is True
    n=next(r for r in records if r['npdes_permit']=='PA0026042')
    assert n['raw']['discharged'] is False and S.monthly_mark(n) is None

def test_monthly_revisions_and_unknown_codes():
    rows=[r for r in erows() if r['Permit_Number']=='PA0027006'];a=erecords(rows)[0]
    rows[0]['DMR_Value']='GG';b=erecords(rows)[0]
    assert a['event_id']==b['event_id'] and b['volume_gal'] is None
    assert b['raw']['rows'][0]['DMR_Value']=='GG'
    rows[0]['Units']='MGD';rows[0]['DMR_Value']='2.5'
    assert erecords(rows)[0]['volume_gal'] is None

def test_schema_truncation_and_identity_collision():
    for text in (b'<html>error</html>',b'VIOLATION_ID,PERMIT\n1',b''):
        with pytest.raises(ValueError): C.csv_rows(text,W.REQUIRED)
    row=wrows()[0]
    with pytest.raises(ValueError): W.normalize([row,{**row,'PERMIT':'PA9999999'}],FETCHED,{}, {})

def test_query_scope():
    q=parse_qs(W.report_url(2026).split('?',1)[1])
    assert q['P_INSP_CATEGORY:isnull']==['true'] and len(q['P_PF_KIND'])==17 and len(q['P_PF_STATUS'])==13
    assert set(E.REGIONS)=={'155','162','181','580','196','229'}
    q=parse_qs(E.report_url(2026,'162').split('?',1)[1])
    assert q['P_REGION']==['162'] and 'P_PARAMETER' not in q and 'P_PERMIT' not in q

def echo_for(dep):
    return common.event(source_id='pa-echo-violations',source_record_id='3687608730',npdes_permit='PA0025984',event_type='bypass',started_at=dep['started_at'],raw={'source_end_date':'07/17/2026','row':{'VIOLATION_CODE':'F036S'}})

def test_echo_links_preserve_times_and_differing_types():
    records=wrecords();dep=next(r for r in records if r['source_record_id']=='8266412');echo=echo_for(dep)
    L.link_records(records,[echo])
    assert dep['duplicate_of']==echo['event_id'] and dep['raw']['_other_source_record']==echo['event_id']
    assert dep['ended_at'] is None
    echo['event_type']='sso';echo['raw']['row']['VIOLATION_CODE']='F024S'
    L.link_records(records,[echo])
    assert dep['duplicate_of'] is None and dep['raw']['possible_matches']==[echo['event_id']]
    L.link_records(records,[])
    assert not dep['duplicate_of'] and not dep['raw'].get('possible_matches')

def test_link_chains_and_ambiguous_inspections():
    dep=next(r for r in wrecords() if r['source_record_id']=='8266412');echo=echo_for(dep)
    utility=common.event(source_id='pa-alcosan',source_record_id='notice',npdes_permit='PA0025984',event_type='bypass',started_at='2026-03-06T18:00:00-05:00')
    echo['duplicate_of']=utility['event_id']
    L.link_records([dep],[echo,utility]);assert dep['duplicate_of']==utility['event_id']
    other=copy.deepcopy(dep);other['event_id']+='other';other['source_record_id']+='other';other['raw']['row']['INSPECTION_ID']='other'
    L.link_records([dep,other],[echo,utility])
    assert dep['duplicate_of'] is None and other['duplicate_of'] is None

@pytest.mark.parametrize('module',[W,E])
def test_outage_and_retention(module,tmp_path,monkeypatch):
    monkeypatch.setattr(common,'EVENTS_DIR',tmp_path);monkeypatch.setattr(module,'EVENTS_DIR',tmp_path)
    records=wrecords() if module is W else erecords();common.write_events(module.SOURCE_ID,records)
    path=tmp_path/(module.SOURCE_ID+'.json');old=json.loads(path.read_text())
    def fail(*a,**kw): raise ValueError('request failed token=secret')
    monkeypatch.setattr(module,'fetch_snapshot',fail)
    assert module.main([])==1
    failed=json.loads(path.read_text())
    assert failed['records']==old['records'] and failed['last_ok_at']==old['last_ok_at'] and not failed['ok']
    assert 'secret' not in failed['error']
    merged=C.retain(records[:1],records,FETCHED)
    assert len(merged)==len(records) and merged[-1]['raw']['_missing_from_source_since']==FETCHED

def test_latest_no_discharge_clears_previous_month_marker():
    positive=next(r for r in erecords() if r['npdes_permit']=='PA0025224')
    no=copy.deepcopy(positive);no['sampled_at']='2026-11-01T00:00:00-04:00';no['raw']['discharged']=False
    latest=E.latest_observations([positive,no])
    assert latest['PA0025224|002']['month']=='2026-11'
    assert latest['PA0025224|002']['discharged'] is False


def test_monthly_values_set_no_incident_intervals():
    from datetime import datetime
    for r in erecords():
        assert S.event_intervals(r,'PA',datetime.fromisoformat(FETCHED.replace('Z','+00:00')))==[]


def test_cross_source_resolution_conflict_and_no_date_never_match():
    dep=next(r for r in wrecords() if r['source_record_id']=='8266412');echo=echo_for(dep)
    echo['raw']['source_end_date']='08/01/2026'
    L.link_records([dep],[echo]);assert dep['duplicate_of'] is None
    dep['started_at']=None;echo['started_at']=None
    L.link_records([dep],[echo]);assert dep['duplicate_of'] is None


def test_partial_fetch_keeps_good_cached_partitions(tmp_path,monkeypatch):
    monkeypatch.setattr(C,'BUILD_DIR',tmp_path)
    monkeypatch.setattr(C,'save_raw',lambda *a:None)
    monkeypatch.setattr(C.time,'sleep',lambda *a:None)
    class Response:
        content=(FIX/'wms.csv').read_bytes()
        def raise_for_status(self): pass
    calls=[]
    def get(url,**kw):
        calls.append(url)
        if url=='bad': raise ValueError('upstream token=secret')
        return Response()
    monkeypatch.setattr(C.requests,'get',get)
    jobs=[('good','good',0),('bad','bad',0),('pending','pending',0)]
    result=C.partitions('test',jobs,W.REQUIRED,lambda x:x,lambda k,r:None,budget=2)
    assert not result['complete'] and len(result['partitions'])==1
    assert result['pending']==['pending'] and 'secret' not in str(result['failures'])
    calls.clear()
    replay=C.partitions('test',jobs,W.REQUIRED,lambda x:x,lambda k,r:None,from_raw=True)
    assert not calls and len(replay['partitions'])==1 and not replay['complete']

def test_registry_missing_status_and_plant_only_tags_are_excluded():
    rows=json.loads((FIX/'outfalls.json').read_text())
    base=rows[0]
    candidates=[{**base,'outfall_status':tag} for tag in (None,'','DSW','CSO|DSW','CLS|CSO')]
    assert E.outfall_registry(candidates)=={}

def test_raw_snapshots_have_partition_names(tmp_path,monkeypatch):
    monkeypatch.setattr(C,'BUILD_DIR',tmp_path/'cache')
    source=tmp_path/'input';source.mkdir()
    for key in ('wms-2024','wms-2025'):
        (source/(key+'.csv')).write_bytes((FIX/'wms.csv').read_bytes())
    names=[];monkeypatch.setattr(C,'save_raw',lambda sid,data,ext:names.append(ext))
    C.partitions('test',[(key,'http://example.test',0) for key in ('wms-2024','wms-2025')],
       W.REQUIRED,lambda x:x,lambda k,r:None,file_dir=source)
    assert names==['wms-2024.csv','wms-2025.csv']


def test_cso_tag_on_plant_record_is_not_an_outfall():
    row=json.loads((FIX/'outfalls.json').read_text())[1]
    assert E.outfall_registry([{**row,'outfall_status':'CSO','outfall_kind':'plant'}])=={}

def test_link_pass_preserves_outage_health_and_fetch_times(tmp_path,monkeypatch):
    dep=next(r for r in wrecords() if r['source_record_id']=='8266412');echo=echo_for(dep)
    doc={'source_id':W.SOURCE_ID,'ok':False,'error':'unavailable','fetched_at':FETCHED,
         'last_ok_at':'2026-11-27T20:00:00Z','records':[dep],'meta':{}}
    path=tmp_path/(W.SOURCE_ID+'.json');path.write_text(json.dumps(doc))
    monkeypatch.setattr(L,'EVENTS_DIR',tmp_path);monkeypatch.setattr(L,'targets',lambda:[echo])
    assert L.main()==0
    updated=json.loads(path.read_text())
    assert all(updated[k]==doc[k] for k in ('ok','error','fetched_at','last_ok_at'))
    assert updated['records'][0]['duplicate_of']==echo['event_id']
    assert updated['records'][0]['fetched_at']==dep['fetched_at']

def test_partition_time_budget_returns_progress_before_feed_cap(tmp_path,monkeypatch):
    monkeypatch.setattr(C,'BUILD_DIR',tmp_path)
    monkeypatch.setattr(C,'save_raw',lambda *a:None)
    monkeypatch.setattr(C.time,'sleep',lambda *a:None)
    ticks=iter([0,0,400]);monkeypatch.setattr(C.time,'monotonic',lambda:next(ticks,400))
    class Response:
        content=(FIX/'wms.csv').read_bytes()
        def raise_for_status(self): pass
    monkeypatch.setattr(C.requests,'get',lambda *a,**k:Response())
    result=C.partitions('test',[('first','url',0),('second','url',0)],W.REQUIRED,lambda x:x,lambda k,r:None)
    assert len(result['partitions'])==1 and result['pending']==['second'] and not result['complete']
