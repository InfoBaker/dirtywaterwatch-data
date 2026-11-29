import copy
import json
from pathlib import Path

import pytest
import requests

from ingest import oh_lima_cso as L, oh_middletown_cso as M
from build import oh_cso_links

NOW = '2026-11-28T15:00:00Z'
LATER = '2026-11-28T16:00:00Z'
REG = [dict(npdes_permit=L.PERMIT, outfall='002', water_name='Ottawa River',
            water_slug='ottawa-river-shawnee-oh', lat=40.73153, lon=-84.11862,
            coords_from='permitted_feature')]


def notice(kind='initial', start='09/12/2026', clock='08:25', end='', end_clock='', volume=''):
    return {'kind':kind, 'notice_day':'2026-09-12', 'url':f'https://www.limaohio.gov/DocumentCenter/View/{1 if kind=="initial" else 2}',
            'fetched_at':NOW, 'volume_unit':'MG', 'source_text':'City of Lima CSO form', 'pdf_fields':{},
            'rows':[{'outfall':'002','name':'Collett Control','water':'Ottawa River',
                     'selected':True,'start_date':start,'start_time':clock,'end_date':end,
                     'end_time':end_clock,'sd':'SD' if kind=='initial' else '', 'volume':volume,
                     'measurement':'Calculated' if kind=='supplemental' else None}]}


def test_lima_pair_preserves_clock_volume_and_identity():
    a=notice(); b=notice('supplemental',clock='',end='09/12/2026',end_clock='09:37',volume='0.5879')
    one=L.records([a],REG)[0]; merged=L.records([b,a],REG)[0]
    assert one['event_id']==merged['event_id']
    assert merged['started_at']=='2026-09-12T08:25:00-04:00'
    assert merged['ended_at']=='2026-09-12T09:37:00-04:00'
    assert merged['time_precision']=='minute'
    assert merged['volume_gal']==587900 and merged['volume_text']=='0.5879 MG'
    assert merged['raw']['measurement']=='Calculated'
    assert merged['raw'].get('cause') is None
    assert merged['outfall_id']=='002' and merged['lat']==REG[0]['lat']
    assert merged['waterbody_text']=='Ottawa River'
    assert len(merged['raw']['notices'])==2
    b['fetched_at']=LATER
    assert L.records([a,b],REG)[0]['event_id']==one['event_id']


def test_blank_cells_never_copy_another_outfalls_date_or_invent_end():
    n=notice('supplemental',start='',clock='',volume='0.226')
    row=L.records([n],REG)[0]
    assert row['started_at'] is None and row['ended_at'] is None
    assert row['reported_at'] is None and row['published_at'] is None
    n['rows'][0].update(start_date='01/09/2024',end_time='12:30')
    row=L.records([n],REG)[0]
    assert row['started_at']=='2024-01-09' and row['time_precision']=='day'
    assert row['ended_at'] is None
    assert row['raw']['notices'][0]['rows'][0]['end_time']=='12:30'


def test_dst_and_day_end_precision():
    n=notice(start='01/09/2024',clock='08:25',end='01/10/2024')
    row=L.records([n],REG)[0]
    assert row['started_at'].endswith('-05:00')
    assert row['ended_at']=='2024-01-10' and row['raw']['ended_at_precision']=='day'
    for date in ['03/08/2026','11/01/2026']:
        n=notice(start=date,clock='02:30' if date.startswith('03') else '01:30')
        with pytest.raises(ValueError):L.records([n],REG)


def test_missing_outfall_point_and_named_water_are_not_guessed():
    n=notice();n['rows'][0].update(outfall='038',water='Pike Run Ditch')
    r=L.records([n],REG)[0]
    assert r['outfall_id']=='038' and r['waterbody_text']=='Pike Run Ditch'
    assert r['lat'] is None


