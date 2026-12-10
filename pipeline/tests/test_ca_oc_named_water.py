"""Orange County's warnings listed under the harbour they name colour that water while the county lists them.

Built from the county's page as read on the runner on Dec. 10, 2026 (fixtures/ca_county_beaches/
oc_current_2026-12-10.html): "Huntington Harbour:" heads Huntington Harbour Channel and Coral Cay Beach, both posted on
12/9/2026, and Seal Beach's 14th Street warning stands alone. The export of 05:46Z placed both Huntington Harbour
warnings on huntington-harbour-ca (a bay) and showed no status: a beach advisory on a bay is drawn at its own point,
and the county gives none. No network."""
import copy
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from build import status as S
from common import DATA_DIR
from ingest import ca_oc_beaches as OC
from ingest.ca_county_beach_common import retain

PAGE = Path(__file__).parent / 'fixtures' / 'ca_county_beaches' / 'oc_current_2026-12-10.html'
READ = '2026-12-10T04:35:11Z'                      # the read behind the 05:46Z export
STATUS_NOW = datetime(2026, 12, 10, 5, 18, 54, tzinfo=UTC)
SLUG = 'huntington-harbour-ca'
CHANNEL = 'ca-ocbeachinfo:current-36432899a44ec191a0dba77a'
CORAL_CAY = 'ca-ocbeachinfo:current-5ed26c7a25893ff23b6a42c7'
SEAL_BEACH = 'ca-ocbeachinfo:current-9d98fe4f1fff6f5725cf0235'


def _records(page, at, previous=()):
    """What one read of the page writes (ingest/ca_oc_beaches.py main: the read, then retain)."""
    return retain(OC.current_records(OC.parse_current(page), at), list(previous), at, scope={'current'})


def _harbour():
    """The water record as data/waters-ca.json holds it; no outline, so its point is its box's centre."""
    ws = json.loads((DATA_DIR / 'waters-ca.json').read_text())
    ws = ws.get('waters', ws) if isinstance(ws, dict) else ws
    w = next(x for x in (ws.values() if isinstance(ws, dict) else ws) if x['slug'] == SLUG)
    return {SLUG: {k: v for k, v in w.items() if k != 'geometry'}}


def _build(tmp_path, monkeypatch, recs, now):
    S._GEOM_CACHE.clear()
    S._REACH_WATERS.clear()
    monkeypatch.setattr(S, 'OBL_WATER_DIR', tmp_path / 'no-outlines-here')
    ev_dir = tmp_path / 'events'
    ev_dir.mkdir(exist_ok=True)
    (ev_dir / 'ca-ocbeachinfo.json').write_text(json.dumps(
        {'source_id': 'ca-ocbeachinfo', 'ok': True, 'fetched_at': recs[0]['fetched_at'],
         'last_ok_at': recs[0]['fetched_at'], 'meta': {}, 'records': recs}))
    rules = copy.deepcopy(S.load_rules())
    rules['live_states'] = sorted(set(rules['live_states']) | {'CA'})
    st, _ = S.build(now=now, write=False, events_dir=ev_dir, waters=_harbour(), outfalls=[], registry={}, reaches={},
                    flows=({}, {}), rules=rules, placement_cache=False)
    return st


def _points(st, eid):
    return [p for p in st['advisory_points'] if p['event_id'] == eid]


def test_the_county_names_the_harbour_and_not_a_city():
    recs = {r['event_id']: r for r in _records(PAGE.read_text(), READ)}
    assert set(recs) == {CHANNEL, CORAL_CAY, SEAL_BEACH}
    for eid in (CHANNEL, CORAL_CAY):
        raw = recs[eid]['raw']
        assert raw['area'] == 'Huntington Harbour' and raw['advisory_extent'] == 'named_water'
        assert raw['advisory_extent_basis'] == ('The county lists this notice under Huntington Harbour, the water it '
                                                'names. The notice gives no point.')
    seal = recs[SEAL_BEACH]['raw']
    assert seal['area'] == 'Seal Beach' and 'advisory_extent' not in seal     # a city, not a water
    # the earlier page's advisory at a creek mouth names a city too; a list headed by a bay names the bay
    old = OC.current_records(OC.parse_current((PAGE.parent / 'oc_current.html').read_text()), READ)
    assert [(r['raw']['area'], r['raw'].get('advisory_extent')) for r in old] == [('Laguna Beach', None)]
    bay = OC.parse_current(PAGE.read_text().replace('Huntington Harbour:</a>', 'Newport Bay:</a>'))
    assert {r['raw'].get('advisory_extent') for r in OC.current_records(bay[1:], READ)} == {'named_water'}


