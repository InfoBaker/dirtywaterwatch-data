"""Regressions for Cleveland Heights' saved monitoring matrices."""
import os
from pathlib import Path
from datetime import datetime, timezone, timedelta
import pytest
from common import read_json, ROOT
from ingest import oh_sso_annual as S
from ingest import oh_cso_history as H
from build import status

NOW='2026-11-28T23:00:00Z'
OP={'id':'heights','name':'Cleveland Heights'}
URL='https://example.org/matrix.pdf'

def matrix(value='B'):
    return [[(10,100,'DATE'),(120,100,'8/29/2018'),(180,100,'9/1/2018'),
             (10,80,'CH-38'),(40,80,'Example site'),(120,80,value)]]

def rows(value, period):
    obs,_=S.heights_observations(matrix(value))
    result=S.normalize(obs,OP,URL,NOW)
    for r in result:r['raw']['report_period']=period
    return result

def test_explicit_negative_corrects_same_identity_but_absence_retains(tmp_path):
    old=rows('B','2018');new=rows('N','2026-10')
    assert new and new[0]['event_id']==old[0]['event_id']
    assert new[0]['event_type']=='unknown' and new[0]['raw']['reached_water'] is False
    assert not status.event_intervals(new[0],'OH',datetime.now(timezone.utc))
    assert S.combine(new+old)[0]['event_type']=='unknown'
    path=tmp_path/'state.json';H.store_reports(path,{URL:old},NOW)
    H.store_reports(path,{URL:[]},NOW)
    assert H.held(path)[0]['event_type']=='sso'
    H.store_reports(path,{URL:new},NOW)
    assert H.held(path)[0]['event_type']=='unknown'

@pytest.mark.parametrize('value',['B-200gpm','A-200GPM'])
def test_flow_annotations_keep_indication_and_rate_not_volume(value):
    obs,_=S.heights_observations(matrix(value))
    assert len(obs)==1 and obs[0]['indication']==value
    row=S.normalize(obs,OP,URL,NOW)[0]
    assert row['event_type']=='sso' and row['volume_gal'] is None
    assert value in row['raw']['source_text']

def test_missing_date_column_fails_instead_of_using_distant_header():
    pages=matrix();pages[0].append((300,80,'B'))
    with pytest.raises(ValueError,match='date column'):S.heights_observations(pages)

def test_site_identity_is_never_borrowed_from_another_row():
    pages=matrix();pages[0].extend([(40,60,'Example site'),(120,60,'B')])
    obs,issues=S.heights_observations(pages)
    assert len(obs)==1 and issues

def test_day_start_has_exactly_72_hour_caution(monkeypatch):
    monkeypatch.setattr(status,'_RULES',read_json(ROOT/'data/rules.json',{}))
    intervals=status.event_intervals(rows('B','2018')[0],'OH',datetime(2018,8,30,tzinfo=timezone.utc))
    caution=next(i for i in intervals if i['rule']=='day_start_caution')
    assert caution['end']-caution['start']==timedelta(hours=72)
    assert status.status_at(intervals,caution['start']+timedelta(hours=71))[0]=='yellow'
    assert status.status_at(intervals,caution['end'])[0]=='unresolved'

@pytest.fixture
def saved():
    path=os.environ.get('OH_SSO_SAVED')
    if not path:pytest.skip('Set OH_SSO_SAVED for saved-answer integration replay')
    return Path(path)

def test_saved_april_may_headers_and_september_observation(saved):
    for month in ('04','05'):
        got=S.parse_heights((saved/f'live/heights-2018-{month}.pdf').read_bytes(),OP,URL,NOW)
        positive=[r for r in got if r['event_type']=='sso' and r['outfall_id']=='CH-1']
        assert [r['started_at'] for r in positive]==['2016-09-12']

def test_saved_2017_flow_annotations(saved):
    got=S.parse_heights((saved/'live/heights-2017.pdf').read_bytes(),OP,URL,NOW)
    for site,date,value in [('CH-8','2016-02-24','B-200gpm'),('CH-5','2016-03-28','A-200GPM'),('CH-7','2016-03-28','A-200GPM')]:
        r=next(r for r in got if r['outfall_id']==site and r['started_at']==date)
        assert r['raw']['observations'][0]['indication']==value and r['volume_gal'] is None

