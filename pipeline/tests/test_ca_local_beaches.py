"""Live LA/Long Beach markup, plus explicit mutations for lifecycle/error cases."""
from pathlib import Path
import copy
import json

import pytest

from ingest import ca_lacounty_beaches as LA
from ingest import ca_long_beach_water_quality as LB
from ingest import ca_local_beaches as C

FIX = Path(__file__).parent / 'fixtures' / 'ca_local_beaches'
POLL = '2026-11-28T15:00:00Z'


def notice(key):
    return LA.parse_release((FIX / f'pr-{key}.html').read_text(), str(key))


def test_archive_paginates_every_page_and_checks_total():
    calls = []
    def get(url):
        from urllib.parse import parse_qs, urlparse
        start = int(parse_qs(urlparse(url).query).get('start', ['1'])[0])
        calls.append(start)
        return (FIX / f'index-{start-1}.html').read_text()
    rows = LA.fetch_index(get)
    assert len(rows) == 176 and len({r['id'] for r in rows}) == 176
    assert calls == [1, 26, 51, 76, 101, 126, 151, 176]
    with pytest.raises(ValueError):
        LA.fetch_index(lambda _: (FIX / 'index-0.html').read_text())


def test_map_station_ids_points_source_update_and_no_sample_status():
    rows, updated = LA.parse_map((FIX / 'la.kml').read_text())
    assert len(rows) == 4 and updated == '2026-11-25T15:30:00-08:00'
    st = {r['station_id']: r for r in rows}
    assert st['DPH106']['lat'] == 34.0024369
    assert st['DPH106']['status'] == 'ADVISORY'
    assert st['SMB-1-13']['status'] == 'NO RECENT SAMPLES'


def test_long_beach_column_positions_and_date_precision():
    rows, updated = LB.parse((FIX / 'lb.html').read_text())
    assert len(rows) == 15 and updated == '2026-11-25T00:00:00-08:00'
    assert all(r['status'] == 'OPEN' for r in rows)
    assert rows[0]['station_id'] == 'B-5'
    body = (FIX / 'lb.html').read_text().replace('<strong><strong>●</strong></strong></td>\n<td align="center" style="background-color: #9bc2e6;">&nbsp;', '&nbsp;</td>\n<td align="center" style="background-color: #9bc2e6;">●', 1)
    mutated, _ = LB.parse(body)
    assert mutated[0]['status'] == 'ADVISORY' and 'Bacterial' in mutated[0]['cause']
    assert C.snapshot(LB.SOURCE_ID, rows, updated, [], POLL, LB.URL, LB.AUTHORITY) == []


def test_snapshots_stable_with_observation_times_and_no_invented_end():
    rows, updated = LB.parse((FIX / 'lb.html').read_text())
    rows[0].update(status='CLOSED', cause=None)
    a = C.snapshot(LB.SOURCE_ID, rows, updated, [], POLL, LB.URL, LB.AUTHORITY)
    b = C.snapshot(LB.SOURCE_ID, rows, updated, a, '2026-11-29T15:00:00Z', LB.URL, LB.AUTHORITY)
    assert len(b) == 1 and a[0]['event_id'] == b[0]['event_id']
    assert b[0]['started_at'] is None and b[0]['reported_at'] is None
    assert b[0]['raw']['observed_since'] == POLL
    assert b[0]['source_updated_at'] == updated
    rows[0]['status'] = 'OPEN'
    c = C.snapshot(LB.SOURCE_ID, rows, updated, b, '2026-11-30T15:00:00Z', LB.URL, LB.AUTHORITY)
    assert c[0]['ended_at'] is None and c[0]['raw']['_unlisted_since']


def test_notices_keep_sewage_volume_cause_extent_and_merge_repeated_closure():
    notices = [notice(k) for k in ('5285', '5286', '5287')]
    records = LA.release_records(notices, [], POLL)
    sewage = [r for r in records if r['event_type'] == 'sso']
    assert len(sewage) == 1
    r = sewage[0]
    assert r['volume_gal'] == 300 and r['estimate_flag'] == 'estimated'
    assert 'approximately 300 gallons' in r['volume_text']
    assert r['waterbody_text'] == 'Avalon Beach'
    assert r['started_at'] is None and r['published_at'] == '2026-03-25T00:00:00-07:00'
    assert r['ended_at'] is None and r['time_precision'] == 'day'
    assert r['raw']['sewage_cause'] and len(r['raw']['notices']) == 3
    assert '50 yards' in r['raw']['extent']
    assert any(r['event_type'] == 'beach_advisory' for r in records)


def test_explicit_lifting_is_closure_end_not_discharge_end():
    records = LA.release_records([notice(k) for k in ('5222', '5223', '5224')], [], POLL)
    closures = [r for r in records if r['event_type'] == 'beach_closure']
    assert len(closures) == 1
    assert closures[0]['ended_at'] == '2026-01-13T00:00:00-08:00'
    assert closures[0]['status'] == 'advisory_lifted'
    assert closures[0]['raw']['cause'] is None  # a closure label is not proof of sewage


def test_rain_deadline_is_not_an_observed_lifting():
    recs = LA.release_records([notice('5496')], [], POLL)
    assert len(recs) == 1 and recs[0]['event_type'] == 'rain_advisory'
    assert recs[0]['ended_at'] is None
    assert recs[0]['raw']['announced_until'] == '2026-11-23T12:00:00-08:00'


def test_long_beach_outage_retains_history(tmp_path, monkeypatch):
    out = tmp_path / 'events.json'
    old = {'event_id': 'kept', 'raw': {}, 'started_at': None}
    out.write_text(json.dumps({'records': [old], 'ok': True}))
    bad = tmp_path / 'bad.html'; bad.write_text('<html>unavailable</html>')
    assert LB.main(['--file', str(bad), '--out', str(out)]) == 1
    saved = json.loads(out.read_text())
    assert not saved['ok'] and saved['records'] == [old]


def test_separated_rain_notices_do_not_make_one_yearlong_advisory():
    first = notice('5496')
    earlier = copy.deepcopy(first)
    earlier.update(id='5000', published='2026-01-01T00:00:00-08:00', announced_until='2026-01-04T12:00:00-08:00')
    recs = LA.release_records([earlier, first], [], POLL)
    assert len(recs) == 2
    assert all(r['ended_at'] is None for r in recs)


def test_map_absence_is_not_a_lift_and_late_old_notice_is_not_reconfirmed():
    rows, updated = LA.parse_map((FIX / 'la.kml').read_text())
    recs = LA.combine([notice('5501')], rows, updated, [], POLL)
    maps = [r for r in recs if r['raw'].get('station_id')]
    assert maps and all(r['duplicate_of'] for r in maps)
    old = notice('5501'); old['published'] = '2026-01-01T00:00:00-08:00'
    recs = LA.combine([old], rows, updated, [], POLL)
    assert all(not r['duplicate_of'] for r in recs if r['raw'].get('station_id'))


def test_unbulleted_notice_keeps_seven_warnings():
    n = notice('5456')
    assert len(n['warnings']) == 7


