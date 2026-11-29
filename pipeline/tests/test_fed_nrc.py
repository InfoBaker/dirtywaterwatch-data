"""Synthetic NRC rows, without real contacts or private addresses."""
import json
from datetime import UTC, datetime
import pytest
from ingest import fed_nrc as N
AT='2026-11-28T12:00:00Z'
def rows(seq='1456581', **extra):
    r={'CALLS':{'SEQNOS':seq,'DATE_TIME_RECEIVED':'3/6/2026 21:13','RESPONSIBLE_COMPANY':'Example Sanitary Authority'},
       'INCIDENT_COMMONS':{'SEQNOS':seq,'INCIDENT_DATE_TIME':'3/6/2026 18:00','INCIDENT_DTG':'OCCURRED','INCIDENT_CAUSE':'OTHER','LOCATION_STATE':'PA','LOCATION_NEAREST_CITY':'Example City','LOCATION_ADDRESS':'Plant Road','DESCRIPTION_OF_INCIDENT':'Raw sewage discharged to Example River.'},
       'INCIDENT_DETAILS':{'SEQNOS':seq,'BODY_OF_WATER':'Example River','MEDIUM_DESC':'WATER','RELEASE_SECURED':'Y'},
       'INCIDENTS':{'SEQNOS':seq},
       'MATERIAL_INVOLVED':[{'SEQNOS':seq,'NAME_OF_MATERIAL':'RAW SEWAGE','AMOUNT_OF_MATERIAL':'15000000','UNIT_OF_MEASURE':'GALLON(S)','IF_REACHED_WATER':'YES'}]}
    for k,v in extra.items(): r[k].update(v)
    return r

def record(r=None): return N.to_record(r or rows(),2026,AT)
def target(**kw):
    return {'event_id':'local:one','source_id':'local','source_record_id':'one','event_type':'sso','started_at':'2026-03-06T18:00:00-05:00','time_precision':'minute','discharger_name':'Example Sanitary Authority','volume_gal':None,'raw':{'state':'PA','municipality':'Example City'},**kw}

def test_stable_identity_and_source_fields():
    a=record(); b=N.to_record(rows(),2027,'2027-01-02T12:00:00Z')
    assert a['event_id']==b['event_id']==N.SOURCE_ID+':1456581'
    assert a['started_at']=='2026-03-06' and a['time_precision']=='day'
    assert a['reported_at']=='2026-03-06'
    assert a['raw']['incident_time']=={'text':'3/6/2026 18:00','wall_time':'2026-03-06T18:00:00','precision':'minute','zone':None}
    assert a['raw']['report_time']['wall_time']=='2026-03-06T21:13:00'
    assert a['published_at'] is None and a['source_updated_at'] is None
    assert a['ended_at'] is None and a['status']=='ended'
    assert a['volume_gal']==15000000 and a['volume_text']=='15000000 GALLON(S)'
    assert a['material']=='RAW SEWAGE' and a['waterbody_text']=='Example River'
    assert a['raw']['INCIDENT_COMMONS']['INCIDENT_CAUSE']=='OTHER'
    assert a['discharger_name']=='Example Sanitary Authority'

@pytest.mark.parametrize('value,wall,precision',[('46087.884027777778','2026-03-06T21:13:00','minute'),('3/6/2026','2026-03-06','day'),('3/6/2026 18:00:12','2026-03-06T18:00:12','second'),('2026-03-06T18:00:00-05:00','2026-03-06T18:00:00-05:00','second')])
def test_time_precision(value,wall,precision):
    t=N.source_time(value); assert t['wall_time']==wall and t['precision']==precision
    if '-05:00' in value: assert N.normal_time(t)==wall

def test_discovery_not_start_and_file_year_not_incident_year():
    a=record(rows(INCIDENT_COMMONS={'INCIDENT_DTG':'DISCOVERED','INCIDENT_DATE_TIME':'6/2/2018 09:10'}))
    assert a['started_at'] is None
    assert N.counts([a])['incident_year']['2018']['total']==1

