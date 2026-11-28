"""Synthetic and trimmed saved reports, without real contacts or street addresses."""
import io
import json
import zipfile
from copy import deepcopy
from pathlib import Path

import pytest
from ingest import ca_caloes as C

FETCH = '2026-11-28T17:00:00Z'
URL = 'https://download.veoci.com/example/2024.xlsx'


def legacy(**extra):
    return {'Control#': "'24-0123", 'Notified Date': '01/04/2024 09:15',
            'Incident Date': '01/04/2024', 'Time': '0810',
            '1. Substance': 'Raw sewage', '1. Quantity': '1,200', '1. Measure': 'Gallon(s)',
            '1. Type': 'Sewage', 'Water?': 'Yes', 'Water Way': 'Example Creek',
            'Agency': 'Example Public Works', 'Location': 'Example Road at Park Road',
            'City': 'Example City', 'County': 'Example County', 'CAUSE': 'Root blockage', **extra}


def doc(rows, **kw):
    return {'url': URL, 'published_at': '2024-02-07T18:00:00Z', 'rows': rows, **kw}


def test_identity_clocks_fields_and_no_invented_end():
    a = C.build([doc([legacy()])], FETCH, [], [])[0]
    b = C.build([doc([legacy()])], '2026-11-29T17:00:00Z', [a], [])[0]
    assert a['event_id'] == b['event_id'] == C.SOURCE_ID + ':24-0123'
    assert a['started_at'] == '2024-01-04T08:10:00-08:00'
    assert a['reported_at'] == '2024-01-04T09:15:00-08:00'
    assert a['published_at'] == '2024-02-07T18:00:00Z'
    assert a['fetched_at'] == FETCH and a['source_updated_at'] is None
    assert a['time_precision'] == 'minute'
    assert a['ended_at'] is None and a['status'] == 'unknown'
    assert a['volume_gal'] == 1200 and a['volume_text'] == '1,200 Gallon(s)'
    assert a['material'] == 'Raw sewage' and a['waterbody_text'] == 'Example Creek'
    assert a['raw']['CAUSE'] == 'Root blockage' and a['raw']['county'] == 'Example County'
    assert a['discharger_name'] is None  # reporting agency is not necessarily responsible


@pytest.mark.parametrize('day,clock,want,precision', [
    ('07/04/2024', '0', '2024-07-04T00:00:00-07:00', 'minute'),
    ('07/04/2024', '', '2024-07-04', 'day'),
    ('45505', '810', '2024-08-01T08:10:00-07:00', 'minute'),
])
def test_source_time_precision(day, clock, want, precision):
    a = C.build([doc([legacy(**{'Incident Date': day, 'Time': clock})])], FETCH, [], [])[0]
    assert a['started_at'] == want and a['time_precision'] == precision


def test_uncertain_quantity_never_becomes_total():
    a = C.build([doc([legacy(**{'1. Quantity': '< 1,200', 'CAUSE': 'Unknown'})])], FETCH, [], [])[0]
    assert a['volume_gal'] is None and a['volume_text'] == '< 1,200 Gallon(s)'
    assert a['raw']['CAUSE'] == 'Unknown'


def modern(control='26 - 0123', **kw):
    return {'Control #': control, 'Original/Update': 'Original', 'Created': '46296.58819444444',
            'Water': 'Yes', 'Type': 'Sewage', 'City': 'Example City', 'County': 'Example County',
            'Substance/QTY/Measure/Rate/Type': 'Raw Sewage = 1200 Gallon(s) N/A Sewage', **kw}


def test_modern_updates_grouped_no_summing_or_report_date_as_incident():
    original = modern()
    update = modern(**{'Original/Update': 'Update', 'Created': '46297.5', 'Type': '',
                       'Water': 'No', 'Substance/QTY/Measure/Rate/Type': 'Sewage = 200 Gallon(s) N/A Sewage'})
    a = C.build([doc([update, original])], FETCH, [], [])[0]
    assert a['source_record_id'] == '26-0123' and a['started_at'] is None
    assert a['reported_at'] == '2026-10-01T14:07:00-07:00'
    assert a['source_updated_at'] == '2026-10-02T12:00:00-07:00'
    assert a['volume_gal'] is None
    assert a['volume_text'] == update['Substance/QTY/Measure/Rate/Type']
    assert len(a['raw']['reports']) == 2 and a['raw']['reached_water'] is True
    assert C.build([doc([original, update])], FETCH, [], []) == [a]


