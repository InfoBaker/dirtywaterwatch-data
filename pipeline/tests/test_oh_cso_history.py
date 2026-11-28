"""Annual table excerpts; source precision, identities and failure retention."""
import copy
import pytest
from ingest import oh_neorsd_cso as NE, oh_lakewood_cso as LW
from ingest import oh_cso_history as H
NOW = '2026-11-28T15:00:00Z'
NE_TEXT = '''CSO 001
Receiving Water: Lake Erie
Location: Easterly WWTP
Treatment: Influent Screening available
Potentially Impacted Public Access Area: N/A
Appendix C
CSO Discharge Details
CSO Site   CSO Event   Dry or   Estimated   Event   Overflow   Site   Cause   Comments
CSO 001    1/1/2025    Wet    0.04    6.45    75.0    Monitored    Wet Weather Response
CSO 001    1/1/2025    Wet    0.04    1.00    < 0.1    Modelled    Wet Weather Response
CSO 201    10/8/2025   Dry    0.00    Unknown    Unknown    Observed    Non-typical flow at CSO-201    Cause unknown.
                                                                                                              Details not available.
'''
LW_TEXT = '''Table 2. Wet Weather Events Producing CSOs
Event 1 1 2: 0.12 in. Total Rain
Location    Event Start    Event End    Total Volume (MG)    Duration (Hrs)
CSO-052    12/31/24 11:55 PM    1/1/25 1:25 AM    0.26    1.5
CSO-056B   2/6/25 1:05 AM      2/6/25 4:45 AM    0.24    3.7
'''
LW_OLD = '''Table 2
Wet Weather Events Producing CSOs
Event Location Event Start Event End Total Volume (MG) Duration (Hrs) Total Rain (in)
 11,2   LEWS 1040   1/9/24 6:15 AM    1/9/24 3:15 PM    0.03    9.0    0.41
        CSO-052     1/9/24 6:45 AM    1/9/24 10:10 AM   0.07    3.4
'''
def ne(text=NE_TEXT):
    return H.parse_neorsd(text, 'https://www.neorsd.org/annual-2025.pdf', NOW)
def lw(text=LW_TEXT):
    return H.parse_lakewood(text, 'https://cso.lakewoodoh.gov/annual-2025.pdf', NOW)

def test_neorsd_day_precision_fields_and_same_day_rows():
    rows = ne()
    assert len(rows) == 3 and len({r['event_id'] for r in rows}) == 3
    a, b, c = rows
    assert a['started_at'] == '2025-01-01' and a['ended_at'] is None
    assert a['time_precision'] == 'day' and a['raw']['time_zone'] == 'America/New_York'
    assert a['volume_gal'] == 75000000 and a['volume_text'] == '75.0 MG'
    assert a['raw']['duration_h'] == '6.45' and a['raw']['cause'] == 'Wet Weather Response'
    assert a['waterbody_text'] == 'Lake Erie'
    assert b['volume_gal'] is None and b['volume_text'] == '< 0.1 MG'
    assert c['raw']['duration_h'] == 'Unknown' and c['volume_gal'] is None
    assert c['raw']['cause'] == 'Non-typical flow at CSO-201'
    assert 'Details not available.' in c['raw']['comments']
    assert all(r['published_at'] is None and r['reported_at'] is None for r in rows)
    assert [r['event_id'] for r in ne()] == [r['event_id'] for r in rows]

def test_lakewood_old_and_new_layout_source_duration_and_zone():
    a, b = lw()
    assert a['source_record_id'] == 'cso-052:20241231T2355'
    assert a['started_at'] == '2024-12-31T23:55:00-05:00'
    assert a['ended_at'] == '2025-01-01T01:25:00-05:00'
    assert a['raw']['duration_h'] == '1.5' and a['volume_gal'] == 260000
    assert a['raw']['rainfall_in'] == '0.12' and a['raw']['cause'] == 'Wet Weather'
    assert b['outfall_name'] == 'CSO-056B' and b['outfall_id'] is None
    old = lw(LW_OLD)
    assert len(old) == 2 and old[0]['raw']['rainfall_in'] == '0.41'
    assert lw(LW_TEXT.replace('2/6/25', '7/6/25'))[1]['started_at'].endswith('-04:00')

