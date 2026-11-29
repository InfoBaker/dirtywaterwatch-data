"""Daily recent public EmNet export and resumable, explicit year-by-year backfill.

Only the eight enabled mappings published in main.js are requested. Source event IDs
survive range overlap and corrections. The permit supplies the outfall crosswalk.
"""
import argparse
import hashlib
import json
import time
from datetime import datetime,timedelta
from pathlib import Path
from urllib.parse import urlencode
import requests
from common import BUILD_DIR,event,now_iso,read_json,save_raw,error_text,write_json
from ingest import oh_city_cso_common as C
SOURCE_ID='oh-defiance-cso'
PERMIT='OH0024899'
PAGE='https://apps.emnet.net/defiance-pub-map/'
API=PAGE+'php/calls.php'
PERMIT_URL='https://dam.assets.ohio.gov/image/upload/epa.ohio.gov/Portals/35/permits/doc/2PD00013.pdf'
STATE=BUILD_DIR/'oh-defiance-cso-state.json'
SITES={rid:dict(name=name,node_id=node,outfall=outfall,water=water,water_slug=slug) for rid,name,node,outfall,water,slug in [
 (200030,'A-1',13510,'002','Auglaize River','auglaize-river-oh'),
 (200032,'A-5',13523,'006','Auglaize River','auglaize-river-oh'),
 (200034,'A-6',13525,'007','Auglaize River','auglaize-river-oh'),
 (200036,'A-16',13528,'017','Maumee River','maumee-river-oh'),
 (200038,'A-17',13507,'018','Auglaize River','auglaize-river-oh'),
 (200040,'M-7',13527,'027','Maumee River','maumee-river-oh'),
 (200042,'NE-3',13505,'032','Maumee River','maumee-river-oh'),
 (200044,'NE-4',13521,'033','Maumee River','maumee-river-oh')]}

def report_url(site,start,end):
    return API+'?'+urlencode(dict(method='getReport',nodeId=site,startDt=start,endDt=end))

def parse(row,site,now,url=None):
    if not isinstance(row,dict): raise ValueError('source row is not an object')
    if site not in SITES: raise ValueError('unpublished report mapping')
    mapping=SITES[site];start=C.clock(row['start_dt']);end=C.clock(row.get('end_dt'))
    if not start or row.get('event_id') is None: raise ValueError('missing event identity or start')
    volume=C.number(row.get('overflowVolume'));raw=C.raw_fields(dict(row))
    raw.update(report_id=site,node_id=mapping['node_id'],permit_crosswalk_url=PERMIT_URL,
        permit_crosswalk_basis='Ohio EPA permit 2PD00013*VD, Part II E, pages 26-27.',
        unit_conversion={'calculated_by':'DirtyWaterWatch','formula':'gallons = published million gallons × 1,000,000','input_mg':volume},
        affected_waters_map='Auglaize River, Maumee River' if mapping['name'].startswith('A-') else 'Maumee River')
    if end and end<start: raw['source_time_issue']='Published end precedes published start; retained as published.'
    loc=C.placement(PERMIT,mapping['outfall']);loc.update(water_slugs=[mapping['water_slug']],water_match='outfall_registry')
    return event(source_id=SOURCE_ID,source_record_id=f'{site}:{row["event_id"]}',npdes_permit=PERMIT,
        discharger_id='oh-defiance-wwtp-oh0024899',discharger_name='City of Defiance',event_type='cso',
        status='ended' if end else 'unknown',outfall_id=mapping['outfall'],outfall_name=mapping['name'],
        started_at=start,ended_at=end,time_precision='second',waterbody_text=mapping['water'],
        volume_gal=volume*1000000 if volume is not None else None,
        volume_text=f'{row["overflowVolume"]} million gallons' if volume is not None else None,
        source_url=url or report_url(site,start[:10]+' 00:00',start[:4]+'-12-31 23:59'),
        fetched_at=now,authority='City of Defiance, EmNet public map',raw=raw,**loc)

FIRST_BACKFILL_YEAR = 2017   # the first year the builder queried; Defiance's export has starts from 2020

def annual_ranges(first,last):
    if first>last: raise ValueError('backfill years reversed')
    return [(f'{y}-01-01 00:00',f'{y}-12-31 23:59') for y in range(first,last+1)]

def recent_range(now):
    day=datetime.fromisoformat(now.replace('Z','+00:00')).date()
    return ((day-timedelta(days=30)).isoformat()+' 00:00',(day+timedelta(days=1)).isoformat()+' 23:59')

def run(get,now,state_path=STATE,out=None,years=None,pause=lambda:time.sleep(3)):
    state=C.load_state(SOURCE_ID,state_path,out);errors=[]
    if not years and state.get('last_daily')==now[:10]: return 0
    completed=state.setdefault('completed_backfill',{})
    for start,end in annual_ranges(*years) if years else [recent_range(now)]:
        for site in SITES:
            key=f'{site}:{start}:{end}'
            if years and key in completed: continue
            url=report_url(site,start,end);records=[];bad=False
            try:
                resp=get(url);resp.raise_for_status();rows=resp.json()
                if not isinstance(rows,list): raise ValueError('report export is not a list')
                save_raw(SOURCE_ID,json.dumps({'report_id':site,'start':start,'end':end,'rows':rows}),hashlib.sha256(url.encode()).hexdigest()[:16]+'.json')
                for row in rows:
                    try: records.append(parse(row,site,now,url))
                    except (ValueError,KeyError,TypeError) as exc:
                        bad=True;errors.append(error_text(exc));records.append(C.unknown(SOURCE_ID,row,url,now,exc))
                C.merge(state,records)
                if years and not bad: completed[key]={'read_at':now,'rows':len(rows)}
                write_json(state_path,state)
            except (requests.RequestException,ValueError,TypeError) as exc: errors.append(error_text(exc))
            pause()
    if not years and not errors: state['last_daily']=now[:10]
    return C.publish(SOURCE_ID,state,state_path,out,errors,{'completed_backfill':completed,'recent_days':30})

def main(argv=None):
    # --backfill alone (the refresh workflow's one-time history load passes no years) reads FIRST_BACKFILL_YEAR to this
    # year; --backfill FIRST_YEAR LAST_YEAR reads that range
    ap=argparse.ArgumentParser();ap.add_argument('--backfill',nargs='*',type=int,metavar='YEAR')
    ap.add_argument('--out');a=ap.parse_args(argv)
    years=a.backfill
    if years is not None:
        if len(years)==0: years=[FIRST_BACKFILL_YEAR,int(now_iso()[:4])]
        elif len(years)!=2: ap.error('--backfill takes no years or FIRST_YEAR LAST_YEAR')
    return run(C.getter(),now_iso(),Path(a.out).with_suffix('.state.json') if a.out else STATE,
               Path(a.out) if a.out else None,years=years)

if __name__ == '__main__': raise SystemExit(main())
