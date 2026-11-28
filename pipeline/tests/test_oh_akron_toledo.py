"""Source precision, daily evidence, corrected values and outage retention."""
import copy
from pathlib import Path
import pytest
from ingest import oh_akron_cso as AK
from ingest import oh_akron_history as A
from ingest import oh_toledo_cso as T
from ingest import oh_cso_history as H
from build import oh_cso_links as L

F=Path(__file__).parent/'fixtures'/'oh_akron_toledo'
NOW='2026-11-28T20:00:00Z'
URL='https://example.org/report.pdf'
LOG='''Rack 03 Overflow Report
Outfall Number: 3PF00000046  Receiving Water: Little Cuyahoga
Date / Time Status
7/13/2026 11:30 0 Overflow Stop
7/13/2026 11:27 1 Overflow Start
7/13/2026 11:17 0 Overflow Stop
7/13/2026 11:14 1 Overflow Start
7/13/2026 11:13 1 Overflow Start
7/13/2026 11:12 0 Overflow Stop
'''

def logs(text=LOG):return A.parse_log(text,URL,NOW)

def test_log_transitions_precision_identity_and_repeated_starts():
    rows=logs()
    assert len(rows)==2
    assert rows[0]['started_at']=='2026-07-13T11:13:00-04:00'
    assert rows[0]['ended_at']=='2026-07-13T11:17:00-04:00'
    assert rows[0]['time_precision']=='minute'
    assert rows[0]['outfall_id']=='046' and rows[0]['waterbody_text']=='Little Cuyahoga'
    assert len(rows[0]['raw']['signals'])==3
    assert [r['event_id'] for r in rows]==[r['event_id'] for r in logs()]
    assert rows[0]['volume_gal'] is None

def test_unpaired_start_and_winter_offset():
    r=logs('Rack 03 Overflow Report\nOutfall Number: 3PF00000046  Receiving Water: Little Cuyahoga\n1/13/2026 11:27 1 Overflow Start')[0]
    assert r['started_at'].endswith('-05:00') and r['ended_at'] is None
    assert r['reported_at'] is None

def test_daily_totals_blank_columns_do_not_shift_values():
    rows=A.parse_daily_totals((F/'akron-RacksDailyTotals.txt').read_text(),URL,NOW)
    r=next(r for r in rows if r['raw']['site']=='rack19' and r['started_at']=='2026-01-31')
    assert r['volume_gal']==59436300 and r['volume_text']=='59.4363 MG'
    assert r['time_precision']=='day' and r['ended_at'] is None
    assert not any(r['raw']['site']=='rack10' for r in rows)

def test_matrix_character_spacing_threshold_and_positive_duration_zero_volume():
    rows=A.parse_annual((F/'akron-matrix.pdf').read_bytes(),URL,NOW)
    r=next(r for r in rows if r['outfall_id']=='060' and r['started_at']=='2025-02-08')
    assert r['raw']['duration_h']=='23.0' and r['volume_gal']==0
    r=next(r for r in rows if r['outfall_id']=='078' and r['started_at']=='2025-02-15')
    assert r['volume_gal'] is None and r['volume_text']=='<0.0005 MG'
    assert all(r['ended_at'] is None and r['time_precision']=='day' for r in rows)

def test_map_end_is_observation_bound():
    ev={'attributes':{'name':'CSO3','status':'1'},'start':'2026-07-13T11:14:00-04:00',
        'start_basis':'updatetime','end':'2026-07-13T12:00:00-04:00',
        'end_bounds':['2026-07-13T11:14:00-04:00','2026-07-13T12:00:00-04:00'],
        'first_seen_at':NOW,'last_seen_at':NOW,'statuses':['1']}
    r=AK.to_record('cso3:20260713T1114',ev)
    assert r['ended_at'] is None and r['raw']['observed_end']['at']==ev['end']

def daily():
    r=copy.deepcopy(logs()[0]);r.update(event_id='daily',source_record_id='daily',
        started_at='2026-07-13',ended_at=None,time_precision='day',volume_gal=200000,volume_text='0.2 MG')
    r['raw']={'report_kind':'daily_total','site':'rack03','page':1,'source_text':'0.2'}
    return r

