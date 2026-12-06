"""Replay saved Sandusky records with the corrections found in the Astra review."""
import copy
import json
import re
from datetime import datetime
from pathlib import Path

import pytest

from common import read_json, write_json
from build import status
from ingest import oh_sandusky_cso as S


SAVED = json.loads((Path(__file__).parent / 'fixtures/oh_sandusky/saved_records.json').read_text())
INITIAL = next(r for r in SAVED if r['raw']['notice_kind'] == 'initial')
ANNUAL = [r for r in SAVED if r['raw']['notice_kind'] == 'annual']
NOW = '2026-11-28T20:00:00Z'
LATER = '2026-11-29T20:00:00Z'


@pytest.fixture(autouse=True)
def no_raw_archive(monkeypatch):
    monkeypatch.setattr(S, 'save_raw', lambda *args: None)


class Text:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


def replay(documents, state, out, now=NOW):
    page = ''.join(f'<a href="{url}">CSO</a>' for url in documents)
    return S.run(lambda url: Text(page if url == S.PAGE else documents[url]),
                 now, state, out, text_of=lambda response: response.text)


def annual_text():
    return 'WET WEATHER CSO SUMMARY DATA BY DATE\n' + '\n'.join(r['raw']['source_row'] for r in ANNUAL) + '\nTOTAL'


@pytest.mark.parametrize('lose_state', [False, True])
@pytest.mark.parametrize('initial_read', [False, True])
def test_same_document_corrected_start_keeps_published_identity(tmp_path, lose_state, initial_read):
    state, out = tmp_path / 'state.json', tmp_path / 'out.json'
    # Migration from the actual saved records, which predate document identity tracking.
    write_json(out, {'records': copy.deepcopy(SAVED)})
    url, text = INITIAL['source_url'], INITIAL['raw']['source_text']
    if initial_read:
        assert replay({url: text}, state, out) == 0
    if lose_state and state.exists():
        state.unlink()
    correction = re.sub(r'(:\s*)continuing\b', r'\1ended', text.replace('02:30 PM', '02:35 PM'))
    correction = correction.replace('ended:', 'ended: 11/27/26 03:00 AM')
    assert replay({url: correction}, state, out, LATER) == 0
    records = read_json(out)['records']
    assert {r['event_id'] for r in records} == {r['event_id'] for r in SAVED}
    row = next(r for r in records if r['event_id'] == INITIAL['event_id'])
    assert row['source_record_id'] == INITIAL['source_record_id']
    assert row['started_at'] == '2026-11-26T14:35:00'
    assert row['ended_at'] == '2026-11-27T03:00:00'
    assert row['status'] == 'ended'
    assert sum(r['event_type'] == 'cso' and r['started_at'].startswith('2026-') for r in records) == 1
    prior_start = row['raw']['published_start_revisions'][0]
    assert prior_start['started_at'] == INITIAL['started_at'] and prior_start['source_url'] == url
    assert row['reported_at'] is None and row['published_at'] is None
    intervals = status.event_intervals(row, 'OH', datetime.fromisoformat(LATER.replace('Z', '+00:00')))
    assert all(i['rule'] != 'ongoing' for i in intervals)
    assert read_json(state)['documents'][url]['event_ids'] == [INITIAL['event_id']]
    # A separately linked supplemental with the corrected start joins the existing ID.
    supplemental = url.replace('CSO%20Event', 'CSO%20Supplemental')
    assert replay({supplemental: correction.replace('Initial', 'Supplemental')}, state, out, LATER) == 0
    assert {r['event_id'] for r in read_json(out)['records']} == {r['event_id'] for r in SAVED}
    # Return to the original document after a supplemental and cache loss.
    state.unlink()
    assert replay({url: correction.replace('02:35 PM', '02:40 PM')}, state, out, LATER) == 0
    records = read_json(out)['records']
    assert {r['event_id'] for r in records} == {r['event_id'] for r in SAVED}
    assert next(r for r in records if r['event_id'] == INITIAL['event_id'])['started_at'] == '2026-11-26T14:40:00'


