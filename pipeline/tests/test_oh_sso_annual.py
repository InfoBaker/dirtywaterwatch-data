"""Operator SSO source precision, identity, retention and cross-source links."""
import copy
import pytest
from ingest import oh_sso_annual as S
from ingest import oh_cso_history as H
from build import oh_cso_links as L
NOW='2026-11-28T23:00:00Z'
URL='https://example.org/annual.pdf'
OP={'id':'example','name':'Example Ohio utility','permit':'OH0012345'}

def obs(**kw):
    row={'date':'07/01/2025','site':'301','water':'Example Creek','volume':'<0.001','unit':'MG','cause':'Debris in line','page':2,'source_text':'Synthetic public table row'}
    row.update(kw);return row

def test_stable_identity_not_url_row_order_volume_or_fetch_time():
    a=S.normalize([obs(),obs(date='07/03/2025',site='302')],OP,URL,NOW)
    b=S.normalize([obs(date='07/03/2025',site='302'),obs(volume='0.002')],OP,URL+'?rev=2','2026-11-29T00:00:00Z')
    assert {r['event_id'] for r in a}=={r['event_id'] for r in b}
    r=a[0]
    assert r['started_at']=='2025-07-01' and r['time_precision']=='day'
    assert r['ended_at'] is None and r['published_at'] is None and r['reported_at'] is None
    assert r['volume_gal'] is None and r['volume_text']=='<0.001 MG'
    assert r['raw']['cause']=='Debris in line' and r['waterbody_text']=='Example Creek'

def test_clock_zone_end_only_if_published_and_unit_conversion():
    r=S.normalize([obs(date='01/02/2025',time='14:35',end_date='01/02/2025',end_time='16:00',volume='0.034')],OP,URL,NOW)[0]
    assert r['started_at']=='2025-01-02T14:35:00-05:00'
    assert r['ended_at']=='2025-01-02T16:00:00-05:00' and r['time_precision']=='minute'
    assert r['volume_gal']==34000 and r['volume_text']=='0.034 MG'
    summer=S.normalize([obs(time='14:35',duration='2 hours')],OP,URL,NOW)[0]
    assert summer['started_at'].endswith('-04:00') and summer['ended_at'] is None

def test_explicit_event_identity_groups_repeated_days_without_summing_into_source_total():
    rows=S.normalize([obs(event_key='incident-17'),obs(date='07/02/2025',event_key='incident-17',volume='0.002')],OP,URL,NOW)
    assert len(rows)==1 and len(rows[0]['raw']['observations'])==2
    assert rows[0]['volume_gal'] is None and rows[0]['ended_at'] is None
    assert len(S.normalize([obs(),obs(date='07/02/2025')],OP,URL,NOW))==2

def test_no_water_and_inspections_not_discharge_events():
    rows=S.normalize([obs(water='None'),obs(site='302',record_kind='basement'),obs(site='303',record_kind='inspection')],OP,URL,NOW)
    assert len(rows)==1 and rows[0]['raw']['reached_water'] is False
    assert rows[0]['waterbody_text']=='None' and not rows[0]['water_slugs']

def test_invalid_dates_and_missing_identity_are_review_errors():
    with pytest.raises(ValueError):S.normalize([obs(date='01/01/1970')],OP,URL,NOW)
    with pytest.raises(ValueError):S.normalize([obs(site=None)],OP,URL,NOW)

def test_outage_keeps_last_good_documents(tmp_path):
    path=tmp_path/'state.json';rows=S.normalize([obs()],OP,URL,NOW)
    H.store_reports(path,{URL:rows},NOW)
    class Down:
        def get(self,*a,**kw):raise S.requests.ConnectionError('offline')
    got,meta=S.refresh_documents([{'url':URL,'operator':OP,'format':'epa4238'}],path,NOW,Down(),force=True,pause=False)
    assert got==rows and meta['errors']

def test_same_event_echo_link_and_monthly_context_use_existing_ohio_linker():
    city=S.normalize([obs(volume='0.001')],OP,URL,NOW)[0]
    echo=copy.deepcopy(city);echo.update(event_id='echo',source_id='fed-echo-sewer-overflow-bypass-events')
    month=copy.deepcopy(echo);month.update(event_id='month',started_at='2025-07-01',time_precision='month')
    assert L.find_duplicates([city,echo,month])=={'echo':city['event_id']}
    assert city['raw']['related_monthly_records'][0]['event_id']=='month'

