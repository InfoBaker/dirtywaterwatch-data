"""Published annual history for the two Ohio snapshot readers.

Read every annual PDF linked by the agency index. Cache successful parses for seven days,
retry failures, retain removed reports and the last good version on any failure. Source
rows keep their page, exact text, units and precision. Annual documents never supply a
clock start or an end inferred from duration. Source fetch time is not publication time.
"""
from __future__ import annotations

import copy
import io
import hashlib
import re
from collections import Counter, defaultdict
from datetime import datetime
from html import unescape
from pathlib import Path
from urllib.parse import unquote, urljoin
from zoneinfo import ZoneInfo

import requests

from common import HEADERS, event, error_text, read_json, save_raw, write_json, load_outfall_registry, outfall_number

TZ = ZoneInfo('America/New_York')
NE_ID = 'oh-neorsd-cso-notification-map'
LW_ID = 'oh-lakewood-cso-map'
NUM = r'(?:<\s*)?\d+(?:\.\d+)?|Unknown|N/A|See'
STAMP = r'\d{1,2}/\d{1,2}/\d{2,4}\s+\d{1,2}:\d{2}(?:\s*[AP]M)?'
SITE = r'(?:CSO-\d{3}[A-Z]*|(?:LEWS|RRES)\s+\d+[A-Z]*)'


def pdf_text(content: bytes) -> str:
    from pypdf import PdfWriter
    # NEORSD landscape appendix uses rotated content; normalize before layout extraction.
    writer = PdfWriter(clone_from=io.BytesIO(content))
    pages = []
    for p in writer.pages:
        if p.rotation:
            p.transfer_rotation_to_content()
        pages.append(p.extract_text(extraction_mode='layout') or '')
    return '\f'.join(pages)


def links(page: str, base: str, kind: str) -> list[str]:
    result = []
    for href in re.findall(r'''href=["']([^"']+)["']''', page, re.I):
        url = urljoin(base, unescape(href))
        label = unquote(url).lower()
        wanted = ('annual' in label and 'cso' in label and 'notice' in label if kind == 'neorsd'
                  else 'annual-report' in label and 'combined-sewer-overflow' in label)
        if wanted and '.pdf' in label and url not in result:
            result.append(url)
    return result


def gallons(text: str):
    return int(round(float(text) * 1_000_000)) if re.fullmatch(r'\d+(?:\.\d+)?', text) else None


def base_raw(url, now, page, text):
    return {'annual_report': True, 'document_url': url, 'page': page, 'source_text': text,
            'state': 'OH', 'time_zone': 'America/New_York', '_last_seen_in_source': now}


