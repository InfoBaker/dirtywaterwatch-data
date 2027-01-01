"""NRC public annual incident workbooks, sewage/wastewater reaching or threatening water.

SEQNOS is the identity, not workbook year. All public source columns are preserved.
A zone is not specified by the workbook/dictionary: exact wall clocks stay in raw;
common dates use day precision until the source supplies an offset. Discovery and
planned times are not discharge starts. Secured and duration never create an end.

python -m ingest.fed_nrc [--backfill] [--from-dir DIR] [--force]
Hourly invocation, weekly current-year due check; completed historical years cached.

nrc.uscg.mil (production run 46224585867 and runner probes, 2026-11-29): new TLS connections are sometimes reset
during setup, more often after several large files in quick succession; a body that starts arrives whole. So each
run reads at most MAX_MISSING_PER_RUN unread years (this year first), on one kept-alive session, in ranged parts
joined under a strong ETag that resume where an interrupted body stopped, through the shared transport
(common.http_get: the proxy fallback only after a connection failure before any response, decision 65). A
connection failure (a refused or reset connection, a timeout, HTTP 429 or 5xx) is retried at the next hourly run,
then with doubling waits up to a day, and never sooner than a valid Retry-After; an HTTP refusal (403) or an answer
that is not a workbook waits a week. Until the Center posts the current year's workbook it answers HTTP 404 or, as
measured on 2027-01-01, HTTP 200 with a placeholder of three default worksheets dated 2024-04-18 and none of the
Center's. For the current year, while it has never been read complete, either answer means not posted yet: no fault
and no missing year, and the year is asked again the next day (NOT_POSTED_RETRY).
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
import hashlib
import io
import json
from pathlib import Path
import re
import time
import xml.etree.ElementTree as ET
import zipfile

import requests
from common import (BUILD_DIR, EVENTS_DIR, HEADERS, error_category, error_text, event, http_get,
                    read_json, save_raw, write_events, write_json)
from cadence import US_CODES
from ingest.ny_sprtk import _shared_strings, _sheets, _rows, NS

SOURCE_ID = 'fed-nrc-incidents'
URL = 'https://nrc.uscg.mil/FOIAFiles/CY{year:02d}.xlsx'
SHEETS = ('CALLS', 'INCIDENT_COMMONS', 'INCIDENT_DETAILS', 'INCIDENTS', 'MATERIAL_INVOLVED')
SEWAGE = re.compile(r'\b(?:sewage|sewer(?:age)?|waste\s*water|septic|black\s*water|fecal)\b', re.I)
DOMESTIC = re.compile(r'\b(?:sewage|sewer(?:age)?|septic|black\s*water|fecal)\b', re.I)
EXCLUDED = re.compile(r'\b(?:not\s+(?:raw\s+)?sewage|industrial\s+waste\s*water|process\s+waste\s*water)\b', re.I)
WATER = re.compile(r'\b(?:river|creek|stream|lake|pond|ocean|bay|sound|harbor|harbour|tributary|canal|wetland|waterway|surface water)\b', re.I)
MAX_MISSING_PER_RUN = 2                # annual files without a complete read, attempted per run
GAP_SECONDS = 10                       # between annual files in one run
CHUNK_BYTES = 8 * 1024 * 1024          # one ranged part
BODY_RETRIES = 2                       # more tries of one part after a connection failure, 10 s then 20 s later
TRANSIENT_FIRST = timedelta(minutes=50)   # the next hourly run
TRANSIENT_MAX = timedelta(hours=24)
FAILED_RETRY = timedelta(days=7)       # an answer that is not a readable workbook
NOT_POSTED_RETRY = timedelta(days=1)   # the current year's workbook before the Center posts it (not_posted)
# The placeholder CY27.xlsx of 2027-01-01 held, in all three worksheets together, one row with one cell ("No Data").
PLACEHOLDER_ROWS = 1
PLACEHOLDER_CELLS = 1
# The workbooks never leave an incident time blank and use no recurring sentinel (2014-2026, checked 2026-11-29):
# an unknown time is entered as some early date (12/31/1979 12:00 for a report received in 2017).
STALE_START_YEARS = 5
STALE_START_NOTE = ('The incident time is more than five years before the report, so we do not use it as the '
                    'discharge start.')
# Connection-phase failures, retried soon. 'refused' is a refused connection (a host restarting refuses briefly; the
# decision-65 fallback is for exactly these), not an HTTP refusal such as 403, which waits FAILED_RETRY.
TRANSIENT_KINDS = {'timeout', 'reset', 'refused', 'dns', 'unreachable', 'tls'}
RETRY_AFTER_CODES = {429, 503}
TRANSIENT_EXPONENT_MAX = 10           # 50 min * 2**10 is far past the cap; never computed larger
TRANSIENT_TEXT = re.compile(r'\b(?:timeout|reset|refused|dns|unreachable|tls|incomplete response|HTTP (?:429|5\d\d))\b')
NOTE = ('NRC publishes initial reports that may be unverified. The workbook does not specify time zones. '
        'We retain its clock values and use only calendar dates for unzoned times. '
        'An incident time may mean occurred, discovered or planned; only occurred is a discharge start.')


def text(v):
    return '' if v is None else str(v).strip()


def url(year):
    return URL.format(year=year % 100)


def read_workbook(content):
    if not content.startswith(b'PK'):
        raise ValueError('NRC response is not a workbook; browser checks are not followed')
    grouped = defaultdict(dict)
    found = set()
    populated = set()
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        ss = _shared_strings(z)
        sheets = _sheets(z)
        for name, path in sheets:
            name = name.strip().upper()
            if name not in SHEETS:
                continue
            rr = _rows(z, path, ss)
            headers = [text(h) for h in next(rr, [])]
            if 'SEQNOS' not in headers:
                raise ValueError('NRC worksheet lacks SEQNOS')
            found.add(name)
            for values in rr:
                row = dict(zip(headers, values))
                seq = text(row.get('SEQNOS'))
                if not re.fullmatch(r'\d+', seq):
                    continue
                row['SEQNOS'] = seq
                populated.add(name)
                if name == 'MATERIAL_INVOLVED':
                    grouped[seq].setdefault(name, []).append(row)
                elif name in grouped[seq]:
                    raise ValueError('NRC worksheet repeats an identity')
                else:
                    grouped[seq][name] = row
        empty = not found and placeholder(z, sheets)
    if set(SHEETS) - found or set(SHEETS) - populated or not grouped:
        exc = ValueError('NRC workbook is incomplete or empty')
        exc.worksheets_found = len(found)      # how many of the Center's worksheets it holds
        exc.placeholder = empty                # the placeholder served before a year is posted (not_posted)
        raise exc
    # Reject broken joins, rather than treating a corrupt worksheet as an empty sewage year.
    if any(not r.get('INCIDENT_COMMONS') or not r.get('CALLS') for r in grouped.values()):
        raise ValueError('NRC workbook has unmatched incident identities')
    return [grouped[k] for k in sorted(grouped, key=int)]


def placeholder(z, sheets):
    """Whether a workbook holding none of the Center's worksheets is the placeholder the Center serves before it posts
    a year: every worksheet the workbook names is present and reads as XML, and all of them together hold at most
    PLACEHOLDER_ROWS rows and PLACEHOLDER_CELLS cells. The placeholder CY27.xlsx of 2027-01-01 named three worksheets
    holding one row with one cell in all. A worksheet missing or unreadable, or more rows or cells, makes the workbook
    a fault."""
    rows = cells = 0
    for _name, path in sheets:
        try:
            root = ET.fromstring(z.read(path))
        except (KeyError, ET.ParseError, zipfile.BadZipFile, EOFError):
            return False
        if root.tag != NS + 'worksheet':
            return False
        rows += sum(1 for _ in root.iter(NS + 'row'))
        cells += sum(1 for _ in root.iter(NS + 'c'))
    return bool(sheets) and rows <= PLACEHOLDER_ROWS and cells <= PLACEHOLDER_CELLS


def source_time(value):
    s = text(value)
    out = {'text': s, 'wall_time': None, 'precision': None, 'zone': None}
    if not s:
        return out
    dt = None
    precision = 'day'
    try:
        if re.fullmatch(r'\d+(?:\.\d+)?', s):
            n = Decimal(s)
            seconds = round(n * 86400)
            dt = datetime(1899, 12, 30) + timedelta(seconds=seconds)
            precision = 'second' if seconds % 60 else 'minute'  # NRC serial cells are datetime fields, including midnight
        else:
            for fmt in ('%m/%d/%Y %H:%M:%S', '%m/%d/%Y %H:%M', '%m/%d/%Y',
                        '%m/%d/%y %H:%M', '%m/%d/%y'):
                try:
                    dt = datetime.strptime(s, fmt)
                    precision = 'second' if '%S' in fmt else 'minute' if '%H' in fmt else 'day'
                    break
                except ValueError:
                    pass
            if dt is None:
                dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
                precision = 'second' if s.count(':') >= 2 else 'minute' if ':' in s else 'day'
        if dt.year < 1900 or dt.year > 2100:
            return out
        out.update(wall_time=dt.isoformat(timespec='seconds') if precision != 'day' else dt.date().isoformat(),
                   precision=precision, zone=dt.strftime('%z') if dt.tzinfo else None)
    except (ValueError, OverflowError, InvalidOperation):
        pass
    return out


def normal_time(t):
    wall = t.get('wall_time')
    return wall if t.get('zone') else wall[:10] if wall else None


def sewage_materials(row):
    return [m for m in row.get('MATERIAL_INVOLVED', [])
            if SEWAGE.search(text(m.get('NAME_OF_MATERIAL')))
            and not EXCLUDED.search(text(m.get('NAME_OF_MATERIAL')))]


def sentences(value):
    return [s.strip() for s in re.split(r'[.!?;\n]+', text(value)) if s.strip()]


def current_sentence(s):
    # Modal/conditional guidance is not an assertion that a release occurred.
    return not re.search(r'\b(?:if|would|could|might|can|typically|usually|generally)\b|'
                         r'\bmay\s+(?:be|reach|discharge|release|spill|enter|flow|occur)\b', s, re.I)


def affirmative_water(row):
    name = text(row.get('INCIDENT_DETAILS', {}).get('BODY_OF_WATER'))
    if not name or not WATER.search(name):
        return False
    description = sentences(row.get('INCIDENT_COMMONS', {}).get('DESCRIPTION_OF_INCIDENT'))
    industrial = any(current_sentence(s) and re.search(r'\b(?:industrial|process)\s+waste\s*water\b', s, re.I)
                     and not re.search(r'\bnot\s+(?:industrial|process)\b', s, re.I) for s in description)
    for s in description:
        # Generic wastewater wording cannot turn explicitly industrial material
        # into sewage. An affirmative domestic-sewage statement still wins.
        if industrial and not DOMESTIC.search(EXCLUDED.sub('', s)):
            continue
        if not current_sentence(s) or not SEWAGE.search(EXCLUDED.sub('', s)):
            continue
        # Quantity bounds and unrelated negatives do not negate a release.
        clean = re.sub(r'\bno\s+(?:more|less)\s+than\b', '', s, flags=re.I)
        denied = re.search(r'\b(?:no\s+(?:(?:raw|untreated)\s+)?(?:sewage|release|discharge|spill)|'
                           r'(?:not|never)\s+(?:\w+\s+){0,2}(?:reach|enter|discharg|spill|releas))', clean, re.I)
        if not denied and re.search(r'\b(?:discharg\w*|spill\w*|releas\w*|flow\w*|enter\w*|reach\w*)\b'
                                    r'.{0,100}\b(?:into|to)\s+(?:the\s+)?'+re.escape(name), s, re.I):
            return True
    return False


def withdrawal_reason(row):
    c = row.get('INCIDENT_COMMONS', {})
    st = text(c.get('LOCATION_STATE')).upper()
    if re.fullmatch(r'[A-Z]{2}', st) and st not in US_CODES | {'XX', 'ZZ', 'UN', 'NA'}:
        return 'The corrected report locates the incident outside the U.S. jurisdictions we cover.'
    if affirmative_water(row):
        return None
    materials = row.get('MATERIAL_INVOLVED') or []
    if materials and all(text(m.get('NAME_OF_MATERIAL')).upper() not in ('', 'UNKNOWN', 'N/A', 'UNSPECIFIED', 'NO CHRIS CODE')
                         for m in materials) and not sewage_materials(row):
        return 'The corrected report identifies material other than sewage or domestic wastewater.'
    domestic = any(DOMESTIC.search(text(m.get('NAME_OF_MATERIAL'))) for m in sewage_materials(row))
    for s in sentences(c.get('DESCRIPTION_OF_INCIDENT')):
        if not current_sentence(s):
            continue
        if (not domestic and EXCLUDED.search(s)
                and not re.search(r'\bnot\s+(?:industrial|process)\b', s, re.I)):
            return 'The report identifies industrial or process wastewater rather than sewage.'
        if re.search(r'\b(?:no (?:release|discharge|spill)(?: occurred| happened)?\s*$|'
                     r'(?:material|release|discharge|this|it) (?:was|is) (?:rainwater|industrial waste\s*water|not (?:raw )?sewage))\b', s, re.I):
            return 'The corrected report states no sewage release occurred.'
    return None


def in_scope(row):
    mats = sewage_materials(row)
    c, d = row.get('INCIDENT_COMMONS', {}), row.get('INCIDENT_DETAILS', {})
    if text(c.get('LOCATION_STATE')).upper() not in US_CODES or not mats:
        return False
    # An affirmative sewage-to-water sentence survives unrelated negative words.
    if affirmative_water(row):
        return True
    if withdrawal_reason(row):
        return False
    if any(text(m.get('IF_REACHED_WATER')).upper() in ('YES', 'Y') for m in mats):
        return True
    named = WATER.search(text(d.get('BODY_OF_WATER')))
    medium = text(d.get('MEDIUM_DESC')).upper() == 'WATER'
    potential = text(c.get('POTENTIAL_FLAG')).upper() in ('Y', 'YES')
    return bool(potential and (medium or named))


def amount(m):
    v = text(m.get('AMOUNT_OF_MATERIAL'))
    if text(m.get('UNIT_OF_MEASURE')).upper() not in ('GALLON(S)', 'GALLONS', 'GALLON'):
        return None
    if not re.fullmatch(r'\d+(?:\.\d+)?', v):
        return None
    n = Decimal(v)
    # NRC uses zero for unknown quantity. It is never an affirmative zero release.
    return float(n) if n > 0 else None


def point(c):
    def one(prefix, positive, negative, bound):
        try:
            deg = float(c[prefix+'_DEG']); minute = float(c[prefix+'_MIN']); second = float(c[prefix+'_SEC'])
            quad = text(c[prefix+'_QUAD']).upper()
            if quad not in (positive, negative) or not 0 <= minute < 60 or not 0 <= second < 60:
                return None
            n = deg + minute / 60 + second / 3600
            return n * (-1 if quad == negative else 1) if 0 <= n <= bound else None
        except (TypeError, ValueError, KeyError):
            return None
    lat, lon = one('LAT', 'N', 'S', 90), one('LONG', 'E', 'W', 180)
    return (lat, lon) if lat is not None and lon is not None else (None, None)


def _years_before(day, years):
    try:
        return day.replace(year=day.year - years)
    except ValueError:          # 29 February
        return day.replace(year=day.year - years, day=28)


def stale_start(e):
    """An occurred incident time more than STALE_START_YEARS before the NRC received the report is not a discharge
    start: started_at stays empty and the source value stays in raw. Derived from the record's own source values,
    so a saved record is derived again the same way."""
    raw = e.get('raw') or {}
    start, received = e.get('started_at'), (raw.get('report_time') or {}).get('wall_time')
    if not start or not received:
        return e
    try:
        far = date.fromisoformat(start[:10]) < _years_before(date.fromisoformat(received[:10]), STALE_START_YEARS)
    except ValueError:
        return e
    if far:
        e.update(started_at=None, time_precision=None)
        raw['_start_not_used'] = STALE_START_NOTE
        if STALE_START_NOTE not in text(raw.get('clock_note')):
            raw['clock_note'] = ' '.join(filter(None, [text(raw.get('clock_note')), STALE_START_NOTE]))
    return e


def to_record(row, year, fetched_at):
    raw = deepcopy(row)
    c, d, call = row['INCIDENT_COMMONS'], row.get('INCIDENT_DETAILS', {}), row['CALLS']
    seq = text(c['SEQNOS'])
    it, rt = source_time(c.get('INCIDENT_DATE_TIME')), source_time(call.get('DATE_TIME_RECEIVED'))
    occurred = text(c.get('INCIDENT_DTG')).upper() == 'OCCURRED'
    mats = sewage_materials(row)
    secured = text(d.get('RELEASE_SECURED')).upper()
    lat, lon = point(c)
    vol = amount(mats[0]) if len(mats) == 1 else None
    raw.update(_placement='named_water_only', state=c.get('LOCATION_STATE'), municipality=c.get('LOCATION_NEAREST_CITY'),
               county=c.get('LOCATION_COUNTY'), incident_time=it, report_time=rt,
               file_year=year, file_url=url(year), time_basis=NOTE,
               reached_water=any(text(m.get('IF_REACHED_WATER')).upper() in ('Y','YES') for m in mats),
               scope_basis='Sewage or wastewater material with reported water impact or threat.',
               duration_text=' '.join(filter(None, [text(d.get('ESTIMATED_DURATION_OF_RELEASE')),text(d.get('DURATION_UNIT'))])))
    raw['clock_note'] = (f"Incident time ({text(c.get('INCIDENT_DTG'))}): {it['wall_time'] or it['text']}; "
                         f"report received: {rt['wall_time'] or rt['text']}. {NOTE}")
    if lat is not None:
        raw['coordinate_basis'] = 'We convert the source degrees, minutes and seconds: degrees + minutes/60 + seconds/3600, signed by quadrant.'
    return stale_start(event(source_id=SOURCE_ID, source_record_id=seq, event_type='sso',
                 status='ended' if secured in ('Y','YES') else 'unknown',
                 discharger_name=call.get('RESPONSIBLE_COMPANY'),
                 npdes_permit=(row.get('INCIDENTS') or {}).get('NPDES') or None,
                 waterbody_text=d.get('BODY_OF_WATER') or None,
                 lat=lat, lon=lon, coord_source='source' if lat is not None else None,
                 started_at=normal_time(it) if occurred else None,
                 time_precision=(it['precision'] if it['zone'] else 'day') if occurred and it['wall_time'] else None,
                 reported_at=normal_time(rt), fetched_at=fetched_at,
                 material='; '.join(dict.fromkeys(text(m.get('NAME_OF_MATERIAL')) for m in mats)) or None,
                 volume_gal=vol, volume_text='; '.join(' '.join(filter(None,[text(m.get('AMOUNT_OF_MATERIAL')),text(m.get('UNIT_OF_MEASURE'))])) for m in mats) or None,
                 authority='U.S. Coast Guard National Response Center', source_url=url(year), raw=raw,
                 parse_error='Incident time could not be read; source value retained.' if not it['wall_time'] else None))


def document_order(record):
    raw = record.get('raw') or {}
    return (int(raw.get('file_year') or 0), raw.get('document_modified_at') or '')


def older_document(current, previous):
    current_time = (current.get('raw') or {}).get('document_modified_at')
    previous_time = (previous.get('raw') or {}).get('document_modified_at')
    if current_time and previous_time:
        return current_time < previous_time
    return document_order(current) < document_order(previous)


def merge_records(previous, current):
    # Absence, including a previously withdrawn foreign row, is never a retraction.
    out = {r['event_id']: r for r in previous}
    for r in current:
        old = out.get(r['event_id'])
        if old and older_document(r, old):
            continue
        out[r['event_id']] = r
    return sorted(out.values(), key=lambda r: r['source_record_id'])


def apply_rows(previous, joined, year, at, modified=None):
    """A complete same-SEQNOS row can correct facts; absent joins/blank cells cannot.

    Validate the whole read before accepting any correction. Missing previously
    present sheets or material rows make this a failed read, retried on schedule.
    """
    known = {e['source_record_id']: e for e in previous}
    for row in joined:
        old = known.get(text(row['INCIDENT_COMMONS']['SEQNOS']))
        if not old:
            continue
        for sheet in SHEETS:
            prior = old['raw'].get(sheet)
            if prior and (not row.get(sheet) or
                          (isinstance(prior, list) and len(row[sheet]) < len(prior))):
                raise ValueError('NRC read lost previously joined rows')
    current = []
    for source_row in joined:
        row = deepcopy(source_row)
        old = known.get(text(row['INCIDENT_COMMONS']['SEQNOS']))
        if old:
            for sheet in SHEETS:
                prior = old['raw'].get(sheet)
                if isinstance(prior, dict):
                    row[sheet] = {**prior, **{k:v for k,v in row.get(sheet, {}).items() if text(v)}}
                elif isinstance(prior, list):
                    # These workbooks publish no measurement ID. Only a unique
                    # material name can join cells; repeated names are ambiguous.
                    names = Counter(text(m.get('NAME_OF_MATERIAL')) for m in prior)
                    incoming = Counter(text(m.get('NAME_OF_MATERIAL')) for m in row[sheet])
                    if (any(n > 1 for n in names.values()) or any(n > 1 for n in incoming.values())):
                        if row[sheet] != prior:
                            raise ValueError('NRC changed material rows have no unique measurement identity')
                        continue
                    old_mats = {text(m.get('NAME_OF_MATERIAL')):m for m in prior}
                    merged = []
                    for m in row[sheet]:
                        previous_material = old_mats.get(text(m.get('NAME_OF_MATERIAL')), {})
                        if amount(previous_material) is not None and text(m.get('AMOUNT_OF_MATERIAL')) == '0':
                            raise ValueError('NRC unknown quantity cannot replace a saved measurement')
                        merged.append({**previous_material, **{k:v for k,v in m.items() if text(v)}})
                    row[sheet] = merged
        selected = in_scope(row)
        why = withdrawal_reason(row) if old and not selected else None
        if not selected and not why:
            continue
        e = to_record(row, year, at)
        if modified:
            e['raw']['document_modified_at'] = modified
        if old and older_document(e, old):
            continue
        if old:
            history = deepcopy(old['raw'].get('_nrc_history') or [])
            facts = ('status', 'started_at', 'ended_at', 'reported_at', 'waterbody_text', 'lat', 'lon',
                     'material', 'volume_gal', 'volume_text', 'npdes_permit', 'discharger_name')
            description_changed = (e['raw']['INCIDENT_COMMONS'].get('DESCRIPTION_OF_INCIDENT') !=
                                   old['raw'].get('INCIDENT_COMMONS', {}).get('DESCRIPTION_OF_INCIDENT'))
            place_changed = any(e['raw'].get(k) != old['raw'].get(k) for k in ('state', 'municipality', 'county'))
            if description_changed or place_changed or any(e.get(k) != old.get(k) for k in facts):
                history.append({k:deepcopy(v) for k,v in old.items() if k != 'raw'} | {
                    'raw':{k:deepcopy(v) for k,v in old['raw'].items() if k != '_nrc_history'}})
            if history:
                e['raw']['_nrc_history'] = history
        if why:
            e['raw']['_nrc_withdrawal'] = {'reason':why, 'source_url':e['source_url'],
                                         'source_record_id':e['source_record_id'], 'fetched_at':at}
            e.update(volume_gal=None, volume_text=None, water_slugs=[], duplicate_of=None)
        current.append(e)
    return merge_records(previous, current), len(current)


def norm(v):
    return re.sub(r'[^a-z0-9]', '', text(v).lower())


def operator(e):
    v = text(e.get('discharger_name'))
    # Published ALCOSAN name and the existing feed's name with its acronym.
    return norm(re.sub(r'\s*\(ALCOSAN\)\s*$', '', v, flags=re.I))


def city(e):
    raw = e.get('raw') or {}
    for k in ('municipality', 'city', 'LOCATION_NEAREST_CITY', 'Location City', 'City'):
        if raw.get(k): return norm(raw[k])
    # Existing ALCOSAN news records explicitly identify this Pittsburgh plant.
    if e.get('source_id') == 'pa-alcosan' and e.get('discharger_id') == 'pa-alcosan' and '/news/' in text(e.get('source_url')):
        return 'pittsburgh'
    return ''


def state(e):
    r = e.get('raw') or {}
    return text(r.get('state') or r.get('LOCATION_STATE') or e.get('state') or text(e.get('npdes_permit'))[:2] or text(e.get('source_id'))[:2]).upper()


def day(e):
    return text(e.get('started_at'))[:10]


CITED = re.compile(r'\bNRC(?:\s+(?:REPORT|INCIDENT|NUMBER|NO|ID|SEQNOS))*(?:\s*[#:.-]?\s*)(\d{6,8})\b', re.I)


def citations(value):
    out = set()
    if isinstance(value, dict):
        out.update(value.get('_nrc_citations') or [])
        for k, v in value.items():
            if 'nrc' in k.lower() and re.fullmatch(r'\d{6,8}', text(v)):
                out.add(text(v))
            out.update(citations(v))
    elif isinstance(value, list):
        for v in value:
            out.update(citations(v))
    elif isinstance(value, str):
        out.update(CITED.findall(value))
    return out


def link_records(records, others, duplicates=None):
    """Unique cited NRC id or exact day + municipality + operator, never city/day alone.

    Existing county/CIWQS/Cal OES links and Ohio status duplicates resolve to their
    existing terminal event. A missing target or cycle is not a link.
    """
    by_id = {e['event_id']: e for e in others}
    links = dict(duplicates or {})
    links.update({e['event_id']:e['duplicate_of'] for e in others if e.get('duplicate_of')})
    def root(eid):
        seen = set()
        while eid in links:
            if eid in seen: return None
            seen.add(eid); eid = links[eid]
        return eid if eid in by_id else None
    cited, same = defaultdict(set), defaultdict(set)
    for e in others:
        if e.get('event_type') not in ('sso','cso','bypass','blended','plant_bypass','unknown') or e.get('time_precision') in ('month','year') or e.get('_fixture'):
            continue
        end = root(e['event_id'])
        if not end: continue
        for seq in citations(e.get('raw') or {}):
            cited[seq].add(end)
        if day(e) and operator(e) and city(e):
            same[(day(e),state(e),city(e),operator(e))].add(end)
    for e in records:
        e['duplicate_of'] = None
        raw = e['raw']
        raw['_placement'] = 'named_water_only'
        for k in ('_other_source_record','_duplicate_basis'):
            raw.pop(k, None)
        if raw.get('_nrc_withdrawal'):
            continue
        choices = cited.get(e['source_record_id'], set())
        basis = 'The other report cites this NRC report number.'
        if not choices:
            choices = same.get((day(e),state(e),city(e),operator(e)), set()) if day(e) and city(e) and operator(e) else set()
            basis = 'Same incident calendar date, state, municipality and responsible operator; one matching event.'
        if len(choices) == 1:
            e['duplicate_of'] = next(iter(choices))
            raw.update(_other_source_record=e['duplicate_of'], _duplicate_basis=basis)

    # NRC update narratives cite earlier NRC identities. Only link backwards to a
    # report actually retained, then follow its already established external link.
    nrc = {e['source_record_id']: e for e in records}
    for e in sorted(records, key=lambda e: int(e['source_record_id'])):
        if e.get('duplicate_of') or e['raw'].get('_nrc_withdrawal'):
            continue
        desc = text(e['raw'].get('INCIDENT_COMMONS', {}).get('DESCRIPTION_OF_INCIDENT'))
        if re.search(r'\b(?:new incident|(?:occurred|happened) again|reoccur\w*|recurr\w*)\b', desc, re.I):
            continue
        refs = set()
        for sentence in sentences(desc):
            if current_sentence(sentence) and re.search(r'\b(?:update|correction|corrects|amendment|duplicate)\b', sentence, re.I):
                refs.update(citations(sentence))
        refs = {k for k in refs if k in nrc and int(k) < int(e['source_record_id'])}
        if len(refs) == 1:
            original = nrc[next(iter(refs))]
            e['duplicate_of'] = original.get('duplicate_of') or original['event_id']
            e['raw'].update(_other_source_record=e['duplicate_of'],
                            _duplicate_basis='The NRC update cites this earlier NRC report number.')


def detail_links(events):
    """Source-stated supplemental volume, only along established NRC duplicate links.

    Uses the existing later_volume presentation, with the NRC citation. It makes no
    chronological claim: the label and basis explicitly say other-source volume.
    No overwriting or choosing among conflicting NRC reports.
    """
    by_id = {e['event_id']: e for e in events}
    grouped = defaultdict(list)
    for e in events:
        if e.get('source_id') == SOURCE_ID and e.get('duplicate_of') in by_id:
            grouped[e['duplicate_of']].append(e)
    out = {}
    for eid, reports in grouped.items():
        refs = [{'event_id':e['event_id'],'source_id':SOURCE_ID,'relation':'other_source',
                 'report_kind':'NRC incident report'} for e in reports]
        out[eid] = {'linked_records':refs}
        target = by_id[eid]
        volumes = [e for e in reports if e.get('volume_gal') is not None]
        if target.get('volume_gal') is None and not target.get('volume_text') and len(volumes) == 1:
            e = volumes[0]
            out[eid]['later_volume'] = {'event_id':e['event_id'],'source_id':SOURCE_ID,
                'source_url':e['source_url'],'source_record_id':e['source_record_id'],
                'volume_gal':e['volume_gal'],'volume_text':e['volume_text'],
                'report_kind':'NRC report of the same incident', 'reported_at':e.get('reported_at'),
                'basis':e['raw'].get('_duplicate_basis'), 'volume_qualifier': 'reported to the NRC'}
    return out


def counts(records):
    out = {k:{} for k in ('file_year','incident_year','state_year')}
    for e in records:
        raw=e['raw']; year=text((raw.get('incident_time') or {}).get('wall_time'))[:4] or 'unknown'
        for group,key in [('file_year',text(raw['file_year'])),('incident_year',year),('state_year',f"{state(e)} {year}")]:
            c=out[group].setdefault(key,{'total':0,'new':0,'linked':0,'linked_existing':0,'linked_nrc':0})
            c['total']+=1; c['linked' if e.get('duplicate_of') else 'new']+=1
            if e.get('duplicate_of'):
                c['linked_nrc' if e['duplicate_of'].startswith(SOURCE_ID+':') else 'linked_existing']+=1
    return {k:dict(sorted(v.items())) for k,v in out.items()}


class PartInterrupted(requests.exceptions.ChunkedEncodingError):
    """A ranged part that did not arrive whole (a reset mid-body)."""


def transient(exc):
    """A failure to get an answer, retried soon: a refused connection, a reset or TLS failure during setup, a DNS
    or unreachable failure, a timeout, a body cut short, HTTP 429 or 5xx. Not transient (they wait FAILED_RETRY):
    an HTTP refusal (403), another 4xx, a certificate failure, a bot check, an answer that is not a workbook."""
    words = str(exc)
    if re.search(r'certificate verify failed|CERTIFICATE_VERIFY_FAILED|bot check', words, re.I):
        return False
    if 'incomplete response' in words:
        return True
    kind = error_category(exc)
    shared = re.match(r'(HTTP \d{3}|[a-z]+) at ', words)
    if shared and any(c.__name__ == 'ProxyFetchError' for c in type(exc).__mro__):
        kind = shared.group(1)          # the shared transport's fixed words: "<kind> at <host>"
    if kind in TRANSIENT_KINDS:
        return True
    if kind.startswith('HTTP '):
        code = int(kind[5:])
        return code == 429 or 500 <= code <= 599
    return False


def retry_after_seconds(value, now=None):
    """Seconds asked by a Retry-After header (delta-seconds or an HTTP date), at most FAILED_RETRY; None when absent
    or not valid. A date already past asks for no wait."""
    v = text(value)
    if not v:
        return None
    if re.fullmatch(r'\d{1,12}', v):
        seconds = int(v)
    else:
        try:
            when = parsedate_to_datetime(v)
        except (TypeError, ValueError, IndexError, OverflowError):
            return None
        if when is None:
            return None
        when = when if when.tzinfo else when.replace(tzinfo=UTC)
        seconds = (when - (now or datetime.now(UTC))).total_seconds()
    return int(min(max(0, seconds), FAILED_RETRY.total_seconds()))


def _span(response):
    m = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)', (response.headers.get('Content-Range') or '').strip())
    return tuple(int(g) for g in m.groups()) if m else None


def fetch_year(year, headers, *, get=None, sleep=time.sleep):
    """One annual workbook in ranged parts, joined only under a strong ETag (If-Range): a Last-Modified date or a weak
    ETag cannot tell two versions written in the same second apart, so without a strong ETag the whole file comes
    in one request. A part that fails to arrive, or arrives as a different range than asked, is asked again
    (BODY_RETRIES), from where the body stopped. A 429 or 503 with a valid Retry-After longer than the next in-run
    wait ends the read: the exception carries retry_after (seconds) for the year's retry clock. The first part
    carries the conditional headers; a server that ignores ranges answers the whole file."""
    get = get or requests.get

    def ask(extra, start=None, end=None, total=None, allowed=(200, 206, 304)):
        asked = []

        def note(response, *args, **kwargs):
            # Read before the shared transport may replace a refusal with its safe response (no headers).
            if response.status_code in RETRY_AFTER_CODES:
                asked.append(response.headers.get('Retry-After'))
        for attempt in range(BODY_RETRIES + 1):
            asked.clear()
            try:
                r = http_get(url(year), get=get, source_id=SOURCE_ID, headers={**HEADERS, **extra}, timeout=(30, 180),
                             hooks={'response': [note]})
                if r.status_code != 304:
                    r.raise_for_status()
                if r.status_code not in allowed:
                    raise PartInterrupted(f'NRC answered HTTP {r.status_code} to a part request')
                span = _span(r) if r.status_code == 206 else None
                if r.status_code == 206 and (
                        not span or len(r.content) != span[1] - span[0] + 1 or span[0] != start
                        or span[1] != min(end, span[2] - 1) or (total is not None and span[2] != total)):
                    raise PartInterrupted('NRC answered a different part of the workbook')
                return r, span
            except requests.RequestException as exc:
                if not transient(exc):
                    raise
                response = getattr(exc, 'response', None)
                header = response.headers.get('Retry-After') if response is not None else None
                later = retry_after_seconds(header if header is not None else (asked[-1] if asked else None))
                if later is not None:
                    exc.retry_after = later
                if attempt == BODY_RETRIES or (later is not None and later > 10 * (attempt + 1)):
                    raise
                sleep(10 * (attempt + 1))

    first, span = ask({**headers, 'Range': f'bytes=0-{CHUNK_BYTES - 1}'}, 0, CHUNK_BYTES - 1)
    if first.status_code != 206:
        return first.status_code, first.content, dict(first.headers)
    meta = dict(first.headers)
    etag = meta.get('ETag') or ''
    strong = etag if etag.startswith('"') else None      # W/"..." is weak; a date is no validator for joining
    total = span[2]
    if total > span[1] + 1 and not strong:
        whole, _ = ask(headers, allowed=(200, 304))       # the whole file at once
        return whole.status_code, whole.content, dict(whole.headers)
    body = bytearray(first.content)
    while len(body) < total:
        start = len(body)
        end = min(start + CHUNK_BYTES, total) - 1
        r, _ = ask({'Range': f'bytes={start}-{end}', 'If-Range': strong}, start, end, total, allowed=(200, 206))
        if r.status_code == 200:          # changed since the first part: this is the whole new file
            return 200, r.content, dict(r.headers)
        body += r.content
    return 200, bytes(body), meta


def _when(value):
    try:
        t = datetime.fromisoformat(str(value or '').replace('Z', '+00:00'))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def retry_time(cache):
    """The year's retry clock. A connection failure saved before backoff existed (a week-long clock) is retried
    TRANSIENT_FIRST after that attempt."""
    retry = _when(cache.get('retry_after'))
    last = _when(cache.get('last_attempt_at'))
    if (retry and last and 'transport_failures' not in cache
            and TRANSIENT_TEXT.search(cache.get('error') or '')):
        retry = min(retry, last + TRANSIENT_FIRST)
    return retry


def not_posted(exc, year, cache, now):
    """Whether a failed read means the Center has not posted the year's workbook yet: the current year, never read
    complete, answered with HTTP 404 or with the placeholder workbook (placeholder). On 2027-01-01 the Center
    answered CY27 with HTTP 200 and a placeholder of three default worksheets dated 2024-04-18. Either answer for a
    past year or for a year read complete before is a fault, as is a workbook with some of the Center's worksheets
    and any other workbook with none of them."""
    return bool(year == now.year and not cache.get('complete')
                and (error_category(exc) == 'HTTP 404' or getattr(exc, 'placeholder', False) is True))


def mark_not_posted(cache, now, at):
    """A year not posted yet: no error, asked again after NOT_POSTED_RETRY, not_posted_at kept until a read."""
    cache.update(not_posted_at=at, retry_after=(now + NOT_POSTED_RETRY).isoformat())
    for k in ('error', 'transport_failures', 'worksheets_found'):
        cache.pop(k, None)


def note_worksheets(cache, exc):
    """Keep, beside a saved fault, how many of the Center's worksheets the refused workbook held."""
    found = getattr(exc, 'worksheets_found', None)
    if found is None:
        cache.pop('worksheets_found', None)
    else:
        cache['worksheets_found'] = found