def test_links_reuse_ohio_matcher_and_keep_monthly_context():
    city=L.records([notice()],REG)[0]
    other=copy.deepcopy(city);other.update(event_id='epa',source_id='echo-cso-events')
    monthly=copy.deepcopy(other);monthly.update(event_id='monthly',time_precision='month',started_at='2026-09-01')
    assert oh_cso_links.find_duplicates([city,other,monthly])=={'epa':city['event_id']}
    assert city['raw']['related_monthly_records'][0]['event_id']=='monthly'


def page(level='861'):
    return f'<h1>Overflow Notifications</h1><table><tr><td><img src="/ImageRepository/Document?documentID=860"></td><td>No Overflow Level</td></tr><tr><td><img src="/ImageRepository/Document?documentID=862"></td><td>Pre-Overflow Level</td></tr><tr><td><img src="/ImageRepository/Document?documentID=861"></td><td>Overflow Level</td></tr></table><h3>Current Overflow Level</h3><div><img src="/ImageRepository/Document?documentID={level}"></div>'


def test_middletown_undated_status_history_is_not_a_dated_discharge():
    state={}
    rows=M.observe(state,page(),NOW)
    assert len(rows)==1
    first=copy.deepcopy(rows[0])
    assert first['started_at'] is None and first['ended_at'] is None
    assert first['event_type']=='unknown' and first['status']=='unknown'
    assert first['raw']['level']=='overflow'
    assert first['outfall_id'] is None and first['volume_gal'] is None
    assert M.observe(state,page(),LATER)[0]['event_id']==first['event_id']
    changed=M.observe(state,page('860'),'2026-11-29T15:00:00Z')
    assert len(changed)==2 and all(r['ended_at'] is None for r in changed)
    assert changed[0]['raw']['last_observed_at']==LATER
    assert changed[1]['raw']['level']=='no_overflow'
    with pytest.raises(ValueError):M.observe(state,'<h1>Error</h1>',LATER)


class Resp:
    def __init__(self,text):self.text=text;self.content=text.encode()
    def raise_for_status(self):pass


@pytest.mark.parametrize('module',[L,M])
def test_transport_is_http_get_and_failure_retains_records(module,tmp_path,monkeypatch):
    path=tmp_path/'events.json';state=tmp_path/'state.json'
    old=L.records([notice()],REG)
    path.write_text(json.dumps({'records':old,'last_ok_at':NOW}))
    calls=[]
    def fail(url,**kw):
        calls.append(url);raise requests.ConnectTimeout('connection timed out')
    monkeypatch.setattr(module,'http_get',fail)
    assert module.run(path,state,NOW)==1
    result=json.loads(path.read_text())
    assert calls==[module.URL] and result['records']==old and not result['ok']


def test_registered_outfalls_have_existing_water_records():
    from common import load_outfall_registry
    from build.status import load_waters
    waters=load_waters()
    rows=[r for r in load_outfall_registry() if r.get('npdes_permit') in {L.PERMIT,M.PERMIT}]
    assert len(rows)>=31
    assert all(r.get('water_slug') in waters for r in rows)