def parse_neorsd(text: str, url: str, now: str) -> list[dict]:
    waters = {}
    # Appendix A names water, location, treatment and public access, apart from event rows.
    for m in re.finditer(r'(?m)(?:^|\f)CSO (\d{3})\s*\nReceiving\s+Water:\s*([^\n]+)', text):
        end = re.search(r'(?m)^CSO \d{3}|\f', text[m.end():])
        stop = m.end() + end.start() if end else m.end()
        waters[m[1]] = {'water': m[2].strip(), 'text': text[m.start():stop].strip()}
    pattern = re.compile(r'^\s*CSO\s+(\d{3})\s+(\d{1,2}/\d{1,2}/\d{4})\s+(Wet|Dry)\s+'
                         rf'({NUM})\s+({NUM})\s+({NUM})\s+(Monitored|Modelled|Observed)\s+(.+)$')
    rows, ordinals = [], Counter()
    active = False
    for page_no, page in enumerate(text.split('\f'), 1):
        if 'CSO Discharge Details' in page:
            active = True
        if not active:
            continue
        lines = page.splitlines()
        starts = [i for i, line in enumerate(lines) if re.match(r'^\s*CSO\s+\d{3}\s+\d+/', line)]
        for j, i in enumerate(starts):
            line = lines[i]
            m = pattern.match(line)
            if not m:
                raise ValueError(f'NEORSD annual page {page_no}: unreadable dated row {j+1}')
            site, date, weather, rain, duration, vol, measure, tail = m.groups()
            cause_comments = re.split(r'\s{2,}', tail.strip(), maxsplit=1)
            cause = cause_comments[0]
            if duration == 'See': duration = 'See Comment'
            if vol == 'See': vol = 'See Comment'
            comments = cause_comments[1] if len(cause_comments) > 1 else ''
            stop = starts[j+1] if j+1 < len(starts) else len(lines)
            continuation = []
            for extra in lines[i+1:stop]:
                if not extra.strip() or re.search(r'\bC-\d+\b', extra):
                    continue
                continuation.append(extra)
                # Wrapped cause and comment cells retain their original columns as source_text.
                # Layout text centers each cell independently. Split runs, then use their
                # starting columns; slicing at a column can cut a longer wrapped word.
                comment_start = line.find(cause_comments[1], m.start(8)) if len(cause_comments)>1 else len(line)+1
                boundary = (m.start(8)+len(cause_comments[0])+comment_start)/2
                for part in re.finditer(r'\S(?:.*?\S)?(?= {2,}|$)', extra):
                    if part.start() < m.end(7):
                        continue  # "Comment" in duration/volume cells, already kept above
                    if comments and part.start() >= boundary:
                        comments += ' ' + part.group().strip()
                    else:
                        cause += ' ' + part.group().strip()
            day = datetime.strptime(date, '%m/%d/%Y').date().isoformat()
            ordinal_key = (site, weather, day)
            ordinals[ordinal_key] += 1
            key = f'{site}:{weather.lower()}:annual:{day}:{ordinals[ordinal_key]}'
            raw = base_raw(url, now, page_no, '\n'.join([line, *continuation]))
            raw.update(weather=f'{weather.lower()} weather', rainfall_in=rain, duration_h=duration,
                       volume_mg=vol, measurement=measure, cause=cause, comments=comments or None,
                       appendix_a=waters.get(site, {}).get('text'),
                       time_note='The annual notice gives an event date and duration, with no clock start or end.')
            rows.append(event(source_id=NE_ID, source_record_id=key, event_type='unknown' if vol=='See Comment' else 'cso', status='unknown' if vol=='See Comment' else 'ended',
                discharger_name='Northeast Ohio Regional Sewer District', npdes_permit='OH0043991',
                outfall_id=site, outfall_name=f'CSO-{site}', waterbody_text=waters.get(site, {}).get('water'),
                started_at=day, ended_at=None, time_precision='day', fetched_at=now,
                material='combined sewage and stormwater' if weather=='Wet' else 'combined sewage (a dry-weather overflow)',
                volume_gal=gallons(vol), volume_text=f'{vol} MG' if vol!='See Comment' else vol,
                estimate_flag={'Monitored':'measured','Modelled':'estimated'}.get(measure,'unknown'),
                authority='Northeast Ohio Regional Sewer District, annual CSO notice', source_url=url, raw=raw))
    if not rows:
        raise ValueError('NEORSD annual notice has no readable dated rows')
    return rows


def local(text):
    from ingest.oh_cso_pdf_notices import existing
    parts = text.split()[0].split('/')
    fmt = ('%m/%d/%Y' if len(parts[-1]) == 4 else '%m/%d/%y') + (' %I:%M %p' if re.search(r'[AP]M$', text) else ' %H:%M')
    dt = existing(datetime.strptime(text, fmt).replace(tzinfo=TZ))
    if dt is None:
        raise ValueError('Annual timestamp falls in the daylight-saving clock gap')
    return dt


