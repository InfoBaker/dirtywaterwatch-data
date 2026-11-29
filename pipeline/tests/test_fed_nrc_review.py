"""Regression cases from the saved NRC workbooks; trimmed to public incident facts."""
from copy import deepcopy
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import subprocess

import pytest
from build import status as S
from test_fed_nrc import N, AT, rows, record, workbook

FIXTURES = json.loads((Path(__file__).parent/'fixtures/nrc-review.json').read_text())
NOW = datetime(2026, 11, 28, 12, tzinfo=UTC)


def saved(seq):
    f = FIXTURES[seq]
    return N.to_record(deepcopy(f['row']), f['year'], AT)


def test_ingest_command_discovers_reader_exactly_once():
    root = Path(N.__file__).resolve().parents[2]
    command = subprocess.check_output(['make', '-s', '-f', 'Makefile', '-f', '-', 'nrc-discovery'], cwd=root,
        input=b'nrc-discovery:\n\t@echo $(addprefix ingest.,$(INGEST_PRE) $(filter-out $(INGEST_SKIP) $(INGEST_PRE) $(INGEST_SNAPSHOTS),$(INGEST_MODULES)))\n').decode().split()
    assert command.count('ingest.fed_nrc') == 1


@pytest.mark.parametrize('seq', ['1350515', '1315019'])
def test_saved_incident_never_placed_on_unnamed_other_water(seq):
    e = saved(seq)
    r = S.make_resolver()
    assert not r.resolve(e)['water_slugs']



def test_saved_day_record_uses_72_hour_status_interval():
    e = saved('1478419')
    rules = json.loads((Path(N.__file__).resolve().parents[2]/'data/rules.json').read_text())
    ivs = S.event_intervals(e, N.state(e), NOW, rules=rules)
    yellow = next(i for i in ivs if i['color']=='yellow')
    assert yellow['rule'] == 'day_start_caution'
    assert yellow['end'].date().isoformat() == '2026-11-15'
    assert yellow['end'] - yellow['start'] == timedelta(hours=72)


@pytest.mark.parametrize('seq,original', [('1452537','1438919'), ('1324989','1324898')])
def test_saved_new_incidents_are_not_updates(seq, original):
    a, b = saved(original), saved(seq)
    N.link_records([a,b], [])
    assert b['duplicate_of'] is None


def run_rows(tmp_path, monkeypatch, joined, previous, year=2026, headers=None):
    out = tmp_path/'events.json'; cache = tmp_path/'state.json'
    out.write_text(json.dumps({'records':previous,'ok':True,'last_ok_at':AT}))
    monkeypatch.setattr(N, 'read_workbook', lambda _:joined)
    monkeypatch.setattr(N, 'save_raw', lambda *a:None)
    N.run(['--force','--since-year',str(year)], fetch=lambda y,h:(200,b'PK',headers or {}),
          now=NOW, out_path=out, state_path=cache, sleep=lambda _:None)
    return json.loads(out.read_text()), json.loads(cache.read_text())


@pytest.mark.parametrize('correction', ['rainwater','no release','foreign'])
def test_same_row_correction_withdraws_but_absence_retains(tmp_path, monkeypatch, correction):
    old = saved('1478419'); row = deepcopy(FIXTURES['1478419']['row'])
    if correction=='rainwater':
        row['MATERIAL_INVOLVED'][0]['NAME_OF_MATERIAL']='RAINWATER'
        row['INCIDENT_COMMONS']['DESCRIPTION_OF_INCIDENT']='CORRECTION: The material was rainwater, not sewage.'
    elif correction=='no release':
        row['INCIDENT_COMMONS']['DESCRIPTION_OF_INCIDENT']='CORRECTION: No release occurred.'
        row['MATERIAL_INVOLVED'][0]['IF_REACHED_WATER']='NO'
    else:
        row['INCIDENT_COMMONS']['LOCATION_STATE']='ON'
    doc,_ = run_rows(tmp_path, monkeypatch, [row], [old])
    new = doc['records'][0]
    assert new['event_id'] == old['event_id']
    assert new['raw'].get('_nrc_withdrawal')
    assert new['raw']['_nrc_history'][0]['source_record_id'] == old['source_record_id']
    assert new['source_url'] == N.url(2026)
    assert S.event_intervals(new, N.state(new), NOW) == []
    assert S.Resolver({},[],{},{}).resolve(new)['water_slugs'] == []
    doc,_ = run_rows(tmp_path, monkeypatch, [], [old])
    assert doc['records']==[old]
    doc,_ = run_rows(tmp_path, monkeypatch, [], [new])
    assert doc['records']==[new]


