"""Akron's linked logs, daily volumes and annual matrix; not a feed.

Annual and daily cells are outfall-day aggregates, not extra overflow episodes.
A daily total belongs in volume_gal only when exactly one fully bounded log event
fits that day. Otherwise it remains cited daily evidence on one record, with links
from the other intervals. No duration is converted into an end time.
"""
from __future__ import annotations
import copy
import hashlib
import io
import re
import time
from collections import defaultdict, Counter
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urljoin
from html import unescape
import requests
from common import HEADERS, event, error_text, read_json, save_raw, url_host, write_json
from ingest import oh_cso_history as H

SOURCE_ID='oh-akron-cso-notifications'
PERMIT='OH0023833'
ANNUAL_URL='https://www.akronwaterwaysrenewed.com/sites/default/files/docs/Combined%20Sewer%20Overflow%20Notification%20Plan%20Annual%20Report%202025.pdf'
DATE=r'\d{1,2}/\d{1,2}/\d{4}'
NUMBER=r'(?:<\s*)?\d+(?:\.\d+)?'
# A document only sites that left the map list, once it answers gone, is asked again at most this often (the reader's
# state, 'gone_documents'): one request a week each instead of one every hourly run. Weekly, not never: a 404 can be
# brief (a site rebuild, a file renamed back) and Akron may put a document back, which a weekly ask finds within a week
# with no one watching; it is also the cadence these documents' annual reports are read at.
GONE_ASK_AGAIN_HOURS=168


def day(value):return datetime.strptime(value,'%m/%d/%Y').date().isoformat()


def site(value):
    value=re.sub(r'[^a-z0-9]','',str(value).lower())
    m=re.search(r'(rack|basin|cso)(\d+)',value)
    if m:return ('basin' if m[1]=='basin' else 'rack')+m[2].zfill(2)
    return {'cuyahogaststoragefacility':'cssf','cuyahogastreetstoragefacility':'cssf','ohiocanalinterceptortunnel':'ocit',
            'goodyearretentiontank':'basin02'}.get(value,value)


def raw_base(kind,url,now,page,text):
    return {'report_kind':kind,'report_label':{'log':'Site overflow log','daily_total':'Provisional daily volume',
        'annual':'Annual outfall-day report','annual_dry':'Annual dry-weather report',
        'daily_cso':'Daily CSO report','sso_table2':'Daily SSO observation','annual_cso':'Annual CSO total'}.get(kind,kind),
            'document_url':url,'page':page,'source_text':text,
            'state':'OH','time_zone':'America/New_York','_last_seen_in_source':now}


def make(key,url,now,raw,**kw):
    return event(source_id=SOURCE_ID,source_record_id=key,event_type='cso',status='ended',
        discharger_name='City of Akron',npdes_permit=PERMIT,fetched_at=now,
        authority='City of Akron, Akron Waterways Renewed',source_url=url,
        material='combined sewage and stormwater',raw=raw,**kw)


def parse_log(text,url,now):
    ident=re.search(r'Outfall Number:\s*(\S+)\s+Receiving Water:\s*([^\n]+)',text)
    if not ident:raise ValueError('Akron site log has no outfall and receiving-water header')
    station,water=ident.groups();outfall=station[-3:]
    title=text.splitlines()[0].strip();name=title.replace(' Overflow Report','')
    key=site(name)
    pattern=re.compile(rf'^\s*({DATE}(?:\s+\d{{1,2}}:\d{{2}})?)\s+([01])\s+Overflow (Start|Stop)\s*$')
    signals=[]
    for page_no,page in enumerate(text.split('\f'),1):
        for line in page.splitlines():
            if not re.match(rf'^\s*{DATE}\s+\d',line):continue
            m=pattern.match(line)
            if not m or (m[2]=='1')!=(m[3]=='Start'):raise ValueError('Akron log has an unreadable status row')
            at=H.local(m[1]).isoformat() if ':' in m[1] else day(m[1])
            signals.append({'at':at,'status':m[2],'page':page_no,'source_text':line.strip()})
    # Reports are newest first. Reverse first to preserve source order in tied minutes.
    signals=sorted(reversed(signals),key=lambda r:r['at'])
    rows=[];cur=None;ordinals=Counter()
    for s in signals:
        if s['status']=='1':
            if cur is None:
                raw=raw_base('log',url,now,s['page'],s['source_text'])
                raw.update(site=key,station=station,signals=[],provisional=True,
                    time_note='Local clock times from the site log, read in America/New_York. Repeated fall-hour times use the first occurrence.',
                    caveat='Akron says the real-time data has not yet been reviewed for accuracy.')
                ordinals[s['at']]+=1
                suffix='' if ordinals[s['at']]==1 else ':'+str(ordinals[s['at']])
                cur=make(f'{outfall}:log:{s["at"]}{suffix}',url,now,raw,outfall_id=outfall,
                         outfall_name=name,waterbody_text=water.strip(),started_at=s['at'],time_precision='day' if len(s['at'])==10 else 'minute')
                cur['status']='unknown' # A historical start alone does not establish it is still flowing now.
                rows.append(cur)
            cur['raw']['signals'].append(s)
        elif cur is not None:
            cur['raw']['signals'].append(s)
            cur.update(ended_at=s['at'],status='ended')
            cur['raw']['ended_at_precision']='day' if len(s['at'])==10 else 'minute';cur=None
    if not signals and not re.search(r'Date\s*/\s*Time\s+Status',text):
        raise ValueError('Akron log has no status table')
    return rows


