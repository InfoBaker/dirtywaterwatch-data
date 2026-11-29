"""Synthetic private-lateral rows using the live flat-file headers."""
from copy import deepcopy
import json
import pytest
from ingest import ca_swrcb_private_laterals as M
from build import status as S
NOW = '2026-11-28T19:00:00Z'

def current(**changes):
    return {'SPILL_ID': '990001', 'SPILL_START_DATE': '08/07/2026', 'SPILL_START_TIME': '00:00',
            'SPILL_END_DATE': '', 'SPILL_END_TIME': '', 'DATE_NOTIF': '08/07/2026', 'TIME_NOTIF': '08:30',
            'EST_TOT_SPILL_VOL': '100.5', 'SPILL_DEST': 'Surface Water',
            'SPILL_DEST_OTHER_DESC': 'Sewage entered Test Creek.', 'SPILL_CAUSES': 'Root Intrusion',
            'OWNER_NAME': 'Example property owner', 'LATTITUDE': '38.009', 'LONGTITUDE': '-122.05', **changes}

def history(**changes):
    return {'SPILL_ID': '880001', 'WDID': '2SSO99001', 'START_DT': '15-SEP-07 05.00.00.000000 PM',
            'EST_END_DT': '15-SEP-07 06.30.00.000000 PM', 'AGENCY_NOTIFY_DT': '09/15/2007 17:20',
            'SPILL_VOL': '1500', 'SPILL_VOL_REACH_SURF': '1100', 'SPILL_VOL_RECOVER': '400',
            'REACH_SURFACE': 'Yes', 'SPILL_CAUSE': 'Root intrusion',
            'LATTITUDE_DECIMAL_DEGREES': '38.009', 'LONGITUDE_DECIMAL_DEGREES': '-122.05',
            'FINAL_SPILL_DEST_EXPL': 'Test Creek', **changes}

@pytest.mark.parametrize('historical,row', [(False,current()), (True,history())])
def test_stable_identity_original_fields_and_retention(historical,row):
    records, meta = M.build([row], NOW, [], historical=historical)
    again, _ = M.build([row], '2026-11-29T19:00:00Z', records, historical=historical)
    assert again[0]['event_id'] == records[0]['event_id']
    assert all(again[0]['raw'][k] == v for k,v in row.items())
    kept, _ = M.build([], '2026-11-29T19:00:00Z', records, historical=historical)
    assert kept[0]['event_id'] == records[0]['event_id'] and kept[0]['fetched_at'] == NOW
    assert meta['water_records'] == 1

def test_precision_zone_volume_and_no_invented_end():
    a = M.build([current()], NOW, [])[0][0]
    assert a['started_at'] == '2026-08-07T00:00:00-07:00' and a['time_precision'] == 'minute'
    assert a['ended_at'] is None and a['status'] == 'unknown'
    assert a['reported_at'] == '2026-08-07T08:30:00-07:00' and a['published_at'] is None
    assert a['volume_gal'] == 100.5 and a['raw']['causes'] == 'Root Intrusion'
    assert a['raw']['time_zone'] == 'America/Los_Angeles'
    day = M.build([current(SPILL_START_TIME='')], NOW, [])[0][0]
    assert day['started_at'] == '2026-08-07' and day['time_precision'] == 'day'
    h = M.build([history()], NOW, [], historical=True)[0][0]
    assert h['started_at'] == '2007-09-15T17:00:00-07:00'
    assert h['ended_at'] == '2007-09-15T18:30:00-07:00'
    assert h['raw']['volume_to_surface_water_gal'] == '1100' and h['volume_gal'] == 1500

@pytest.mark.parametrize('destination,expected', [('Surface Water',True),
    ('Drainage Conveyance System that discharges to surface water',True),
    ('Drainage Conveyance System',False), ('Paved Surface',False), ('',False)])
def test_current_water_destination(destination,expected):
    e = M.build([current(SPILL_DEST=destination,SPILL_DEST_OTHER_DESC='')], NOW, [])[0][0]
    assert e['raw']['reached_water'] is expected

def test_historical_conflicting_volume_is_retained_for_review():
    e = M.build([history(REACH_SURFACE='No')],NOW,[],historical=True)[0][0]
    assert e['raw']['reached_water'] is False and e['raw']['_water_conflict']
    assert e['raw']['volume_to_surface_water_gal'] == '1100'