@pytest.mark.parametrize('sheet', ['INCIDENT_DETAILS','MATERIAL_INVOLVED','INCIDENTS'])
def test_partial_join_keeps_saved_facts_and_stays_incomplete(tmp_path, monkeypatch, sheet):
    old = saved('1478419'); row=deepcopy(FIXTURES['1478419']['row']); row.pop(sheet)
    doc,cache = run_rows(tmp_path,monkeypatch,[row],[old])
    assert doc['records']==[old]
    assert not doc['ok'] and not cache['years']['2026'].get('complete')


def test_blank_joined_values_do_not_erase_saved_water_status_or_volume(tmp_path, monkeypatch):
    old=saved('1478419'); row=deepcopy(FIXTURES['1478419']['row'])
    row['INCIDENT_DETAILS'].update(BODY_OF_WATER='',RELEASE_SECURED='')
    row['MATERIAL_INVOLVED'][0]['AMOUNT_OF_MATERIAL']=''
    doc,_=run_rows(tmp_path,monkeypatch,[row],[old])
    new=doc['records'][0]
    assert (new['waterbody_text'],new['status'],new['volume_gal']) == (old['waterbody_text'],old['status'],old['volume_gal'])


def test_older_document_cannot_overwrite_correction():
    newer=N.to_record(rows(INCIDENT_DETAILS={'BODY_OF_WATER':'Corrected River'}),2026,AT)
    older=N.to_record(rows(),2025,'2026-12-01T12:00:00Z')
    assert N.merge_records([newer],[older]) == [newer]
    older['raw']['file_year']=2026
    newer['raw']['document_modified_at']='2026-11-28T00:00:00+00:00'
    older['raw']['document_modified_at']='2026-11-01T00:00:00+00:00'
    assert N.merge_records([newer],[older]) == [newer]


def test_failed_historical_file_retries_weekly_not_hourly(tmp_path):
    out=tmp_path/'events.json'; cache=tmp_path/'state.json'; calls=[]
    out.write_text(json.dumps({'records':[record()],'ok':True,'last_ok_at':AT}))
    cache.write_text(json.dumps({'backfill_requested':True,'years':{'2026':{'complete':True,'checked_at':AT}}}))
    def fail(year,headers):  # an answer that is not a workbook (a connection failure: test_fed_nrc_fetch.py)
        calls.append(year)
        return 200,b'<html>Service unavailable</html>',{}
    opts=dict(fetch=fail,out_path=out,state_path=cache,sleep=lambda _:None)
    N.run(['--since-year','2025'],now=NOW,**opts)
    N.run(['--since-year','2025'],now=NOW+timedelta(hours=1),**opts)
    assert calls==[2025]
    assert json.loads(cache.read_text())['years']['2025']['retry_after']
    N.run(['--since-year','2025'],now=NOW+timedelta(days=7),**opts)
    assert calls==[2025,2026,2025]


@pytest.mark.parametrize('description', [
    'This was not industrial wastewater. Raw sewage discharged to Example River.',
    'No oil reached water. Raw sewage discharged to Example River.',
    'In May, raw sewage discharged to Example River.',
    'No more than three gallons of sewage discharged to Example River.',
])
def test_negative_words_do_not_discard_affirmative_sewage(description):
    r=rows(INCIDENT_COMMONS={'DESCRIPTION_OF_INCIDENT':description})
    r['MATERIAL_INVOLVED'][0]['IF_REACHED_WATER']='NO'
    assert N.in_scope(r)