def test_a_listed_warning_colours_the_harbour_red_with_its_marker(tmp_path, monkeypatch):
    recs = _records(PAGE.read_text(), READ)
    st = _build(tmp_path, monkeypatch, recs, STATUS_NOW)
    w = st['waters'][SLUG]
    assert w['status'] == 'red' and w['status_by_category']['beach'] == 'red'
    reasons = {r['event_id']: r for r in w['reasons']}
    assert set(reasons) == {CHANNEL, CORAL_CAY}
    for eid in (CHANNEL, CORAL_CAY):
        r = reasons[eid]
        assert (r['status'], r['rule'], r['category']) == ('red', 'advisory_active', 'beach')
        assert r['red_rule']['rule'] == 'red.authority_advisory'
        # from the posted day, Pacific time, to 14 days after the read that listed it (the next read moves it on)
        assert (r['from'], r['until']) == ('2026-12-09T08:00:00Z', '2026-12-24T04:35:11Z')
        pts = _points(st, eid)
        assert len(pts) == 1 and pts[0]['status'] == 'red' and pts[0]['water_slugs'] == [SLUG]
        assert pts[0]['point_basis'] == S.NAMED_RECORD_POINT_SOURCES['ca-ocbeachinfo']
        assert pts[0]['why'] == S.RECORD_POINT_WHY
        assert st['placements'][eid]['record_point']['basis'] == pts[0]['point_basis']
    # the box's centre of the water record
    b = _harbour()[SLUG]['bbox']
    assert (pts[0]['lat'], pts[0]['lon']) == (round((b[1] + b[3]) / 2, 5), round((b[0] + b[2]) / 2, 5))
    # Seal Beach's warning names no water record: no colour; since 2026-12-10 its marker is at the county's own 14th
    # Street station in Beach Watch's list, for no water (build/site_points.py)
    assert st['placements'][SEAL_BEACH]['water_slugs'] == []
    assert [(p['lat'], p['lon'], p['water_slugs']) for p in _points(st, SEAL_BEACH)] == [(33.73664, -118.10214, [])]


def test_without_the_named_water_mark_the_harbour_stays_grey(tmp_path, monkeypatch):
    """The defect as exported at 05:46Z: the same records without the mark set nothing."""
    recs = _records(PAGE.read_text(), READ)
    for r in recs:
        r['raw'].pop('advisory_extent', None)
    st = _build(tmp_path, monkeypatch, recs, STATUS_NOW)
    assert st['waters'][SLUG]['status'] == 'grey' and st['waters'][SLUG]['reasons'] == []
    assert [p for p in st['advisory_points'] if p['event_id'] in (CHANNEL, CORAL_CAY)] == []


def test_a_warning_the_county_no_longer_lists_ends_14_days_after_the_last_read_that_listed_it(tmp_path, monkeypatch):
    """unresolved.source_outage (owner, 2026-11-16): a later successful read that no longer shows the advisory takes
    it off the map 14 days after the last read that showed it; disappearance is never the county's end."""
    page = PAGE.read_text()
    first = _records(page, READ)
    li = page.index('<li><span style="color: #0000ff;"><strong><a style="color: #0000ff;" '
                    'href="https://ocbeachinfo.com/huntington/"> Coral Cay Beach')
    dropped = page[:li] + page[page.index('</li>', li) + len('</li>'):]
    later = '2026-12-11T04:35:11Z'
    recs = _records(dropped, later, first)
    by = {r['event_id']: r for r in recs}
    assert by[CORAL_CAY]['raw']['_missing_from_source_since'] == later
    assert by[CORAL_CAY]['raw']['_last_seen_in_source'] == READ and by[CORAL_CAY]['ended_at'] is None
    assert '_missing_from_source_since' not in by[CHANNEL]['raw']

    # a day after it left the list: still the county's warning, red to 14 days after the last read that listed it
    st = _build(tmp_path, monkeypatch, recs, datetime(2026, 12, 11, 5, tzinfo=UTC))
    reasons = {r['event_id']: r for r in st['waters'][SLUG]['reasons']}
    assert reasons[CORAL_CAY]['status'] == 'red' and reasons[CORAL_CAY]['until'] == '2026-12-24T04:35:11Z'
    assert reasons[CHANNEL]['until'] == '2026-12-25T04:35:11Z'

    # past those 14 days: Coral Cay leaves the map; the channel, still listed, keeps the harbour red
    st = _build(tmp_path, monkeypatch, recs, datetime(2026, 12, 24, 5, 35, 11, tzinfo=UTC))
    w = st['waters'][SLUG]
    assert w['status'] == 'red'
    assert {r['event_id'] for r in w['reasons'] if r['status'] == 'red'} == {CHANNEL}
    coral = [p for p in _points(st, CORAL_CAY)]
    assert all(p['status'] != 'red' for p in coral)
    ivs = S.event_intervals(by[CORAL_CAY], 'CA', datetime(2026, 12, 24, 5, 35, 11, tzinfo=UTC))
    assert [(iv['rule'], iv['color']) for iv in ivs] == [('advisory_active', 'red'), ('not_reconfirmed', 'grey')]
    assert ivs[0]['end'] == datetime(2026, 12, 24, 4, 35, 11, tzinfo=UTC) == ivs[1]['start']


