"""Verified Message/IsAlert shape; synthetic notices exercise date semantics."""
import json
from datetime import datetime
import pytest
from ingest import pa_dcnr as D
AT = '2026-11-28T18:00:00Z'
PARK = {'icsorg': '6413', 'park_name': 'Tuscarora', 'swimming': 'Yes', 'swim_beach': 'Yes'}
BEACH = {'park_id': '6413', 'name': 'Tuscarora Lake beach', 'aliases': ['Tuscarora Lake beach'], 'water': 'Tuscarora Lake', 'lat': 40.0, 'lon': -76.0, 'source_url': 'https://example.gov/beaches/1', 'point_basis': 'Synthetic fixture beach point'}
def notice(message, alert=True):
    return {'IsAlert': alert, 'Message': message}
def build(rows, previous=None, beaches=None):
    return D.build(rows, PARK, AT, previous or [], beaches or [BEACH])
def test_stable_identity_order_and_raw_text():
    rows = [notice('<p>Tuscarora Lake beach is closed due to high bacteria levels.</p>'), notice('<p>Firewood quarantine.</p>', False)]
    a = build(rows)
    b = build(list(reversed(rows)), a)
    assert len(a) == 1 and a[0]['event_id'] == b[0]['event_id']
    assert a[0]['raw']['row'] == rows[0]
    assert a[0]['started_at'] is None and a[0]['published_at'] is None
    assert a[0]['reported_at'] is None and a[0]['volume_gal'] is None
    assert b[0]['raw']['_first_seen_at'] == AT
    assert a[0]['raw']['cause'] == 'Tuscarora Lake beach is closed due to high bacteria levels.'
def test_dates_precision_zone_volume_water_and_point():
    r = build([notice('<p>Posted: July 2, 2026. Tuscarora Lake beach closed on July 1, 2026 due to approximately 5,000 gallons of sewage entering Tuscarora Lake.</p>')])[0]
    assert r['published_at'] == '2026-07-02'
    assert r['started_at'] == '2026-07-01' and r['time_precision'] == 'day'
    assert r['raw']['time_zone'] == 'America/New_York'
    assert r['ended_at'] is None and r['reported_at'] is None
    assert r['volume_gal'] == 5000 and r['estimate_flag'] == 'estimated'
    assert r['waterbody_text'] == 'Tuscarora Lake'
    assert (r['lat'], r['lon']) == (40.0, -76.0)
    assert r['raw']['point_url'] == BEACH['source_url']
def test_only_published_lift_ends_notice_and_never_schedule():
    r = build([notice('Tuscarora Lake beach closed on July 1, 2026 due to bacteria. The beach reopened on July 3, 2026.')])[0]
    assert r['status'] == 'advisory_lifted' and r['ended_at'] == '2026-07-03'
    assert r['raw']['ended_at_precision'] == 'day'
    scheduled = build([notice('Tuscarora Lake beach is closed due to bacteria. The beach is expected to reopen on July 3, 2026.')])[0]
    assert scheduled['ended_at'] is None and scheduled['status'] == 'advisory_active'
    missing = build([], [scheduled])[0]
    assert missing['ended_at'] is None and missing['status'] == 'advisory_active'
    assert missing['raw']['_missing_from_source_since'] == AT
def test_bloom_bacteria_other_and_non_notices():
    bloom = build([notice('Tuscarora Lake beach is closed due to a harmful algal bloom.')])[0]
    bacteria = build([notice('Tuscarora Lake beach swimming advisory due to E. coli.')])[0]
    other = build([notice('Tuscarora Lake beach is closed for the season.')])[0]
    assert bloom['event_type'] == 'hab_advisory'
    assert bacteria['event_type'] == 'beach_advisory'
    assert other['event_type'] == 'beach_closure'
    assert build([notice('Swimming is permitted from Memorial Day to Labor Day.', False)]) == []
    assert build([notice('The swimming pool is closed due to maintenance.')]) == []
    assert build([notice('The beach parking lot is closed for repairs.')]) == []