def test_cincinnati_poll_is_linked_only_inside_published_interval():
    city=S.normalize([obs(site='422',time='10:00',end_date='07/01/2025',end_time='12:00',event_type='cso')],dict(OP,id='cincinnati'),URL,NOW)[0]
    live=copy.deepcopy(city);live.update(event_id='live',source_id='oh-msdgc-cso-activity-map',started_at='2025-07-01T11:00:00-04:00',ended_at=None,time_precision='poll')
    assert L.find_duplicates([city,live])=={'live':city['event_id']}
    live['started_at']='2025-07-01T13:00:00-04:00'
    assert L.find_duplicates([city,live])=={}

def test_empty_or_scanned_table_not_misreported_as_zero():
    text='Table 2: SSO Event Information\nIf no receiving water enter None\n'
    with pytest.raises(ValueError):S.parse_epa4238(text,OP,URL,NOW)

def test_table1_elimination_and_basement_rows_are_not_events():
    text='''Table 1: SSO Identification
301  Example location  Example Creek  01/01/2024
Table 2: SSO Event Information
07/01/25  301  Example Creek  0.034
Table 3: Water In Basement Occurrences
07/02/25  302  None  0.1
'''
    rows=S.parse_epa4238(text,OP,URL,NOW)
    assert len(rows)==1 and rows[0]['ended_at'] is None and rows[0]['volume_gal']==34000

def test_heights_matrix_keeps_indicated_overflows_not_inspection_or_missing_blocks():
    pages=[[(10,100,'DATE'),(120,100,'7/1/2025'),(180,100,'7/2/2025'),
            (10,80,'CH-1'),(40,80,'Example site'),(120,80,'B'),(180,80,'N'),
            (10,60,'CH-2'),(40,60,'Second site'),(120,60,'NB'),(180,60,'MONITOR')],
           [(120,100,'7/3/2025'),(180,100,'7/4/2025'),(120,80,'B'),(180,80,'N'),(120,60,'N'),(180,60,'N')]]
    obs,issues=S.heights_observations(pages)
    assert len([o for o in obs if o.get('record_kind')=='no_overflow'])==4
    obs=[o for o in obs if o.get('record_kind')!='no_overflow']
    assert [(o['site'],o['date']) for o in obs]==[('CH-1','7/1/2025'),('CH-1','7/3/2025')]
    assert all(o['indication']=='B' and not o.get('time') for o in obs)


def test_cincinnati_notifications_repeat_discharge_date_not_extra_events():
    text='''MSD Unauthorized Discharge Notifications
Location  Date of Discharge  Date of Notification  Disposition
CSO-422  06/23/2026  07/01/2026  MSD
CSO-422  06/23/2026  07/02/2026  MSD
PSO-676  07/05/2026  07/06/2026  MSD
'''
    rows=S.parse_cincinnati(text,dict(OP,id='cincinnati'),URL,NOW)
    assert len(rows)==2
    r=next(r for r in rows if r['outfall_id']=='422')
    assert r['started_at']=='2026-06-23' and r['reported_at']=='2026-07-01'
    assert len(r['raw']['observations'])==2 and r['ended_at'] is None
    assert r['event_type']=='cso' and r['raw']['cause'] is None


def test_leading_decimal_volume_and_raw_label_are_preserved():
    row=S.normalize([obs(volume='.003',volume_text='Estimated .003 MG')],OP,URL,NOW)[0]
    assert row['volume_gal']==3000 and row['volume_text']=='Estimated .003 MG'
    text='Table 2: SSO Event Information\n04-15-21  301  Example Creek  .003\n'
    assert S.parse_epa4238(text,OP,URL,NOW)[0]['volume_gal']==3000


def test_dry_land_report_cannot_be_linked_to_a_water_discharge():
    city=S.normalize([obs(water=None,reached_water=False)],OP,URL,NOW)[0]
    echo=copy.deepcopy(city);echo.update(event_id='echo',source_id='fed-echo-sewer-overflow-bypass-events',waterbody_text='Example Creek');echo['raw']={}
    assert L.find_duplicates([city,echo])=={}


