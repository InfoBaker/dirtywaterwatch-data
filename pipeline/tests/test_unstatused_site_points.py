"""Active advisories placed on a water that coloured nothing and drew no marker (found 2026-12-10).

An advisory on a bay, a river, a lake of 50 km2 or more, or for part of a water, is drawn only at its own point; these
records give none. build/site_points.py gives the places they name a cited point (Beach Watch's station list, USGS GNIS,
Wyoming Game and Fish's access points, OpenStreetMap), and the status build draws the marker there, never a colour.
Dana Point Harbor gets the county's named-water colour through an alias and a cited hand point on its water record.

Built from the records as the live site published them (fixtures/unstatused/live-records-2026-12-10.json, export of
2026-12-10 07:26Z) and Orange County's page as read on the runner (fixtures/ca_county_beaches/). The site leaves out
raw fields that start with an underscore; the confirmation each ingester writes at a read that still lists the
advisory (raw._last_seen_in_source, the read time) is put back here as the ingester writes it. No network."""
import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from build import site_points as SP
from build import status as S
from ingest import ca_oc_beaches as OC
from ingest.ca_county_beach_common import retain

FIX = Path(__file__).parent / 'fixtures'
LIVE = FIX / 'unstatused' / 'live-records-2026-12-10.json'
OC_PAGE = FIX / 'ca_county_beaches' / 'oc_current_2026-12-10.html'
OC_READ = '2026-12-10T04:35:11Z'
NOW = datetime(2026, 12, 10, 7, 26, tzinfo=UTC)          # the export behind the live pages
_ALL = None


def _all_waters():
    global _ALL
    if _ALL is None:
        _ALL = S.load_waters()
    return _ALL


def _records(*prefixes):
    recs = json.loads(LIVE.read_text())['records']
    out = []
    for r in recs:
        if prefixes and not any(r['event_id'].startswith(p) for p in prefixes):
            continue
        r = copy.deepcopy(r)
        raw = r['raw']
        # still listed at the read behind the export: Wyoming's standing rows ("standing_basis"), Nevada's list (read
        # 2026-12-10: the three coves are listed), Long Beach's station table (its last read of the status)
        if raw.get('standing_basis') or r['source_id'] in ('nv-ose-hab-reports', 'ca-long-beach-water-quality'):
            raw['_last_seen_in_source'] = r['fetched_at']
        out.append(r)
    return out


def _waters(slugs):
    """The water records as data/waters-*.json hold them (aliases and hand points applied), without outlines."""
    W = _all_waters()
    return {s: {k: v for k, v in W[s].items() if k != 'geometry'} for s in slugs}


def _build(tmp_path, monkeypatch, recs, now, slugs=None, read_at=None):
    S._GEOM_CACHE.clear()
    S._REACH_WATERS.clear()
    monkeypatch.setattr(S, 'OBL_WATER_DIR', tmp_path / 'no-outlines-here')
    ev_dir = tmp_path / 'events'
    ev_dir.mkdir(exist_ok=True)
    for f in ev_dir.glob('*.json'):
        f.unlink()
    by = {}
    for r in recs:
        by.setdefault(r['source_id'], []).append(r)
    for src, rs in by.items():
        at = read_at or max(r['fetched_at'] for r in rs)       # the source's last good read
        (ev_dir / f'{src}.json').write_text(json.dumps(
            {'source_id': src, 'ok': True, 'fetched_at': at, 'last_ok_at': at, 'meta': {}, 'records': rs}))
    waters = slugs if isinstance(slugs, dict) else _waters(
        set(slugs or ()) | {s for r in recs for s in r.get('water_slugs') or []})
    rules = copy.deepcopy(S.load_rules())
    rules['live_states'] = sorted(set(rules['live_states']) | {S.event_state(r) for r in recs})
    st, _ = S.build(now=now, write=False, events_dir=ev_dir, waters=waters, outfalls=[], registry={}, reaches={},
                    flows=({}, {}), rules=rules, placement_cache=False)
    return st