def test_map_identity_and_annual_corrected_volume():
    log=logs()[0];current=copy.deepcopy(log)
    current.update(event_id=AK.SOURCE_ID+':old-map-id',source_record_id='old-map-id',
                   started_at='2026-07-13T11:14:00-04:00',ended_at=None,time_precision='poll')
    current['raw']={'layer':{'name':'CSO3','URL1':URL},'time_zone':'America/New_York'}
    annual=daily();annual.update(event_id='annual',source_record_id='annual',volume_gal=150000,volume_text='0.15 MG')
    annual['raw']['report_kind']='annual'
    rows=A.combine([current],[log,daily(),annual],[])
    assert len(rows)==1 and rows[0]['event_id']==current['event_id']
    assert rows[0]['volume_gal']==150000 and rows[0]['time_precision']=='minute'
    assert rows[0]['ended_at']==log['ended_at']
    assert len(rows[0]['raw']['daily_reports'])==2

def test_daily_volume_not_assigned_to_each_flutter_interval():
    rows=A.combine([],logs()+[daily()],[])
    assert len(rows)==2 and all(r['volume_gal'] is None for r in rows)
    assert sum(len(r['raw'].get('daily_reports',[])) for r in rows)==1

def test_toledo_daily_day_volume_and_outfall():
    rows=T.parse_daily((F/'toledo-daily.txt').read_text(),URL,NOW)
    assert len(rows)==1
    r=rows[0];assert r['outfall_id']=='005' and r['outfall_name']=='Dearborn'
    assert r['volume_gal']==423400 and r['raw']['duration_minutes']=='109'
    assert r['started_at']=='2026-09-05' and r['ended_at'] is None
    assert r['raw'].get('cause') is None
    assert r['event_id']==T.parse_daily((F/'toledo-daily.txt').read_text(),URL,NOW)[0]['event_id']

def test_sso_136_rows_130_site_days_not_invented_episodes():
    rows=T.parse_sso((F/'toledo-sso.txt').read_text(),URL,NOW)
    assert len(rows)==130 and sum(len(r['raw']['observations']) for r in rows)==136
    r=next(r for r in rows if r['outfall_id']=='349' and r['started_at']=='2025-04-02')
    assert r['waterbody_text']=='Heilman Ditch' and r['volume_gal'] is None
    assert [o['volume_mg'] for o in r['raw']['observations']]==['0.0075','0.005']
    assert r['raw']['computed_volume']['gallons']==12500
    assert all(r['ended_at'] is None and r['raw'].get('cause') is None for r in rows)

def test_basement_table_excluded_and_none_water_explicit():
    text='Table 2: SSO Event Information\n4/2/2025  349  None  0.005\nWater In Basement Occurrences - Data Entry Spreadsheet\n4/2/2025  300  Swan Creek  1.0'
    rows=T.parse_sso(text,URL,NOW)
    assert len(rows)==1 and rows[0]['waterbody_text']=='None' and rows[0]['raw']['reached_water'] is False

def test_outage_and_changed_layout_retain_reports(tmp_path):
    path=tmp_path/'s.json';H.store_reports(path,{URL:logs()},NOW)
    class Down:
        def get(self,*args,**kw):raise A.requests.ConnectionError('offline')
    rows,meta=A.refresh_documents([(URL,'log',{})],path,NOW,Down(),force=True)
    assert len(rows)==2 and meta['errors']
    with pytest.raises(ValueError):T.parse_daily('CSO REPORT FOR: 9/5/2026\nNew format',URL,NOW)

def test_existing_oh_links_cover_both_cities():
    for permit,sid in [('OH0023833',AK.SOURCE_ID),('OH0027740',T.SOURCE_ID)]:
        city=copy.deepcopy(logs()[0]);city.update(source_id=sid,npdes_permit=permit,time_precision='day',started_at='2026-07-13')
        epa=copy.deepcopy(city);epa.update(event_id='epa',source_id='echo-cso-events')
        month=copy.deepcopy(city);month.update(event_id='month',source_id='echo-cso-dmr-monthly',time_precision='month')
        assert L.find_duplicates([city,epa,month])=={'epa':city['event_id']}
        assert city['raw']['related_monthly_records'][0]['event_id']=='month'

def test_daily_continuation_page_uses_the_same_headers():
    text='Date                           Basin 02        Basin 12\n1/1/2026 12:00:00 AM             0.5000          0.0000\f1/2/2026 12:00:00 AM             0.2500          0.0000'
    rows=A.parse_daily_totals(text,URL,NOW)
    assert [r['volume_gal'] for r in rows]==[500000,250000]