@pytest.mark.parametrize('supplemental_first', [False, True])
def test_initial_cannot_reopen_explicit_ended_notice(tmp_path, supplemental_first):
    state, out = tmp_path / 'state.json', tmp_path / 'out.json'
    initial_url, initial_text = INITIAL['source_url'], INITIAL['raw']['source_text']
    supplemental_url = initial_url.replace('CSO%20Event', 'CSO%20Supplemental')
    ended = re.sub(r'(:\s*)continuing\b', r'\1ended', initial_text.replace('Initial', 'Supplemental'))
    documents = [(initial_url, initial_text), (supplemental_url, ended)]
    if supplemental_first:
        documents.reverse()
    assert replay(dict(documents), state, out) == 0
    row = read_json(out)['records'][0]
    assert row['status'] == 'ended' and row['ended_at'] is None
    # Supplemental disappears, state cache is lost, and the older initial is reread twice.
    state.unlink()
    for now in [LATER, '2026-11-30T20:00:00Z']:
        assert replay({initial_url: initial_text}, state, out, now) == 0
        records = read_json(out)['records']
        assert len(records) == 1
        row = records[0]
        assert row['event_id'] == INITIAL['event_id']
        assert row['status'] == 'ended' and row['ended_at'] is None
        provenance = row['raw']['retained_published_status']
        assert provenance['source_url'] == supplemental_url
        assert provenance['fetched_at'] == NOW and provenance['status'] == 'ended'
        assert provenance['source_text'] == ended
        assert row['reported_at'] is None and row['published_at'] is None
        intervals = status.event_intervals(row, 'OH', datetime.fromisoformat(now.replace('Z', '+00:00')))
        assert intervals[0]['rule'] == 'no_end' and intervals[0]['color'] == 'yellow'


@pytest.mark.parametrize('old_history', [False, True])
@pytest.mark.parametrize('bad_field', ['clock', 'date', 'volume', 'duration'])
def test_bad_annual_conversion_keeps_other_saved_rows_and_history(tmp_path, monkeypatch, old_history, bad_field):
    state, out = tmp_path / 'state.json', tmp_path / 'out.json'
    if old_history:
        write_json(out, {'records': copy.deepcopy(SAVED)})
    text = annual_text()
    target = next(r['raw']['source_row'] for r in ANNUAL if r['started_at'] == '2025-06-18T08:00:00')
    bad = {'clock': target.replace('0800', '2500'),
           'date': target.replace('6/18/2025', '6/32/2025'),
           'volume': target.replace('0.737', '0..737'),
           'duration': target.replace('1.5', '1..5')}[bad_field]
    text = text.replace(target, bad)
    archived = []
    monkeypatch.setattr(S, 'save_raw', lambda sid, body, ext: archived.append(json.loads(body)))
    assert replay({ANNUAL[0]['source_url']: text}, state, out) == 1
    result = read_json(out)
    assert result['partial_at'] and not result['ok']
    rows = result['records']
    assert len(rows) == (24 if old_history else 22)
    unknown = [r for r in rows if r['event_type'] == 'unknown']
    assert len(unknown) == 1 and unknown[0]['parse_error']
    assert unknown[0]['raw']['source']['source_row'] == bad
    assert unknown[0]['started_at'] is None and unknown[0]['ended_at'] is None
    if old_history:
        assert {r['event_id'] for r in SAVED} <= {r['event_id'] for r in rows}
        prior = next(r for r in ANNUAL if r['started_at'] == '2025-06-18T08:00:00')
        assert next(r for r in rows if r['event_id'] == prior['event_id']) == prior
    else:
        assert sum(r['event_type'] == 'cso' for r in rows) == 21
    assert archived[0]['source_text'] == text
    # Partial reads are retried immediately, not cached as a successful weekly read.
    assert ANNUAL[0]['source_url'] not in read_json(state)['documents']


def test_archive_precedes_parsing_even_when_document_is_unreadable(tmp_path, monkeypatch):
    archived = []
    monkeypatch.setattr(S, 'save_raw', lambda sid, body, ext: archived.append(json.loads(body)))

    def fail(text, url, now):
        assert archived and archived[0]['source_text'] == text
        raise ValueError('annual dated event table not found')

    monkeypatch.setattr(S, 'parse_annual', fail)
    assert replay({ANNUAL[0]['source_url']: 'Unreadable annual table'},
                  tmp_path / 'state.json', tmp_path / 'out.json') == 1