@pytest.mark.parametrize('description', [
    'If sewage discharged to Example River, contact the utility.',
    'Sewage can discharge to Example River during storms.',
    'No sewage discharged to Example River.',
])
def test_conditional_general_or_negated_sentence_is_not_current_fact(description):
    r=rows(INCIDENT_COMMONS={'DESCRIPTION_OF_INCIDENT':description})
    r['MATERIAL_INVOLVED'][0]['IF_REACHED_WATER']='NO'
    assert not N.in_scope(r)


def test_citation_alone_does_not_link_related_incident():
    a=record(rows(seq='1234567')); b=record(rows(INCIDENT_COMMONS={'DESCRIPTION_OF_INCIDENT':'Related to NRC report 1234567.'}))
    N.link_records([a,b],[])
    assert b['duplicate_of'] is None


def test_header_only_details_sheet_is_incomplete():
    import io
    import zipfile
    import re
    source=workbook(); out=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(source)) as z, zipfile.ZipFile(out,'w') as dst:
        for name in z.namelist():
            content=z.read(name)
            if name=='xl/worksheets/sheet2.xml':
                s=content.decode(); rows_=list(re.finditer(r'<row>.*?</row>',s))
                s=s[:rows_[1].start()]+s[rows_[1].end():];content=s.encode()
            dst.writestr(name,content)
    with pytest.raises(ValueError):N.read_workbook(out.getvalue())


def test_unknown_material_is_degraded_not_a_retraction(tmp_path,monkeypatch):
    old=saved('1478419'); row=deepcopy(FIXTURES['1478419']['row'])
    row['MATERIAL_INVOLVED'][0]['NAME_OF_MATERIAL']='UNKNOWN'
    row['INCIDENT_COMMONS']['DESCRIPTION_OF_INCIDENT']='Material not specified.'
    doc,_=run_rows(tmp_path,monkeypatch,[row],[old])
    assert doc['records']==[old]


def test_unrelated_no_release_clause_does_not_withdraw_sewage(tmp_path,monkeypatch):
    old=record(); row=rows(INCIDENT_COMMONS={'DESCRIPTION_OF_INCIDENT':'No release of oil was observed. Sewage reached the water.'})
    doc,_=run_rows(tmp_path,monkeypatch,[row],[old])
    assert not doc['records'][0]['raw'].get('_nrc_withdrawal')


def test_pending_failed_file_keeps_health_degraded(tmp_path,monkeypatch):
    out=tmp_path/'events.json'; cache=tmp_path/'state.json'
    out.write_text(json.dumps({'records':[record()],'ok':False,'last_ok_at':AT}))
    cache.write_text(json.dumps({'backfill_requested':True,'years':{
        '2025':{'error':'ConnectionError','retry_after':'2026-12-01T00:00:00+00:00'},
        '2026':{'complete':True,'checked_at':'2026-11-01T00:00:00Z'}}}))
    assert N.run(['--since-year','2025'],fetch=lambda y,h:(304,b'',{}),now=NOW,out_path=out,state_path=cache)==1
    assert not json.loads(out.read_text())['ok']


def test_ambiguous_material_rows_never_borrow_other_measurements(tmp_path,monkeypatch):
    oldrow=rows();oldrow['MATERIAL_INVOLVED'].append(dict(oldrow['MATERIAL_INVOLVED'][0],AMOUNT_OF_MATERIAL='12'))
    old=record(oldrow);newrow=deepcopy(oldrow);newrow['MATERIAL_INVOLVED'][0]['AMOUNT_OF_MATERIAL']=''
    doc,_=run_rows(tmp_path,monkeypatch,[newrow],[old])
    assert doc['records']==[old] and not doc['ok']


def test_unknown_zero_quantity_never_erases_saved_measurement(tmp_path,monkeypatch):
    old=record(); row=rows();row['MATERIAL_INVOLVED'][0]['AMOUNT_OF_MATERIAL']='0'
    doc,_=run_rows(tmp_path,monkeypatch,[row],[old])
    assert doc['records'][0]['volume_gal']==old['volume_gal']


