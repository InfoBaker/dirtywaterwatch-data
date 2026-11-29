"""NRC public annual incident workbooks, sewage/wastewater reaching or threatening water.

SEQNOS is the identity, not workbook year. All public source columns are preserved.
A zone is not specified by the workbook/dictionary: exact wall clocks stay in raw;
common dates use day precision until the source supplies an offset. Discovery and
planned times are not discharge starts. Secured and duration never create an end.

python -m ingest.fed_nrc [--backfill] [--from-dir DIR] [--force]
Hourly invocation, weekly current-year due check; completed historical years cached.
"""
from __future__ import annotations
import argparse
from collections import defaultdict
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
import io
import json
from pathlib import Path
import re
import time
import zipfile

import requests
from common import (BUILD_DIR, EVENTS_DIR, HEADERS, error_text, event, read_json,
                    save_raw, write_events, write_json)
from cadence import US_CODES
from ingest.ny_sprtk import _shared_strings, _sheets, _rows, NS

SOURCE_ID = 'fed-nrc-incidents'
URL = 'https://nrc.uscg.mil/FOIAFiles/CY{year:02d}.xlsx'
SHEETS = ('CALLS', 'INCIDENT_COMMONS', 'INCIDENT_DETAILS', 'INCIDENTS', 'MATERIAL_INVOLVED')
SEWAGE = re.compile(r'\b(?:sewage|sewer(?:age)?|waste\s*water|septic|black\s*water|fecal)\b', re.I)
EXCLUDED = re.compile(r'\b(?:not\s+(?:raw\s+)?sewage|industrial\s+waste\s*water|process\s+waste\s*water)\b', re.I)
WATER = re.compile(r'\b(?:river|creek|stream|lake|pond|ocean|bay|sound|harbor|harbour|tributary|canal|wetland|waterway|surface water)\b', re.I)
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
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        ss = _shared_strings(z)
        for name, path in _sheets(z):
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
                if name == 'MATERIAL_INVOLVED':
                    grouped[seq].setdefault(name, []).append(row)
                elif name in grouped[seq]:
                    raise ValueError('NRC worksheet repeats an identity')
                else:
                    grouped[seq][name] = row
    if set(SHEETS) - found or not grouped:
        raise ValueError('NRC workbook is incomplete or empty')
    # Reject broken joins, rather than treating a corrupt worksheet as an empty sewage year.
    if any(not r.get('INCIDENT_COMMONS') or not r.get('CALLS') for r in grouped.values()):
        raise ValueError('NRC workbook has unmatched incident identities')
    return [grouped[k] for k in sorted(grouped, key=int)]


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


def in_scope(row):
    mats = sewage_materials(row)
    c, d = row.get('INCIDENT_COMMONS', {}), row.get('INCIDENT_DETAILS', {})
    if text(c.get('LOCATION_STATE')).upper() not in US_CODES:
        return False
    if not mats:
        return False  # a narrative mention beside oil/unknown material is not a sewage release
    # Explicit denial in the description matters even if a generic material is called wastewater.
    if EXCLUDED.search(text(c.get('DESCRIPTION_OF_INCIDENT'))):
        return False
    if any(text(m.get('IF_REACHED_WATER')).upper() in ('YES', 'Y') for m in mats):
        return True
    named = WATER.search(text(d.get('BODY_OF_WATER')))
    medium = text(d.get('MEDIUM_DESC')).upper() == 'WATER'
    potential = text(c.get('POTENTIAL_FLAG')).upper() in ('Y', 'YES')
    if potential and (medium or named):
        return True
    # A named water alone can coexist with NO; require affirmative release language.
    desc = text(c.get('DESCRIPTION_OF_INCIDENT'))
    return bool(named and re.search(r'\b(?:discharg\w*|spill\w*|releas\w*|flow\w*)\b.{0,100}\b(?:into|to)\s+(?:the\s+)?'+re.escape(text(d['BODY_OF_WATER'])), desc, re.I)
                and not re.search(r'\b(?:no|not|never)\b.{0,45}\b(?:reach|enter|discharg|spill|releas)', desc, re.I))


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
    raw.update(state=c.get('LOCATION_STATE'), municipality=c.get('LOCATION_NEAREST_CITY'),
               county=c.get('LOCATION_COUNTY'), incident_time=it, report_time=rt,
               file_year=year, file_url=url(year), time_basis=NOTE,
               reached_water=any(text(m.get('IF_REACHED_WATER')).upper() in ('Y','YES') for m in mats),
               scope_basis='Sewage or wastewater material with reported water impact or threat.',
               duration_text=' '.join(filter(None, [text(d.get('ESTIMATED_DURATION_OF_RELEASE')),text(d.get('DURATION_UNIT'))])))
    raw['clock_note'] = (f"Incident time ({text(c.get('INCIDENT_DTG'))}): {it['wall_time'] or it['text']}; "
                         f"report received: {rt['wall_time'] or rt['text']}. {NOTE}")
    if lat is not None:
        raw['coordinate_basis'] = 'We convert the source degrees, minutes and seconds: degrees + minutes/60 + seconds/3600, signed by quadrant.'
    return event(source_id=SOURCE_ID, source_record_id=seq, event_type='sso',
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
                 parse_error='Incident time could not be read; source value retained.' if not it['wall_time'] else None)