def test_ambiguous_beach_does_not_get_park_office_point():
    second = dict(BEACH, name='Second beach', aliases=['Second beach'], lon=-76.1)
    r = build([notice('The beach is closed due to bacteria.')], beaches=[BEACH, second])[0]
    assert r['lat'] is None and r['lon'] is None and r['waterbody_text'] is None
    assert r['raw']['park_id'] == '6413'
@pytest.mark.parametrize('bad', [{}, None, [None], [{'Message': 'Closed'}], [{'IsAlert': True, 'Message': None}]])
def test_bad_response_is_failure(bad):
    with pytest.raises(ValueError):
        build(bad)
def test_failure_retains_records_and_health(tmp_path, monkeypatch):
    from common import write_events
    p = tmp_path / 'events.json'
    records = build([notice('Tuscarora Lake beach is closed due to bacteria.')])
    write_events(D.SOURCE_ID, records, path=p)
    before = json.loads(p.read_text())
    monkeypatch.setattr(D, 'fetch', lambda *a: (_ for _ in ()).throw(ConnectionError('down')))
    assert D.run([PARK], [BEACH], path=p) == 1
    after = json.loads(p.read_text())
    assert after['records'] == before['records']
    assert after['last_ok_at'] == before['last_ok_at'] and after['ok'] is False
def test_partial_success_does_not_mark_failed_park_missing(tmp_path, monkeypatch):
    from common import write_events
    p = tmp_path / 'events.json'
    old = build([notice('Tuscarora Lake beach is closed due to bacteria.')])
    write_events(D.SOURCE_ID, old, path=p)
    other = dict(PARK, icsorg='6205', park_name='Keystone')
    def fetch(park):
        if park['icsorg'] == '6413':
            raise ConnectionError('down')
        return []
    monkeypatch.setattr(D, 'fetch', fetch)
    assert D.run([PARK, other], [BEACH], path=p, pause=0) == 1
    got = json.loads(p.read_text())
    assert got['records'] == old
    assert got['meta']['parks_read'] == 1

def test_live_hab_warning_and_future_drawdown():
    from pathlib import Path
    fix = Path(__file__).parent / 'fixtures' / 'pa_dcnr'
    hab = json.loads((fix / '6401.json').read_text())
    records = D.build(hab, dict(PARK, icsorg='6401', swim_beach='No'), AT, [], [])
    assert len(records) == 1 and records[0]['event_type'] == 'hab_advisory'
    assert records[0]['started_at'] is None
    future = build(json.loads((fix / '6420.json').read_text()))[0]
    assert future['status'] == 'unknown' and future['started_at'] is None
    assert build(json.loads((fix / '6118.json').read_text())) == []


def test_minute_time_and_zone_are_not_rounded_to_day():
    r = build([notice('Tuscarora Lake beach closed on July 1, 2026 at 2:30 PM due to bacteria.')])[0]
    assert r['started_at'] == '2026-07-01T14:30:00-04:00'
    assert r['time_precision'] == 'minute'

def test_negative_or_planned_reopening_is_not_a_lift():
    for words in ('has not reopened', 'will be reopened', 'may be reopened'):
        r = build([notice(f'Tuscarora Lake beach is closed due to bacteria and {words} on July 3, 2026.')])[0]
        assert r['ended_at'] is None and r['status'] == 'advisory_active'


def test_existing_beacon_linker_recognizes_dcnr_copy():
    from ingest.fed_beacon_beach_actions import link_copies
    state = build([notice('Tuscarora Lake beach closed on July 1, 2026 due to bacteria.')])[0]
    # Name-only fixture uses the existing post-feed linker's state and date rules.
    state['lat'] = state['lon'] = None
    federal = dict(state, event_id='fed-beacon-beach-actions:fixture', source_id='fed-beacon-beach-actions',
                   raw={'jurisdiction': 'PA', 'beach_name': BEACH['name'], 'beach_id': 'FIXTURE', 'time_zone': 'America/New_York'})
    link_copies([federal], [state], {})
    assert federal['duplicate_of'] == state['event_id']