@pytest.mark.parametrize('amount,unit,want',[('0','GALLON(S)',None),('10','POUND(S)',None),('< 100','GALLON(S)',None),('10','GALLON(S)',10)])
def test_quantity(amount,unit,want):
    r=rows(); r['MATERIAL_INVOLVED'][0].update(AMOUNT_OF_MATERIAL=amount,UNIT_OF_MEASURE=unit)
    a=record(r); assert a['volume_gal']==want and a['volume_text']==f'{amount} {unit}'

def test_no_sum_no_end_from_duration():
    r=rows(INCIDENT_DETAILS={'ESTIMATED_DURATION_OF_RELEASE':'2','DURATION_UNIT':'HOUR(S)'})
    r['MATERIAL_INVOLVED'].append(dict(r['MATERIAL_INVOLVED'][0],AMOUNT_OF_MATERIAL='40'))
    a=record(r); assert a['volume_gal'] is None and a['ended_at'] is None

@pytest.mark.parametrize('material,water,medium,potential,want',[('RAW SEWAGE','YES','WATER','N',True),('WASTEWATER','YES','WATER','N',True),('BABY OIL','YES','WATER','N',False),('UNKNOWN','YES','WATER','N',False),('RAW SEWAGE','NO','LAND','N',False),('RAW SEWAGE','NO','WATER','Y',True),('INDUSTRIAL WASTEWATER NOT SEWAGE','YES','WATER','N',False)])
def test_scope(material,water,medium,potential,want):
    r=rows(INCIDENT_COMMONS={'POTENTIAL_FLAG':potential,'DESCRIPTION_OF_INCIDENT':''},INCIDENT_DETAILS={'MEDIUM_DESC':medium,'BODY_OF_WATER':''})
    r['MATERIAL_INVOLVED'][0].update(NAME_OF_MATERIAL=material,IF_REACHED_WATER=water)
    assert N.in_scope(r) is want

def test_link_evidence_and_ambiguity():
    a=record(); N.link_records([a],[target()]); assert a['duplicate_of']=='local:one'
    for t in [target(started_at='2026-03-07'),target(discharger_name='Different Utility'),target(raw={'state':'OH','municipality':'Example City'}),target(raw={'state':'PA','municipality':'Different City'}),target(event_type='annual_total')]:
        a=record(); N.link_records([a],[t]); assert not a['duplicate_of']
    a=record(); N.link_records([a],[target(),target(event_id='local:two')]); assert not a['duplicate_of']

def test_explicit_id_resolves_existing_chain():
    t=target(raw={'notes':'NRC report number 1456581'},duplicate_of='canonical:one')
    end=target(event_id='canonical:one',source_id='canonical')
    a=record(); N.link_records([a],[t,end]); assert a['duplicate_of']=='canonical:one'
    a=record(); N.link_records([a],[dict(t,duplicate_of='missing:one')]); assert not a['duplicate_of']

def test_retention_and_unlink_missing_target():
    a=record(); N.link_records([a],[target()]); N.link_records([a],[])
    assert a['duplicate_of'] is None and '_other_source_record' not in a['raw']
    assert N.merge_records([a],[])==[a]

def test_volume_detail_with_citation_no_overwrite_or_ambiguous_volume():
    a=record(); t=target(); N.link_records([a],[t])
    x=N.detail_links([a,t])[t['event_id']]['later_volume']
    assert x['volume_gal']==15000000 and x['event_id']==a['event_id'] and x['source_url']==a['source_url']
    assert 'later_volume' not in N.detail_links([a,dict(t,volume_gal=12)])[t['event_id']]
    a2=record(rows(seq='1456582')); N.link_records([a2],[t])
    assert 'later_volume' not in N.detail_links([a,a2,t])[t['event_id']]