def test_saved_october_negative_corrections(saved):
    got=S.parse_heights((saved/'live/heights-2026-10.pdf').read_bytes(),OP,URL,NOW)
    for site in ('CH-38','CH-45'):
        r=next(r for r in got if r['outfall_id']==site and r['started_at']=='2018-08-29')
        assert r['event_type']=='unknown' and r['raw']['reached_water'] is False
        assert r['raw']['observations'][0]['page']==25


def test_annual_explicit_no_is_a_correction_not_an_omission():
    text='SSO Activation Summary\n 8/29/2018 9/1/2018\n CH-38  Example Brook  2  0  0%  Block No  Not Checked -\n'
    got=S.parse_heights_annual(text,OP,URL,NOW)
    assert len(got)==1 and got[0]['event_type']=='unknown'
    assert got[0]['raw']['observations'][0]['indication']=='No'


def test_cache_busting_parameters_share_failed_retry_schedule(tmp_path):
    class Down:
        calls=0
        def get(self,*args,**kwargs):
            self.calls+=1
            raise S.requests.ConnectionError('offline')
    session=Down();path=tmp_path/'state.json'
    for suffix in ('?t=1&v=2','?ts=3&_=4'):
        S.refresh_documents([{'url':URL+suffix,'operator':OP,'format':'heights'}],path,NOW,session,pause=False)
    assert session.calls==1


def test_decoded_and_split_headers_from_pdf_font():
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, ArrayObject, NumberObject, DecodedStreamObject
    import io
    writer=PdfWriter();page=writer.add_blank_page(300,200)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica'),
        NameObject('/Encoding'):DictionaryObject({NameObject('/Type'):NameObject('/Encoding'),NameObject('/BaseEncoding'):NameObject('/WinAnsiEncoding'),
            NameObject('/Differences'):ArrayObject([NumberObject(120),NameObject('/two')])})})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
    stream=DecodedStreamObject();stream.set_data(b'BT /F1 8 Tf 1 0 0 1 120 100 Tm (9/1x/x016) Tj 1 0 0 1 180 100 Tm (9) Tj 1 0 0 1 182 100 Tm (/17/2016) Tj 1 0 0 1 10 80 Tm (CH-1) Tj 1 0 0 1 40 80 Tm (Example site) Tj 1 0 0 1 120 80 Tm (B) Tj ET')
    page[NameObject('/Contents')]=writer._add_object(stream)
    buffer=io.BytesIO();writer.write(buffer)
    got=S.parse_heights(buffer.getvalue(),OP,URL,NOW)
    assert got[0]['started_at']=='2016-09-12'


def test_partial_row_never_erases_published_water_end_or_volume():
    old=S.normalize([{'site':'CH-1','date':'8/29/2018','water':'Named Brook','end_date':'8/30/2018','volume':'200','unit':'gallons'}],OP,URL,NOW)[0]
    new=S.normalize([{'site':'CH-1','date':'8/29/2018','indication':'B'}],OP,URL+'?new',NOW)[0]
    old['raw']['report_period']='2018';new['raw']['report_period']='2026-10'
    got=S.combine([old,new])[0]
    assert got['waterbody_text']=='Named Brook' and got['ended_at']=='2018-08-30'
    assert got['volume_gal']==200 and got['raw']['retained_value_sources']['waterbody_text']['source_url']==URL


def test_previous_cache_token_key_is_migrated_without_losing_facts(tmp_path):
    from common import write_json
    old=rows('B','2018')
    path=tmp_path/'state.json'
    write_json(path,{'annual_reports':{URL+'?ts=1':{'records':old,'fetched_at':NOW}},
        'operator_report_failures':{URL+'?ts=1':{'checked_at':NOW,'error':'offline'}}})
    class Down:
        def get(self,*args,**kwargs):raise AssertionError('not due for retry')
    got,meta=S.refresh_documents([{'url':URL+'?v=2','operator':OP,'format':'heights'}],path,NOW,Down(),pause=False)
    assert got==old and meta['deferred_failed_reports']==[URL]