def test_state_copy_links_require_station_and_containing_dates():
    from ingest.ca_local_beach_link import reconcile
    from ingest.ca_beachwatch import build_record
    data = json.loads((FIX / 'beachwatch.json').read_text())
    others = [build_record(row, POLL, '2026-03-06') for row in data]
    local = LA.release_records([notice(k) for k in ('5222', '5223', '5224')], [], POLL)
    closed = next(r for r in local if r['event_type'] == 'beach_closure')
    linked = reconcile([closed], others, [])[0]
    assert linked['duplicate_of'] == 'ca-beachwatch-advisories:67160'
    assert len(linked['raw']['same_action_records']) == 2
    assert linked['ended_at'] == closed['ended_at']
    changed = copy.deepcopy(closed); changed['ended_at'] = '2026-01-14T00:00:00-08:00'
    assert not reconcile([changed], others, [])[0]['duplicate_of']
    assert not reconcile([linked], [], [])[0]['duplicate_of']  # target removed


def test_linker_does_not_hide_a_different_water_or_guess_a_sewage_incident():
    from ingest.ca_local_beach_link import reconcile
    local = next(r for r in LA.release_records([notice('5285')], [], POLL) if r['event_type'] == 'sso')
    spill = dict(event_id='ca-swrcb-ciwqs-spills-flatfile:1', started_at='2026-03-25T10:00:00-07:00',
                 volume_gal=300, waterbody_text='Avalon Beach', source_url='https://www.waterboards.ca.gov/')
    r = reconcile([local], [], [spill])[0]
    assert not r['duplicate_of'] and r['raw']['related_records'][0]['event_id'] == spill['event_id']
    spill['waterbody_text'] = 'Other Beach'
    assert 'related_records' not in reconcile([local], [], [spill])[0]['raw']


def test_only_explicit_page_lifting_sets_rain_end_at_source_minute():
    page = ('Beach Water Quality: The Ocean Water Quality Rain Advisory has been lifted for all Los Angeles County '
            'beaches on Monday, November 23, 2026, at 12:00pm.')
    recs = LA.combine([notice('5496')], [], '2026-11-25T15:30:00-08:00', [], POLL, page)
    assert recs[0]['ended_at'] == '2026-11-23T12:00:00-08:00'
    assert recs[0]['raw']['ended_at_precision'] == 'minute'
    assert recs[0]['raw']['end_source_url'] == LA.PAGE
    assert LA.rain_lifted('A rain advisory may be lifted tomorrow') is None


def test_sanitized_network_error_and_la_retention(tmp_path, monkeypatch):
    import requests
    out = tmp_path / 'events.json'; state = tmp_path / 'state.json'
    old = {'event_id': 'kept', 'raw': {}}
    out.write_text(json.dumps({'records': [old], 'ok': True}))
    def fail(*args, **kwargs):
        raise requests.ConnectionError('Connection refused https://example.org/?token=PRIVATEVALUE')
    monkeypatch.setattr(requests.Session, 'get', fail)
    assert LA.main(['--out', str(out), '--state', str(state)]) == 1
    saved = json.loads(out.read_text())
    assert saved['records'] == [old] and not saved['ok']
    assert 'PRIVATEVALUE' not in saved['error']


def test_reason_rule_distinguishes_bacteria_and_unexplained_closure():
    from build import status, beach_reason
    from datetime import datetime, timezone
    rules = copy.deepcopy(status.load_rules())
    for source in (LA.SOURCE_ID, LB.SOURCE_ID):
        rules['beach_reason']['sources'][source] = {'kind': 'fields', 'fields': ['cause']}
    rows, updated = LB.parse((FIX / 'lb.html').read_text())
    rows[0].update(status='CLOSED', cause=None)
    r = C.snapshot(LB.SOURCE_ID, rows, updated, [], POLL, LB.URL, LB.AUTHORITY)[0]
    assert beach_reason.judge(r, rules)['stated'] is False
    assert status.event_intervals(r, 'CA', datetime(2026, 11, 28, tzinfo=timezone.utc), None, rules) == []
    rows[0].update(status='ADVISORY', cause='Bacterial levels are outside of State Standards.')
    r = C.snapshot(LB.SOURCE_ID, rows, updated, [], POLL, LB.URL, LB.AUTHORITY)[0]
    assert beach_reason.judge(r, rules)['stated'] is True
    assert any(i['color'] == 'red' for i in status.event_intervals(r, 'CA', datetime(2026, 11, 28, tzinfo=timezone.utc), None, rules))


def test_source_categories_and_raw_field_declarations():
    import yaml
    from build.status import category_of
    assert category_of('sso') == 'sewage'
    assert category_of('beach_advisory') == category_of('beach_closure') == 'beach'
    for source in (LA.SOURCE_ID, LB.SOURCE_ID):
        cfg = yaml.safe_load((FIX.parents[3] / 'data' / 'sources' / f'{source}.yaml').read_text())
        assert cfg['enabled'] and set(cfg['raw_fields']) == {'reporter_contact', 'customer_identifier', 'description'}
        assert cfg['raw_fields']['reporter_contact'] == cfg['raw_fields']['customer_identifier'] == []


def test_hyperion_alias_uses_the_state_station_metadata():
    assert LA.area_key('Hyperion Plant outfall at Dockweiler State Beach') == 'DPH111'
    assert 'CABEACH_WQX-DPH%20111' in LA.STATION_REFERENCES['DPH111']


def test_rebuild_does_not_retain_obsolete_group_when_same_notice_is_reparsed():
    original = LA.release_records([notice('5501')], [], POLL)
    changed = copy.deepcopy(original[0])
    changed['event_id'] = LA.SOURCE_ID + ':obsolete-group'
    changed['source_record_id'] = 'obsolete-group'
    rebuilt = LA.release_records([notice('5501')], original + [changed], POLL)
    assert len(rebuilt) == len(original)
    # Earlier years really absent from a shortened archive remain retained.
    historical = copy.deepcopy(changed)
    historical['raw']['notices'][0]['id'] = '1'
    assert any(r['event_id'] == historical['event_id'] for r in LA.release_records([notice('5501')], [historical], POLL))


def intervals(record):
    from build import status
    from datetime import datetime
    return status.event_intervals(record, 'CA', datetime.fromisoformat(POLL.replace('Z', '+00:00')),
                                  None, status.load_rules())


def test_review_avalon_confirmation_ages_without_discharge_end():
    from datetime import datetime, timedelta
    r = next(r for r in LA.release_records([notice(k) for k in ('5285', '5286', '5287')], [], POLL)
             if r['event_type'] == 'sso')
    red = [iv for iv in intervals(r) if iv['color'] == 'red']
    assert red and all(iv['end'] is not None for iv in red)
    assert max(iv['end'] for iv in red) == datetime.fromisoformat(r['source_updated_at']) + timedelta(days=14)
    assert r['started_at'] is r['ended_at'] is r['reported_at'] is None


