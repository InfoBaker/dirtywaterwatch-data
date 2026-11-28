"""Ohio reasons survive refresh, export and the existing colour rules."""
import copy
import json
from datetime import datetime

import pytest
import requests
import common
from build import beach_reason as BR, status as S
from export.detail import detail_of
from ingest import oh_odh_beachguard as BG, fed_beacon_beach_actions as BEACON

NOW = '2026-07-20T15:00:00Z'
LATER = '2026-07-20T16:00:00Z'
RULES = S.load_rules()


def row(**kw):
    a = dict(id='example-advisory', beachId='example-beach', beachName='Example Beach',
             waterBodyName='Lake Erie', startDate='07/20/2026 10:00 AM', reopenDate='Ongoing',
             typeId='CONTAM_ADV', typeText='Bacteria Contamination Advisory',
             reasonTypeText='E. coli exceedance', pollutionSourceTypeText=None, comment=None,
             isCurrentAdvisory=True)
    return {**a, **kw}


def record(a):
    return BG.run({}, BG.rows_of([a]), NOW)[0][0]


@pytest.mark.parametrize('reason', ['E. coli exceedance', 'Algal Bloom/Toxin', 'Sewage', 'Rain', 'Other'])
def test_reason_export_and_saved_refresh(reason):
    a = row(reasonTypeText=reason); state = {}
    first = BG.run(state, BG.rows_of([a]), NOW)[0][0]
    saved = json.loads(json.dumps(state))
    second = BG.run(saved, BG.rows_of([a]), LATER)[0][0]
    assert second['event_id'] == first['event_id'] == BG.SOURCE_ID + ':example-advisory'
    assert second['raw']['cause'] == reason
    assert detail_of(second)['cause'] == reason
    assert second['waterbody_text'] == 'Lake Erie'
    assert second['volume_gal'] is None and second['volume_text'] is None
    assert second['started_at'] == '2026-07-20T10:00:00-04:00'
    assert second['time_precision'] == 'minute' and second['raw']['time_zone'] == 'America/New_York'
    assert second['source_updated_at'] is None and second['reported_at'] is None
    assert second['published_at'] is None and second['ended_at'] is None


def test_reason_colour_missing_reason_and_bloom_category():
    a = row(typeId='OTHER', typeText='Advisory', reasonTypeText=None)
    missing = record(a)
    assert not BR.judge(missing, RULES)['stated']
    assert S.event_intervals(missing, 'OH', datetime.fromisoformat(NOW), rules=RULES) == []
    assert missing['event_id'] and not detail_of(missing).get('cause')
    for reason in ('E. coli exceedance', 'Sewage', 'Rain', 'Cyanotoxin'):
        a['reasonTypeText'] = reason; r = record(a)
        assert BR.judge(r, RULES)['stated']
        assert S.event_intervals(r, 'OH', datetime.fromisoformat(NOW), rules=RULES)
    a.update(typeId='HAB_WARNING_ADV', reasonTypeText='Algal Bloom/Toxin')
    hab = record(a)
    assert hab['event_type'] == 'hab_advisory' and S.category_of(hab['event_type']) == 'bloom'


def test_source_pollution_and_comment_preserved():
    a = row(reasonTypeText='Sewage', pollutionSourceTypeText='Combined sewer overflow',
            comment='252 cfu/100mL; avoid swimming.')
    r = record(a)
    assert r['raw']['cause'] == 'Sewage; source: Combined sewer overflow; 252 cfu/100mL; avoid swimming.'
    assert r['advice_text'] == a['comment'] and r['raw']['advisory']['comment'] == a['comment']


def test_disappearance_is_not_an_agency_end_and_saved_poll_end_is_repaired():
    state = {}; first = BG.run(state, BG.rows_of([row()]), NOW)[0][0]
    BG.run(state, [], LATER)
    last = BG.run(state, [], '2026-07-20T17:00:00Z')[0][0]
    assert last['event_id'] == first['event_id']
    assert last['ended_at'] is None and last['status'] == 'unknown'
    assert last['raw']['lift_observed_between'] == [NOW, LATER]
    assert 'ended_at_precision' not in last['raw']
    assert BG.to_record('example-advisory', json.loads(json.dumps(state))['records']['example-advisory']) == last


@pytest.mark.parametrize('start,end,precision', [
    ('01/10/2026 9:10 AM', '01/11/2026 1:25 PM', 'minute'),
    ('09/04/2015', '09/07/2015', 'day'),
])
def test_history_times_source_precision_and_stable_identity(start, end, precision):
    a = row(startDate=start, reopenDate=end, isCurrentAdvisory=False); state = {}
    first = BG.run(state, [], NOW, history=BG.rows_of([a]))[0][0]
    second = BG.run(state, [], LATER)[0][0]
    assert first['event_id'] == second['event_id']
    assert first['started_at'] == BG.when(start)[0] and first['ended_at'] == BG.when(end)[0]
    assert first['time_precision'] == first['raw']['ended_at_precision'] == precision
    assert first['started_at'].endswith('-05:00' if start.startswith('01') else '-04:00')
    assert second['raw']['cause'] == 'E. coli exceedance'


def test_failed_source_preserves_archive_and_previous_records(tmp_path, monkeypatch):
    state = {}; recs, meta = BG.run(state, BG.rows_of([row()]), NOW)
    state_path = tmp_path / 'state.json'; common.write_json(state_path, state)
    events_path = tmp_path / 'events.json'
    common.write_events(BG.SOURCE_ID, recs, meta=meta, path=events_path)
    previous = json.loads(events_path.read_text()); state_bytes = state_path.read_bytes()
    monkeypatch.setattr(BG, 'STATE_PATH', state_path)
    monkeypatch.setattr(BG, 'write_events', lambda sid, rs, **kw: common.write_events(sid, rs, path=events_path, **kw))
    def unavailable(sess):
        raise requests.ConnectionError('unavailable')
    monkeypatch.setattr(BG, 'fetch', unavailable)
    assert BG.main([]) == 1
    retained = json.loads(events_path.read_text())
    assert retained['records'] == previous['records'] and not retained['ok']
    assert retained['last_ok_at'] == previous['last_ok_at'] and state_path.read_bytes() == state_bytes


def test_existing_beacon_copy_link_survives_reason_refresh():
    a = row(isCurrentAdvisory=False, reopenDate='07/21/2026 11:00 AM'); state = {}
    original = BG.run(state, [], NOW, history=BG.rows_of([a]))[0][0]
    federal = copy.deepcopy(original)
    federal.update(event_id='fed-beacon-beach-actions:example', source_id='fed-beacon-beach-actions',
                   source_record_id='example', raw={'jurisdiction': 'OH', 'beach_name': 'Example Beach'})
    refreshed = BG.run(state, [], LATER)[0][0]
    for ohio in (original, refreshed):
        BEACON.link_copies([federal], [ohio], {})
        assert federal['duplicate_of'] == original['event_id']
        assert federal['raw']['copy_of']['event_id'] == ohio['event_id']


def test_export_repairs_legacy_records_before_an_ingest_refresh():
    old = record(row())
    old['raw'].pop('cause', None)
    assert detail_of(old)['cause'] == 'E. coli exceedance'