def parse_daily_totals(text,url,now):
    rows=[];seen=set();tables=0;columns=[]
    for page_no,page in enumerate(text.split('\f'),1):
        for line in page.splitlines():
            heads=list(re.finditer(r'Rack\s+\d+|Basin\s+\d+|CSSF|OCIT',line))
            if 'Date' in line and heads:
                columns=[(site(m[0]),(m.start()+m.end())/2) for m in heads];tables+=1;continue
            m=re.match(rf'\s*({DATE})\s+12:00:00 AM\s+',line)
            if not m:continue
            if not columns:raise ValueError('Akron daily totals missing column headers')
            cells=list(re.finditer(NUMBER,line[m.end():]));used=set()
            for cell in cells:
                pos=m.end()+(cell.start()+cell.end())/2
                col=min(columns,key=lambda c:abs(c[1]-pos))[0]
                if col in used:raise ValueError('Akron daily total has multiple values in one column')
                used.add(col);vol=cell[0]
                if float(vol)<=0:continue
                date=day(m[1]);identity=(col,date)
                if identity in seen:raise ValueError('Akron daily total repeats a site-day')
                seen.add(identity)
                raw=raw_base('daily_total',url,now,page_no,line)
                raw.update(site=col,volume_mg=vol,provisional=True,reporting_unit='outfall-day',
                    time_note='The table gives a daily total, not a clock start or end.')
                rows.append(make(f'{col}:daily:{date}',url,now,raw,outfall_name=col,
                    started_at=date,time_precision='day',volume_gal=H.gallons(vol),volume_text=f'{vol} MG'))
    if not tables:raise ValueError('Akron daily totals have no readable table')
    return rows


def matrix_text(page):
    """Honor unusually large PDF character spacing, which pypdf text mode omits.

    The matrix writes separate cells as a single Tj string with Tc around 4.5.
    TJ adjustments cancel Tc inside a number. Insert delimiters only at the large
    remaining gaps. This changes extraction in memory, never the saved source PDF.
    """
    from pypdf.generic import TextStringObject
    content=page.get_contents();tc=0
    for args,op in content.operations:
        if op==b'Tc':tc=float(args[0])
        if op not in (b'Tj',b'TJ'):continue
        arr=[args[0]] if op==b'Tj' else args[0]
        chars=''.join(el for el in arr if isinstance(el,str))
        if not re.fullmatch(r'[0-9.<> ]+',chars):continue
        value='';kern=0
        for el in arr:
            if isinstance(el,str):
                for char in el:
                    if value and tc-kern/1000>0.7:value+=' '
                    value+=char;kern=0
            else:kern+=float(el)
        value='|'+value
        if op==b'Tj':args[0]=TextStringObject(value)
        else:args[0][:]=[TextStringObject(value)]
    page.replace_contents(content)
    if page.rotation:page.transfer_rotation_to_content()
    return page.extract_text(extraction_mode='layout')