def test_review_topanga_lifting_keeps_publication_anchored_history():
    from build import status
    from datetime import datetime, timedelta
    first = LA.release_records([notice('5487')], [], POLL)
    before = next(r for r in first if r['raw']['area_key'] == 'SMB-1-18')
    after = next(r for r in LA.release_records([notice('5487'), notice('5488')], first, POLL)
                 if r['event_id'] == before['event_id'])
    assert after['status'] == 'advisory_lifted'
    assert after['started_at'] is after['reported_at'] is None
    assert after['ended_at'] == '2026-11-09T00:00:00-08:00'
    cursor = datetime.fromisoformat(before['published_at'])
    until = datetime.fromisoformat('2026-11-10T00:00:00-08:00')
    prior, lifted = intervals(before), intervals(after)
    while cursor < until:
        assert status.status_at(prior, cursor)[0] == 'red'
        assert status.status_at(lifted, cursor)[0] == 'red'
        cursor += timedelta(hours=1)
    assert status.status_at(lifted, until)[0] == 'grey'


def test_review_rain_lift_survives_replacement_banner():
    first = LA.combine([notice('5496')], [], '2026-11-25T15:30:00-08:00', [], POLL,
                       (FIX / 'la-rain-lift.html').read_text())
    before = first[0]
    after = LA.combine([notice('5496')], [], '2026-11-26T15:30:00-08:00', first,
                       '2026-11-29T15:00:00Z', 'Beach Water Quality: Current beach warnings')[0]
    assert after['event_id'] == before['event_id']
    assert after['ended_at'] == before['ended_at'] == '2026-11-23T12:00:00-08:00'
    assert after['status'] == 'advisory_lifted'
    for key in ('ended_at_precision', 'end_source_url', 'end_basis'):
        assert after['raw'][key] == before['raw'][key]
    assert after['started_at'] is after['reported_at'] is None


@pytest.mark.parametrize('cut_after,trailer', [
    ('</h1>', ''), ('</li>', ''), ('</li>', '<p>Upstream request timed out</p>'),
])
def test_review_truncated_5501_retains_saved_records_and_cache(tmp_path, monkeypatch, cut_after, trailer):
    import shutil
    saved = tmp_path / 'saved'; saved.mkdir()
    for filename in ('la.kml', 'pr-5501.html'):
        shutil.copyfile(FIX / filename, saved / filename)
    (saved / 'la.html').write_text('Beach Water Quality')
    monkeypatch.setattr(LA, 'fetch_index', lambda get: [
        {'id': '5501', 'date': 'November 25, 2026', 'title': notice('5501')['title']}])
    monkeypatch.setattr(LA, 'now_iso', lambda: POLL)
    out, state = tmp_path / 'events.json', tmp_path / 'state.json'
    args = ['--directory', str(saved), '--out', str(out), '--state', str(state)]
    assert LA.main(args) == 0
    before = json.loads(out.read_text())
    cache = json.loads(state.read_text())['releases']['5501']
    body = (saved / 'pr-5501.html').read_text()
    (saved / 'pr-5501.html').write_text(body.split(cut_after, 1)[0] + cut_after + trailer)
    monkeypatch.setattr(LA, 'now_iso', lambda: '2026-11-29T15:00:00Z')
    result = LA.main(args)
    after = json.loads(out.read_text())
    assert {r['event_id'] for r in after['records']} == {r['event_id'] for r in before['records']}
    assert after['records'] == before['records']
    assert result == 1 and not after['ok']
    assert json.loads(state.read_text())['releases']['5501'] == cache


def test_reread_active_map_after_press_lift_remains_visible(tmp_path, monkeypatch):
    from build import status
    from datetime import datetime

    rows, updated = LA.parse_map((FIX / 'la.kml').read_text())
    rows = [row for row in rows if row['station_id'] == 'DPH106']
    first = LA.combine([notice('5501')], rows, updated, [], '2026-11-25T23:45:00Z')
    before = next(r for r in first if r['raw'].get('station_id') == 'DPH106')
    assert before['duplicate_of']
    # Synthetic explicit lift, followed by a newer source map still showing ADVISORY.
    lift = LA.parse_release('''For Immediate Release: November 26, 2026
        <h1>Ocean Water Use Warning</h1><p>BEACH AREAS NOW CLEARED:</p>
        <ul><li>Strand Street extensions at Santa Monica Beach</li></ul>
        <p>FOR MORE INFORMATION</p>''', '9999')
    lifted = LA.combine([notice('5501'), lift], rows, updated, first, '2026-11-26T23:45:00Z')
    after = LA.combine([notice('5501'), lift], rows, '2026-11-28T06:30:00-08:00', lifted, POLL)
    current = next(r for r in after if r['event_id'] == before['event_id'])
    target = next(r for r in after if r['event_id'] == before['duplicate_of'])
    assert {r['event_id'] for r in after} == {r['event_id'] for r in first}
    assert target['ended_at'] == '2026-11-26T00:00:00-08:00'
    assert current['started_at'] is current['ended_at'] is current['reported_at'] is None
    assert current['source_updated_at'] == '2026-11-28T06:30:00-08:00'
    (tmp_path / 'la.json').write_text(json.dumps({'source_id': LA.SOURCE_ID, 'ok': True, 'records': after}))
    monkeypatch.setattr(status, '_STATES', {'CA'})
    built, history = status.build(
        now=datetime.fromisoformat(POLL.replace('Z', '+00:00')), events_dir=tmp_path,
        write=False, waters={}, outfalls=[], registry={}, reaches={}, flows=({}, {}),
        discharger_towns={}, discharger_waters={}, discharger_aliases_map={}, rain={},
        placement_cache=False)
    points = {p['event_id']: p for p in built['advisory_points']}
    assert current['event_id'] in points
    assert points[current['event_id']]['status'] == 'red'
    assert history['points'][current['event_id']][-1] == 'R'
    assert current['duplicate_of'] is None and '_duplicate_basis' not in current['raw']


def test_reread_complete_shorter_warning_list_can_be_corrected():
    body = (FIX / 'pr-5501.html').read_text()
    # A correction can remove locations while retaining the list's closing section.
    shorter = body.split('</li>', 1)[0] + '</li></ul><p>REASON FOR WARNING:' + body.split('REASON FOR WARNING:', 1)[1]
    parsed = LA.parse_release(shorter, '5501')
    assert len(parsed['warnings']) == 1
    assert parsed['warnings'][0]['name'] == notice('5501')['warnings'][0]['name']


def test_review_map_reopening_keeps_historical_duplicate_links():
    rows, updated = LA.parse_map((FIX / 'la.kml').read_text())
    first = LA.combine([notice('5501')], rows, updated, [], POLL)
    links = {r['event_id']: r['duplicate_of'] for r in first if r['raw'].get('station_id')}
    assert links and all(links.values())
    for row in rows:
        row['status'] = 'OPEN'
    after = LA.combine([notice('5501')], rows, updated, first, '2026-11-29T15:00:00Z')
    assert {r['event_id']: r['duplicate_of'] for r in after if r['raw'].get('station_id')} == links
    assert sum(not r['duplicate_of'] for r in first) == sum(not r['duplicate_of'] for r in after)
    assert {r['event_id'] for r in after} == {r['event_id'] for r in first}


