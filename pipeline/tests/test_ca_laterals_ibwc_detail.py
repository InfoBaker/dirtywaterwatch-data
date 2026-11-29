"""Requires the shared detail.py patch delivered with this change."""
from export.detail import detail_of
from common import event
import pytest

@pytest.mark.parametrize('source',['ca-swrcb-ciwqs-plps','ca-swrcb-ciwqs-plsd'])
def test_lateral_cause_and_source_volume_reach_public_detail(source):
    e=event(source_id=source,source_record_id='test',raw={'causes':'Root intrusion',
            'cause_explanation':'Roots blocked the lateral.','volume_to_surface_water_gal':'100.5',
            'receiving_water_narrative':'Sewage entered Test Creek.'})
    d=detail_of(e)
    assert d['cause']=='Root intrusion; Roots blocked the lateral.'
    assert d['volume_to_water_gal']==100.5
    assert d['description']=='Sewage entered Test Creek.'

def test_ibwc_cause_duration_and_limits_are_public():
    e=event(source_id='ca-ibwc-transboundary-notices',source_record_id='test',raw={
        'cause':'Pump failure','duration_text':'1 hour and 15 minutes',
        'notes':'The release gives no end time.'})
    d=detail_of(e)
    assert d['cause']=='Pump failure' and d['duration_text']=='1 hour and 15 minutes'
    assert d['notes']=='The release gives no end time.'
