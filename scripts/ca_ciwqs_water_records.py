#!/usr/bin/env python3
"""Merge reviewed CIWQS receiving waters from saved public NHD responses.

Offline: --snapshots DIR --events FILE --state-zip FILE. Fetches must first use the
approved development transport. Uses the existing NHD geometry, identity, slug and
serialization helpers; never supplies coordinates or replaces an existing water.
The snapshots directory contains nhd-streams.json, nhd-hr-missing.json and
nhd-lakes.json, with their *-query-url.txt request citations.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'pipeline'))
from build import status as S
from ingest import waters_from_nhd as N, waters_extra as X
from common import write_rows_json
from shapely.geometry import mapping, shape, Polygon
from shapely.ops import unary_union

COUNTY_URL = 'https://acfloodcontrol.org/wp-content/uploads/CreekWatershedMapWAC_v2.1.kmz'
COUNTY_NAMES = {'Seminary Creek': [], 'Peralta Creek': [], 'Courtland Creek': [],
                'Elmhurst Creek': [], 'Wildwood Creek': [],
                'Indian Gulch (Trestle Glen Cr)': ['Trestle Glen Creek'],
                'Pleasant Valley Creek': [], '54th Avenue Creek': []}


def county_features(xml):
    """The publisher's PRESENT named flow-network strips, never watershed/past polygons."""
    ns = {'k': 'http://www.opengis.net/kml/2.2'}
    root = ET.fromstring(xml)
    groups = defaultdict(list)
    present = [f for f in root.findall('.//k:Folder', ns) if f.findtext('k:name', namespaces=ns) == 'PRESENT']
    for era in present:
        for folder in era.findall('.//k:Folder', ns):
            if folder.findtext('k:name', namespaces=ns) not in {'Creek', 'Engineered channel', 'Underground culvert or storm drain'}:
                continue
            for p in folder.findall('k:Placemark', ns):
                data = {x.get('name'): x.text for x in p.findall('.//k:SimpleData', ns)}
                name = data.get('NAME')
                if not name or data.get('LTYPE') not in {'Creek', 'Engineered channel', 'Underground culvert or storm drain'}:
                    continue
                for poly in p.findall('.//k:Polygon', ns):
                    def coords(path):
                        text = poly.findtext(path, namespaces=ns) or ''
                        return [tuple(map(float, c.split(',')[:2])) for c in text.split()]
                    outer = coords('k:outerBoundaryIs/k:LinearRing/k:coordinates')
                    holes = [[tuple(map(float, c.split(',')[:2])) for c in (n.text or '').split()]
                             for n in poly.findall('k:innerBoundaryIs/k:LinearRing/k:coordinates', ns)]
                    if len(outer) >= 4:
                        groups[name].append(Polygon(outer, holes).buffer(0))
    return groups


def county_records(path, existing):
    with zipfile.ZipFile(path) as z:
        groups = county_features(z.read('doc.kml'))
    out = []
    for name, aliases in COUNTY_NAMES.items():
        if not groups.get(name):
            continue
        geom = unary_union(groups[name])
        same = N.same_named_existing(existing, 'CA', name)
        if same and N.existing_same_water(geom, [], existing, same)[0]:
            continue
        slug = N.slugify(aliases[0] if aliases else name, 'CA') + '-alameda-ca'
        out.append({'slug': slug, 'name': aliases[0] if aliases else name, 'aliases': list(dict.fromkeys([name] + aliases)),
                    'state': 'CA', 'kind': 'stream', 'towns': [], 'bbox': list(geom.bounds),
                    'geometry': mapping(geom), 'extra': True, 'source': 'Alameda County Flood Control and Water Conservation District',
                    'source_url': COUNTY_URL, 'fetched_at': datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
                    'geometry_tolerance_m': 10, 'charted': None, 'launches': [], 'advisories': [],
                    'note': 'The county map’s PRESENT flow-network layer: named creek, engineered channel and culverted segments, published as 10-meter buffers. These strips are map symbols, not surveyed banks. The map was prepared in 2014; historical channels and watershed polygons are excluded.'})
    return out


