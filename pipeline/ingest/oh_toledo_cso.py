"""Toledo daily CSO tables and annual CSO/SSO records.

Days are reporting units, not asserted episode boundaries. Adjacent dates alone
never prove continuous discharge. Table 2 SSOs exclude basement-backup tables.
Image-only annual CSO totals use a hash-bound, visually checked transcription.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
import re
import sys
from decimal import Decimal
from html import unescape
from pathlib import Path
from urllib.parse import urljoin, unquote
import requests
from common import BUILD_DIR, DATA_DIR, HEADERS, event, error_text, now_iso, read_json, write_events, load_outfall_registry
from ingest import oh_cso_history as H
from ingest import oh_akron_history as A
SOURCE_ID='oh-toledo-cso'
PERMIT='OH0027740'
PAGE_URL='https://toledo.oh.gov/residents/water/quality/combined-sewer-overflows-csos'
SSO_URL='https://cdn.toledo.oh.gov/uploads/documents/Public-Utilities/Sewers/2025-Annual-SSO-Report-Toledo.pdf'
ANNUAL_URL='https://cdn.toledo.oh.gov/uploads/documents/Public-Utilities/CSO/2025-City-of-Toledo-Annual-CSO-Report.pdf'
STATE_PATH=BUILD_DIR/'oh-toledo-cso-state.json'
REFERENCE=DATA_DIR/'reference'/'oh-toledo-cso-2025.json'


def make(key,url,now,raw,**kw):
    return event(source_id=SOURCE_ID,source_record_id=key,discharger_name='City of Toledo',
        npdes_permit=PERMIT,fetched_at=now,authority='City of Toledo',source_url=url,status='ended',raw=raw,**kw)


def parse_daily(text,url,now):
    rows=[];tables=0
    for page_no,page in enumerate(text.split('\f'),1):
        date=re.search(rf'CSO\s+REPORT\s+FOR:\s*({A.DATE})',page,re.I)
        if not date:continue
        tables+=1;date=A.day(date[1]);listed=0
        header=next((l for l in page.splitlines() if 'Minutes/day' in l), '')
        numeric_start=header.find('Minutes/day')
        for line in page.splitlines():
            if not re.match(r'^\s*\d+\s+',line):continue
            listed+=1
            m=re.match(r'^\s*(\d{1,3})\s+(.+?)\s+(\d[\d,]*(?:\.\d+)?)\s+('+A.NUMBER+r')(?:\s+(\*.*))?\s*$',line)
            if not m:
                if numeric_start>=0 and line[numeric_start:].strip() in ('','0','0.0'):continue
                if re.search(r'\s\d+(?:\.\d+)?\s*$',line.strip()) or re.search(r'\d\.\d',line):
                    raise ValueError(f'Toledo daily page {page_no}: unreadable numeric outfall row')
                continue
            oid,name,duration,vol,note=m.groups();oid=oid.zfill(3)
            zero = Decimal(duration.replace(',',''))==0 and not vol.startswith('<') and Decimal(vol)==0
            raw=A.raw_base('daily_cso',url,now,page_no,line.strip())
            raw.update(duration_minutes=duration,volume_mg=vol,volume_note=note,reporting_unit='outfall-day',cause=None,
                time_note='The report gives minutes and volume on this day, not clock starts, ends or separate episode boundaries.')
            if zero:
                raw['zero_discharge_report'] = {'source_url':url,'page':page_no,
                    'basis':'The daily report gives zero duration and zero volume for this outfall-day.'}
            rows.append(make(f'cso:{oid}:{date}',url,now,raw,event_type='cso',outfall_id=oid,
                outfall_name=name.strip(),started_at=date,time_precision='day',
                material='combined sewage and stormwater',volume_gal=H.gallons(vol),volume_text=f'{vol} MG',
                estimate_flag='estimated' if note and 'estimate' in note.lower() else 'unknown'))
        if not listed:raise ValueError('Toledo daily report has no readable outfall rows')
    if not tables:raise ValueError('Toledo daily PDF has no dated CSO report table')
    return rows


def parse_sso(text,url,now):
    rows={};active=False;table=False;locations={}
    for line in text.splitlines():
        m=re.match(r'^\s*(3\d{2})\s{2,}(.+?)\s{2,}(.+)$',line)
        if m:locations[m[1]]=m[3].strip()
    for page_no,page in enumerate(text.split('\f'),1):
        for line in page.splitlines():
            if 'Table 2: SSO Event Information' in line:active=True;table=True;continue
            if 'Water In Basement' in line or re.search(r'Table\s+3:',line):active=False
            if not active or not re.match(rf'^\s*{A.DATE}\s+',line):continue
            m=re.match(rf'^\s*({A.DATE})\s+(\d+)\s+(.+?)\s+({A.NUMBER})\s*$',line)
            if not m:raise ValueError(f'Toledo SSO page {page_no}: unreadable Table 2 row')
            date,oid,water,vol=m.groups();date=A.day(date);water=water.strip();key=(oid,date,water)
            obs={'date':date,'volume_mg':vol,'page':page_no,'source_text':line.strip(),'source_url':url}
            if key not in rows:
                raw=A.raw_base('sso_table2',url,now,page_no,line.strip())
                raw.update(observations=[],cause=None,location_description=locations.get(oid),reporting_unit='site-day',
                    time_note='Table 2 gives daily observations, not clock starts, ends or continuous-event boundaries. Repeated rows on the same site-day are retained together.')
                if water.lower() in ('none','n/a','ground','no water','basement'):raw['reached_water']=False
                rows[key]=make(f'sso:{oid}:{date}',url,now,raw,event_type='sso',outfall_id=oid,
                    outfall_name='SSO '+oid,waterbody_text=water,started_at=date,time_precision='day',material='sanitary sewage')
            rows[key]['raw']['observations'].append(obs)
    if not table or not rows:raise ValueError('Toledo SSO report has no readable Table 2 observations')
    for r in rows.values():
        obs=r['raw']['observations']
        if len(obs)==1:r.update(volume_gal=H.gallons(obs[0]['volume_mg']),volume_text=obs[0]['volume_mg']+' MG')
        else:
            r['volume_text']='; '.join(o['volume_mg']+' MG' for o in obs)+' (separate source rows)'
            if all(re.fullmatch(r'\d+(?:\.\d+)?',o['volume_mg']) for o in obs):
                r['raw']['computed_volume']={'gallons':int(sum(Decimal(o['volume_mg']) for o in obs)*1000000),
                    'formula':'sum(source row volumes in MG) * 1,000,000','inputs_mg':[o['volume_mg'] for o in obs],
                    'label':'Our sum of the published rows for this site-day; not a source-stated event total.'}
    return sorted(rows.values(),key=lambda r:r['source_record_id'])


def parse_annual(content,url,now):
    ref=read_json(REFERENCE,{})
    if hashlib.sha256(content).hexdigest()!=ref.get('sha256'):
        raise ValueError('Toledo annual CSO scan differs from the visually checked table; review is required')
    rows=[]
    for cells in ref['rows']:
        raw=A.raw_base('annual_cso',url,now,cells['page'],json.dumps(cells,ensure_ascii=False))
        raw.update(cells,reporting_unit='outfall-year',transcription=ref['method'],sha256=ref['sha256'])
        rows.append(make(f'cso:{cells["outfall_id"]}:annual:{ref["year"]}',url,now,raw,
            event_type='annual_total',outfall_id=cells['outfall_id'],outfall_name=cells['description'],
            waterbody_text=cells['receiving_water'],started_at=f'{ref["year"]}-01-01',time_precision='year',
            published_at=ref['published_at'],volume_gal=H.gallons(cells['volume_mg']),volume_text=cells['volume_mg']+' MG',
            material='combined sewage and stormwater'))
    return rows


def discover(page):
    docs={}
    for value in re.findall(r'''(?:href|value)=["']([^"']+)["']''',page,re.I):
        url=urljoin(PAGE_URL,unescape(value));name=unquote(url).lower()
        if '.pdf' not in name:continue
        if 'annual' in name:
            if '2025' in name and 'cso' in name:docs[url]=(url,'annual',{'source_id':SOURCE_ID})
            continue
        if ('report-' in name or 'report_' in name) and ('cso' in name or 'overflow' in name):docs[url]=(url,'daily',{'source_id':SOURCE_ID})
    docs.setdefault(ANNUAL_URL,(ANNUAL_URL,'annual',{'source_id':SOURCE_ID}))
    docs[SSO_URL]=(SSO_URL,'sso',{'source_id':SOURCE_ID})
    return list(docs.values())


def combine(rows,registry=None):
    registry=load_outfall_registry() if registry is None else registry
    points={str(o.get('outfall')).zfill(3):o for o in registry if o.get('npdes_permit')==PERMIT}
    historical={r['outfall_id']:r for r in read_json(REFERENCE,{}).get('historical_receiving_waters',[])}
    out={};annual={r['outfall_id']:r for r in rows if r['event_type']=='annual_total'}
    for source in rows:
        r=copy.deepcopy(source)
        if r['event_id'] in out:
            out[r['event_id']]['raw'].setdefault('other_documents',[]).append({'source_url':r['source_url'],'raw':r['raw']});continue
        context=annual.get(r['outfall_id']) if r['event_type']=='cso' else None
        if context:
            if not r['waterbody_text']:
                r['waterbody_text']=context['waterbody_text']
                r['raw']['water_basis']={'url':context['source_url'],'page':context['raw']['page'],
                    'basis':'Receiving water from the same outfall in the annual CSO table.'}
            if H.day(r)[:4]==H.day(context)[:4]:r['raw']['related_annual_records']=[{'event_id':context['event_id'],
                'source_url':context['source_url'],'basis':'Same outfall and year; annual summary, not an additional dated overflow.'}]
        if r['event_type']=='cso' and not r['waterbody_text'] and r['outfall_id'] in historical:
            water=historical[r['outfall_id']]
            r['waterbody_text']=water['receiving_water']
            r['raw']['water_basis']={'url':water['source_url'],'page':water['page'],'sha256':water['sha256'],
                'basis':'Receiving water from the same outfall in the historical annual CSO table.'}
        o=points.get(r['outfall_id']) if r['event_type']!='sso' else None
        if o:
            r.update(lat=o.get('lat'),lon=o.get('lon'),coord_source='outfall_layer')
            if not r['waterbody_text']:r['waterbody_text']=o.get('water_name');r['raw']['water_basis']='Same permitted outfall in the public registry.'
        out[r['event_id']]=r
    return sorted(out.values(),key=lambda r:(r['started_at'] or '',r['event_id']))


def refresh(path,now,session=None,*,force=False,page=None):
    session=session or requests.Session()
    if hasattr(session,'headers'):session.headers.update(HEADERS)
    try:
        if page is None:
            response=session.get(PAGE_URL,timeout=(20,90));response.raise_for_status();page=response.text
        docs=discover(page)
        if not any(kind=='daily' for _,kind,_ in docs):raise ValueError('Toledo page has no daily report links')
    except (requests.RequestException,ValueError) as e:return combine(H.held(path)),{'errors':{'index':error_text(e)}}
    parsers={'daily':lambda b,u,n:parse_daily(H.pdf_text(b),u,n),
             'sso':lambda b,u,n:parse_sso(H.pdf_text(b),u,n),'annual':parse_annual}
    rows,meta=A.refresh_documents(docs,path,now,session,force=force,parsers=parsers)
    status=re.search(r'There (?:are|is) (?:no )?combined sewer overflows?[^.]*\.',page,re.I)
    meta['page_status']=status[0] if status else None
    meta['reporting_units']='Daily CSO outfall-days, SSO site-days and separate annual CSO totals; days are not asserted to be separate discharge episodes.'
    return combine(rows),meta


def main(argv=None):
    ap=argparse.ArgumentParser();ap.add_argument('--force',action='store_true')
    ap.add_argument('--state',type=Path,default=STATE_PATH);ap.add_argument('--out',type=Path)
    args=ap.parse_args(argv);rows,meta=refresh(args.state,now_iso(),force=args.force);errors=meta['errors'];ok=not errors
    path=write_events(SOURCE_ID,rows,ok=ok,partial=not ok and bool(rows),error=error_text(ValueError('; '.join(errors.values()))) if errors else None,meta=meta,path=args.out)
    print(f'{SOURCE_ID}: {len(rows)} records, {len(errors)} errors -> {path}')
    return 0 if ok else 1

if __name__ == '__main__':
    sys.exit(main())