def test_day_only_site_log_keeps_published_day_precision_and_distinct_pairs():
    text='Ohio Canal Interceptor Tunnel Overflow Report\nOutfall Number: 3PF00000084  Receiving Water: Little Cuyahoga\n4/1/2026 0 Overflow Stop\n4/1/2026 1 Overflow Start\n4/1/2026 0 Overflow Stop\n4/1/2026 1 Overflow Start'
    rows=logs(text)
    assert len(rows)==2 and len({r['event_id'] for r in rows})==2
    assert all(r['started_at']=='2026-04-01' and r['ended_at']=='2026-04-01' and r['time_precision']=='day' for r in rows)

def test_toledo_duration_thousands_separator_is_source_text():
    text='CSO REPORT FOR: 5/6/2025\nNPDES Code #    Regulator Name     Minutes/day     Million Gals of Overflow\n5     Dearborn        1,400        12.0000'
    r=T.parse_daily(text,URL,NOW)[0]
    assert r['raw']['duration_minutes']=='1,400' and r['volume_gal']==12000000

def test_annual_october_cell_and_source_precision_not_rounded():
    rows=A.parse_annual((F/'akron-matrix.pdf').read_bytes(),URL,NOW)
    r=next(r for r in rows if r['outfall_id']=='084')
    assert r['started_at']=='2025-10-07' and r['raw']['duration_h']=='0.99' and r['volume_gal']==7557000

def test_map_all_published_attributes_are_retained():
    doc={'features':[{'attributes':{'name':'CSO3','status':'1','public_new_field':'source text'},'geometry':{}}]}
    assert AK.rows_of(doc)[0]['public_new_field']=='source text'

def test_cssf_title_url_and_annual_alias_are_one_site():
    assert A.site('Cuyahoga Street Storage Facility')==A.site('CSSF')

def test_daily_zero_minutes_and_blank_volume_is_not_a_discharge():
    text='CSO REPORT FOR: 10/26/2021\nNPDES Code #    Regulator Name     Minutes/day     Million Gals of Overflow\n4     Paine                                   0\n6     Main                                  592       2.5200'
    rows=T.parse_daily(text,URL,NOW)
    assert len(rows)==1 and rows[0]['outfall_id']=='006'

def test_exact_outfall_links_preserve_bank_and_river_name_variants():
    city=logs()[0]
    epa=copy.deepcopy(city);epa.update(event_id='epa',source_id='echo-cso-events',waterbody_text='Little Cuyahoga River')
    assert L.find_duplicates([city,epa])=={'epa':city['event_id']}

def test_annual_resolves_unique_map_day_without_inventing_clock():
    current=copy.deepcopy(logs()[0]);current.update(event_id='map',source_record_id='map',
        time_precision='poll',ended_at=None,volume_gal=None)
    current['raw']={'site':'rack03','layer':{'name':'CSO3'}}
    annual=daily();annual['raw']['report_kind']='annual'
    rows=A.combine([current],[annual],[])
    assert len(rows)==1 and rows[0]['event_id']=='map'
    assert rows[0]['volume_gal']==200000 and rows[0]['started_at']=='2026-07-13'
    assert rows[0]['time_precision']=='day' and rows[0]['ended_at'] is None
    assert rows[0]['raw']['map_record']['time_precision']=='poll'

def test_failure_main_retains_history_in_same_akron_feed(tmp_path,monkeypatch):
    path=tmp_path/'akron.json';H.store_reports(path,{URL:logs()},NOW)
    monkeypatch.setattr(AK,'STATE_PATH',path)
    monkeypatch.setattr(AK,'fetch',lambda sess: (_ for _ in ()).throw(A.requests.ConnectionError('offline')))
    class Down:
        headers={}
        def get(self,*a,**kw):raise A.requests.ConnectionError('offline')
    monkeypatch.setattr(AK.requests,'Session',Down)
    writes=[];monkeypatch.setattr(AK,'write_events',lambda sid,rows,**kw:writes.append((rows,kw)))
    assert AK.main([])==1 and len(writes[0][0])==2 and not writes[0][1]['ok']

