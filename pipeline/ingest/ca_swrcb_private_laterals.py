"""CIWQS voluntary private-lateral reports: current PLPS and historical PLSD.

Public columns are retained under their original headers, with normalized aliases
for shared placement and detail readers. Only the explicit surface-water flag
(history) or surface-water destination (current) establishes water impact. Conflicting
historical volume/flag values remain visible for review. Affirmative named-water
narratives use the existing caution-only text override, counted separately. No owner is assigned the
reporting sewer agency's permit. Run both files nightly; history is cached weekly.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
import math
from pathlib import Path
import re
import sys

import requests

from common import (EVENTS_DIR, HEADERS, error_detail, error_text, event, now_iso,
                    read_json, save_raw, write_events)
from ingest import ca_swrcb_ciwqs_spills as C

CURRENT = 'ca-swrcb-ciwqs-plps'
HISTORY = 'ca-swrcb-ciwqs-plsd'
URLS = {False: C.FILE_URL.replace('Cat1-2-3-Spills.txt','plps_spills.txt'),
        True: C.FILE_URL.replace('Cat1-2-3-Spills.txt','PLSD.txt')}
ORACLE = re.compile(r'^(\d{2})-([A-Z]{3})-(\d{2,4}) (\d{2})\.(\d{2})\.(\d{2})(?:\.\d+)? (AM|PM)$',re.I)


def read_rows(text, historical=False):
    return C.read_rows(text, columns={}, required=('SPILL_ID', 'START_DT' if historical else 'SPILL_START_DATE'), strict=True)


def local(value):
    value=C.clean(value)
    if not value:return None,None
    m=ORACLE.fullmatch(value)
    if m:
        d,mon,y,h,mi,s,ap=m.groups()
        year=int(y)+((2000 if int(y)<69 else 1900) if len(y)==2 else 0)
        value=f'{C.MONTHS[mon.upper()]:02d}/{d}/{year} {int(h)%12+(12 if ap.upper()=="PM" else 0):02d}:{mi}:{s}'
    value=re.sub(r'^(\d{1,2})-(\d{1,2})-(\d{4})(?= |$)',r'\1/\2/\3',value)
    dt,note=C.parse_local(value)
    if not dt:return None,None
    if dt.astimezone(UTC).astimezone(C.TZ).replace(tzinfo=None)!=dt.replace(tzinfo=None):return None,None
    precision='second' if re.search(r'\d{2}:\d{2}:\d{2}',value) else C.source_precision(value)
    return (dt.date().isoformat() if precision=='day' else C.iso(dt)),precision


def number(value):
    n=C.fnum(value)
    return n if n is not None and math.isfinite(n) and n>=0 else None


def build(rows, fetched_at, previous, historical=False):
    source=HISTORY if historical else CURRENT
    prev={r['event_id']:deepcopy(r) for r in previous}
    records={}
    for row in rows:
        key=C.clean(row.get('SPILL_ID'))
        if not key:raise ValueError('private-lateral row lacks SPILL_ID')
        eid=f'{source}:{key}'
        if eid in records:raise ValueError('private-lateral file repeats a spill ID')
        # Missing columns in a partial row are omissions; an explicitly blank
        # cell in a complete source row is a correction of that cell.
        old_raw = prev.get(eid, {}).get('raw', {})
        row = {**{k: v for k, v in old_raw.items() if k.isupper()}, **row}
        raw=dict(row)
        if historical:
            start_value=row.get('START_DT'); end_value=row.get('EST_END_DT'); notified=row.get('AGENCY_NOTIFY_DT')
            total=row.get('SPILL_VOL'); surface=row.get('SPILL_VOL_REACH_SURF'); recovered=row.get('SPILL_VOL_RECOVER')
            reached=C.clean(row.get('REACH_SURFACE')).lower()=='yes'
            dest=row.get('FINAL_SPILL_DEST'); narrative=row.get('FINAL_SPILL_DEST_EXPL')
            lat,lon=row.get('LATTITUDE_DECIMAL_DEGREES'),row.get('LONGITUDE_DECIMAL_DEGREES')
            cause=row.get('SPILL_CAUSE');cause_other=row.get('SPILL_CAUSE_EXPLAIN')
            if not reached and (number(surface) or 0)>0:
                raw['_water_conflict']='The surface-water flag says No, but the reported surface-water volume is positive. We retain both values; the receiving water is unconfirmed.'
        else:
            def joined(day,clock):return ' '.join(filter(None,[row.get(day),row.get(clock)]))
            start_value=joined('SPILL_START_DATE','SPILL_START_TIME')
            end_value=joined('SPILL_END_DATE','SPILL_END_TIME')
            notified=joined('DATE_NOTIF','TIME_NOTIF')
            total=row.get('EST_TOT_SPILL_VOL');surface=recovered=None
            dest=row.get('SPILL_DEST') or '';narrative=row.get('SPILL_DEST_OTHER_DESC')
            reached=any(x.strip().casefold() in {'surface water','drainage conveyance system that discharges to surface water'} for x in dest.split(';'))
            lat,lon=row.get('LATTITUDE'),row.get('LONGTITUDE')
            cause=row.get('SPILL_CAUSES');cause_other=row.get('SPILL_CAUSE_OTHER_DESC')
        start,precision=local(start_value);end,end_precision=local(end_value);reported,report_precision=local(notified)
        raw.update(state='CA',time_zone='America/Los_Angeles',spill_id=key, start_at=start_value,
                   end_at=end_value,wdid=row.get('WDID'), causes=cause,cause_explanation=cause_other,
                   location_name=row.get('SPILL_LOC_NAME'), destinations=dest, receiving_water_narrative=narrative,
                   reached_water=reached,volume_total_gal=total,volume_to_surface_water_gal=surface,
                   volume_recovered_gal=recovered,reported_at_precision=report_precision)
        raw['_reported_basis']='The source gives the time the reporting agency was notified; this is not a public posting time.'
        raw['_water_basis']=('The report explicitly marks surface water reached.' if historical else
                             'The report lists surface water or a drainage conveyance discharging to surface water.') if reached else 'The source does not affirm a surface-water destination.'
        # A whole field of water names is source text, not a generated place.
        # Prose is handled by the existing CIWQS affirmative-arrival resolver.
        water=None
        if narrative and re.fullmatch(r"[A-Z][\w'’ -]+(?i:creek|river|slough|bay|ocean|lake|pond|harbor|reservoir)\.?",narrative.strip()):
            water=narrative.strip().rstrip('.')
        if not reached and narrative:
            from build.ca_ciwqs_place import history_receiving_text, ARRIVAL, WATER_NAME
            affirmative,_=history_receiving_text(raw,None,("receiving_water_narrative",))
            if affirmative and ARRIVAL.search(affirmative) and WATER_NAME.search(affirmative):
                raw['reached_water']='text'
                raw['_reached_water_words']=narrative
                raw['_reached_water_basis']='The narrative explicitly names a receiving water; the form answered No or did not list a surface-water destination. We apply our caution rule.'
                water=affirmative
        lat,lon,point_note=C.point(lat,lon)
        if point_note:raw['_coords_note']=point_note
        errors=[]
        for label,v,parsed in [('start',start_value,start),('end',end_value,end),('notification',notified,reported)]:
            if v and not parsed:errors.append(f'{label} could not be read; source text retained')
        if start and (start[:10]>fetched_at[:10] or (historical and start[:4]<'2006')):
            raw['_start_not_used']='The reported start lies outside the reporting period or after our read; source text is retained.'
            raw['_start_as_published']=start;start=None;precision=None
        status='ended' if end else 'unknown'
        if end:
            raw['ended_at_precision']=end_precision
            if (start and end[:10]<start[:10]) or end[:10]>fetched_at[:10]:
                raw['_end_as_published']=end;raw['_end_not_used']='The reported end precedes the start or follows our read.'
                status='unknown';end=None
            elif start and len(start)>10 and len(end)>10 and datetime.fromisoformat(end)<datetime.fromisoformat(start):
                raw['_end_as_published']=end;raw['_end_not_used']='The reported end precedes the start.'
                status='unknown';end=None
        if errors and eid in prev:
            kept=deepcopy(prev[eid]);kept['parse_error']='; '.join(errors)
            kept['raw']['_pending_row']=dict(row)
            records[eid]=kept
            continue
        old=prev.get(eid,{}).get('raw',{})
        raw['_first_seen_at']=old.get('_first_seen_at') or fetched_at
        revisions=list(old.get('_revisions') or [])
        if old and any(old.get(k)!=v for k,v in row.items()):
            revisions.append({'seen_until':prev[eid].get('fetched_at'),'row':{k:old.get(k) for k in row}})
        if revisions:raw['_revisions']=revisions[-10:]
        parts=[f'{total} gallons total'] if total else []
        if surface:parts.append(f'{surface} gallons to surface water')
        if recovered:parts.append(f'{recovered} gallons recovered')
        records[eid]=event(source_id=source,source_record_id=key,source_url=URLS[historical],fetched_at=fetched_at,
            event_type='sso',status=status,started_at=start,ended_at=end,time_precision=precision,
            reported_at=reported,published_at=None,source_updated_at=None,
            waterbody_text=water,lat=lat,lon=lon,coord_source='source' if lat is not None else None,
            outfall_name=row.get('SPILL_LOC_NAME'),volume_gal=number(total),volume_text='; '.join(parts) or None,
            estimate_flag='estimated',material='untreated sewage',authority=C.AUTHORITY,raw=raw,
            parse_error='; '.join(errors) or None)
    missing=0
    for eid,e in prev.items():
        if eid not in records:
            e.setdefault('raw',{}).setdefault('_missing_from_file_since',fetched_at)
            records[eid]=e;missing+=1
    result=sorted(records.values(),key=lambda r:r['event_id'])
    water=[r for r in result if r['raw']['reached_water'] is True]
    text_water=[r for r in result if r['raw']['reached_water']=='text']
    return result, {'rows_in_file':len(rows),'records':len(result),'water_records':len(water),
        'by_year':dict(sorted(Counter(((r.get('started_at') or '')[:4] or 'unknown') for r in result).items())),
        'water_by_year':dict(sorted(Counter(((r.get('started_at') or '')[:4] or 'unknown') for r in water).items())),
        'text_water_records':len(text_water),
        'text_water_by_year':dict(sorted(Counter(((r.get('started_at') or '')[:4] or 'unknown') for r in text_water).items())),
        'water_conflicts':sum(bool(r['raw'].get('_water_conflict')) for r in result),'kept_missing':missing,
        'registry_ids':[source],'frozen':historical,'statewide':not historical}


def run_file(historical, out, file=None, fetched_at=None, force=False):
    """One file's read. A failed fetch or parse keeps the saved records and their meta and marks the run failed
    with its error and a retry clock. A row with an unreadable time carries parse_error on its own record and is
    counted in meta.parse_errors; it does not fail the source (production run 46224585867: one notification time,
    "April 00:30", failed the whole history file every run)."""
    source=HISTORY if historical else CURRENT
    now=fetched_at or now_iso();previous=read_json(out,{}) or {};meta=previous.get('meta') or {}
    kept=previous.get('records',[])
    try:
        if file:
            content=Path(file).read_bytes();modified=None
        else:
            if not force and meta.get('retry_at','')>now:return 1
            last=meta.get('source_checked_at')
            # A failed read waits for its retry clock; a saved failure without one (written before rows were
            # flagged one by one) is checked again now.
            settled=previous.get('ok',True) or meta.get('retry_at')
            if not force and last and settled and datetime.fromisoformat(now.replace('Z','+00:00'))-datetime.fromisoformat(last.replace('Z','+00:00')) < timedelta(hours=168 if historical else 24):
                return int(not previous.get('ok',True))
            headers={**HEADERS}
            if meta.get('file_last_modified') and kept:headers['If-Modified-Since']=meta['file_last_modified']
            response=requests.get(URLS[historical],headers=headers,timeout=(20,90))
            if response.status_code==304:
                # Unchanged since the read that produced the saved records: they are this file's complete read.
                healthy={k:v for k,v in meta.items() if k not in ('attempted_at','retry_at')}
                write_events(source,kept,ok=True,error=None,path=out,
                    meta={**healthy,'source_checked_at':now,'parse_errors':sum(bool(r.get('parse_error')) for r in kept)})
                return 0
            response.raise_for_status();content=response.content;modified=response.headers.get('Last-Modified')
            try:
                older=bool(modified and meta.get('file_last_modified') and
                    parsedate_to_datetime(modified)<parsedate_to_datetime(meta['file_last_modified']))
            except (ValueError, TypeError, OverflowError):
                older=False
            if older:
                ok=previous.get('ok',True)
                clock={} if ok else {'retry_at':(datetime.fromisoformat(now.replace('Z','+00:00'))+
                    timedelta(hours=168 if historical else 24)).isoformat().replace('+00:00','Z')}
                write_events(source,kept,ok=ok,
                    error=previous.get('error'),meta={**meta,'source_checked_at':now,**clock},path=out)
                return int(not ok)
        rows=read_rows(C.decode(content),historical)
        if not rows or len(rows)*2<int(meta.get('rows_in_file') or 0):raise ValueError('empty or sharply truncated private-lateral file')
        records,stats=build(rows,now,kept,historical)
        if not file:save_raw(source,content,'txt')
        from build.redact import redact_events
        unreadable=sum(bool(r.get('parse_error')) for r in records)
        write_events(source,redact_events(records),ok=True,error=None,
                     meta={**stats,'parse_errors':unreadable,'source_checked_at':now,'file_last_modified':modified},path=out)
        print(f'{source}: {len(records)} records, {stats["water_records"]} water reports'
              +(f', {unreadable} with an unreadable value (flagged on the record)' if unreadable else ''))
        return 0
    except Exception as exc:
        # The saved records and meta stay; only the run's health, error and retry clock change.
        write_events(source,kept,ok=False,partial=False,error=error_text(exc),path=out,
            meta={'attempted_at':now,'retry_at':(datetime.fromisoformat(now.replace('Z','+00:00'))+
                  timedelta(hours=168 if historical else 24)).isoformat().replace('+00:00','Z')})
        print(f'{source}: FAILED {error_detail(exc)}',file=sys.stderr);return 1


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--current-file');ap.add_argument('--history-file');ap.add_argument('--out-dir',type=Path,default=EVENTS_DIR)
    ap.add_argument('--force',action='store_true');args=ap.parse_args(argv)
    return max(run_file(False,args.out_dir/f'{CURRENT}.json',args.current_file,force=args.force),
               run_file(True,args.out_dir/f'{HISTORY}.json',args.history_file,force=args.force))

if __name__ == '__main__':sys.exit(main())