def parse_lakewood(text: str, url: str, now: str) -> list[dict]:
    from ingest.oh_lakewood_cso import slug
    pattern = re.compile(rf'(?P<site>{SITE})\s+(?P<start>{STAMP})\s+(?P<end>{STAMP})\s+'
                         rf'(?P<vol>{NUM})\s+(?P<duration>{NUM})(?:\s+(?P<rain>\d+\.\d+))?\s*$')
    rows = []
    header, rain = None, None
    footnotes = []
    for line in text.splitlines():
        if 'potentially impacted public access area' in line.lower():
            value = ' '.join(line.split())
            if value not in footnotes: footnotes.append(value)
    for page_no, page in enumerate(text.split('\f'), 1):
        page_lines = page.splitlines()
        for i, line in enumerate(page_lines):
            source_line = line
            wrapped = re.fullmatch(r'\s*\d{1,2}/\d{1,2}/\d{2,4}\s+\d{1,2}:\d{2}\s*', page_lines[i-1]) if i else None
            if wrapped and re.search(rf'{SITE}\s+[AP]M\s', line):
                source_line = page_lines[i-1] + '\n' + line
                line = re.sub(rf'({SITE})\s+([AP]M)(?=\s)',
                              lambda m: m[1] + '  ' + wrapped[0].strip() + ' ' + m[2], line, count=1)
            h = re.search(r'Event\s+\d+.*?:\s*([\d.]+)\s+in\.\s+Total Rain', line)
            if h:
                header, rain = line.strip(), h[1]
            # A pair of timestamps is an event row even if a new site spelling appears.
            # Fail the document rather than silently omit an unfamiliar meter.
            if len(re.findall(STAMP, line)) < 2 and not re.search(rf'{SITE}\s+.*\d+/\d+/', line):
                continue
            m = pattern.search(line)
            if not m:
                raise ValueError(f'Lakewood annual page {page_no}: unreadable dated row')
            site, start, end, vol, duration, row_rain = m.groups()
            st, en = local(start), local(end)
            raw = base_raw(url, now, page_no, source_line)
            raw.update(public_access_notes=footnotes, site=site, duration_h=duration, volume_mg=vol, rainfall_in=row_rain or rain,
                       receiving_waters_named=['Lake Erie', 'Rocky River'],
                       receiving_water_note='The annual report names Lake Erie and Rocky River; its event table gives no per-site water column.',
                       storm_header=header, event_label=line[:m.start()].strip() or None,
                       cause='Wet Weather', cause_basis='Table 2: Wet Weather Events Producing CSOs',
                       time_note='The report gives local wall-clock times, read in America/New_York; a repeated fall hour uses its first occurrence.',
                       ended_at_precision='minute')
            rows.append(event(source_id=LW_ID, source_record_id=f'{slug(site)}:{st:%Y%m%dT%H%M}',
                event_type='cso', status='ended', discharger_name='City of Lakewood', npdes_permit='OH0026018',
                outfall_name=site, started_at=st.isoformat(), ended_at=en.isoformat(), time_precision='minute',
                fetched_at=now, material='combined sewage and stormwater', volume_gal=gallons(vol),
                volume_text=f'{vol} MG', authority='City of Lakewood, annual CSO report', source_url=url, raw=raw))
    if not rows:
        raise ValueError('Lakewood annual report has no readable dated rows')
    return rows


def retained_rows(doc) -> list[dict]:
    """Recover omitted identities from older versions, with newest values winning.

    Keep repeated rows in their newest version too: Lakewood cites each occurrence.
    """
    rows, seen = [], set()
    while doc:
        rows.extend(r for r in doc['records'] if r['event_id'] not in seen)
        seen.update(r['event_id'] for r in doc['records'])
        doc = doc.get('previous')
    return rows


def held(path: Path) -> list[dict]:
    state = read_json(path, {}) or {}
    return [r for doc in state.get('annual_reports', {}).values() for r in retained_rows(doc)]


def reconcile_neorsd(rows, saved):
    """Match source cells before allocating ordinals; page/order are not identity.

    An unmatched row may be new or corrected. Without evidence of which old row it
    replaces, give it a fresh ordinal and retain the unmatched old record.
    """
    candidates, highest = defaultdict(list), Counter()

    def key(r):
        return r['source_record_id'].rsplit(':', 1)[0]

    def cells(r):
        return tuple(' '.join(str(r['raw'].get(k) or '').split()) for k in
                     ('rainfall_in', 'duration_h', 'volume_mg', 'measurement', 'cause', 'comments'))

    for r in saved:
        if r['source_id'] == NE_ID:
            group = key(r)
            candidates[(group, cells(r))].append(r)
            highest[group] = max(highest[group], int(r['source_record_id'].rsplit(':', 1)[1]))
    for r in rows:
        if r['source_id'] != NE_ID:
            continue
        group = key(r)
        matches = candidates[(group, cells(r))]
        if matches:
            old = matches.pop(0)
            r['source_record_id'], r['event_id'] = old['source_record_id'], old['event_id']
        else:
            highest[group] += 1
            r['source_record_id'] = f'{group}:{highest[group]}'
            r['event_id'] = f'{NE_ID}:{r["source_record_id"]}'
    return rows


