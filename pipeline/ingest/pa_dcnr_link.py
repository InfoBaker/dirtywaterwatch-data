"""Link DCNR notices after PA feeds, before EPA BEACON (not a feed).

Use the county beach linker's placement-preservation check and BEACON's local
source clocks. A sample-derived HAB episode is related evidence, not a second
copy of a DCNR notice. No proximity-only or undated match hides a report.
"""
from __future__ import annotations

import sys
from collections import Counter

from common import EVENTS_DIR, read_json, write_json
from ingest.ca_county_beach_link import preserves_placement, norm
from ingest.fed_beacon_beach_actions import _local_day
from ingest.pa_dcnr import SOURCE_ID

MARKER = 'pa_dcnr_link'


def link(records, others):
    counts = Counter()
    for r in records:
        raw = r.setdefault('raw', {})
        if raw.get('_pa_linker') == MARKER:
            r['duplicate_of'] = None
            for k in ('_pa_linker', 'copy_of', '_duplicate_basis', 'related_record'):
                raw.pop(k, None)
        if r.get('duplicate_of') or not r.get('started_at'):
            continue
        matches = []
        for other in others:
            if other.get('duplicate_of') or other.get('event_type') != r.get('event_type'):
                continue
            if not other.get('started_at') or _local_day(other) != _local_day(r):
                continue
            if (other['source_id'] == 'pa-doh-habs' and r['event_type'] == 'hab_advisory'
                    and r.get('waterbody_text') and norm(r['waterbody_text']) == norm(other.get('waterbody_text'))):
                matches.append(other)
                continue
            if not r.get('outfall_name') or norm(r['outfall_name']) != norm(other.get('outfall_name')):
                continue
            if r.get('lat') is None or r.get('lon') is None or not preserves_placement(r, other):
                continue
            matches.append(other)
        if len(matches) != 1:
            continue
        other = matches[0]
        raw['_pa_linker'] = MARKER
        same_end = _local_day(r, 'ended_at') == _local_day(other, 'ended_at')
        basis = ('The same named water and local start date; the health department record is a sample-derived episode.'
                 if other['source_id'] == 'pa-doh-habs' else 'The same beach, action type, point and local start date.')
        ref = {'event_id': other['event_id'], 'source_id': other['source_id'], 'source_url': other['source_url']}
        if same_end and other['source_id'] == 'pa-erie-beaches':
            r['duplicate_of'] = other['event_id']
            raw['copy_of'] = ref
            raw['_duplicate_basis'] = basis + ' The end dates agree, or neither gives an end.'
            counts['duplicates'] += 1
        else:
            raw['related_record'] = {**ref, 'basis': basis + ' Each report retains its own dates and advice.'}
            counts['related'] += 1
    return counts


def main():
    path = EVENTS_DIR / f'{SOURCE_ID}.json'
    doc = read_json(path, {}) or {}
    if not doc:
        return 0
    others = [r for sid in ('pa-erie-beaches', 'pa-doh-habs')
              for r in (read_json(EVENTS_DIR / f'{sid}.json', {}) or {}).get('records', [])]
    counts = link(doc.get('records', []), others)
    doc.setdefault('meta', {})['pa_links'] = dict(counts)
    write_json(path, doc)
    print(f'{SOURCE_ID}: links {dict(counts)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
