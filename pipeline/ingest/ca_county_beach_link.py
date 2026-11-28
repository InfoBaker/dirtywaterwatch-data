"""Link county beach actions to Beach Watch after all feeds (not a feed).

A copy requires the same county, action type, exact station code (San Diego and Ventura) or
exact affected-area text (Orange), and the same local issue and reopening days.
Orange chart phases retain their own days for comparison. Differing ends or
placement are related records, never hidden. Ventura alone allows published
points within our 200-meter limit for an exact station/date match, retaining the
distance calculation and both original points. No sewage discharge is deduplicated against a
beach action: a closure and the spill that caused it are different records.
EPA BEACON's existing post-feed linker runs afterward and can link to these
county sources through its existing state/point/name rules. We preserve each
feed's fetch health and timestamps while updating links, even during outages.
"""
from __future__ import annotations

import re
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from common import EVENTS_DIR, read_json, write_json
from ingest.ca_county_beach_common import TZ, day

BEACHWATCH = 'ca-beachwatch-advisories'
SD = 'ca-sdcounty-beachinfo'
OC = 'ca-ocbeachinfo'
VENTURA = 'ca-ventura-beach'
SNAPSHOTS = {'ca-santa-barbara-beach': 'santa barbara', 'ca-slo-beach': 'san luis obispo', 'ca-san-mateo-beach': 'san mateo'}
COUNTIES = {SD: 'san diego', OC: 'orange', VENTURA: 'ventura', **SNAPSHOTS}
MARKER = 'ca_county_beach_link'


def norm(value):
    return re.sub(r'[^a-z0-9]+', '', str(value or '').lower())


def local_day(value):
    t = local_time(value)
    return t.date().isoformat() if t else None


def local_time(value):
    if not value:
        return None
    t = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if t.tzinfo is None:
        t = t.replace(tzinfo=TZ)
    return t.astimezone(TZ)


def clear_link(record, marker):
    raw = record.setdefault('raw', {})
    if raw.pop(marker, None) == MARKER:
        record['duplicate_of'] = None
        for key in ('_duplicate_basis', 'related_record', 'copy_of', '_other_source_record', '_coordinate_comparison'):
            raw.pop(key, None)


def preserves_placement(record, target):
    """Suppress only when the target retains the copy's explicit spatial evidence."""
    if record.get('lat') is not None or record.get('lon') is not None:
        if any(record.get(k) != target.get(k) for k in ('lat', 'lon')):
            return False
    if not set(record.get('water_slugs') or []) <= set(target.get('water_slugs') or []):
        return False
    if record.get('stretch') and record['stretch'] != target.get('stretch'):
        return False
    # Old retained aggregates may still be candidates until the chart is reread.
    # Their first area/window cannot stand in for a matching later phase.
    if target.get('source_id') == OC:
        return (norm(record.get('outfall_name')) == norm(target.get('outfall_name'))
                and local_day(record.get('started_at')) == local_day(target.get('started_at'))
                and local_day(record.get('ended_at')) == local_day(target.get('ended_at')))
    return True


