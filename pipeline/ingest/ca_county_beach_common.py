"""California county beach utilities (not a feed). Source text is preserved."""
from __future__ import annotations

import copy
import hashlib
import re
from datetime import datetime
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

TZ = ZoneInfo('America/Los_Angeles')


class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def text(value):
    parser = Text()
    parser.feed(str(value or ''))
    return ' '.join(' '.join(parser.parts).split())


def timestamp(value):
    """API offsets are authoritative; undated 1900 placeholders are not dates."""
    if not value or str(value).startswith('1900-01-01'):
        return None
    dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ).isoformat()


def day(value):
    return datetime.strptime(value, '%m/%d/%Y').replace(tzinfo=TZ).isoformat()


def digest(*values):
    return hashlib.sha256('|'.join(str(v or '') for v in values).encode()).hexdigest()[:24]


def retain(records, previous, fetched_at, *, scope=None):
    """Disappearance is an observation, never a source reopening or a new end."""
    old = {r['event_id']: r for r in previous}
    result = {}
    for r in records:
        p = old.get(r['event_id']) or {}
        raw = r['raw']
        raw['_first_seen_at'] = (p.get('raw') or {}).get('_first_seen_at', fetched_at)
        raw['_last_seen_in_source'] = fetched_at
        result[r['event_id']] = r
    for eid, p in old.items():
        if eid not in result:
            r = copy.deepcopy(p)
            if scope is None or r['raw'].get('collection') in scope:
                r['raw'].setdefault('_missing_from_source_since', fetched_at)
            result[eid] = r
    return sorted(result.values(), key=lambda r: (r.get('started_at') or '', r['event_id']), reverse=True)


def spill_volume(description):
    """Only a source-stated sewage gallon total; no arithmetic or inferred volumes."""
    m = re.search(r'(?i)\b(approximately\s+|about\s+|estimated\s+)?([\d,]+(?:\.\d+)?)\s+gallons?\s+of\s+(?:raw\s+)?sewage', description)
    if not m:
        return None, None, 'unknown'
    return float(m[2].replace(',', '')), m[0], 'estimated' if m[1] else 'unknown'


def arcgis_rows(document):
    if document.get('error') or document.get('exceededTransferLimit') or not document.get('features'):
        raise ValueError('Missing or incomplete county station response')
    sr = document.get('spatialReference') or {}
    if sr.get('latestWkid', sr.get('wkid')) not in (None, 4326):
        raise ValueError('County station coordinates are not WGS84')
    return document['features']


def point(feature):
    g = feature.get('geometry') or {}
    x, y = g.get('x'), g.get('y')
    if x is None or y is None:
        return None, None
    if not (-125 < x < -114 and 32 < y < 43):
        raise ValueError('County station point outside California')
    return y, x


def epoch(value, *, date_only=False):
    from datetime import timezone
    if value is None:
        return None
    dt = datetime.fromtimestamp(value / 1000, timezone.utc).astimezone(TZ)
    if date_only:
        dt = dt.replace(hour=0, minute=0, second=0, microsecond=0)
    return dt.isoformat()


def query_url(layer):
    return layer + '/query?where=1%3D1&outFields=*&returnGeometry=true&outSR=4326&f=json'


def get(url):
    import requests
    from common import HEADERS
    response = requests.get(url, headers=HEADERS, timeout=(15, 45))
    response.raise_for_status()
    return response.text


def observations(source, rows, county, authority, url, fetched, previous, updated=None):
    """Reuse local observation history; no row or layer clock becomes an issue time."""
    from ingest.ca_local_beaches import snapshot
    if len({r['station_id'] for r in rows}) != len(rows):
        raise ValueError('Duplicate county station identities')
    records = snapshot(source, rows, updated, previous, fetched, url, authority, county=county, complete=True)
    for r in records:
        raw = r['raw']
        if raw.get('_last_seen_in_source') != fetched:
            continue
        row = raw['row']
        cause = row.get('cause')
        raw['sewage_cause'] = bool(cause and re.search(r'(?i)sewage|sewer', cause))
        r['volume_gal'], r['volume_text'], r['estimate_flag'] = spill_volume(cause or '')
        for key in ('lat', 'lon'):
            r[key] = row.get(key)
        r['coord_source'] = 'source' if r.get('lat') is not None else None
        r['advice_text'] = cause or row['status']
        raw['coordinate_source_url'] = row.get('coordinate_source_url', url)
        raw['layer_updated_at'] = row.get('layer_updated_at')
        raw['publication_basis'] = row.get('date_basis', 'The date is the published status snapshot, not an advisory issue date.')
        if row.get('sampled_at'):
            r['sampled_at'] = row['sampled_at']
        if r.get('published_at') is None:
            raw['_county_snapshot_undated'] = True
            raw['publication_basis'] = 'The source gives no publication or issue date for this station status. Our observation bounds are separate.'
    return records


def run(module, argv=None):
    """Common CLI and outage retention for county readers; files are captured bundles."""
    import argparse
    import json
    import sys
    from pathlib import Path
    from common import EVENTS_DIR, error_text, error_detail, now_iso, read_json, save_raw, write_events
    ap = argparse.ArgumentParser(description=module.__doc__.splitlines()[0])
    ap.add_argument('--file', type=Path)
    ap.add_argument('--out', type=Path)
    args = ap.parse_args(argv)
    out = args.out or EVENTS_DIR / f'{module.SOURCE_ID}.json'
    prev = read_json(out, {}) or {}
    fetched = now_iso()
    try:
        payload = json.loads(args.file.read_text()) if args.file else module.fetch()
        records, meta = module.normalize(payload, fetched, prev)
        if not args.file:
            save_raw(module.SOURCE_ID, json.dumps(payload), 'json')
    except Exception as exc:
        write_events(module.SOURCE_ID, [], ok=False, error=error_text(exc), path=out)
        print(f'{module.SOURCE_ID}: FAILED {error_detail(exc)}', file=sys.stderr)
        return 1
    meta.update(registry_ids=[module.SOURCE_ID], timezone='America/Los_Angeles')
    write_events(module.SOURCE_ID, records, path=out, meta=meta)
    print(f'{module.SOURCE_ID}: {len(records)} retained records; {meta}')
    return 0
