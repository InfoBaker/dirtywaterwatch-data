import copy
import json
import pytest
import requests
from common import read_json, ROOT
from ingest import oh_euclid_cso as E, oh_defiance_cso as D, oh_sandusky_cso as S
from build import oh_cso_links as L
@pytest.fixture(autouse=True)
def no_test_raw_archive(monkeypatch):
 for module in [E,D,S]: monkeypatch.setattr(module,'save_raw',lambda *args:None)

NOW='2026-11-28T20:00:00Z'
EUCLID={'siteNumber':'19644','siteName':'CSO_006','siteNameFull':'6 - Farringdon','dataDate':'2026-11-28T15:00:00','lastEventStartDate':'2026-11-26T19:00:00','lastEventEndDate':'2026-11-26T19:19:00','lastEventTotalVolume':'4763.39188989233','receivingWater':'Lake Erie\r\n','publicAccessArea':'Clarkwood Beach and Royal Acres Beach','dischargeLocation':'Lakeshore Boulevard','alarm':None}
DEFIANCE={'event_id':6681,'start_dt':'2025-03-16 04:10:00','end_dt':'2025-03-16 04:45:00','overflowVolume':0.007724376472954949}
NOTICE='''Notification of CSO Discharge
Initial
Date discharge commenced: 11/26/26
Approximate time discharge 02:30 PM
commenced:
Discharge continuing or ended: continuing
Approximate time discharge
ended:
Stream(s) affected by discharge
Provide the name of all streams
affected by the discharge: Sandusky Bay and Pipe Creek
Discharge Logistics
Discharge can potentially occur from 13 possible discharge
points along the Sandusky Bay waterfront and 1 possible
Location of discharge: discharge point into Pipe Creek.
Public Access Areas potentially Discharge can potentially affect the Sandusky Bay waterfront
affected: from Lions Park to Cedar Point.
Point of Contact
Contact: Director of Engineering Services
'''
ANNUAL='''WET WEATHER CSO SUMMARY DATA BY DATE
Event Date Approximate Start Approximate End Duration Hours Volume MG Cause
30-Mar-25 3/30/2025 2130 3/31/2025 0600 8.5 17.079 Rain 0.86 n/a
18-Jun-25 6/18/2025 0800 6/17/2025 0930 1.5 0.737 Rain 0.38
TOTAL 10 17.816
DRY WEATHER CSO SUMMARY DATA BY DATE
NO DRY WEATHER EVENTS IN 2025
'''

def test_euclid_identity_precision_and_published_fields():
 a=E.parse(EUCLID,NOW); b=E.parse({**EUCLID,'dataDate':'2026-11-28T16:00:00'},NOW)
 assert a['event_id']==b['event_id']
 assert (a['npdes_permit'],a['outfall_id'])==('OH0031062','006')
 assert (a['started_at'],a['ended_at'])==('2026-11-26T19:00:00','2026-11-26T19:19:00')
 assert a['time_precision']=='minute' and a['raw']['time_zone'] is None
 assert a['volume_gal']==float(EUCLID['lastEventTotalVolume'])
 assert a['waterbody_text']=='Lake Erie' and a['water_slugs']==['lake-erie-oh']
 assert a['reported_at'] is None and a['published_at'] is None
 assert a['source_updated_at']==EUCLID['dataDate'] and a['raw']['source']==EUCLID
 assert a['raw'].get('cause') is None
 assert E.parse({**EUCLID,'lastEventEndDate':None},NOW)['ended_at'] is None
 assert E.parse({**EUCLID,'lastEventStartDate':None},NOW) is None

def test_defiance_stable_id_permit_mapping_volume_and_unlabelled_zone():
 a=D.parse(DEFIANCE,200030,NOW); b=D.parse({**DEFIANCE,'overflowVolume':0.1},200030,NOW)
 assert a['event_id']==b['event_id']
 assert (a['npdes_permit'],a['outfall_id'])==('OH0024899','002')
 assert a['waterbody_text']=='Auglaize River'
 assert D.parse(DEFIANCE,200036,NOW)['waterbody_text']=='Maumee River'
 assert a['volume_gal']==pytest.approx(DEFIANCE['overflowVolume']*1000000)
 assert a['raw']['source']==DEFIANCE and a['raw'].get('cause') is None
 assert a['time_precision']=='second' and a['started_at']=='2025-03-16T04:10:00'
 assert a['raw']['time_zone'] is None and a['published_at'] is None
 assert D.parse({**DEFIANCE,'end_dt':None},200030,NOW)['ended_at'] is None
 assert D.parse({**DEFIANCE,'overflowVolume':0},200030,NOW)['volume_gal']==0
 with pytest.raises(ValueError): D.parse(DEFIANCE,100001,NOW)

