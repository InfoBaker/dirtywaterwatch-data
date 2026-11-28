from common import event
from build import status as S
from export import detail as D


def test_akron_daily_duration_and_dry_weather_cause_reach_export():
    row=event(source_id='oh-akron-cso-notifications',source_record_id='example',event_type='cso',
        raw={'report_label':'Annual outfall-day report','duration_h':'23.0',
             'dry_weather_reports':[{'cause':'Concrete Material'}],'time_note':'Date only; no clock end.'})
    detail=D.detail_of(row)
    assert detail['duration_text']=='23.0 hours' and detail['cause']=='Concrete Material'
    assert detail['notes']=='Date only; no clock end.'


def test_toledo_duration_note_and_location_reach_export():
    row=event(source_id='oh-toledo-cso',source_record_id='example',event_type='cso',
        raw={'duration_minutes':'1,164','volume_note':'* best estimate','location_description':'Public outfall'})
    detail=D.detail_of(row)
    assert detail['duration_text']=='1,164 minutes'
    assert detail['volume_method']=='* best estimate'
    assert detail['location_description']=='Public outfall'


def test_akron_reviewed_zero_correction_sets_no_release_only_for_akron():
    row=event(source_id='oh-akron-cso-notifications',source_record_id='example',event_type='cso',
        raw={'annual_zero_correction':{'source_url':'https://example.org/annual.pdf',
              'basis':'The annual matrix reports zero duration and volume.'}})
    assert 'annual matrix' in S.no_release(row)
    row['source_id']='another-source'
    assert S.no_release(row) is None


def test_positive_duration_with_zero_volume_is_not_no_release():
    row=event(source_id='oh-akron-cso-notifications',source_record_id='example',event_type='cso',
        volume_gal=0,volume_text='0 MG',raw={'duration_h':'23.0'})
    assert S.no_release(row) is None

def test_daily_total_evidence_remains_visible_without_a_per_interval_volume():
    row=event(source_id='oh-akron-cso-notifications',source_record_id='example',event_type='cso',
        raw={'time_note':'Local clock times.', 'daily_report_summary':'2026-07-13 provisional outfall-day total: 0.2 MG.'})
    assert '0.2 MG' in D.detail_of(row)['notes']
