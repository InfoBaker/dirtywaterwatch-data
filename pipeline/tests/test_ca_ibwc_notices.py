"""Reviewed text fragments have no contact or signature blocks."""
from copy import deepcopy
import json
import pytest
from ingest import ca_ibwc_notices as M
from ingest import ca_sewage_link as K
from ingest import ca_swrcb_private_laterals as L
from ingest import ca_sd_tijuana_table as T
from common import event

NOW='2026-11-28T19:00:00Z'

def doc(ident=5339):
    return {'id':ident,'source_url':f'https://www.ibwc.gov/notices/{ident}.pdf',
            'date_gmt':'2026-02-11T03:58:36','modified_gmt':'2026-02-11T03:58:36',
            'title':{'rendered':'Transboundary flow'}}

def source_text(ident):
    spec=M.evidence()[str(ident)]
    return ' '.join(spec['evidence'])

def test_notice_preserves_source_times_volume_cause_water_and_identity():
    rows=M.parse(doc(),source_text(5339),NOW)
    a=rows[0]
    assert a['started_at']=='2026-02-10T05:00:00-08:00'
    assert a['ended_at']=='2026-02-10T06:30:00-08:00'
    assert a['volume_gal']==36000 and a['waterbody_text']=="Stewart's Drain"
    assert 'ruptur' in a['raw']['cause'].lower()
    assert a['reported_at']=='2026-02-10T07:49:00-08:00'
    assert a['published_at']=='2026-02-10'  # release date, not WordPress upload date
    assert a['raw']['upload_at']=='2026-02-11T03:58:36Z'
    assert a['event_id']==M.parse(doc(),source_text(5339),'2026-11-29T19:00:00Z')[0]['event_id']
    assert a['raw']['document_text']==source_text(5339)

def test_duration_does_not_invent_end_and_pump_restart_is_not_flow_end():
    a=M.parse(doc(5396),source_text(5396),NOW)[0]
    assert a['ended_at'] is None and a['raw']['episodes'][0]['duration_text']=='1 hour and 15 minutes'
    assert a['reported_at']=='2026-03-14T22:40:00-07:00'
    assert a['raw']['episodes'][1]['reported_at']=='2026-03-15T19:40:00-07:00'
    assert a['volume_gal'] is None  # two reported episode volumes, no calculated total
    b=M.parse(doc(5569),source_text(5569),NOW)[0]
    assert b['ended_at'] is None and b['started_at']=='2026-08-07' and b['time_precision']=='day'
    assert b['waterbody_text']=='Tijuana River'

def test_rates_and_prevented_volumes_are_not_totals():
    a=M.parse(doc(4734),source_text(4734),NOW)[0]
    assert a['volume_gal'] is None and a['raw']['rate']=='approximately 5 million gallons a day'
    assert M.parse(doc(5456),source_text(5456),NOW)==[]
    b=M.parse(doc(5453),source_text(5453),NOW)[0]
    assert b['volume_gal']==11400000 and b['event_type']=='blended'

def test_changed_or_unknown_notice_is_kept_for_review():
    a=M.parse(doc(), 'A changed transboundary flow report in Tijuana.',NOW)[0]
    assert a['event_type']=='unknown' and a['parse_error'] and a['started_at'] is None
    b=M.parse(doc(999999), 'Wastewater entered the Tijuana River.',NOW)[0]
    assert b['event_type']=='unknown' and b['raw']['document_text']

def test_outage_keeps_records(tmp_path):
    out=tmp_path/'events.json'; rows=M.parse(doc(),source_text(5339),NOW)
    out.write_text(json.dumps({'records':rows,'last_ok_at':NOW,'meta':{}}))
    def fail(url):raise RuntimeError('source unavailable')
    assert M.run(out=out,state_path=tmp_path/'state.json',get=fail,now=NOW)==1
    assert json.loads(out.read_text())['records']==rows

def test_same_events_link_without_merging_source_fields():
    a=M.parse(doc(),source_text(5339),NOW)[0]
    board=event(source_id=T.SOURCE_ID,source_record_id='test',started_at='2026-02-10',ended_at='2026-02-10',
                time_precision='day',waterbody_text="Stewart's Drain",volume_gal=36000,event_type='sso',
                raw={'location':"Stewart's Drain",'event_kinds':['canyon_collector_flow']})
    before=deepcopy(a)
    K.link_ibwc([a],[board])
    assert a['duplicate_of']==board['event_id']
    for field in ['started_at','ended_at','volume_gal','waterbody_text']:assert a[field]==before[field]
    # An ambiguous second board row is not silently folded.
    other=deepcopy(board);other['event_id']+='-other'
    K.link_ibwc([a],[board,other]);assert a['duplicate_of'] is None

