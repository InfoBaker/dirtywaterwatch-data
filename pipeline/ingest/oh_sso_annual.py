"""Ohio operator-posted SSO tables, with per-operator formats and cited observations.

A date is never expanded to a clock time. Site-days merge only when the source
supplies an incident identity. Scanned tables use hash-bound reviewed rows; a
changed scan is a review error and leaves previously read history standing.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
import re
import time
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urljoin, unquote, urlsplit, urlunsplit, parse_qsl, urlencode
from zoneinfo import ZoneInfo
import requests
from common import BUILD_DIR, DATA_DIR, HEADERS, event, error_text, now_iso, read_json, save_raw, write_events, write_json
from ingest import oh_cso_history as H
from ingest import oh_akron_history as A

SOURCE_ID = 'oh-operator-sso-reports'
CATALOG = DATA_DIR / 'reference' / 'oh-sso-operators.json'
STATE_PATH = BUILD_DIR / 'oh-operator-sso-reports-state.json'
ZONE = ZoneInfo('America/New_York')
DATE = r'\d{1,2}[/-]\d{1,2}[/-]\d{2,4}'
NO_WATER = {'none','n/a','na','no water','ground','basement','no receiving water'}


def stamp(date, clock=None):
    value = str(date).strip()
    if re.fullmatch(r'\d{1,2}-\d{1,2}-\d{2,4}',value):value=value.replace('-','/')
    parsed = None
    for fmt in ('%m/%d/%Y','%m/%d/%y','%Y-%m-%d'):
        try: parsed = datetime.strptime(value,fmt); break
        except ValueError: pass
    if parsed is None or parsed.year < 1980:
        raise ValueError('SSO row has an invalid or placeholder event date')
    if not clock: return parsed.date().isoformat()
    for fmt in ('%H:%M','%H:%M:%S','%I:%M %p','%I:%M:%S %p'):
        try:
            t=datetime.strptime(clock.strip(),fmt)
            return parsed.replace(hour=t.hour,minute=t.minute,second=t.second,tzinfo=ZONE).isoformat()
        except ValueError: pass
    raise ValueError('SSO row has an unreadable clock time')


def normalize(observations, operator, url, now):
    groups={}
    for source in observations:
        o=copy.deepcopy(source)
        if o.get('record_kind') in ('basement','inspection'): continue
        if o.get('record_kind')=='no_overflow':
            o.update(event_type='unknown',reached_water=False)
        site=o.get('site')
        if not site: raise ValueError('SSO row has no source site or incident identifier')
        correction=operator.get('non_discharge_sites',{}).get(str(site))
        if correction and correction.get('site_name')==o.get('site_name'):
            o['event_type']='unknown'
            o['reached_water']=False
            o['non_discharge_basis']=copy.deepcopy(correction)
        match=operator.get('sites',{}).get(str(site))
        if not o.get('water') and match and match.get('site_name')==o.get('site_name'):
            o['water']=match['water'];o['water_basis']=copy.deepcopy(match)
        start=stamp(o['date'],o.get('time'))
        # Explicit work order / incident ids may repeat in several daily notices.
        key=str(o.get('event_key') or f'{site}:{start}')
        identity=f'{operator["id"]}:{key}'
        if identity not in groups:
            water=o.get('water')
            raw={'operator':operator['id'],'state':'OH','time_zone':'America/New_York',
                 'report_label':'Operator-posted overflow report','report_kind':'operator_sso_table','reporting_unit':'event' if o.get('event_key') else 'site-day',
                 'document_url':url,'page':o.get('page'),'cause':o.get('cause'),
                 'source_text':o.get('source_text'),'observations':[],
                 'time_note':'Dates and clock times are as published. Dates alone do not establish separate overflow episodes.',
                 '_last_seen_in_source':now}
            if water and water.strip().lower().rstrip('.') in NO_WATER: raw['reached_water']=False
            if o.get('reached_water') is False:raw['reached_water']=False
            if o.get('record_kind')=='no_overflow':
                raw['no_overflow']=True
                raw['time_note']+=' The source explicitly records no overflow for this site and date.'
            if o.get('non_discharge_basis'):
                raw['non_discharge_basis']=o['non_discharge_basis']
                raw['time_note']+=' '+o['non_discharge_basis']['reason']
            if o.get('water_basis'):raw['water_basis']=o['water_basis']
            if o.get('time_basis'):raw['time_note']+=' '+o['time_basis']
            if o.get('time'):raw['time_note']+=' We interpret local clock times in America/New_York; an ambiguous fall-hour clock uses its first occurrence.'
            groups[identity]=event(source_id=SOURCE_ID,source_record_id=identity,
                event_type=o.get('event_type','sso'),status='unknown',
                discharger_name=operator['name'],npdes_permit=o.get('permit',operator.get('permit')),
                outfall_id=str(site),outfall_name=o.get('site_name'),waterbody_text=water,
                started_at=start,time_precision=('second' if re.search(r':\d{2}:\d{2}',o.get('time','')) else 'minute') if o.get('time') else 'day',
                reported_at=stamp(o['reported_date'],o.get('reported_time')) if o.get('reported_date') else None,
                published_at=o.get('published_at'),fetched_at=now,authority=operator['name'],
                material='combined sewage and stormwater' if o.get('event_type')=='cso' else 'sanitary sewage',
                source_url=url,raw=raw)
        r=groups[identity]
        o['source_url']=url
        if o not in r['raw']['observations']:r['raw']['observations'].append(o)
        r['started_at']=min(r['started_at'],start)
        if o.get('end_date'):
            end=stamp(o['end_date'],o.get('end_time'))
            end_before_start = (end < start if o.get('end_time') and o.get('time')
                                else end[:10] < start[:10])
            if end_before_start:
                r['raw'].setdefault('review_issues',[]).append({
                    'page':o.get('page'),
                    'reason':'Published end precedes published start; original values retained in observations'})
                r['raw']['time_note']+=' The published end precedes the start; we leave the end unassigned.'
                continue
            r['ended_at']=max(r.get('ended_at') or end,end);r['status']='ended'
            r['raw']['ended_at_precision']=('second' if re.search(r':\d{2}:\d{2}',o['end_time']) else 'minute') if o.get('end_time') else 'day'
    for r in groups.values():
        obs=r['raw']['observations']
        # Repeated notifications of the same date/value are evidence, not extra volume.
        volumes={(o['date'],o.get('volume'),o.get('unit','MG')) for o in obs if o.get('volume') is not None}
        totals=[o['source_total'] for o in obs if o.get('source_total')]
        if totals:
            if len({(t['value'],t['unit']) for t in totals})!=1:
                raise ValueError('SSO observations give conflicting event totals')
            r['raw']['source_total']=copy.deepcopy(totals[0])
            volumes={('',totals[0]['value'],totals[0]['unit'])}
        if len(volumes)==1:
            _,value,unit=next(iter(volumes));value=str(value)
            r['volume_text']=(value+' '+unit+' (source total)') if totals else next((o['volume_text'] for o in obs if o.get('volume_text')),value+' '+unit)
            if re.fullmatch(r'(?:\d[\d,]*(?:\.\d+)?|\.\d+)',value) and unit in ('MG','gallons'):
                r['volume_gal']=float(Decimal(value.replace(',',''))*(1000000 if unit=='MG' else 1))
            r['estimate_flag']=obs[0].get('estimate_flag','unknown')
        elif volumes:
            r['volume_text']='; '.join(str(v)+' '+u for _,v,u in sorted(volumes))+' (separate source observations)'
        if len(obs)==1 and obs[0].get('duration_hours'):r['raw']['duration_h']=obs[0]['duration_hours']
        causes=list(dict.fromkeys(o['cause'] for o in obs if o.get('cause')))
        r['raw']['cause']='; '.join(causes) or None
    return sorted(groups.values(),key=lambda r:r['event_id'])


def parse_epa4238(text, operator, url, now):
    """EPA Table 2 only. Table 1 and basement totals are never event rows."""
    observations=[];active=False;found=False;locations={}
    for page_no,page in enumerate(text.split('\f'),1):
        for line in page.splitlines():
            if re.search(r'Table\s*2\s*:\s*SSO Event Information',line,re.I):active=True;found=True;continue
            if re.search(r'Table\s*[13]\s*:|Water [Ii]n Basement',line):active=False
            if not active or not re.match(rf'\s*{DATE}\s',line):continue
            m=re.match(rf'\s*({DATE})\s+(\S+)\s+(.+?)\s+((?:<\s*)?(?:\d[\d,]*(?:\.\d+)?|\.\d+)(?:\s*\[MG\])?|Unknown|N/?A)\s*$',line,re.I)
            if not m:raise ValueError('EPA 4238 Table 2 has an unreadable dated row')
            date,site,water,volume=m.groups()
            observations.append({'date':date,'site':site,'water':water.strip(),'volume':volume.replace('[MG]','').strip(),
                                 'unit':'MG','page':page_no,'source_text':line.strip(),'estimate_flag':'estimated'})
    if not found:raise ValueError('EPA 4238 event table is absent or image-only; review required')
    if not observations and not re.search(r'(?im)^\s*(?:No SSOs|No overflows|Zero overflows)(?: reported| occurred)?[. ]*$',text):
        raise ValueError('EPA 4238 event table has no readable events or explicit zero report')
    # Dayton Table 2 uses sewersheds; the exact Table 1 identifier supplies water.
    if operator['id']=='dayton':
        active=False
        for page_no,page in enumerate(text.split('\f'),1):
            for line in page.splitlines():
                if 'Table 1:' in line:active=True
                if 'Table 2:' in line:active=False
                if not active:continue
                m=re.match(r'\s*(301-\d+)\s+(.+?)\s{2,}((?:Great Miami River|Wolf Creek|Twin Creek)[^\n]+?)\s*$',line)
                if m:locations[m[1]]={'water':m[3].strip(),'page':page_no,'source_url':url}
        for o in observations:
            if o['site'] in locations:
                o['water']=locations[o['site']]['water'];o['water_basis']=locations[o['site']]
            elif 'Sewershed' in o['water'] or 'SUBBASIN' in o['water']:
                o['receiving_water_cell']=o.pop('water')
                o['water']=None
                o['water_basis']={'note':'Table 2 names a sewershed; no exact Table 1 identifier match supplies a receiving water.'}
    return normalize(observations,operator,url,now)



def parse_cincinnati(text,operator,url,now):
    observations=[];active=False;month=None;seen=False;issues=[]
    for page_no,page in enumerate(text.split('\f'),1):
        flat=' '.join(page.split())
        if 'Sanitary Sewer Overflow Monitoring' in flat and 'Monthly Report' in flat:
            if month and not seen:issues.append({'page':month,'reason':'Monthly report has no readable notification table'})
            month=page_no;seen=False;active=False
        if 'MSD Unauthorized Discharge Notifications' in flat:active=True;seen=True
        elif 'SEWER BACKUP INVESTIGATIONS' in page:active=False
        if not active:continue
        for line in page.splitlines():
            m=re.match(rf'^\s*(.+?)\s+({DATE})\s+({DATE})\s+(.+?)\s*$',line)
            if not m:continue
            location,date,reported,disposition=m.groups()
            if location.upper().endswith('-TEST'):
                issues.append({'page':page_no,'source_text':line.strip(),
                               'reason':'Location is labelled TEST; excluded pending confirmation of an actual overflow.'})
                continue
            if date.endswith('1970'):
                issues.append({'page':page_no,'reason':'Placeholder discharge date excluded from dated records'});continue
            named=re.fullmatch(r'(CSO|SSO|PSO|NEO|MH)[-#](\w+)',location)
            site=named[2] if named and named[1]=='CSO' else location if named or location.isdigit() else 'location-'+hashlib.sha256(location.encode()).hexdigest()[:16]
            observations.append({'site':site,'site_name':location,'date':date,'reported_date':reported,
                'event_key':site+':'+stamp(date), 'permit':operator.get('permit') if named and named[1]=='CSO' else None,'event_type':'cso' if named and named[1]=='CSO' else 'sso',
                'disposition':disposition,'page':page_no,'source_text':line.strip()})
    if month and not seen:issues.append({'page':month,'reason':'Monthly report has no readable notification table'})
    if not observations:raise ValueError('Cincinnati notification tables are absent or image-only; review required')
    rows=normalize(observations,operator,url,now)
    for r in rows:r['raw']['review_issues']=issues
    return rows


def heights_observations(pages, *, strict=True):
    """PDF cell coordinates preserve blank rows and cells in the cumulative matrix.

    The legend defines B as overflow (a moved block); N, NB, MONITOR and C
    are not affirmative discharge observations. The header is a rainfall date,
    not a clock start. Each horizontal continuation reuses its own vertical
    site labels, never an ordinal of the nonblank cells.
    """
    templates={};dates=[];slot=0;observations=[];issues=[]
    for page_no,cells in enumerate(pages,1):
        cells=join_date_fragments(cells)
        headers=sorted((x,y,t) for x,y,t in cells if re.fullmatch(DATE,t))
        if headers:
            top=max(y for _,y,_ in headers)
            headers=[h for h in headers if abs(h[1]-top)<1]
            dates=headers;slot=0
        elif dates:slot+=1
        else:continue
        labels=[(x,y,t) for x,y,t in cells if re.fullmatch(r'CH-\d+|A-\d+',t)]
        if labels:
            template={}
            for x,y,ident in labels:
                names=[(xx,t) for xx,yy,t in cells if abs(y-yy)<1 and xx>x+5 and len(t)>5 and not re.fullmatch(DATE,t) and t not in ('MONITOR','NO OVERFLOW')]
                if not names:continue
                name=min(names)[1];template[round(y,1)]=(ident,name)
            templates[slot]=template
        template=templates.get(slot,{})
        if not template:continue
        for x,y,value in cells:
            if not re.fullmatch(r'(?:[AB](?:-\d+(?:\.\d+)?gpm)?|N|Y)',value,re.I):continue
            if x < dates[0][0]-15:continue # site-label column, not a dated cell
            matches=[(yy,label) for yy,label in template.items() if abs(yy-y)<1]
            if not matches:
                issues.append({'page':page_no,'cell':value,'reason':'No labelled site on this matrix row'});continue
            if value.upper()=='Y':
                issues.append({'page':page_no,'cell':value,'reason':'Y is not defined by the published legend'});continue
            column=min(dates,key=lambda d:abs(d[0]-x));ident,name=matches[0][1]
            spacing=min((b[0]-a[0] for a,b in zip(dates,dates[1:])),default=20)
            if abs(column[0]-x)>spacing*.65:
                if strict:raise ValueError('Overflow matrix has an unreadable or misaligned date column')
                issues.append({'page':page_no,'cell':value,'reason':'Unreadable or misaligned date column; no date assigned.'})
                continue
            observations.append({'site':ident,'site_name':name,'date':column[2],
                'page':page_no,'indication':value,'record_kind':'no_overflow' if value.upper()=='N' else 'overflow',
                'cell':{'x':x,'y':y},'source_text':f'{ident} | {column[2]} | {value}',
                'date_basis':'Rainfall date associated with an overflow indication in the cumulative monitoring matrix; exact discharge start and end are not given.'})
    # Many cells can share one unreadable header or unlabelled row. Keep a
    # counted issue per page/reason rather than copying it into every record.
    counts=Counter((i['page'],i['reason']) for i in issues)
    issues=[{'page':p,'reason':reason,'cells':count} for (p,reason),count in counts.items()]
    return observations,issues


def join_date_fragments(cells):
    """Join adjacent pieces only when they form exactly one complete date."""
    result=[];used=set()
    ordered=sorted(enumerate(cells),key=lambda c:(-round(c[1][1],1),c[1][0]))
    for pos,(i,(x,y,text)) in enumerate(ordered):
        if i in used:continue
        if re.fullmatch(r'\d{1,2}/?',text):
            joined=text;parts=[];last=x
            for j,(xx,yy,tail) in ordered[pos+1:pos+4]:
                if abs(yy-y)>.1 or not 0<xx-last<5:break
                joined+=tail;parts.append(j);last=xx
                if re.fullmatch(DATE,joined):
                    text=joined;used.update(parts);break
        result.append((x,y,text))
    return result


def heights_cells(content, *, with_legacy=False):
    """Decode each positioned PDF operand using its font's character map.

    The text visitor coalesces columns. Operand positions preserve them, while
    the PDF font encoding (including ToUnicode) preserves encoded date digits.
    """
    import io
    from pypdf import PdfReader
    from pypdf._cmap import get_encoding
    pages=[];legacy_pages=[]
    for page in PdfReader(io.BytesIO(content)).pages:
        cells=[];legacy_cells=[];font=None
        fonts={name:get_encoding(obj.get_object()) for name,obj in page['/Resources'].get('/Font',{}).items()}
        def visit(op,args,cm,tm):
            nonlocal font
            if op==b'Tf':font=args[0]
            if op not in (b'Tj',b'TJ'):return
            encoding,mapping=fonts[font];text='';legacy_text=''
            for part in (args[0] if op==b'TJ' else args):
                if not isinstance(part,(bytes,str)):continue
                legacy_text+=part.decode('latin1') if isinstance(part,bytes) else part
                data=part if isinstance(part,bytes) else part.original_bytes
                decoded=(data.decode(encoding) if isinstance(encoding,str)
                         else ''.join(encoding.get(v,chr(v)) for v in data))
                text+=''.join(mapping.get(c,c) for c in decoded)
            if text.strip():cells.append((float(tm[4]),float(tm[5]),text.strip()))
            if legacy_text.strip():legacy_cells.append((float(tm[4]),float(tm[5]),legacy_text.strip()))
        page.extract_text(visitor_operand_before=visit);pages.append(cells);legacy_pages.append(legacy_cells)
    return (pages,legacy_pages) if with_legacy else pages


def parse_heights(content,operator,url,now):
    pages,legacy_pages=heights_cells(content,with_legacy=True)
    observations,issues=heights_observations(pages,strict=False)
    if not observations:raise ValueError('Cleveland Heights has no readable labelled overflow matrix')
    rows=normalize(observations,operator,url,now)
    for r in rows:
        r['raw']['time_note']=r['raw']['observations'][0]['date_basis']
        if r['raw'].get('no_overflow'):r['raw']['time_note']+=' The source explicitly records no overflow for this site and date.'
        if r['raw'].get('non_discharge_basis'):
            r['raw']['time_note']+=' '+r['raw']['non_discharge_basis']['reason']
        r['raw']['matrix_review_issues']=issues
        r['raw']['legend_basis']={'source_url':url,'pages':[i for i,cells in enumerate(pages,1) if any('NEEDS BLOCK' in t.upper() or 'INDICATED BY' in t.upper() for _,_,t in cells)],'N':'No overflow observed','B':'Overflow indicated by a moved block','A':'Observed activated overflow in the earlier legend'}
    return reconcile_heights_cells(rows,legacy_pages,operator,url,now)


def reconcile_heights_cells(rows, legacy_pages, operator, url, now):
    """Withdraw a former date assignment only with proof from the same PDF cell.

    Rereading the identical operand with its correct font gives a repair mapping.
    Absence, unreadable columns and unrelated rows never supply such a mapping.
    Existing valid site-days (including explicit N cells) remain authoritative.
    """
    dates=[];columns={};cells={}
    for page_no,page in enumerate(legacy_pages,1):
        headers=sorted((x,y,t) for x,y,t in page if re.fullmatch(DATE,t))
        if headers:
            top=max(y for _,y,_ in headers)
            dates=[h for h in headers if abs(h[1]-top)<1]
        columns[page_no]=dates
        cells[page_no]={(x,y):value for x,y,value in page}
    repairs={};present={r['event_id'] for r in rows}
    for r in rows:
        for o in r['raw']['observations']:
            point=o.get('cell');page=o.get('page');headers=columns.get(page,[])
            if not point or not headers:continue
            x,y=point['x'],point['y']
            if cells.get(page,{}).get((x,y)) not in ('A','B'):continue
            old_date=min(headers,key=lambda h:abs(h[0]-x))[2]
            if stamp(old_date)==stamp(o['date']):continue
            key=f'{operator["id"]}:{o["site"]}:{stamp(old_date)}'
            ident=f'{SOURCE_ID}:{key}'
            if ident in present:continue
            if ident not in repairs:
                old=copy.deepcopy(r)
                old.update(event_id=ident,source_record_id=key,started_at=None,ended_at=None,
                           event_type='unknown',status='unknown',time_precision=None,
                           volume_gal=None,volume_text=None)
                old['raw'].update(extraction_withdrawn=True,corrected_record_ids=[],
                    time_note='We withdrew an incorrect date association after decoding the same source cell. The corrected observations are linked.',
                    observations=[],source_text=None)
                repairs[ident]=old
            repairs[ident]['raw']['corrected_record_ids']=sorted(set(
                repairs[ident]['raw']['corrected_record_ids']+[r['event_id']]))
            repairs[ident]['raw']['observations'].append(copy.deepcopy(o))
    return rows+list(repairs.values())


def parse_heights_annual(text,operator,url,now):
    observations=[];expected={}
    for page_no,page in enumerate(text.split('\f'),1):
        page=page.replace('\u00a0',' ').replace('\u2010','-')
        if 'SSO Activation Summary' not in page:continue
        dates=next((re.findall(DATE,line) for line in page.splitlines()
                    if len(re.findall(DATE,line))>=2),[])
        if not dates:
            if re.search(r'^\s*CH-\d+',page,re.M):
                raise ValueError('Annual activation matrix has no readable date columns')
            continue # appendix cover
        for line in page.splitlines():
            m=re.match(r'^\s*(CH-\d+)\s+(.+?)\s+\d+\s+(\d+)\s+\d+%\s+(.+)$',line)
            if not m:continue
            site,water,total,cells=m.groups();expected[site]=int(total)
            pairs=re.findall(r'(Block|Flow Meter|Meter(?:\s+\([A-Z]+\))?|Not Checked|-)\s+(Yes1?|No|-)(?=\s|$)',cells)
            if len(pairs)!=len(dates):raise ValueError('Annual activation matrix has an unreadable site row')
            for date,(method,activation) in zip(dates,pairs):
                if activation=='-':continue
                o={'site':site,'date':date,'water':water.strip(),'page':page_no,
                   'measurement':method,'indication':activation,'record_kind':'no_overflow' if activation=='No' else 'overflow',
                   'source_text':f'{site} | {water.strip()} | {date} | {method} | {activation}',
                   'time_basis':'The annual activation matrix associates the indication with a rain-event date. Exact discharge start and end are not given.'}
                if activation=='Yes1':
                    o['event_type']='unknown'
                    o['time_basis']+=' The source footnote says these activations may be storm flow entering the sanitary sewer or debris, pending field checks.'
                observations.append(o)
    if not observations:raise ValueError('Annual activation matrix has no readable observation cells')
    counts=Counter(o['site'] for o in observations if o.get('record_kind')!='no_overflow')
    issues=[{'site':s,'source_summary':n,'dated_affirmative_cells':counts[s],
             'reason':'The source summary differs from its dated affirmative cells; we retain the dated cells.'}
            for s,n in expected.items() if n!=counts[s]]
    rows=normalize(observations,operator,url,now)
    for r in rows:r['raw']['review_issues']=issues
    return rows

def parse_document(content, document, now):
    document=copy.deepcopy(document)
    operator=document['operator'];url=document['url']
    if document.get('observations_file'):
        document['observations']=read_json(DATA_DIR / 'reference' / document['observations_file'],None)
        if not isinstance(document['observations'],list) or not document['observations']:
            raise ValueError('Checked SSO transcription is missing or empty')
    digest=hashlib.sha256(content).hexdigest()
    if document.get('sha256')==digest and 'observations' in document:
        rows=normalize(document['observations'],operator,url,now)
        for r in rows:r['raw'].update(document_sha256=digest,extraction=document.get('method','Reviewed source table'), review_issues=r['raw'].get('review_issues',[])+document.get('review_issues',[]), report_period=document.get('report_period',''))
        return rows
    if document.get('format')=='reviewed':
        raise ValueError('SSO scanned document changed; reviewed table must be updated')
    if not content.startswith(b'%PDF'):raise ValueError('SSO report response is not a PDF')
    if document.get('format')=='heights-annual':rows=parse_heights_annual(H.pdf_text(content),operator,url,now)
    elif document.get('format')=='heights':
        try:rows=parse_heights(content,operator,url,now)
        except ValueError:rows=parse_heights_annual(H.pdf_text(content),operator,url,now)
    elif document.get('format')=='cincinnati':rows=parse_cincinnati(H.pdf_text(content),operator,url,now)
    else:rows=parse_epa4238(H.pdf_text(content),operator,url,now)
    for r in rows:r['raw'].update(document_sha256=digest,report_period=document.get('report_period',''))
    return rows


def document_url(url):
    """Transport cache tokens never identify a report or reset its retry clock."""
    parts=urlsplit(url)
    transient={'t','v','ts','_','timestamp','cache','cachebust','cachebuster','cb','nocache'}
    query=[(k,v) for k,v in parse_qsl(parts.query,keep_blank_values=True) if k.lower() not in transient]
    return urlunsplit((parts.scheme,parts.netloc,parts.path,urlencode(query),''))


def refresh_documents(documents,path,now,session=None,*,force=False,pause=True):
    session=session or requests.Session()
    if hasattr(session,'headers'):session.headers.update(HEADERS)
    documents=[dict(d,url=document_url(d['url'])) for d in documents]
    lookup={d['url']:d for d in documents}
    documents=list(lookup.values())
    state=read_json(path,{}) or {}
    # Merge old transport aliases before checking either success or failure age.
    for section,clock in (('annual_reports','fetched_at'),('operator_report_failures','checked_at')):
        merged={}
        for url,item in sorted(state.get(section,{}).items(),key=lambda pair:pair[1].get(clock,'')):
            key=document_url(url);item=copy.deepcopy(item)
            if section=='annual_reports' and key in merged:
                item['records']=combine(H.retained_rows(merged[key])+H.retained_rows(item),include_negatives=True)
            merged[key]=item
        state[section]=merged
    write_json(path,state)
    failures=state['operator_report_failures']
    deferred={};docs=[]
    for d in documents:
        previous=failures.get(d['url'])
        if previous and not force:
            elapsed=(datetime.fromisoformat(now.replace('Z','+00:00'))-
                     datetime.fromisoformat(previous['checked_at'].replace('Z','+00:00'))).total_seconds()
            if elapsed<168*3600:
                deferred[d['url']]=previous['error'];continue
        docs.append((d['url'],'sso',{'source_id':SOURCE_ID,'pause':pause}))
    def parse_retained(content,url,when):
        saved={r['event_id']:r for r in H.retained_rows(
            (read_json(path,{}) or {}).get('annual_reports',{}).get(url))}
        return [combine([saved[r['event_id']],r],include_negatives=True)[0] if r['event_id'] in saved else r
                for r in parse_document(content,lookup[url],when)]
    rows,meta=A.refresh_documents(docs,path,now,session,force=force,
        parsers={'sso':parse_retained})
    for url in meta['fetched']:failures.pop(url,None)
    for url,error in meta['errors'].items():failures[url]={'checked_at':now,'error':error}
    state=read_json(path,{}) or {}
    state['operator_report_failures']=failures;write_json(path,state)
    meta['listed']=list(lookup);meta['errors'].update(deferred)
    meta['deferred_failed_reports']=list(deferred)
    return rows,meta


class _Links(HTMLParser):
    def __init__(self):
        super().__init__();self.links=[];self.href=None;self.label=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('a','option'):
            self.href=dict(attrs).get('href' if tag=='a' else 'value');self.label=[]
    def handle_data(self,data):
        if self.href:self.label.append(data)
    def handle_endtag(self,tag):
        if tag in ('a','option') and self.href:
            self.links.append((self.href,' '.join(self.label)));self.href=None


def collect_documents(catalog,path,now,session=None,*,pause=True):
    """Refresh operator indexes; remember discovered reports when a link disappears.

    Known inaccessible covers remain in the inventory with their reason. They
    cannot be mistaken for an empty event table or a completed annual count.
    """
    session=session or requests.Session()
    if hasattr(session,'headers'):session.headers.update(HEADERS)
    held=read_json(path,{}) or {};documents={};meta={'indexes':[], 'errors':{}, 'coverage_gaps':[]}
    for operator in catalog.get('operators',[]):
        op={k:v for k,v in operator.items() if k not in ('documents','indexes')}
        known={document_url(d['url']):dict(d,url=document_url(d['url'])) for d in operator.get('documents',[])}
        for idx in operator.get('indexes',[]):
            url=idx['url'];previous=held.get(url,{});links=previous.get('documents',[])
            try:
                response=session.get(url,timeout=(20,90));response.raise_for_status()
                text=response.content.decode('utf-8',errors='replace')
                if re.search(r'Just a moment|Checking your browser|Enable JavaScript and cookies',text,re.I):
                    raise ValueError('Operator report index answered with a browser check')
                parser=_Links();parser.feed(text);discovered=[]
                for href,label in parser.links:
                    target=document_url(urljoin(url,href))
                    if target.startswith(('https://','http://')) and target!=url and re.search(idx['match'],unquote(target)+' '+label,re.I):
                        years=re.findall(r'20\d{2}',label) or re.findall(r'20\d{2}',unquote(target))
                        period=years[-1] if years else ''
                        months=['january','february','march','april','may','june','july','august','september','october','november','december']
                        month=next((i for i,m in enumerate(months,1) if m in label.lower()),None)
                        if period and month:period+=f'-{month:02}'
                        discovered.append({'url':target,'title':label,'format':op.get('default_format','epa4238'),'report_period':period})
                if not discovered:raise ValueError('Operator index has no matching report links; retaining the previous list')
                links=list({d['url']:d for d in links+discovered}.values())
                held[url]={'fetched_at':now,'documents':links}
                save_raw(SOURCE_ID,response.content,hashlib.sha256(url.encode()).hexdigest()[:12]+'.html')
                meta['indexes'].append(url)
            except (requests.RequestException,ValueError,OSError) as exc:meta['errors'][url]=error_text(exc)
            for d in links:known.setdefault(document_url(d['url']),dict(d,url=document_url(d['url'])))
            if pause:time.sleep(2)
        for url,d in known.items():
            if not d.get('read',True):
                meta['coverage_gaps'].append({'operator':op['id'],'url':url,'reason':d.get('note','Event table not available')});continue
            documents[url]=dict(d,operator=op)
        if operator.get('coverage_note'):meta['coverage_gaps'].append({'operator':op['id'],'reason':operator['coverage_note']})
    write_json(path,held)
    return list(documents.values()),meta


def retain_unstated_values(previous, current):
    """A missing field is not a correction of the same measurement."""
    r=copy.deepcopy(current);raw=r['raw'];obs=raw.get('observations',[])
    fields={'waterbody_text':('water',),'ended_at':('end_date',),
            'volume_gal':('volume','source_total'),'volume_text':('volume','source_total'),
            'outfall_name':('site_name',),'npdes_permit':('permit',)}
    for field,keys in fields.items():
        if (raw.get('no_overflow') or raw.get('extraction_withdrawn')) and field in ('ended_at','volume_gal','volume_text'):continue
        if r.get(field) is not None or any(any(k in o for k in keys) for o in obs):continue
        if previous.get(field) is None:continue
        r[field]=previous[field]
        raw.setdefault('retained_value_sources',{})[field]=copy.deepcopy(
            previous['raw'].get('retained_value_sources',{}).get(field) or {
                'source_url':previous['source_url'],'page':previous['raw'].get('page'),
                'report_period':previous['raw'].get('report_period')})
        if field=='ended_at':
            r['status']='ended'
            if 'ended_at_precision' in previous['raw']:raw['ended_at_precision']=previous['raw']['ended_at_precision']
    return r


def combine(rows, *, include_negatives=False):
    result={}
    for row in sorted(rows,key=lambda r:(r.get('raw',{}).get('report_period') or '',r.get('fetched_at') or '',r['event_id'])):
        r=copy.deepcopy(row);key=r['event_id']
        if key in result:
            prev=result[key]
            r=retain_unstated_values(prev,r)
            citations=prev['raw'].get('other_documents',[])+r['raw'].get('other_documents',[])+[
                {'source_url':prev['source_url'],'observations':prev['raw']['observations']}]
            r['raw']['other_documents']=list({json.dumps(c,sort_keys=True):c for c in citations}.values())
        result[key]=r
    return sorted((r for r in result.values() if include_negatives or not r['raw'].get('no_overflow')
                   or any(o.get('record_kind')!='no_overflow' for d in r['raw'].get('other_documents',[]) for o in d['observations'])),
                  key=lambda r:r['event_id'])


def main(argv=None):
    ap=argparse.ArgumentParser();ap.add_argument('--force',action='store_true')
    ap.add_argument('--state',type=Path,default=STATE_PATH);ap.add_argument('--out',type=Path)
    args=ap.parse_args(argv);catalog=read_json(CATALOG,{})
    now=now_iso()
    documents,index_meta=collect_documents(catalog,args.state.with_name(args.state.stem+'-indexes.json'),now)
    rows,meta=refresh_documents(documents,args.state,now,force=args.force)
    meta['errors'].update(index_meta.pop('errors'));meta.update(index_meta)
    rows=combine(rows);errors=meta['errors']
    issues=[{'url':r['source_url'],'issues':r['raw'].get('review_issues') or r['raw'].get('matrix_review_issues')} for r in rows if r['raw'].get('review_issues') or r['raw'].get('matrix_review_issues')]
    meta['review_issues']=list({v['url']:v for v in issues}.values())
    incomplete=bool(errors or meta['review_issues'] or meta['coverage_gaps'])
    path=write_events(SOURCE_ID,rows,ok=not incomplete,partial=bool(incomplete and rows),
        error=error_text(ValueError('Some operator reports could not be read')) if incomplete else None,meta=meta,path=args.out)
    print(f'{SOURCE_ID}: {len(rows)} records, {len(errors)} errors -> {path}')
    return int(incomplete)

if __name__ == '__main__':raise SystemExit(main())
