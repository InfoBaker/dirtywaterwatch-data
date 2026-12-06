"""Sandusky alert PDFs and annual dated CSO table under one retained event identity.

The notices name possible discharge points, not the outfalls that actually overflowed.
Keep one system event. Persist notice identity across corrected starts; annual and
supplemental records join by the published start when no document match is known;
never allocate a system volume across possible outfalls. Recheck current PDFs hourly,
annual PDFs weekly. A removed alert, blank end or failed fetch never closes an event.
"""
import argparse
import hashlib
import json
import re
from datetime import datetime,timedelta
from html import unescape
from pathlib import Path
from urllib.parse import parse_qsl,quote,urlencode,urljoin,urlsplit,urlunsplit
import requests
from common import BUILD_DIR,event,now_iso,read_json,save_raw,error_text
from ingest import oh_city_cso_common as C
from ingest.oh_cso_pdf_notices import pdf_text
SOURCE_ID='oh-sandusky-cso-notices'
PERMIT='OH0027332'
PAGE='https://www.cityofsandusky.com/government/department/public_works/sewer/sewer_notification_plan.php'
STATE=BUILD_DIR/'oh-sandusky-cso-state.json'
OUTFALLS=['004','005','006','007','008','009','011','013','014','015','016','017','019','021']
# Initial notices write 11/26/26 and 02:30 PM; the seven-day supplemental notice
# (December 2026) writes 11-26-2026 and 2:30 P.M. (or 3:50 A.M).
DATE=r'\d{1,2}[/-]\d{1,2}[/-](?:\d{4}|\d{2})'
CLOCK=r'\d{1,2}:\d{2}\s*[AP]\.?\s*M\b\.?'

def links(html):
    out=[]
    for href in re.findall(r'href\s*=\s*["\']([^"\']+)["\']',html,re.I):
        href=unescape(href)
        if not re.search(r'\.pdf(?:\?|$)',href,re.I) or not re.search(r'CSO|Combined.*Sewer.*Overflow',href,re.I): continue
        u=urlsplit(urljoin(PAGE,href));url=urlunsplit((u.scheme,u.netloc,quote(u.path,safe='/%'),u.query,''))
        if url not in out: out.append(url)
    return out

def source_dt(day,clock):
    day=day.replace('-','/')
    fmt='%m/%d/%Y' if len(day.rsplit('/',1)[-1])==4 else '%m/%d/%y'
    meridiem=re.search(r'([AP])\.?\s*M\b\.?',clock,re.I)
    if meridiem: clock=clock[:meridiem.start()].strip()+' '+meridiem[1].upper()+'M'
    return datetime.strptime(day+' '+clock.strip(),fmt+(' %I:%M %p' if meridiem else ' %H%M')).isoformat()

def record(start,end,status,url,now,raw,volume=None,volume_text=None,water='Sandusky Bay and Pipe Creek'):
    raw.update(state='OH',time_zone=None,time_note=C.TIME_NOTE,status_time_basis=C.STATUS_TIME_BASIS,potential_outfalls=OUTFALLS,
        outfall_scope='These are possible discharge points; the source does not identify the outfalls active in this event.')
    if start and end and end<start: raw['source_time_issue']='Published end precedes published start; retained as published.'
    return event(source_id=SOURCE_ID,source_record_id='system:'+start,event_type='cso',status=status,
        discharger_id='oh-city-of-sandusky-wpc-oh0027332',discharger_name='City of Sandusky WPC',npdes_permit=PERMIT,
        started_at=start,ended_at=end,time_precision='minute',waterbody_text=water,
        water_slugs=[slug for name,slug in [('Sandusky Bay','sandusky-bay-oh'),('Pipe Creek','pipe-creek-oh')] if name.lower() in water.lower()],water_match='name',volume_gal=volume,volume_text=volume_text,
        authority='City of Sandusky',source_url=url,fetched_at=now,raw=raw)