def test_filter_whole_control_including_water_updates_and_threat():
    rows = [modern('26 - 1', Water='No'), modern('26 - 1', Type='', Water='Yes'),
            modern('26 - 2', Water='No'), modern('26 - 3', Type='Petroleum',
                **{'Substance/QTY/Measure/Rate/Type': 'Oil = 2 Gallon(s) N/A Petroleum'}),
            legacy(**{'Control#': '24-2', 'Water?': 'Threatened'})]
    assert {r['source_record_id'] for r in C.build([doc(rows)], FETCH, [], [])} == {'26-0001', '24-0002'}


def ciwqs(**kw):
    return {'event_id': 'ca-swrcb-ciwqs-spills-flatfile:900001',
            'source_id': 'ca-swrcb-ciwqs-spills-flatfile', 'source_record_id': '900001',
            'started_at': '2024-01-04T08:10:00-08:00', 'volume_gal': 1200,
            'outfall_name': 'Example Road at Park Road',
            'raw': {'caloes_control_number': '24-0123'}, **kw}


def test_explicit_link_requires_actual_target_and_unique_control():
    a = C.build([doc([legacy()])], FETCH, [], [ciwqs()])[0]
    assert a['duplicate_of'] == ciwqs()['event_id']
    assert 'control number' in a['raw']['_duplicate_basis']
    assert C.build([doc([legacy()])], FETCH, [], [])[0]['duplicate_of'] is None
    other = ciwqs(event_id='ca-swrcb-ciwqs-spills-flatfile:900002', source_record_id='900002')
    assert C.build([doc([legacy()])], FETCH, [], [ciwqs(), other])[0]['duplicate_of'] is None


def test_exact_date_place_volume_link_not_city_or_similar_volume():
    target = ciwqs(raw={'municipality': 'Example City'})
    assert C.build([doc([legacy()])], FETCH, [], [target])[0]['duplicate_of'] == target['event_id']
    for bad in [dict(target, volume_gal=1201), dict(target, outfall_name='Example City'),
                dict(target, started_at='2024-01-05T08:10:00-08:00')]:
        assert C.build([doc([legacy()])], FETCH, [], [bad])[0]['duplicate_of'] is None


def test_cited_ciwqs_id_and_retention():
    target = ciwqs(raw={}, volume_gal=1500)
    old = C.build([doc([legacy(Description='CIWQS spill ID: 900001')])], FETCH, [], [target])
    assert old[0]['duplicate_of'] == target['event_id']
    assert C.build([], '2026-11-29T17:00:00Z', old, [target]) == old