def _points(st, eid):
    return [p for p in st['advisory_points'] if p['event_id'] == eid]


def _one(st, eid):
    pts = _points(st, eid)
    assert len(pts) == 1, pts
    return pts[0]


# ---------------------------------------------------------------- Long Beach: the city's station, Beach Watch's point

B14 = 'ca-long-beach-water-quality:map-B-14-7f9b1b58a8a06d17'


def test_long_beach_alamitos_bay_shore_float_gets_its_station_marker(tmp_path, monkeypatch):
    rec = _records(B14)[0]
    assert rec['event_type'] == 'rain_advisory' and rec['lat'] is None and rec['water_slugs'] == ['alamitos-bay-ca']
    st = _build(tmp_path, monkeypatch, [rec], NOW)
    p = _one(st, B14)
    assert (p['lat'], p['lon']) == (33.75447, -118.13204)            # Beach Watch's B-14, as the city entered it
    assert p['water_slugs'] == ['alamitos-bay-ca'] and p['status'] == 'yellow' and p['category'] == 'beach'
    assert p['point_basis'] == SP.BEACH_WATCH.format(agency=SP.LB_AGENCY, sid='B-14', name='Alamitos-Bay shore Float', beach='')
    assert p['why'] == S.SITE_POINT_WHY.format(basis=p['point_basis'])
    assert st['placements'][B14]['site_point']['lat'] == 33.75447
    assert st['waters']['alamitos-bay-ca']['status'] == 'grey'      # a station's advisory: the bay is not filled
    # the record keeps the fields as the city wrote them
    assert rec['lat'] is None and rec['lon'] is None


def test_without_a_site_point_the_station_shows_nothing(tmp_path, monkeypatch):
    """The defect as exported at 07:26Z: no point, a bay, nothing drawn."""
    monkeypatch.setitem(SP.SITE_POINTS, 'ca-long-beach-water-quality', [])
    st = _build(tmp_path, monkeypatch, _records(B14), NOW)
    assert _points(st, B14) == [] and st['waters']['alamitos-bay-ca']['status'] == 'grey'


def test_an_unplaced_long_beach_station_is_shown_and_a_renamed_one_is_not(tmp_path, monkeypatch):
    rec = _records(B14)[0]
    five = copy.deepcopy(rec)
    five.update(event_id='ca-long-beach-water-quality:map-B-5-test', source_record_id='map-B-5-test',
                outfall_name='5th Place-Beach', waterbody_text='5th Place-Beach', water_slugs=[])
    five['raw'].update(station_id='B-5', row={**five['raw']['row'], 'station_id': 'B-5', 'name': '5th Place-Beach'})
    lagoon = copy.deepcopy(five)
    lagoon.update(event_id='ca-long-beach-water-quality:map-B-24-test', source_record_id='map-B-24-test',
                  outfall_name='Colorado Lagoon-West', waterbody_text='Colorado Lagoon-West')
    lagoon['raw'].update(station_id='B-24', row={**lagoon['raw']['row'], 'station_id': 'B-24',
                                                 'name': 'Colorado Lagoon-West'})
    st = _build(tmp_path, monkeypatch, [five, lagoon], NOW, slugs={'alamitos-bay-ca': _waters(['alamitos-bay-ca'])[
        'alamitos-bay-ca']})
    assert st['placements'][five['event_id']]['water_slugs'] == []
    p = _one(st, five['event_id'])
    assert (p['lat'], p['lon'], p['water_slugs'], p['status']) == (33.76393, -118.17843, [], 'yellow')
    # Beach Watch calls B-24 "Colorado Lagoon-South": not the city's station by name, so no point is taken
    assert _points(st, lagoon['event_id']) == []


# ---------------------------------------------------------------- Wyoming: Boysen State Park's sites, Granite's causeway

WIND = 'wy-deq-hcb-bulletins:wind-river:'


