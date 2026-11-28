"""Shared detail mapping regression tests; apply W/shared-files.patch before running."""
from export.detail import detail_of
from export import csv as csv_export
from ingest import oh_city_cso_common as C


def test_sandusky_cause_duration_and_scope_reach_public_details():
    record={'source_id':'oh-sandusky-cso-notices','raw':{'cause':'Rain','duration_hours':8.5,
            'notice_kind':'annual','time_note':C.TIME_NOTE,'source_time_issue':'Published end precedes start.',
            'outfall_scope':'The notice identifies possible outfalls.','public_access_areas':'Lions Park to Cedar Point'}}
    d=detail_of(record)
    assert d['cause']=='Rain' and d['duration_text']=='8.5 hours'
    assert 'source does not label' in d['notes'] and 'Published end precedes' in d['notes']
    assert d['location_description']=='Lions Park to Cedar Point'


def test_euclid_public_access_and_discharge_location_reach_details():
    d=detail_of({'source_id':'oh-euclid-cso-notification','raw':{'time_note':C.TIME_NOTE,
        'source':{'dischargeLocation':'Sims Park/Beach Pier (Public)','publicAccessArea':'Sims Park'}}})
    assert 'Sims Park/Beach Pier (Public)' in d['location_description']
    assert 'source does not label' in d['notes']
    assert 'cause' not in d


def test_defiance_zone_uncertainty_is_public_not_invented_cause():
    d=detail_of({'source_id':'oh-defiance-cso','raw':{'time_note':C.TIME_NOTE}})
    assert 'source does not label' in d['notes'] and 'cause' not in d


def test_existing_csv_columns_carry_the_new_details(tmp_path):
    import csv
    from common import event
    e=event(source_id='oh-sandusky-cso-notices',source_record_id='test',event_type='cso',
            npdes_permit='OH0027332',started_at='2025-03-30T21:30:00',time_precision='minute',
            raw={'state':'OH','cause':'Rain','duration_hours':8.5,'time_note':C.TIME_NOTE,
                 'public_access_areas':'Lions Park to Cedar Point'})
    e['detail']=detail_of(e)
    csv_export.write_csvs([e],[],[],tmp_path/'csv',states={'OH'},page_ids=set())
    with (tmp_path/'csv/all-reports-2025.csv').open() as stream:
        row=next(csv.DictReader(stream))
    assert row['cause']=='Rain' and row['duration_text']=='8.5 hours'
    assert row['location_description']=='Lions Park to Cedar Point'
    assert 'source does not label' in row['notes']