def filled_form(kind='initial'):
    """Small synthetic AcroForm: no staff/contact data; dotted names and orphan widgets as published."""
    import io
    from pypdf import PdfWriter
    from pypdf.generic import (DictionaryObject,NameObject,ArrayObject,FloatObject,TextStringObject,DecodedStreamObject)
    writer=PdfWriter();page=writer.add_blank_page(width=792,height=612)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),
                           NameObject('/BaseFont'):NameObject('/Courier')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):font})})
    numbers=['002','003','004','005','006','007','008','009','033','034','037','035','011','012','013','014','015','016','038']
    title='4-Hour Public' if kind=='initial' else '7-Day Supplemental'
    lines=[f'CSO {title} Notification Form City of Lima']
    lines += ['Total Volume of Discharge - Million Gallons']
    lines += [f'{n}  Outfall Control  '+('Ottawa River' if i<12 else 'Pike Run Ditch') for i,n in enumerate(numbers)]
    stream=DecodedStreamObject();stream.set_data(('BT /F1 8 Tf 20 580 Td 12 TL '+' '.join(f'({s}) Tj T*' for s in lines)+' ET').encode())
    page[NameObject('/Contents')]=writer._add_object(stream)
    groups=({'Check Box1':'/Yes','DateStarted':'09/12/2026','TimeStarted':'08:25','DateEnded':'','TimeEnded':'','SD':'SD'}
            if kind=='initial' else {'Check Box1':'/Yes','Date CSO Started':'09/12/2026','Date CSO Ended':'09/12/2026',
                                    'Time CSO Ended':'09:37','Volume in MGD':'0.5879'})
    annots=ArrayObject()
    for column,value in groups.items():
        for i in reversed(range(19)):
            a=DictionaryObject({NameObject('/Type'):NameObject('/Annot'),NameObject('/Subtype'):NameObject('/Widget'),
                NameObject('/T'):TextStringObject(f'{column}.{i}.0'),
                NameObject('/Rect'):ArrayObject([FloatObject(v) for v in [200,500-i*16,250,510-i*16]])})
            if i==0:a[NameObject('/V')]=TextStringObject(value)
            annots.append(writer._add_object(a))
    page[NameObject('/Annots')]=annots
    out=io.BytesIO();writer.write(out);return out.getvalue()


@pytest.mark.parametrize('kind',['initial','supplemental'])
def test_actual_pdf_widgets_use_vertical_order_and_full_precision(kind):
    info={'kind':kind,'notice_day':'2026-09-12'}
    n=L.form(filled_form(kind),info,'https://www.limaohio.gov/DocumentCenter/View/1',NOW)
    assert len(n['rows'])==1 and n['rows'][0]['outfall']=='002'
    r=L.records([n],REG)[0]
    if kind=='initial': assert r['started_at']=='2026-09-12T08:25:00-04:00'
    else: assert r['volume_gal']==587900 and r['ended_at']=='2026-09-12T09:37:00-04:00'


def test_lima_published_water_corrects_two_registry_water_names():
    from common import load_outfall_registry
    rows={r['outfall']:r for r in load_outfall_registry() if r.get('npdes_permit')==L.PERMIT}
    for number in ['016','038']:
        assert rows[number]['water_slug']=='pike-run-oh'
        assert rows[number]['water_name']=='Pike Run Ditch'
        assert 'limaohio.gov/DocumentCenter/View/12551' in rows[number]['water_source_url']


def test_lima_hyphen_date_and_twelve_hour_clock_as_published():
    n=notice(start='6-22-2026',clock='2:21 am')
    assert L.records([n],REG)[0]['started_at']=='2026-06-22T02:21:00-04:00'


def test_lima_live_path_fetches_pdfs_and_retains_partial_history(tmp_path,monkeypatch):
    index='<a href="/DocumentCenter/View/1">12 Sept 2026-4 Hour Overflow</a><a href="/DocumentCenter/View/2">12 Sept 2026-7 Day Supplemental</a>'
    path=tmp_path/'events.json';state=tmp_path/'state.json';calls=[]
    monkeypatch.setattr(L,'save_raw',lambda *a,**k:None)
    monkeypatch.setattr(L,'load_outfall_registry',lambda:REG)
    def get(url,**kw):
        calls.append(url);r=Resp(index)
        if url!=L.URL:r.content=filled_form('supplemental' if url.endswith('/2') else 'initial')
        return r
    monkeypatch.setattr(L,'http_get',get)
    assert L.run(path,state,NOW)==0
    first=json.loads(path.read_text())['records']
    assert len(calls)==3 and len(first)==1 and first[0]['volume_gal']==587900
    assert L.run(path,state,LATER)==0 and len(calls)==4
    # A replacement PDF that becomes unreadable preserves the previous event and fails health.
    def partial(url,**kw):
        if url.endswith('/2'):raise requests.ConnectTimeout('connection timed out')
        return get(url,**kw)
    monkeypatch.setattr(L,'http_get',partial)
    assert L.run(path,state,'2026-12-06T15:00:00Z')==1
    result=json.loads(path.read_text())
    assert result['records'][0]['event_id']==first[0]['event_id']
    assert result['records'][0]['ended_at']==first[0]['ended_at'] and not result['ok']