def test_pa_links_only_same_action_with_matching_placement_and_dates():
    from ingest.pa_dcnr_link import link
    r = build([notice('Tuscarora Lake beach closed on July 1, 2026 due to bacteria. The beach reopened on July 3, 2026.')])[0]
    other = dict(r, event_id='pa-erie-beaches:fixture', source_id='pa-erie-beaches')
    link([r], [other])
    assert r['duplicate_of'] == other['event_id']
    other['ended_at'] = '2026-07-04'
    link([r], [other])
    assert r['duplicate_of'] is None and r['raw']['related_record']['event_id'] == other['event_id']
    other['lat'] = 41.0
    link([r], [other])
    assert r['duplicate_of'] is None and 'related_record' not in r['raw']

def test_dated_notice_revision_keeps_identity_and_source_lift():
    first = build([notice('Tuscarora Lake beach closed on July 1, 2026 due to bacteria.')])
    revised = build([notice('Tuscarora Lake beach closed on July 1, 2026 due to bacteria. The beach reopened on July 3, 2026.')], first)
    assert len(revised) == 1
    assert revised[0]['event_id'] == first[0]['event_id']
    assert revised[0]['ended_at'] == '2026-07-03'


def test_multiple_beaches_are_not_collapsed_to_one_point():
    second = dict(BEACH, name='Second beach', aliases=['Second beach'], lon=-76.1)
    r = build([notice('Tuscarora Lake beach and Second beach are closed due to bacteria.')], beaches=[BEACH, second])[0]
    assert r['lat'] is None and r['lon'] is None

def test_named_beach_without_point_keeps_source_identity_and_water_spelling():
    park = dict(PARK, park_name='Little Pine', icsorg='6114')
    r = D.build([notice('Little Pine State Park swimming beach is closed due to sedimentation in Little Pine Lake.')], park, AT, [], [])[0]
    assert r['outfall_name'] == 'Little Pine State Park swimming beach'
    assert r['waterbody_text'] == 'Little Pine Lake'
    assert r['lat'] is None

def test_hour_precision_and_bacteria_avoidance_notice():
    r = build([notice('Tuscarora Lake beach closed on July 1, 2026 at 2 PM due to bacteria.')])[0]
    assert r['started_at'] == '2026-07-01T14:00:00-04:00' and r['time_precision'] == 'hour'
    r = build([notice('Swimming is not recommended at Tuscarora Lake beach due to bacteria.')])[0]
    assert r['event_type'] == 'beach_advisory'

def test_explicit_clock_zone_and_colliding_notices_keep_evidence():
    r = build([notice('Tuscarora Lake beach closed on July 1, 2026 at 14:30 UTC due to bacteria.')])[0]
    assert r['started_at'] == '2026-07-01T14:30:00+00:00'
    rows = [notice('Tuscarora Lake beach closed on July 1, 2026 due to bacteria.'),
            notice('Tuscarora Lake beach closed on July 1, 2026 due to sewage.')]
    a = build(rows)
    b = build(list(reversed(rows)))
    assert len(a) == 2
    assert {r['advice_text']:r['event_id'] for r in a} == {r['advice_text']:r['event_id'] for r in b}

def test_doh_sample_episode_is_related_evidence_not_duplicate_notice():
    from ingest.pa_dcnr_link import link
    r = build([notice('Tuscarora Lake beach closed on July 1, 2026 due to a harmful algal bloom.')])[0]
    other = dict(r, event_id='pa-doh-habs:fixture', source_id='pa-doh-habs', outfall_name=None)
    link([r], [other])
    assert r['duplicate_of'] is None
    assert r['raw']['related_record']['event_id'] == other['event_id']