def parse_notice(text,url,now):
    flat=' '.join(text.split())
    day=re.search(r'Date discharge commenced:\s*('+DATE+')',flat,re.I)
    begin=re.search(r'Approximate time discharge\s*(?:commenced:\s*)?('+CLOCK+')',flat,re.I)
    if not day or not begin: raise ValueError('notice start missing')
    start=source_dt(day[1],begin[1]);end=None
    streams=re.search(r'affected by the discharge:\s*(.*?)\s*Discharge Logistics',flat,re.I)
    if not streams or not streams[1].strip(): raise ValueError('notice receiving waters missing')
    water=streams[1].strip()
    stop=re.search(r'Approximate time discharge\s*ended:\s*('+DATE+r')\s+('+CLOCK+')',flat,re.I)
    # The supplemental notice gives the end on two lines: "Date discharge ended: 11-27-2026"
    # and "Approximate time discharge ended: 3:50 A.M".
    end_day=re.search(r'Date discharge ended:\s*('+DATE+')',flat,re.I)
    end_clock=re.search(r'Approximate time discharge\s*ended:\s*('+CLOCK+')',flat,re.I)
    if stop: end=source_dt(stop[1],stop[2])
    elif end_day and end_clock: end=source_dt(end_day[1],end_clock[1])
    status=re.search(r'Discharge continuing or ended:\s*(continuing|ended)',flat,re.I)
    status='ended' if end or (status and status[1].lower()=='ended') else ('ongoing' if status and status[1].lower()=='continuing' else 'unknown')
    access=re.search(r'Public Access Areas potentially(.*?)(?:Point of Contact|$)',flat,re.I)
    volume=re.search(r'Volume(?:\s+discharged|\s+of\s+discharge)?\s*:\s*([\d,.]+)\s*(MG|million gallons|gallons)',flat,re.I)
    cause=re.search(r'Cause\s*:\s*([^\n]+)',text,re.I)
    v=C.number(volume[1].replace(',','')) if volume else None
    gal=v*(1000000 if volume[2].lower()!='gallons' else 1) if volume else None
    raw={'source_text':text,'public_access_areas':access[1].strip() if access else None,
         'cause':cause[1].strip() if cause else None,'notice_kind':'supplemental' if 'supplemental' in flat.lower() else 'initial',
         'approximate_times':True}
    # A clock-only ending has no published calendar date; preserve it without inventing one.
    if not end and re.search(r'ended:\s*'+CLOCK,flat,re.I): raw['end_note']='End clock given without a date; retained in source text.'
    if not end and end_day and not end_clock: raw['end_note']='End date given without a clock; retained in source text.'
    return record(start,end,status,url,now,raw,gal,volume[0] if volume else None,water)

def parse_annual(text,url,now):
    rows=[];section=None
    pattern=re.compile(r'^\s*(\d{1,2}-[A-Za-z]{3}-\d{2})\s+('+DATE+r')\s+(\d{4})\s+('+DATE+r')\s+(\d{4})\s+([\d.]+)\s+([\d.]+)\s+(.+?)\s+(?:\d|n/a)',re.I)
    for line in text.splitlines():
        if 'WET WEATHER CSO SUMMARY DATA BY DATE' in line: section='wet'
        elif 'DRY WEATHER CSO SUMMARY DATA BY DATE' in line: section='dry'
        elif re.match(r'\s*TOTAL\b',line): section=None
        if section is None: continue
        m=pattern.search(line)
        if not m:
            if re.match(r'\s*\d{1,2}-[A-Za-z]{3}-\d{2}\b',line):
                rows.append(C.unknown(SOURCE_ID,{'source_row':line.strip()},url,now,ValueError('annual event row not understood')))
            continue
        try:
            start=source_dt(m[2],m[3]);end=source_dt(m[4],m[5]);vol=C.number(m[7])
            rows.append(record(start,end,'ended',url,now,{'source_row':line.strip(),'cause':m[8].strip(),
                'duration_hours':C.number(m[6]),'notice_kind':'annual','weather_section':section,
                'approximate_times':True,'volume_mg':vol,
                'unit_conversion':{'calculated_by':'DirtyWaterWatch','formula':'gallons = published million gallons × 1,000,000','input_mg':vol}},
                vol*1000000,m[7]+' million gallons'))
        except (ValueError,TypeError,OverflowError) as exc:
            rows.append(C.unknown(SOURCE_ID,{'source_row':line.strip()},url,now,exc))
    if not rows: raise ValueError('annual dated event table not found')
    return rows

def document_address(url):
    """Cache versions do not identify a different document; other query keys do."""
    u=urlsplit(url)
    query=sorted((k,v) for k,v in parse_qsl(u.query,keep_blank_values=True)
                 if k.lower() not in {'t','v','ts'})
    return urlunsplit((u.scheme.lower(),u.netloc.lower(),u.path,urlencode(query),''))

def notice_documents(rec):
    """Saved bindings also survive loss of the separate document/state cache."""
    urls=list(rec['raw'].get('notice_documents',[]))
    if rec['raw'].get('notice_kind') in ('initial','supplemental'):
        urls.append(rec['source_url'])
    return list(dict.fromkeys(document_address(url) for url in urls))

ASSERTION_FIELDS=('started_at','ended_at','status','volume_gal','volume_text',
                  'waterbody_text','water_slugs','water_match','time_precision')

def assertions(rec):
    return {key:rec.get(key) for key in ASSERTION_FIELDS}