@pytest.mark.parametrize('cache_query', ['t=202611291506280', 'v=2&ts=3', 'ts=4&t=5&v=6'])
@pytest.mark.parametrize('lose_state', [False, True])
def test_revised_cache_query_keeps_saved_identity(tmp_path, cache_query, lose_state):
    state, out = tmp_path / 'state.json', tmp_path / 'out.json'
    write_json(out, {'records': copy.deepcopy(SAVED)})
    url, text = INITIAL['source_url'], INITIAL['raw']['source_text']
    assert replay({url: text}, state, out) == 0
    if lose_state:
        state.unlink()
    revised_url = url.split('?')[0] + '?' + cache_query
    corrected = re.sub(r'(:\s*)continuing\b', r'\1ended', text.replace('02:30 PM', '02:35 PM'))
    corrected = corrected.replace('ended:', 'ended: 11/27/26 03:00 AM')
    assert replay({revised_url: corrected}, state, out, LATER) == 0
    rows = read_json(out)['records']
    assert {r['event_id'] for r in rows} == {r['event_id'] for r in SAVED}
    row = next(r for r in rows if r['event_id'] == INITIAL['event_id'])
    assert row['source_record_id'] == INITIAL['source_record_id']
    assert row['started_at'] == '2026-11-26T14:35:00'
    assert row['ended_at'] == '2026-11-27T03:00:00'
    assert all(i['rule'] != 'ongoing' for i in status.event_intervals(
        row, 'OH', datetime.fromisoformat(LATER.replace('Z', '+00:00'))))


@pytest.mark.parametrize('supplemental_first', [False, True])
@pytest.mark.parametrize('lose_state', [False, True])
def test_old_bound_initial_cannot_restore_superseded_values(tmp_path, supplemental_first, lose_state):
    state, out = tmp_path / 'state.json', tmp_path / 'out.json'
    write_json(out, {'records': copy.deepcopy(SAVED)})
    url, text = INITIAL['source_url'], INITIAL['raw']['source_text']
    supplemental = url.replace('CSO%20Event', 'CSO%20Supplemental')
    later_text = text.replace('Initial', 'Supplemental')
    assert replay({url: text, supplemental: later_text}, state, out) == 0
    corrected = later_text.replace('02:30 PM', '02:35 PM')
    corrected = corrected.replace('Sandusky Bay and Pipe Creek', 'Sandusky Bay')
    assert replay({supplemental: corrected}, state, out, LATER) == 0
    expected = next(r for r in read_json(out)['records'] if r['event_id'] == INITIAL['event_id'])
    assert expected['started_at'] == '2026-11-26T14:35:00'
    if lose_state:
        state.unlink()
    older_text = text.replace('Public Access Areas', 'Public  Access Areas')
    docs = [(url, older_text), (supplemental, corrected)]
    if supplemental_first:
        docs.reverse()
    for documents in [dict(docs), {url: older_text}]:
        assert replay(documents, state, out, '2026-11-30T20:00:00Z') == 0
        rows = read_json(out)['records']
        assert {r['event_id'] for r in rows} == {r['event_id'] for r in SAVED}
        row = next(r for r in rows if r['event_id'] == INITIAL['event_id'])
        assert row['started_at'] == expected['started_at']
        assert row['waterbody_text'] == expected['waterbody_text']
        assert row['water_slugs'] == expected['water_slugs']
        assert status.event_intervals(row, 'OH', datetime.fromisoformat(LATER.replace('Z', '+00:00'))) == status.event_intervals(expected, 'OH', datetime.fromisoformat(LATER.replace('Z', '+00:00')))


