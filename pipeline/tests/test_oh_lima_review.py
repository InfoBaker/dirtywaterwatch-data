import copy
import json
from pathlib import Path
from datetime import datetime, timedelta
import pytest
from ingest import oh_lima_cso as L
from build.status import event_intervals, end_not_credible
from test_oh_lima_middletown import REG, NOW, LATER, Resp


def saved_notices(day):
    return [n for n in json.loads((Path(__file__).parent/'fixtures/oh_lima_review.json').read_text())
            if n['notice_day']==day]


def poll_saved(tmp_path, monkeypatch, notices):
    path=tmp_path/'events.json'; state=tmp_path/'state.json'
    state.write_text(json.dumps({'notices':{n['url']:n for n in notices}}))
    path.write_text(json.dumps({'records':L.records(notices,REG)}))
    monkeypatch.setattr(L,'save_raw',lambda *a,**k:None)
    monkeypatch.setattr(L,'load_outfall_registry',lambda:REG)
    return path,state


def test_partial_supplement_retains_row_and_correction_citation(tmp_path,monkeypatch):
    docs=saved_notices('2026-09-12'); a,b=docs
    path,state=poll_saved(tmp_path,monkeypatch,docs)
    partial=copy.deepcopy(b);partial['rows']=[r for r in b['rows'] if r['outfall']!='002']
    partial['fetched_at']=LATER
    monkeypatch.setattr(L,'links',lambda _: {b['url']: {'kind':b['kind'],'notice_day':b['notice_day']}})
    monkeypatch.setattr(L,'form',lambda *args:partial)
    L.run(path,state,LATER,get=lambda _:Resp(''),force=True)
    row=next(r for r in json.loads(path.read_text())['records'] if r['outfall_id']=='002')
    assert row['ended_at']=='2026-09-12T09:37:00-04:00' and row['volume_gal']==587900
    assert any(n['fetched_at']==b['fetched_at'] for n in row['raw']['notices'] if n['kind']=='supplemental')
    correction=copy.deepcopy(b);correction['fetched_at']=LATER
    correction['rows'][0].update(end_time='10:00',volume='0.6')
    monkeypatch.setattr(L,'form',lambda *args:correction)
    L.run(path,state,LATER,get=lambda _:Resp(''),force=True)
    updated=next(r for r in json.loads(path.read_text())['records'] if r['outfall_id']=='002')
    assert updated['event_id']==row['event_id'] and updated['volume_gal']==600000
    assert updated['ended_at']=='2026-09-12T10:00:00-04:00'
    assert updated['source_url']==b['url']


@pytest.mark.parametrize('query',['?v=2','?t=123','?ts=456&_=789'])
def test_query_does_not_change_saved_document_identity(tmp_path,monkeypatch,query):
    doc=saved_notices('2024-09-24')[0]
    path,state=poll_saved(tmp_path,monkeypatch,[doc])
    url=doc['url']+query
    index=f'<a href="{url}">24 Aug 2024-7 Day Supplemental</a>'
    monkeypatch.setattr(L,'form',lambda content,info,url,now:dict(doc,**info,url=url,fetched_at=now))
    L.run(path,state,LATER,get=lambda _:Resp(index),force=True)
    rows=json.loads(path.read_text())['records']
    assert [r['source_record_id'] for r in rows]==['2024-09-24:005']
    assert len(json.loads(state.read_text())['notices'])==1


def test_saved_day_only_record_gets_72_hours():
    row=next(r for r in L.records(saved_notices('2024-01-26'),REG) if r['outfall_id']=='007')
    intervals=event_intervals(row,'OH',datetime.fromisoformat(NOW.replace('Z','+00:00')))
    yellow=next(i for i in intervals if i['color']=='yellow')
    assert yellow['rule']=='day_start_caution'
    assert yellow['end']-yellow['start']==timedelta(hours=72)
    assert yellow['start']==datetime.fromisoformat('2024-01-26T00:00:00-05:00')


def test_same_day_date_only_end_is_effective():
    docs=saved_notices('2026-09-12');docs[1]['rows'][0]['end_time']=''
    row=next(r for r in L.records(docs,REG) if r['outfall_id']=='002')
    assert end_not_credible(row) is None
    intervals=event_intervals(row,'OH',datetime.fromisoformat(NOW.replace('Z','+00:00')))
    red=next(i for i in intervals if i['color']=='red')
    assert red['end']==datetime.fromisoformat('2026-09-13T00:00:00-04:00')