def test_wind_river_advisories_are_markers_at_the_park_s_sites_never_the_river(tmp_path, monkeypatch):
    recs = _records(WIND)
    st = _build(tmp_path, monkeypatch, recs, NOW)
    at = {'lower-campground': (43.44095, -108.17259), 'upper-campground': (43.43144, -108.17875),
          'below-dam': (43.42237, -108.1791)}
    standing = [r for r in recs if r['raw'].get('standing_basis')]
    assert len(standing) == 6
    for r in recs:
        p = _one(st, r['event_id'])
        assert (p['lat'], p['lon']) == at[r['raw']['row_key'].split(':')[1]]
        assert p['water_slugs'] == ['wind-river-wy'] and p['why'] == S.SITE_POINT_WHY.format(basis=p['point_basis'])
        assert p['status'] == ('red' if r in standing else 'grey')
    assert 'Wyoming Game and Fish' in _one(st, WIND + 'below-dam:toxin:2026-09-04')['point_basis']
    # the toxin row the 10-16 reissue replaced: red from its issue to the bulletin that dropped it, kept for the history
    old = _one(st, WIND + 'lower-campground:toxin:2026-10-14')
    assert [(i[2], i[3]) for i in old['intervals']][0] == ('red', 'advisory_active')
    assert old['until'] == '2026-10-16T19:16:31Z'
    # reaches, not whole rivers: the river is never coloured by a site's advisory
    w = st['waters']['wind-river-wy']
    assert w['status'] == 'grey' and not [x for x in w['reasons'] if x['status'] != 'grey']


def test_a_wind_river_row_the_bulletins_drop_ends_at_that_bulletin(tmp_path, monkeypatch):
    """A later bulletin table no longer lists it: the ingester ends it at that bulletin (a poll bound), and the colour
    stops there, or 14 days after the last read that listed it if the drop is seen later (ingest/wy_deq_hcb_bulletins.py
    and status.event_intervals, lessons item 2). The marker stays for the history, grey."""
    r = _records(WIND + 'lower-campground:toxin:2026-10-16')[0]
    dropped = '2026-12-15T20:00:00Z'
    r['ended_at'] = dropped
    r['raw'].update(ended_at_precision='poll', _unlisted_since=dropped, _ages_after_confirmation=True)
    r['raw'].pop('standing_basis')
    st = _build(tmp_path, monkeypatch, [r], datetime(2026, 12, 15, 19, tzinfo=UTC), read_at=dropped)
    assert _one(st, r['event_id'])['status'] == 'red'
    st = _build(tmp_path, monkeypatch, [r], datetime(2026, 12, 15, 21, tzinfo=UTC), read_at=dropped)
    p = _one(st, r['event_id'])
    assert p['status'] == 'grey' and p['until'] == dropped
    # seen late (a drop read in February): the colour still stops 14 days after the read of Dec. 10 that listed it
    late = '2027-02-01T20:00:00Z'
    r['ended_at'], r['raw']['_unlisted_since'] = late, late
    st = _build(tmp_path, monkeypatch, [r], datetime(2026, 12, 30, tzinfo=UTC), read_at='2026-12-29T00:00:00Z')
    p = _one(st, r['event_id'])
    assert p['status'] == 'grey' and p['until'] == '2026-12-24T07:10:07Z'


def test_boysen_campgrounds_with_a_public_point_are_marked_and_the_others_stay_listed(tmp_path, monkeypatch):
    recs = _records('wy-deq-hcb-bulletins:boysen-reservoir:', 'wy-deq-hcb-bulletins:pathfinder-reservoir:')
    st = _build(tmp_path, monkeypatch, recs, NOW)
    tam = _one(st, 'wy-deq-hcb-bulletins:boysen-reservoir:tamarask-campground:toxin:2026-08-18')
    tough = _one(st, 'wy-deq-hcb-bulletins:boysen-reservoir:tough-creek-campground:toxin:2026-08-18')
    assert (tam['lat'], tam['lon'], tam['status']) == (43.39207, -108.16026, 'red')
    assert (tough['lat'], tough['lon'], tough['status']) == (43.328, -108.14831, 'red')
    assert 'OpenStreetMap way 246554990' in tam['point_basis']
    # no public source names Brannon Campground or Diabase Marina: listed with their reservoirs, as before
    for eid in ('wy-deq-hcb-bulletins:boysen-reservoir:brannon-campground:toxin:2026-10-16',
                'wy-deq-hcb-bulletins:pathfinder-reservoir:diabase-marina:toxin:2026-10-14'):
        assert _points(st, eid) == [] and 'site_point' not in st['placements'][eid]
    # a toxin row at a site never colours a reservoir of 50 km2 or more (the bloom rows colour it)
    assert st['waters']['boysen-reservoir-wy']['status'] == 'grey'


