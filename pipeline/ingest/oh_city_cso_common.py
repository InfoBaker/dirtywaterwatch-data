"""Persistence and source clocks for three Ohio city feeds; not a feed.

The public exports omit a time zone. Preserve their wall-clock strings and precision;
never silently attach UTC or Eastern. Endpoints are source statements, not poll bounds.
"""
from __future__ import annotations
import hashlib
import json
import math
import sys
from datetime import datetime
import requests
from common import EVENTS_DIR, HEADERS, ROOT, event, error_text, read_json, write_events, write_json

STATUS_TIME_BASIS = 'For our status windows, we interpret the published clock in Eastern time based on the city location; the source does not confirm this zone.'

TIME_NOTE = 'The source does not label its time zone. We retain the published wall-clock time without assigning an offset.'

def clock(value):
    if value in (None, '', 'null'): return None
    return datetime.fromisoformat(str(value).replace('Z','+00:00')).isoformat()

def number(value):
    if value in (None, '', 'null'): return None
    n=float(value)
    if not math.isfinite(n) or n<0: raise ValueError('invalid nonnegative volume')
    return n

def raw_fields(source):
    return {'source':source,'state':'OH','time_zone':None,'time_note':TIME_NOTE,'status_time_basis':STATUS_TIME_BASIS}

def registry(permit, outfall):
    for filename in ['outfalls-oh.json','outfalls-us.json']:
        for row in read_json(ROOT/'data'/filename,{}).get('outfalls',[]):
            if row['npdes_permit']==permit and row['outfall']==outfall:
                return row
    return {}

def placement(permit,outfall):
    r=registry(permit,outfall)
    # Never use a plant's point as if it were the discharge point.
    own=r.get('coords_from')!='facility'
    return dict(water_slugs=[r['water_slug']] if r.get('water_slug') else [],
                water_match='outfall_registry' if r.get('water_slug') else 'none',
                lat=r.get('lat') if own else None,lon=r.get('lon') if own else None,
                coord_source='outfall_layer' if own and r.get('lat') is not None else None)

def merge(state, records):
    held=state.setdefault('events',{})
    for rec in records:
        old=held.get(rec['event_id'])
        if old:
            if old.get('status')=='ended' and rec.get('status')!='ended' and not rec.get('ended_at'):
                rec['status']='ended'
                # A missing end clock does not undo the source's explicit ended statement.
                # Carry its original citation through repeated reads of an older notice.
                rec['raw']['retained_published_status']=old['raw'].get('retained_published_status') or {
                    'status':'ended','source_url':old['source_url'],
                    'source_record_id':old['source_record_id'],'fetched_at':old['fetched_at'],
                    **{key:old['raw'][key] for key in ('source_text','source_row','notice_kind') if key in old['raw']}}
            if not rec.get('ended_at') and old.get('ended_at'):
                rec['ended_at']=old['ended_at']; rec['status']='ended'
                rec['raw']['retained_published_end']={'source_url':old['source_url'],'ended_at':old['ended_at'],
                    'fetched_at':old['fetched_at']}
            if rec.get('volume_gal') is None and old.get('volume_gal') is not None:
                rec['volume_gal']=old['volume_gal'];rec['volume_text']=old['volume_text']
                rec['raw']['retained_published_volume']={'source_url':old['source_url'],'fetched_at':old['fetched_at']}
            citations=list(old['raw'].get('related_source_records',[]))
            if old['source_url']!=rec['source_url']:
                citations.append({'source_url':old['source_url'],'source_record_id':old['source_record_id']})
            if citations: rec['raw']['related_source_records']=list({json.dumps(x,sort_keys=True):x for x in citations}.values())
        held[rec['event_id']]=rec

def unknown(source_id,row,url,now,exc,key=None):
    digest=hashlib.sha256(json.dumps(row,sort_keys=True).encode()).hexdigest()[:20]
    return event(source_id=source_id,source_record_id=f'unparsed:{key or digest}',
                 source_url=url,fetched_at=now,raw=raw_fields(row),parse_error=error_text(exc))

def load_state(sid, state_path, out):
    state = read_json(state_path, {}) or {}
    previous = read_json(out or EVENTS_DIR / f'{sid}.json', {}) or {}
    # Restore from either independently persisted artifact; a missing state cache is not a deletion.
    records = {r['event_id']: r for r in previous.get('records', [])}
    records.update(state.get('events', {}))
    state['events'] = records
    return state


def publish(sid,state,state_path,out,errors,meta=None):
    write_json(state_path,state)
    records=sorted(state.get('events',{}).values(),key=lambda r:(r.get('started_at') or '',r['event_id']))
    write_events(sid,records,ok=not errors,partial=bool(errors),error='; '.join(errors) or None,
                 meta={'registry_ids':[sid],**(meta or {})},path=out)
    # The refresh log shows only what a reader prints; a failure must say why.
    if errors:
        print(f'{sid}: FAILED {"; ".join(errors)}',file=sys.stderr)
    else:
        print(f'{sid}: {len(records)} records')
    return int(bool(errors))

def getter():
    session=requests.Session();session.headers.update(HEADERS)
    return lambda url:session.get(url,timeout=(20,90))