def test_each_park_keeps_its_own_read_time(tmp_path, monkeypatch):
    stamps = iter(['2026-11-28T18:00:00Z', '2026-11-28T18:01:00Z'])
    monkeypatch.setattr(D, 'now_iso', lambda: next(stamps))
    monkeypatch.setattr(D, 'fetch', lambda p: [notice('The beach is closed due to bacteria.')])
    out = tmp_path / 'events.json'
    assert D.run([PARK, dict(PARK, icsorg='6205', park_name='Keystone')], [], path=out, pause=0) == 0
    records = json.loads(out.read_text())['records']
    assert {r['fetched_at'] for r in records} == {'2026-11-28T18:00:00Z', '2026-11-28T18:01:00Z'}


def intervals(record):
    from datetime import datetime, timezone
    from build import status
    return status.event_intervals(record, 'PA', datetime(2026, 7, 5, tzinfo=timezone.utc))


@pytest.mark.parametrize('phrase', [
    'The beach will not be reopened on July 3, 2026.',
    'The beach has not yet reopened on July 3, 2026.',
    'The parking lot reopened on July 3, 2026.',
    'The beach parking lot reopened on July 3, 2026.',
])
def test_review_unrelated_or_negated_reopening_keeps_active_intervals(phrase):
    r = build([notice('Tuscarora Lake beach closed on July 1, 2026 due to bacteria. ' + phrase)])[0]
    assert r['ended_at'] is None
    assert r['status'] == 'advisory_active'
    assert any(i['rule'] == 'advisory_active' and
               (i['end'] is None or i['end'] > datetime.fromisoformat('2026-07-05T00:00:00+00:00')) for i in intervals(r))


def test_review_advisory_reopening_keeps_id_and_stops_intervals():
    original = 'Beach 6 advisory issued on July 1, 2026 due to bacteria.'
    beach = dict(BEACH, name='Beach 6', aliases=['Beach 6'])
    first = build([notice(original)], beaches=[beach])
    revised = build([notice(original + ' The beach reopened on July 3, 2026.')], first, [beach])
    assert len(revised) == 1
    r = revised[0]
    assert r['event_id'] == first[0]['event_id']
    assert r['source_record_id'] == first[0]['source_record_id']
    assert r['event_type'] == 'beach_advisory'
    assert r['ended_at'] == '2026-07-03'
    assert intervals(r)
    assert all(i['end'] and i['end'] <= datetime.fromisoformat('2026-07-04T04:00:00+00:00') for i in intervals(r))


@pytest.mark.parametrize('survivor', ['bacteria', 'sewage'])
def test_review_collisions_keep_saved_ids_through_missing_and_outage(tmp_path, monkeypatch, survivor):
    p = tmp_path / 'events.json'
    rows = [notice(f'Beach 6 closed on July 1, 2026 due to {reason}.') for reason in ('bacteria', 'sewage')]
    beach = dict(BEACH, name='Beach 6', aliases=['Beach 6'])
    monkeypatch.setattr(D, 'fetch', lambda park: rows)
    assert D.run([PARK], [beach], path=p, pause=0) == 0
    first = json.loads(p.read_text())
    ids = {r['advice_text']: r['event_id'] for r in first['records']}
    monkeypatch.setattr(D, 'fetch', lambda park: (_ for _ in ()).throw(ConnectionError('down')))
    assert D.run([PARK], [beach], path=p, pause=0) == 1
    outage = json.loads(p.read_text())
    assert outage['records'] == first['records']
    assert outage['last_ok_at'] == first['last_ok_at']
    for reason in (survivor, 'sewage' if survivor == 'bacteria' else 'bacteria'):
        row = next(row for row in rows if reason in row['Message'])
        monkeypatch.setattr(D, 'fetch', lambda park: [row])
        assert D.run([PARK], [beach], path=p, pause=0) == 0
        current = json.loads(p.read_text())['records']
        assert len(current) == 2
        assert {r['advice_text']: r['event_id'] for r in current} == ids
        assert sum(r['advice_text'] == row['Message'] for r in current) == 1


