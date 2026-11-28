"""Refresh eSMR links after Cal OES and CIWQS (not a feed).

Keep feed health and observation times, including during an outage. Monthly results
and sample-day matches stay related; only explicit incident IDs suppress copies.
"""
from common import EVENTS_DIR, read_json, write_json
from ingest.ca_esmr import SOURCE_ID, link_records


def main():
    path = EVENTS_DIR / f'{SOURCE_ID}.json'
    doc = read_json(path, {}) or {}
    if not doc.get('records'):
        return 0
    targets = []
    for other in EVENTS_DIR.glob('*.json'):
        if other != path:
            targets.extend((read_json(other, {}) or {}).get('records', []))
    link_records(doc['records'], targets)
    write_json(path, doc)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