def test_toledo_year_totals_are_not_dated_events_and_unknown_scan_fails(tmp_path,monkeypatch):
    import hashlib,json
    ref=tmp_path/'reference.json';content=b'checked scan'
    ref.write_text(json.dumps({'sha256':hashlib.sha256(content).hexdigest(),'year':2025,'published_at':'2026-05-01',
        'method':'Checked table','rows':[{'outfall_id':'005','description':'Dearborn','receiving_water':'East Side Maumee River','occurrences':'5','volume_mg':'43.62','page':3}]}))
    monkeypatch.setattr(T,'REFERENCE',ref)
    r=T.parse_annual(content,URL,NOW)[0]
    assert r['event_type']=='annual_total' and r['time_precision']=='year' and r['ended_at'] is None
    with pytest.raises(ValueError):T.parse_annual(b'changed scan',URL,NOW)

def test_contact_and_customer_key_declarations():
    import yaml
    from common import DATA_DIR
    for sid in (AK.SOURCE_ID,T.SOURCE_ID):
        fields=yaml.safe_load((DATA_DIR/'sources'/f'{sid}.yaml').read_text())['raw_fields']
        assert fields['reporter_contact']==fields['customer_identifier']==[]

def test_toledo_source_best_estimate_qualifier_is_kept():
    text='CSO REPORT FOR: 6/2/2019\nNPDES Code #    Regulator Name     Minutes/day     Million Gals of Overflow\n6     Main        1,164        1.0000  * best estimate'
    r=T.parse_daily(text,URL,NOW)[0]
    assert r['volume_gal']==1000000 and r['estimate_flag']=='estimated'
    assert r['raw']['volume_note']=='* best estimate'

def test_zero_annual_cell_corrects_provisional_without_making_zero_events():
    zero=daily();zero.update(volume_gal=0,volume_text='0 MG')
    zero['raw'].update(report_kind='annual',duration_h='0',volume_mg='0',zero_cell=True)
    assert A.combine([],[zero],[])==[]
    r=A.combine([],logs()[:1]+[zero],[])[0]
    assert r['volume_gal']==0 and r['raw']['annual_zero_correction']['source_url']==URL
    assert r['raw']['signals']

def test_matrix_keeps_zero_cells_for_reconciliation_only():
    rows=A.parse_annual((F/'akron-matrix.pdf').read_bytes(),URL,NOW,include_zero=True)
    assert len(rows)==26*12
    assert any(r['raw'].get('zero_cell') for r in rows)

def test_zero_annual_correction_on_unique_poll_is_not_lost():
    current=copy.deepcopy(logs()[0]);current.update(event_id='map',source_record_id='map',time_precision='poll',ended_at=None)
    current['raw']={'site':'rack03','layer':{'name':'CSO3'}}
    zero=daily();zero.update(volume_gal=0,volume_text='0 MG');zero['raw'].update(report_kind='annual',zero_cell=True)
    r=A.combine([current],[zero],[])[0]
    assert r['raw']['annual_zero_correction'] and r['event_id']=='map'

def test_toledo_is_discoverable_by_existing_makefile_feed_rule():
    import re
    assert re.search(r'__name__ == .__main__.',Path(T.__file__).read_text())

def test_historical_magnolia_water_uses_cited_source_not_location_guess():
    row=T.parse_daily('CSO REPORT FOR: 2/6/2019\n26     Magnolia        60        0.0120',URL,NOW)[0]
    r=T.combine([row],[])[0]
    assert r['waterbody_text']=='West-side Maumee River'
    assert '2019-City-of-Toledo' in r['raw']['water_basis']['url']
    assert r['raw']['water_basis']['page']==3 and r['lat'] is None

def test_shared_daily_volume_has_dated_public_summary_on_one_interval():
    rows=A.combine([],logs()+[daily()],[])
    summaries=[r['raw'].get('daily_report_summary') for r in rows if r['raw'].get('daily_report_summary')]
    assert len(summaries)==1 and '2026-07-13' in summaries[0] and '0.2 MG' in summaries[0]
    assert all(r['volume_gal'] is None for r in rows)

def test_map_and_same_day_unclosed_log_share_identity_without_invented_end():
    log=logs('Rack 03 Overflow Report\nOutfall Number: 3PF00000046  Receiving Water: Little Cuyahoga\n7/13/2026 11:13 1 Overflow Start')[0]
    current=copy.deepcopy(log);current.update(event_id='map',source_record_id='map',started_at='2026-07-13T11:14:00-04:00',time_precision='poll',status='ongoing')
    current['raw']={'site':'rack03','layer':{'name':'CSO3'}}
    rows=A.combine([current],[log],[])
    assert len(rows)==1 and rows[0]['event_id']=='map'
    assert rows[0]['started_at']==log['started_at'] and rows[0]['ended_at'] is None