def source_content(rows):
    """Compare source revisions independently of our observation timestamps."""
    return [{**{k: v for k, v in r.items() if k not in ('fetched_at', 'raw')},
             'raw': {k: v for k, v in r.get('raw', {}).items() if k != '_last_seen_in_source'}}
            for r in rows]


def store_reports(path: Path, reports: dict, now: str):
    state = read_json(path, {}) or {}
    incomplete = store_reports_state(state, reports, now)
    write_json(path, state)
    return incomplete


def store_reports_state(state: dict, reports: dict, now: str):
    """store_reports on a state already in memory (the caller writes it): one write per document, not three."""
    incomplete = {}
    for url, rows in reports.items():
        previous = state.setdefault('annual_reports', {}).get(url)
        saved = retained_rows(previous)
        rows = reconcile_neorsd(copy.deepcopy(rows), saved)
        seen = {r['event_id'] for r in rows}
        missing = [r for r in saved if r['event_id'] not in seen]
        doc = {'records': rows + missing, 'fetched_at': now,
               'retained_missing_ids': sorted({r['event_id'] for r in missing})}
        if missing:
            incomplete[url] = error_text(ValueError(
                f'Annual report reread omitted {len(doc["retained_missing_ids"])} saved records; we retained them.'))
        if previous:
            # Keep source changes and older revisions, but do not nest a full
            # document merely because an unchanged row was observed again.
            if source_content(previous['records']) != source_content(doc['records']):
                doc['previous'] = previous
            elif previous.get('previous'):
                doc['previous'] = previous['previous']
        state['annual_reports'][url] = doc
    return incomplete


def refresh(kind, index, path, now, session=None, *, force=False, page=None):
    from pypdf.errors import PdfReadError
    session = session or requests.Session()
    session.headers.update(HEADERS) if hasattr(session, 'headers') else None
    state = read_json(path, {}) or {}
    reports = state.get('annual_reports', {})
    meta = {'index':index, 'errors':{}, 'listed':[], 'fetched':[]}
    try:
        if page is None:
            r = session.get(index, timeout=(20,90)); r.raise_for_status(); page = r.text
        urls = links(page, index, kind)
        if not urls:
            raise ValueError('No annual report links found')
        meta['listed'] = urls
    except (requests.RequestException, ValueError) as e:
        meta['errors']['index'] = error_text(e)
        return held(path), meta
    for url in urls:
        old = reports.get(url)
        if old and not old.get('retained_missing_ids') and not force and (datetime.fromisoformat(now.replace('Z','+00:00')) -
                    datetime.fromisoformat(old['fetched_at'].replace('Z','+00:00'))).total_seconds() < 7*86400:
            continue
        try:
            r = session.get(url, timeout=(20,90)); r.raise_for_status()
            text = pdf_text(r.content)
            rows = (parse_neorsd if kind=='neorsd' else parse_lakewood)(text,url,now)
            meta['errors'].update(store_reports(path, {url:rows}, now))
            save_raw(NE_ID if kind=='neorsd' else LW_ID, r.content, hashlib.sha256(url.encode()).hexdigest()[:12]+'.pdf')
            meta['fetched'].append(url)
        except (requests.RequestException, ValueError, OSError, PdfReadError) as e:
            meta['errors'][url] = error_text(e)
    return held(path), meta


def day(r):
    value = r.get('started_at')
    if not value:
        return None
    return value if len(value)==10 else datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(TZ).date().isoformat()


