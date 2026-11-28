"""Shared-file integration checks: run in a copy with W/shared-files.patch applied."""
from datetime import datetime, UTC
from build.status import month_of
from export.detail import detail_of
from ingest.ca_esmr import SOURCE_ID


def test_monthly_bounds_follow_pacific_calendar_including_dst():
    e={'source_id':SOURCE_ID,'started_at':'2026-03-01','time_precision':'month',
       'raw':{'time_zone':'America/Los_Angeles'}}
    a,z,m=month_of(e)
    assert (a,z,m)==(datetime(2026,3,1,8,tzinfo=UTC),datetime(2026,4,1,7,tzinfo=UTC),'2026-03')


def test_source_notes_and_duration_reach_detail_and_csv_fields():
    e={'source_id':SOURCE_ID,'raw':{'duration_text':'465 minutes','comments':'Event Flow Duration 7.75 hours',
        'location_description':'Pioneer Reservoir effluent after chlorination','date_basis':'Source sampling date and time; not a confirmed discharge start.'}}
    d=detail_of(e)
    assert d['duration_text']=='465 minutes'
    assert d['notes']=='Event Flow Duration 7.75 hours'
    assert d['location_description']=='Pioneer Reservoir effluent after chlorination'
    assert 'not a confirmed discharge start' in d['description']