def test_granite_s_west_causeway_is_marked_and_the_reservoir_is_not_coloured(tmp_path, monkeypatch):
    rec = _records('wy-deq-hcb-bulletins:granite-reservoir-west-causeway:')[0]
    assert rec['raw']['advisory_extent'] == 'part_of_water'
    st = _build(tmp_path, monkeypatch, [rec], NOW)
    p = _one(st, rec['event_id'])
    assert (p['lat'], p['lon'], p['status']) == (41.17699, -105.24541, 'red')
    assert p['water_slugs'] == ['granite-springs-reservoir-wy'] and 'Curt Gowdy' in p['point_basis']
    # part of a water: a marker only, whatever the water's size (review 2026-11-14 P1-3; listed-only call 2026-11-16)
    assert st['waters']['granite-springs-reservoir-wy']['status'] == 'grey'


# ---------------------------------------------------------------- Nevada: Lake Mohave's coves, GNIS points

def test_lake_mohave_s_coves_are_marked_at_their_gnis_points(tmp_path, monkeypatch):
    recs = _records('nv-ose-hab-reports:lake-mohave--')
    st = _build(tmp_path, monkeypatch, recs, NOW)
    want = {'placer-cove': (35.70555, -114.70665, '863704'), 'eagle-wash': (35.70777, -114.70804, '840252'),
            'cottonwood-cove': (35.4925, -114.68332, '839736')}
    for r in recs:
        p = _one(st, r['event_id'])
        lat, lon, gnis = want[r['raw']['water_key'].split('--')[1]]
        assert (p['lat'], p['lon'], p['status'], p['water_slugs']) == (lat, lon, 'red', ['lake-mohave-nv'])
        assert f'GNIS feature {gnis}' in p['point_basis']
    assert st['waters']['lake-mohave-nv']['status'] == 'grey'      # parts never colour the lake (its own record does)


# ---------------------------------------------------------------- Orange County: Seal Beach, Aliso Creek, Dana Point

def _oc(page, at, previous=()):
    return retain(OC.current_records(OC.parse_current(page), at), list(previous), at, scope={'current'})


def test_seal_beach_14th_street_gets_the_county_s_station_point(tmp_path, monkeypatch):
    seal = next(r for r in _oc(OC_PAGE.read_text(), OC_READ) if r['raw'].get('area') == 'Seal Beach')
    st = _build(tmp_path, monkeypatch, [seal], NOW, slugs={})
    assert st['placements'][seal['event_id']]['water_slugs'] == []
    p = _one(st, seal['event_id'])
    assert (p['lat'], p['lon'], p['water_slugs'], p['status']) == (33.73664, -118.10214, [], 'red')
    assert 'OSB04' in p['point_basis'] and 'Orange County Environmental Health Division' in p['point_basis']