@pytest.mark.parametrize('extent', ['named_water', None])
@pytest.mark.parametrize('site', [True, False])
def test_a_county_notice_on_a_creek_is_never_the_creek_s_colour(tmp_path, monkeypatch, extent, site):
    """Reaches, not whole rivers: even a notice marked as naming its water stays a point on a stream, and with no
    point of its own it gets no marker on the creek (the county's Aliso Creek advisory is for the ocean at its mouth).
    Since 2026-12-10 its marker is the county's Aliso Creek Mouth station (build/site_points.py), for no water; without
    that entry it has none."""
    from build import site_points as SP
    if not site:
        monkeypatch.setitem(SP.SITE_POINTS, 'ca-ocbeachinfo', [])
    rec = OC.current_records(OC.parse_current((PAGE.parent / 'oc_current.html').read_text()), READ)[0]
    if extent:
        rec['raw']['advisory_extent'] = extent
    S._GEOM_CACHE.clear()
    monkeypatch.setattr(S, 'OBL_WATER_DIR', tmp_path / 'no-outlines-here')
    creek = {'aliso-creek-ca': {'slug': 'aliso-creek-ca', 'name': 'Aliso Creek', 'kind': 'stream', 'state': 'CA',
                                'bbox': [-117.75, 33.50, -117.65, 33.65], 'towns': ['Laguna Beach']}}
    ev_dir = tmp_path / 'events'
    ev_dir.mkdir(exist_ok=True)
    (ev_dir / 'ca-ocbeachinfo.json').write_text(json.dumps(
        {'source_id': 'ca-ocbeachinfo', 'ok': True, 'last_ok_at': READ, 'meta': {}, 'records': [rec]}))
    rules = copy.deepcopy(S.load_rules())
    st, _ = S.build(now=datetime(2026, 11, 26, tzinfo=UTC), write=False, events_dir=ev_dir, waters=creek, outfalls=[],
                    registry={}, reaches={}, flows=({}, {}), rules=rules, placement_cache=False)
    assert st['placements'][rec['event_id']]['water_slugs'] == ['aliso-creek-ca']
    assert st['waters']['aliso-creek-ca']['status'] == 'grey'
    pts = [(p['lat'], p['lon'], p['water_slugs']) for p in _points(st, rec['event_id'])]
    assert pts == ([(33.51051, -117.75286, [])] if site else [])


def _waters(*slugs):
    ws = json.loads((DATA_DIR / 'waters-ca.json').read_text())
    ws = ws.get('waters', ws) if isinstance(ws, dict) else ws
    return {w['slug']: {k: v for k, v in w.items() if k != 'geometry'}
            for w in (ws.values() if isinstance(ws, dict) else ws) if w['slug'] in slugs}


def test_a_warning_under_newport_bay_colours_newport_bay(tmp_path, monkeypatch):
    page = PAGE.read_text().replace('Huntington Harbour:</a>', 'Newport Bay:</a>')
    recs = [r for r in _records(page, READ) if r['raw'].get('area') == 'Newport Bay']
    assert recs and {r['raw'].get('advisory_extent') for r in recs} == {'named_water'}
    monkeypatch.setattr(sys.modules[__name__], '_harbour', lambda: _waters('newport-bay-ca'))
    st = _build(tmp_path, monkeypatch, recs, STATUS_NOW)
    assert st['waters']['newport-bay-ca']['status'] == 'red'
    assert all(_points(st, r['event_id']) for r in recs)