def test_down_source_retains_records_and_last_success(tmp_path, monkeypatch):
    path = tmp_path / (C.SOURCE_ID + '.json')
    old = C.build([doc([legacy()])], FETCH, [], [])
    path.write_text(json.dumps({'records': old, 'last_ok_at': FETCH, 'meta': {}}))
    monkeypatch.setattr(C, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(C, 'CACHE_DIR', tmp_path / 'cache')
    monkeypatch.setattr(C, 'STATE_FILE', tmp_path / 'state.json')
    def fail(*args, **kwargs):
        raise RuntimeError('source unavailable')
    monkeypatch.setattr(C, 'fetch_documents', fail)
    assert C.main([]) == 1
    saved = json.loads(path.read_text())
    assert saved['records'] == old and saved['last_ok_at'] == FETCH and saved['ok'] is False


def test_dashboard_discovery_publication_timestamp_and_moving_month():
    url = 'https://download.veoci.com/public/November%202026.xlsx'
    link = {'url': url, 'publicInfo': [{'url': url, 'created': 1793765269000, 'modified': 1793765269000}]}
    files = C.discover({'tiles': {'1': {'links': json.dumps([link])}}})
    assert len(files) == 1 and files[0]['url'] == url
    assert files[0]['published_at'] == '2026-11-04T04:07:49Z'


def test_xlsx_merged_cells_carried_only_inside_merge():
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    def cell(ref, text):
        return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'
    rows = ['<row r="1">'+cell('A1','Control #')+cell('B1','Type')+cell('C1','Water')+'</row>',
            '<row r="2">'+cell('A2','26 - 1')+cell('B2','Sewage')+cell('C2','Yes')+'</row>',
            '<row r="3">'+cell('A3','26 - 1')+'</row>', '<row r="4">'+cell('A4','26 - 2')+cell('B4','Oil')+'</row>']
    buf = io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        z.writestr('xl/workbook.xml', f'<workbook xmlns="{ns}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Reports" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', f'<worksheet xmlns="{ns}"><sheetData>{"".join(rows)}</sheetData><mergeCells><mergeCell ref="B2:B3"/><mergeCell ref="C2:C3"/></mergeCells></worksheet>')
    parsed = C.read_rows(buf.getvalue())
    assert parsed[1]['Type'] == 'Sewage' and parsed[1]['Water'] == 'Yes'
    assert not parsed[2].get('Water')


def test_pdf_fields_preserve_named_water_cause_party_and_original_clock():
    # Fixed-width synthetic version of the public form; no real contact details.
    page = '''Governor's Office Emergency Services
Hazardous Materials Spill Report
DATE/TIME: 10/01/2026 14:07    RECEIVED BY: XXXXX    CONTROL#: 26 - 0123
1.a. PERSON NOTIFYING Cal OES:
1. NAME:    2. AGENCY:     3. PHONE#:
XXXXX       Example City  XXXXX
2. SUBSTANCE TYPE:
g. DESCRIPTION:
A pump failure released sewage into Example Creek.
h. STOPPAGE/          j. WATERWAY:         k. DRINKING WATER IMPACTED:
Stopped / Contained     Example Creek       No
3. a. INCIDENT LOCATION: Example Road at Park Road
4. INCIDENT DESCRIPTION:
a. DATE:    TIME (Military):    c. SITE:    d. REPORTED CAUSE    e. INJURIES
10/01/      12:51               Waterway    Mechanical          None
2026
5. SUSPECTED RESPONSIBLE PARTY:
a. NAME:    b. AGENCY:               c. PHONE#:
XXXXX       Example Sanitation       XXXXX
6. NOTIFICATION INFORMATION:
'''
    parsed = C.parse_pdf_pages([page], 'https://download.veoci.com/public/test.pdf')
    assert parsed['26-0123']['Incident Date'] == '10/01/2026'
    assert parsed['26-0123']['Time'] == '12:51'
    assert parsed['26-0123']['Water Way'] == 'Example Creek'
    assert parsed['26-0123']['CAUSE'] == 'Mechanical'
    assert parsed['26-0123']['Responsible Party'] == 'Example Sanitation'
    a = C.build([doc([modern()], details=parsed)], FETCH, [], [])[0]
    assert a['started_at'] == '2026-10-01T12:51:00-07:00'
    assert a['waterbody_text'] == 'Example Creek'
    assert a['discharger_name'] == 'Example Sanitation'
    assert a['ended_at'] is None  # stopped/contained gives no end time
    assert a['raw']['pdf_source_url'].endswith('test.pdf#page=1')


def test_dst_ambiguous_time_not_assigned_an_invented_offset():
    assert C.local_time('11/01/2026', '0130') == (None, None)
    assert C.local_time('03/08/2026', '0230') == (None, None)


def test_partial_file_read_retains_earlier_evidence_for_same_control():
    first = doc([modern()], url='https://download.veoci.com/public/september.xlsx',
                details={'26-0123': {'Incident Date': '09/30/2026', 'Time': '2300', 'Water Way': 'Example Creek'}})
    old = C.build([first], FETCH, [], [])
    new = doc([modern(**{'Original/Update': 'Update', 'Created': '46297.5', 'Water': 'No'})])
    saved = C.build([new], '2026-11-29T17:00:00Z', old, [])[0]
    assert saved['started_at'] == old[0]['started_at']
    assert saved['waterbody_text'] == 'Example Creek'
    assert len(saved['raw']['reports']) == 2


def test_unknown_unit_and_update_do_not_link_by_volume():
    a = C.build([doc([modern()])], FETCH, [], [ciwqs(raw={})])[0]
    assert a['duplicate_of'] is None


def test_named_water_and_known_impact_columns_kept_separately():
    pages = ['''Hazardous Materials Spill Report
CONTROL#: 26 - 0123
h. STOPPAGE/          j. WATERWAY:        l. KNOWN IMPACT
Stopped / Contained     Storm Drain        Example Creek
3. a. INCIDENT LOCATION: Example Road
4. INCIDENT DESCRIPTION:
a. DATE:   d. REPORTED CAUSE
10/01/2026 Mechanical
5. SUSPECTED RESPONSIBLE PARTY:
6. NOTIFICATION INFORMATION:
''']
    fields = C.parse_pdf_pages(pages, 'https://download.veoci.com/public/test.pdf')['26-0123']
    assert fields['known_impact'] == 'Example Creek'
    a = C.build([doc([modern()], details={'26-0123':fields})], FETCH, [], [])[0]
    assert a['waterbody_text'] == 'Storm Drain; Example Creek'


def test_pdf_coordinate_cells_handle_split_font_words_and_wrapping():
    class Page:
        def extract_text(self, visitor_text):
            rows = [('h. ST',0,100),('OPPAGE/',10,100),('j.',100,100),('WATERWAY:',100,90),
                    ('k. DRINKING',200,100),('IMPACTED:',200,90),('l.',300,100),
                    ('KNOWN IMPACT',310,90),('M.',400,100),('MARITIME',410,90),
                    ('Stopped / Contained',0,70),('Storm drain\n',100,75),
                    ('to Example Creek',100,65),('No',200,70),('Example Creek',300,70),
                    ('No',400,70),('3. a. INCIDENT LOCA',0,50),('TION:',50,50)]
            for value,x,y in rows:
                visitor_text(value,[1,0,0,1,0,0],[1,0,0,1,x,y],None,10)
            return 'CONTROL#: 26 - 0123'
    fields = C.pdf_page(Page())['fields']
    assert fields['Water Way'] == 'Storm drain to Example Creek'
    assert fields['known_impact'] == 'Example Creek'


def test_agency_history_links_are_discovered_without_guessed_filenames():
    html = '<a href="https://www.caloes.ca.gov/wp-content/uploads/Fire-Rescue/Documents/2024-HazMat-Spill-Reports.xlsx">2024</a>'
    files = C.discover_history(html)
    assert len(files) == 1 and files[0]['published_at'] is None
    assert files[0]['url'].startswith('https://www.caloes.ca.gov/')


def test_explicit_threat_in_narrative_but_not_negation():
    yes = modern(Water='No', Description='The spill threatens Example Creek.')
    no = modern('26 - 2',Water='No',Description='The spill does not threaten Example Creek.')
    records = C.build([doc([yes,no])],FETCH,[],[])
    assert len(records) == 1 and records[0]['raw']['threatens_water'] is True


def test_modern_original_exact_gallons_not_a_rate_or_update():
    row = modern()
    assert C.build([doc([row])],FETCH,[],[])[0]['volume_gal'] == 1200
    row['Substance/QTY/Measure/Rate/Type'] = 'Sewage = 1200 Gallon(s) Per Hour Sewage'
    assert C.build([doc([row])],FETCH,[],[])[0]['volume_gal'] is None


def test_industrial_wastewater_is_not_automatically_sewage():
    row = legacy(**{'1. Type': 'Other', '1. Substance': 'Industrial wastewater'})
    assert C.build([doc([row])],FETCH,[],[]) == []


def test_ciwqs_already_linked_history_resolves_to_existing_canonical_record():
    target = ciwqs()
    history = ciwqs(source_id='ca-swrcb-ciwqs-sso-2006-order',
                   event_id='ca-swrcb-ciwqs-sso-2006-order:900001', duplicate_of=target['event_id'])
    a = C.build([doc([legacy()])],FETCH,[],[target,history])[0]
    assert a['duplicate_of'] == target['event_id']


def test_pdf_field_provenance_keeps_publication_and_fetch_times_apart():
    d = doc([modern()], details={'26-0123': {'Incident Date':'10/01/2026',
                   'pdf_source_url':'https://download.veoci.com/public/test.pdf#page=2'}},
            pdf_url='https://download.veoci.com/public/test.pdf',
            pdf_fetched_at='2026-11-28T17:01:00Z', pdf_published_at='2026-11-04T04:00:00Z')
    a = C.build([d],FETCH,[],[])[0]
    assert a['fetched_at'] == '2026-11-28T17:01:00Z'
    assert a['raw']['pdf_fetched_at'] == '2026-11-28T17:01:00Z'
    assert a['raw']['pdf_published_at'] == '2026-11-04T04:00:00Z'
    assert a['reported_at'] == '2026-10-01T14:07:00-07:00'


def test_pdf_validators_preserve_fetch_clock_without_saved_decoded_or_bulk_pdf(tmp_path, monkeypatch):
    monkeypatch.setattr(C,'CACHE_DIR',tmp_path/'build')
    monkeypatch.setattr(C,'read_pdf',lambda content,url:{'26-0123':{'CAUSE':'Blockage'}})
    def raw_save(source,content,ext):
        p=tmp_path/'raw'/('original.'+ext);p.parent.mkdir(exist_ok=True);p.write_bytes(content);return p
    monkeypatch.setattr(C,'save_raw',raw_save)
    class Response:
        status_code=200
        content=b'%PDF-synthetic'
        headers={'ETag':'example-tag'}
        def raise_for_status(self): pass
    class Session:
        def __init__(self): self.calls=[]
        def get(self,url,**kwargs):
            self.calls.append(kwargs)
            r=Response();r.status_code=200 if len(self.calls)==1 else 304;return r
    sess=Session()
    files={}
    a,at=C.cached_get(sess,'https://download.veoci.com/public/test.pdf','pdf',files)
    b,bt=C.cached_get(sess,'https://download.veoci.com/public/test.pdf','pdf',files)
    assert a=={'26-0123':{'CAUSE':'Blockage'}} and b is None and at==bt
    assert sess.calls[1]['headers']['If-None-Match']=='example-tag'
    assert not list((tmp_path/'build').glob('*.pdf'))
    assert (tmp_path/'raw'/'original.pdf').exists()


@pytest.mark.parametrize('quantity',['1,2','1000,2000','1 200','1,200-2,000'])
def test_malformed_or_multiple_quantities_not_concatenated(quantity):
    assert C.numeric_gallons(quantity,'gallons') is None


def test_ciwqs_citation_and_threat_in_companion_report():
    d = doc([modern(Water='No')],details={'26-0123':{
        'Description':'The spill threatens Example Creek. CIWQS spill ID: 900001'}})
    a = C.build([d],FETCH,[],[ciwqs(raw={})])[0]
    assert a['duplicate_of']==ciwqs()['event_id']
    assert a['raw']['threatens_water'] is True


def test_pdf_fields_kept_from_earlier_form_keep_earlier_citation():
    pages = [{'text':'CONTROL#: 26 - 0123','fields':{'Incident Date':'10/01/2026','Time':'1200'}},
             {'text':'CONTROL#: 26 - 0123','fields':{'Incident Date':'10/01/2026'}}]
    parsed=C.parse_pdf_pages(pages,'https://download.veoci.com/public/test.pdf')['26-0123']
    assert parsed['Time']=='1200'
    assert parsed['_pdf_field_sources']['Time'].endswith('#page=1')
    assert parsed['_pdf_field_sources']['Incident Date'].endswith('#page=2')


def test_pdf_split_date_digits_and_unknown_stoppage():
    class Page:
        def extract_text(self,visitor_text):
            rows=[('h. ST',0,200),('OPPAGE/',10,200),('j. WATERWAY:',100,200),
                  ('k. DRINKING',200,200),('l. MARITIME',300,200),('M. KNOWN IMPACT',400,200),
                  ('Unknown if Stopped / Unknown if Contained',0,180),('Example Creek',100,180),
                  ('No',200,180),('No',300,180),('Example Lagoon',400,180),
                  ('3. a. INCIDENT LOCA',0,160),('TION:',80,160),
                  ('4. INCIDENT DESCRIPTION:',0,150),('a. DA',0,140),('TE:',15,140),
                  ('b. TIME',100,140),('c. SITE:',200,140),('d. REPORTED CAUSE',300,140),
                  ('e. INJURIES',400,140),('10/1',0,120),('1/\n',15,120),('2026',0,110),
                  ('09:36',100,120),('Business',200,120),('Blockage',300,120),('None',400,120),
                  ('5. SUSPECTED RESPONSIBLE PARTY:',0,100)]
            for v,x,y in rows: visitor_text(v,[],[1,0,0,1,x,y],None,10)
            return 'CONTROL#: 26 - 0123'
    f=C.pdf_page(Page())['fields']
    assert f['Incident Date']=='10/11/2026' and f['Time']=='09:36'
    assert f['Water Way']=='Example Creek' and f['known_impact']=='Example Lagoon'


def test_day_precision_keeps_pacific_zone_and_explicit_citizen_provenance():
    a=C.build([doc([legacy(Agency='Private Citizen',Time='')])],FETCH,[],[])[0]
    assert a['raw']['time_zone']=='America/Los_Angeles'
    assert a['raw']['report_provenance']=='citizen'


@pytest.mark.parametrize('words,include',[
    ('Sewage flowed into Example Creek.',True),
    ('Sewage may have entered Example Creek.',True),
    ('Sewage did not enter Example Creek.',False),
    ('Crews prevented sewage from entering Example Creek.',False),
    ('The spill was near Example Creek.',False),
])
def test_text_over_water_flag_is_caution_with_exact_source_words(words,include):
    d=doc([modern(Water='No',Description=words)])
    rs=C.build([d],FETCH,[],[])
    assert bool(rs)==include
    if include:
        assert rs[0]['waterbody_text']=='Example Creek'
        assert rs[0]['raw']['reached_water']=='text'
        assert 'Example Creek' in rs[0]['raw']['_reached_water_words']


def test_published_update_log_can_confirm_water_despite_original_no_flag():
    details={'26-0123':{'pdf_text':'Hazardous Materials Spill Report UPDATE\nAll Updates:\nThe wastewater entered Example\nCreek.',
                       'Description':'The original report said no waterways were impacted.'}}
    a=C.build([doc([modern(Water='No')],details=details)],FETCH,[],[])[0]
    assert a['raw']['reached_water']=='text'
    assert a['waterbody_text']=='Example Creek'


def test_legacy_pdf_named_month_incident_date_and_cause():
    assert C.local_time('2025-Jan-02','0010')==('2025-01-02T00:10:00-08:00','minute')
    class Page:
        def extract_text(self,visitor_text):
            rows=[('4. INCIDENT DESCRIPTION:',0,150),('a. DATE:',0,140),('b. TIME',100,140),
                  ('c. SITE:',200,140),('d. REPORTED CAUSE',300,140),('e. INJURIES',400,140),
                  ('2025-Jan-02',0,120),('00:10',100,120),('Facility',200,120),
                  ('Mechanical',300,120),('None',400,120),('5. SUSPECTED RESPONSIBLE PARTY:',0,100)]
            for v,x,y in rows:visitor_text(v,[],[1,0,0,1,x,y],None,10)
            return 'CONTROL#: 25 - 0123'
    f=C.pdf_page(Page())['fields']
    assert f['Incident Date']=='2025-Jan-02' and f['Time']=='00:10' and f['CAUSE']=='Mechanical'


def test_pdf_wrapped_cell_words_keep_spaces_without_splitting_font_fragments():
    class Page:
        def extract_text(self,visitor_text):
            rows=[('4. INCIDENT DESCRIPTION:',0,150),('a. DATE:',0,140),('b. TIME',100,140),
                  ('c. SITE:',200,140),('d. REPORTED CAUSE',300,140),('e. INJURIES',400,140),
                  ('2025-Jan-02',0,120),('00:10',100,120),('Facility',200,120),
                  ('Hu',300,120),('man',310,120),('Error',300,110),('None',400,120),
                  ('5. SUSPECTED RESPONSIBLE PARTY:',0,100)]
            for v,x,y in rows:visitor_text(v,[],[1,0,0,1,x,y],None,10)
            return 'CONTROL#: 25 - 0123'
    assert C.pdf_page(Page())['fields']['CAUSE']=='Human Error'


def test_malformed_ancient_year_retained_without_repair_or_historical_offset():
    row=legacy(**{'Incident Date':'12/04/0424','Time':'1212'})
    a=C.build([doc([row])],FETCH,[],[])[0]
    assert a['started_at'] is None and a['time_precision'] is None
    assert a['raw']['Incident Date']=='12/04/0424' and a['raw']['Time']=='1212'
    assert a['raw']['_time_note']


def test_modern_quantity_inequality_keeps_substance_and_qualifier():
    a=C.build([doc([modern(**{'Substance/QTY/Measure/Rate/Type':
        'Raw Sewage >= 1200 Gallon(s) N/A Sewage'})])],FETCH,[],[])[0]
    assert a['material']=='Raw Sewage'
    assert a['volume_text']=='Raw Sewage >= 1200 Gallon(s) N/A Sewage'
    assert a['volume_gal'] is None


def saved_review_document(sid):
    # Trimmed saved agency rows and PDF text: no contacts or street addresses.
    fixture = json.loads((Path(__file__).parent / 'fixtures/ca_caloes_review.json').read_text())[sid]
    evidence = fixture['reports'][0]
    return {**{k:v for k,v in evidence.items() if k != 'row'},
            'rows': [e['row'] for e in fixture['reports'] if e['url'] == evidence['url']],
            'details': {sid: fixture['details']}}


@pytest.mark.parametrize('pdf_available', [True, False])
def test_flattened_pdf_migration_allows_corrected_workbook_facts(pdf_available):
    url = 'https://download.veoci.com/example/reports.pdf#page=1'
    details = {'pdf_source_url': url, 'pdf_text': 'A sewage release was reported.',
               'Description': 'A sewage release was reported.',
               '_pdf_field_sources': {'Description': url}}
    original = legacy()
    previous = C.build([doc([original, legacy(**{'Control#': '24-0124'})],
                            details={'24-0123': details})], FETCH, [], [])
    # Parent-format snapshots have flattened PDF fields, without pdf_reports.
    for record in previous:
        record['raw'].pop('pdf_reports', None)
    before = previous[0]
    corrected = legacy(**{'Incident Date': '01/05/2024', 'Water Way': 'Correct Creek',
                          'Time': '0910', 'Location': 'Correct Road at Park Road',
                          'CAUSE': 'Equipment failure'})
    refreshed = doc([corrected], details={'24-0123': details} if pdf_available else {})
    records = C.build([refreshed], '2026-11-29T17:00:00Z', previous, [])
    after = records[0]
    assert after['started_at'] == '2024-01-05T09:10:00-08:00'
    assert after['waterbody_text'] == 'Correct Creek'
    assert after['outfall_name'] == corrected['Location']
    assert after['raw']['CAUSE'] == corrected['CAUSE']
    assert after['event_id'] == before['event_id']
    assert after['reported_at'] == before['reported_at']
    assert after['ended_at'] is None
    assert records[1] == previous[1]  # A partial workbook never deletes a control.
    assert [e['row'] for e in after['raw']['reports']] == [original, corrected]
    for key, value in details.items():
        assert after['raw'][key] == value
    for evidence in after['raw']['pdf_reports']:
        assert not {'Incident Date', 'Time', 'Water Way', 'Location', 'CAUSE'} & evidence.keys()
    assert C.build([refreshed], '2026-11-29T17:00:00Z', records, []) == records


def test_flattened_pdf_migration_retains_fields_missing_from_later_citations():
    url = 'https://download.veoci.com/example/reports.pdf#page=1'
    details = {'pdf_source_url': url, 'Incident Date': '10/01/2026', 'Time': '0810',
               'Description': 'A sewage release was reported.',
               '_pdf_field_sources': {'Incident Date': url}}
    # Older collectors retained earlier PDF values but replaced the citation map
    # with the later form's map. The workbook has neither a clock nor description.
    previous = C.build([doc([modern()], details={'26-0123': details})], FETCH, [], [])
    previous[0]['raw'].pop('pdf_reports')
    after = C.build([doc([modern()])], FETCH, previous, [])[0]
    assert after['started_at'] == previous[0]['started_at']
    assert after['raw']['Description'] == details['Description']
    assert after['event_id'] == previous[0]['event_id']
    assert after['ended_at'] is None


@pytest.mark.parametrize('shortened', [False, True])
@pytest.mark.parametrize('published_format', [False, True])
def test_saved_260539_retains_pdf_and_original_after_degraded_read(shortened, published_format):
    document = saved_review_document('26-0539')
    previous = C.build([document], FETCH, [], [])
    before = previous[0]
    if published_format:
        before['raw'].pop('pdf_reports', None)
    assert before['waterbody_text'] == 'Storm Drain; Santa Cruz Harbor'
    assert before['reported_at'] == '2026-02-02T20:53:00-08:00'
    degraded = {**document, 'details': {}, 'fetched_at': '2026-11-29T17:00:00Z'}
    if shortened:
        degraded['rows'] = [row for row in document['rows'] if row['Original/Update'] == 'Update']
    after = C.build([degraded], '2026-11-29T17:00:00Z', previous, [])[0]
    for key in ('event_id', 'started_at', 'ended_at', 'reported_at', 'source_updated_at', 'waterbody_text'):
        assert after[key] == before[key], key
    for key in ('Description', 'pdf_text', 'pdf_source_url', '_pdf_field_sources'):
        assert after['raw'][key] == before['raw'][key], key
    assert [e['row'] for e in after['raw']['reports']] == [e['row'] for e in before['raw']['reports']]
    assert len(C.build([degraded], FETCH, [after], [])[0]['raw']['reports']) == 2


def test_same_workbook_update_only_keeps_original_report_clock():
    original = modern()
    update = modern(**{'Original/Update': 'Update', 'Created': '46297.5'})
    old = C.build([doc([original, update])], FETCH, [], [])
    new = C.build([doc([update])], FETCH, old, [])[0]
    assert new['reported_at'] == old[0]['reported_at']
    assert len(new['raw']['reports']) == 2


@pytest.mark.parametrize('target_raw', [
    {'municipality': 'Other City'},
    {'municipality': 'Other City', 'caloes_control_number': '24-9999'},
    {'municipality': 'Example City', 'caloes_control_number': '24-9999'},
    {},
])
def test_fallback_needs_geographic_agreement_and_no_conflicting_control(target_raw):
    target = ciwqs(raw=target_raw)
    record = C.build([doc([legacy()])], FETCH, [], [target])[0]
    assert record['duplicate_of'] is None
    assert record['event_id'] == C.SOURCE_ID + ':24-0123'


def test_saved_240022_legacy_gallons_and_qualified_quantity():
    document = saved_review_document('24-0022')
    record = C.build([document], FETCH, [], [])[0]
    assert record['volume_gal'] == 1430
    assert record['volume_text'] == '1430 Gal(s)'
    qualified = deepcopy(document)
    qualified['rows'][0]['1. Quantity'] = '< 1430'
    assert C.build([qualified], FETCH, [], [])[0]['volume_gal'] is None


def test_multiple_modern_substances_do_not_attribute_last_quantity_to_first():
    quantity = 'Oil = 1200 Gallon(s) N/A Petroleum; Sewage = 15 Gallon(s) N/A Sewage'
    record = C.build([doc([modern(**{'Substance/QTY/Measure/Rate/Type': quantity})])], FETCH, [], [])[0]
    assert record['volume_gal'] is None
    assert record['volume_text'] == quantity


def test_pdf_revisions_retain_evidence_and_prefer_latest_read():
    url = 'https://download.veoci.com/example/reports.pdf#page=1'
    first = {'pdf_source_url': url, 'Description': 'Sewage entered Example Creek.',
             'Incident Date': '10/01/2026', '_pdf_field_sources': {'Incident Date': url}}
    changed = {**first, 'Description': 'Sewage entered Example Bay.'}
    records = []
    for fields in (first, changed, first):
        records = C.build([doc([modern()], details={'26-0123': fields})], FETCH, records, [])
        assert records[0]['raw']['Description'] == fields['Description']
    assert len(records[0]['raw']['pdf_reports']) == 2
    partial = {'pdf_source_url': url, 'CAUSE': 'Blockage', '_pdf_field_sources': {'CAUSE': url}}
    record = C.build([doc([modern()], details={'26-0123': partial})], FETCH, records, [])[0]
    assert record['raw']['Description'] == first['Description']
    assert record['raw']['_pdf_field_sources'] == {'Incident Date': url, 'CAUSE': url}
    assert record['started_at'] == '2026-10-01'
    assert record['ended_at'] is None


def test_fallback_rejects_conflicting_county_even_when_city_matches():
    target = ciwqs(raw={'municipality': 'Example City', 'county': 'Other County'})
    assert C.build([doc([legacy()])], FETCH, [], [target])[0]['duplicate_of'] is None


def test_pdf_read_is_independent_of_control_missing_from_shortened_workbook():
    document = saved_review_document('26-0539')
    old = C.build([document], FETCH, [], [])
    addition = {'Description': 'Sewage entered Example Bay.',
                'pdf_source_url': 'https://download.veoci.com/example/later.pdf#page=2'}
    partial = {**document, 'rows': [], 'details': {'26-0539': addition}}
    record = C.build([partial], FETCH, old, [])[0]
    assert record['raw']['Description'] == addition['Description']
    assert record['raw']['reports'] == old[0]['raw']['reports']
    assert len(record['raw']['pdf_reports']) == 2
    assert record['reported_at'] == old[0]['reported_at']
    assert record['event_id'] == old[0]['event_id']