def combine(current, annual, registry=None):
    """Retain map identities; join exact minute starts and unambiguous outfall/weather/day rows.

    NEORSD day-only annual rows remain separate cited records linked to the old map identity.
    Lakewood exact starts use the existing identity, with annual values and both source versions.
    End-only map sightings link only to a unique matching site/end. Ambiguities remain separate.
    """
    from ingest.oh_lakewood_cso import outfall_points, tie
    registry = load_outfall_registry() if registry is None else registry
    points = outfall_points(registry)
    ne_points = {str(o.get('outfall')).zfill(3):o for o in registry if o.get('npdes_permit')=='OH0043991'}
    out = {r['event_id']:copy.deepcopy(r) for r in current}
    site_water = {r['outfall_name']:r['waterbody_text'] for r in current if r.get('waterbody_text')}
    # Report URL years give later annual revisions precedence for carryovers.
    annual = sorted(annual, key=lambda r: re.findall(r'20\d{2}', r['source_url']) or [''])
    for source_row in annual:
        r = copy.deepcopy(source_row)
        if r['source_id']==LW_ID:
            water = site_water.get(r['outfall_name'])
            if not water:
                m = re.fullmatch(r'CSO-(\d{3})', r['outfall_name'])
                o = points.get(outfall_number(m[1])) if m else None
                water = o.get('water_name') if o else None
            if water:
                r['waterbody_text'] = water
                r['raw']['water_basis'] = 'Receiving water joined by exact site from the city map or permitted outfall registry.'
            o = tie(r['outfall_name'], points, water)
            if o:
                r.update(outfall_id=o['outfall'],lat=o['lat'],lon=o['lon'],coord_source='outfall_layer')
        else:
            o = ne_points.get(r['outfall_id'])
            if o and (not r['waterbody_text'] or r['waterbody_text'].lower()==str(o.get('water_name','')).lower()):
                r.update(lat=o.get('lat'),lon=o.get('lon'),coord_source='outfall_layer')
                if not r['waterbody_text']:
                    r['waterbody_text']=o.get('water_name')
                    r['raw']['water_basis']='Receiving water from the same NEORSD outfall in the registry.'
        citation = {'url':r['source_url'], 'page':r['raw']['page'], 'source_text':r['raw']['source_text'],
                    'fetched_at':r['fetched_at'], 'volume_text':r['volume_text'],
                    'duration_h':r['raw'].get('duration_h'), 'ended_at':r['ended_at']}
        r['raw']['annual_reports'] = [citation]
        existing = out.get(r['event_id'])
        if existing:
            citations = existing['raw'].get('annual_reports', [])
            if not existing['raw'].get('annual_report'):
                r['raw']['map_record'] = existing
            elif existing['raw'].get('map_record'):
                r['raw']['map_record'] = existing['raw']['map_record']
            r['raw']['annual_reports'] = citations + [citation]
            # Location and water can come from a map row even without a registered outfall.
            for field in ('waterbody_text','lat','lon','coord_source','outfall_id'):
                if r.get(field) is None:
                    r[field]=existing.get(field)
        out[r['event_id']] = r
    groups = defaultdict(lambda: {'map':[], 'annual':[]})
    for r in out.values():
        if r['source_id']==NE_ID:
            key=(r.get('outfall_id'), day(r), r['raw'].get('weather'))
            groups[key]['annual' if r['raw'].get('annual_report') else 'map'].append(r)
    for group in groups.values():
        if len(group['map'])==len(group['annual'])==1:
            a, m = group['annual'][0],group['map'][0]
            if a['event_type'] != 'cso' or m['event_type'] != 'cso':
                continue
            a['duplicate_of']=m['event_id']
            a['raw']['duplicate_basis']='One annual row and one map record for the same outfall, local day and weather kind.'
            m['raw']['annual_reports']=[{'event_id':a['event_id'],'url':a['source_url'],'page':a['raw']['page']}]
            m['raw']['map_volume']={'volume_gal':m['volume_gal'],'volume_text':m['volume_text']}
            for field in ('volume_gal','volume_text','estimate_flag'):
                m[field]=a[field]
            m['raw']['volume_source_url']=a['source_url']
            for field in ('duration_h','cause','comments','rainfall_in','measurement'):
                m['raw'][field]=a['raw'].get(field)
    ends = defaultdict(list)
    for r in out.values():
        if r['source_id']==LW_ID and r.get('started_at') and r.get('ended_at'):
            ends[(r['outfall_name'],r['ended_at'])].append(r)
    for r in out.values():
        if r['source_id']==LW_ID and not r.get('started_at'):
            matches=ends.get((r['outfall_name'],r['ended_at']),[])
            if len(matches)==1:
                r['duplicate_of']=matches[0]['event_id']
                r['raw']['duplicate_basis']='Same site and exact published end in the annual report.'
    return sorted(out.values(),key=lambda r:(r.get('started_at') or r.get('ended_at') or '',r['event_id']),reverse=True)