def test_same_row_measurement_correction_keeps_id_history_and_citation(tmp_path,monkeypatch):
    old=record(); row=rows();row['MATERIAL_INVOLVED'][0]['AMOUNT_OF_MATERIAL']='12'
    doc,_=run_rows(tmp_path,monkeypatch,[row],[old],headers={'Last-Modified':'Sat, 28 Nov 2026 00:00:00 GMT'})
    new=doc['records'][0]
    assert new['event_id']==old['event_id'] and new['volume_gal']==12
    assert new['raw']['_nrc_history'][0]['volume_gal']==old['volume_gal']
    assert new['raw']['_nrc_history'][0]['source_url']==old['source_url']
    assert new['raw']['document_modified_at']=='2026-11-28T00:00:00+00:00'


def test_no_history_added_on_identical_public_row(tmp_path,monkeypatch):
    old=record(); row=rows();row['CALLS']['REPORTER_NAME']='[redacted]'
    doc,_=run_rows(tmp_path,monkeypatch,[row],[old])
    assert not doc['records'][0]['raw'].get('_nrc_history')


def test_relink_migrates_placement_of_cached_historical_records():
    e=saved('1350515');e['raw'].pop('_placement',None)
    N.link_records([e],[])
    assert e['raw'].get('_placement')=='named_water_only'


@pytest.mark.parametrize('description', [
    'CORRECTION: This is not sewage.',
    'CORRECTION: The material is industrial wastewater.',
    'CORRECTION: The material was rainwater.',
])
def test_explicit_same_row_material_denial_withdraws_generic_material(tmp_path,monkeypatch,description):
    old=record();row=rows(INCIDENT_COMMONS={'DESCRIPTION_OF_INCIDENT':description})
    doc,_=run_rows(tmp_path,monkeypatch,[row],[old])
    assert doc['records'][0]['raw'].get('_nrc_withdrawal')


@pytest.mark.parametrize('description', [
    'A release of industrial wastewater entered Example River.',
    'Process waste water spilled to Example River.',
])
def test_industrial_only_narrative_does_not_qualify_generic_wastewater(description):
    r=rows(INCIDENT_COMMONS={'DESCRIPTION_OF_INCIDENT':description})
    r['MATERIAL_INVOLVED'][0]['NAME_OF_MATERIAL']='WASTEWATER'
    assert not N.in_scope(r)


def test_sewage_statement_survives_industrial_background():
    r=rows(INCIDENT_COMMONS={'DESCRIPTION_OF_INCIDENT':'An adjacent tank holds industrial wastewater. Raw sewage discharged to Example River.'})
    assert N.in_scope(r)


def test_storm_drain_name_without_water_impact_flag_is_not_water_evidence():
    r=rows(INCIDENT_DETAILS={'BODY_OF_WATER':'STORM DRAIN'},INCIDENT_COMMONS={'DESCRIPTION_OF_INCIDENT':'Sewage discharged to STORM DRAIN.'})
    r['MATERIAL_INVOLVED'][0]['IF_REACHED_WATER']='NO'
    assert not N.in_scope(r)


def test_unknown_location_is_not_an_explicit_foreign_correction(tmp_path,monkeypatch):
    old=record();row=rows(INCIDENT_COMMONS={'LOCATION_STATE':'UNKNOWN'})
    doc,_=run_rows(tmp_path,monkeypatch,[row],[old])
    assert doc['records']==[old]


def test_source_document_time_precedes_annual_partition():
    corrected=N.to_record(rows(),2025,AT)
    corrected['raw']['document_modified_at']='2026-11-28T00:00:00+00:00'
    old_document=N.to_record(rows(),2026,'2026-12-01T00:00:00Z')
    old_document['raw']['document_modified_at']='2026-11-01T00:00:00+00:00'
    assert N.merge_records([corrected],[old_document])==[corrected]


def test_saved_process_water_is_not_domestic_sewage():
    assert not N.in_scope(FIXTURES['1309908']['row'])