def additions(snapshots, events, state_zip, existing):
    ca = N.read_state_outlines({'CA'}, zip_path=state_zip)['CA']
    records, evidence = [], []
    existing_gnis = {str(int(w['gnis_id'])) for w in existing.values()
                     if w.get('state') == 'CA' and str(w.get('gnis_id') or '').isdigit()}
    for filename, urlfile, kind in [('nhd-streams.json', 'nhd-query-url.txt', 'stream'),
                                     ('nhd-hr-missing.json', 'nhd-hr-missing-query-url.txt', 'stream'),
                                     ('nhd-hr-targets.json', 'nhd-hr-targets-query-url.txt', 'stream'),
                                     ('nhd-lakes.json', 'nhd-lakes-query-url.txt', 'lake')]:
        path = snapshots / filename
        doc = json.loads(path.read_text())
        if doc.get('error') or doc.get('exceededTransferLimit') or (doc.get('properties') or {}).get('exceededTransferLimit'):
            raise ValueError('NHD response is incomplete: ' + filename)
        groups = defaultdict(list)
        for f in doc['features']:
            p = f['properties']
            if p.get('gnis_id') and p.get('gnis_name') and f.get('geometry'):
                groups[str(int(p['gnis_id']))].append(f)
        for gid, fs in sorted(groups.items()):
            if gid in existing_gnis:
                continue
            name = fs[0]['properties']['gnis_name']
            geom = unary_union([shape(f['geometry']) for f in fs]).intersection(ca)
            geom = X.as_multiline(geom) if kind == 'stream' else X.as_areas(geom)
            if geom is None or geom.is_empty:
                continue
            same = N.same_named_existing(existing, 'CA', name)
            if same and N.existing_same_water(geom, [], existing, same)[0]:
                continue
            # A full named feature is admitted only with a named CIWQS report and
            # a source origin/destination within 2 km. Nearby unrelated names do not qualify.
            test = {'candidate': {'slug': 'candidate', 'name': name, 'state': 'CA', 'kind': kind}}
            resolver = S.Resolver(test, [], {}, {}, {})
            matches = []
            for e in events:
                if e.get('source_id') != 'ca-swrcb-ciwqs-spills-flatfile' or (e.get('raw') or {}).get('spill_category') != '1':
                    continue
                if not resolver.by_name(e.get('waterbody_text'), 'CA', None, None, e)[0]:
                    continue
                points = [{'lat': e.get('lat'), 'lon': e.get('lon')}] + (e['raw'].get('destination_points') or [])
                ds = [N.dist_m(geom, p['lon'], p['lat']) for p in points if p.get('lat') is not None and p.get('lon') is not None]
                if ds and min(ds) <= S.NAME_MATCH_M:
                    matches.append(e['event_id'])
            if not matches:
                continue
            geom = X.simplify(geom, 10)
            rec = {'name': N.gnis_display(name), 'kind': kind, 'state': 'CA', 'towns': [],
                   'bbox': list(geom.bounds), 'aliases': [], 'source': 'nhd', 'gnis_id': gid,
                   'comids': sorted({f['properties']['comid'] for f in fs if f['properties'].get('comid')}),
                   'charted': None, 'wikidata': None, 'launches': [], 'advisories': [],
                   'length_km': round(X.length_km(geom), 2) if kind == 'stream' else None,
                   'area_km2': round(X.area_km2(geom), 3) if kind == 'lake' else None,
                   'fetched_at': datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(),
                   'source_url': (snapshots / urlfile).read_text().strip(),
                   'note': 'We group USGS NHD geometry by GNIS ID, cut it to California using the Census 2023 state outline and simplify it to 10 m. Lengths and areas are our calculations from that geometry. No towns were inferred.',
                   '_geom': geom, '_weight': len(matches), '_slug_towns': Counter(), '_targets': matches}
            records.append(rec)
            existing_gnis.add(gid)
            evidence.append({'gnis_id': gid, 'name': rec['name'], 'source_url': rec['source_url'],
                             'response_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                             'source_features': len(fs), 'report_ids': sorted(matches)})
    N.assign_slugs(records, existing)
    for rec in records:
        rec['geometry'] = mapping(rec['_geom'])
        for key in list(rec):
            if key.startswith('_'):
                rec.pop(key)
    return records, evidence


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--snapshots', type=Path, required=True)
    ap.add_argument('--events', type=Path, required=True)
    ap.add_argument('--state-zip', type=Path, required=True)
    a = ap.parse_args()
    doc = json.loads(a.events.read_text())
    events = doc if isinstance(doc, list) else doc['records']
    existing = S.load_waters()
    new, evidence = additions(a.snapshots, events, a.state_zip, existing)
    path = ROOT / 'data/waters-nhd.json'
    data = json.loads(path.read_text())
    data['waters'].extend(new)
    data['count'] = len(data['waters'])
    write_rows_json(path, data)
    # A no-op repeat must not erase the original review evidence.
    if evidence:
        ep = ROOT / 'research/ca/ciwqs-water-evidence.json'
        prior = json.loads(ep.read_text()) if ep.exists() else []
        ep.write_text(json.dumps(prior + evidence, indent=1) + '\n')
    county_path = a.snapshots / 'alameda-creeks.kmz'
    if county_path.exists():
        # Rebuild this small cited subset deterministically, preserving other catalogs.
        existing = {s: w for s, w in existing.items() if w.get('source_url') != COUNTY_URL}
        county = county_records(county_path, existing)
        write_rows_json(ROOT / 'data/waters-ca-ciwqs.json', {'source': COUNTY_URL, 'count': len(county), 'waters': county})
        print(f'{len(county)} county creek records written')
    print(f'{len(new)} NHD receiving-water records added')


if __name__ == '__main__':
    main()
