"""Refresh eSMR links after Cal OES and CIWQS (not a feed).

Keep feed health and observation times, including during an outage. Monthly results
and sample-day matches stay related; only explicit incident IDs suppress copies.

The link reads only what it can use from the other events files (ca_esmr.link_targets)
and skips when nothing it reads has changed: data/build/ca-esmr-link-state.json keeps
a digest of the eSMR records it last wrote and of its inputs (every field it reads of
each CIWQS, Cal OES and same permit and outfall record, in order, and its code). When
both match, linking again would write the same file, so the file is left exactly as it
is. Any change runs the full link.
"""
from common import EVENTS_DIR, now_iso, read_json, write_json
from ingest.ca_esmr import SOURCE_ID, inputs_digest, link_records, link_targets, records_digest


def state_file():
    return EVENTS_DIR.parent / 'ca-esmr-link-state.json'


def main():
    path = EVENTS_DIR / f'{SOURCE_ID}.json'
    doc = read_json(path, {}) or {}
    if not doc.get('records'):
        return 0
    targets = link_targets(doc['records'], EVENTS_DIR, path)
    inputs = inputs_digest(targets)
    state = read_json(state_file(), {}) or {}
    if state.get('inputs') == inputs and state.get('records') == records_digest(doc['records']):
        print(f'{SOURCE_ID}: links unchanged since {state.get("linked_at")}; {len(targets)} target records read, '
              f'file kept')
        return 0
    link_records(doc['records'], targets)
    write_json(path, doc)
    # the digest of the file as written (read back), so the next run compares like with like
    written = (read_json(path, {}) or {}).get('records') or []
    write_json(state_file(), {'inputs': inputs, 'records': records_digest(written), 'linked_at': now_iso()})
    print(f'{SOURCE_ID}: linked {len(doc["records"])} monitoring records against {len(targets)} target records')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
