from test_alcosan_history import records, H, FIX, URL


def test_system_advisory_not_merged_with_outfall_report():
    from build import status as S
    from common import event
    r, = records(H.parse_messages((FIX/'notifications.txt').read_text(),2024,URL))
    outfall=event(source_id='echo-sewer-overflow',source_record_id='example',event_type='cso',
                  npdes_permit='PA0025984',outfall_id='001',started_at=r['started_at'])
    assert S.find_duplicates([r,outfall]) == {}