@pytest.mark.parametrize('cause', ['Bacterial Standards Violation', 'Sewage Spill'])
def test_review_cross_feed_link_preserves_sewage_category(cause):
    from ingest.ca_local_beach_link import reconcile
    from ingest.ca_beachwatch import build_record
    local = next(r for r in LA.release_records([notice('5285')], [], POLL) if r['event_type'] == 'sso')
    other = build_record({'Advisory id': 'test-avalon', 'AdvisoryType': 'Closure', 'AdvisoryCause': cause,
                          'Beach_Name': 'Avalon Beach', 'Station_Name': 'Avalon station',
                          'DateofAdvisory': '2026-03-24', 'DateOpened': '2026-03-28'}, POLL, '2026-03-28')
    result = reconcile([local], [other], [])[0]
    assert result['event_id'] == local['event_id'] and result['event_type'] == 'sso'
    assert result['duplicate_of'] is None


def test_review_lift_history_uses_explicit_rain_minute_and_separate_closure_end():
    from datetime import datetime
    rain = LA.combine([notice('5496')], [], '2026-11-25T15:30:00-08:00', [], POLL,
                      (FIX / 'la-rain-lift.html').read_text())[0]
    assert intervals(rain)[0]['end'] == datetime.fromisoformat('2026-11-23T12:00:00-08:00')
    # Mutate a saved lifting notice's area/date to exercise sewage closure handling.
    lift = notice('5224')
    lift.update(id='9999', published='2026-03-28T00:00:00-07:00',
                closures=[{'name': 'Avalon Beach', 'extent': None}])
    r = next(r for r in LA.release_records([notice('5285'), lift], [], POLL) if r['event_type'] == 'sso')
    assert r['status'] == 'advisory_lifted'
    assert r['started_at'] is r['ended_at'] is r['reported_at'] is None
    assert intervals(r)[0]['end'] == datetime.fromisoformat('2026-03-29T00:00:00-07:00')
    assert intervals(r)[0]['start'] == datetime.fromisoformat(r['published_at'])


def test_review_lifting_alone_and_unflagged_unknown_start_do_not_invent_history():
    lone = next(r for r in LA.release_records([notice('5488')], [], POLL)
                if r['raw']['area_key'] == 'SMB-1-18')
    assert lone['status'] == 'advisory_lifted' and intervals(lone) == []
    known = next(r for r in LA.release_records([notice('5487'), notice('5488')], [], POLL)
                 if r['raw']['area_key'] == 'SMB-1-18')
    known['raw'].pop('_publication_anchored_advisory', None)
    assert intervals(known) == []


# December 6, 2026: the live map gained an undated layer of red closure lines and
# red (closed) station markers; the notices gained two closure wordings.
def test_map_closure_line_layer_is_not_a_station_layer_and_red_is_closed():
    body = (FIX / 'la-closure-layer.kml').read_text()
    rows, updated = LA.parse_map(body)
    assert updated == '2026-12-03T13:00:00-08:00'
    st = {r['station_id']: r for r in rows}
    assert set(st) == {'DPH10', 'SMB-1-18', 'DPH106'}
    assert st['DPH10']['status'] == 'CLOSED' and 'closed to water contact' in st['DPH10']['cause']
    assert st['SMB-1-18']['status'] == 'ADVISORY'
    lines = LA.map_lines(body)
    assert len(lines) == 3 and {l['color'] for l in lines} == {'DB4436'}
    assert lines[0]['label'] == 'Beach Closure' and lines[0]['vertices'] == 4
    recs = C.snapshot(LA.SOURCE_ID, rows, updated, [], POLL, LA.MAP, LA.AUTHORITY)
    assert {r['raw']['station_id']: r['event_type'] for r in recs}['DPH10'] == 'beach_closure'


def test_map_station_layer_without_a_date_keeps_its_stations_dated_by_our_read():
    body = (FIX / 'la-closure-layer.kml').read_text().replace(
        'Thursday, December 3rd, 2026 01:00 PM', 'Untitled layer')
    rows, updated = LA.parse_map(body)
    assert updated is None and len(rows) == 3
    assert {r['update_precision'] for r in rows} == {'poll'} and {r['map_date_text'] for r in rows} == {'Untitled layer'}


# December 8, 2026: the station layer was named 'Tuesday, December 8, 2026 03:03PM',
# with no space before PM, and the reader refused the map.
@pytest.mark.parametrize('name, when', [
    ('Tuesday, December 8, 2026 03:03PM', '2026-12-08T15:03:00-08:00'),
    ('Tuesday, December 8, 2026 03:03 PM', '2026-12-08T15:03:00-08:00'),
    ('Tuesday, December 8th, 2026 11:15am', '2026-12-08T11:15:00-08:00'),
])
def test_map_publication_time_with_or_without_a_space_before_am_pm(name, when):
    body = (FIX / 'la-closure-layer.kml').read_text().replace('Thursday, December 3rd, 2026 01:00 PM', name)
    rows, updated = LA.parse_map(body)
    assert updated == when and len(rows) == 3


def test_map_publication_time_without_am_pm_is_not_read():
    body = (FIX / 'la-closure-layer.kml').read_text().replace(
        'Thursday, December 3rd, 2026 01:00 PM', 'Tuesday, December 8, 2026 03:03')
    rows, updated = LA.parse_map(body)
    assert updated is None and len(rows) == 3


# December 21 and 24, 2026: the county named the station layer 'Thursday, December 167h,
# 2026 03:05 PM' (a broken day) and then 'Thursday December 24, 2026 08:00am' (no comma
# after the weekday); the reader refused the whole map on every run. la-2026-12-24.kml is
# the live map read December 26, 2026, trimmed to four of its 97 stations.
def test_map_dated_without_a_comma_after_the_weekday():
    rows, updated = LA.parse_map((FIX / 'la-2026-12-24.kml').read_text())
    assert updated == '2026-12-24T08:00:00-08:00'
    assert [r['station_id'] for r in rows] == ['DPH10', 'DPH10B', 'DPH9', 'SMB-2-4']
    assert {r['status'] for r in rows} == {'NO RECENT SAMPLES'} and {r['update_precision'] for r in rows} == {'minute'}


@pytest.mark.parametrize('name, when', [
    ('Thursday December 24, 2026 08:00 am', '2026-12-24T08:00:00-08:00'),
    ('Thursday December 24, 2026 08:00 AM', '2026-12-24T08:00:00-08:00'),
    ('thursday, december 24th, 2026 at 8:00 p.m.', '2026-12-24T20:00:00-08:00'),
    ('Thursday, December 3rd, 2026 12:30 AM', '2026-12-03T00:30:00-08:00'),
    ('Thursday, December 3rd, 2026 12:30 PM', '2026-12-03T12:30:00-08:00'),
    # A broken day is no day: '167h' is read as neither the 16th nor the 17th.
    ('Thursday, December 167h, 2026 03:05 PM', None),
    ('Thursday, December 16, 2026 03:05 PM', None),          # December 16, 2026 is a Wednesday
    ('Thursday, December 32, 2026 03:05 PM', None),
    ('Thursday, December 17, 2026 13:05 PM', None),
    ('Thursday, December 17, 2026 15:05', None),
    ('Thursday, Decembre 17, 2026 03:05 PM', None),
    ('Thursday, December 31, 2026 03:05 PM', None),          # more than a day after the read
])
def test_map_date_forms_and_what_is_not_a_date(name, when):
    assert LA.map_date(name, '2026-12-26T11:30:00Z') == when


