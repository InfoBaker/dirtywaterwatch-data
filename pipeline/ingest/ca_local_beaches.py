"""Shared parsing and observation history for California's local beach pages (not a feed).

Unknown starts remain null. The dated publication of a status snapshot can anchor the
advisory display; observed_since and _unlisted_since are explicitly our observations.
Neither an Open flag nor disappearance supplies an agency reopening time.

What ends an open record (December 2026): the station shown open (OPEN) at a read, the county's
own lifting, which ends it at that read; and, for a complete list (complete=True), a station no
longer listed. A station shown with no recent samples keeps its record open and unconfirmed (no
read confirms it until a colour returns). A change from one advisory status to another keeps the
record open: its status history lists each status with the read that first showed it, and its type
is the strongest action shown (closure, then advisory, then rain advisory). The no-recent-samples hold
lasts while each read shows the station so; a station gone from the map at a read ends the record as
no longer listed.
"""
from __future__ import annotations

import copy
import hashlib
import html
import re

from common import event

TZ = 'America/Los_Angeles'


def text(value):
    return ' '.join(html.unescape(re.sub(r'<[^>]*>', ' ', value or '')).split())


def slug(value):
    return re.sub(r'[^a-z0-9]+', '-', value.lower()).strip('-')


def station_id(value):
    value = re.split(r'(?i)\s*(?:&|and)\s*nowcast', value)[0]
    value = re.sub(r'\s+', '', value).upper()
    return re.sub(r'^DPH-?0*(\d+)', r'DPH\1', value)


# The county's own lifting is a station shown open; "no recent samples" is no lifting and no confirmation.
LIFTED = {'OPEN'}
SILENT = {'NO RECENT SAMPLES'}
KIND = {'ADVISORY': 'beach_advisory', 'RAIN ADVISORY': 'rain_advisory', 'CLOSED': 'beach_closure'}
KIND_RANK = {'rain_advisory': 0, 'beach_advisory': 1, 'beach_closure': 2}
OPEN_END_BASIS = 'Our first read that showed this station open; the source gives no lifting time.'
OPEN_END_WORDS = 'shown open by the authority at this fetch'
SILENT_NOTE = "The county's map shows no recent sample at this station since {since}."
AP_MONTHS = ('Jan.', 'Feb.', 'March', 'April', 'May', 'June', 'July', 'Aug.', 'Sept.', 'Oct.', 'Nov.', 'Dec.')


def _when(value):
    from datetime import datetime
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def ap_day(value):
    """A time as its local day in the county, written for a reader: 'Dec. 24, 2026'."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    d = datetime.fromisoformat(value.replace('Z', '+00:00'))
    d = d.astimezone(ZoneInfo(TZ)) if d.tzinfo else d
    return f'{AP_MONTHS[d.month - 1]} {d.day}, {d.year}'


def _history(raw):
    """The record's statuses as read, each with the read that first showed it."""
    if 'status_history' not in raw:
        raw['status_history'] = [{'status': raw.get('source_status'), 'seen_at': raw.get('observed_since')}]
    return raw['status_history']


def _shows(raw, status, fetched):
    hist = _history(raw)
    if hist[-1]['status'] != status:
        hist.append({'status': status, 'seen_at': fetched})


def snapshot(source, rows, updated, previous, fetched, url, authority, *, county='Los Angeles', complete=False):
    records = {r['event_id']: copy.deepcopy(r) for r in previous}
    active = {r['raw']['station_id']: r for r in records.values()
              if not r['raw'].get('_unlisted_since')}
    seen = {r['station_id'] for r in rows}
    if complete:
        for sid, old in active.items():
            if sid not in seen:
                old['raw'].setdefault('_unlisted_since', fetched)
                old['raw']['observation_end_basis'] = 'Our first read that no longer listed this station; the source gives no lifting time.'
    for row in rows:
        row_updated = row.get('updated_at', updated)
        sid = row['station_id']
        old = active.get(sid)
        status = row['status']
        if status in LIFTED:
            if old:
                # the county's own lifting: the station shown open ends the record at this read
                _shows(old['raw'], status, fetched)
                old['raw']['_unlisted_since'] = fetched
                old['raw']['observation_end_basis'] = OPEN_END_BASIS
                old['raw']['_window_end_words'] = OPEN_END_WORDS
            continue
        if status in SILENT:
            if old:
                # no sample, no lifting: the record stays open, unconfirmed from this read
                raw = old['raw']
                _shows(raw, status, fetched)
                if '_no_recent_samples_since' not in raw:
                    # since: the map's own date for the snapshot that first showed it, else our read
                    shown = row_updated if row_updated and _when(row_updated) <= _when(fetched) else fetched
                    raw['_no_recent_samples_since'] = fetched
                    raw['no_recent_samples_note'] = SILENT_NOTE.format(since=ap_day(shown))
                raw['_no_recent_samples_last_seen'] = fetched     # the map still shows it so at this read
            continue
        if old:
            raw = old['raw']
            if raw.get('source_status') != status:
                # another advisory status is no lifting: the record stays open with its history
                kind = KIND.get(status, 'beach_advisory')
                if KIND_RANK.get(kind, 1) > KIND_RANK.get(old['event_type'], 1):
                    old['event_type'] = kind
                    old['advice_text'] = row.get('cause') or status
                raw['status_change_basis'] = ('A change from one advisory status to another keeps the action open; '
                                              'it ends when the source shows the station open.')
            _shows(raw, status, fetched)
            for k in ('_no_recent_samples_since', '_no_recent_samples_last_seen', 'no_recent_samples_note'):
                raw.pop(k, None)
            if row_updated is not None:
                old['source_updated_at'] = row_updated     # a read with no date keeps the date an earlier one gave
            old['fetched_at'] = fetched
            raw.update(row=row, cause=row.get('cause'), source_status=status, _last_seen_in_source=fetched)
            continue
        key = hashlib.sha256(f'{sid}|{status}|{fetched}'.encode()).hexdigest()[:16]
        kind = KIND.get(status, 'beach_advisory')
        rec = event(source_id=source, source_record_id=f'map-{sid}-{key}', event_type=kind,
                    status='advisory_active', outfall_name=row['name'], waterbody_text=row['name'],
                    lat=row.get('lat'), lon=row.get('lon'), coord_source='source' if row.get('lat') is not None else None,
                    started_at=None, ended_at=None, reported_at=None, published_at=row.get('published_at', row_updated),
                    source_updated_at=row_updated, time_precision=row.get('update_precision', 'day'), fetched_at=fetched,
                    authority=authority, source_url=url, advice_text=row.get('cause') or status,
                    raw={'state': 'CA', 'county': county, 'time_zone': TZ, 'station_id': sid,
                         'row': row, 'cause': row.get('cause'), 'source_status': status,
                         'observed_since': fetched, '_first_seen_at': fetched, '_last_seen_in_source': fetched,
                         'status_history': [{'status': status, 'seen_at': fetched}],
                         'publication_basis': 'The source dates this status snapshot; it gives no advisory start time.',
                         'observation_basis': 'Our first and last reads of this status are observation bounds.'})
        records[rec['event_id']] = rec
        active[sid] = rec
    for sid, old in active.items():
        raw = old['raw']
        if sid not in seen and raw.get('_no_recent_samples_since') and not raw.get('_unlisted_since'):
            # the hold lasts while the map shows the station with no recent sample at each read; a station gone from
            # the map is the other end: no longer listed at this read, in those words
            raw['_unlisted_since'] = fetched
            raw['observation_end_basis'] = 'Our first read that no longer listed this station; the source gives no lifting time.'
    return list(records.values())