def parse_annual(content,url,now,*,include_zero=False):
    from pypdf import PdfWriter
    writer=PdfWriter(clone_from=io.BytesIO(content));rows=[];waters={}
    for p in writer.pages:
        t=p.extract_text(extraction_mode='layout',layout_mode_strip_rotated=False)
        for line in t.splitlines():
            m=re.match(r'\s*3PF00000(\d{3})\s+.+?\s+(Little Cuyahoga River|Ohio and Erie Canal|Cuyahoga River|Camp Brook)\s*$',line)
            if m:waters[m[1]]=m[2]
    for page_no,p in enumerate(writer.pages,1):
        original=p.extract_text()
        if 'CSO Occurrences, Overflow Volumes and Precipitation Data' not in original or 'Station/Rack' not in original:continue
        text=matrix_text(p)
        # Date labels can occur after the row contents in the PDF text stream.
        dates=re.findall(DATE,text);dates=dates[2:] # discard the reporting-period bounds
        if not dates:raise ValueError('Akron matrix has no date columns')
        for line in text.splitlines():
            m=re.match(r'^\s*(\d{3})/(R\d+|OCIT)\s+(.+)$',line)
            if not m:continue
            oid,rack,tail=m.groups()
            if '|' not in tail:raise ValueError('Akron matrix lacks numeric-cell delimiters')
            location,values=tail.split('|',1)
            values=re.sub(r'(?<=\.)\|','',values).replace('|',' ')
            cells=re.findall(NUMBER,values)
            if len(cells)!=2*len(dates):raise ValueError(f'Akron matrix page {page_no}: date and value column counts differ')
            key=site('Rack '+rack[1:]) if rack.startswith('R') else 'ocit'
            key={'rack02':'basin02','rack12':'basin12','rack14':'basin14','rack15':'basin15',
                 'rack22':'basin22','rack40':'cssf'}.get(key,key)
            for i,date in enumerate(dates):
                duration,vol=cells[2*i:2*i+2]
                zero=float(duration)==0 and float(vol.lstrip('< '))==0
                if zero and not include_zero:continue
                date=day(date);raw=raw_base('annual',url,now,page_no,line)
                raw.update(site=key,station='3PF00000'+oid,duration_h=duration,volume_mg=vol,zero_cell=zero,
                    reporting_unit='outfall-day',time_note='The annual matrix gives dates, duration in hours and volume in million gallons, without clock starts or ends.')
                rows.append(make(f'{oid}:annual:{date}',url,now,raw,outfall_id=oid,outfall_name=location,
                    waterbody_text=waters.get(oid),started_at=date,time_precision='day',
                    volume_gal=H.gallons(vol),volume_text=f'{vol} MG'))
    if not rows:raise ValueError('Akron annual matrix has no readable positive cells')
    # Dry-weather reports have their own cause and unknown volume/duration, not invented from matrix totals.
    text=H.pdf_text(content)
    for page_no,page in enumerate(text.split('\f'),1):
        for m in re.finditer(rf'(?m)^\s*({DATE})\s+CSO Rack\s+(\d+)\s+unknown\s+unknown\s+(.+?)\s+({DATE})\s+({DATE})\s*$',page):
            date,rack,cause,notice,followup=m.groups();key=site('rack'+rack)
            match=next((r for r in rows if r['raw']['site']==key and r['started_at']==day(date)),None)
            evidence={'date':day(date),'cause':cause.strip(),'duration':'unknown','volume':'unknown',
                      'notification_date':day(notice),'followup_date':day(followup),'page':page_no,'source_text':m[0].strip()}
            if match:
                match['raw'].setdefault('dry_weather_reports',[]).append(evidence)
            else:
                oid=next((r['outfall_id'] for r in rows if r['raw']['site']==key),None)
                raw=raw_base('annual_dry',url,now,page_no,m[0].strip());raw.update(site=key,cause=cause.strip(),dry_weather_reports=[evidence])
                rows.append(make(f'{key}:dry:{day(date)}',url,now,raw,outfall_id=oid,outfall_name='CSO Rack '+rack,
                    waterbody_text=waters.get(oid),started_at=day(date),time_precision='day',volume_text='unknown'))
    return rows


