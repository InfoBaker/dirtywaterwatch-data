"""DCNR park swimming notices from the JSON read by each park's alerts page.

The API publishes only IsAlert and Message (HTML), with no notice ID, structured
clock or point. Saved source/action bindings preserve dated revision IDs;
undated notices retain content-based IDs through unchanged reads and reordering.
Only explicit dates in the notice become source dates; undated notices stay
undated. Disappearance and failed reads never supply an end. Each park is read
independently so a failed park cannot erase or reconfirm its previous notices.
Parks are read by a pool of WORKERS at once (each worker waits `pause` seconds between
its own requests, the per-request timeout unchanged) and built one by one in the
reference file's order, so the file is the same as a read of one park at a time.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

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
WORKERS = 6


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


def clauses(message):
    """Sentence boundaries, preserving initials and abbreviated month dates."""
    protected = re.sub(r"\b(?:E|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.(?=\s+(?:coli|\d))",
                       lambda m: m[0].replace('.', '\u2024'), message, flags=re.I)
    return [s.replace('\u2024', '.') for s in re.split(r'(?<=[.!?])\s+|;\s*', protected)]


HAZARD = re.compile(r'\b(?:bacteri\w*|E\.\s*coli|enterococc\w*|sewage|sewer overflow|'
                    r'harmful algal bloom|algal bloom|blue.green algae|cyanobacteria|HAB|spill)\b', re.I)
CAUSAL = re.compile(r'\b(?:due to|because(?: of)?|caused by|owing to|for)\b', re.I)


def propositions(sentence):
    # Negation belongs to its own predicate, not another reason in the sentence.
    return re.split(r'\s+(?:but(?!\s+also\b)|despite|although|however)\s+|\s+and\s+'
                    r'(?=(?:the|no|not|water|beach|swimming|has|have|will|may|might|could|reopened)\b)|'
                    r',\s*(?=with\b|no\b|not\b)|'
                    r'\s+(?=if\b|unless\b|with no\b|without\b)', sentence, flags=re.I)


def swimming_action(part):
    if not SWIMMING.search(part) or not ACTION.search(part):
        return False
    # These nouns qualify the action's subject, not a later causal statement.
    subject = part[:ACTION.search(part).start()]
    return not re.search(r'\b(?:smok\w*|tobacco|parking|bathhouse|restroom|pool)\b', subject, re.I)


def affirmative_reason(part):
    """Keep only current, affirmative hazard predicates or causal statements."""
    if re.match(r'\s*(?:if|when|unless)\b', part, re.I):
        return False
    hazard = HAZARD.search(part)
    if not hazard:
        return False
    before, after = part[:hazard.start()], part[hazard.end():]
    causal = list(CAUSAL.finditer(before))
    local = before[causal[-1].end():] if causal else before
    if re.search(r'\b(?:no|without|neither)\s+(?:\w+\s+){0,3}$|\bnot\s+(?:because of|due to)\s*$', before, re.I):
        return False
    if re.search(r'\b(?:not|never)\s+(?:found|detected|confirmed|reported)\b|\bnot\s*$', local, re.I) or re.match(
            r'\s+(?:(?:was|were|is|are|has|have|been|being)\s+)*(?:not|never|absent)\b', after, re.I):
        return False
    if causal:
        return True
    return bool(re.search(r'\b(?:confirmed|detected|exceed(?:s|ed)?|present)\b', part, re.I)
                and not re.search(r'\b(?:(?:may|might|could)\s+(?:be|have|occur|contain|exceed)|weekly|routinely)\b', part, re.I))


def action_text(message):
    """Use sentence-local reasons about the swimming action or its water."""
    selected = []
    action_numbers = None
    has_action = False
    for sentence in clauses(message):
        sentence_action = False
        for part in propositions(sentence):
            if re.match(r'\s*(?:if|when|unless)\b', part, re.I):
                continue
            if re.search(r'\breopened|\blifted', part, re.I):
                continue
            action = swimming_action(part)
            numbers = set(re.findall(r'\bbeach\s+(\d+)\b', part, re.I))
            if action_numbers is not None and numbers and numbers != action_numbers:
                continue
            related = action or (sentence_action and CAUSAL.search(part)) or (has_action and bool(re.search(
                r'\b(?:the|this) (?:closure|advisory|beach|swimming area|water)\b', part, re.I)))
            # An explicit current bloom finding in lake water is itself a warning.
            bloom_warning = bool(BLOOM.search(part) and re.search(r'\b(?:lake|water|swimming)\b', part, re.I)
                                 and affirmative_reason(part))
            if not (related or bloom_warning):
                continue
            if action:
                has_action = True
                sentence_action = True
                if action_numbers is None:
                    action_numbers = numbers
            if HAZARD.search(part) and not affirmative_reason(part):
                # Keep the action for listing, but no rejected hazard keywords in cause.
                if not action:
                    continue
                part = HAZARD.sub('', part)
            selected.append(part.strip())
    return ' '.join(selected)


def is_notice(message, park):
    return bool(action_text(message)) or bool(reopening_text(message))


def reopening_text(message):
    """A dated affirmative swimming predicate; never a date from another sentence."""
    subject = r'(?:beach(?:es)?(?:\s+\d+)?|swimming area|swim area)'
    completed = r'(?:(?:has|have)(?: been)? |was |were |is now |are now )?reopened'
    restriction = r'(?:advisory|closure|restriction)'
    lift_subject = (r'(?:' + subject + r' ' + restriction + r'|(?:swimming )?' + restriction
                    + r' for (?:the )?' + subject + r'|swimming ' + restriction + r')')
    lift = lift_subject + r' (?:(?:was|were|has been|have been|is now|are now) )?(?:lifted|ended)'
    predicate = re.compile(r'\b(?:' + subject + r'\s+' + completed + r'|' + lift + r')\s+(?:on|as of)\s+' + DATE, re.I)
    selected = []
    for sentence in clauses(message):
        for part in propositions(sentence):
            match = predicate.search(part)
            if match and not re.search(r'\b(?:if|unless|whether|not|never|denied)\b', part[:match.start()], re.I):
                selected.append(part.strip())
    return ' '.join(selected)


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
    pending = []
    for row in sorted(rows, key=lambda r: text(r['Message'])):
        message = text(row['Message'])
        if not is_notice(message, park):
            continue
        beach = locate(message, park, beaches)
        beach_mention = re.search(re.escape(park['park_name']) + r'(?: State Park)?(?:[’\x27]s)?\s+(?:swimming\s+)?beach\b', message, re.I)
        beach_name = beach['name'] if beach else beach_mention[0] if beach_mention else None
        cause = action_text(message)
        start, start_precision = source_date(cause, r'\b(?:closed|closure began|advisory (?:issued|began))\s+(?:on|since|as of|effective)')
        posted, posted_precision = source_date(message, r'\b(?:posted|published)')
        updated, updated_precision = source_date(message, r'\bupdated')
        actual = reopening_text(message)
        action_beach = locate(cause, park, beaches)
        reopened_beach = locate(actual, park, beaches) if actual else None
        action_numbers = set(re.findall(r'\bbeach\s+(\d+)\b', cause, re.I))
        reopened_numbers = set(re.findall(r'\bbeach\s+(\d+)\b', actual, re.I))
        if ((action_beach and reopened_beach and action_beach['name'] != reopened_beach['name'])
                or (reopened_numbers and reopened_numbers != action_numbers)):
            actual = ''
        end, end_precision = source_date(actual, r'\b(?:reopened|lifted|ended)\s+(?:on|as of)')
        lifted = bool(end)
        kind = 'hab_advisory' if BLOOM.search(cause) else 'beach_closure' if re.search(r'clos(?:ed|ure)|not permitted|prohibited', cause, re.I) else 'beach_advisory'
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
               'beach_name': beach_name, 'cause': cause or None,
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
        future = bool(re.search(r'\b(?:will be closed|will close|scheduled to close)\b', cause, re.I))
        rec = event(source_id=SOURCE_ID, source_record_id=rid, event_type=kind,
                    status='advisory_lifted' if lifted else 'unknown' if future else 'advisory_active',
                    outfall_name=beach_name, waterbody_text=water,
                    water_slugs=slugs, water_match='name' if slugs else 'none', lat=lat, lon=lon,
                    coord_source='source' if lat is not None else None,
                    started_at=start, ended_at=end, time_precision=start_precision,
                    published_at=posted, source_updated_at=updated, fetched_at=fetched,
                    volume_gal=volume, volume_text=volume_text, estimate_flag=estimate,
                    authority=AUTHORITY, advice_text=message, source_url=API + str(park['icsorg']), raw=raw)
        pending.append(rec)
    return resolve_identities(pending, previous, fetched)


def normalized_address(url):
    parts = urlsplit(url or '')
    query = sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                   if k.lower() not in {'t', 'v', 'ts', '_', 'cachebuster'})
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, urlencode(query), ''))


def binding(rec):
    """The endpoint serves many rows: bind its address to a dated beach/action.

    Reason families disambiguate simultaneous sewage/bacteria notices. Undated
    rows have no revision key in this API and retain their content-derived ID.
    """
    cause = action_text(text(rec['raw']['row']['Message']))
    families = sorted(set('bloom' if BLOOM.fullmatch(m[0]) else
                          'sewage' if re.search(r'sewage|sewer', m[0], re.I) else
                          'bacteria' if re.search(r'bacter|coli|enterococc', m[0], re.I) else 'spill'
                          for m in HAZARD.finditer(cause)))
    return {'address': normalized_address(rec.get('source_url') or rec['raw'].get('source_url')),
            'park': rec['raw'].get('park_id'), 'beach': rec.get('outfall_name'),
            'numbers': sorted(set(re.findall(r'\bbeach\s+(\d+)\b', cause, re.I))),
            'start': rec.get('started_at'), 'reasons': families,
            'action': 'closure' if re.search(r'\bclos(?:ed|ure)\b', cause, re.I) else 'advisory'}


def saved_binding(rec):
    value = copy.deepcopy(rec['raw'].get('source_binding') or binding(rec))
    value['address'] = normalized_address(value['address'])
    return value


def older_revision(rec, prior):
    # Source version time takes precedence over a later fetch of an old document.
    new_time, old_time = rec.get('source_updated_at'), prior.get('source_updated_at')
    if new_time and old_time:
        def stamp(value):
            dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
            return dt.replace(tzinfo=ZoneInfo('America/New_York')) if dt.tzinfo is None else dt
        if stamp(new_time) < stamp(old_time):
            return True
    return rec['raw']['row'] in prior['raw'].get('previous_messages', [])


def resolve_identities(pending, previous, fetched):
    """Match saved document/action bindings before allocating collision IDs."""
    old = {p['event_id']: p for p in previous}
    used = set()
    matches = {}
    for i, rec in enumerate(pending):
        key = binding(rec)
        rec['raw']['source_binding'] = key
        candidates = [p for p in previous if p['event_id'] not in used
                      and key in [saved_binding(p), *p['raw'].get('previous_bindings', [])]
                      and (key['start'] and key['beach'] or p['event_id'] == rec['event_id'])]
        if not candidates and key['start'] and key['beach'] and any(
                re.search(r'\bcorrect(?:ion|ed)\b', sentence, re.I) and swimming_action(sentence)
                for sentence in clauses(rec['advice_text'])):
            core = {k: v for k, v in key.items() if k != 'reasons'}
            candidates = [p for p in previous if p['event_id'] not in used and
                          {k: v for k, v in saved_binding(p).items() if k != 'reasons'} == core]
        # Ambiguous bindings cannot establish which saved row was revised.
        if len(candidates) == 1:
            matches[i] = candidates[0]
            used.add(candidates[0]['event_id'])
    records = {}
    for i, rec in enumerate(pending):
        prior = matches.get(i)
        if prior and older_revision(rec, prior):
            records[prior['event_id']] = copy.deepcopy(prior)
            continue
        if prior:
            rec['source_record_id'] = prior['source_record_id']
            rec['event_id'] = prior['event_id']
        elif rec['event_id'] in old or rec['event_id'] in records:
            if rec['event_id'] in records and records[rec['event_id']]['advice_text'] == rec['advice_text']:
                continue
            suffix = hashlib.sha256(rec['advice_text'].encode()).hexdigest()[:12]
            base = rec['source_record_id'] + ':' + suffix
            rec['source_record_id'] = base
            n = 1
            while SOURCE_ID + ':' + rec['source_record_id'] in old or SOURCE_ID + ':' + rec['source_record_id'] in records:
                rec['source_record_id'] = base + ':' + str(n)
                n += 1
            rec['event_id'] = SOURCE_ID + ':' + rec['source_record_id']
            rec['parse_error'] = 'Multiple notices give the same beach, action type and start date.'
        if prior:
            history = list(prior['raw'].get('previous_bindings', []))
            if saved_binding(prior) != rec['raw']['source_binding'] and saved_binding(prior) not in history:
                history.append(saved_binding(prior))
            if history:
                rec['raw']['previous_bindings'] = history
            # Omission is not a withdrawal of a saved source measurement.
            volume_withdrawn = any(re.search(
                r'\b(?:correction|corrected)\b.*\b(?:volume|gallons?)\b.*\b(?:withdrawn|retracted|invalid)\b',
                sentence, re.I) for sentence in clauses(rec['advice_text']))
            if rec.get('volume_gal') is None and not volume_withdrawn:
                for field in ('volume_gal', 'volume_text', 'estimate_flag'):
                    rec[field] = prior.get(field)
            if (prior.get('ended_at') and not rec.get('ended_at')
                    and prior['raw']['row'] != rec['raw']['row']
                    and reopening_text(text(prior['raw']['row']['Message']))):
                rec['ended_at'] = prior['ended_at']
                rec['status'] = prior['status']
                for field in ('ended_at_precision', 'end_basis'):
                    if field in prior['raw']:
                        rec['raw'][field] = prior['raw'][field]
        if prior and prior['raw'].get('row') != rec['raw']['row']:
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
    # parks read at the same second each keep their own raw file
    save_raw(SOURCE_ID, json.dumps({'park_id': str(park['icsorg']), 'url': response.url, 'rows': rows}),
             f"{park['icsorg']}.json")
    return rows


def fetch_all(parks, pause, workers):
    """[(rows, read time, error)] in the order of parks; at most `workers` requests at once."""
    local = threading.local()

    def one(park):
        if getattr(local, 'used', False) and pause:
            time.sleep(pause)
        local.used = True
        try:
            rows = fetch(park)
            return rows, now_iso(), None
        except Exception as exc:
            return None, None, exc
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(parks)))) as pool:
        return list(pool.map(one, parks))


def run(parks, beaches, *, path=None, pause=3, workers=WORKERS):
    path = path or EVENTS_DIR / f'{SOURCE_ID}.json'
    previous = read_json(path, {}) or {}
    old = previous.get('records', [])
    by_id = {r['event_id']: copy.deepcopy(r) for r in old}
    failures, read = {}, 0
    for park, (rows, fetched, error) in zip(parks, fetch_all(parks, pause, workers)):
        pid = str(park['icsorg'])
        try:
            if error is not None:
                raise error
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