def test_stale_reread_keeps_corrected_start_citation_for_next_revision(tmp_path):
    state, out = tmp_path / 'state.json', tmp_path / 'out.json'
    url, text = INITIAL['source_url'], INITIAL['raw']['source_text']
    supplemental = url.replace('CSO%20Event', 'CSO%20Supplemental')
    updated = text.replace('Initial', 'Supplemental')
    assert replay({url: text, supplemental: updated}, state, out) == 0
    updated = updated.replace('02:30 PM', '02:35 PM')
    assert replay({supplemental: updated}, state, out, LATER) == 0
    assert replay({url: text}, state, out, '2026-11-30T20:00:00Z') == 0
    assert replay({supplemental: updated.replace('02:35 PM', '02:40 PM')}, state, out, '2026-12-01T20:00:00Z') == 0
    row = read_json(out)['records'][0]
    revision = row['raw']['published_start_revisions'][-1]
    assert revision['started_at'] == '2026-11-26T14:35:00'
    assert revision['source_url'] == supplemental
    assert revision['fetched_at'] == LATER


def test_document_address_retains_functional_query_parameters():
    base = INITIAL['source_url'].split('?')[0]
    assert S.document_address(base+'?id=1&t=9&v=3&ts=2') == base+'?id=1'
    assert S.document_address(base+'?id=1') != S.document_address(base+'?id=2')


def test_missing_annual_row_retains_saved_measurement(tmp_path):
    state, out = tmp_path / 'state.json', tmp_path / 'out.json'
    write_json(out, {'records': copy.deepcopy(SAVED)})
    missing = ANNUAL[0]
    text = annual_text().replace(missing['raw']['source_row'], '')
    assert replay({missing['source_url']: text}, state, out) == 0
    rows = read_json(out)['records']
    assert next(r for r in rows if r['event_id'] == missing['event_id']) == missing


# December 6, 2026: the seven-day supplemental notice replaced the initial notice on the
# city's page with dashed dates, dotted clocks and the end on two lines; the reader
# failed with "notice start missing" and printed nothing.
SUPPLEMENTAL = (Path(__file__).parent / 'fixtures/oh_sandusky/supplemental-2026-11-26.txt').read_text()
SUPPLEMENTAL_URL = 'https://www.cityofsandusky.com/CSO%20Event%2011-26-2026%207%20Day%20Notice.pdf?t=202611301420260'


def test_supplemental_notice_dashed_dates_dotted_clocks_and_two_line_end():
    rec = S.parse_notice(SUPPLEMENTAL, SUPPLEMENTAL_URL, NOW)
    assert rec['started_at'] == '2026-11-26T14:30:00'
    assert rec['ended_at'] == '2026-11-27T03:50:00' and rec['status'] == 'ended'
    assert rec['volume_gal'] == 9_400_000 and rec['volume_text'] == 'volume of discharge: 9.4 MG'
    assert rec['raw']['notice_kind'] == 'supplemental' and 'end_note' not in rec['raw']
    assert rec['event_id'] == INITIAL['event_id']


def test_supplemental_notice_closes_the_saved_initial_event(tmp_path, capsys):
    state, out = tmp_path / 'state.json', tmp_path / 'out.json'
    write_json(out, {'records': copy.deepcopy(SAVED)})
    assert replay({SUPPLEMENTAL_URL: SUPPLEMENTAL}, state, out) == 0
    records = read_json(out)['records']
    assert len(records) == len(SAVED)
    [rec] = [r for r in records if r['event_id'] == INITIAL['event_id']]
    assert rec['ended_at'] == '2026-11-27T03:50:00' and rec['volume_gal'] == 9_400_000
    assert len(rec['raw']['notice_documents']) == 2
    assert f'{S.SOURCE_ID}: {len(SAVED)} records' in capsys.readouterr().out


def test_a_notice_the_reader_cannot_read_is_named_in_the_printed_failure(tmp_path, capsys):
    state, out = tmp_path / 'state.json', tmp_path / 'out.json'
    broken = SUPPLEMENTAL.replace('Date discharge commenced:', 'Date commenced:')
    assert replay({SUPPLEMENTAL_URL: broken}, state, out) == 1
    err = capsys.readouterr().err
    assert f'{S.SOURCE_ID}: FAILED CSO Event 11-26-2026 7 Day Notice.pdf: ValueError: notice start missing' in err
    assert 'notice start missing' in read_json(out)['error']