def test_defiance_ranges_and_published_sites():
 assert D.annual_ranges(2024,2025)==[('2024-01-01 00:00','2024-12-31 23:59'),('2025-01-01 00:00','2025-12-31 23:59')]
 assert D.recent_range(NOW)==('2026-10-29 00:00','2026-11-29 23:59')
 assert set(D.SITES)=={200030,200032,200034,200036,200038,200040,200042,200044}

class Resp:
 def __init__(self,data): self.data=data; self.text=json.dumps(data); self.content=b''
 def raise_for_status(self): pass
 def json(self): return self.data

def test_euclid_retains_history_end_and_failure(tmp_path):
 state=tmp_path/'state.json'; out=tmp_path/'out.json'
 E.run(lambda url:Resp([EUCLID]),NOW,state,out)
 first=read_json(out)['records'][0]
 E.run(lambda url:Resp([{**EUCLID,'lastEventEndDate':None}]),NOW,state,out)
 assert read_json(out)['records'][0]['ended_at']==first['ended_at']
 E.run(lambda url:Resp([{**EUCLID,'lastEventStartDate':'2026-11-28T12:00:00','lastEventEndDate':None}]),NOW,state,out)
 assert len(read_json(out)['records'])==2
 def fail(url): raise requests.ConnectionError('failed')
 E.run(fail,NOW,state,out)
 assert not read_json(out)['ok'] and len(read_json(out)['records'])==2
 E.run(lambda url:Resp([]),NOW,state,out)
 assert not read_json(out)['ok'] and len(read_json(out)['records'])==2

def test_defiance_daily_cache_failure_and_backfill_resume(tmp_path):
 state=tmp_path/'state.json'; out=tmp_path/'out.json'; calls=[]
 def get(url): calls.append(url); return Resp([DEFIANCE])
 assert D.run(get,NOW,state,out,pause=lambda:None)==0
 assert len(calls)==8 and len(read_json(out)['records'])==8
 D.run(get,NOW,state,out,pause=lambda:None)
 assert len(calls)==8
 def fail(url): raise requests.ConnectionError('failed')
 D.run(fail,'2026-11-29T20:00:00Z',state,out,pause=lambda:None)
 assert not read_json(out)['ok'] and len(read_json(out)['records'])==8
 D.run(get,NOW,state,out,years=(2024,2025),pause=lambda:None)
 n=len(calls); assert n==24
 D.run(get,NOW,state,out,years=(2024,2025),pause=lambda:None)
 assert len(calls)==n

def test_sandusky_one_system_notice_not_fourteen_events():
 a=S.parse_notice(NOTICE,'https://example.test/initial.pdf',NOW)
 assert a['started_at']=='2026-11-26T14:30:00' and a['ended_at'] is None
 assert a['status']=='ongoing' and a['time_precision']=='minute'
 assert a['outfall_id'] is None and len(a['raw']['potential_outfalls'])==14
 assert a['waterbody_text']=='Sandusky Bay and Pipe Creek'
 assert a['water_slugs']==['sandusky-bay-oh','pipe-creek-oh']
 assert 'Lions Park to Cedar Point' in a['raw']['public_access_areas']
 assert a['volume_gal'] is None
 assert a['event_id']==S.parse_notice(NOTICE.replace('Initial','Supplemental'),'https://example.test/update.pdf',NOW)['event_id']

def test_sandusky_published_end_volume_and_cause():
 text=NOTICE.replace('continuing\n','ended\n').replace('Approximate time discharge\nended:','Approximate time discharge\nended: 11/27/26 03:00 AM')+'\nVolume: 2.5 MG\nCause: Rain\n'
 a=S.parse_notice(text,'https://example.test/end.pdf',NOW)
 assert a['ended_at']=='2026-11-27T03:00:00' and a['status']=='ended'
 assert a['volume_gal']==2500000 and a['raw']['cause']=='Rain'