def test_aliso_creek_mouth_is_marked_on_the_beach_never_the_creek(tmp_path, monkeypatch):
    """The live record (posted 11/25, no longer listed): its marker is the county's own Aliso Creek Mouth station,
    for no water; the creek it is placed on by name is never coloured or marked."""
    rec = _records('ca-ocbeachinfo:current-3e53faa34ae3a35a78594594')[0]
    assert rec['water_slugs'] == ['aliso-creek-ca'] and 'area' not in rec['raw']     # read before raw.area existed
    st = _build(tmp_path, monkeypatch, [rec], datetime(2026, 11, 26, tzinfo=UTC))
    p = _one(st, rec['event_id'])
    assert (p['lat'], p['lon'], p['water_slugs'], p['status']) == (33.51051, -117.75286, [], 'red')
    assert 'C1' in p['point_basis'] and 'Aliso Creek Mouth' in p['point_basis']
    assert st['waters']['aliso-creek-ca']['status'] == 'grey'


def _dana_page():
    """The county's page of 2026-12-10 with its harbour list headed by Dana Point Harbor (the county's name for the
    harbour, as Huntington Harbour is headed) and one beach under it. Synthetic: no Dana Point notice is listed today;
    the page address is assumed."""
    page = OC_PAGE.read_text()
    start = page.index('<p><span style="color: #0000ff;"><strong><a style="color: #0000ff;" '
                       'href="https://ocbeachinfo.com/huntington/">Huntington Harbour:</a>')
    end = page.index('</ul>', start) + len('</ul>')
    block = ('<p><span style="color: #0000ff;"><strong><a style="color: #0000ff;" '
             'href="https://ocbeachinfo.com/dana-point/">Dana Point Harbor:</a></strong></span></p>\n<ul>\n'
             '<li><span style="color: #0000ff;"><strong><a style="color: #0000ff;" '
             'href="https://ocbeachinfo.com/dana-point/"> Baby Beach (posted on 12/9/2026)</a></strong></span></li>\n'
             '</ul>')
    return page[:start] + block + page[end:]


def test_a_dana_point_harbor_warning_colours_dana_harbor_with_its_marker(tmp_path, monkeypatch):
    recs = [r for r in _oc(_dana_page(), OC_READ) if r['raw'].get('area') == 'Dana Point Harbor']
    assert len(recs) == 1 and recs[0]['raw']['advisory_extent'] == 'named_water'
    eid = recs[0]['event_id']
    W = _all_waters()
    assert 'Dana Point Harbor' in W['dana-harbor-ca']['aliases']                     # data/water-aliases.json
    st = _build(tmp_path, monkeypatch, recs, NOW, slugs=['dana-harbor-ca', 'huntington-harbour-ca'])
    assert st['placements'][eid]['water_slugs'] == ['dana-harbor-ca']
    w = st['waters']['dana-harbor-ca']
    assert w['status'] == 'red' and w['status_by_category']['beach'] == 'red'
    r = next(x for x in w['reasons'] if x['event_id'] == eid)
    assert (r['rule'], r['from'], r['until']) == ('advisory_active', '2026-12-09T08:00:00Z', '2026-12-24T04:35:11Z')
    p = _one(st, eid)
    # the water record's hand point (OpenStreetMap's West Basin of the harbour): it has no outline or box
    assert (p['lat'], p['lon'], p['water_slugs'], p['status']) == (33.46031, -117.70172, ['dana-harbor-ca'], 'red')
    # the county's basis and the hand point's own citation (Luna 2026-12-10: the OpenStreetMap node was dropped)
    assert p['point_basis'] == (S.NAMED_RECORD_POINT_SOURCES['ca-ocbeachinfo'] + '; the point: '
                                + W['dana-harbor-ca']['hand_point']['basis']) and p['why'] == S.RECORD_POINT_WHY
    assert 'OpenStreetMap' in p['point_basis'] and 'node 358829720' in p['point_basis']
    assert (st['waters'].get('huntington-harbour-ca') or {}).get('status', 'grey') == 'grey'    # never the other harbour

    # the county stops listing it: red to 14 days after the last read that listed it, then grey
    later = '2026-12-11T04:35:11Z'
    gone = _oc(OC_PAGE.read_text().replace('Huntington Harbour:</a>', 'Huntington Harbour:</a>'), later, recs)
    gone = [x for x in gone if x['event_id'] == eid]
    assert gone[0]['raw']['_missing_from_source_since'] == later
    st = _build(tmp_path, monkeypatch, gone, datetime(2026, 12, 24, 5, 35, 11, tzinfo=UTC),
                slugs=['dana-harbor-ca'], read_at='2026-12-24T04:35:11Z')     # the county's page read daily
    assert st['waters']['dana-harbor-ca']['status'] == 'grey'
    assert _one(st, eid)['status'] == 'grey'