def test_exact_cell_repair_withdraws_retained_false_id_without_guessing_missing_rows():
    current=S.normalize([{'site':'CH-1','date':'9/12/2016','indication':'B','page':1,'cell':{'x':180,'y':80}}],OP,URL,NOW)
    legacy=[[(120,100,'5/2/2016'),(180,80,'B')]]
    repaired=S.reconcile_heights_cells(current,legacy,OP,URL,NOW)
    old_id=S.normalize([{'site':'CH-1','date':'5/2/2016'}],OP,URL,NOW)[0]['event_id']
    old=next(r for r in repaired if r['event_id']==old_id)
    assert old['event_type']=='unknown' and old['started_at'] is None
    assert old['raw']['corrected_record_ids']==[current[0]['event_id']]
    assert old['source_url']==URL and not status.event_intervals(old,'OH',datetime.now(timezone.utc))
    # An absent cell supplies no basis for a withdrawal.
    assert S.reconcile_heights_cells(current,[[(120,100,'5/2/2016')]],OP,URL,NOW)==current


def test_conditional_zero_boilerplate_is_not_a_completed_report():
    with pytest.raises(ValueError):
        S.parse_epa4238('Table 2: SSO Event Information\nIf no SSOs occurred, enter zero.\n',OP,URL,NOW)
    assert S.parse_epa4238('Table 2: SSO Event Information\nNo SSOs reported.\n',OP,URL,NOW)==[]


def test_correction_survives_repeated_refresh_and_missing_rows(tmp_path,monkeypatch):
    current=rows('B','2018')
    monkeypatch.setattr(S,'parse_document',lambda *args:current)
    monkeypatch.setattr(S.A,'save_raw',lambda *args:None)
    class Up:
        def get(self,*args,**kwargs):
            class R:
                content=b'report'
                def raise_for_status(self):pass
            return R()
    path=tmp_path/'state.json';docs=[dict(url=URL,operator=OP,format='heights')]
    S.refresh_documents(docs,path,NOW,Up(),force=True,pause=False)
    current=rows('N','2026-10')
    for _ in range(2):
        got,_=S.refresh_documents(docs,path,NOW,Up(),force=True,pause=False)
        published=S.combine(got)
        assert len(published)==1 and published[0]['raw']['no_overflow']
        assert published[0]['event_id']==current[0]['event_id']
    current=[]
    got,meta=S.refresh_documents(docs,path,NOW,Up(),force=True,pause=False)
    assert S.combine(got)[0]['raw']['no_overflow'] and meta['errors']


def test_saved_retained_records_receive_cited_same_id_corrections(saved):
    import json
    op=next(o for o in read_json(S.CATALOG,{})['operators'] if o['id']=='cleveland-heights')
    doc=next(d for d in op['documents'] if d['title']=='heights-2026-10.pdf')
    old=[r for r in json.loads((saved/'live-events.json').read_text()) if
         (r['outfall_id'],r['started_at']) in [('CH-38','2018-08-29'),('CH-45','2018-08-29'),('CH-1','2016-05-02')]]
    new=S.parse_document((saved/'live/heights-2026-10.pdf').read_bytes(),dict(doc,operator=op),'2026-11-29T06:00:00Z')
    may=next(d for d in op['documents'] if d['title']=='heights-2018-05.pdf')
    new+=S.parse_document((saved/'live/heights-2018-05.pdf').read_bytes(),dict(may,operator=op),'2026-11-29T06:00:00Z')
    ids={r['event_id'] for r in old}
    got=S.combine(old+[r for r in new if r['event_id'] in ids])
    assert len(got)==3 and {r['event_id'] for r in got}==ids
    assert all(r['event_type']=='unknown' and r['source_url']==(may['url'] if r['outfall_id']=='CH-1' else doc['url']) for r in got)
    assert all(not status.event_intervals(r,'OH',datetime.now(timezone.utc)) for r in got)