def test_failed_or_truncated_read_keeps_last_success(tmp_path):
    out=tmp_path/'events.json';good=M.build([current()],NOW,[])[0]
    out.write_text(json.dumps({'records':good,'last_ok_at':NOW,'meta':{}}))
    assert M.run_file(False, out, tmp_path/'missing.txt', NOW) == 1
    assert json.loads(out.read_text())['records'] == good
    with pytest.raises(ValueError):M.read_rows('SPILL_ID\tSPILL_START_DATE\n990001\n')

def test_lateral_placement_reuses_named_water_rules():
    from shapely.geometry import mapping, LineString
    water={'slug':'test-creek-ca','name':'Test Creek','kind':'river','state':'CA',
           'bbox':[-122.1,38,-122,38], 'geometry':mapping(LineString([(-122.1,38),(-122,38)]))}
    resolver=S.Resolver({'test-creek-ca':water},[],{},{},{})
    e=M.build([current()],NOW,[])[0][0];before=deepcopy(e);p=resolver.resolve(e)
    assert p['water_slugs']==['test-creek-ca'] and p['water_match']=='name' and e==before
    e=M.build([current(SPILL_DEST_OTHER_DESC='')],NOW,[])[0][0];p=resolver.resolve(e)
    assert p['water_match']=='inferred' and p['ciwqs_placement']['determined_by']=='DirtyWaterWatch'
    e=M.build([current(SPILL_DEST_OTHER_DESC='Sewage did not reach Test Creek.')],NOW,[])[0][0]
    assert resolver.resolve(e)['water_slugs']==[]

def test_implausible_historical_start_is_not_a_future_event():
    e=M.build([history(START_DT='20-SEP-99 10.00.00.000000 AM')],NOW,[],historical=True)[0][0]
    assert e['started_at'] is None and e['raw']['_start_not_used']
    assert e['raw']['START_DT']=='20-SEP-99 10.00.00.000000 AM'

def test_nonexistent_pacific_clock_is_not_an_invented_instant():
    e=M.build([current(SPILL_START_DATE='03/08/2026',SPILL_START_TIME='02:30')],NOW,[])[0][0]
    assert e['started_at'] is None and e['parse_error']

def test_raw_field_declarations_match_private_lateral_headers():
    from pathlib import Path
    import yaml
    root=Path(__file__).resolve().parents[2]
    current=yaml.safe_load((root/f'data/sources/{M.CURRENT}.yaml').read_text())['raw_fields']
    historic=yaml.safe_load((root/f'data/sources/{M.HISTORY}.yaml').read_text())['raw_fields']
    assert 'OWNER_NAME' in current['customer_identifier']
    assert {'ADDRESS','CITY','ZIP'}<=set(historic['customer_identifier'])
    assert current['reporter_contact']==historic['reporter_contact']==[]

def test_lateral_geometry_association_is_labelled_as_ours():
    from shapely.geometry import mapping, LineString
    water={'slug':'test-creek-ca','name':'Test Creek','kind':'river','state':'CA',
           'bbox':[-122.1,38,-122,38], 'geometry':mapping(LineString([(-122.1,38),(-122,38)]))}
    resolver=S.Resolver({'test-creek-ca':water},[],{},{},{})
    e=M.build([current(SPILL_DEST_OTHER_DESC='',LATTITUDE='38')],NOW,[])[0][0]
    p=resolver.resolve(e)
    assert p['water_slugs']==['test-creek-ca']
    assert p['ciwqs_placement']['determined_by']=='DirtyWaterWatch'
    assert 'our geographic determination' in p['note']


def test_affirmative_named_water_text_uses_existing_caution_override():
    from build.status import text_over_flag
    e=M.build([history(REACH_SURFACE='No',FINAL_SPILL_DEST_EXPL='Sewage entered Test Creek.')],NOW,[],historical=True)[0][0]
    assert text_over_flag(e)
    assert e['raw']['REACH_SURFACE']=='No'
    assert e['raw']['_reached_water_words']=='Sewage entered Test Creek.'
    assert 'form answered' in e['raw']['_reached_water_basis']


@pytest.mark.parametrize('narrative',['Sewage did not enter Test Creek.','The drain leads to Test Creek.',
    'If sewage enters Test Creek, samples will be taken.'])
def test_negative_or_conditional_narrative_does_not_override_flag(narrative):
    e=M.build([history(REACH_SURFACE='No',FINAL_SPILL_DEST_EXPL=narrative)],NOW,[],historical=True)[0][0]
    assert e['raw']['reached_water'] is False