def test_sandusky_annual_bad_published_end_retained_and_flagged():
 rows=S.parse_annual(ANNUAL,'https://example.test/annual.pdf',NOW)
 assert len(rows)==2 and rows[0]['volume_gal']==17079000
 assert rows[0]['raw']['cause']=='Rain' and rows[0]['raw']['duration_hours']==8.5
 assert rows[1]['ended_at']=='2025-06-17T09:30:00' and rows[1]['raw']['source_time_issue']
 assert rows[0]['outfall_id'] is None

def test_sandusky_alert_link_discovery():
 html='<a href= "CSO Event 11-26-2026.pdf?t=1">Alert</a><a href="Documents/2026 Annual Notice for Combined Sewer Overflows.pdf">Annual</a>'
 links=S.links(html)
 assert len(links)==2 and all(' ' not in x for x in links)
 assert S.links('<html>CSO Notification Plan</html>')==[]

def test_city_duplicate_links_and_monthly_context():
 city=E.parse(EUCLID,NOW)
 other=copy.deepcopy(city); other.update(event_id='epa:1',source_id='echo-cso-events',time_precision='day',started_at='2026-11-26')
 monthly=copy.deepcopy(other); monthly.update(event_id='dmr:1',source_id='echo-cso-dmr-monthly',time_precision='month',started_at='2026-11-01')
 assert L.find_duplicates([city,other,monthly])=={'epa:1':city['event_id']}
 assert city['raw']['related_monthly_records'][0]['event_id']=='dmr:1'
 system=S.parse_notice(NOTICE,'https://example.test/notice.pdf',NOW)
 other.update(npdes_permit='OH0027332',outfall_id='004')
 assert L.find_duplicates([system,other])=={}

def test_registered_outfalls_have_water_or_closed_reason():
 rows={}
 for filename in ['outfalls-us.json','outfalls-oh.json']:
  for r in read_json(ROOT/'data'/filename)['outfalls']:
   if r['npdes_permit'] in {E.PERMIT,D.PERMIT,S.PERMIT}: rows[(r['npdes_permit'],r['outfall'])]=r
 # Euclid 023 and 024: the permit names ravines with no water record yet, so they stay untied (51019537)
 ravine = {(E.PERMIT,'023'),(E.PERMIT,'024')}
 for k,r in rows.items(): assert r.get('water_slug') or (r.get('outfall_status')=='CLS' and r.get('no_water_reason')) or (k in ravine and 'ravine' in r.get('no_water_reason',''))
 assert rows[(S.PERMIT,'004')]['water_slug']=='sandusky-bay-oh'
 assert rows[(S.PERMIT,'019')]['water_slug']=='pipe-creek-oh'
 assert rows[(E.PERMIT,'007')]['water_slug']=='lake-erie-oh'
 for s in D.SITES.values(): assert rows[(D.PERMIT,s['outfall'])]['water_slug']==s['water_slug']

def test_sandusky_refresh_corrections_missing_alert_and_failure(tmp_path):
 state=tmp_path/'state.json'; out=tmp_path/'out.json'; page='<a href="CSO Event.pdf">Alert</a>'
 class Text:
  def __init__(self,text): self.text=text
  def raise_for_status(self): pass
 def get(url): return Text(page if url==S.PAGE else NOTICE)
 assert S.run(get,NOW,state,out,text_of=lambda r:r.text)==0
 assert len(read_json(out)['records'])==1
 def ended(url): return Text(page if url==S.PAGE else NOTICE.replace('continuing\n','ended\n').replace('Approximate time discharge\nended:', 'Approximate time discharge\nended: 11/27/26 03:00 AM'))
 S.run(ended,'2026-11-29T20:00:00Z',state,out,text_of=lambda r:r.text)
 assert read_json(out)['records'][0]['ended_at']=='2026-11-27T03:00:00'
 S.run(get,'2026-11-30T20:00:00Z',state,out,text_of=lambda r:r.text)
 assert read_json(out)['records'][0]['ended_at']=='2026-11-27T03:00:00'
 S.run(lambda url:Text('<html>No alert</html>'),NOW,state,out,text_of=lambda r:r.text)
 assert not read_json(out)['ok'] and len(read_json(out)['records'])==1

def test_malformed_euclid_record_is_retained_as_unknown(tmp_path):
 out=tmp_path/'out.json'
 E.run(lambda url:Resp([{**EUCLID,'lastEventStartDate':'unreadable'}]),NOW,tmp_path/'state.json',out)
 doc=read_json(out)
 assert not doc['ok'] and doc['records'][0]['event_type']=='unknown'
 assert doc['records'][0]['raw']['source']['lastEventStartDate']=='unreadable'