def saved_before_not_posted(cache, year, now):
    """A fault saved on the current year, never read complete, in the words of an incomplete workbook or of HTTP 404,
    with no count of the worksheets found: it was saved before those answers could mean not posted yet, so the year
    is asked again at the next run."""
    return bool(year == now.year and not cache.get('complete') and 'worksheets_found' not in cache
                and re.search(r'NRC workbook is incomplete or empty|HTTP 404', cache.get('error') or ''))


def run(argv=None, *, fetch=None, now=None, out_path=None, state_path=None, sleep=time.sleep):
    if fetch is None:
        with requests.Session() as session:
            return run(argv, fetch=lambda year, headers: fetch_year(year, headers, get=session.get, sleep=sleep),
                       now=now, out_path=out_path, state_path=state_path, sleep=sleep)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--backfill',action='store_true'); p.add_argument('--force',action='store_true')
    p.add_argument('--from-dir',type=Path); p.add_argument('--since-year',type=int,default=2014)
    args=p.parse_args(argv)
    now=now or datetime.now(UTC); at=now.isoformat(timespec='seconds').replace('+00:00','Z')
    out_path=Path(out_path or EVENTS_DIR/f'{SOURCE_ID}.json')
    state_path=Path(state_path or BUILD_DIR/f'{SOURCE_ID}-state.json')
    saved=read_json(state_path,{}) or {}; years=saved.setdefault('years',{})
    previous=read_json(out_path,{}) or {}; records=[stale_start(r) for r in previous.get('records',[])]
    wanted=list(range(args.since_year,now.year+1)) if args.backfill or args.from_dir else [now.year]
    # Retry unfinished backfill years after partial reads or an interrupted run.
    if args.backfill or args.from_dir or not previous:
        saved['backfill_requested']=True
    if saved.get('backfill_requested'):
        wanted=list(range(args.since_year,now.year+1))
    errors=[]; read=[]; attempted=False; missing_tried=0
    # This year first: it is the one that changes. Then the oldest unread year.
    for year in sorted(wanted, key=lambda y: (y != now.year, y)):
        cache=years.setdefault(str(year),{})
        checked=_when(cache.get('checked_at'))
        retry=retry_time(cache)
        if retry and now < retry and not (args.force or args.from_dir or saved_before_not_posted(cache, year, now)):
            continue
        due=(args.force or args.from_dir or checked is None or not out_path.exists() or (retry is not None and now >= retry)
             or ((year==now.year or (year==now.year-1 and now.month==1))
                 and (now-checked>=timedelta(days=7) or checked>now)))
        if not due: continue
        if not cache.get('complete') and not args.from_dir:
            if missing_tried >= MAX_MISSING_PER_RUN: continue
            missing_tried += 1
        if attempted and not args.from_dir: sleep(GAP_SECONDS)
        attempted=True
        try:
            headers={}
            if cache.get('etag'): headers['If-None-Match']=cache['etag']
            if cache.get('last_modified'): headers['If-Modified-Since']=cache['last_modified']
            if args.from_dir:
                content=(args.from_dir/f'CY{year%100:02d}.xlsx').read_bytes(); code=200; response_headers={}
            else:
                code,content,response_headers=fetch(year,headers)
            if code==304:
                if not previous or not cache.get('complete'): raise ValueError('NRC returned unchanged without a complete saved read')
            else:
                joined=read_workbook(content)
                modified = response_headers.get('Last-Modified')
                if modified:
                    modified = parsedate_to_datetime(modified).astimezone(UTC).isoformat()
                records, selected = apply_rows(records,joined,year,at,modified)
                kept=save_raw(SOURCE_ID,content,f'{year}.xlsx') if not args.from_dir else None
                cache.update(complete=True, incident_rows=len(joined),selected_rows=selected,
                             etag=response_headers.get('ETag'),last_modified=response_headers.get('Last-Modified'))
                # The saved copy of this answer, beside its validator: the farm waste reader of the same workbooks
                # reads a copy only when it is the one recorded here (fed_nrc_farm_waste.sewage_copy).
                for k in ('raw_file','bytes','sha256'): cache.pop(k,None)
                if kept: cache.update(raw_file=kept.name,bytes=len(content),sha256=hashlib.sha256(content).hexdigest())
            for k in ('retry_after','error','transport_failures','not_posted_at','worksheets_found'): cache.pop(k,None)
            cache['checked_at']=at; read.append(year)
            # Checkpoint records before validators so a process cap cannot skip
            # an annual file whose records were never saved.
            write_events(SOURCE_ID,records,ok=False,error='NRC refresh in progress',
                         meta={'registry_ids':[SOURCE_ID],'years':years},path=out_path,partial=True)
            write_json(state_path,saved)
        except Exception as exc:
            if not_posted(exc, year, cache, now):
                mark_not_posted(cache, now, at); write_json(state_path, saved)
                continue
            soon=transient(exc)
            try: failures=max(0,int(cache.get('transport_failures') or 0))+1 if soon else 0
            except (TypeError, ValueError): failures=1
            # Cap the exponent before multiplying: a long outage must not overflow timedelta before state is saved.
            wait=min(TRANSIENT_FIRST*2**min(failures-1,TRANSIENT_EXPONENT_MAX),TRANSIENT_MAX) if soon else FAILED_RETRY
            later=getattr(exc,'retry_after',None)
            if soon and later: wait=max(wait,timedelta(seconds=later))   # the server's Retry-After, at least
            cache.update(last_attempt_at=at, error=error_text(exc), retry_after=(now+wait).isoformat())
            if soon: cache['transport_failures']=failures
            else: cache.pop('transport_failures',None)
            note_worksheets(cache, exc)
            errors.append(f'{year}: {cache["error"]}')
            write_json(state_path,saved)
            # The host is not answering: the other years wait for the next run.
            if soon and not args.from_dir: break
    if not attempted: return 0
    errors=[f'{year}: {cache["error"]}' for year,cache in years.items() if cache.get('error')]
    saved.update(last_attempt_at=at,errors=errors); write_json(state_path,saved)
    # A year with a current error is missing, whatever it answered before.
    waiting=[y for y in [now.year] if not years.get(str(y),{}).get('complete') and years.get(str(y),{}).get('not_posted_at')
             and not years.get(str(y),{}).get('error')]
    missing=[y for y in range(args.since_year,now.year+1) if not years.get(str(y),{}).get('complete') and y not in waiting]
    unread=[y for y in missing if not years.get(str(y),{}).get('error')]
    meta={'registry_ids':[SOURCE_ID], 'years':years,'counts':counts(records), 'time_basis':NOTE,
          'scope':'Sewage/wastewater materials reported reaching or threatening water; not a complete overflow inventory.',
          'backfill_from':args.since_year,'missing_years':missing}
    problems=errors+([f'{len(unread)} annual files not read yet'] if unread else [])
    write_events(SOURCE_ID,records,ok=not problems,error='; '.join(problems) or None,meta=meta,path=out_path,
                 partial=bool(problems and read))
    print(f'{SOURCE_ID}: {len(records)} reports; years read {read}; {len(errors)} errors; '
          f'{len(missing)} annual files missing'+''.join(f'; {y} not posted yet' for y in waiting))
    return int(bool(problems))


if __name__ == '__main__':
    raise SystemExit(run())