def retain_corrected_fields(old,rec):
    """A reread is not a correction of an unchanged measurement in an older notice.

    Persist parsed assertions per address in the event, independently of the cache.
    Only a changed assertion from a bound document can revise a superseded value.
    On migration, an initial notice cannot override a supplemental or annual notice.
    Fetch clocks and wording changes do not establish document chronology.
    """
    snapshots=dict(old['raw'].get('document_assertions',{}))
    old_address=document_address(old['source_url'])
    if old_address not in snapshots:
        original=old
        if old['raw'].get('source_text') and old['raw'].get('notice_kind') in ('initial','supplemental'):
            original=parse_notice(old['raw']['source_text'],old['source_url'],old['fetched_at'])
        snapshots[old_address]=assertions(original)
    address=document_address(rec['source_url'])
    incoming=assertions(rec)
    previous=snapshots.get(address)
    rank={'initial':0,'supplemental':1,'annual':2}
    older=(rank.get(rec['raw'].get('notice_kind'),0)<rank.get(old['raw'].get('notice_kind'),0))
    retained=dict(old['raw'].get('retained_published_fields',{}))
    for key in ASSERTION_FIELDS:
        # Empty fields do not withdraw a saved value. The common merge handles
        # missing end/volume and explicit ended status, including their citations.
        if rec.get(key)==old.get(key): continue
        unchanged=previous is not None and incoming[key]==previous.get(key)
        if old.get(key) not in (None,'',[]) and (unchanged or (previous is None and older)):
            retained.setdefault(key,{'value':old[key],'source_url':old['source_url'],
                                    'source_record_id':old['source_record_id'],'fetched_at':old['fetched_at']})
            # Leave the common merge's ended-status retention/provenance intact.
            if key=='status' and old[key]=='ended' and not rec.get('ended_at'): continue
            rec[key]=old[key]
        else:
            retained.pop(key,None)
    snapshots[address]=incoming
    rec['raw']['document_assertions']=snapshots
    if retained: rec['raw']['retained_published_fields']=retained

def merge_records(state,rows):
    held=state.setdefault('events',{})
    for rec in rows:
        if rec.get('parse_error'):
            C.merge(state,[rec])
            continue
        urls=notice_documents(rec)
        matches=[old for old in held.values() if set(urls).intersection(notice_documents(old))]
        old=matches[0] if len(matches)==1 else held.get(rec['event_id'])
        if old is None:
            # A new supplemental/annual URL may use a corrected start whose published
            # event identifier still contains the original start.
            matches=[r for r in held.values() if not r.get('parse_error') and r.get('started_at')==rec['started_at']]
            if len(matches)==1: old=matches[0]
        if old:
            rec['event_id']=old['event_id'];rec['source_record_id']=old['source_record_id']
            urls=notice_documents(old)+urls
            retain_corrected_fields(old,rec)
            revisions=list(old['raw'].get('published_start_revisions',[]))
            if old['started_at']!=rec['started_at']:
                prior=old['raw'].get('retained_published_fields',{}).get('started_at',old)
                revisions.append({'started_at':old['started_at'],
                    **{key:prior[key] for key in ('source_url','source_record_id','fetched_at')}})
            if revisions: rec['raw']['published_start_revisions']=revisions
        if urls: rec['raw']['notice_documents']=list(dict.fromkeys(urls))
        rec['raw'].setdefault('document_assertions',{document_address(rec['source_url']):assertions(rec)})
        C.merge(state,[rec])

def run(get,now,state_path=STATE,out=None,text_of=None):
    state=C.load_state(SOURCE_ID,state_path,out);errors=[];docs=state.setdefault('documents',{})
    try:
        resp=get(PAGE);resp.raise_for_status();urls=links(resp.text)
        if not urls: raise ValueError('no CSO notice links on notification page')
    except (requests.RequestException,ValueError) as exc:
        return C.publish(SOURCE_ID,state,state_path,out,[error_text(exc)])
    for url in urls:
        annual='annual' in url.lower();prior=docs.get(url)
        if annual and prior and datetime.fromisoformat(now.replace('Z','+00:00'))-datetime.fromisoformat(prior['read_at'].replace('Z','+00:00'))<timedelta(days=7): continue
        try:
            resp=get(url);resp.raise_for_status();text=text_of(resp) if text_of else pdf_text(resp.content)
            # Keep original public text for review and removal-list processing, including public contact blocks.
            save_raw(SOURCE_ID,json.dumps({'source_url':url,'source_text':text}),hashlib.sha256(url.encode()).hexdigest()[:16]+'.json')
            if not text.strip(): raise ValueError('PDF has no text layer')
            rows=parse_annual(text,url,now) if annual else [parse_notice(text,url,now)]
            merge_records(state,rows)
            errors.extend(r['parse_error'] for r in rows if r.get('parse_error'))
            if any(r.get('parse_error') for r in rows): continue
            docs[url]={'read_at':now,'sha256':hashlib.sha256(text.encode()).hexdigest(),'events':len(rows),
                       'event_ids':[row['event_id'] for row in rows]}
        except (requests.RequestException,ValueError,KeyError,TypeError,ImportError) as exc:
            # Name the document, so a failed notice can be found on the city's page.
            errors.append(f'{Path(urlsplit(url).path).name.replace("%20"," ")}: {error_text(exc)}')
    return C.publish(SOURCE_ID,state,state_path,out,errors,{'listed_documents':urls,'documents':docs})

def main(argv=None):
    ap=argparse.ArgumentParser();ap.add_argument('--out');a=ap.parse_args(argv)
    return run(C.getter(),now_iso(),Path(a.out).with_suffix('.state.json') if a.out else STATE,Path(a.out) if a.out else None)

if __name__ == '__main__': raise SystemExit(main())
