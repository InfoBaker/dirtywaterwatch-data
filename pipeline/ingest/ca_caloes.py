"""Cal OES public spill spreadsheets: sewage reaching or threatening water.

Public dashboard file links are discovered without authentication. Files are checked at most daily and
conditionally fetched; the public-sharing creation timestamp is publication evidence,
never an incident/report date. Missing reports survive both outages and disappearing files.
One event per control number; updates and each file's citation stay in raw.reports.
No default text redaction. Requested removals use the shared private removal service.
Run: python -m ingest.ca_caloes [--since-year 2024] [--file workbook.xlsx]
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
from functools import lru_cache
import io
import html
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlparse
import xml.etree.ElementTree as ET
import zipfile
from zoneinfo import ZoneInfo

import requests
from common import BUILD_DIR, EVENTS_DIR, HEADERS, error_text, event, now_iso, read_json, save_raw, write_events, write_json
from ingest.ny_sprtk import _shared_strings, _sheets, _col, NS

SOURCE_ID = 'ca-caloes-spill-reports'
INDEX_URL = 'https://p.veoci.com/SpillReleases'
HISTORY_URL = ('https://www.caloes.ca.gov/office-of-the-director/operations/response-operations/'
               'fire-rescue/hazardous-materials/spill-release-reporting/')
DASHBOARD_URL = ('https://veoci.com/api/v2/classic/p/dashboardkey/7q4z24sxqb'
                 '?containerId=&_pds=false&translate=true&requiresAccess=false')
CACHE_DIR = BUILD_DIR / 'ca-caloes-files'
STATE_FILE = BUILD_DIR / 'ca-caloes-state.json'
STATE_MAX_BYTES = 64_000
PULL_INTERVAL = timedelta(days=1)
TZ = ZoneInfo('America/Los_Angeles')
CIWQS_SOURCES = ('ca-swrcb-ciwqs-spills-flatfile', 'ca-swrcb-ciwqs-sso-2006-order',
                 'ca-swrcb-ciwqs-plps', 'ca-swrcb-ciwqs-plsd')


def text(value):
    return str(value).strip() if value is not None else ''


def control(value):
    m = re.fullmatch(r"'?\s*(\d{2}|\d{4})\s*-\s*(\d{1,6})", text(value))
    return f'{m[1][-2:]}-{int(m[2]):04d}' if m else None


def walk(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v)
    elif isinstance(obj, str) and obj.startswith(('{', '[')):
        try:
            yield from walk(json.loads(obj))
        except ValueError:
            pass


def stamp(ms):
    if not isinstance(ms, (int, float)):
        return None
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat(timespec='seconds').replace('+00:00', 'Z')


def discover(dashboard, extension='.xlsx'):
    """Use only public download links; do not enter login-only live report views."""
    found = {}
    for item in walk(dashboard):
        url = item.get('url', '')
        if not isinstance(url, str):
            continue
        p = urlparse(url)
        if p.scheme != 'https' or p.hostname not in {'download.veoci.com', 'www.caloes.ca.gov'}:
            continue
        if not p.path.lower().endswith(extension):
            continue
        old = found.setdefault(url, {'url': url, 'published_at': None, 'file_updated_at': None})
        if item.get('created'):
            old.update(published_at=stamp(item['created']), file_updated_at=stamp(item.get('modified')))
    if not found:
        raise ValueError('public dashboard contains no spreadsheet links')
    return sorted(found.values(), key=lambda d: d['url'])


def discover_history(page):
    links = re.findall(r'href=["\']([^"\']+)', page)
    return discover({'files': [{'url': html.unescape(url)} for url in links]})


def read_rows(content):
    """Read both annual and monthly XLSX schemas, keeping all published columns.

    Decode Excel strings and numeric serials without adding clock precision. Carry cells
    only through explicit merge ranges, never across unrelated report rows.
    """
    result = []
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        ss = _shared_strings(z)
        for name, path in _sheets(z):
            root = ET.fromstring(z.read(path))
            grid = {}
            for row_index, row in enumerate(root.iter(NS + 'row'), 1):
                rn = int(row.get('r', row_index))
                for c in row.iter(NS + 'c'):
                    ref = c.get('r')
                    value = c.find(NS + 'v')
                    if c.get('t') == 'inlineStr':
                        v = ''.join(t.text or '' for t in c.iter(NS + 't'))
                    elif value is None:
                        continue
                    elif c.get('t') == 's':
                        v = ss[int(value.text)]
                    else:
                        v = value.text
                    grid[rn, _col(ref)] = text(v)
            for merge in root.iter(NS + 'mergeCell'):
                a, b = merge.get('ref').split(':')
                ar, br = int(re.search(r'\d+', a)[0]), int(re.search(r'\d+', b)[0])
                ac, bc = _col(a), _col(b)
                if (br-ar+1)*(bc-ac+1) > 100000:
                    raise ValueError('spreadsheet merge range is too large')
                for rn in range(ar, br+1):
                    for cn in range(ac, bc+1):
                        grid.setdefault((rn, cn), grid.get((ar, ac), ''))
            header_row = next((rn for (rn, cn), v in sorted(grid.items())
                               if v in ('Control#', 'Control #')), None)
            if header_row is None:
                continue
            headers = {cn: v for (rn, cn), v in grid.items() if rn == header_row}
            for rn in sorted({rn for rn, _ in grid if rn > header_row}):
                row = {h: grid[rn, cn] for cn, h in headers.items() if grid.get((rn, cn), '')}
                if control(row.get('Control#') or row.get('Control #')):
                    result.append(row)
    if not result:
        raise ValueError('spreadsheet contains no recognized control-number rows')
    return result


def local_time(value, clock=None):
    """(ISO, precision). Excel datetimes are Pacific wall clocks, not UTC.

    Blank times stay dates; zero is an explicitly supplied midnight. Ambiguous or
    nonexistent DST wall clocks stay unnormalized (raw retains the source value).
    """
    v = text(value)
    if not v:
        return None, None
    dt, precision = None, 'day'
    try:
        if re.fullmatch(r'\d+(?:\.\d+)?', v):
            n = Decimal(v)
            seconds = round(n * 86400)
            dt = datetime(1899, 12, 30) + timedelta(seconds=seconds)
            precision = 'minute' if n % 1 else 'day'
        else:
            for fmt in ('%m/%d/%Y %H:%M', '%m/%d/%Y %H:%M:%S', '%m/%d/%Y',
                        '%m/%d/%y', '%Y-%m-%d', '%Y-%b-%d', '%Y-%m-%dT%H:%M:%S'):
                try:
                    dt = datetime.strptime(v, fmt)
                    precision = 'minute' if '%H' in fmt else 'day'
                    break
                except ValueError:
                    continue
        # This modern archive includes malformed years such as 0424. Preserve
        # them in raw, without repairing the year or assigning ancient local
        # mean time. Pre-1900 dates are outside this source's reporting history.
        if dt is None or dt.year < 1900:
            return None, None
        if clock is not None and text(clock):
            c = text(clock)
            if re.fullmatch(r'0?\.\d+', c):
                minutes = round(Decimal(c) * 1440)
                h, m = divmod(minutes, 60)
            elif re.fullmatch(r'\d{1,4}', c):
                h, m = divmod(int(c), 100)
            elif re.fullmatch(r'\d{1,2}:\d{2}(?::00)?', c):
                h, m = map(int, c.split(':')[:2])
            else:
                return dt.date().isoformat(), 'day'
            dt = dt.replace(hour=h, minute=m, second=0)
            precision = 'minute'
        if precision == 'day':
            return dt.date().isoformat(), precision
        first, second = dt.replace(tzinfo=TZ, fold=0), dt.replace(tzinfo=TZ, fold=1)
        if first.utcoffset() != second.utcoffset():
            return None, None
        return first.isoformat(timespec='seconds'), precision
    except (ValueError, OverflowError, InvalidOperation):
        return None, None


def sewage(row):
    types = ' '.join(text(row.get(k)) for k in ('Type', '1. Type', '2. Type', '3. Type',
                                               'Substance/QTY/Measure/Rate/Type'))
    substances = ' '.join(text(row.get(f'{i}. Substance')) for i in range(1,4))
    return bool(re.search(r'\bsewage\b', types + ' ' + substances, re.I))


@lru_cache(maxsize=256)
def narrative_water_text(description):
    # Reuse the existing tested reach/negation rules; no model or fuzzy geography.
    from ingest.fl_dep_pnp import text_reached
    found = text_reached(description)
    if not found:
        return None
    name, words = found
    exact = re.search(r'\s+'.join(re.escape(part) for part in name.split()), description, re.I)
    # Keep the source spelling, not the helper's spelling/capitalization repair.
    return (' '.join(exact[0].split()), words) if exact else None


def narrative_water(row):
    found = narrative_water_text(text(row.get('Description')))
    if found:
        return found
    body = text(row.get('pdf_text'))
    # Update forms repeat the original (sometimes No) water flag while their
    # dated update log explicitly reports later water entry. That is still this
    # control's published evidence, with no implied end or current confirmation.
    if 'All Updates:' in body:
        return narrative_water_text(body)
    return None


def water_evidence(row):
    flag = text(row.get('Water?') or row.get('Water')).lower()
    explicit = flag in {'yes', 'y', 'true', 'threatened', 'threat', 'potential', 'threatens water'}
    threat = re.search(r'\b(?:spill|release|sewage|wastewater)\s+(?:is\s+)?threaten(?:s|ing)?\s+[^.!?]{0,160}\b(?:water|waterway|creek|river|lake|ocean|bay|stream|pond)\b',
                       text(row.get('Description')), re.I)
    return explicit or bool(threat) or bool(narrative_water(row))


def numeric_gallons(qty, unit):
    if text(unit).lower() not in {'gallon(s)', 'gallons', 'gallon', 'gal', 'gal(s)'}:
        return None
    v = text(qty)
    if not re.fullmatch(r'(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?',v):
        return None
    return float(v.replace(',', ''))


def substance(row):
    modern = row.get('Substance/QTY/Measure/Rate/Type')
    if modern:
        # Keep inequalities, rate, type and multiple substances verbatim. Updates are
        # not a total; even an exact number may be an additional or daily quantity.
        material = re.split(r'\s[=<>]+\s', modern, maxsplit=1)[0]
        match = re.fullmatch(r'[^=<>;]+ = ([\d,.]+)\s+Gallon\(s\)\s+N/A\s+Sewage', modern, re.I)
        gallons = numeric_gallons(match[1], 'gallons') if match and row.get('Original/Update') == 'Original' else None
        return material, modern, gallons
    parts = [(text(row.get(f'{i}. Substance')), text(row.get(f'{i}. Quantity')),
              text(row.get(f'{i}. Measure'))) for i in range(1,4)]
    parts = [p for p in parts if any(p)]
    return ('; '.join(p[0] for p in parts) or None,
            '; '.join(' '.join(p[1:]).strip() for p in parts) or None,
            numeric_gallons(parts[0][1], parts[0][2]) if len(parts) == 1 else None)


def row_time(row):
    return local_time(row.get('Created') or row.get('Notified Date'))[0]


def norm_place(v):
    return re.sub(r'\W+', ' ', text(v).casefold()).strip()


def municipality(raw):
    name = norm_place(raw.get('municipality') or raw.get('City') or raw.get('city') or raw.get('CITY'))
    return name if name not in {'', 'unknown', 'na', 'n a', 'none', 'unincorporated'} else None


def link_ciwqs(records, targets):
    """Unique explicit IDs first; otherwise exact date, location, municipality, total.

    Conflicting controls or counties exclude fallback candidates. A city/agency
    alone is insufficient. Never manufacture an absent target record.
    Ambiguous matches remain separate, with candidate IDs for review.
    """
    targets = [t for t in targets if t.get('source_id') in CIWQS_SOURCES]
    by_id = {t['event_id']:t for t in targets}
    def canonical(target):
        seen = set()
        while target.get('duplicate_of') in by_id and target['event_id'] not in seen:
            seen.add(target['event_id'])
            target = by_id[target['duplicate_of']]
        return target['event_id']
    # Index the historical and current snapshots once. Repeatedly scanning the
    # full CIWQS history for every control makes an otherwise cached read slow.
    by_control, by_spill, by_facts = defaultdict(dict), defaultdict(dict), defaultdict(list)
    for target in targets:
        traw = target.get('raw') or {}
        eid = canonical(target)
        controls = re.findall(r"\b\d{2,4}\s*-\s*\d{1,6}\b", text(traw.get('caloes_control_number') or traw.get('ASSIGNED_CONTROL_NUMBER')))
        for c in controls:
            by_control[control(c)][eid] = 'the same Cal OES control number in CIWQS'
        by_spill[text(target.get('source_record_id'))][eid] = 'the CIWQS spill ID cited in the Cal OES report'
        start = target.get('started_at')
        place = norm_place(target.get('outfall_name') or traw.get('location_name'))
        volume = target.get('volume_gal')
        city = municipality(traw)
        if start and place and city and volume is not None:
            by_facts[start[:10], place, city, volume].append((eid, controls, traw))
    for r in records:
        r['duplicate_of'] = None
        raw = r['raw']
        raw.pop('_duplicate_basis', None)
        raw.pop('_duplicate_candidates', None)
        cited = set(re.findall(r'\bCIWQS\s+(?:spill\s+)?(?:ID|number|#)\s*[:#]?\s*(\d+)\b',
                               text(raw.get('Description')) + ' ' + ' '.join(text(x['row'].get('Description')) for x in raw.get('reports', [])), re.I))
        explicit = dict(by_control.get(r['source_record_id'], {}))
        for spill_id in cited:
            for eid, basis in by_spill.get(spill_id, {}).items():
                explicit.setdefault(eid, basis)
        start = r.get('started_at')
        place = norm_place(raw.get('Location'))
        exact = {}
        for eid, controls, traw in by_facts.get(((start or '')[:10], place, municipality(raw), r.get('volume_gal')), []):
            if any(control(c) != r['source_record_id'] for c in controls):
                continue
            county = norm_place(raw.get('county') or raw.get('County'))
            target_county = norm_place(traw.get('county') or traw.get('COUNTY'))
            if county and target_county and county != target_county:
                continue
            exact[eid] = 'the same incident date, exact location, municipality and stated total gallons'
        matches = explicit or exact
        if len(matches) == 1:
            eid, basis = next(iter(matches.items()))
            r['duplicate_of'] = eid
            raw['_duplicate_basis'] = f'We link this report to {eid}: {basis}.'
        elif matches:
            raw['_duplicate_candidates'] = sorted(matches)


def file_period(url):
    name = unquote(urlparse(url).path).split('/')[-1].lower()
    years = re.findall(r'\b20\d{2}\b', name)
    months = re.findall(r'\b(?:jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*)\b', name)
    return (tuple(years), tuple(m[:3] for m in months))


def section(value, start, end):
    m = re.search(start + r'(.*?)' + end, value, re.S | re.I)
    return m[1] if m else ''


def column(lines, label, data_lines):
    """Read one labeled column from the PDF's fixed-layout text.

    Header labels wrap and may start slightly to the right of their data. Recover
    the complete word at that position, then stop at the next multi-space gutter.
    Unknown templates keep their text rather than guessing a value.
    """
    matches = [(i, re.search(label, line, re.I)) for i, line in enumerate(lines)]
    found = next(((i, m) for i,m in matches if m), None)
    if not found:
        return None
    _, match = found
    x = match.start()
    values = []
    for line in data_lines:
        if x >= len(line):
            continue
        left = x
        while left > 0 and not line[left-1].isspace() and not line[left].isspace():
            left -= 1
        if len(line[left:]) - len(line[left:].lstrip()) > 4:
            continue
        tail = line[left:].lstrip()
        if tail:
            values.append(re.split(r'\s{2,}', tail, maxsplit=1)[0].strip())
    return ' '.join(values) or None


def pdf_page(page):
    """Use PDF text coordinates for table cells; wrapped columns must not bleed.

    The forms' text stream is in cell order. Keep that order for fragments (PDF
    fonts may split a word), and use the printed column headers as cell bounds.
    """
    tokens = []
    def visit(value, cm, tm, font, size):
        if value.strip():
            tokens.append((value, tm[4], tm[5]))
    body = page.extract_text(visitor_text=visit)
    fields = {}
    def region(start, end):
        a = next((i for i,t in enumerate(tokens) if start in t[0]), None)
        if a is None:
            return []
        b = next((i for i in range(a+1,len(tokens)) if end in tokens[i][0]), len(tokens))
        return tokens[a+1:b]
    def anchor(ts, prefix):
        return next((t for t in ts if t[0].strip().startswith(prefix)), None)
    def cell(ts, left, right, ymax):
        if left is None:
            return None
        x = left[1]
        end = right[1] if right else float('inf')
        parts, last_y = [], None
        for value, tx, ty in ts:
            if x-0.5 <= tx < end-0.5 and ty < ymax:
                # Font fragments on one baseline belong together; separate
                # lines in a wrapped cell still have a word boundary.
                if last_y is not None and abs(ty-last_y) > 1:
                    parts.append(' ')
                parts.append(value)
                last_y = ty
        value = ''.join(parts)
        return ' '.join(value.split()) or None
    incident = region('4. INCIDENT DESCRIPTION:', '5. SUSPECTED')
    first_date = next((t for t in incident if re.match(r'^(?:\d{1,2}/|\d{4}-[A-Za-z]{3}-)', t[0].strip())), None)
    if first_date:
        ix = incident.index(first_date)
        headers = incident[:ix]
        date_a, time_a, site_a = anchor(headers,'a. DA'), anchor(headers,'b.'), anchor(headers,'c. SITE')
        cause_a, inj_a = anchor(headers,'d.'), anchor(headers,'e. INJURIES')
        ymax = min((t[2] for t in headers), default=first_date[2]+1)-1
        date_value = cell(incident,date_a,time_a or cause_a,ymax)
        if date_value:
            date_value = date_value.replace(' ', '')
            if re.fullmatch(r'(?:\d{1,2}/\d{1,2}/\d{4}|\d{4}-[A-Za-z]{3}-\d{1,2})',date_value):
                fields['Incident Date'] = date_value
        clock = cell(incident,time_a,site_a or cause_a,ymax)
        if clock and re.fullmatch(r'\d{1,2}:\d{2}',clock):
            fields['Time'] = clock
        cause = cell(incident,cause_a,inj_a,ymax)
        if cause:
            fields['CAUSE'] = cause
    water = region('h. ST', '3. a. INCIDENT LOCA')
    first_value = next((t for t in water if re.match(r'^(?:Not Stopped|Stopped|Unknown\b)',t[0].strip())),None)
    if first_value:
        headers = water[:water.index(first_value)]
        ja = anchor(headers,'j.')
        ka = anchor(headers,'k.')
        candidates = [a for a in (anchor(headers,'l.'), anchor(headers,'M.'), anchor(headers,'m.')) if a]
        la = None
        for a in candidates:
            start = headers.index(a)
            end = next((i for i in range(start+1,len(headers)) if re.match(r'^[a-zA-Z]\.',headers[i][0].strip())),len(headers))
            if 'KNOWN' in ''.join(t[0] for t in headers[start:end]):
                la = a
                break
        ma = next((a for a in candidates if la and a[1]>la[1]),None)
        ymax = min((t[2] for t in headers),default=first_value[2]+1)-1
        name = cell(water,ja,ka,ymax)
        impact = cell(water,la,ma,ymax)
        if name:
            fields['Water Way'] = name
        if impact:
            fields['known_impact'] = impact
    party = region('5. SUSPECTED RESPONSIBLE PARTY:', '6. NOTIFICATION')
    name_a, agency_a, phone_a = anchor(party,'a. NAME:'),anchor(party,'b. AGENCY:'),anchor(party,'c. PHONE#')
    address_a = anchor(party,'e. MAIL')
    zip_a = anchor(party,'h. ZIP:')
    if name_a and zip_a:
        header_end = party.index(zip_a)+1
        headers = party[:header_end]
        ymax = min(t[2] for t in headers)-1
        name = cell(party,name_a,agency_a or address_a,ymax)
        agency = cell(party,agency_a,phone_a,ymax)
        if agency or name:
            fields['Responsible Party'] = agency or name
    location = section(body,r'3\.\s*a\. INCIDENT LOCATION:',r'\n\s*(?:b\. CITY:|4\. INCIDENT DESCRIPTION:)')
    if location:
        fields['Location'] = ' '.join(location.split())
    return {'text': body, 'fields': fields}


def parse_pdf_pages(pages, url):
    """Structured original fields plus full published forms, keyed by control.

    An UPDATE may repeat the original facts and an entire update log. Keep the last
    full form encountered for a control, with exact source page citation. Do not
    infer an end from stopped/contained, cleanup status or narrative prose.
    """
    blocks, current = [], None
    for number, page in enumerate(pages, 1):
        explicit = page.get('fields') if isinstance(page, dict) else None
        page = page['text'] if isinstance(page, dict) else page
        match = re.search(r'CONTROL#:\s*(\d{2}\s*-\s*\d+)', page)
        if match:
            if current:
                blocks.append(current)
            current = {'sid': control(match[1]), 'page': number, 'pages': [page], 'fields': explicit,
                       'field_sources': {k:f'{url}#page={number}' for k in (explicit or {})}}
        elif current:
            current['pages'].append(page)
            if explicit is not None:
                current['fields'] = {**(current.get('fields') or {}), **explicit}
                current['field_sources'].update({k:f'{url}#page={number}' for k in explicit})
    if current:
        blocks.append(current)
    result = {}
    for block in blocks:
        body = '\n'.join(block['pages'])
        fields = {'pdf_text': body, 'pdf_source_url': f'{url}#page={block["page"]}'}
        reported = re.search(r'DATE/TIME:\s*(\d{2}/\d{2}/\d{4}\s+\d{2}:\d{2})', body)
        if reported:
            fields['pdf_reported_at'] = reported[1]
        incident = section(body, r'4\. INCIDENT DESCRIPTION:', r'5\. SUSPECTED RESPONSIBLE PARTY:')
        lines = incident.splitlines()
        ix = next((i for i,line in enumerate(lines) if re.match(r'^\s*\d{1,2}/\d{1,2}/', line)), None)
        if ix is not None:
            header, values = lines[:ix], lines[ix:]
            date_text = column(header, r'a\. DATE:', values)
            # Date columns frequently wrap the year onto a second line.
            date_text = re.sub(r'\s+', '', date_text or '')
            if re.fullmatch(r'\d{1,2}/\d{1,2}/\d{4}', date_text):
                fields['Incident Date'] = date_text
            time_text = column(header, r'(?:b\.\s*)?TIME \(Military\):', values)
            if time_text and re.fullmatch(r'\d{1,2}:\d{2}', time_text):
                fields['Time'] = time_text
            cause = column(header, r'(?:d\.\s*)?REPORTED', values)
            if cause:
                fields['CAUSE'] = cause
        location = section(body, r'3\.\s*a\. INCIDENT LOCATION:', r'\n\s*(?:b\. CITY:|4\. INCIDENT DESCRIPTION:)')
        if location:
            fields['Location'] = ' '.join(location.split())
        water = section(body, r'(?=h\. STOPPAGE/)', r'3\.\s*a\. INCIDENT LOCATION:')
        lines = water.splitlines()
        ix = next((i for i,line in enumerate(lines) if re.search(r'\b(?:Not Stopped|Stopped|Unknown)\s*/', line)), None)
        if ix is not None:
            name = column(lines[:ix], r'(?:j\.\s*)?WATERWAY:', lines[ix:])
            if name:
                fields['Water Way'] = name
            impact = column(lines[:ix], r'(?:[lm]\.\s*)?KNOWN', lines[ix:])
            if impact:
                fields['known_impact'] = impact
        party = section(body, r'5\. SUSPECTED RESPONSIBLE PARTY:', r'(?:6\. NOTIFICATION INFORMATION:|$)')
        lines = [line for line in party.splitlines() if line.strip()]
        # Identify the last header line; wrapped ADDRESS: belongs to the header.
        last_header = max((i for i,line in enumerate(lines) if re.search(r'NAME:|ADDRESS:', line)), default=-1)
        if last_header >= 0:
            values = lines[last_header+1:]
            agency = column(lines[:last_header+1], r'b\. AGENCY:', values)
            name = column(lines[:last_header+1], r'a\. NAME:', values)
            fields['responsible_party_as_published'] = party.strip()
            if agency or name:
                fields['Responsible Party'] = agency or name
        fields['reporter_contact'] = section(body, r'1\.a\. PERSON NOTIFYING Cal OES:', r'(?:2\. )?SUBSTANCE TYPE:').strip()
        description = section(body, r'g\. DESCRIPTION:', r'h\. STOPPAGE/')
        if description:
            fields['Description'] = ' '.join(description.split())
        # Later forms can omit an original field: keep earlier source fields and
        # their form citations in evidence, while preferring explicit new values.
        if block.get('fields') is not None:
            for key in ('Incident Date','Time','Water Way','known_impact','CAUSE','Responsible Party','Location'):
                fields.pop(key, None)
            fields.update(block['fields'])
        previous = result.get(block['sid'], {})
        sources = {**previous.get('_pdf_field_sources', {}),
                   **{k:fields['pdf_source_url'] for k in fields if not k.startswith('_')},
                   **block.get('field_sources', {})}
        result[block['sid']] = {**previous, **fields, '_pdf_field_sources': sources}
    return result


def read_pdf(content, url):
    import logging
    from pypdf import PdfReader
    logger = logging.getLogger('pypdf')
    old_level = logger.level
    try:
        # The agency's merged PDFs have broken xref pointers. pypdf repairs them;
        # avoid emitting unsanitized library diagnostics into collection logs.
        logger.setLevel(logging.CRITICAL + 1)
        reader = PdfReader(io.BytesIO(content))
        result = parse_pdf_pages((pdf_page(p) for p in reader.pages), url)
    finally:
        logger.setLevel(old_level)
    if not result:
        raise ValueError('PDF contains no recognized control-number forms')
    return result


def saved_pdf_reports(raw):
    """Read attachment evidence, including snapshots published before it was separate."""
    if 'pdf_reports' in raw:
        return deepcopy(raw['pdf_reports'])
    if not raw.get('pdf_source_url'):
        return []
    # Flattened snapshots mix workbook and PDF fields. Copy cited fields, not
    # workbook values that would override later workbook corrections.
    fields = set(raw.get('_pdf_field_sources', {})) | {
        'pdf_text', 'pdf_source_url', 'pdf_reported_at', 'pdf_fetched_at',
        'pdf_published_at', '_pdf_field_sources',
        'reporter_contact', 'responsible_party_as_published', 'known_impact'}
    # Older collectors could keep an earlier PDF value while replacing its
    # citation map with a later form's map. Retain those values only when no
    # saved workbook row accounts for them; do not invent a field citation.
    for key in ('Description', 'Incident Date', 'Time', 'Water Way', 'Location',
                'CAUSE', 'Responsible Party'):
        if text(raw.get(key)) and not any(
                evidence['row'].get(key) == raw[key] for evidence in raw.get('reports', [])):
            fields.add(key)
    return [{k:deepcopy(v) for k,v in raw.items() if k in fields}]


def retain_evidence(evidence, key):
    # Repeated reads replace identical evidence's fetch metadata, while missing
    # rows and older versions remain available with their original citations.
    unique = {}
    for item in evidence:
        identity = key(item)
        unique.pop(identity, None)
        unique[identity] = item
    return list(unique.values())


def build(documents, fetched_at, previous, targets):
    grouped, pdfs = defaultdict(list), defaultdict(list)
    touched = {control(row.get('Control#') or row.get('Control #'))
               for d in documents for row in d['rows']}
    touched.update(sid for d in documents for sid in d.get('details', {}))
    for old in previous:
        sid = old['source_record_id']
        if sid in touched:
            grouped[sid].extend(deepcopy(old['raw'].get('reports', [])))
            pdfs[sid].extend(saved_pdf_reports(old['raw']))
    for document in documents:
        for sid, details in document.get('details', {}).items():
            pdfs[sid].append({**deepcopy(details),
                             **{k:document[k] for k in ('pdf_fetched_at', 'pdf_published_at') if k in document}})
        for row in document['rows']:
            sid = control(row.get('Control#') or row.get('Control #'))
            if sid:
                grouped[sid].append({'row': row, 'url': document['url'],
                                     'published_at': document.get('published_at'),
                                     'file_updated_at': document.get('file_updated_at'),
                                     'fetched_at': document.get('fetched_at', fetched_at)})
    out = {r['source_record_id']: deepcopy(r) for r in previous}
    for sid, reports in grouped.items():
        reports = retain_evidence(reports, lambda x: (x['url'], json.dumps(x['row'], sort_keys=True)))
        details = retain_evidence(pdfs[sid], lambda x: json.dumps(
            {k:v for k,v in x.items() if k not in ('pdf_fetched_at', 'pdf_published_at')}, sort_keys=True))
        # Blank update cells are not a negative finding. Eligibility is across the
        # control's published rows, not a guessed forward-fill of adjacent records.
        if not any(sewage(x['row']) for x in reports) or not any(water_evidence(x) for x in [r['row'] for r in reports] + details):
            continue
        reports = sorted(reports, key=lambda x: (row_time(x['row']) or '', x['url']))
        merged = {}
        for evidence in reports:
            merged.update({k:v for k,v in evidence['row'].items() if text(v)})
        for fields in details:
            sources = {**merged.get('_pdf_field_sources', {}), **fields.get('_pdf_field_sources', {})}
            merged.update({k:v for k,v in fields.items() if text(v)})
            if sources:
                merged['_pdf_field_sources'] = sources
        start, precision = local_time(merged.get('Incident Date'), merged.get('Time'))
        original = [x for x in reports if x['row'].get('Original/Update', 'Original').lower() == 'original']
        reported = next((row_time(x['row']) for x in original if row_time(x['row'])), None)
        reported = local_time(merged.get('pdf_reported_at'))[0] or reported
        update_times = [row_time(x['row']) for x in reports if x['row'].get('Original/Update', '').lower() == 'update']
        material, volume, gallons = substance(merged)
        last = reports[-1]
        water_names = [merged.get('Water Way')]
        impact = merged.get('known_impact')
        if impact and re.search(r'\b(?:creek|river|lake|ocean|bay|reservoir|stream|canal|pond|lagoon|sound|estuary|harbor|harbour)\b', impact, re.I):
            water_names.append(impact)
        narrated = None
        for evidence in reversed([r['row'] for r in reports] + details):
            narrated = narrative_water(evidence)
            if narrated:
                break
        if narrated:
            water_names.append(narrated[0])
        water_name = '; '.join(dict.fromkeys(n for n in water_names if n)) or None
        # Attachment evidence stays separate from workbook rows, so a shortened
        # workbook or unreadable PDF cannot remove earlier published evidence.
        row_evidence = [{k:v for k,v in evidence.items() if k != 'details'} for evidence in reports]
        raw = {**merged, 'reports': row_evidence, 'pdf_reports': details,
               'county': merged.get('County'), 'municipality': merged.get('City'),
               'time_zone': 'America/Los_Angeles',
               'reached_water': any(text(x['row'].get('Water?') or x['row'].get('Water')).lower() in ('yes','y','true') for x in reports),
               '_time_basis': 'Pacific local time as published; dates without a time stay dates.',
               '_publication_basis': 'Public file-sharing creation time supplied by the dashboard; not the report time.',
               '_water_basis': 'We join the source waterway, named-water impact and affirmative narrative names; the original fields and narrative remain on the record.',
               '_quantity_basis': 'Source quantity as written. Update quantities are not added or treated as a total.',
               '_first_seen_at': (out.get(sid, {}).get('raw') or {}).get('_first_seen_at', fetched_at)}
        if not raw['reached_water']:
            # A threat is not a statement that no water was reached: do not mark False.
            raw.pop('reached_water')
            if narrated:
                raw['reached_water'] = 'text'
                raw['_reached_water_basis'] = 'The report text says the sewage reached or may have reached this water; the form did not mark water involvement.'
                raw['_reached_water_words'] = narrated[1]
            else:
                raw['threatens_water'] = True
        if re.fullmatch(r'(?:private\s+)?citizen(?:\s+report)?|member of (?:the )?public', text(merged.get('Agency')),re.I):
            raw['report_provenance'] = 'citizen'
            raw['_provenance_note'] = 'The reporting agency field identifies a member of the public.'
        if merged.get('Incident Date') and not start:
            raw['_time_note'] = 'Incident time could not be normalized unambiguously; source text is retained.'
        out[sid] = event(source_id=SOURCE_ID, source_record_id=sid, event_type='sso', status='unknown',
                         source_url=last['url'], fetched_at=max(last['fetched_at'], merged.get('pdf_fetched_at') or ''),
                         started_at=start, time_precision=precision, reported_at=reported,
                         source_updated_at=max(filter(None, update_times), default=None),
                         published_at=last.get('published_at'), material=material,
                         volume_text=volume, volume_gal=gallons,
                         waterbody_text=water_name, outfall_name=merged.get('Location'),
                         discharger_name=merged.get('Responsible Party'),
                         authority="California Governor's Office of Emergency Services", raw=raw)
    records = sorted(out.values(), key=lambda r: r['event_id'])
    link_ciwqs(records, targets)
    return records


def write_state(state):
    """Keep the entire added hot state under 64 KB, even before compression."""
    if len(json.dumps(state, indent=1, ensure_ascii=False).encode()) > STATE_MAX_BYTES:
        raise ValueError('Cal OES validator state exceeds its 64 KB budget')
    write_json(STATE_FILE, state)


def pull_due(state, at):
    try:
        last = datetime.fromisoformat(state['last_attempt_at'].replace('Z', '+00:00'))
        now = datetime.fromisoformat(at.replace('Z', '+00:00'))
        return not timedelta(0) <= now - last < PULL_INTERVAL
    except (KeyError, TypeError, ValueError):
        return True


def cached_get(sess, url, suffix, files):
    """A 304 needs only validators: built records already retain their evidence.

    Decode fresh bodies only. Stage validators in memory until the merged events
    have been saved; a failed decode/build/write must never acknowledge new bytes.
    """
    state = files.get(url, {})
    headers = {}
    if state.get('etag'):
        headers['If-None-Match'] = state['etag']
    if state.get('last_modified'):
        headers['If-Modified-Since'] = state['last_modified']
    response = sess.get(url, headers=headers, timeout=(20, 180))
    if response.status_code == 304:
        if not headers or not state.get('fetched_at'):
            raise ValueError('unexpected 304 without saved file validators')
        return None, state['fetched_at']
    response.raise_for_status()
    content = response.content
    if suffix == 'pdf' and not content.startswith(b'%PDF-'):
        raise ValueError('public report attachment is not a PDF')
    decoded = read_rows(content) if suffix == 'xlsx' else read_pdf(content, url)
    at = now_iso()
    key = hashlib.sha256(url.encode()).hexdigest()
    save_raw(SOURCE_ID + '/' + key, content, suffix)
    files[url] = {'etag': response.headers.get('ETag'),
                  'last_modified': response.headers.get('Last-Modified'), 'fetched_at': at}
    return decoded, at


def discard_legacy_cache():
    # Only this reader's reproducible decoded caches and metadata; never events
    # or raw downloads. Called after durable events and validators are written.
    for path in CACHE_DIR.glob('*'):
        if re.fullmatch(r'[0-9a-f]{64}(?:-decoded-v[0-9]+)?\.json', path.name):
            path.unlink()


def fetch_documents(sess, since_year, validators):
    response = sess.get(DASHBOARD_URL, timeout=(20,60))
    response.raise_for_status()
    dashboard = response.json()
    files = discover(dashboard)
    pdfs = discover(dashboard, '.pdf')
    documents, failures = [], []
    try:
        history = sess.get(HISTORY_URL, timeout=(20,60))
        history.raise_for_status()
        # The agency's 2024 workbook is fuller than its dashboard mirror. Read
        # both with their own provenance; the control number unifies the reports.
        files += discover_history(history.text)
    except Exception as exc:
        failures.append({'url': HISTORY_URL, 'error': error_text(exc)})
    for file in files:
        years = re.findall(r'\b20\d{2}\b', unquote(file['url']))
        if not years or max(map(int, years)) < since_year:
            continue
        attempted_url = file['url']
        try:
            rows, at = cached_get(sess, file['url'], 'xlsx', validators)
            document = {**file, 'fetched_at': at, 'rows': rows or []}
            documents.append(document)
            period = file_period(file['url'])
            matches = [p for p in pdfs if file_period(p['url']) == period]
            if len(matches) == 1:
                pdf = matches[0]
                attempted_url = pdf['url']
                details, pdf_at = cached_get(sess, pdf['url'], 'pdf', validators)
                document.update(details=details or {}, pdf_url=pdf['url'], pdf_fetched_at=pdf_at,
                                pdf_published_at=pdf.get('published_at'))
        except Exception as exc:  # preserve successful files and last-known events
            # Excluded rows are not saved in events. If this workbook or its
            # companion failed, a later 304 could hide rows that need the PDF
            # to qualify. Drop even older validators so the next due pull reads
            # the workbook unconditionally; keep the daily attempt clock.
            validators.pop(file['url'], None)
            failures.append({'url': attempted_url, 'error': error_text(exc)})
    if not documents and not failures:
        raise ValueError('no public spreadsheets in the requested year range')
    return documents, failures


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--since-year', type=int, default=2024)
    ap.add_argument('--file', action='append', default=[])
    args = ap.parse_args(argv)
    at = now_iso()
    path = EVENTS_DIR / f'{SOURCE_ID}.json'
    state = read_json(STATE_FILE, {}) or {}
    if not args.file and path.exists() and not pull_due(state, at):
        print(f'{SOURCE_ID}: no pull due (last {state.get("last_attempt_at")})')
        return 0
    prev = read_json(path, {}) or {}
    # Validators cannot stand in for records if the event snapshot is absent.
    if not path.exists():
        state = {}
    try:
        if not args.file:
            state['last_attempt_at'] = at
            write_state(state)
        staged = deepcopy(state)
        validators = staged.setdefault('files', {})
        if args.file:
            documents = [{'url': INDEX_URL, 'rows': read_rows(Path(f).read_bytes())} for f in args.file]
            failures = []
        else:
            with requests.Session() as sess:
                sess.headers.update(HEADERS)
                documents, failures = fetch_documents(sess, args.since_year, validators)
        targets = [r for source in CIWQS_SOURCES for r in
                   (read_json(EVENTS_DIR / f'{source}.json', {}) or {}).get('records', [])]
        records = build(documents, at, prev.get('records', []), targets)
        from build import redact
        records = redact.redact_events(records)
        counts = dict(sorted(Counter('20' + r['source_record_id'][:2] for r in records).items()))
        meta = {'registry_ids': [SOURCE_ID], 'by_control_year': counts,
                'duplicates': sum(bool(r.get('duplicate_of')) for r in records),
                'checked_against_ciwqs': len(targets), 'failures': failures,
                'files': [{k:v for k,v in d.items() if k not in ('rows', 'details')} for d in documents],
                'credit': "California Governor's Office of Emergency Services",
                'publication_delay': 'Files are published monthly; an incident may appear about five weeks later.',
                'checked_at': at}
        write_events(SOURCE_ID, records, ok=not failures, partial=bool(failures),
                     error='Some source files could not be read.' if failures else None, meta=meta, path=path)
        if not args.file:
            write_state(staged)
            discard_legacy_cache()
        print(f'{SOURCE_ID}: {len(records)} records; by control year {counts}; {meta["duplicates"]} CIWQS links')
        return int(bool(failures))
    except Exception as exc:
        write_events(SOURCE_ID, [], ok=False, error=error_text(exc), path=path)
        print(f'{SOURCE_ID}: {error_text(exc)}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