@pytest.mark.parametrize('message,kind,coloured', [
    ('Posted July 1, 2026. Beach 6 is closed for construction. Water testing found no bacteria.', 'beach_closure', False),
    ('Beach 6 closed on July 1, 2026 due to E. coli. No harmful algal bloom was detected.', 'beach_closure', True),
])
def test_review_only_affirmative_action_reason_sets_category_and_colour(message, kind, coloured):
    from build import beach_reason, status
    r = build([notice(message)])[0]
    assert r['event_type'] == kind
    assert status.category_of(r['event_type']) == 'beach'
    assert beach_reason.judge(r, status.load_rules())['stated'] is coloured
    assert bool(intervals(r)) is coloured
    assert r['advice_text'] == message and r['raw']['row']['Message'] == message


@pytest.mark.parametrize('tail', [
    'Beach 7 reopened on July 3, 2026.',
    'The swimming advisory for Beach 7 was lifted on July 3, 2026.',
])
def test_review_lift_must_be_for_affected_beach(tail):
    beaches = [dict(BEACH, name=f'Beach {n}', aliases=[f'Beach {n}']) for n in (6, 7)]
    r = build([notice('Beach 6 closed on July 1, 2026 due to bacteria. ' + tail)], beaches=beaches)[0]
    assert r['ended_at'] is None and r['status'] == 'advisory_active'


@pytest.mark.parametrize('tail', [
    ' and no harmful algal bloom was detected.',
    ', with no harmful algal bloom detected.',
])
def test_review_negative_reason_in_same_sentence(tail):
    r = build([notice('The beach closed on July 1, 2026 due to E. coli' + tail)])[0]
    assert r['event_type'] == 'beach_closure'


def test_review_new_collision_cannot_take_missing_saved_id():
    old = build([notice('The beach closed on July 1, 2026 due to sewage.')])
    revised = build([notice('The beach closed on July 1, 2026 due to bacteria.')], old)
    assert len(revised) == 2
    assert next(r for r in revised if r['event_id'] == old[0]['event_id'])['advice_text'] == old[0]['advice_text']


@pytest.mark.parametrize('message', [
    'Beach 6 closed on July 1, 2026 for construction, with no bacteria detected.',
    'Beach 6 closed on July 1, 2026 for construction and water testing found no bacteria.',
    'Beach 6 closed on July 1, 2026 for construction, not because of bacteria.',
])
def test_review_negated_reason_in_action_sentence_never_colours(message):
    assert intervals(build([notice(message)])[0]) == []


def test_review_collision_reopening_keeps_published_suffix():
    rows = [notice(f'The beach closed on July 1, 2026 due to {cause}.') for cause in ('bacteria', 'sewage')]
    old = build(rows)
    revised = build([notice(rows[1]['Message'] + ' The beach reopened on July 3, 2026.')], old)
    survivor = next(r for r in old if 'sewage' in r['advice_text'])
    assert len(revised) == 2
    r = next(r for r in revised if r['event_id'] == survivor['event_id'])
    assert r['ended_at'] == '2026-07-03'
    assert r['raw']['previous_messages'] == [rows[1]]


def test_review_unregistered_numbered_beach_reopening_is_unrelated():
    beaches = [dict(BEACH, name='Beach 6', aliases=['Beach 6'])]
    r = build([notice('Beach 6 closed on July 1, 2026 due to bacteria. Beach 7 reopened on July 3, 2026.')], beaches=beaches)[0]
    assert r['ended_at'] is None and r['status'] == 'advisory_active'


def test_final_may_reopening_ends_intervals():
    r = build([notice('Beach closed on May 1, 2026 due to bacteria. The beach reopened on May 3, 2026.')])[0]
    assert r['ended_at'] == '2026-05-03'
    assert intervals(r)
    assert all(i['end'] and i['end'] <= datetime.fromisoformat('2026-05-04T04:00:00+00:00') for i in intervals(r))