def test_undated_map_keeps_stations_with_our_read_time_and_says_so():
    from datetime import datetime
    body = (FIX / 'la-closure-layer.kml').read_text()
    dated, updated = LA.parse_map(body)
    first = LA.combine([], dated, updated, [], '2026-12-21T14:13:00Z')
    broken = body.replace('Thursday, December 3rd, 2026 01:00 PM', 'Thursday, December 167h, 2026 03:05 PM')
    rows, none = LA.parse_map(broken)
    assert none is None
    # One station joins on the undated map; the two already listed stay as they were.
    rows.append({**rows[-1], 'station_id': 'DPH5', 'name': 'DPH5 Example Beach', 'area_key': 'DPH5'})
    after = LA.combine([], rows, none, first, POLL)
    by = {r['raw']['station_id']: r for r in after}
    assert set(by) == {'DPH10', 'SMB-1-18', 'DPH106', 'DPH5'}
    assert {r['event_id'] for r in first} <= {r['event_id'] for r in after}
    new = by['DPH5']
    assert new['published_at'] is None and new['source_updated_at'] is None and new['time_precision'] == 'poll'
    assert new['raw']['_county_snapshot_undated'] is True and new['raw']['observed_since'] == POLL
    assert new['raw']['publication_basis'] == "The time is when we read the county's map, which gave no readable publication date."
    assert new['raw']['row']['map_date_text'] == 'Thursday, December 167h, 2026 03:05 PM'
    old = by['DPH10']
    assert old['published_at'] == old['source_updated_at'] == '2026-12-03T13:00:00-08:00'
    assert old['raw']['_last_seen_in_source'] == POLL and '_county_snapshot_undated' not in old['raw']
    shown = intervals(new)
    assert shown and shown[0]['start'] == datetime.fromisoformat(POLL.replace('Z', '+00:00'))


def test_bulleted_beaches_under_an_extent_bullet_are_a_sewage_closure_with_a_daily_rate():
    n = notice('5506')
    assert [c['name'] for c in n['closures']] == [
        'Leo Carillo State Beach', 'Nicholas Canyon County Beach', 'El Pescador State Beach', 'El Matador State Beach']
    assert all(c['extent'].startswith('4 miles south from Ventura County/LA County Line') for c in n['closures'])
    assert n['sewage'] and n['volume_rate']
    # A daily rate is the source's words, never a total.
    assert n['volume_text'] == 'approximately 3.9 million gallons of sewage per day' and n['volume_gal'] is None
    recs = LA.release_records([n], [], POLL)
    assert len(recs) == 4 and {r['event_type'] for r in recs} == {'sso'}
    r = recs[0]
    assert r['volume_gal'] is None and 'daily rate' in r['raw']['volume_basis']
    assert r['raw']['release_text'].startswith('an ongoing release of approximately 3.9 million gallons of sewage per day from Calleguas Creek')
    assert r['started_at'] is None and r['ended_at'] is None


def test_closed_stretch_named_in_prose_keeps_the_release_words_and_writes_out_millions():
    n = notice('5507')
    assert n['closures'] == [{'name': 'El Matador Beach to Las Tunas Beach',
                              'extent': 'From El Matador Beach to Las Tunas Beach in Malibu'}]
    assert n['sewage'] and not n['volume_rate'] and n['volume_gal'] == 4_790_000
    [r] = LA.release_records([n], [], POLL)
    # a reclamation facility's release of partially treated wastewater is a plant release, not a sewer overflow
    assert r['event_type'] == 'plant_bypass' and r['material'] == 'combined partially treated wastewater and stormwater'
    assert r['advice_text'] == r['raw']['cause'] == (
        'A release of approximately 4.79 million gallons of combined partially treated wastewater and stormwater '
        'from the Tapia Water Reclamation Facility in Calabasas')
    assert r['started_at'] is None and r['ended_at'] is None and 'not the sewage discharge' in r['raw']['time_basis']
    assert 'plant release' in r['raw']['plant_basis']
    assert r['volume_text'] == 'approximately 4.79 million gallons of combined partially treated wastewater and stormwater'
    assert 'states approximately 4.79 million gallons' in r['raw']['volume_basis']
    assert 'Tapia Water Reclamation Facility' in r['raw']['release_text']


def test_extension_deadline_written_am_with_periods_keeps_one_rain_episode():
    assert notice('5508')['announced_until'] == '2026-12-07T08:00:00-08:00'
    first = copy.deepcopy(notice('5496'))
    first.update(published='2026-12-02T00:00:00-08:00', announced_until='2026-12-04T12:00:00-08:00', id='5502')
    recs = LA.release_records([first, notice('5508')], [], POLL)
    assert len(recs) == 1 and recs[0]['raw']['announced_until'] == '2026-12-07T08:00:00-08:00'
    assert recs[0]['ended_at'] is None


def test_bullets_of_a_closure_notice_that_also_lists_warnings_are_never_taken_for_closures():
    body = (FIX / 'pr-5506.html').read_text().replace(
        '<p>Public Health officials', '<p><strong>BEACH AREA WARNINGS:</strong></p><ul><li>Mothers Beach</li></ul>'
        '<p>These warnings are issued for bacteria levels.</p><p>Public Health officials', 1)   # invented mixture
    n = LA.parse_release(body, '5506')
    assert n['closures'] == [] and [w['name'] for w in n['warnings']] == ['Mothers Beach']


def test_a_plant_release_is_typed_plant_bypass_and_its_lifting_is_the_closure_end_not_the_release_end():
    from datetime import datetime
    tapia = notice('5507')
    lift = copy.deepcopy(notice('5224'))       # a saved lifting notice, moved to the Tapia stretch and a later date
    lift.update(id='9998', published='2026-12-12T00:00:00-08:00',
                closures=[{'name': 'El Matador Beach to Las Tunas Beach', 'extent': None}])
    [r] = [x for x in LA.release_records([tapia, lift], [], POLL) if x['raw'].get('action_kind') == 'closure']
    assert r['event_type'] == 'plant_bypass' and r['status'] == 'advisory_lifted'
    assert r['ended_at'] is None and r['raw']['closure_lifted_at'] == '2026-12-12T00:00:00-08:00'
    assert intervals(r)[0]['end'] == datetime.fromisoformat('2026-12-13T00:00:00-08:00')


