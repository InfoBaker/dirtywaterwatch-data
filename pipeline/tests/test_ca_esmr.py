"""eSMR identity, source precision, volume semantics, placement and retention."""
import copy
import json
from datetime import datetime, UTC
from pathlib import Path

import pytest

from ingest import ca_esmr as M
from build.status import monthly_mark, event_intervals

ROWS = json.loads((Path(__file__).parent / 'fixtures/ca_esmr.json').read_text())


def read(rows=None):
    return M.normalize(copy.deepcopy(ROWS if rows is None else rows), resource_id='resource-2026')[0]


def test_facility_outfall_identity_survives_reload_reorder_and_revision():
    a=read()
    rows=copy.deepcopy(ROWS[::-1])
    for i,r in enumerate(rows):
        r['_id']=900+i
        r['smr_document_id']=999999
    b=read(rows)
    assert {e['event_id'] for e in a} == {e['event_id'] for e in b}
    assert len(a)==5  # Sacramento event, two EBMUD events, two monthly totals; ordinary duration excluded.
    assert len({e['event_id'] for e in a})==5


def test_reported_volume_duration_sample_time_water_and_no_invented_end():
    e=next(e for e in read() if e['npdes_permit']=='CA0079111')
    assert e['outfall_id']=='006'
    assert e['sampled_at']=='2026-01-04T18:00:00-08:00'
    assert e['started_at'] is None
    assert e['raw']['date_basis']=='Source sampling date and time; not a confirmed discharge start.'
    assert e['time_precision']=='minute'
    assert e['raw']['time_zone']=='America/Los_Angeles'
    assert e['ended_at'] is None
    assert e['reported_at'] is None and e['published_at'] is None
    assert e['volume_gal']==59600000
    assert e['volume_text']=='59600000 gallons (Event Discharge)'
    assert e['raw']['duration_results'][0]['result']==465
    assert e['raw']['cause'] is None
    assert e['waterbody_text']=='Sacramento River'
    assert e['lat']==38.571667 and e['lon']==-121.513333
    assert e['water_slugs']==['sacramento-river-ca']


def test_ebmud_units_monthly_mark_and_no_rate_as_volume():
    events=read()
    month=next(e for e in events if e['time_precision']=='month' and e['outfall_id']=='003')
    assert month['started_at'] is None
    assert month['ended_at'] is None
    assert month['volume_text']=='4.1 MGM (Monthly Discharge)'
    assert month['volume_gal']==4100000
    assert month['raw']['volume_conversion']['formula']=='reported value × 1000000 gallons'
    assert monthly_mark(month)['month']=='2026-01'
    assert event_intervals(month,'CA',datetime(2026,1,15,tzinfo=UTC))==[]
    assert len(month['raw']['related_event_records'])==1
    rate=copy.deepcopy(ROWS[2]);rate.update(units='MGD',calculated_method='Instantaneous Maximum (IMAX)',result=12)
    assert read([rate])==[]


def test_monthly_and_event_totals_remain_distinct_and_are_not_added():
    e=next(e for e in read() if e['npdes_permit']=='CA0038440' and e['time_precision']!='month')
    assert len(e['raw']['related_monthly_records'])==1
    assert e['duplicate_of'] is None
    from build.charts import is_total
    assert all(is_total(e) for e in read() if e['time_precision']=='month')


@pytest.mark.parametrize('clock,precision,expected',[
    ('','day','2026-07-04'),('00:00:00','day','2026-07-04'),
    ('18:12:00','minute','2026-07-04T18:12:00-07:00'),
    ('18:12:19','second','2026-07-04T18:12:19-07:00'),
])
def test_source_clock_precision_and_pacific_zone(clock,precision,expected):
    r=copy.deepcopy(ROWS[0]);r.update(sampling_date='2026-07-04',sampling_time=clock,calculated_method='Event Discharge')
    e=read([r])[0]
    assert (e['time_precision'],e['sampled_at'])==(precision,expected)
    assert e['ended_at'] is None


def test_qualifiers_rejected_results_and_ordinary_effluent_do_not_become_spills():
    r=copy.deepcopy(ROWS[1]);r['qualifier']='<'
    assert read([r])==[]
    r['qualifier']='=';r['qa_codes']='R'
    assert read([r])==[]
    assert read([ROWS[-1]])==[]


def test_unknown_date_retained_as_parse_error():
    r=copy.deepcopy(ROWS[1]);r['sampling_date']='invalid'
    e=read([r])[0]
    assert e['started_at'] is None and e['parse_error']


def test_failed_read_and_partial_read_keep_previous_records(tmp_path,monkeypatch):
    monkeypatch.setattr(M,'EVENTS_DIR',tmp_path)
    previous={'records':read(),'ok':True,'last_ok_at':'2026-11-01T00:00:00Z','meta':{'years':[2026]}}
    (tmp_path/f'{M.SOURCE_ID}.json').write_text(json.dumps(previous))
    def fail(*a,**kw):raise ValueError('incomplete resource page')
    monkeypatch.setattr(M,'collect',fail)
    assert M.main([])==1
    saved=json.loads((tmp_path/f'{M.SOURCE_ID}.json').read_text())
    assert not saved['ok'] and saved['records']==previous['records']
    assert saved['last_ok_at']==previous['last_ok_at']