def test_final_punctuation_revision_preserves_saved_binding():
    original = 'Beach closed on July 1, 2026 due to bacteria.'
    old = build([notice(original)])
    revised = build([notice(original[:-1] + ' and the beach reopened on July 3, 2026.')], old)
    assert len(revised) == 1
    assert revised[0]['event_id'] == old[0]['event_id']
    assert all(i['end'] and i['end'] <= datetime.fromisoformat('2026-07-04T04:00:00+00:00') for i in intervals(revised[0]))


def test_final_separate_sentence_reason():
    from build import beach_reason, status
    r = build([notice('Beach closed on July 1, 2026. The closure is due to high bacteria levels.')])[0]
    assert beach_reason.judge(r, status.load_rules())['stated']
    assert intervals(r)


@pytest.mark.parametrize('tail', [
    'The fishing restriction was lifted on July 3, 2026.',
    'The beach reopened. The fishing restriction was lifted on July 3, 2026.',
    'The beach reopened. Posted July 3, 2026.',
    'If the beach reopened on July 3, 2026, swimming would resume.',
])
def test_final_only_dated_affirmative_swimming_end(tail):
    r = build([notice('Beach closed on July 1, 2026 due to bacteria. ' + tail)])[0]
    assert r['ended_at'] is None and r['status'] == 'advisory_active'
    assert any(i['end'] is None or i['end'] > datetime.fromisoformat('2026-07-04T04:00:00+00:00') for i in intervals(r))


@pytest.mark.parametrize('message', [
    'Beach closed on July 1, 2026 for construction despite no bacteria being detected.',
    'Beach closed on July 1, 2026 for construction. If bacteria exceed the limit, the beach closes.',
    'Beach closed on July 1, 2026 for construction. Bacteria sampling is done weekly.',
    'Beach closed on July 1, 2026 for construction because bacteria were not detected.',
    'Beach 6 closed on July 1, 2026 for construction. Beach 7 is closed due to bacteria.',
])
def test_final_negative_conditional_unrelated_reasons_do_not_colour(message):
    assert intervals(build([notice(message)])[0]) == []


@pytest.mark.parametrize('reason', ['bacteria', 'sewage', 'a harmful algal bloom'])
@pytest.mark.parametrize('tail', [
    ' No smoking is permitted on the beach.',
    ' despite no damage to the parking lot.',
    ' and no harmful algal bloom was detected.',
])
def test_final_affirmative_reason_survives_unrelated_negation(reason, tail):
    r = build([notice('Beach closed on July 1, 2026 due to ' + reason + tail)])[0]
    assert intervals(r)
    assert (r['event_type'] == 'hab_advisory') is ('bloom' in reason)


def test_final_revision_cannot_be_undone_by_old_read():
    original = notice('Beach closed on July 1, 2026 due to bacteria. Updated July 2, 2026.')
    old = build([original])
    new = notice('Beach closed on July 1, 2026 due to bacteria and the beach reopened on July 3, 2026. Updated July 4, 2026.')
    revised = build([new], old)
    reread = build([original], revised)
    assert len(reread) == 1
    assert reread[0]['event_id'] == old[0]['event_id']
    assert reread[0]['ended_at'] == '2026-07-03'
    assert reread[0]['raw']['row'] == new


def test_final_normalized_address_and_saved_binding(monkeypatch):
    original = notice('Beach closed on July 1, 2026 due to bacteria.')
    old = build([original])
    for rec in old:
        rec['source_url'] += '&t=1&v=old&ts=123'
        rec['raw']['source_url'] = rec['source_url']
    revised = build([notice('Beach closed on July 1, 2026 due to high bacteria levels and the beach reopened on July 3, 2026.')], old)
    assert len(revised) == 1
    assert revised[0]['event_id'] == old[0]['event_id']
    assert revised[0]['ended_at'] == '2026-07-03'