def test_untreated_sewage_from_a_treatment_plant_is_a_plant_release_and_a_creek_release_stays_a_sewer_overflow():
    body = (FIX / 'pr-5506.html').read_text().replace(
        'an ongoing release of approximately <strong>3.9 million gallons of sewage per day from Calleguas Creek in '
        'Camarillo in Ventura County</strong>',
        'a discharge of approximately <strong>2 million gallons of untreated sewage from the Hyperion Water '
        'Reclamation Plant</strong>', 1)                                        # invented plant wording
    assert body != (FIX / 'pr-5506.html').read_text()
    n = LA.parse_release(body, '5506')
    assert n['plant_release'] and 'Hyperion Water Reclamation Plant' in n['plant_text']
    recs = LA.release_records([n], [], POLL)
    assert {r['event_type'] for r in recs} == {'plant_bypass'}
    assert recs[0]['raw']['cause'] == ('A discharge of approximately 2 million gallons of untreated sewage from the '
                                       'Hyperion Water Reclamation Plant')
    creek = LA.release_records([notice('5506')], [], POLL)
    assert {r['event_type'] for r in creek} == {'sso'} and not notice('5506')['plant_release']


# Re-read 2026-12-06 P2: the cause is the clause that says what was released and from where, with or without a
# gallon figure; a mention of a release that has stopped or will stop is not a cause.
RUPTURE = 'due to a release of untreated sewage from a ruptured sewer line'


def test_a_release_clause_without_a_quantity_is_the_cause():
    body = (FIX / 'pr-5506.html').read_text().replace(
        'due to an ongoing release of approximately <strong>3.9 million gallons of sewage per day from Calleguas Creek in '
        'Camarillo in Ventura County</strong>', RUPTURE, 1)                    # invented wording, no quantity
    assert RUPTURE in body
    n = LA.parse_release(body, '5506')
    assert n['release_text'] == 'a release of untreated sewage from a ruptured sewer line'
    assert n['volume_text'] is None and n['volume_gal'] is None and not n['plant_release']
    recs = LA.release_records([n], [], POLL)
    assert {r['event_type'] for r in recs} == {'sso'}
    assert {r['raw']['cause'] for r in recs} == {r['advice_text'] for r in recs} == {
        'A release of untreated sewage from a ruptured sewer line'}


def test_a_release_clause_with_a_quantity_gives_the_cause_and_the_quantity():
    n = notice('5507')
    assert n['release_text'].startswith('a release of approximately 4.79 million gallons of combined partially treated')
    assert n['volume_gal'] == 4_790_000
    assert LA.cause_clause('Closed due to the release of approximately 300 gallons of sewage on Avalon Beach.') == \
        'the release of approximately 300 gallons of sewage on Avalon Beach'


@pytest.mark.parametrize('sentence', [
    'The Department of Public Health will conduct water sampling once the release of sewage has been stopped, and '
    'the closure will remain in effect.',                                       # notice 5506's own sentence
    'Sampling will begin after the release of sewage ended.',
    'The closure stays until the discharge of wastewater is stopped.',
])
def test_a_retrospective_mention_of_a_release_is_never_the_cause(sentence):
    assert LA.cause_clause(sentence) is None


def test_a_later_notice_without_a_release_clause_keeps_the_earlier_notices_own_words():
    [r] = [x for x in LA.release_records([notice(k) for k in ('5285', '5286', '5287')], [], POLL)
           if x['event_type'] == 'sso']
    assert r['raw']['cause'] == 'The release of approximately 300 gallons of sewage discharge on Avalon Beach'


# ---------------------------------------------------------------- what ends a station's record (December 2026)
# Only the county's own lifting ends an open map record: the station shown open (green). "No recent samples" (white)
# keeps it open and unconfirmed; a change from one advisory colour to another keeps it open with its history. Until
# this change, white, green and any change of colour all ended the record at our read (ca_local_beaches.snapshot).
LATER = '2026-12-26T12:00:00Z'


def _closure_layer_first():
    rows, updated = LA.parse_map((FIX / 'la-closure-layer.kml').read_text())
    return rows, updated, LA.combine([], rows, updated, [], '2026-12-20T10:00:00Z')


def _restyled(rows, styles):
    """The same stations with the map's marker colour changed (green 009D57, yellow F4EB37, red DB4436, white FFFFFF)."""
    out = []
    for r in rows:
        if r['station_id'] in styles:
            code = styles[r['station_id']]
            style = f'#icon-503-{code}-labelson'
            r = {**r, 'style': style, 'status': LA.MAP_STATUS[code], 'cause': LA.MAP_CAUSE.get(LA.MAP_STATUS[code])}
        out.append(r)
    return out


def test_a_station_with_no_recent_samples_keeps_its_closure_open_and_unconfirmed():
    rows, updated, first = _closure_layer_first()
    white = _restyled(rows, {'DPH10': 'FFFFFF', 'SMB-1-18': 'FFFFFF', 'DPH106': 'FFFFFF'})
    after = {r['raw']['station_id']: r for r in LA.combine([], white, updated, first, LATER)}
    for sid in ('DPH10', 'SMB-1-18', 'DPH106'):
        r = after[sid]
        assert r['status'] == 'advisory_active' and r['ended_at'] is None and '_unlisted_since' not in r['raw']
        assert r['raw']['_no_recent_samples_since'] == LATER
        assert r['raw']['no_recent_samples_note'].startswith("The county's map shows no recent sample at this station since ")
        assert r['raw']['_last_seen_in_source'] == '2026-12-20T10:00:00Z'      # white confirms nothing
        assert [h['status'] for h in r['raw']['status_history']][-1] == 'NO RECENT SAMPLES'
    assert after['DPH10']['event_type'] == 'beach_closure'
    assert len(after) == 3                                                       # no record opened or closed


def test_a_station_shown_open_ends_its_record_as_the_countys_lifting():
    rows, updated, first = _closure_layer_first()
    after = {r['raw']['station_id']: r for r in LA.combine([], _restyled(rows, {'DPH10': '009D57'}), updated, first, LATER)}
    r = after['DPH10']
    assert r['raw']['_unlisted_since'] == LATER and r['raw']['observation_end_basis'] == C.OPEN_END_BASIS
    assert r['raw']['_window_end_words'] == 'shown open by the authority at this fetch'
    shown = intervals(r)
    assert shown and shown[0]['ended_by'] == 'shown open by the authority at this fetch'
    assert after['SMB-1-18']['raw'].get('_unlisted_since') is None


