"""Small source excerpts and synthetic failures; no network."""
from pathlib import Path
import copy
import pytest
from ingest import pa_alcosan as A
from ingest import pa_alcosan_history as H

FIX = Path(__file__).parent / 'fixtures' / 'alcosan'
WATERS = {'slugs': ['allegheny-river-pa', 'monongahela-river-pa', 'ohio-river-pa'], 'missing': []}
URL = A.SITE + '/docs/default-source/cso-advisories/cso-2024.pdf'


def records(entries):
    return [A.period_record(p, WATERS) for p in A.group_periods(entries)]


def test_labeled_links_only():
    html = '<a href="/wrong.pdf"></a><a href="/docs/default-source/cso-advisories/cso-2024.pdf?v=1">CSO Alert Data 2024</a>'
    assert H.archive_links(html) == {2024: URL + '?v=1'}


def test_notification_identity_times_and_scope():
    entries = H.parse_messages((FIX / 'notifications.txt').read_text(), 2024, URL)
    a, = records(entries)
    b, = records(list(reversed(entries)) + entries)
    assert a['event_id'] == b['event_id'] == 'pa-alcosan:soak-20240401T0351'
    assert a['started_at'] == '2024-04-01T03:51:00-04:00'
    assert a['ended_at'] == '2024-04-01T14:14:00-04:00'
    assert a['time_precision'] == 'minute'
    assert a['published_at'] is None and a['reported_at'] is None
    assert a['volume_gal'] is None and a['volume_text'] is None
    assert a['raw'].get('cause') is None
    assert a['outfall_id'] is None and a['lat'] is None
    assert a['raw']['system_wide'] and a['raw']['time_zone'] == 'America/New_York'
    assert a['waterbody_text'] == 'Allegheny, Monongahela and Ohio rivers (ALCOSAN service area, system-wide)'
    assert a['water_match'] == 'inferred'
    assert a['source_url'] == URL
    assert {x['notification_id'] for x in a['raw']['archive_entries']} == {'1559555775573400','1559624495065106'}


def test_sent_time_is_not_start_or_end():
    entries = H.parse_messages((FIX / 'sent.txt').read_text(), 2025, URL)
    r, = records(entries)
    assert r['started_at'] == '2025-04-02T15:02:00-04:00'
    assert r['ended_at'] == '2025-04-02T15:33:00-04:00'
    assert r['reported_at'] == '2025-04-02T15:09:34-04:00'
    assert r['source_updated_at'] == '2025-04-02T15:36:57-04:00'


def test_dry_does_not_invent_an_end():
    text = '123456789012345 Dry Weather Operation System is in dry weather operation; No advisories are in effect\nIn: 05/01/2024 - 01:00 AM\nDry: 05/03/2024 - 02:00 AM'
    r, = records(H.parse_messages(text, 2024, URL))
    assert r['ended_at'] is None and r['status'] == 'ended'
    assert r['raw']['dry_at'] == '2024-05-03T02:00:00-04:00'
    assert r['parse_error']


def test_overlap_html_is_one_event_with_both_citations():
    entries = H.parse_messages((FIX / 'notifications.txt').read_text(), 2024, URL)
    html = {'alert_date': 'April 1, 2024', 'status': 'Overflows have ceased; Waterways may still be impaired.',
            'in': '04/01/2024 - 03:51 AM', 'out': '04/01/2024 - 02:14 PM', 'dry': None}
    r, = records(entries + [html])
    assert r['event_id'] == records([html])[0]['event_id']
    assert r['source_url'] == A.LOG_URL
    assert URL in r['raw']['source_urls'] and A.LOG_URL in r['raw']['source_urls']


def test_effective_rows_pair_only_explicit_ceased():
    rows = [dict(stage=s, effective=t, page=1, row=i+1) for i,(s,t) in enumerate([
        ('dry','May 1, 2016 - 8:00 a.m.'), ('effect','May 2, 2016 - 4:32 a.m.'),
        ('ceased','May 2, 2016 - 2:07 p.m.'), ('dry','May 4, 2016 - 2:07 p.m.'),
        ('effect','May 4, 2016 - 6:29 p.m.'), ('dry','May 7, 2016 - 7:11 p.m.')])]
    rs = records(H.status_entries(rows, 2016, URL))
    assert len(rs) == 2
    assert rs[0]['ended_at'] == '2016-05-02T14:07:00-04:00'
    assert rs[1]['ended_at'] is None
    assert rs[1]['status'] == 'ended'


def test_unknown_message_kept_and_test_notice_excluded():
    text = '123456789012345 ALCOSAN Notice This is a test.\n123456789012346 Overflows Ceased Changed wording\nIn: 4/29 - 3:00\nOut: 4/30 - 3:00'
    es = H.parse_messages(text, 2019, URL)
    assert len(es) == 1
    r, = records(es)
    assert r['started_at'] is None and r['ended_at'] is None and r['parse_error']
    assert r['published_at'] is None


def test_failed_archive_preserves_state(monkeypatch):
    state = {'archives': {'2024': {'url': URL, 'entries': [{'in': 'kept'}]}}}
    before = copy.deepcopy(state['archives']['2024']['entries'])
    class Session:
        def get(self,*a,**kw): raise TimeoutError('unavailable')
    errors = H.fetch_archives(Session(), state, {2024:URL}, '2026-11-28T12:00:00Z', refresh=True)
    assert errors and state['archives']['2024']['entries'] == before