def test_due_and_outage(tmp_path):
    path=tmp_path/'events.json'; state=tmp_path/'state.json'
    old={'source_id':N.SOURCE_ID,'ok':True,'last_ok_at':AT,'records':[record()]}
    path.write_text(json.dumps(old)); state.write_text(json.dumps({'years':{'2026':{'checked_at':AT}}}))
    calls=[]
    def fail(year,headers): calls.append(year); raise N.requests.ConnectionError('HTTPSConnectionPool(host): private response body')
    assert N.run([],fetch=fail,now=datetime(2026,11,28,13,tzinfo=UTC),out_path=path,state_path=state)==0
    assert calls==[] and json.loads(path.read_text())==old
    assert N.run([],fetch=fail,now=datetime(2026,12,6,tzinfo=UTC),out_path=path,state_path=state)==1
    result=json.loads(path.read_text()); assert result['records']==old['records'] and result['last_ok_at']==AT and not result['ok']
    assert 'private response body' not in result['error']


def test_missing_backfill_year_retried_and_304_keeps_fetch_time(tmp_path):
    path=tmp_path/'events.json'; state=tmp_path/'state.json'
    path.write_text(json.dumps({'records':[record()], 'ok':True, 'last_ok_at':AT}))
    state.write_text(json.dumps({'backfill_requested':True,'years':{'2026':{'complete':True,'checked_at':AT}}}))
    calls=[]
    def fail(year,headers): calls.append(year); raise N.requests.ConnectionError('offline')
    N.run(['--since-year','2025'],fetch=fail,now=datetime(2026,11,28,13,tzinfo=UTC),out_path=path,state_path=state,sleep=lambda x:None)
    assert calls==[2025]


def test_explicit_nrc_update_links_to_present_original():
    original=record(rows(seq='1234567'))
    update=record(rows(seq='1456581',INCIDENT_COMMONS={'DESCRIPTION_OF_INCIDENT':'UPDATE TO NRC REPORT NUMBER 1234567. Raw sewage to Example River.'}))
    N.link_records([original,update],[])
    assert update['duplicate_of']==original['event_id']
    assert original['duplicate_of'] is None


def test_material_known_not_sewage_rejected_despite_narrative():
    r=rows(); r['MATERIAL_INVOLVED'][0]['NAME_OF_MATERIAL']='BABY OIL'
    assert not N.in_scope(r)


def workbook(r=None):
    import io
    import zipfile
    from xml.sax.saxutils import escape
    r=r or rows(); buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        names=list(r)
        z.writestr('xl/workbook.xml','<workbook xmlns="'+N.NS[1:-1]+'" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'+''.join(f'<sheet name="{n}" r:id="r{i}"/>' for i,n in enumerate(names))+'</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships>'+''.join(f'<Relationship Id="r{i}" Target="worksheets/sheet{i}.xml"/>' for i in range(len(names)))+'</Relationships>')
        for i,n in enumerate(names):
            rr=r[n] if isinstance(r[n],list) else [r[n]]; heads=list(rr[0]); grid=[heads]+[[x.get(h,'') for h in heads] for x in rr]
            cells=''.join('<row>'+''.join(f'<c r="{chr(65+j)}{k+1}" t="inlineStr"><is><t>{escape(v)}</t></is></c>' for j,v in enumerate(row))+'</row>' for k,row in enumerate(grid))
            z.writestr(f'xl/worksheets/sheet{i}.xml','<worksheet xmlns="'+N.NS[1:-1]+'"><sheetData>'+cells+'</sheetData></worksheet>')
    return buf.getvalue()


def test_xlsx_join_and_bad_workbook():
    assert N.read_workbook(workbook())==[rows()]
    with pytest.raises(ValueError): N.read_workbook(b'<html>enable JavaScript</html>')
    r=rows(); r['CALLS']['SEQNOS']='1234567'
    with pytest.raises(ValueError): N.read_workbook(workbook(r))