def test_cincinnati_non_cso_cannot_inherit_the_cso_permit():
    text='MSD Unauthorized Discharge Notifications\nPSO-676  07/05/2026  07/06/2026  MSD\n'
    assert S.parse_cincinnati(text,OP,URL,NOW)[0]['npdes_permit'] is None


def test_changed_scan_does_not_apply_stale_reviewed_rows():
    with pytest.raises(ValueError):
        S.parse_document(b'%PDF changed',{'operator':OP,'url':URL,'format':'reviewed','sha256':'old','observations':[obs()]},NOW)


def test_index_links_and_retention_across_an_index_outage(tmp_path):
    op=dict(OP,indexes=[{'url':'https://example.org/reports/','match':r'SSO.*report'}],default_format='epa4238',documents=[])
    class Up:
        def get(self,*a,**kw):
            class R:
                content=b'<a href="2025.pdf">2025 SSO annual report</a><a href="water.pdf">Drinking water</a>'
                def raise_for_status(self):pass
            return R()
    path=tmp_path/'indexes.json'
    docs,meta=S.collect_documents({'operators':[op]},path,NOW,Up(),pause=False)
    assert [d['url'] for d in docs]==['https://example.org/reports/2025.pdf'] and not meta['errors']
    class Down:
        def get(self,*a,**kw):raise S.requests.ConnectionError('offline')
    held,meta=S.collect_documents({'operators':[op]},path,NOW,Down(),pause=False)
    assert [d['url'] for d in held]==[d['url'] for d in docs] and meta['errors']


def test_explicit_source_time_basis_and_second_end_precision():
    row=S.normalize([obs(time='12:00:01',end_date='07/01/2025',end_time='12:01:02',time_basis='Estimated by the operator')],OP,URL,NOW)[0]
    assert row['raw']['ended_at_precision']=='second'
    assert 'Estimated by the operator' in row['raw']['time_note']


def test_receiving_water_crosswalk_requires_the_source_site_id_and_name():
    op=dict(OP,sites={'301':{'site_name':'Example site','water':'Named Brook','source_url':'https://example.org/sites.pdf','page':5}})
    r=S.normalize([obs(water=None,site_name='Example site')],op,URL,NOW)[0]
    assert r['waterbody_text']=='Named Brook' and r['raw']['water_basis']['page']==5
    r=S.normalize([obs(water=None,site_name='Different site')],op,URL,NOW)[0]
    assert r['waterbody_text'] is None


def test_cincinnati_partial_native_text_marks_a_missing_month_for_review():
    text='''Sanitary Sewer Overflow Monitoring Monthly Report For January 2025
\fMSD Unauthorized Discharge Notifications
CSO-422  01/02/2025  01/03/2025  MSD
\fSEWER BACKUP INVESTIGATIONS
\fSanitary Sewer Overflow Monitoring Monthly Report For February 2025
\fAppendix D
\fSEWER BACKUP INVESTIGATIONS
'''
    r=S.parse_cincinnati(text,OP,URL,NOW)[0]
    assert r['raw']['review_issues']


def test_later_cumulative_report_wins_over_later_fetch_of_an_older_report():
    old=S.normalize([obs(volume='1')],OP,URL,'2026-11-29T00:00:00Z')[0]
    latest=S.normalize([obs(volume='2')],OP,URL+'?new',NOW)[0]
    old['raw']['report_period']='2024';latest['raw']['report_period']='2025'
    got=S.combine([old,latest])[0]
    assert got['volume_gal']==2000000 and got['raw']['other_documents'][0]['source_url']==URL


def test_source_end_before_start_is_preserved_for_review_without_inventing_pm():
    row=S.normalize([obs(time='11:23',end_date='07/01/2025',end_time='1:32')],OP,URL,NOW)[0]
    assert row['ended_at'] is None and row['raw']['observations'][0]['end_time']=='1:32'
    assert row['raw']['review_issues'] and 'precedes' in row['raw']['time_note']


def test_midnight_continuation_is_one_event_with_its_source_total():
    a=obs(date='02/09/2020',time='5:00 PM',end_date='02/10/2020',end_time='12:00 AM',event_key='incident-1',volume='43522',unit='gallons',source_total={'value':'65256','unit':'gallons','cell':'Sheet1!I15'})
    b=obs(date='02/10/2020',time='12:00 AM',end_date='02/10/2020',end_time='4:00 AM',event_key='incident-1',volume='21734',unit='gallons')
    row=S.normalize([a,b],OP,URL,NOW)[0]
    assert row['volume_gal']==65256 and row['ended_at']=='2020-02-10T04:00:00-05:00'
    assert len(row['raw']['observations'])==2 and row['raw']['source_total']['cell']=='Sheet1!I15'