def test_unreadable_dated_rows_fail_instead_of_silent_loss():
    with pytest.raises(ValueError): ne(NE_TEXT.replace('75.0', 'BROKEN'))
    with pytest.raises(ValueError): lw(LW_TEXT.replace('0.26', 'BROKEN'))
    with pytest.raises(ValueError): lw('unrelated page')

def test_annual_lakewood_merges_map_id_and_links_end_only(tmp_path):
    cards = [{'site':'CSO-052','event_status':'Completed','start':'12/31/2024 11:55 PM',
              'end':'1/1/2025 1:25 AM','volume':'0.25 million gallons','water':'Lake Erie'}]
    original, _ = LW.run(cards, NOW, tmp_path/'s.json', registry=[])
    end = copy.deepcopy(original[0]); end.update(event_id=LW.SOURCE_ID+':cso-052:end:20250101T0125',
                                                source_record_id='cso-052:end:20250101T0125',started_at=None)
    merged = H.combine(original+[end], lw(), [])
    same = next(r for r in merged if r['event_id'] == original[0]['event_id'])
    assert same['volume_gal'] == 260000 and same['waterbody_text'] == 'Lake Erie'
    assert same['raw']['annual_reports'] and same['raw']['map_record']
    assert next(r for r in merged if r['event_id']==end['event_id'])['duplicate_of']==same['event_id']
    assert len(H.combine(original+[end], lw(), [])) == len(merged)

def test_neorsd_overlap_keeps_existing_id_and_day_precision():
    annual = ne()[:1]
    live = copy.deepcopy(annual[0]); live.update(source_record_id='001:wet:2025-01-01T06:00:00Z',
        event_id=NE.SOURCE_ID+':001:wet:2025-01-01T06:00:00Z',started_at='2025-01-01T06:00:00Z',time_precision='minute')
    live['raw'] = {'weather':'wet weather','time_zone':'America/New_York'}
    rows = H.combine([live], annual, [])
    assert next(r for r in rows if r['event_id']==annual[0]['event_id'])['duplicate_of']==live['event_id']
    assert next(r for r in rows if r['event_id']==annual[0]['event_id'])['time_precision']=='day'
    rows = H.combine([live], ne()[:2], [])
    assert not any(r.get('duplicate_of') for r in rows)

def test_annual_state_retained_on_failure(tmp_path):
    path = tmp_path/'s.json'
    H.store_reports(path, {'https://example.org/report.pdf':ne()}, NOW)
    class Down:
        def get(self,*a,**kw): raise H.requests.ConnectionError('offline')
    rows, meta = H.refresh('neorsd', NE.PAGE_URL, path, NOW, Down(), force=True)
    assert len(rows)==3 and meta['errors']
    assert [r['event_id'] for r in H.held(path)] == [r['event_id'] for r in rows]

def test_existing_bound_is_not_exported_as_reported_end():
    ev={'site':'CSO-052','start':'2025-01-01T10:00:00-05:00','end':'2025-01-02T10:00:00-05:00',
        'end_basis':'bound','first_seen_at':NOW,'last_seen_at':NOW}
    r=LW.to_record('cso-052:20250101T1000',ev,{})
    assert r['ended_at'] is None and r['raw']['estimated_end']['at']==ev['end']

def test_unknown_monitor_row_is_not_a_confirmed_overflow():
    text=NE_TEXT.replace('75.0', 'See').replace('6.45', 'See')
    r=ne(text)[0]
    assert r['event_type']=='unknown' and r['volume_gal'] is None and r['ended_at'] is None
    assert r['raw']['duration_h']=='See Comment'


def test_lakewood_24_hour_time_and_repeated_source_row_kept_as_citations():
    old=LW_OLD.replace('1/9/24 6:15 AM','1/9/24 06:15').replace('1/9/24 3:15 PM','1/9/24 15:15')
    rows=lw(old)
    assert rows[0]['ended_at']=='2024-01-09T15:15:00-05:00'
    repeated=H.combine([], rows+rows, [])
    assert len(repeated)==2
    assert len(repeated[0]['raw']['annual_reports'])==2