def test_unread_scans_retry_on_schedule(tmp_path,monkeypatch):
    path,state=poll_saved(tmp_path,monkeypatch,[]);calls=[]
    index='<a href="/DocumentCenter/View/10249">9 Jan 2024-4 Hour Overflow</a>'
    def get(url):
        calls.append(url);return Resp(index if url==L.URL else 'unreadable historical scan')
    assert L.run(path,state,NOW,get=get)==1
    first=json.loads(path.read_text())['records']
    assert L.run(path,state,LATER,get=get)==1
    assert len(calls)==3
    assert json.loads(path.read_text())['records']==first
    attempt=next(iter(json.loads(state.read_text())['attempts'].values()))
    assert attempt['error'] and attempt['next_retry_at']>LATER
    L.run(path,state,'2026-12-06T15:00:00Z',get=get)
    assert len(calls)==5


def test_older_document_read_later_cannot_replace_correction():
    old=saved_notices('2026-09-12')[1]
    new=copy.deepcopy(old);new['url']=old['url'].replace('/12551/','/12552/')
    new['rows'][0]['volume']='0.6'
    old['fetched_at']='2026-12-06T15:00:00Z'
    row=next(r for r in L.records([new,old],REG) if r['outfall_id']=='002')
    assert row['volume_gal']==600000 and row['source_url']==new['url']


def test_blank_measurement_is_not_an_explicit_withdrawal(tmp_path,monkeypatch):
    docs=saved_notices('2026-09-12');doc=copy.deepcopy(docs[1])
    path,state=poll_saved(tmp_path,monkeypatch,docs)
    doc['rows'][0].update(volume='',end_date='',end_time='')
    monkeypatch.setattr(L,'links',lambda _: {doc['url']:doc})
    monkeypatch.setattr(L,'form',lambda *args:doc)
    L.run(path,state,LATER,get=lambda _:Resp(''),force=True)
    row=next(r for r in json.loads(path.read_text())['records'] if r['outfall_id']=='002')
    assert row['volume_gal']==587900 and row['ended_at']=='2026-09-12T09:37:00-04:00'
    cited=row['raw']['notices'][-1]['rows'][0]['_retained_fields']['volume']
    assert cited['url']==doc['url']


def test_named_water_cannot_be_replaced_by_registry_coordinates():
    registry=copy.deepcopy(REG)
    registry[0].update(water_name='Different River',water_slug='different-river-oh')
    row=L.records(saved_notices('2026-09-12'),registry)[0]
    assert row['waterbody_text']=='Ottawa River'
    assert 'different-river-oh' not in row['water_slugs']


def test_degraded_join_retains_saved_event_facts(tmp_path,monkeypatch):
    docs=saved_notices('2026-09-12')
    path,state=poll_saved(tmp_path,monkeypatch,docs)
    state.write_text(json.dumps({'notices':{docs[0]['url']:docs[0]}}))
    monkeypatch.setattr(L,'links',lambda _: {docs[1]['url']:docs[1]})
    def get(url):
        if url!=L.URL:
            import requests
            raise requests.ConnectTimeout('supplement unavailable')
        return Resp('')
    assert L.run(path,state,LATER,get=get,force=True)==1
    row=next(r for r in json.loads(path.read_text())['records'] if r['outfall_id']=='002')
    assert row['volume_gal']==587900 and row['ended_at']=='2026-09-12T09:37:00-04:00'
    assert row['status']=='ended'


def test_missing_unit_in_same_document_retains_measurement(tmp_path,monkeypatch):
    docs=saved_notices('2026-09-12');doc=copy.deepcopy(docs[1]);doc['volume_unit']=None
    path,state=poll_saved(tmp_path,monkeypatch,docs)
    monkeypatch.setattr(L,'links',lambda _: {doc['url']:doc})
    monkeypatch.setattr(L,'form',lambda *args:doc)
    L.run(path,state,LATER,get=lambda _:Resp(''),force=True)
    row=next(r for r in json.loads(path.read_text())['records'] if r['outfall_id']=='002')
    assert row['volume_gal']==587900