def link(state_records, county_records):
    for r in state_records:
        clear_link(r, '_county_linker')
    for r in county_records:
        clear_link(r, '_county_precision_linker')
    candidates = defaultdict(list)
    for r in county_records:
        sid = r.get('source_id')
        if sid not in COUNTIES or sid in SNAPSHOTS or r.get('duplicate_of'):
            continue
        raw = r.get('raw') or {}
        if sid == VENTURA:
            station = raw.get('station_id')
            keys = [(norm(station), local_day(r.get('started_at')), local_day(r.get('ended_at')))] if station else []
        elif sid == SD:
            station = ((raw.get('row') or {}).get('Site') or {}).get('StationID')
            keys = [(norm(station), local_day(r.get('started_at')), local_day(r.get('ended_at')))] if station else []
        else:
            phases = [raw['phase']] if raw.get('phase') else raw.get('phases') or []
            keys = [(norm(p['area']), local_day(day(p['date_closed'])), local_day(day(p['date_opened'])) if p.get('date_opened') else None) for p in phases]
            if not phases and r.get('outfall_name'):
                keys = [(norm(r['outfall_name']), local_day(r.get('started_at')), local_day(r.get('ended_at')))]
        for identity, start, end in keys:
            if identity and start:
                candidates[(COUNTIES[sid], r['event_type'], identity, start)].append((r, end))
    counts = link_snapshots(state_records, county_records)
    for r in state_records:
        raw = r.setdefault('raw', {})
        if r.get('duplicate_of'):
            continue
        a = raw.get('advisory') or {}
        county = str(a.get('County') or '').lower()
        identities = [a.get('Station_Name')] if county in ('san diego', 'ventura') else [a.get('DescriptionofArea'), r.get('outfall_name')]
        found = {}
        for identity in identities:
            if identity:
                for other, end in candidates.get((county, r['event_type'], norm(identity), local_day(r.get('started_at'))), []):
                    found[other['event_id']] = (other, end)
        if len(found) != 1:
            if found:
                counts['ambiguous'] += 1
            continue
        other, end = next(iter(found.values()))
        raw['_county_linker'] = MARKER
        raw['_other_source_record'] = other['event_id']
        basis = 'The same county, action type, station code or affected area, and local issue date.'
        ends_agree = local_day(r.get('ended_at')) == end
        same_place = preserves_placement(r, other)
        if not same_place and ends_agree and other.get('source_id') == VENTURA:
            comparison = ventura_point_comparison(r, other)
            if comparison:
                raw['_coordinate_comparison'] = comparison
                same_place = comparison['distance_m'] <= comparison['limit_m']
                if same_place:
                    basis += ' The published points for this station are within our 200-meter matching limit; both source points are retained.'
        if ends_agree and same_place:
            copy_record, target = r, other
            if (other.get('source_id') == VENTURA and other.get('time_precision') == 'day'
                    and r.get('time_precision') in ('minute', 'hour')):
                # The county's day-only window must not replace explicit state times.
                # An open state archive cannot replace a current county confirmation.
                if not r.get('ended_at'):
                    raw['related_record'] = dict(event_id=other['event_id'], source_id=other['source_id'],
                                                 source_url=other['source_url'],
                                                 basis=basis + ' Neither source gives a reopening date; both records remain listed to preserve their separate confirmations.')
                    counts['different_confirmation'] += 1
                    continue
                # Do not reverse a link that would lose the county's spatial evidence.
                comparison = ventura_point_comparison(other, r)
                reverse_place = preserves_placement(other, r) or (comparison and comparison['distance_m'] <= comparison['limit_m'])
                if not reverse_place or other.get('duplicate_of'):
                    raw['related_record'] = dict(event_id=other['event_id'], source_id=other['source_id'],
                                                 source_url=other['source_url'], basis=basis + ' Both records remain listed to preserve their evidence.')
                    counts['different_placement'] += 1
                    continue
                copy_record, target = other, r
                other['raw']['_county_precision_linker'] = MARKER
                if comparison:
                    other['raw']['_coordinate_comparison'] = comparison
                basis += ' We retain the state record because it gives the time of day.'
            copy_record['duplicate_of'] = target['event_id']
            copy_record['raw']['_duplicate_basis'] = basis + ' The reopening dates agree, or neither source gives one.'
            copy_record['raw']['copy_of'] = {'event_id': target['event_id'], 'source_id': target['source_id'], 'source_url': target['source_url']}
            counts['duplicates'] += 1
        else:
            raw['related_record'] = {'event_id': other['event_id'], 'source_id': other['source_id'],
                                     'source_url': other['source_url'],
                                     'basis': basis + (' The county record does not preserve the same placement and area window; both records remain listed.'
                                                       if ends_agree else ' The reopening dates differ; both records remain listed.')}
            counts['different_placement' if ends_agree else 'different_ends'] += 1
    return counts




