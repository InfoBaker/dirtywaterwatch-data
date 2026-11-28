"""Astra regressions using saved Nov. 28, 2026 annual records.

NEORSD Appendix C, page 36 (CSO-035, March 15); Lakewood Table 2, page 3.
Source URLs and original fetch times are preserved in the trimmed fixture.
"""
import copy
import json
from datetime import datetime, timezone
from pathlib import Path
import pytest
import yaml
from build import status as S
from ingest import oh_cso_history as H
from test_oh_cso_links import row

FIX = Path(__file__).parent / 'fixtures' / 'oh_annual_saved_rows.json'
NOW = '2026-11-28T18:00:00Z'


def saved(kind):
    return json.loads(FIX.read_text())[kind]


def text_for(kind, rows):
    header = ('CSO Discharge Details\n' if kind == 'ne' else
              'Wet Weather Events Producing CSOs\nEvent 1 1 2: 0.12 in. Total Rain\n')
    return header + '\n'.join(r['raw']['source_text'] for r in rows)


def refresh(monkeypatch, kind, path, doc, rows, *, force=True):
    class Response:
        content = b'PDF stand-in; saved extraction supplied below'
        def raise_for_status(self): pass
    class Session:
        def get(self, *args, **kwargs): return Response()
    monkeypatch.setattr(H, 'pdf_text', lambda content: text_for(kind, rows))
    monkeypatch.setattr(H, 'save_raw', lambda *args: None)
    return H.refresh('neorsd' if kind == 'ne' else 'lakewood', doc['url'], path,
                     NOW, Session(), force=force, page=f'<a href="{doc["url"]}">Annual</a>')


@pytest.mark.parametrize('kind', ['ne', 'lw'])
def test_parseable_partial_refresh_retains_saved_ids_twice(tmp_path, monkeypatch, kind):
    doc = saved(kind)
    path = tmp_path / 'state.json'
    H.write_json(path, {'annual_reports': {doc['url']: doc}})
    # Drop the first row: the remaining NEORSD row must not steal its ID.
    expected = {r['event_id']: r['volume_text'] for r in doc['records']}
    for force in (True, False):
        rows, meta = refresh(monkeypatch, kind, path, doc, doc['records'][1:], force=force)
        assert {r['event_id']: r['volume_text'] for r in rows} == expected
        assert doc['url'] in meta['errors']
        assert doc['url'] in meta['fetched']
    assert H.read_json(path)['annual_reports'][doc['url']]['previous']['records'] == doc['records']


def test_neorsd_reorder_then_insert_preserves_published_identity(tmp_path, monkeypatch):
    doc = saved('ne')
    path = tmp_path / 'state.json'
    H.write_json(path, {'annual_reports': {doc['url']: doc}})
    original = {r['volume_text']: r['event_id'] for r in doc['records']}
    reordered = list(reversed(doc['records']))
    rows, meta = refresh(monkeypatch, 'ne', path, doc, reordered)
    assert {r['volume_text']: r['event_id'] for r in rows} == original
    assert not meta['errors']
    # Synthetic insertion beside real rows, not an assertion about the source.
    inserted = copy.deepcopy(reordered[0])
    inserted['raw']['source_text'] = inserted['raw']['source_text'].replace('< 0.1', '0.2')
    rows, meta = refresh(monkeypatch, 'ne', path, doc, [inserted, *reordered])
    assert {r['volume_text']: r['event_id'] for r in rows if r['volume_text'] in original} == original
    assert next(r for r in rows if r['volume_text'] == '0.2 MG')['event_id'].endswith(':3')
    assert not meta['errors']
    rows2, _ = refresh(monkeypatch, 'ne', path, doc, [*reordered, inserted])
    assert {r['volume_text']: r['event_id'] for r in rows2} == {r['volume_text']: r['event_id'] for r in rows}


def test_revision_history_survives_successful_rereads(tmp_path, monkeypatch):
    doc = saved('lw')
    path = tmp_path / 'state.json'
    H.write_json(path, {'annual_reports': {doc['url']: doc}})
    revised = copy.deepcopy(doc['records'])
    revised[0]['raw']['source_text'] = revised[0]['raw']['source_text'].replace('0.01', '0.02')
    refresh(monkeypatch, 'lw', path, doc, revised)
    refresh(monkeypatch, 'lw', path, doc, doc['records'])
    latest = H.read_json(path)['annual_reports'][doc['url']]
    assert latest['previous']['previous']['records'] == doc['records']
    assert latest['previous']['records'][0]['volume_text'] == '0.02 MG'


def test_unrelated_municipal_year_preserves_external_duplicate():
    state = row('state', 'oh-other-notice')
    echo = row('epa', 'echo-sewer-overflow')
    city = row('city', H.NE_ID, start='2024-01-01')
    assert S.find_duplicates([state, echo]) == {'epa': 'state'}
    assert S.find_duplicates([state, echo, city]) == {'epa': 'state'}


def test_lakewood_one_hour_health_threshold():
    registry = yaml.safe_load((Path(__file__).parents[2] / 'data/sources/oh-lakewood-cso-map.yaml').read_text())
    health = S.source_health(H.LW_ID, {'ok': True, 'last_ok_at': '2026-11-28T16:00:00Z'},
                             registry, datetime(2026, 11, 28, 18, tzinfo=timezone.utc))
    assert health['expected_cadence_hours'] == 1
    assert health['stale'] is True


def test_legacy_previous_records_recovered_and_retained(tmp_path, monkeypatch):
    doc = saved('lw')
    original = copy.deepcopy(doc)
    doc['records'] = doc['records'][1:]
    doc['previous'] = original
    path = tmp_path / 'state.json'
    H.write_json(path, {'annual_reports': {doc['url']: doc}})
    assert {r['event_id'] for r in H.held(path)} == {r['event_id'] for r in original['records']}
    rows, meta = refresh(monkeypatch, 'lw', path, doc, doc['records'])
    assert {r['event_id'] for r in rows} == {r['event_id'] for r in original['records']}
    assert doc['url'] in meta['errors']


def test_external_links_cannot_bridge_missing_outfall_to_municipal_record():
    city = row('city', H.NE_ID)
    state = row('state', 'oh-other-notice', outfall=None)
    echo = row('epa', 'echo-sewer-overflow')
    assert S.find_duplicates([city, state, echo]) == {'epa': 'city'}
    city['started_at'] = '2024-01-01'
    assert S.find_duplicates([city, state, echo]) == {}