def test_date_only_end_on_clock_start_day_does_not_invent_an_end_clock():
    row=S.normalize([obs(time='14:00',end_date='07/01/2025')],OP,URL,NOW)[0]
    assert row['ended_at']=='2025-07-01' and row['raw']['ended_at_precision']=='day'
    assert not row['raw'].get('review_issues')


def test_day_report_links_poll_evidence_without_claiming_exact_event_identity():
    city=S.normalize([obs(site='422',event_type='cso')],dict(OP,id='cincinnati'),URL,NOW)[0]
    live=copy.deepcopy(city);live.update(event_id='live',source_id='oh-msdgc-cso-activity-map',started_at='2025-07-01T11:00:00-04:00',time_precision='poll')
    assert L.find_duplicates([city,live])=={}
    assert city['raw']['related_poll_records'][0]['event_id']=='live'
    assert 'not enough' in city['raw']['related_poll_records'][0]['basis']


@pytest.mark.parametrize('site',['MH-12345001','MH#12345001'])
def test_cincinnati_published_manhole_id_is_not_replaced_by_an_address_hash(site):
    text=f'MSD Unauthorized Discharge Notifications\n{site}  10/29/2025  10/30/2025  MSD\n'
    row=S.parse_cincinnati(text,OP,URL,NOW)[0]
    assert row['outfall_id']==site and row['npdes_permit'] is None


def test_cincinnati_explicit_test_location_is_a_review_issue_not_an_event():
    text='MSD Unauthorized Discharge Notifications\nCSO-422  12/30/2025  12/30/2025  MSD\nCSO-TEST  12/30/2025  12/30/2025  MSD\n'
    rows=S.parse_cincinnati(text,OP,URL,NOW)
    assert len(rows)==1 and rows[0]['raw']['review_issues']


def test_operator_correction_identifying_a_non_sso_structure_prevents_water_discharge():
    op=dict(OP,non_discharge_sites={'301':{'site_name':'Example divider','reason':'Field check confirmed no SSO connection','source_url':URL,'page':9}})
    row=S.normalize([obs(site_name='Example divider')],op,URL,NOW)[0]
    assert row['event_type']=='unknown' and row['raw']['reached_water'] is False
    assert row['raw']['non_discharge_basis']['source_url']==URL
    other=S.normalize([obs(site_name='Different structure')],op,URL,NOW)[0]
    assert other['event_type']=='sso'


def test_heights_annual_activation_cells_have_water_and_keep_summary_disagreement():
    text='''2018 Annual Report
Appendix B - SSO Activation Summary
 Event 1 Event 2
 1/12/2018 1/23/2018
 CH-1  Named Brook  2  1  50%  Block Yes  Flow Meter Yes
 CH-2  Second Brook  2  0  0%  Not Checked -  Block No
'''
    rows=S.parse_heights_annual(text,OP,URL,NOW)
    assert len([r for r in rows if r['raw'].get('no_overflow')])==1
    rows=[r for r in rows if not r['raw'].get('no_overflow')]
    assert len(rows)==2 and {r['waterbody_text'] for r in rows}=={'Named Brook'}
    assert all(r['ended_at'] is None and r['time_precision']=='day' for r in rows)
    assert rows[0]['raw']['review_issues']
    assert {r['raw']['observations'][0]['measurement'] for r in rows}=={'Block','Flow Meter'}


def test_unreadable_report_is_not_downloaded_again_on_every_hourly_index_refresh(tmp_path):
    class Down:
        calls=0
        def get(self,*a,**kw):
            self.calls+=1
            raise S.requests.ConnectionError('offline')
    session=Down();path=tmp_path/'state.json';docs=[{'url':URL,'operator':OP,'format':'epa4238'}]
    S.refresh_documents(docs,path,NOW,session,pause=False)
    rows,meta=S.refresh_documents(docs,path,'2026-11-29T00:00:00Z',session,pause=False)
    assert session.calls==1 and meta['errors'] and not rows
    S.refresh_documents(docs,path,'2026-12-06T00:00:00Z',session,pause=False)
    assert session.calls==2
