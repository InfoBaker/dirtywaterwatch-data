"""Ventura County's dated posting log and county map station points."""
import json
import re
import sys
from collections import Counter
from common import event
from ingest import ca_county_beach_common as C

SOURCE_ID = 'ca-ventura-beach'
URL = 'https://rma.venturacounty.gov/divisions/environmental-health/log-of-beach-postings-rainfall-advisories/'
POINTS = 'https://services5.arcgis.com/umIjvohPcWJU5ij6/arcgis/rest/services/VCSafeBeaches/FeatureServer/0'
AUTHORITY = 'Ventura County Environmental Health Division'


def parse(body):
    rows = []
    for table in re.findall(r'(?is)<table\b[^>]*>(.*?)</table>', body):
        trs = re.findall(r'(?is)<tr\b[^>]*>(.*?)</tr>', table)
        if not trs or 'Sign Posted' not in C.text(trs[0]) or 'Indicator Failed' not in C.text(trs[0]):
            continue
        for tr in trs[1:]:
            cells = [C.text(x) for x in re.findall(r'(?is)<t[dh]\b[^>]*>(.*?)</t[dh]>', tr)]
            if not any(cells):
                continue
            if len(cells) != 6:
                raise ValueError('Unrecognized Ventura posting row')
            rows.append(dict(zip(('posted', 'removed', 'days', 'beach', 'indicator', 'station_id'), cells)))
    if not rows:
        raise ValueError('Missing Ventura posting history')
    return rows


def stations(document):
    points = {}
    for f in C.arcgis_rows(document):
        a = f['attributes']; sid = str(a['STATION_ID'])
        if sid in points:
            raise ValueError('Duplicate Ventura station point')
        lat, lon = C.point(f)
        points[sid] = dict(lat=lat, lon=lon, name=a['BEACH_NAME'])
    return points


def build(rows, points, fetched, previous):
    records = {}
    def base_key(row):
        try:
            posted = C.day(row['posted'])
        except ValueError:
            posted = row['posted']
        return C.digest(row['station_id'] or 'countywide', posted)
    # Reuse published keys, including the original unsuffixed station/date keys.
    # New keys always include the name, independent of this response's inventory.
    saved_keys = {}
    for old in previous:
        raw = old.get('raw') or {}
        for row in raw.get('source_rows') or [raw.get('row')]:
            if row:
                saved_keys[(base_key(row), row['beach'])] = old['source_record_id']
    for row in sorted(rows, key=lambda r: tuple(r.values())):
        raw = dict(state='CA', county='Ventura', time_zone='America/Los_Angeles', row=row,
                   station_id=row['station_id'], cause=row['indicator'] if row['indicator'] not in ('', '*') else row['beach'],
                   sewage_cause=bool(re.search(r'(?i)sewage', row['indicator'] + ' ' + row['beach'])))
        raw['bacteria_indicators'] = [label for pattern, label in [(r'(?i)\btc\b', 'Total coliform'), (r'(?i)\bfc\b|fecal', 'Fecal coliform'), (r'(?i)\bent\b', 'Enterococcus'), (r'(?i)\bec\b', 'E. coli'), (r'(?i)ratio', 'Fecal coliform/Total coliform ratio')] if re.search(pattern, row['indicator'])]
        raw['bacteria_indicator_basis'] = 'Abbreviations expanded from the county bacteria-indicator legend and sampling-map field labels.'
        errors = []
        def date(value, field):
            if value in ('', '*'):
                return None
            try:
                return C.day(value)
            except ValueError:
                errors.append(f'The published {field} date could not be read: {value}')
                return None
        start, end = date(row['posted'], 'posting'), date(row['removed'], 'removal')
        if start and end and end < start:
            errors.append('The published removal date precedes the posting date.')
            end = None
        kind = 'rain_advisory' if re.search(r'(?i)\brain(?:fall)?\b', row['beach'] + ' ' + row['indicator']) else 'beach_closure' if raw['sewage_cause'] else 'beach_advisory'
        station = row['station_id']
        # A countywide rain notice has no representative station point.
        point = points.get(station, {}) if kind != 'rain_advisory' else {}
        expected = {'36000': 'hobie', '37000': 'kiddie', '1000': 'rincon'}.get(station)
        if point and expected and expected not in row['beach'].lower():
            raw['coordinate_conflict'] = 'The log beach name disagrees with the county map station name; no point assigned.'
            point = {}
        if point:
            raw.update(coordinate_source_url=POINTS, coordinate_station=point,
                       coordinate_basis='The county sampling map point with the same station ID as the posting log.')
        base = base_key(row)
        key = saved_keys.get((base, row['beach']), base + '-' + C.digest(row['beach']))
        if errors:
            raw['parse_error'] = '; '.join(errors)
            raw['status_basis'] = 'The archive gives an unreadable or reversed date; rereading it does not confirm an active advisory.'
        if not start:
            kind = 'unknown'
        rec = event(source_id=SOURCE_ID, source_record_id=key, event_type=kind,
                    status=('advisory_lifted' if end else 'advisory_active') if start and not errors else 'unknown',
                    outfall_name=row['beach'], waterbody_text=row['beach'], started_at=start, ended_at=end,
                    reported_at=None, published_at=None, source_updated_at=None, fetched_at=fetched,
                    time_precision='day', lat=point.get('lat'), lon=point.get('lon'),
                    coord_source='source' if point.get('lat') is not None else None,
                    authority=AUTHORITY, source_url=URL, advice_text=raw['cause'], raw=raw)
        old = records.get(rec['event_id'])
        if old:
            variants = old['raw'].setdefault('source_rows', [old['raw']['row']])
            if row not in variants:
                variants.append(row)
            continue
        records[rec['event_id']] = rec
    return C.retain(list(records.values()), previous, fetched)


def fetch():
    body = C.get(URL)
    return {'html': body, 'points': json.loads(C.get(C.query_url(POINTS)))}


def normalize(payload, fetched, previous):
    rows = parse(payload['html'])
    records = build(rows, stations(payload['points']), fetched, previous.get('records', []))
    return records, {'rows': len(rows), 'by_year': dict(Counter((r.get('started_at') or 'unknown')[:4] for r in records)),
                     'parse_errors': sum(bool(r['raw'].get('parse_error')) for r in records)}


def main(argv=None):
    return C.run(sys.modules[__name__], argv)


if __name__ == '__main__':
    sys.exit(main())