def ventura_point_comparison(record, target):
    """Our spatial check supplements (never substitutes for) native station/dates.

    A 200 m limit accommodates different published sampling points at one named
    station, while refusing kilometer-scale source conflicts. No coordinates are
    computed or changed; both originals remain in the retained source records.
    """
    if not set(record.get('water_slugs') or []) <= set(target.get('water_slugs') or []):
        return None
    if record.get('stretch') and record['stretch'] != target.get('stretch'):
        return None
    if any(r.get(k) is None for r in (record, target) for k in ('lat', 'lon')):
        return None
    lat1, lat2 = map(math.radians, (record['lat'], target['lat']))
    delta_lon = math.radians(target['lon'] - record['lon'])
    a = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(delta_lon/2)**2
    distance = 6371000 * 2 * math.asin(min(1, math.sqrt(a)))
    return {'computed_by': 'DirtyWaterWatch', 'distance_m': distance, 'limit_m': 200,
            'formula': 'Haversine great-circle distance, Earth radius 6,371,000 meters.',
            'inputs': [{'event_id': r['event_id'], 'source_url': r['source_url'], 'lat': r['lat'], 'lon': r['lon']}
                       for r in (record, target)]}

def link_snapshots(state_records, county_records):
    """An unknown-start observation is a copy only inside a dated state action.

    Preserve the dated state history. Exact county/station or beach name, compatible
    kind, unambiguous interval and equivalent placement are required to suppress a
    county observation. Conflicts remain related evidence. Never link by distance.
    """
    counts = Counter()
    for r in county_records:
        if r.get('source_id') not in SNAPSHOTS:
            continue
        raw = r['raw']
        if raw.pop('_county_snapshot_linker', None) == MARKER:
            r['duplicate_of'] = None
            for key in ('_duplicate_basis', 'related_record', 'copy_of', '_other_source_record', '_coordinate_comparison'):
                raw.pop(key, None)
        if r.get('duplicate_of'):
            continue
        first, last = local_time(raw.get('observed_since')), local_time(raw.get('_last_seen_in_source'))
        if not first or not last:
            continue
        matches = []
        for state in state_records:
            if state.get('duplicate_of') or state.get('event_type') != r.get('event_type'):
                continue
            a = state.get('raw', {}).get('advisory', {})
            if str(a.get('County') or '').lower() != SNAPSHOTS[r['source_id']]:
                continue
            same_station = norm(a.get('Station_Name')) == norm(raw.get('station_id'))
            same_name = norm(a.get('Beach_Name')) == norm(r.get('outfall_name'))
            if not (same_station or same_name):
                continue
            start = local_time(state.get('started_at'))
            end_value = state.get('ended_at') or state.get('raw', {}).get('_table_current_to')
            end = local_time(end_value)
            start_precision = state.get('time_precision')
            end_precision = (state.get('raw', {}).get('ended_at_precision') or start_precision) if state.get('ended_at') else ('day' if end_value and len(end_value) == 10 else 'minute')
            if start and start_precision == 'day':
                start = start.replace(hour=0, minute=0, second=0, microsecond=0)
            if end and end_precision == 'day':
                end = end.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
            # Reopening (or the end of its day) is exclusive, like status intervals.
            if start and end and start <= first <= last < end:
                matches.append(state)
        if len(matches) != 1:
            continue
        other = matches[0]
        raw['_county_snapshot_linker'] = MARKER
        raw['_other_source_record'] = other['event_id']
        basis = 'The same county, station or beach name and action; the dated state action contains all our county observations.'
        target = dict(event_id=other['event_id'], source_id=other['source_id'], source_url=other['source_url'])
        if preserves_placement(r, other):
            r['duplicate_of'] = other['event_id']
            raw.update(_duplicate_basis=basis, copy_of=target)
            counts['snapshot_duplicates'] += 1
        else:
            raw['related_record'] = dict(**target, basis=basis + ' The points differ; both records remain listed.')
            counts['snapshot_related'] += 1
    return counts

def main():
    path = EVENTS_DIR / f'{BEACHWATCH}.json'
    state = read_json(path, {}) or {}
    if not state:
        return 0
    county = [r for sid in COUNTIES for r in (read_json(EVENTS_DIR / f'{sid}.json', {}) or {}).get('records', [])]
    counts = link(state.get('records', []), county)
    state.setdefault('meta', {})['county_links'] = dict(counts)
    write_json(path, state)
    for sid in (*SNAPSHOTS, VENTURA):
        county_path = EVENTS_DIR / f'{sid}.json'
        doc = read_json(county_path, {}) or {}
        if doc:
            doc['records'] = [r for r in county if r['source_id'] == sid]
            write_json(county_path, doc)
    print(f'{BEACHWATCH}: county beach links {dict(counts)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
