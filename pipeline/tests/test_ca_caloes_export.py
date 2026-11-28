"""Run with W/shared-files.patch applied in an integration copy."""
from export.detail import detail_of
from ingest.ca_caloes import SOURCE_ID


def test_caloes_source_fields_reach_public_detail():
    d = detail_of({'source_id':SOURCE_ID, 'raw':{
        'CAUSE':'Root blockage', 'CAUSE_Other':'Roots in joint', 'Description':'Sewage reached Example Creek.',
        'Location':'Example Road', 'City':'Example City', 'Water?':'Yes', 'Original/Update':'Original'}})
    assert d['cause'] == 'Root blockage; Roots in joint'
    assert d['town'] == 'Example City'
    assert d['location_description'] == 'Example Road'
    assert d['description'] == 'Sewage reached Example Creek.'
    assert d['water_reach'] == 'Yes'