def test_unknown_zone_clock_conflicts_do_not_link():
 city=E.parse(EUCLID,NOW)
 other=copy.deepcopy(city);other.update(event_id='epa:clock',source_id='echo-cso-events',started_at='2026-11-26T06:00:00',time_precision='minute')
 assert L.find_duplicates([city,other])=={}

def test_neorsd_registry_rebuild_preserves_other_ohio_cities():
 import importlib.util
 spec=importlib.util.spec_from_file_location('oh_builder',ROOT/'scripts/build_oh_outfalls.py')
 module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
 old={'outfalls':[{'npdes_permit':E.PERMIT,'outfall':'006'}]}
 result=module.keep_other_cities({'outfalls':[],'count':0},old)
 assert result['outfalls']==old['outfalls'] and result['count']==1
 # the other cities' citations and the file's rule survive a refresh (rebuild 2026-12-07)
 own='NEORSD CSO alerts map layers 4 and 5 (x), fetched NOW; EPA rows are kept and named in supersedes'
 old=dict(old,source=own.replace('NOW','THEN')+'; Euclid station feed checked 2026-11-28',rule='One row per permit and outfall.')
 result=module.keep_other_cities({'outfalls':[],'count':0,'source':own,'rule':'NEORSD only'},old)
 assert result['source']==own+'; Euclid station feed checked 2026-11-28' and result['rule']=='One row per permit and outfall.'
 alone=module.keep_other_cities({'outfalls':[],'count':0,'source':own,'rule':'NEORSD only'},dict(old,outfalls=[]))
 assert alone['source']==own and alone['rule']=='NEORSD only'

def test_neorsd_points_are_kept_as_the_map_gives_them_and_the_ids_do_not_depend_on_them():
 # decision 57: NEORSD's point at the layer's precision (six decimals until 2026-12-07); ids are the permit and CSO number
 import importlib.util
 spec=importlib.util.spec_from_file_location('oh_builder',ROOT/'scripts/build_oh_outfalls.py')
 module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
 def feat(oid,cso,x,y): return {'attributes':{'OBJECTID':oid,'CSONUMBER':cso,'LOCATION':'Example Rd','RECIEVINGWATER':'Example Creek'},'geometry':{'x':x,'y':y}}
 def docs(r=None):
  f=(lambda v:v) if r is None else (lambda v:round(v,r))
  return {4:{'features':[feat(1,'CSO-045',f(-81.6869225727351),f(41.446149011843005))]},
          5:{'features':[feat(2,'CSO-218',f(-81.61896333004164),f(41.520926869405486)),feat(3,'CSO-069',f(-81.74497627844137),f(41.487262178306835))]}}
 full,six=module.build(docs(),'2026-12-07T00:00:00Z'),module.build(docs(6),'2026-12-07T00:00:00Z')
 ids=[(r['npdes_permit'],r['outfall'],r['source_record_id']) for r in full['outfalls']]
 assert ids==[(r['npdes_permit'],r['outfall'],r['source_record_id']) for r in six['outfalls']]
 assert ids==[('OH0043991','045',1),('OH0043991','069',3),('OH0043991','218',2)]
 by={r['outfall']:r for r in full['outfalls']}
 assert (by['045']['lat'],by['045']['lon'])==(41.446149011843005,-81.6869225727351)
 assert (by['069']['lat'],by['069']['lon'])==(41.487262178306835,-81.74497627844137)
 strip=lambda d:[{k:v for k,v in r.items() if k not in ('lat','lon')} for r in d['outfalls']]
 assert strip(full)==strip(six)

def test_sources_channels_and_defiance_identity_are_registered():
 import yaml
 research={r['id']:r for r in read_json(ROOT/'research/oh/sources.json')}
 for sid in [E.SOURCE_ID,D.SOURCE_ID,S.SOURCE_ID]:
  doc=yaml.safe_load((ROOT/'data/sources'/f'{sid}.yaml').read_text())
  assert doc['enabled'] and doc['raw_fields']['reporter_contact'] is not None
  assert 'customer_identifier' in doc['raw_fields'] and research[sid]['status']=='used'
 channels=read_json(ROOT/'data/notice-channels/oh.json')['channels']
 for sid in [E.SOURCE_ID,D.SOURCE_ID,S.SOURCE_ID]:
  assert any(r.get('feed_source_id')==sid and r['unmonitored_reason']=='feed_ingested' for r in channels)
 operators=read_json(ROOT/'data/dischargers.json')
 assert not any(r.get('npdes_permit')=='OH0024889' for r in operators)
 correct=[r for r in operators if r.get('npdes_permit')==D.PERMIT]
 assert len(correct)==1 and 'oh-defiance-oh0024889' in correct[0]['aliases']

