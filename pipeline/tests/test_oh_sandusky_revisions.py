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