def test_final_absent_measurement_retained_until_explicit_correction():
    old = build([notice('Beach closed on July 1, 2026 due to 5,000 gallons of sewage.')])
    revised = build([notice('Beach closed on July 1, 2026 due to sewage. Updated July 2, 2026.')], old)
    assert len(revised) == 1 and revised[0]['volume_gal'] == 5000
    corrected = build([notice('Beach closed on July 1, 2026 due to sewage. Correction: the previously reported sewage volume was withdrawn. Updated July 3, 2026.')], revised)
    assert len(corrected) == 1 and corrected[0]['volume_gal'] is None
    assert build([], corrected)[0]['event_id'] == old[0]['event_id']
    assert build([old[0]['raw']['row']], corrected)[0]['volume_gal'] is None


@pytest.mark.parametrize('tail', [
    ' with no harmful algal bloom detected.',
    ', but sampling for harmful algal blooms is done weekly.',
    ' without a harmful algal bloom.',
])
def test_final_negation_and_boilerplate_do_not_change_affirmative_reason(tail):
    r = build([notice('Beach closed on July 1, 2026 due to bacteria' + tail)])[0]
    assert r['event_type'] == 'beach_closure' and intervals(r)


@pytest.mark.parametrize('tail', [
    'The advisory for the beach was lifted on May 3, 2026.',
    'The swimming area closure ended on May 3, 2026.',
    'The beach was reopened on May 3, 2026 despite no repairs to the parking lot.',
])
def test_final_explicit_swimming_lift_forms(tail):
    r = build([notice('Beach closed on May 1, 2026 due to bacteria. ' + tail)])[0]
    assert r['ended_at'] == '2026-05-03'


def test_final_denied_reopening_report_is_not_an_end():
    r = build([notice('Beach closed on July 1, 2026 due to bacteria. It is not true that the beach reopened on July 3, 2026.')])[0]
    assert r['ended_at'] is None


def test_final_unrelated_action_date_cannot_start_swimming_notice():
    r = build([notice('The parking lot closed on May 1, 2026. Beach closed on July 1, 2026 due to bacteria.')])[0]
    assert r['started_at'] == '2026-07-01'


def test_final_explicit_reason_correction_keeps_row_id_and_old_read_cannot_revert():
    original = notice('Beach closed on July 1, 2026 due to bacteria. Updated July 2, 2026.')
    old = build([original])
    row = notice('Correction: Beach closed on July 1, 2026 for construction, not because of bacteria. Updated July 3, 2026.')
    corrected = build([row], old)
    assert len(corrected) == 1 and corrected[0]['event_id'] == old[0]['event_id']
    assert intervals(corrected[0]) == []
    reread = build([original], corrected)
    assert len(reread) == 1 and intervals(reread[0]) == []


@pytest.mark.parametrize('reason', ['sewage', 'a harmful algal bloom'])
def test_final_affirmative_replacement_reason_in_same_sentence(reason):
    r = build([notice('Beach closed on July 1, 2026 not due to bacteria but because of ' + reason + '.')])[0]
    assert intervals(r)
    assert reason in r['raw']['cause']
    assert (r['event_type'] == 'hab_advisory') is ('bloom' in reason)


def test_final_may_month_in_affirmative_current_finding():
    r = build([notice('Beach closed on May 1, 2026. The beach water contained bacteria confirmed on May 1, 2026.')])[0]
    assert intervals(r)


def test_final_month_name_without_day_is_not_negation():
    r = build([notice('Beach closed on May 1, 2026. The beach water contained bacteria confirmed in May.')])[0]
    assert intervals(r)


@pytest.mark.parametrize('additional', ['sewage', 'a harmful algal bloom'])
def test_final_not_only_is_an_affirmative_reason(additional):
    r = build([notice('Beach closed on July 1, 2026 due to not only bacteria but also ' + additional + '.')])[0]
    assert intervals(r)
    assert additional in r['raw']['cause']
    assert (r['event_type'] == 'hab_advisory') is ('bloom' in additional)