def test_success_conditional_read_retains_source_fetch_timestamp(tmp_path):
    path=tmp_path/'events.json'; state=tmp_path/'state.json'; calls=[]
    def fetch(year,headers):
        calls.append(headers)
        return (200,workbook(),{'ETag':'example'}) if len(calls)==1 else (304,b'',{})
    opts=['--since-year','2026']
    assert N.run(opts,fetch=fetch,now=datetime(2026,11,28,12,tzinfo=UTC),out_path=path,state_path=state)==0
    before=json.loads(path.read_text())['records']
    assert N.run(opts,fetch=fetch,now=datetime(2026,12,6,12,tzinfo=UTC),out_path=path,state_path=state)==0
    assert calls==[{}, {'If-None-Match':'example'}]
    assert json.loads(path.read_text())['records']==before


def test_interrupted_backfill_checkpoints_completed_year(tmp_path):
    path=tmp_path/'events.json'; state=tmp_path/'state.json'
    def fetch(year,headers):  # this year is read first, then the oldest unread year
        if year==2025: raise KeyboardInterrupt()
        return 200,workbook(),{}
    with pytest.raises(KeyboardInterrupt):
        N.run(['--backfill','--since-year','2025'],fetch=fetch,now=datetime(2026,11,28,12,tzinfo=UTC),out_path=path,state_path=state,sleep=lambda n:None)
    assert json.loads(state.read_text())['years']['2026']['complete']
    assert json.loads(path.read_text())['records'][0]['source_record_id']=='1456581'



def test_cited_id_in_structured_field():
    a=record(); N.link_records([a],[target(raw={'NRC_REPORT_NUMBER':'1456581'})])
    assert a['duplicate_of']=='local:one'


def test_scope_is_us_incident_state_not_responsible_state():
    r=rows(INCIDENT_COMMONS={'LOCATION_STATE':'ON'},CALLS={'RESPONSIBLE_STATE':'PA'})
    assert not N.in_scope(r)


def test_nrc_update_direction_does_not_link_a_mentioned_later_report():
    a=record(); b=record(rows(seq='1456582'))
    a['raw']['INCIDENT_COMMONS']['DESCRIPTION_OF_INCIDENT']='NRC report 1456582.'
    N.link_records([a,b],[])
    assert not a['duplicate_of'] and not b['duplicate_of']


def test_excel_midnight_is_an_explicit_datetime():
    t=N.source_time('46087')
    assert t['wall_time']=='2026-03-06T00:00:00' and t['precision']=='minute'


def test_alcosan_published_name_matches_existing_news_identity():
    a=record(rows(CALLS={'RESPONSIBLE_COMPANY':'ALLEGHENY COUNTY SANITARY AUTHORITY'},
                  INCIDENT_COMMONS={'LOCATION_NEAREST_CITY':'PITTSBURGH'}))
    t=target(source_id='pa-alcosan',event_id='pa-alcosan:news-2026-03-07-advisory-issued-following-power-outage-and-river-discharge',
             discharger_id='pa-alcosan',discharger_name='Allegheny County Sanitary Authority (ALCOSAN)',raw={},npdes_permit='PA0025984',
             source_url='https://www.alcosan.org/news-and-events/featured-news/news/2026/03/07/advisory-issued-following-power-outage-and-river-discharge')
    N.link_records([a],[t]); assert a['duplicate_of']==t['event_id']
    assert N.detail_links([a,t])[t['event_id']]['later_volume']['volume_gal']==15000000
    assert 'later_volume' not in N.detail_links([a,dict(t,volume_gal=20000000)])[t['event_id']]


def test_link_uses_status_duplicates_without_replacing_existing_chain():
    a=record(); state=target(event_id='ca-caloes:one',duplicate_of='ca-ciwqs:one')
    terminal=target(event_id='ca-ciwqs:one',discharger_name='Different published spelling')
    N.link_records([a],[state,terminal])
    assert a['duplicate_of']=='ca-ciwqs:one'
    assert state['duplicate_of']=='ca-ciwqs:one'
    a=record(); N.link_records([a],[target(event_id='oh-local:one'),terminal],{'oh-local:one':'ca-ciwqs:one'})
    assert a['duplicate_of']=='ca-ciwqs:one'