def test_failed_pdf_retains_previous_rows_and_reports_error(tmp_path,monkeypatch):
    path=tmp_path/'s.json';url='https://www.neorsd.org/2025-CSO-annual-notice.pdf'
    H.store_reports(path,{url:ne()},NOW)
    class Response:
        content=b'broken PDF'
        def raise_for_status(self): pass
    class Session:
        def get(self,*a,**kw): return Response()
    monkeypatch.setattr(H,'pdf_text',lambda content: 'changed layout')
    rows,meta=H.refresh('neorsd',NE.PAGE_URL,path,NOW,Session(),force=True,page=f'<a href="{url}">Annual</a>')
    assert len(rows)==3 and url in meta['errors']


def test_reader_includes_retained_annual_history_when_current_feed_is_down(tmp_path):
    path=tmp_path/'ne.json';H.store_reports(path,{'url':ne()},NOW)
    a,_=NE.run({},NOW,path)
    b,_=NE.run({},NOW,path)
    assert len(a)==3 and [r['event_id'] for r in a]==[r['event_id'] for r in b]
    path=tmp_path/'lw.json';H.store_reports(path,{'url':lw()},NOW)
    a,_=LW.run([],NOW,path,registry=[])
    assert len(a)==2

def test_neorsd_keeps_published_fields_including_editor_keys():
    doc={'features':[{'attributes':{'CSONUMBER':'CSO-001','CREATED_USER':'synthetic-account',
          'CAUSE':'Published cause','LAST_EDITED_DATE':1234},'geometry':{}}]}
    row=NE.rows_of(doc,'metered')[0]
    assert row['CAUSE']=='Published cause' and row['CREATED_USER']=='synthetic-account'

def test_refresh_only_fetches_new_or_due_reports_and_keeps_removed_report(tmp_path,monkeypatch):
    url='https://www.neorsd.org/2025-CSO-annual-notice.pdf';path=tmp_path/'s.json'
    H.store_reports(path,{url:ne()},NOW)
    class Session:
        def get(self,*a,**kw): raise AssertionError('fresh PDF must not be fetched again')
    rows,meta=H.refresh('neorsd',NE.PAGE_URL,path,NOW,Session(),page=f'<a href="{url}">Annual</a>')
    assert len(rows)==3 and meta['fetched']==[] and not meta['errors']
    rows,meta=H.refresh('neorsd',NE.PAGE_URL,path,NOW,Session(),page='No annual links')
    assert len(rows)==3 and meta['errors']

def test_wrapped_cause_and_comment_remain_separate_source_fields():
    text='''Appendix C
CSO Discharge Details
CSO 040   9/5/2025   Dry   0.00   Unknown   Unknown   Observed    Non-typical flow at Kingsbury    Cause unknown.
                                                                Run Netting Facility (CSO-       Details not available.
                                                                040)
'''
    r=ne(text)[0]
    assert r['raw']['cause']=='Non-typical flow at Kingsbury Run Netting Facility (CSO- 040)'
    assert r['raw']['comments']=='Cause unknown. Details not available.'

def test_malformed_live_layer_retains_archive(tmp_path,monkeypatch):
    path=tmp_path/'state.json';H.store_reports(path,{'url':ne()},NOW)
    monkeypatch.setattr(NE,'STATE_PATH',path)
    monkeypatch.setattr(NE,'fetch',lambda session:{4:{},5:{}})
    monkeypatch.setattr(H,'refresh',lambda *a,**k:(H.held(path),{'errors':{}}))
    written=[]
    monkeypatch.setattr(NE,'write_events',lambda sid,recs,**kw:written.append((recs,kw)))
    assert NE.main([])==1
    assert len(written[0][0])==3 and written[0][1]['ok'] is False

def test_lakewood_meter_suffix_is_preserved_and_not_silently_skipped():
    text=LW_TEXT.replace('CSO-056B','RRES 1165B')
    rows=lw(text)
    assert len(rows)==2 and rows[1]['outfall_name']=='RRES 1165B'
    assert rows[1]['outfall_id'] is None

def test_lakewood_timestamp_wrapped_above_site_row():
    text='''Wet Weather Events Producing CSOs
                    11/17/23 12:15
LEWS 1070                 PM        11/17/23 5:25 PM    0.03    5.2
'''
    rows=lw(text)
    assert len(rows)==1 and rows[0]['started_at']=='2023-11-17T12:15:00-05:00'
    assert '11/17/23 12:15\n' in rows[0]['raw']['source_text']