def gone(error,response=None):
    """How a document's answer says it is no longer there, else None: HTTP 404 or 410, or an answer that is not a PDF
    in its place (a page served for a removed file). Timeouts, refusals and server errors say nothing of the kind."""
    status=getattr(getattr(error,'response',None),'status_code',None)
    if status in (404,410):return error_text(error)
    content=getattr(response,'content',None) if getattr(response,'status_code',None)==200 else None
    if isinstance(content,bytes) and b'%PDF-' not in content[:1024]:
        host=url_host(getattr(response,'url',None) or '')
        return 'an answer that is not a PDF in its place'+(f' at {host}' if host else '')
    return None


def hours_since(earlier,now):
    try:
        return (datetime.fromisoformat(now.replace('Z','+00:00'))-datetime.fromisoformat(
            str(earlier).replace('Z','+00:00'))).total_seconds()/3600
    except (TypeError,ValueError):
        return None


def refresh_documents(documents,path,now,session=None,*,force=False,parsers=None):
    """Reuse the Ohio versioned retention store, including omitted rows and partial failures.

    A document listed only by sites that left the map (option left_map, from discover) may disappear with them: when
    it is gone its stored records stay as they are and meta['gone'] notes it, not meta['errors']. Any other failure,
    and any failure of a document a site still on the map lists, is an error.

    A gone answer is remembered in the state at path ('gone_documents': url -> the note, the first gone answer and the
    last ask), and the document is not asked again until GONE_ASK_AGAIN_HOURS after the last ask (meta['gone_not_asked']
    says when); force asks it anyway. A document that answers again, or that a site on the map lists again (no left_map
    option), is forgotten and read as any other. A caller whose documents never carry left_map (Toledo) is unchanged:
    nothing is remembered and the state gains no key."""
    from pypdf.errors import PdfReadError
    session=session or requests.Session()
    if hasattr(session,'headers'):session.headers.update(HEADERS)
    parsers=parsers or {'log':lambda b,u,n:parse_log(H.pdf_text(b),u,n),
        'daily_total':lambda b,u,n:parse_daily_totals(H.pdf_text(b),u,n),'annual':lambda b,u,n:parse_annual(b,u,n,include_zero=True)}
    state=read_json(path,{}) or {}
    old=state.get('annual_reports',{})
    remembered=state.get('gone_documents') or {}
    # only documents listed this run by sites that left the map, and only by them, keep their memory
    memory={u:m for u,m in remembered.items() if any(d[0]==u and d[2].get('left_map') for d in documents)}
    meta={'listed':[d[0] for d in documents],'fetched':[],'errors':{},'gone':{},'gone_not_asked':{}}
    for url,kind,options in documents:
        prev=old.get(url);hours=options.get('hours',24 if kind in ('log','daily_total') else 168)
        if prev and (kind in ('log','daily_total') or not prev.get('retained_missing_ids')) and not force and (
            datetime.fromisoformat(now.replace('Z','+00:00'))-datetime.fromisoformat(prev['fetched_at'].replace('Z','+00:00'))).total_seconds()<hours*3600:continue
        mem=memory.get(url)
        if mem and not force:
            waited=hours_since(mem.get('last_asked_at'),now)
            if waited is not None and 0<=waited<GONE_ASK_AGAIN_HOURS:
                again=datetime.fromisoformat(mem['last_asked_at'].replace('Z','+00:00'))+timedelta(hours=GONE_ASK_AGAIN_HOURS)
                meta['gone_not_asked'][url]={'note':mem.get('note'),'gone_since':mem.get('gone_since'),
                    'last_asked_at':mem['last_asked_at'],
                    'ask_again_after':again.isoformat().replace('+00:00','Z')}
                continue
        response=None
        try:
            response=session.get(url,timeout=(20,90));response.raise_for_status()
            rows=parsers[kind](response.content,url,now)
            omissions=H.store_reports(path,{url:rows},now)
            if kind not in ('log','daily_total'):meta['errors'].update(omissions)
            save_raw(options.get('source_id',SOURCE_ID),response.content,hashlib.sha256(url.encode()).hexdigest()[:12]+'.pdf')
            meta['fetched'].append(url)
            memory.pop(url,None)
        except (requests.RequestException,ValueError,OSError,PdfReadError) as e:
            note=gone(e,response) if options.get('left_map') else None
            if note:
                meta['gone'][url]=note
                memory[url]={'note':note,'gone_since':(mem or {}).get('gone_since') or now,'last_asked_at':now}
            else:meta['errors'][url]=error_text(e)
        # One request at a time, even on the refresh runner.
        if options.get('pause',True):time.sleep(2)
    if memory!=remembered:
        state=read_json(path,{}) or {}      # store_reports wrote the documents read meanwhile
        if memory:state['gone_documents']=dict(sorted(memory.items()))
        else:state.pop('gone_documents',None)
        write_json(path,state)
    return H.held(path),meta