def test_old_incident_date_is_not_limited_by_archive_start():
    a=record(rows(INCIDENT_COMMONS={'INCIDENT_DATE_TIME':'12/31/2013 12:00'},CALLS={'DATE_TIME_RECEIVED':'1/2/2014 09:00'}))
    assert a['started_at']=='2013-12-31' and a['parse_error'] is None


# The 2014-2026 workbooks (checked 2026-11-29) never leave an incident time blank (0 of 313,474 rows) and use no
# recurring sentinel: no 1900-01-01, no serial 0 or 1; 12/31/1979 12:00 once (SEQNOS 1188180, reported 2017-08-23,
# a caller describing dumping that is going on) and 1/1/1980 12:00 once. In scope, only 1188180 and 1356864
# (1/5/2011 for a report received 1/5/2023) are more than five years before their report.
@pytest.mark.parametrize('incident,received',[('12/31/1979 12:00','42970.67083333333'),('1/5/2011 10:00','1/5/2023 14:00')])
def test_incident_time_years_before_the_report_is_not_a_discharge_start(incident,received):
    a=record(rows(INCIDENT_COMMONS={'INCIDENT_DATE_TIME':incident},CALLS={'DATE_TIME_RECEIVED':received}))
    assert a['started_at'] is None and a['time_precision'] is None and a['parse_error'] is None
    assert a['raw']['INCIDENT_COMMONS']['INCIDENT_DATE_TIME']==incident and a['raw']['incident_time']['wall_time']
    assert a['raw']['_start_not_used']==N.STALE_START_NOTE and N.STALE_START_NOTE in a['raw']['clock_note']
    assert a['reported_at'] and N.counts([a])['incident_year']


def test_five_years_to_the_day_is_still_a_start():
    a=record(rows(INCIDENT_COMMONS={'INCIDENT_DATE_TIME':'3/1/2018 08:00'},CALLS={'DATE_TIME_RECEIVED':'3/1/2023 09:00'}))
    assert a['started_at']=='2018-03-01' and '_start_not_used' not in a['raw']


def test_saved_record_with_a_stale_start_is_rederived_from_its_source_values(tmp_path):
    path=tmp_path/'events.json'; state=tmp_path/'state.json'
    saved=record(rows(INCIDENT_COMMONS={'INCIDENT_DATE_TIME':'3/6/2026 18:00'}))
    saved['raw']['incident_time']=N.source_time('12/31/1979 12:00')
    saved['raw']['INCIDENT_COMMONS']['INCIDENT_DATE_TIME']='12/31/1979 12:00'
    saved['started_at']='1979-12-31'   # as the first production read wrote it
    path.write_text(json.dumps({'records':[saved],'ok':True,'last_ok_at':AT}))
    state.write_text(json.dumps({'years':{'2026':{'complete':True,'checked_at':AT}}}))
    N.run(['--since-year','2026'],fetch=lambda y,h:(304,b'',{}),now=datetime(2026,12,6,12,tzinfo=UTC),
          out_path=path,state_path=state,sleep=lambda n:None)
    e=json.loads(path.read_text())['records'][0]
    assert e['started_at'] is None and e['raw']['_start_not_used'] and e['event_id']==saved['event_id']
    assert '_nrc_history' not in e['raw']


def test_previous_year_final_week_is_rechecked_in_january(tmp_path):
    path=tmp_path/'events.json'; state=tmp_path/'state.json';calls=[]
    path.write_text(json.dumps({'records':[record()],'ok':True,'last_ok_at':AT}))
    state.write_text(json.dumps({'backfill_requested':True,'years':{'2026':{'complete':True,'checked_at':'2026-12-25T12:00:00Z'},'2027':{'complete':True,'checked_at':'2027-01-01T12:00:00Z'}}}))
    def fetch(year,headers):calls.append(year);return 304,b'',{}
    N.run(['--since-year','2026'],fetch=fetch,now=datetime(2027,1,3,12,tzinfo=UTC),out_path=path,state_path=state,sleep=lambda n:None)
    assert calls==[2026]
