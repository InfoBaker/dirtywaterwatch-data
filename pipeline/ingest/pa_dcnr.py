"""DCNR park swimming notices from the JSON read by each park's alerts page.

The API publishes only IsAlert and Message (HTML), with no notice ID, structured
clock or point. Our content-based IDs survive unchanged reads and row reordering.
Only explicit dates in the notice become source dates; undated notices stay
undated. Disappearance and failed reads never supply an end. Each park is read
independently so a failed park cannot erase or reconfirm its previous notices.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from common import DATA_DIR, EVENTS_DIR, HEADERS, error_detail, event, now_iso, read_json, save_raw, write_events
from ingest.ca_county_beach_common import retain, spill_volume, text
from ingest import pa_waters

SOURCE_ID = 'pa-dcnr-swimming'
API = 'https://services.dcnr.pa.gov/ParkAddresses/api/ParkAdvisory/get?id='
DIRECTORY = 'https://data.pa.gov/resource/7wkw-sb9y.json?$limit=200'
REFERENCE = DATA_DIR / 'reference' / 'pa-dcnr-swimming.json'
AUTHORITY = 'Pennsylvania Department of Conservation and Natural Resources'
DATE = r'(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}|[A-Za-z]+\.?\s+\d{1,2},?\s+\d{4})'
ACTION = re.compile(r'\b(?:clos(?:ed|ure)|advisory|restrict(?:ed|ion)|reopened|lifted|not permitted|prohibited|not recommended|avoid swimming|do not swim)\b', re.I)
BLOOM = re.compile(r'\b(?:harmful algal bloom|algal bloom|blue.green algae|cyanobacteria|HAB)\b', re.I)
SWIMMING = re.compile(r'\b(?:beach(?:es)?|swimming|swim area)\b', re.I)


def source_date(message, prefix):
    """A fully stated calendar day; never borrow the fetch year for a partial date."""
    m = re.search(prefix + r'\s*[:,-]?\s*(' + DATE + r')\b', message, re.I)
    if not m:
        return None, None
    value = m[1].replace('.', '')
    for fmt in ('%Y-%m-%d', '%m/%d/%Y', '%B %d, %Y', '%B %d %Y', '%b %d, %Y', '%b %d %Y'):
        try:
            day = datetime.strptime(value, fmt)
            clock = re.match(r'\s+at\s+(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)?', message[m.end():], re.I)
            if clock:
                hour, minute = int(clock[1]), int(clock[2] or 0)
                if clock[3]:
                    if not 1 <= hour <= 12:
                        return None, None
                    hour = hour % 12 + (12 if clock[3].lower().startswith('p') else 0)
                zone = ZoneInfo('America/New_York')
                stated = re.match(r'\s*(UTC|GMT|EST|EDT|[+-]\d{2}:\d{2})\b', message[m.end() + clock.end():], re.I)
                if stated:
                    z = stated[1].upper()
                    if z in ('UTC', 'GMT', 'EST', 'EDT'):
                        zone = timezone(timedelta(hours={'UTC': 0, 'GMT': 0, 'EST': -5, 'EDT': -4}[z]))
                    else:
                        minutes = int(z[1:3]) * 60 + int(z[4:6])
                        zone = timezone(timedelta(minutes=minutes * (-1 if z[0] == '-' else 1)))
                return day.replace(hour=hour, minute=minute, tzinfo=zone).isoformat(), 'minute' if clock[2] else 'hour'
            return day.date().isoformat(), 'day'
        except ValueError:
            pass
    return None, None


def validate(rows):
    if not isinstance(rows, list) or any(not isinstance(r, dict) or type(r.get('IsAlert')) is not bool
                                        or not isinstance(r.get('Message'), str) or not r['Message'].strip() for r in rows):
        raise ValueError('unreadable DCNR advisory response')
    return rows


def is_notice(message, park):
    if BLOOM.search(message) and re.search(r'avoid|advisory|closed|toxins (?:are )?present|toxins present', message, re.I):
        return True
    # A parking/access project or smoking rule is not a swimming closure.
    clauses = re.split(r'[.!?](?:\s|$)', message)
    for clause in clauses:
        if re.search(r'\b(?:smok\w*|tobacco|parking|bathhouse|restroom|pool)\b', clause, re.I):
            continue
        if SWIMMING.search(clause) and ACTION.search(clause):
            return True
        if BLOOM.search(clause) and re.search(r'advisory|avoid contact|closed', clause, re.I):
            return True
    return False


def locate(message, park, beaches):
    options = [b for b in beaches if str(b['park_id']) == str(park['icsorg'])]
    named = [b for b in options if any(re.search(r'(?<!\w)' + re.escape(alias) + r'(?!\w)', message, re.I)
                                      for alias in b.get('aliases', [b['name']]))]
    # A generic beach notice can identify the only registered beach at this park.
    if len(named) == 1:
        return named[0]
    if not named and len(options) == 1 and re.search(r'\bbeach\b', message, re.I):
        return options[0]
    return None


def build(rows, park, fetched, previous, beaches):
    validate(rows)
    records = {}
    for row in sorted(rows, key=lambda r: text(r['Message'])):
        message = text(row['Message'])
        if not is_notice(message, park):
            continue
        beach = locate(message, park, beaches)
        beach_mention = re.search(re.escape(park['park_name']) + r'(?: State Park)?(?:[’\x27]s)?\s+(?:swimming\s+)?beach\b', message, re.I)
        beach_name = beach['name'] if beach else beach_mention[0] if beach_mention else None
        start, start_precision = source_date(message, r'\b(?:closed|closure began|advisory (?:issued|began))\s+(?:on|since|as of|effective)')
        posted, posted_precision = source_date(message, r'\b(?:posted|published)')
        updated, updated_precision = source_date(message, r'\bupdated')
        # Remove explicitly negated or proposed lifting phrases from the clock/status
        # reading only; the public text remains verbatim in row and advice_text.
        actual = re.sub(r'\b(?:has not|have not|not|never|will be|may be|might be|expected to be|scheduled to be)\s+(?:reopened|lifted)\b', '', message, flags=re.I)
        end, end_precision = source_date(actual, r'\b(?:reopened|(?:advisory|closure|restriction) (?:was |has been )?lifted)\s+(?:on|as of)')
        lifted = bool(re.search(r'\b(?:reopened|(?:advisory|closure|restriction) (?:was |has been )?lifted)\b', actual, re.I))
        kind = 'hab_advisory' if BLOOM.search(message) else 'beach_closure' if re.search(r'clos(?:ed|ure)|reopened|not permitted|prohibited', message, re.I) else 'beach_advisory'
        water = beach.get('water') if beach else None
        slugs, notes = pa_waters.match_waters(water or message)
        if not water and len(slugs) == 1:
            for variant in pa_waters._variants(pa_waters.norm(pa_waters.name_of(slugs[0]))):
                match = re.search(r'\b' + r'\s+'.join(re.escape(w) for w in variant.split()) + r'\b', message, re.I)
                if match:
                    water = match[0]
                    break
        lat, lon = (beach.get('lat'), beach.get('lon')) if beach else (None, None)
        volume, volume_text, estimate = spill_volume(message)
        # An explicit action date and identified beach survive textual revisions. An
        # undated notice has only its text as identity, never the row's position.
        key = f"{beach_name}|{start}|{kind}" if beach_name and start else message
        digest = hashlib.sha256(key.encode()).hexdigest()[:24]
        rid = f"{park['icsorg']}:{digest}"
        raw = {'row': copy.deepcopy(row), 'park_id': str(park['icsorg']), 'park_name': park['park_name'],
               'beach_name': beach_name, 'cause': message,
               'state': 'PA', 'time_zone': 'America/New_York',
               'time_zone_basis': 'Pennsylvania local time for notice clocks without a stated zone.',
               'published_at_precision': posted_precision, 'source_updated_at_precision': updated_precision,
               'identity_basis': ('Our identifier combines the park ID, identified beach, action date and action type.'
                                  if beach_name and start else 'Our identifier combines the park ID and a hash of the notice text; the API gives no notice ID.'),
               'start_basis': 'The closure or advisory date stated in the notice.' if start else 'The notice gives no complete closure or advisory start date.',
               'water_placement': notes, 'source_url': API + str(park['icsorg'])}
        if beach:
            raw.update(point_url=beach['source_url'], point_basis=beach['point_basis'], beach=copy.deepcopy(beach))
        if end:
            raw.update(ended_at_precision=end_precision, end_basis='The reopening or lifting date stated in the notice.')
        future = bool(re.search(r'\b(?:will be closed|will close|scheduled to close)\b', message, re.I))
        rec = event(source_id=SOURCE_ID, source_record_id=rid, event_type=kind,
                    status='advisory_lifted' if lifted else 'unknown' if future else 'advisory_active',
                    outfall_name=beach_name, waterbody_text=water,
                    water_slugs=slugs, water_match='name' if slugs else 'none', lat=lat, lon=lon,
                    coord_source='source' if lat is not None else None,
                    started_at=start, ended_at=end, time_precision=start_precision,
                    published_at=posted, source_updated_at=updated, fetched_at=fetched,
                    volume_gal=volume, volume_text=volume_text, estimate_flag=estimate,
                    authority=AUTHORITY, advice_text=message, source_url=API + str(park['icsorg']), raw=raw)
        if rec['event_id'] in records and records[rec['event_id']]['raw']['row'] != row:
            # Two notices in the same response with the same dated identity are
            # ambiguous; retain the extra notice rather than silently overwrite it.
            rec['source_record_id'] += ':' + hashlib.sha256(message.encode()).hexdigest()[:12]
            rec['event_id'] = SOURCE_ID + ':' + rec['source_record_id']
            rec['parse_error'] = 'Multiple notices give the same beach, action type and start date.'
        prior = next((p for p in previous if p['event_id'] == rec['event_id']), None)
        if prior and prior['raw'].get('row') != row:
            rec['raw']['previous_messages'] = list(prior['raw'].get('previous_messages', [])) + [prior['raw']['row']]
        elif prior and prior['raw'].get('previous_messages'):
            rec['raw']['previous_messages'] = prior['raw']['previous_messages']
        records[rec['event_id']] = rec
    return retain(list(records.values()), previous, fetched)


def fetch(park):
    response = requests.get(API + str(park['icsorg']), headers={**HEADERS, 'Origin': 'https://www.pa.gov',
                            'Referer': 'https://www.pa.gov/'}, timeout=(20, 45))
    response.raise_for_status()
    rows = validate(response.json())
    save_raw(SOURCE_ID, json.dumps({'park_id': str(park['icsorg']), 'url': response.url, 'rows': rows}), 'json')
    return rows


def run(parks, beaches, *, path=None, pause=3):
    path = path or EVENTS_DIR / f'{SOURCE_ID}.json'
    previous = read_json(path, {}) or {}
    old = previous.get('records', [])
    by_id = {r['event_id']: copy.deepcopy(r) for r in old}
    failures, read = {}, 0
    for i, park in enumerate(parks):
        if i and pause:
            time.sleep(pause)
        pid = str(park['icsorg'])
        try:
            rows = fetch(park)
            fetched = now_iso()
            records = build(rows, park, fetched, [r for r in old if r.get('raw', {}).get('park_id') == pid], beaches)
        except Exception as exc:
            failures[pid] = error_detail(exc)
            continue
        read += 1
        by_id.update((r['event_id'], r) for r in records)
    meta = {'registry_ids': [SOURCE_ID], 'parks_expected': len(parks), 'parks_read': read,
            'park_errors': failures, 'coverage': 'Current notices at Pennsylvania state parks with swimming; no historical archive is published by this API.'}
    write_events(SOURCE_ID, list(by_id.values()), ok=not failures, partial=bool(read and failures),
                 error='One or more park advisory reads failed.' if failures else None, meta=meta, path=path)
    print(f'{SOURCE_ID}: {read}/{len(parks)} parks read; {len(by_id)} retained records')
    return int(bool(failures))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args(argv)
    reference = read_json(REFERENCE, {}) or {}
    return run(reference['parks'], reference.get('beaches', []), path=args.out)


if __name__ == '__main__':
    sys.exit(main())