def test_exact_cross_source_links_and_month_context_without_fuzzy_date_matches():
    esmr=next(e for e in read() if e['npdes_permit']=='CA0079111')
    target=copy.deepcopy(esmr)
    target.update(event_id='ca-swrcb-ciwqs-spills-flatfile:123',source_id='ca-swrcb-ciwqs-spills-flatfile',source_record_id='123')
    target['raw']={}
    target['started_at']=esmr['sampled_at']
    target.pop('sampled_at', None)
    # A sample timestamp is not evidence of an exact incident start.
    M.link_records([esmr],[target])
    assert esmr['duplicate_of'] is None
    assert target['event_id'] in [x['event_id'] for x in esmr['raw']['related_records']]
    esmr['raw']['rows'][0]['comments']='CIWQS spill ID 123'
    M.link_records([esmr],[target])
    assert esmr['duplicate_of']==target['event_id']
    target['started_at']='2026-01-05T18:00:00-08:00'
    esmr['raw']['rows'][0]['comments']='NA'
    M.link_records([esmr],[target])
    assert esmr['duplicate_of'] is None


def test_public_raw_preserved_and_schema_declares_download_fields():
    import yaml
    r=copy.deepcopy(ROWS[1]);r['comments']='Public source narrative is retained.'
    e=read([r])[0]
    assert e['raw']['rows'][0]['comments']==r['comments']
    config=yaml.safe_load((M.DATA_DIR/'sources'/f'{M.SOURCE_ID}.yaml').read_text())
    assert config['raw_fields']['reporter_contact']==[]
    assert config['raw_fields']['customer_identifier']==[]


def test_ebmud_older_mgd_row_keeps_source_event_total_comment():
    r=copy.deepcopy(ROWS[2]);r.update(units='MGD',result=36,calculated_method='Daily Discharge',
        sampling_date='2025-02-13',sampling_time='03:56:00',comments='Total Event Discharge (MG)')
    e=read([r])[0]
    assert e['volume_gal']==36000000
    assert 'MGD' in e['volume_text'] and 'Total Event Discharge (MG)' in e['volume_text']
    assert e['raw']['volume_conversion']['unit_basis']=='Source comments: Total Event Discharge (MG)'
    assert e['time_precision']=='minute'


def test_explicit_month_precision_overrides_sample_clock():
    r=copy.deepcopy(ROWS[2]);r.update(sampling_time='23:59:00')
    e=read([r])[0]
    assert e['time_precision']=='month'
    assert e['ended_at'] is None


def test_conflicting_reported_totals_are_not_summed_or_arbitrarily_selected():
    a=copy.deepcopy(ROWS[1]);b=copy.deepcopy(a);b.update(result=123,smr_document_id=111)
    e=read([a,b])[0]
    assert e['volume_gal'] is None and len(e['raw']['rows'])==2
    assert e['raw']['volume_note']


def test_collect_pages_by_id_and_rejects_a_changed_schema(tmp_path,monkeypatch):
    monkeypatch.setattr(M,'BUILD_DIR',tmp_path)
    monkeypatch.setattr(M,'save_raw',lambda *a:None)
    monkeypatch.setattr(M.time,'sleep',lambda *a:None)
    class Reply:
        content=b'{}'
        def __init__(self,obj):self.obj=obj
        def raise_for_status(self):pass
        def json(self):return {'success':True,'result':self.obj}
    class Session:
        headers={}
        def __init__(self,bad=False):self.queries=[];self.bad=bad
        def get(self,url,params,**kw):
            if url.endswith('package_show'):
                return Reply({'resources':[{'name':'2026 eSMR Analytical Data','id':'test','last_modified':'2026-11-04'}]})
            self.queries.append(params['sql'])
            if len(self.queries)==1:
                return Reply({'records':[{}] if self.bad else ROWS[:2]})
            return Reply({'records':[]})
    s=Session()
    records,meta=M.collect(2026,session=s)
    assert len(records)==1 and len(s.queries)==2
    assert '"_id" > 491' not in s.queries[0]  # first page starts at zero
    assert f'"_id" > {max(r["_id"] for r in ROWS[:2])}' in s.queries[1]
    # Cached complete version requires only package_show on the next read.
    s2=Session();assert len(M.collect(2026,session=s2)[0])==1 and not s2.queries
    for p in tmp_path.rglob('*.json'):p.unlink()
    with pytest.raises(ValueError,match='columns changed'):M.collect(2026,session=Session(True))


def test_missing_months_are_unknown_in_reported_total_charts():
    from build.charts import UNKNOWN_IS_NULL_SOURCES, TOTAL_NOTES, SOURCE_LABEL
    assert M.SOURCE_ID in UNKNOWN_IS_NULL_SOURCES
    assert 'sampling' in TOTAL_NOTES[M.SOURCE_ID].lower()
    assert 'California' in SOURCE_LABEL[M.SOURCE_ID]