def discover(page,base,layer_rows):
    docs={};still={}
    for row in layer_rows:
        for key,kind in [('URL1','log'),('URL2','daily_total')]:
            if row.get(key):
                docs[row[key]]=(row[key],kind,{})
                still[row[key]]=still.get(row[key],False) or not row.get('_left_map_at')
    # A document only sites that left the map list (the reader's _left_map_at) may disappear with them; one a site
    # still on the map lists may not (RacksDailyTotalsSCADASites.pdf serves CSO6 as well as CSO32 to CSO35).
    for url,on_map in still.items():
        if not on_map:docs[url][2]['left_map']=True
    # The requested baseline and later annual reports; do not silently backfill unrelated formats.
    for href in re.findall(r'''href=["']([^"']+)["']''',page,re.I):
        url=urljoin(base,unescape(href));name=unquote(url).lower()
        years=re.findall(r'20\d{2}',name)
        if '.pdf' in name and ('annual' in name) and years and int(years[-1])>=2025:
            docs[url]=(url,'annual',{})
    return list(docs.values())


def combine(current,reports,layer_rows,published=()):
    reports=copy.deepcopy(reports);current=copy.deepcopy(current)
    published_ids={r['event_id'] for r in published}
    attrs={site(Path(r['URL1']).stem):r for r in layer_rows if r.get('URL1')}
    bysite={r['raw'].get('site'):r for r in reports if r.get('outfall_id')}
    for r in reports+current:
        raw=r['raw'];s=raw.get('site')
        if not s:
            a=raw.get('layer',{});s=site(Path(a.get('URL1') or '').stem or a.get('name') or r.get('outfall_name'))
            raw['site']=s
        a=attrs.get(s,{})
        ref=bysite.get(s,{})
        if not r.get('outfall_id'):r['outfall_id']=ref.get('outfall_id')
        if not r.get('waterbody_text'):
            from ingest.oh_akron_cso import water_of
            r['waterbody_text']=ref.get('waterbody_text') or water_of(a.get('note'))
            if r['waterbody_text']:raw['water_basis']='Same site in the city log or status map.'
        if a.get('_lat') is not None:r.update(lat=a['_lat'],lon=a['_lon'],coord_source='source')
    logs=[r for r in reports if r['raw'].get('report_kind')=='log']
    totals=[r for r in reports if r['raw'].get('report_kind') in ('daily_total','annual')]
    out={r['event_id']:r for r in logs}
    for r in current:
        candidates=[l for l in logs if (l['raw']['site']==r['raw']['site'] or (l.get('outfall_id') and l['outfall_id']==r.get('outfall_id'))) and
            l['started_at']<=r['started_at'] and
            ((l.get('ended_at') and r['started_at']<=l['ended_at']) or
             (not l.get('ended_at') and H.day(l)==H.day(r)))]
        if len(candidates)==1:
            l=out.pop(candidates[0]['event_id'],None)
            if l:
                l['raw']['map_record']=r
                l['raw']['log_record_id']=l['event_id']
                l.update(event_id=r['event_id'],source_record_id=r['source_record_id'])
                if not l.get('ended_at'):
                    l['status']=r['status']
                out[l['event_id']]=l
            else:out[r['event_id']]=r
        else:out[r['event_id']]=r
    grouped=defaultdict(list)
    for r in totals:grouped[(r['raw']['site'],H.day(r))].append(r)
    for (s,d),group in grouped.items():
        group.sort(key=lambda r:(r['raw']['report_kind']=='annual',r['fetched_at']))
        best=group[-1]
        matches=[r for r in out.values() if r['raw']['site']==s and H.day(r)<=d and
                 (H.day(r)==d or (r.get('ended_at') and r['ended_at'][:10]>=d))]
        evidence=[{'event_id':r['event_id'],'source_url':r['source_url'],'date':H.day(r),
                   'volume_gal':r['volume_gal'],'volume_text':r['volume_text'],**r['raw']} for r in group]
        if matches:
            owner=sorted(matches,key=lambda r:(r['started_at'],r['event_id']))[0]
            if len(matches)==1 and owner.get('time_precision')=='poll' and best['raw']['report_kind']=='annual':
                updated=copy.deepcopy(best)
                updated['raw']['map_record']=copy.deepcopy(owner)
                updated.update(event_id=owner['event_id'],source_record_id=owner['source_record_id'])
                out[owner['event_id']]=updated
                owner=updated
                matches=[updated]
            owner['raw'].setdefault('daily_reports',[]).extend(evidence)
            label='reviewed annual' if best['raw']['report_kind']=='annual' else 'provisional'
            summary=f'{d} {label} outfall-day total: {best["volume_text"]}.'
            if best['raw'].get('duration_h') is not None:
                summary+=f' Reported daily duration: {best["raw"]["duration_h"]} hours.'
            if len(matches)>1 or not owner.get('ended_at') or H.day(owner)!=d or owner['ended_at'][:10]!=d:
                summary+=' The source gives this volume for the whole day; it does not assign a volume to each logged interval.'
            owner['raw']['daily_report_summary']=' '.join(filter(None,[owner['raw'].get('daily_report_summary'),summary]))
            if len(matches)==1 and owner.get('ended_at') and H.day(owner)==d and owner['ended_at'][:10]==d:
                owner.update(volume_gal=best['volume_gal'],volume_text=best['volume_text'])
                owner['raw']['volume_basis']={'url':best['source_url'],'page':best['raw']['page'],
                    'basis':'The source daily total covers exactly one fully bounded logged interval on this day.'}
            if best['raw'].get('zero_cell'):
                for corrected in matches:
                    if H.day(corrected)==d and (not corrected.get('ended_at') or corrected['ended_at'][:10]==d):
                        corrected.update(volume_gal=0,volume_text=best['volume_text'])
                        corrected['raw']['annual_zero_correction']={'source_url':best['source_url'],'page':best['raw']['page'],
                            'basis':'The reviewed annual matrix reports zero duration and zero volume for this outfall-day; provisional signals are retained as evidence.'}
            for r in matches:
                if r is not owner:r['raw'].setdefault('related_daily_records',[]).append(owner['event_id'])
        else:
            # A zero cell alone creates no event, but an explicit revision of a
            # published row must replace that value before archive restoration.
            if (best['raw'].get('zero_cell') and all(r['raw'].get('zero_cell') for r in group)
                    and not any(r['event_id'] in published_ids for r in group)):continue
            best['raw']['daily_reports']=evidence
            # Keep the previously established daily identity when a corrected annual cell arrives.
            provisional=next((r for r in group if r['raw']['report_kind']=='daily_total'),None)
            if provisional:best.update(event_id=provisional['event_id'],source_record_id=provisional['source_record_id'])
            if best['raw'].get('zero_cell'):
                best['raw']['annual_zero_correction']={'source_url':best['source_url'],'page':best['raw']['page'],
                    'basis':'The reviewed annual matrix reports zero duration and zero volume for this outfall-day, correcting the earlier report.'}
            out[best['event_id']]=best
    for r in reports:
        if r['raw'].get('report_kind')=='annual_dry':out[r['event_id']]=r
    # A later log or reviewed total can absorb a previously published record.
    # Keep that address as linked evidence; the existing duplicate path excludes
    # it from discharge counts, volume totals and colour.
    links={}
    for r in out.values():
        for evidence in r['raw'].get('daily_reports',[]):
            links[evidence['event_id']]=r['event_id']
        if r['raw'].get('log_record_id'):
            links[r['raw']['log_record_id']]=r['event_id']
    for previous in published:
        eid=previous['event_id']
        if eid in out:continue
        retained=copy.deepcopy(previous)
        target=links.get(eid) or links.get(previous.get('duplicate_of')) or previous.get('duplicate_of')
        if target and target != eid:
            retained['duplicate_of']=target
            retained['raw']['duplicate_basis']='The same site and reporting day are included in the linked overflow record.'
        out[eid]=retained
    return sorted(out.values(),key=lambda r:(r['started_at'] or '',r['event_id']))