def test_dana_harbor_s_hand_point_is_its_record_point_only_without_an_outline_or_box():
    W = _waters(['dana-harbor-ca'])
    assert W['dana-harbor-ca'].get('bbox') is None
    lat, lon, basis = S.record_point('dana-harbor-ca', W)
    assert (lat, lon) == (33.46031, -117.70172) and 'OpenStreetMap' in basis and '358829720' in basis
    boxed = {'x': {'slug': 'x', 'bbox': [-117.71, 33.45, -117.69, 33.47], 'hand_point': {'lat': 1, 'lon': 2}}}
    assert S.record_point('x', boxed)[2] == "the centre of the water record's box"


# ---------------------------------------------------------------- the two that were not placement gaps

def test_mothers_beach_press_5284_coloured_marina_del_rey_in_its_own_weeks(tmp_path, monkeypatch):
    """Not a gap: Marina del Rey is a 1.5 km2 lake record and the warning coloured it whole from Mar 25, 2026 to 14 days
    after the last notice that listed it (Mar 31); that is before the 90-day history, so it is in no index today."""
    rec = _records('ca-lacounty-beach:press-5284-')[0]
    st = _build(tmp_path, monkeypatch, [rec], datetime(2026, 4, 1, tzinfo=UTC))
    w = st['waters']['marina-del-rey-ca']
    r = next(x for x in w['reasons'] if x['event_id'] == rec['event_id'])
    assert (w['status'], r['from'], r['until']) == ('red', '2026-03-25T07:00:00Z', '2026-04-14T07:00:00Z')
    st = _build(tmp_path, monkeypatch, [rec], NOW)
    assert st['waters']['marina-del-rey-ca']['status'] == 'grey'


def test_blue_mesa_s_iola_basin_notice_coloured_the_reservoir_until_it_aged_out(tmp_path, monkeypatch):
    """Not a gap: Blue Mesa (34.6 km2) is coloured whole by the Park Service's release of Aug 13 for 14 days; no later
    release confirms it, so it is grey from Aug 27, before the 90-day history began."""
    rec = _records('co-official-notices:blue-mesa-iola-basin-')[0]
    st = _build(tmp_path, monkeypatch, [rec], datetime(2026, 8, 20, tzinfo=UTC))
    w = st['waters']['blue-mesa-reservoir-co']
    assert w['status'] == 'red' and _points(st, rec['event_id']) == []
    assert next(x for x in w['reasons'] if x['event_id'] == rec['event_id'])['until'] == '2026-08-27T06:00:00Z'
    st = _build(tmp_path, monkeypatch, [rec], NOW)
    assert st['waters']['blue-mesa-reservoir-co']['status'] == 'grey'


# ---------------------------------------------------------------- the table itself

def test_a_site_point_far_from_the_water_it_is_placed_on_is_not_drawn(tmp_path, monkeypatch):
    rec = _records(WIND + 'lower-campground:toxin:2026-10-16')[0]
    rec['water_slugs'] = ['elsewhere-river-wy']
    far = {'elsewhere-river-wy': {'slug': 'elsewhere-river-wy', 'name': 'Wind River', 'kind': 'river', 'state': 'WY',
                                  'bbox': [-110.5, 42.0, -110.3, 42.2]}}
    st = _build(tmp_path, monkeypatch, [rec], NOW, slugs=far)
    assert _points(st, rec['event_id']) == []
    assert st['placements'][rec['event_id']]['site_point_aside'] == S.SITE_POINT_FAR