def test_morro_bay_uses_permit_outfall_not_inland_sampling_point():
    r=copy.deepcopy(ROWS[0]);r.update(facility_place_id=882248,location_place_id=882336,
        facility_name='City of Morro Bay Water Reclamation Facility',location='EFF-001B',
        calculated_method='Event Discharge',result=409,latitude=35.367156,longitude=-120.822801,
        location_desc='Blended primary and tertiary treated effluent during SAFE system use')
    e=read([r])[0]
    assert e['npdes_permit']=='CA3000002' and e['outfall_id']=='001'
    assert (e['lat'],e['lon'])==(35.3864,-120.8831)
    assert e['waterbody_text']=='Pacific Ocean'
    assert e['raw']['outfall_basis']['url'].endswith('morro-bay-finalorder.pdf')


def test_other_reviewed_wet_weather_outfalls_keep_source_treatment_and_named_water():
    for facility,location,permit,water in [
        (236689,'M-002','CA0038679','San Lorenzo Creek'),
        (269044,'EFF-WW','CA0038733','Old Alameda Creek'),
        (246217,'EFF-WW','CA0037559','Lower San Francisco Bay')]:
        r=copy.deepcopy(ROWS[1]);r.update(facility_place_id=facility,location=location)
        e=read([r])[0]
        assert e['npdes_permit']==permit and e['waterbody_text']==water
        assert e['material']=='treated wastewater' and e['ended_at'] is None


def test_central_marin_blending_daily_rate_is_never_a_total_volume():
    r=copy.deepcopy(ROWS[1]);r.update(facility_place_id=213889,location='EFF-002b',
        parameter='Flow',units='MGD',calculated_method='NA',result=5.83)
    e=read([r])[0]
    assert e['npdes_permit']=='CA0038628' and e['outfall_id']=='001'
    assert e['volume_gal'] is None and '5.83 MGD' in e['volume_text']


def test_ambiguous_las_gallinas_outlet_retains_both_registry_points_without_choosing():
    r=copy.deepcopy(ROWS[1]);r.update(facility_place_id=236598,location='EFF-001B (Blending)',
        parameter='Flow',units='MGD',calculated_method='NA',result=8.38)
    e=read([r])[0]
    assert e['outfall_id']=='001/002' and e['lat'] is None and e['lon'] is None
    assert len(e['raw']['possible_outfalls'])==2
    assert e['waterbody_text']=='Miller Creek'


def test_notice_channel_distinguishes_monitoring_archive_from_public_alert_duty():
    channels=json.loads((M.DATA_DIR/'notice-channels'/'ca.json').read_text())['channels']
    c=next(c for c in channels if c['id']=='ca-swrcb-esmr')
    assert c['feed_source_id']==M.SOURCE_ID and c['basis_kind']=='voluntary'
    sacramento=next(c for c in channels if c['id']=='ca-sacramento-css-cso-public-notification')
    assert 'eSMR' in sacramento['note'] and sacramento['basis_kind']=='permit'


def test_unknown_monthly_measurement_does_not_clear_last_positive_month():
    positive=copy.deepcopy(ROWS[2]);unknown=copy.deepcopy(positive)
    unknown.update(sampling_date='2026-02-01',result=None)
    _,meta=M.normalize([positive,unknown],resource_id='x')
    assert meta['latest_month_by_outfall']['CA0038440|003']=={'month':'2026-01','discharged':True}
    unknown['result']=0
    _,meta=M.normalize([positive,unknown],resource_id='x')
    assert meta['latest_month_by_outfall']['CA0038440|003']=={'month':'2026-02','discharged':False}


def test_post_feed_links_preserve_health_and_fetch_times(tmp_path,monkeypatch):
    from ingest import ca_esmr_link as link
    monkeypatch.setattr(link,'EVENTS_DIR',tmp_path)
    doc={'source_id':M.SOURCE_ID,'ok':False,'error':'timeout','fetched_at':'2026-11-28T12:00:00Z',
         'last_ok_at':'2026-11-01T12:00:00Z','count':len(read()),'records':read()}
    p=tmp_path/f'{M.SOURCE_ID}.json';p.write_text(json.dumps(doc))
    assert link.main()==0
    result=json.loads(p.read_text())
    assert {k:v for k,v in result.items() if k!='records'}=={k:v for k,v in doc.items() if k!='records'}


def test_lower_bound_volume_keeps_qualifier_and_has_no_exact_gallon_total():
    r=copy.deepcopy(ROWS[1]);r['qualifier']='>'
    e=read([r])[0]
    assert e['volume_gal'] is None and e['volume_text'].startswith('> ')


def test_minutes_under_source_flow_parameter_are_duration_not_volume():
    r=copy.deepcopy(ROWS[1]);r.update(facility_place_id=269044,location='EFF-WW',parameter='Flow',units='minutes',result=35)
    e=read([r])[0]
    assert e['volume_gal'] is None and e['volume_text'] is None
    assert e['raw']['duration_text']=='35 minutes (source parameter: Flow)'
    assert e['raw']['rows'][0]['parameter']=='Flow'
