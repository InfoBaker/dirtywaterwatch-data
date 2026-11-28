"""Hourly archive of Euclid's 17 latest-event station records. No inferred ends."""
import argparse
import json
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import requests
from common import BUILD_DIR, event, now_iso, read_json, save_raw, error_text
from ingest import oh_city_cso_common as C
SOURCE_ID='oh-euclid-cso-notification'
PERMIT='OH0031062'
URL='https://www.euclidgis.com:8088/csostationdata'
PAGE='https://www.cityofeuclid.gov/combined-sewer-overflow-public-notification'
STATE=BUILD_DIR/'oh-euclid-cso-state.json'

SENTINEL='0001-01-01T00:00:00'

def source_clock(value):
    return None if value==SENTINEL else C.clock(value)

def parse(row,now):
    if not isinstance(row,dict): raise ValueError('source row is not an object')
    start=source_clock(row.get('lastEventStartDate'))
    if not start: return None
    num=str(row['siteName']).removeprefix('CSO_')
    if not num.isdigit(): raise ValueError('unknown station name')
    num=num.zfill(3); end=source_clock(row.get('lastEventEndDate')); volume=C.number(row.get('lastEventTotalVolume'))
    raw=C.raw_fields(dict(row)); raw['public_access_areas']=row.get('publicAccessArea')
    raw['source_updated_at_precision']='hour'
    updated=source_clock(row.get('dataDate'))
    active=False
    if row.get('lastEventEndDate')==SENTINEL:
        raw['status_basis']='The city map treats a dated start with the minimum-date end sentinel as active when meter data is no more than 12 hours old.'
        if updated:
            observed=datetime.fromisoformat(updated)
            if observed.tzinfo is None: observed=observed.replace(tzinfo=ZoneInfo('America/New_York'))
            age=(datetime.fromisoformat(now.replace('Z','+00:00'))-observed).total_seconds()/3600
            active=0<=age<=12
            raw['meter_age_hours']={'value':age,'calculated_by':'DirtyWaterWatch',
                'formula':'(fetch time - source data time interpreted in Eastern time) / 3600',
                'inputs':{'fetched_at':now,'dataDate':row.get('dataDate')}}
    raw['unit_basis']='Euclid map JavaScript divides lastEventTotalVolume by 1,000,000 and labels the result million gallons.'
    water=str(row.get('receivingWater') or '').strip() or None
    loc=C.placement(PERMIT,num)
    # The station feed explicitly names the receiving water, even when EPA's old row does not.
    slug={'Lake Erie':'lake-erie-oh','Euclid Creek':'euclid-creek-oh'}.get(water)
    if slug: loc.update(water_slugs=[slug],water_match='outfall_registry')
    if end and end<start: raw['source_time_issue']='Published end precedes published start; retained as published.'
    return event(source_id=SOURCE_ID,source_record_id=f'{num}:{start}',npdes_permit=PERMIT,
        event_type='cso',status='ended' if end else ('ongoing' if active else 'unknown'),outfall_id=num,outfall_name=row.get('siteNameFull'),
        discharger_id='oh-city-of-euclid-wwtp-oh0031062',discharger_name='City of Euclid WWTP',
        started_at=start,ended_at=end,time_precision='minute',source_updated_at=updated,
        waterbody_text=water,volume_gal=volume,volume_text=f'{row["lastEventTotalVolume"]} gallons' if volume is not None else None,
        source_url=URL,fetched_at=now,authority='City of Euclid',raw=raw,**loc)

def run(get,now,state_path=STATE,out=None):
    state=C.load_state(SOURCE_ID,state_path,out);errors=[];records=[]
    try:
        resp=get(URL);resp.raise_for_status();rows=resp.json()
        if not isinstance(rows,list) or not rows: raise ValueError('station list missing or empty')
        save_raw(SOURCE_ID,json.dumps(rows),'json')
        for row in rows:
            try:
                rec=parse(row,now)
                if rec: records.append(rec)
            except (ValueError,KeyError,TypeError) as exc:
                errors.append(error_text(exc));records.append(C.unknown(SOURCE_ID,row,URL,now,exc))
        state['last_poll']={'at':now,'stations':len(rows)}
    except (requests.RequestException,ValueError,TypeError) as exc: errors.append(error_text(exc))
    C.merge(state,records)
    return C.publish(SOURCE_ID,state,state_path,out,errors,{'poll':state.get('last_poll')})

def main(argv=None):
    ap=argparse.ArgumentParser();ap.add_argument('--file');ap.add_argument('--out');a=ap.parse_args(argv)
    if a.file:
        if not a.out: ap.error('--file requires --out')
        class Saved:
            def raise_for_status(self): pass
            def json(self): return json.loads(Path(a.file).read_text())
        return run(lambda url:Saved(),now_iso(),Path(a.out).with_suffix('.state.json'),Path(a.out))
    return run(C.getter(),now_iso())

if __name__ == '__main__': raise SystemExit(main())