def test_a_change_of_colour_keeps_the_record_open_with_its_history():
    rows, updated, first = _closure_layer_first()
    ids = {r['raw']['station_id']: r['event_id'] for r in first}
    after = LA.combine([], _restyled(rows, {'DPH10': 'F4EB37', 'SMB-1-18': 'DB4436'}), updated, first, LATER)
    by = {r['raw']['station_id']: r for r in after}
    assert len(after) == 3 and {sid: r['event_id'] for sid, r in by.items()} == ids
    red_to_yellow, yellow_to_red = by['DPH10'], by['SMB-1-18']
    assert red_to_yellow['status'] == 'advisory_active' and '_unlisted_since' not in red_to_yellow['raw']
    assert red_to_yellow['event_type'] == 'beach_closure'                      # the strongest action shown stays
    assert red_to_yellow['raw']['source_status'] == 'ADVISORY' and red_to_yellow['raw']['_last_seen_in_source'] == LATER
    assert [h['status'] for h in red_to_yellow['raw']['status_history']] == ['CLOSED', 'ADVISORY']
    assert yellow_to_red['event_type'] == 'beach_closure' and 'closed to water contact' in yellow_to_red['advice_text']
    # white, then a colour again: the same record, confirmed again
    white = LA.combine([], _restyled(rows, {'DPH106': 'FFFFFF'}), updated, after, '2026-12-27T12:00:00Z')
    back = LA.combine([], rows, updated, white, '2026-12-28T12:00:00Z')
    r = next(x for x in back if x['raw']['station_id'] == 'DPH106')
    assert r['event_id'] == ids['DPH106'] and '_no_recent_samples_since' not in r['raw']
    assert [h['status'] for h in r['raw']['status_history']] == ['ADVISORY', 'NO RECENT SAMPLES', 'ADVISORY']
    assert r['raw']['_last_seen_in_source'] == '2026-12-28T12:00:00Z'


def test_a_white_map_station_does_not_confirm_the_notice_it_duplicates():
    rows, updated = LA.parse_map((FIX / 'la.kml').read_text())
    first = LA.combine([notice('5501')], rows, updated, [], POLL)
    press = {r['event_id']: r for r in first if not r['raw'].get('station_id')}
    linked = [r for r in first if r['raw'].get('station_id') and r['duplicate_of']]
    assert linked
    white = _restyled(rows, {r['raw']['station_id']: 'FFFFFF' for r in linked})
    after = {r['event_id']: r for r in LA.combine([notice('5501')], white, updated, first, '2026-11-29T15:00:00Z')}
    for m in linked:
        target = after[m['duplicate_of']]
        assert target['raw'].get('_last_seen_in_source') == press[m['duplicate_of']]['raw'].get('_last_seen_in_source')


def test_long_beach_a_change_of_status_keeps_the_record_and_open_ends_it():
    rows, updated = LB.parse((FIX / 'lb.html').read_text())
    rows[0].update(status='ADVISORY', cause='Bacterial levels')
    a = C.snapshot(LB.SOURCE_ID, rows, updated, [], POLL, LB.URL, LB.AUTHORITY)
    rows[0].update(status='RAIN ADVISORY', cause='Rain')
    b = C.snapshot(LB.SOURCE_ID, rows, updated, a, '2026-11-29T15:00:00Z', LB.URL, LB.AUTHORITY)
    assert len(b) == 1 and b[0]['event_id'] == a[0]['event_id'] and '_unlisted_since' not in b[0]['raw']
    assert b[0]['event_type'] == 'beach_advisory' and b[0]['raw']['source_status'] == 'RAIN ADVISORY'
    rows[0].update(status='OPEN', cause=None)
    c = C.snapshot(LB.SOURCE_ID, rows, updated, b, '2026-11-30T15:00:00Z', LB.URL, LB.AUTHORITY)
    assert c[0]['raw']['_unlisted_since'] == '2026-11-30T15:00:00Z'
    assert c[0]['raw']['_window_end_words'] == 'shown open by the authority at this fetch'


def _county_rows(status, **kw):
    return [dict(station_id='S-1', name='Example Beach', status=status, cause=kw.get('cause', 'Bacteria'),
                 lat=34.4, lon=-119.7, updated_at=kw.get('updated_at'), update_precision=kw.get('precision', 'day'))]


@pytest.mark.parametrize('reader', ['ca_santa_barbara_beaches', 'ca_slo_beaches'])
def test_county_layers_a_change_of_status_keeps_the_record_and_open_ends_it(reader):
    import importlib
    M = importlib.import_module(f'ingest.{reader}')
    first = M.build(_county_rows('CLOSED', updated_at='2026-11-27T00:00:00-08:00'), POLL, [])
    later = M.build(_county_rows('ADVISORY', updated_at='2026-11-28T00:00:00-08:00'), '2026-11-29T15:00:00Z', first)
    assert len(later) == 1 and later[0]['event_id'] == first[0]['event_id'] and '_unlisted_since' not in later[0]['raw']
    assert later[0]['event_type'] == 'beach_closure' and later[0]['raw']['source_status'] == 'ADVISORY'
    opened = M.build(_county_rows('OPEN'), '2026-11-30T15:00:00Z', later)
    assert opened[0]['raw']['_unlisted_since'] == '2026-11-30T15:00:00Z'
    assert opened[0]['raw']['observation_end_basis'] == C.OPEN_END_BASIS
    # a station gone from the layer: no longer listed at our read, in those words, never a lifting
    gone = M.build([dict(_county_rows('OPEN')[0], station_id='S-2')], '2026-12-01T15:00:00Z',
                   M.build(_county_rows('ADVISORY'), '2026-11-30T15:00:00Z', []))
    g = next(r for r in gone if r['raw']['station_id'] == 'S-1')
    assert g['raw']['observation_end_basis'] == 'Our first read that no longer listed this station; the source gives no lifting time.'
    assert '_window_end_words' not in g['raw'] and g['status'] == 'advisory_active'
    assert intervals(g)[0]['ended_by'] == "no longer on the authority's map at this fetch"


def test_san_mateo_a_beach_gone_from_the_posting_list_is_no_longer_listed_never_lifted():
    from ingest import ca_san_mateo_beaches as SM
    row = dict(station_id='example-beach', name='Example Beach', status='ADVISORY', cause=SM.CAUSE, section='Posted',
               update_precision='day')
    first = SM.build([row], '2026-11-27T00:00:00-08:00', None, {}, POLL, [])
    gone = SM.build([], '2026-11-28T00:00:00-08:00', None, {}, '2026-11-29T15:00:00Z', first)
    g = gone[0]
    assert g['raw']['_unlisted_since'] == '2026-11-29T15:00:00Z' and g['status'] == 'advisory_active'
    assert g['raw']['observation_end_basis'] == 'Our first read that no longer listed this station; the source gives no lifting time.'