def test_failure_retains_events_even_if_state_cache_is_missing(tmp_path):
 state=tmp_path/'state.json';out=tmp_path/'out.json'
 E.run(lambda url:Resp([EUCLID]),NOW,state,out)
 state.unlink()
 def fail(url):raise requests.ConnectionError('failed')
 E.run(fail,NOW,state,out)
 assert not read_json(out)['ok'] and len(read_json(out)['records'])==1

def test_sandusky_preserves_only_the_waters_named_in_notice():
 text=NOTICE.replace('Sandusky Bay and Pipe Creek','Sandusky Bay')
 row=S.parse_notice(text,'https://example.test/notice.pdf',NOW)
 assert row['waterbody_text']=='Sandusky Bay' and row['water_slugs']==['sandusky-bay-oh']

def test_sandusky_unparsed_annual_row_is_not_silently_dropped():
 rows=S.parse_annual(ANNUAL.replace('3/30/2025 2130','3/30/2025 ????'),'https://example.test/annual.pdf',NOW)
 assert len(rows)==2 and rows[0]['event_type']=='unknown' and rows[0]['parse_error']

def test_euclid_dotnet_minimum_date_is_source_sentinel_not_year_one_event():
 sentinel='0001-01-01T00:00:00'
 assert E.parse({**EUCLID,'lastEventStartDate':sentinel,'lastEventEndDate':sentinel},NOW) is None
 row=E.parse({**EUCLID,'lastEventEndDate':sentinel},NOW)
 assert row['ended_at'] is None and row['status']=='ongoing'
 stale=E.parse({**EUCLID,'lastEventEndDate':sentinel,'dataDate':'2026-11-25T15:00:00'},NOW)
 assert stale['status']=='unknown' and stale['ended_at'] is None

def test_sandusky_ended_status_without_a_published_end_time():
 row=S.parse_notice(NOTICE.replace('continuing\n','ended\n'),'https://example.test/notice.pdf',NOW)
 assert row['status']=='ended' and row['ended_at'] is None

@pytest.mark.parametrize('module,args',[(E,()),(D,(200030,))])
def test_nonobject_source_row_is_a_parse_error(module,args):
 with pytest.raises(ValueError): module.parse(None,*args,NOW)

def test_sandusky_multiple_documents_do_not_overwrite_raw_snapshot(monkeypatch,tmp_path):
 saved=[];monkeypatch.setattr(S,'save_raw',lambda sid,text,ext:saved.append(ext))
 class Text:
  def __init__(self,text):self.text=text
  def raise_for_status(self):pass
 def get(url):
  if url==S.PAGE:return Text('<a href="CSO Event.pdf">Current</a><a href="CSO Annual.pdf">Annual</a>')
  return Text(ANNUAL if 'Annual' in url else NOTICE)
 S.run(get,NOW,tmp_path/'state.json',tmp_path/'out.json',text_of=lambda r:r.text)
 assert len(saved)==len(set(saved))==2

def test_defiance_permit_eliminated_outfall_supersedes_stale_active_inventory():
 row=next(r for r in read_json(ROOT/'data/outfalls-oh.json')['outfalls'] if r['npdes_permit']==D.PERMIT and r['outfall']=='040')
 assert row['outfall_status']=='CLS'
 assert 'eliminated in 2022' in row['source_basis']
 assert row['water_slug']=='maumee-river-oh'


def test_defiance_bare_backfill_reads_from_the_first_year(monkeypatch):
    # the refresh workflow runs `python -m ingest.oh_defiance_cso --backfill` with no years (2026-11-28)
    seen = {}
    monkeypatch.setattr(D, 'run', lambda *a, **k: seen.setdefault('years', k.get('years')) and 0)
    D.main(['--backfill'])
    assert seen['years'][0] == D.FIRST_BACKFILL_YEAR and seen['years'][1] >= 2026
    seen.clear(); D.main(['--backfill', '2021', '2022'])
    assert seen['years'] == [2021, 2022]
