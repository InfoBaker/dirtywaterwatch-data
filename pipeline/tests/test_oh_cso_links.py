import copy
from build import oh_cso_links as L
from ingest import oh_cso_history as H


def row(eid, source, start='2025-01-01', outfall='057', precision='day', permit='OH0043991'):
    return {'event_id':eid,'source_id':source,'npdes_permit':permit,'outfall_id':outfall,
            'event_type':'cso','started_at':start,'time_precision':precision,'waterbody_text':'Big Creek','raw':{}}


def test_exact_outfall_day_link_to_epa_and_state_not_monthly():
    city=row('city',H.NE_ID)
    epa=row('epa','echo-cso-events')
    state=row('state','oh-epa-spills-opendata')
    monthly=row('monthly','echo-cso-dmr-monthly',precision='month')
    events=[city,epa,state,monthly]
    assert L.find_duplicates(events)=={'epa':'city','state':'city'}
    assert city['raw']['related_monthly_records'][0]['event_id']=='monthly'
    assert monthly.get('duplicate_of') is None


def test_no_fuzzy_system_day_or_multi_outfall_match():
    city=row('city',H.NE_ID)
    assert L.find_duplicates([city,row('epa','echo-cso-events',outfall=None)])=={}
    assert L.find_duplicates([city,row('epa','echo-cso-events',outfall='058')])=={}
    other=copy.deepcopy(city);other['event_id']='second'
    assert L.find_duplicates([city,other,row('epa','echo-cso-events')])=={}
    state=row('state','oh-epa-spills-opendata',permit=None)
    assert L.find_duplicates([city,state])=={}


def test_two_same_day_events_link_only_by_exact_start():
    a=row('a',H.NE_ID,'2025-01-01T05:00:00Z',precision='minute')
    b=row('b',H.NE_ID,'2025-01-01T10:00:00Z',precision='minute')
    e=row('epa','echo-cso-events','2025-01-01T00:00:00-05:00',precision='minute')
    assert L.find_duplicates([a,b,e])=={'epa':'a'}


def test_neorsd_plant_outfall_aliases_are_cited():
    city=row('city',H.NE_ID,outfall='001')
    epa=row('epa','echo-cso-events',outfall='002',permit='OH0024643')
    assert L.find_duplicates([city,epa])=={'epa':'city'}
    assert '3PF00001' in epa['raw']['duplicate_basis']

def test_state_overflow_type_can_differ_when_same_permitted_outfall():
    city=row('city',H.NE_ID)
    state=row('state','oh-epa-spills-opendata');state['event_type']='sso'
    assert L.find_duplicates([city,state])=={'state':'city'}