def test_middletown_status_observation_never_colors_water():
    from build.status import event_intervals
    # This site's existing unknown-event rule only colors an explicitly ongoing unknown event.
    row=M.observe({},page(),NOW)[0]
    assert row['event_type']=='unknown' and row['status']=='unknown'
    from datetime import datetime
    assert event_intervals(row,"OH",datetime.fromisoformat(NOW.replace("Z","+00:00")))==[]


def test_unread_lima_document_kept_unknown_until_it_can_be_parsed(tmp_path,monkeypatch):
    index='<a href="/DocumentCenter/View/1">12 Sept 2026-4 Hour Overflow</a>'
    path=tmp_path/'events.json';state=tmp_path/'state.json';saved=[]
    monkeypatch.setattr(L,'save_raw',lambda *a,**k:saved.append(a))
    monkeypatch.setattr(L,'load_outfall_registry',lambda:REG)
    def get(url):
        r=Resp(index)
        if url!=L.URL:r.content=b'not a PDF'
        return r
    assert L.run(path,state,NOW,get=get)==1
    doc=json.loads(path.read_text());r=doc['records'][0]
    assert r['event_type']=='unknown' and r['started_at'] is None and r['parse_error']
    assert r['source_url'].endswith('/View/1') and saved
    def readable(url):
        r=get(url)
        if url!=L.URL:r.content=filled_form()
        return r
    assert L.run(path,state,LATER,get=readable,force=True)==0
    assert len(json.loads(path.read_text())['records'])==1
    assert json.loads(path.read_text())['records'][0]['event_type']=='cso'


def test_conflicting_pair_keeps_source_end_without_using_it():
    a=notice();b=notice('supplemental',clock='',end='09/12/2026',end_clock='07:00',volume='0.5')
    r=L.records([a,b],REG)[0]
    assert r['ended_at'] is None
    assert r['raw']['notices'][1]['rows'][0]['end_time']=='07:00'
    assert r['raw']['time_problem']


def test_lima_decimal_without_leading_zero_and_compact_clock():
    n=notice('supplemental',clock='',end='09/12/2026',end_clock='0806',volume='.0016816')
    r=L.records([n],REG)[0]
    assert r['volume_gal']==1681.6 and r['volume_text']=='.0016816 MG'
    assert r['ended_at']=='2026-09-12T08:06:00-04:00'


def test_makefile_autodiscovery_finds_both_readers():
    import re
    for m in [L,M]:assert re.search(r"__name__ == .__main__.",Path(m.__file__).read_text())


def test_form_uses_printed_measurement_label_not_outfall_position(monkeypatch):
    from pypdf import PdfReader
    import io
    reader=PdfReader(io.BytesIO(filled_form('supplemental')))
    text=reader.pages[0].extract_text(extraction_mode='layout')
    text=text.replace('002  Outfall Control  Ottawa River','002  Outfall Control  Ottawa River  Estimated')
    monkeypatch.setattr(reader.pages[0],'extract_text',lambda **kwargs:text)
    monkeypatch.setattr('pypdf.PdfReader',lambda *a,**k:reader)
    n=L.form(b'',{'kind':'supplemental','notice_day':'2026-09-12'},'https://www.limaohio.gov/DocumentCenter/View/2',NOW)
    assert n['rows'][0]['measurement']=='Estimated'


def test_volume_requires_printed_unit_not_internal_pdf_field_name():
    n=notice('supplemental',clock='',volume='0.5');n['volume_unit']=None
    r=L.records([n],REG)[0]
    assert r['volume_gal'] is None and r['volume_text']=='0.5 (unit not stated)'