def test_bad_effective_clock_retained_without_invented_end():
    rows = [{'stage':'effect','effective':'July 20, 2016 - 10:00 a.m.','page':1,'row':1},
            {'stage':'ceased','effective':'July 20, 2016 - 2311:30 a.m.','page':1,'row':2}]
    r, = records(H.status_entries(rows,2016,URL))
    assert r['ended_at'] is None and r['parse_error']
    assert '2311:30' in r['raw']['archive_entries'][-1]['effective_row']['effective']


def test_archive_future_typo_not_a_future_advisory():
    text='123456789012345 Overflows Ceased Overflows have ceased; Waterways may still be impaired.\nIn: 07/02/2033 - 07:06 AM\nOut: 07/02/2023 - 07:57 AM'
    r, = records(H.parse_messages(text,2023,URL))
    assert r['started_at'] is None and r['event_type'] == 'unknown'
    assert r['parse_error'] and r['published_at'] is None


def test_small_pdf_symbols_and_page_times():
    r, = records(H.parse_pdf((FIX / 'effective.pdf').read_bytes(),2015,URL))
    assert r['event_id'] == 'pa-alcosan:soak-20150501T0000'
    assert r['ended_at'] == '2015-05-01T05:00:00-04:00'
    assert r['raw']['dry_at'] == '2015-05-03T05:00:00-04:00'
    assert r['raw']['archive_entries'][0]['effective_row']['page'] == 1


def test_unknown_symbol_fails_document():
    from pypdf import PdfReader
    reader=PdfReader(FIX / 'effective.pdf')
    from pypdf.generic import DecodedStreamObject, NameObject
    unknown = DecodedStreamObject()
    unknown.set_data(b'unknown')
    reader.pages[0]['/Resources']['/XObject'][NameObject('/Im0')] = unknown
    with pytest.raises(ValueError,match='unknown status symbol'):
        H.status_rows(reader)


def test_source_down_retains_last_records(tmp_path,monkeypatch):
    import common
    monkeypatch.setattr(A,'STATE_PATH',tmp_path/'state.json')
    monkeypatch.setattr(common,'EVENTS_DIR',tmp_path)
    previous=records(H.parse_messages((FIX/'notifications.txt').read_text(),2024,URL))
    common.write_events(A.SOURCE_ID,previous)
    def down(*a,**kw): raise TimeoutError('unavailable')
    monkeypatch.setattr(A,'fetch_log',down)
    assert A.main([]) == 1
    payload=common.read_json(tmp_path/'pa-alcosan.json')
    assert not payload['ok'] and payload['records'] == previous


def test_source_zone_across_fall_clock_change():
    text = ('Nov 02, 2025 04:00:00 EST Overflows Ceased Overflows have ceased; Waterways may still be impaired.\n'
            'In: 11/01/2025 - 11:00 PM\nOut: 11/02/2025 - 03:00 AM')
    r, = records(H.parse_messages(text,2025,URL))
    assert r['started_at'] == '2025-11-01T23:00:00-04:00'
    assert r['ended_at'] == '2025-11-02T03:00:00-05:00'
    assert r['reported_at'] == '2025-11-02T04:00:00-05:00'


def test_partial_run_keeps_archive_and_new_html(tmp_path,monkeypatch):
    import common
    old = H.parse_messages((FIX/'notifications.txt').read_text(),2024,URL)
    state = {'entries': {}, 'archive_links': {'2024':URL},
             'archives': {'2024': {'url':URL,'entries':old,'checked_at':'2024-11-01T12:00:00Z'}}}
    monkeypatch.setattr(A,'STATE_PATH',tmp_path/'state.json')
    monkeypatch.setattr(common,'EVENTS_DIR',tmp_path)
    common.write_json(A.STATE_PATH,state)
    common.write_events(A.SOURCE_ID,records(old))
    before=common.read_json(tmp_path/'pa-alcosan.json')['last_ok_at']
    new={'alert_date':'October 14, 2026','status':'Overflows have ceased; Waterways may still be impaired.',
         'in':'10/14/2026 - 09:09 AM','out':'10/14/2026 - 09:32 AM','dry':None}
    monkeypatch.setattr(A,'fetch_log',lambda *a:([new],1,True))
    monkeypatch.setattr(A,'fetch_news',lambda *a:(0,None))
    monkeypatch.setattr(A,'river_slugs',lambda:WATERS)
    class Down:
        headers={}
        def get(self,*a,**kw): raise TimeoutError('unavailable')
    monkeypatch.setattr(A.requests,'Session',Down)
    assert A.main([]) == 1
    result=common.read_json(tmp_path/'pa-alcosan.json')
    assert not result['ok'] and result['last_ok_at'] == before
    assert {r['source_record_id'] for r in result['records']} == {'soak-20240401T0351','soak-20261014T0909'}
    archive=next(r for r in result['records'] if r['source_record_id']=='soak-20240401T0351')
    assert archive['fetched_at'] == '2024-11-01T12:00:00Z'