@pytest.mark.parametrize('src', sorted(SP.SITE_POINTS))
def test_every_site_point_is_cited_and_lies_by_its_water(src):
    W = _all_waters()
    near = {'wy-deq-hcb-bulletins': {'Wind River': 'wind-river-wy', 'Boysen Reservoir': 'boysen-reservoir-wy',
                                     'Granite Reservoir': 'granite-springs-reservoir-wy'},
            'nv-ose-hab-reports': {'Lake Mohave': 'lake-mohave-nv'}}.get(src, {})
    for e in SP.SITE_POINTS[src]:
        assert isinstance(e['lat'], float) and isinstance(e['lon'], float) and 24 < e['lat'] < 50 < -e['lon'] < 125
        assert e['basis'] and e['basis'][0].isalpha() and ('match' in e or 'contains' in e)
        slug = near.get(e['match'].get('water'))
        if slug:
            assert S.site_point_near(e, slug, {slug: {k: v for k, v in W[slug].items() if k != 'geometry'}}), e


def test_wyoming_s_part_note_says_the_map_marks_a_place_a_public_source_names():
    """The ingester's note for a part of a water: marked where a public source names the place (Granite's West
    Causeway), "not known" where none does (an invented part)."""
    from ingest import wy_deq_hcb_bulletins as W
    from tests.test_ingest_wy import S1, feed, new
    rows = [("Granite Reservoir: West Causeway", "West Causeway", "Bloom", "9/30/2026"),
            ("Example Reservoir: East Arm", "East Arm", "Bloom", "9/30/2026")]
    recs, *_ = W.build(feed(new("b1", S1, rows)), "2026-10-01T12:00:00Z", [])
    notes = {r["raw"]["water"]: r["raw"]["placement_note"] for r in recs}
    assert notes["Granite Reservoir"] == ("the advisory is for West Causeway, a part of Granite Reservoir; the "
                                          "bulletin gives no point for it, so the map marks the place as a public "
                                          "source locates it and does not color the whole water")
    assert notes["Example Reservoir"].endswith("its place on the map is not known")


def test_the_site_point_guard_measures_metres_not_degrees():
    """Luna 2026-12-10 P2: the 1 km guard compared degree distances with a 1/cos pad; a point 1.2 km north of a line at
    43.4 degrees, or 0.8 km off a box's corner in each direction (1.13 km), passed."""
    from shapely.geometry import LineString, mapping
    S._GEOM_CACHE.pop('test-line-wy', None)
    lat0, lon0 = 43.4, -108.17259
    line = {'slug': 'test-line-wy', 'name': 'Test Line', 'kind': 'river',
            'geometry': mapping(LineString([(lon0 - 0.05, lat0), (lon0 + 0.05, lat0)]))}
    waters = {'test-line-wy': line}
    north = lambda m: {'lat': lat0 + m / 111_000, 'lon': lon0}
    assert S.site_point_near(north(800), 'test-line-wy', waters)
    assert not S.site_point_near(north(1200), 'test-line-wy', waters)
    S._GEOM_CACHE.pop('test-line-wy', None)
    S._GEOM_CACHE.pop('test-box-wy', None)
    box = {'slug': 'test-box-wy', 'name': 'Test Box', 'kind': 'lake', 'bbox': [lon0, lat0, lon0 + 0.02, lat0 + 0.02]}
    k = 111_000 * __import__('math').cos(__import__('math').radians(lat0))
    corner = lambda m: {'lat': lat0 + 0.02 + m / 111_000, 'lon': lon0 + 0.02 + m / k}
    assert S.site_point_near(corner(600), 'test-box-wy', {'test-box-wy': box})        # 0.85 km off the corner
    assert not S.site_point_near(corner(800), 'test-box-wy', {'test-box-wy': box})    # 1.13 km off the corner
    assert S.site_point_near({'lat': lat0 + 0.01, 'lon': lon0 + 0.01}, 'test-box-wy', {'test-box-wy': box})  # inside
    S._GEOM_CACHE.pop('test-box-wy', None)
