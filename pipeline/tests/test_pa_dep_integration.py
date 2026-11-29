"""Shared integration is tested with W/shared-files.patch in a temporary copy."""
from datetime import datetime
from common import event
from build import status as S
from export import detail as D
from test_pa_dep import wrecords,erecords


def test_public_detail_carries_regulatory_closure_and_monthly_values():
    w=next(r for r in wrecords() if r['source_record_id']=='8266412')
    d=D.detail_of(w)
    assert d['source_end_date']=='07/17/2026' and d['source_end_text']==w['raw']['source_end_text']
    assert d['report_kind']==w['raw']['row']['VIOLATION_TYPE_DESCRIPTION']
    assert not d.get('cause') and w['ended_at'] is None
    e=next(r for r in erecords() if r['npdes_permit']=='PA0025224')
    d=D.detail_of(e)
    assert d['duration_text']=='1 hours (Total Monthly)'
    assert 'Monthly monitoring period' in d['notes']


def test_other_echo_sources_cannot_guess_wms_duplicates():
    w=next(r for r in wrecords() if r['source_record_id']=='8266412')
    e=event(source_id='echo-sewer-overflow',source_record_id='different-sso',npdes_permit=w['npdes_permit'],
            event_type='sso',started_at=w['started_at'])
    assert S.find_duplicates([w,e])=={}


def test_monthly_build_marks_only_monthly_and_links_are_bidirectional(tmp_path):
    import json
    from ingest import pa_dep_link as L
    from test_pa_dep import echo_for
    # Use a named receiving water; an unnamed tributary cannot be placed on its parent.
    monthly=next(r for r in erecords() if r['npdes_permit']=='PA0027006')
    monthly['water_slugs']=['test-creek-pa']
    (tmp_path/'pa-dep-edmr.json').write_text(json.dumps({'source_id':'pa-dep-edmr','ok':True,'records':[monthly]}))
    waters={'test-creek-pa':{'slug':'test-creek-pa','name':'Test Creek','state':'PA','kind':'stream'}}
    built,history=S.build(events_dir=tmp_path,waters=waters,outfalls=[],registry={},reaches={},flows=({},{}),
        now=datetime.fromisoformat('2026-11-28T12:00:00-05:00'),write=False)
    assert built['waters']['test-creek-pa']['status']=='monthly'
    assert not any(r.get('color') in ('red','yellow','unresolved') for r in built['waters']['test-creek-pa'].get('reasons',[]))
    dep=next(r for r in wrecords() if r['source_record_id']=='8266412');echo=echo_for(dep)
    L.link_records([dep],[echo]);links=D.links_of([dep,echo])
    assert links[dep['event_id']]['linked_records'][0]['event_id']==echo['event_id']
    assert links[echo['event_id']]['linked_records'][0]['event_id']==dep['event_id']

def test_csv_keeps_regulatory_end_separate_and_monitoring_start_empty(tmp_path):
    import csv
    from export.csv import write_csvs
    w=next(r for r in wrecords() if r['source_record_id']=='8266412')
    e=next(r for r in erecords() if r['npdes_permit']=='PA0025224')
    for r in (w,e):
        r['detail']=D.detail_of(r)
    write_csvs([w,e],{},[],tmp_path/'csv',states=['PA'],
        source_states={w['source_id']:['PA'],e['source_id']:['PA']},as_of='2026-11-28T20:00:00Z')
    path=tmp_path/'csv'/'state'/'pa.csv'
    rows={r['event_id']:r for r in csv.DictReader(path.open())}
    assert rows[w['event_id']]['source_end_date']=='07/17/2026'
    assert rows[w['event_id']]['ended_at']==''
    assert rows[e['event_id']]['started_at']=='' and rows[e['event_id']]['ended_at']==''
    assert rows[e['event_id']]['sampled_at']=='2026-10-01T00:00:00-04:00'
    assert rows[e['event_id']]['duration_text']=='1 hours (Total Monthly)'

def test_make_runs_link_pass_after_existing_echo_reader():
    from common import ROOT
    line=next(s for s in (ROOT/'Makefile').read_text().splitlines() if s.startswith('INGEST_SNAPSHOTS ='))
    assert line.index('pa_dep_link')>line.index('pa_echo_violations')
