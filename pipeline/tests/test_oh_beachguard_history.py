"""Saved Nov. 28 source rows: losing a listing must not erase confirmed history.

The source fields and fetch time come from live-advisories.json saved on Nov. 28,
2026. Later poll times and disappearances below are simulated, not source dates.
"""
import copy
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import common
from build import status as S
from ingest import oh_odh_beachguard as BG


SNAPSHOT = json.loads((Path(__file__).parent / 'fixtures' /
                       'oh_odh_beachguard_current_2026-11-28.json').read_text())
CONFIRMED = datetime.fromisoformat(SNAPSHOT['fetched_at'])
MISSING = CONFIRMED + timedelta(hours=1)
NEXT_POLL = MISSING + timedelta(hours=1)
TARGET = '3707863259281249333'
RULES = S.load_rules()


def intervals(record, now=NEXT_POLL):
    return S.event_intervals(record, 'OH', now, rules=RULES)


def replay(record):
    # Full hours already confirmed before the next poll, including the whole
    # recent 90-day replay of this advisory that began July 31.
    end = CONFIRMED.replace(minute=0, second=0, microsecond=0)
    return S.paint(intervals(record), end - timedelta(days=90), end, 90 * 24)


@pytest.mark.parametrize('transition', ['nonempty', 'two_empty', 'legacy_poll_end'])
def test_saved_advisory_keeps_confirmed_history(transition, tmp_path, monkeypatch):
    rows = BG.rows_of(SNAPSHOT)
    state = {}
    original, _ = BG.run(state, rows, CONFIRMED.isoformat())
    before = next(r for r in original if r['source_record_id'] == TARGET)
    assert before['started_at'] == '2026-07-31T11:37:00-04:00'
    assert replay(before) == 'R' * (90 * 24)
    remaining = [r for r in rows if str(r['id']) != TARGET]

    if transition == 'nonempty':
        after, _ = BG.run(state, remaining, MISSING.isoformat())
    elif transition == 'two_empty':
        held, _ = BG.run(state, [], MISSING.isoformat())
        assert held == original
        after, _ = BG.run(state, [], NEXT_POLL.isoformat())
    else:
        # The legacy archive stores the two observations, while its event file
        # incorrectly used the first missing poll as the source end. Refresh
        # through the file entry point to exercise the migration of saved data.
        state['open'].remove(TARGET)
        state['records'][TARGET].update(
            lifted_at=MISSING.isoformat(),
            lift_between=[CONFIRMED.isoformat(), MISSING.isoformat()])
        legacy = copy.deepcopy(original)
        old = next(r for r in legacy if r['source_record_id'] == TARGET)
        old.update(status='advisory_lifted', ended_at=MISSING.isoformat())
        old['raw'].update(ended_at_precision='poll',
                          lift_observed_between=state['records'][TARGET]['lift_between'])
        out = tmp_path / 'events.json'
        common.write_events(BG.SOURCE_ID, legacy, path=out)
        common.write_json(out.with_suffix('.state.json'), state)
        source = tmp_path / 'current.json'
        source.write_text(json.dumps(remaining))
        monkeypatch.setattr(BG, 'now_iso', lambda: NEXT_POLL.isoformat())
        assert BG.main(['--file', str(source), '--out', str(out)]) == 0
        after = json.loads(out.read_text())['records']

    assert {r['event_id'] for r in after} == {r['event_id'] for r in original}
    revised = next(r for r in after if r['source_record_id'] == TARGET)
    assert revised['status'] == 'unknown'
    for field in ('event_id', 'source_record_id', 'started_at', 'ended_at', 'reported_at',
                  'published_at', 'source_updated_at', 'fetched_at', 'time_precision'):
        assert revised[field] == before[field]
    assert revised['ended_at'] is None
    assert 'ended_at_precision' not in revised['raw']
    assert revised['raw']['lift_observed_between'] == [CONFIRMED.isoformat(), MISSING.isoformat()]
    assert replay(revised) == replay(before)
    ivs = intervals(revised)
    assert all(iv['ended_at'] is None for iv in ivs)
    assert S.status_at(ivs, MISSING + timedelta(minutes=1))[0] != 'red'
    assert S.status_at(ivs, datetime.fromisoformat(before['started_at']) + timedelta(hours=1))[0] == 'red'


def test_late_disappearance_does_not_extend_the_confirmation_horizon():
    state = {}
    original, _ = BG.run(state, BG.rows_of(SNAPSHOT), CONFIRMED.isoformat())
    late = CONFIRMED + timedelta(days=60)
    after, _ = BG.run(state, BG.rows_of(SNAPSHOT)[:-1], late.isoformat())
    before = next(r for r in original if r['source_record_id'] == TARGET)
    revised = next(r for r in after if r['source_record_id'] == TARGET)
    assert replay(revised) == replay(before)
    assert S.status_at(intervals(revised, late), CONFIRMED + timedelta(days=15))[0] != 'red'
    assert revised['ended_at'] is None


@pytest.mark.parametrize('guard', ['other_source', 'no_reason', 'no_observations', 'invalid_window'])
def test_observation_replay_is_limited_to_supported_evidence(guard):
    state = {}
    BG.run(state, BG.rows_of(SNAPSHOT), CONFIRMED.isoformat())
    after, _ = BG.run(state, BG.rows_of(SNAPSHOT)[:-1], MISSING.isoformat())
    revised = next(r for r in after if r['source_record_id'] == TARGET)
    if guard == 'other_source':
        revised['source_id'] = 'example-other-source'
    elif guard == 'no_reason':
        revised['raw']['cause'] = revised['raw']['reason'] = None
        revised['raw']['advisory']['typeText'] = 'Advisory'
    elif guard == 'no_observations':
        revised['raw'].pop('lift_observed_between')
    else:
        revised['raw']['lift_observed_between'].reverse()
    assert S.status_at(intervals(revised), CONFIRMED - timedelta(hours=1))[0] != 'red'