# The county's map of December 24, 2026 (all 97 stations white) over the map advisories open on the site that day:
# SMB-2-4 and DPH10B (la-map-open-2026-12-26.json, the two records as the export of December 26 held them), and the
# red sewage closure DPH10 of la-closure-layer.kml. All three stay open; none ends at our read.
def test_the_white_map_of_december_24_keeps_the_open_advisories_open():
    from datetime import datetime, timedelta
    from build import status
    held = json.loads((FIX / 'la-map-open-2026-12-26.json').read_text())['records']
    rows, updated, closure = _closure_layer_first()
    dph10 = [r for r in closure if r['raw']['station_id'] == 'DPH10']
    white, dated = LA.parse_map((FIX / 'la-2026-12-24.kml').read_text())
    after = {r['raw']['station_id']: r for r in LA.combine([], white, dated, held + dph10, LATER)}
    now = datetime.fromisoformat(LATER.replace('Z', '+00:00'))
    for sid in ('SMB-2-4', 'DPH10B', 'DPH10'):
        r = after[sid]
        before = next(x for x in held + dph10 if x['raw']['station_id'] == sid)
        assert r['event_id'] == before['event_id'] and r['status'] == 'advisory_active' and r['ended_at'] is None
        assert '_unlisted_since' not in r['raw'] and r['raw']['_no_recent_samples_since'] == LATER
        assert r['raw']['_last_seen_in_source'] == before['raw']['_last_seen_in_source']
        ivs = status.event_intervals(r, 'CA', now, None, status.load_rules())
        confirmed = max(datetime.fromisoformat(t.replace('Z', '+00:00')) for t in
                        (r['raw']['_last_seen_in_source'], r['source_updated_at'] or r['raw']['_last_seen_in_source']))
        assert ivs and ivs[0]['end'] >= confirmed + timedelta(days=14) > now
        assert not any(iv.get('ended_by') for iv in ivs)
    assert after['DPH10']['event_type'] == 'beach_closure'


def _held_under_the_white_map():
    held = json.loads((FIX / 'la-map-open-2026-12-26.json').read_text())['records']
    rows, updated, closure = _closure_layer_first()
    dph10 = [r for r in closure if r['raw']['station_id'] == 'DPH10']
    white, dated = LA.parse_map((FIX / 'la-2026-12-24.kml').read_text())
    return held + dph10, {r['raw']['station_id']: r for r in LA.combine([], white, dated, held + dph10, LATER)}


@pytest.mark.parametrize('days', [20, 60])
def test_a_white_held_advisory_shows_its_end_not_confirmed_never_grey(days):
    from datetime import datetime, timedelta
    from build import status
    before, after = _held_under_the_white_map()
    for sid in ('SMB-2-4', 'DPH10B', 'DPH10'):
        r = after[sid]
        last = datetime.fromisoformat(r['raw']['_last_seen_in_source'].replace('Z', '+00:00'))
        ivs = status.event_intervals(r, 'CA', last + timedelta(days=days), None, status.load_rules())
        assert [iv['rule'] for iv in ivs][-1] == 'no_recent_samples'
        assert all(iv['rule'] != 'not_reconfirmed' and iv['color'] != 'grey' and not iv.get('ended_by') for iv in ivs)
        hold = ivs[-1]
        assert hold['color'] == 'unresolved' and hold['end'] is None and hold['start'] == ivs[0]['end']
        assert hold['label'] == ("Advisory in place, end not confirmed: the county's map shows no recent sample at "
                                 "this station since Dec. 24, 2026.")
        assert hold['rule_applied']['no_recent_samples_since'] == LATER
    # every other open advisory keeps its not_reconfirmed note: the same record before the white map
    r = next(x for x in before if x['raw']['station_id'] == 'DPH10B')
    last = datetime.fromisoformat(r['raw']['_last_seen_in_source'].replace('Z', '+00:00'))
    ivs = status.event_intervals(r, 'CA', last + timedelta(days=days), None, status.load_rules())
    assert [iv['rule'] for iv in ivs] == ['advisory_active', 'not_reconfirmed'] and ivs[1]['color'] == 'grey'


def test_a_white_held_advisory_says_so_in_its_detail():
    from export import detail as D
    before, after = _held_under_the_white_map()
    d = D.detail_of(after['SMB-2-4'])
    assert d['notes'] == "The county's map shows no recent sample at this station since Dec. 24, 2026."
    assert d['source_status'] == 'ADVISORY'
    assert 'notes' not in D.detail_of(next(x for x in before if x['raw']['station_id'] == 'SMB-2-4'))
    # Long Beach keeps its status definition as the note
    rows, updated = LB.parse((FIX / 'lb.html').read_text())
    rows[0].update(status='ADVISORY', cause='Bacterial levels', status_definition='Bacterial levels exceed standards')
    rec = C.snapshot(LB.SOURCE_ID, rows, updated, [], POLL, LB.URL, LB.AUTHORITY)[0]
    assert D.detail_of(rec)['notes'] == 'Bacterial levels exceed standards'


def test_the_hold_lasts_while_each_read_shows_no_recent_sample_and_a_station_gone_ends_as_no_longer_listed():
    from datetime import datetime, timedelta
    from build import status
    before, after = _held_under_the_white_map()
    white, dated = LA.parse_map((FIX / 'la-2026-12-24.kml').read_text())
    # still white at two later reads: held, the first read's date kept, the latest read noted
    later = LA.combine([], white, dated, list(after.values()), '2026-12-27T12:00:00Z')
    later = LA.combine([], white, dated, later, '2026-12-28T12:00:00Z')
    r = next(x for x in later if x['raw']['station_id'] == 'SMB-2-4')
    assert '_unlisted_since' not in r['raw'] and r['raw']['_no_recent_samples_since'] == LATER
    assert r['raw']['_no_recent_samples_last_seen'] == '2026-12-28T12:00:00Z'
    last = datetime.fromisoformat(r['raw']['_last_seen_in_source'].replace('Z', '+00:00'))
    ivs = status.event_intervals(r, 'CA', last + timedelta(days=20), None, status.load_rules())
    assert ivs[-1]['rule'] == 'no_recent_samples' and ivs[-1]['end'] is None
    assert ivs[-1]['rule_applied']['no_recent_samples_last_read'] == '2026-12-28T12:00:00Z'
    # gone from the map at the next read (here a map without SMB-2-4): no longer listed, in those words, no hold
    gone = LA.combine([], [x for x in white if x['station_id'] != 'SMB-2-4'], dated, later, '2026-12-29T12:00:00Z')
    g = next(x for x in gone if x['raw']['station_id'] == 'SMB-2-4')
    assert g['raw']['_unlisted_since'] == '2026-12-29T12:00:00Z' and g['status'] == 'advisory_active'
    assert g['raw']['observation_end_basis'] == 'Our first read that no longer listed this station; the source gives no lifting time.'
    ivs = status.event_intervals(g, 'CA', last + timedelta(days=20), None, status.load_rules())
    assert [iv['rule'] for iv in ivs] == ['advisory_active'] and ivs[0]['ended_by'] == "no longer on the authority's map at this fetch"
    # a complete map (snapshot with complete=True) ends it the same way
    rows = [x for x in white if x['station_id'] != 'SMB-2-4']
    full = C.snapshot(LA.SOURCE_ID, rows, dated, [x for x in later if x['raw'].get('station_id')], '2026-12-29T12:00:00Z',
                      LA.MAP, LA.AUTHORITY, complete=True)
    f = next(x for x in full if x['raw']['station_id'] == 'SMB-2-4')
    assert f['raw']['_unlisted_since'] == '2026-12-29T12:00:00Z'
    assert f['raw']['observation_end_basis'] == 'Our first read that no longer listed this station; the source gives no lifting time.'
    assert '_window_end_words' not in f['raw']
