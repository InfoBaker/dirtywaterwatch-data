"""Lima's scanned notices are a visible barrier, not a run failure; unchanged notices are not read again each hour.

Production run 46224585867 (2026-11-29): 17 notices are scanned images with no text layer; the reader exited 1 on
every run, took 307 s, and printed the PDF library's "Rotated text discovered" warning 82 times.
"""
import io
import json
from datetime import datetime, timedelta

import pytest

from common import event
from ingest import oh_lima_cso as L
from build.status import event_intervals
from test_oh_lima_middletown import REG, NOW, Resp, filled_form

SCANNED = 'scanned image, no text layer'
U1, U2 = 'https://www.limaohio.gov/DocumentCenter/View/1', 'https://www.limaohio.gov/DocumentCenter/View/2'
PAIR = ('<a href="/DocumentCenter/View/1">12 Sept 2026-4 Hour Overflow</a>'
        '<a href="/DocumentCenter/View/2">12 Sept 2026-7 Day Supplemental</a>')


def later(**kw):
    return (datetime.fromisoformat(NOW.replace('Z', '+00:00')) + timedelta(**kw)).isoformat().replace('+00:00', 'Z')


def scanned_pdf():
    """A synthetic one-page scan: an image and no text layer or form fields."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    img = DecodedStreamObject()
    img.set_data(b'\x80')
    img.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Image'),
                NameObject('/Width'): NumberObject(1), NameObject('/Height'): NumberObject(1),
                NameObject('/ColorSpace'): NameObject('/DeviceGray'), NameObject('/BitsPerComponent'): NumberObject(8)})
    page[NameObject('/Resources')] = DictionaryObject(
        {NameObject('/XObject'): DictionaryObject({NameObject('/Im1'): writer._add_object(img)})})
    content = DecodedStreamObject()
    content.set_data(b'q 612 0 0 792 0 0 cm /Im1 Do Q')
    page[NameObject('/Contents')] = writer._add_object(content)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def site(index, bodies, calls=None):
    calls = [] if calls is None else calls

    def get(url):
        calls.append(url)
        r = Resp(index)
        if url != L.URL:
            r.content = bodies[url] if not callable(bodies[url]) else bodies[url]()
        return r
    return get, calls


@pytest.fixture
def paths(tmp_path, monkeypatch):
    monkeypatch.setattr(L, 'save_raw', lambda *a, **k: None)
    monkeypatch.setattr(L, 'load_outfall_registry', lambda: REG)
    return tmp_path / 'events.json', tmp_path / 'state.json'


def test_scanned_notice_with_a_readable_pair_is_a_listed_barrier_and_the_run_is_ok(paths):
    path, state = paths
    get, _ = site(PAIR, {U1: scanned_pdf(), U2: filled_form('supplemental')})
    assert L.run(path, state, NOW, get=get) == 0
    doc = json.loads(path.read_text())
    assert doc['ok'] is True and not doc['meta']['errors']
    assert [r['event_type'] for r in doc['records']] == ['cso']       # no placeholder, no second record for the day
    row = doc['records'][0]
    assert row['outfall_id'] == '002' and row['volume_gal'] == 587900
    assert row['raw']['unread_notices'] == [{'url': U1, 'kind': 'initial', 'notice_day': '2026-09-12',
                                             'label': '12 Sept 2026-4 Hour Overflow', 'not_read': SCANNED,
                                             'checked_at': NOW}]
    assert doc['meta']['scanned_notices'] == [{'url': U1, 'notice_day': '2026-09-12', 'kind': 'initial',
                                               'label': '12 Sept 2026-4 Hour Overflow'}]
    barrier = doc['meta']['barriers'][0]
    assert barrier['barrier'] == SCANNED and barrier['documents'] == 1 and barrier['note']


def test_scanned_notice_alone_keeps_the_listing_day_with_the_72_hour_caution(paths):
    path, state = paths
    get, _ = site(PAIR.split('</a>')[0] + '</a>', {U1: scanned_pdf()})
    assert L.run(path, state, NOW, get=get) == 0
    rows = json.loads(path.read_text())['records']
    assert len(rows) == 1
    r = rows[0]
    assert r['source_record_id'] == '2026-09-12:listing' and r['event_type'] == 'cso' and r['status'] == 'unknown'
    assert r['started_at'] == '2026-09-12' and r['time_precision'] == 'day' and r['ended_at'] is None
    assert r['outfall_id'] is None and r['water_slugs'] == [] and r['source_url'] == U1
    assert r['raw']['not_read'] == SCANNED and r['raw']['listing_labels'] == ['12 Sept 2026-4 Hour Overflow']
    yellow = [i for i in event_intervals(r, 'OH', datetime.fromisoformat(NOW.replace('Z', '+00:00')))
              if i['color'] == 'yellow']
    assert yellow[0]['rule'] == 'day_start_caution'
    assert yellow[0]['start'] == datetime.fromisoformat('2026-09-12T00:00:00-04:00')
    assert yellow[0]['end'] - yellow[0]['start'] == timedelta(hours=72)
    # the readable supplement of the same notice later replaces the day record with its outfall rows
    get, _ = site(PAIR, {U1: scanned_pdf(), U2: filled_form('supplemental')})
    assert L.run(path, state, later(hours=1), get=get) == 0
    rows = json.loads(path.read_text())['records']
    assert [r['source_record_id'] for r in rows] == ['2026-09-12:002']
    assert rows[0]['raw']['unread_notices'][0]['url'] == U1


def test_saved_scanned_failures_and_placeholders_from_production_are_retired(paths):
    path, state = paths
    sup = L.form(filled_form('supplemental'), {'kind': 'supplemental', 'notice_day': '2026-09-12'}, U2, NOW)
    info = {'kind': 'initial', 'notice_day': '2026-09-12', 'label': '12 Sept 2026-4 Hour Overflow'}
    error = 'ValueError: Scanned Lima notice has no readable text or form fields'
    state.write_text(json.dumps({'notices': {'2': sup}, 'attempts': {
        '1': {'attempted_at': NOW, 'next_retry_at': '2026-12-06T04:47:26+00:00', 'error': error, 'url': U1, 'notice': info},
        '2': {'attempted_at': NOW, 'next_retry_at': '2026-12-06T04:47:26+00:00'}}}))
    placeholder = event(source_id=L.SOURCE_ID, source_record_id='document:1', event_type='unknown', status='unknown',
                        npdes_permit=L.PERMIT, discharger_name='City of Lima', authority='City of Lima', source_url=U1,
                        fetched_at=NOW, parse_error=error, raw={'state': 'OH', 'notice_label': info})
    path.write_text(json.dumps({'records': L.records([sup], REG) + [placeholder], 'ok': False}))
    get, calls = site(PAIR, {})
    assert L.run(path, state, later(hours=1), get=get) == 0 and calls == [L.URL]
    doc = json.loads(path.read_text())
    assert doc['ok'] is True and not doc['meta']['errors']
    assert [r['source_record_id'] for r in doc['records']] == ['2026-09-12:002']
    assert doc['meta']['scanned_notices'][0]['url'] == U1


def test_unreadable_notice_that_is_not_a_scan_still_fails_the_run(paths):
    path, state = paths
    get, _ = site(PAIR, {U1: b'%PDF-1.4 broken', U2: filled_form('supplemental')})
    assert L.run(path, state, NOW, get=get) == 1
    doc = json.loads(path.read_text())
    assert len(doc['meta']['errors']) == 1 and not doc['meta']['scanned_notices']
    assert [r['source_record_id'] for r in doc['records']] == ['2026-09-12:002', 'document:1']


def test_unchanged_notice_is_not_parsed_again_and_a_changed_one_is(paths, monkeypatch):
    path, state = paths
    parsed = []
    original = L.form

    def counting(content, info, url, now):
        parsed.append(url)
        return original(content, info, url, now)

    monkeypatch.setattr(L, 'form', counting)
    bodies = {U1: scanned_pdf(), U2: filled_form('supplemental')}
    get, calls = site(PAIR, bodies)
    assert L.run(path, state, NOW, get=get) == 0 and len(parsed) == 2
    first = json.loads(path.read_text())['records']
    assert L.run(path, state, later(hours=1), get=get) == 0 and calls[3:] == [L.URL]
    assert L.run(path, state, later(days=7, hours=1), get=get) == 0
    assert set(calls[4:]) == {L.URL, U1, U2} and len(parsed) == 2          # fetched on the weekly check, not parsed
    assert json.loads(path.read_text())['records'] == first
    bodies[U2] = filled_form('supplemental') + b'\n%revised\n'
    assert L.run(path, state, later(days=14, hours=2), get=get) == 0
    assert parsed[2:] == [U2]


def test_weekly_rechecks_are_spread_over_hourly_runs(paths, monkeypatch):
    path, state = paths
    links = ''.join(f'<a href="/DocumentCenter/View/{10 + i}">{1 + i} Oct 2026-7 Day Supplemental</a>'
                    for i in range(10))
    bodies = {f'https://www.limaohio.gov/DocumentCenter/View/{10 + i}': filled_form('supplemental') for i in range(10)}
    get, calls = site(links, bodies)
    assert L.run(path, state, NOW, get=get) == 0 and len(calls) == 11          # new notices are all read
    n = len(calls)
    L.run(path, state, later(days=7, hours=1), get=get)
    assert len(calls) - n == 1 + L.REVISITS_PER_RUN
    n = len(calls)
    L.run(path, state, later(days=7, hours=2), get=get)
    assert len(calls) - n == 1 + min(L.REVISITS_PER_RUN, 10 - L.REVISITS_PER_RUN)


def test_cold_run_budget_leaves_new_notices_for_the_next_run(paths):
    path, state = paths

    class Clock:
        t = 0.0

        def __call__(self):
            return self.t

    clock = Clock()
    links = ''.join(f'<a href="/DocumentCenter/View/{20 + i}">{1 + i} Oct 2026-7 Day Supplemental</a>'
                    for i in range(5))
    bodies = {f'https://www.limaohio.gov/DocumentCenter/View/{20 + i}': filled_form('supplemental') for i in range(5)}
    inner, calls = site(links, bodies)

    def get(url):
        clock.t += 100
        return inner(url)

    assert L.run(path, state, NOW, get=get, clock=clock, budget=250) == 1
    doc = json.loads(path.read_text())
    assert doc['ok'] is False and doc['partial_at'] and doc['meta']['still_to_read'] == 3
    assert len(doc['records']) == 2 and 'still to read' in doc['error']
    clock.t = 0
    assert L.run(path, state, later(hours=1), get=get, clock=clock, budget=1000) == 0
    assert len(json.loads(path.read_text())['records']) == 5


def test_rotated_text_warnings_are_not_printed(caplog):
    import logging
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Courier')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
    stream = DecodedStreamObject()
    stream.set_data(b'BT /F1 9 Tf 20 700 Td (City of Lima 4-Hour Public) Tj ET '
                    b'BT /F1 9 Tf 0 1 -1 0 300 300 Tm (Rotated words) Tj ET')
    page[NameObject('/Contents')] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    with caplog.at_level(logging.WARNING), pytest.raises(ValueError):
        L.form(out.getvalue(), {'kind': 'initial', 'notice_day': '2026-09-12'}, U1, NOW)
    assert not [r for r in caplog.records if 'Rotated text' in r.getMessage()]
    # other library warnings still reach the log
    logging.getLogger('pypdf._text_extraction._layout_mode._fixed_width_page').warning('Font %s is not in the page resources.', '/F9')
    assert [r for r in caplog.records if 'Font /F9' in r.getMessage()]


def test_a_notice_that_could_not_be_fetched_is_tried_again_the_next_day(paths):
    import requests
    path, state = paths
    calls = []

    def get(url):
        calls.append(url)
        if url == U2 and len(calls) < 4:
            raise requests.ConnectTimeout('connection timed out')
        r = Resp(PAIR)
        if url != L.URL:
            r.content = scanned_pdf() if url == U1 else filled_form('supplemental')
        return r

    assert L.run(path, state, NOW, get=get) == 1
    assert L.run(path, state, later(hours=1), get=get) == 1 and calls[3:] == [L.URL]
    assert L.run(path, state, later(hours=25), get=get) == 0 and U2 in calls[4:]