def test_lateral_same_id_and_day_link_and_no_nearby_guess():
    a=event(source_id=L.CURRENT,source_record_id='990001',event_type='sso',started_at='2026-08-07T08:00:00-07:00',raw={})
    b=event(source_id='ca-swrcb-ciwqs-spills-flatfile',source_record_id='990001',event_type='sso',started_at='2026-08-07T08:00:00-07:00',raw={})
    K.link_laterals([a],[b]);assert a['duplicate_of']==b['event_id']
    b['started_at']='2025-08-07T08:00:00-07:00'
    K.link_laterals([a],[b]);assert a['duplicate_of'] is None

def test_caloes_links_include_laterals_and_ibwc_controls():
    from ingest.ca_caloes import link_ciwqs
    a=event(source_id=L.CURRENT,source_record_id='990001',raw={})
    oes=event(source_id='ca-caloes-spill-reports',source_record_id='26-9999',raw={'Description':'CIWQS ID 990001'})
    link_ciwqs([oes],[a]);assert oes['duplicate_of']==a['event_id']
    ibwc=M.parse(doc(),source_text(5339),NOW)[0]
    oes=event(source_id='ca-caloes-spill-reports',source_record_id='26-0664',raw={})
    K.link_ibwc_controls([oes],[ibwc]);assert oes['duplicate_of']==ibwc['event_id']

def test_lower_bound_is_not_a_stated_total():
    row=M.parse(doc(4611),source_text(4611),NOW)[1]
    assert row['volume_gal'] is None and row['raw']['volume_lower_bound_gal']==3000000
    assert row['volume_text']=='more than 3 million gallons'

def test_repeat_updates_merge_once_and_retain_explicit_end():
    a=M.parse(doc(4608),source_text(4608),NOW)
    b=M.parse(doc(4611),source_text(4611),NOW)
    merged=M.merge(a+b,[])
    assert len(merged)==2
    continued=next(r for r in merged if r['source_record_id']=='4608-1')
    assert continued['ended_at']=='2025-03-09T14:30:00-07:00'
    assert len(continued['raw']['notices'])==2
    assert M.merge(a+b,merged)==merged

def test_link_pass_preserves_outage_health_and_source_timestamps(tmp_path):
    a=M.parse(doc(),source_text(5339),NOW)[0]
    board=event(source_id=T.SOURCE_ID,source_record_id='test',started_at='2026-02-10',ended_at='2026-02-10',
        waterbody_text="Stewart's Drain",volume_gal=36000,raw={'event_kinds':['canyon_collector_flow']})
    for source,rows in [(M.SOURCE_ID,[a]),(T.SOURCE_ID,[board])]:
        (tmp_path/f'{source}.json').write_text(json.dumps({'source_id':source,'ok':False,'error':'source unavailable',
            'fetched_at':NOW,'last_ok_at':'2026-11-27T19:00:00Z','records':rows,'meta':{}}))
    K.run(tmp_path)
    d=json.loads((tmp_path/f'{M.SOURCE_ID}.json').read_text())
    assert d['ok'] is False and d['error']=='source unavailable'
    assert d['fetched_at']==NOW and d['last_ok_at']=='2026-11-27T19:00:00Z'
    assert d['records'][0]['duplicate_of']==board['event_id']
    K.run(tmp_path)
    assert json.loads((tmp_path/f'{M.SOURCE_ID}.json').read_text())==d

def test_document_list_paginates():
    from types import SimpleNamespace
    calls=[]
    def get(url):
        calls.append(url)
        return SimpleNamespace(raise_for_status=lambda:None,headers={'X-WP-TotalPages':'2'},
                               json=lambda:[{'id':len(calls)}])
    assert M.listing(get,'https://www.ibwc.gov/test?per_page=100')==[{'id':1},{'id':2}]
    assert calls[-1].endswith('&page=2')

def test_cached_pdfs_are_rechecked_without_resetting_the_fetch_clock(tmp_path,monkeypatch):
    from types import SimpleNamespace
    document={**doc(),'date':'2026-02-10T20:58:36'}
    state=tmp_path/'state.json';out=tmp_path/'events.json'
    state.write_text(json.dumps({'documents':{'5339':{'document':document,'text':source_text(5339),
        'modified_gmt':document['modified_gmt'],'fetched_at':'2026-11-01T19:00:00Z'}}}))
    calls=[]
    def get(url):
        calls.append(url)
        return SimpleNamespace(raise_for_status=lambda:None,content=b'%PDF synthetic')
    monkeypatch.setattr(M,'pdf_text',lambda _:source_text(5339))
    monkeypatch.setattr(M,'save_raw',lambda *args:None)
    assert M.run(out=out,state_path=state,media=[document],get=get,now=NOW)==0
    assert len(calls)==1
    calls.clear()
    assert M.run(out=out,state_path=state,media=[document],get=get,now='2026-11-29T19:00:00Z')==0
    assert calls==[]
    assert json.loads(state.read_text())['documents']['5339']['fetched_at']==NOW