def merge_records(previous, current):
    out = {r['event_id']: r for r in previous if state(r) in US_CODES}
    out.update({r['event_id']: r for r in current})
    return sorted(out.values(), key=lambda r: r['source_record_id'])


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
        for k in ('_other_source_record','_duplicate_basis'):
            raw.pop(k, None)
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
        if e.get('duplicate_of'):
            continue
        refs = citations(e['raw'])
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


def fetch_year(year, headers):
    response=requests.get(url(year),headers={**HEADERS,**headers},timeout=(30,180))
    response.raise_for_status()
    return response.status_code, response.content, dict(response.headers)


def run(argv=None, *, fetch=fetch_year, now=None, out_path=None, state_path=None, sleep=time.sleep):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--backfill',action='store_true'); p.add_argument('--force',action='store_true')
    p.add_argument('--from-dir',type=Path); p.add_argument('--since-year',type=int,default=2014)
    args=p.parse_args(argv)
    now=now or datetime.now(UTC); at=now.isoformat(timespec='seconds').replace('+00:00','Z')
    out_path=Path(out_path or EVENTS_DIR/f'{SOURCE_ID}.json')
    state_path=Path(state_path or BUILD_DIR/f'{SOURCE_ID}-state.json')
    saved=read_json(state_path,{}) or {}; years=saved.setdefault('years',{})
    previous=read_json(out_path,{}) or {}; records=previous.get('records',[])
    wanted=list(range(args.since_year,now.year+1)) if args.backfill or args.from_dir else [now.year]
    # Retry unfinished backfill years after partial reads or an interrupted run.
    if args.backfill or args.from_dir or not previous:
        saved['backfill_requested']=True
    if saved.get('backfill_requested'):
        wanted=list(range(args.since_year,now.year+1))
    errors=[]; read=[]; attempted=False
    for year in wanted:
        cache=years.setdefault(str(year),{})
        try: checked=datetime.fromisoformat(cache.get('checked_at','').replace('Z','+00:00'))
        except ValueError: checked=None
        due=(args.force or args.from_dir or checked is None or not out_path.exists()
             or ((year==now.year or (year==now.year-1 and now.month==1))
                 and (now-checked>=timedelta(days=7) or checked>now)))
        if not due: continue
        if attempted and not args.from_dir: sleep(3)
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
                current=[to_record(r,year,at) for r in joined if in_scope(r)]
                records=merge_records(records,current)
                if not args.from_dir: save_raw(SOURCE_ID,content,f'{year}.xlsx')
                cache.update(complete=True, incident_rows=len(joined),selected_rows=len(current),
                             etag=response_headers.get('ETag'),last_modified=response_headers.get('Last-Modified'))
            cache['checked_at']=at; read.append(year)
            # Checkpoint records before validators so a process cap cannot skip
            # an annual file whose records were never saved.
            write_events(SOURCE_ID,records,ok=False,error='NRC refresh in progress',
                         meta={'registry_ids':[SOURCE_ID],'years':years},path=out_path,partial=True)
            write_json(state_path,saved)
        except Exception as exc:
            errors.append(f'{year}: {error_text(exc)}')
    if not attempted: return 0
    saved.update(last_attempt_at=at,errors=errors); write_json(state_path,saved)
    meta={'registry_ids':[SOURCE_ID], 'years':years,'counts':counts(records), 'time_basis':NOTE,
          'scope':'Sewage/wastewater materials reported reaching or threatening water; not a complete overflow inventory.',
          'backfill_from':args.since_year,'missing_years':[y for y in range(args.since_year,now.year+1) if not years.get(str(y),{}).get('complete')]}
    write_events(SOURCE_ID,records,ok=not errors,error='; '.join(errors) or None,meta=meta,path=out_path,partial=bool(errors and read))
    print(f'{SOURCE_ID}: {len(records)} reports; years read {read}; {len(errors)} errors')
    return int(bool(errors))


if __name__=='__main__':
    raise SystemExit(run())
