"""Ohio operator-posted SSO tables, with per-operator formats and cited observations.

A date is never expanded to a clock time. Site-days merge only when the source
supplies an incident identity. Scanned tables use hash-bound reviewed rows; a
changed scan is a review error and leaves previously read history standing.

Standing gaps (2026-11-29; refresh 46313967645 exited 1 on every run with 80 read errors). Every document or index
page that cannot be read is a gap counted in meta.gap_ledger (ingest/standing_gaps.py) and listed in meta.barriers
with its address, reason and first sighting. A cause confirmed at the source (an address that answers 404 or 410, a
browser check page where an index or a report should be, a web page or another file where a PDF is listed) stands
from the run after it is first listed; a cause of the reader's own (a table it does not find, a layout it does not
read, a changed scan awaiting review, a time limit) once the same item has failed for the same reason in three
consecutive runs. A document whose catalog entry notes a blank table stands at once when its table is not found. The
run exits 0 when every gap stands and 1 when a gap is new or its cause changed; an index not checked, a document
still to read within the run budget, rows lost from the state, or a stop signal still exit 1. Superseded cumulative
editions and the catalog's coverage notes are listed in meta.coverage_gaps and never fail the run. Health is true
only when every gap stands and is confirmed at the source.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urljoin, unquote, urlsplit, urlunsplit, parse_qsl, urlencode, quote
from zoneinfo import ZoneInfo
import requests
from common import (BUILD_DIR, DATA_DIR, EVENTS_DIR, HEADERS, event, error_detail, error_text, now_iso, read_json,
                    save_raw, url_key, write_events, write_json)
from ingest import oh_cso_history as H
from ingest import standing_gaps as G
from ingest.run_limits import DocumentTimeout, Stopped, hard_deadline, is_fetch_error, stop_on_term

SOURCE_ID = 'oh-operator-sso-reports'
CATALOG = DATA_DIR / 'reference' / 'oh-sso-operators.json'
STATE_PATH = BUILD_DIR / 'oh-operator-sso-reports-state.json'
ZONE = ZoneInfo('America/New_York')
DATE = r'\d{1,2}[/-]\d{1,2}[/-]\d{2,4}'
NO_WATER = {'none','n/a','na','no water','ground','basement','no receiving water'}
# a browser check page (bot detection) in place of an index or a report: recorded as a barrier, never passed. Orrville's
# and Wooster's archive hosts answer "One moment, please... Please wait while your request is being verified" with a
# script that reloads the page (read 2026-11-29)
BROWSER_CHECK = re.compile(r'Just a moment|Checking your browser|Enable JavaScript and cookies|One moment, please|'
                           r'request is being verified', re.I)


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


def parse_heights(content,operator,url,now,cells=None):
    pages,legacy_pages=cells if cells is not None else heights_cells(content,with_legacy=True)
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

def parse_document(content, document, now, extract=None):
    """extract (an Extractor) reads the PDF in a child process with a time limit; None reads it here."""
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
    if not content.startswith(b'%PDF'):
        head=content[:131072].decode('utf-8',errors='replace')
        if BROWSER_CHECK.search(head):
            raise ValueError('SSO report address answers a browser check (bot detection), not the report')
        if re.search(r'<html\b|<!doctype\s+html',head,re.I):
            raise ValueError('SSO report address serves a web page, not a PDF')
    if document.get('format')=='reviewed':
        raise ValueError('SSO scanned document changed; reviewed table must be updated')
    if not content.startswith(b'%PDF'):raise ValueError('SSO report response is not a PDF')
    text=extract.text if extract else (lambda:H.pdf_text(content))
    if document.get('format')=='heights-annual':rows=parse_heights_annual(text(),operator,url,now)
    elif document.get('format')=='heights':
        try:rows=parse_heights(content,operator,url,now,extract.cells() if extract else None)
        except ValueError:rows=parse_heights_annual(text(),operator,url,now)
    elif document.get('format')=='cincinnati':rows=parse_cincinnati(text(),operator,url,now)
    else:rows=parse_epa4238(text(),operator,url,now)
    for r in rows:r['raw'].update(document_sha256=digest,report_period=document.get('report_period',''))
    return rows


def document_url(url):
    """Transport cache tokens never identify a report or reset its retry clock."""
    parts=urlsplit(url)
    transient={'t','v','ts','_','timestamp','cache','cachebust','cachebuster','cb','nocache'}
    query=[(k,v) for k,v in parse_qsl(parts.query,keep_blank_values=True) if k.lower() not in transient]
    return urlunsplit((parts.scheme,parts.netloc,parts.path,urlencode(query),''))


# ------------------------------------------------------------------ run budget, document limit, checkpoints
# Production run 46224585867 (2026-11-29) held the 600 s feed cap and wrote no events file: 113 listed documents (57
# of them Cincinnati's quarterly reports, 6 to 38 MB each) were downloaded and parsed whenever due, two seconds apart,
# with no limit on any one of them, and the events file came only at the very end. Now each document has its own limit
# (a download deadline, and the PDF library in a child process that is killed at the limit); the run keeps a budget
# well under the cap and writes what it holds when the budget or a stop signal ends it; the state is written after
# each document; and a document is checked weekly with a conditional request and parsed again only when its bytes, its
# catalog entry or this reader's code change. The next run resumes with what is still to read.
RUN_BUDGET_S = float(os.environ.get('OH_SSO_BUDGET_S') or 420)
DOWNLOAD_LIMIT_S = 240  # one document's download (Elyria's 9.4 MB reports came at about 60 KB/s to a test machine)
EXTRACT_LIMIT_S = 120   # one document's text extraction (the slowest saved report took 17 s on a test machine)
MIN_START_S = 30      # no document is started with less of the run budget left
INDEX_LIMIT_S = 60    # one index page
MIN_INDEX_S = 5       # no index page is requested with less of the run budget left
INDEX_HOURS = 24      # operator indexes: daily, conditionally
DOC_HOURS = 168       # documents (read, or a known read error): weekly, conditionally
RETRY_HOURS = 24      # a document that took longer than its limit, or could not be fetched: the next day
PIPELINE_DIR = Path(__file__).resolve().parents[1]
# a saved parse is reused only while this reader's code (and the shared PDF text reader) is unchanged
CODE_VERSION = hashlib.sha256(Path(__file__).read_bytes() + Path(H.__file__).read_bytes()).hexdigest()[:16]


def _when(value):
    return datetime.fromisoformat(str(value).replace('Z', '+00:00'))


def _plural(n, word):
    return f'{n} {word}' + ('' if n == 1 else 's')


def extract_argv(kind, src, dst):
    return [sys.executable, '-m', 'ingest.oh_sso_annual', '--extract', kind, str(src), str(dst)]


def extract_isolated(content, kind, timeout):
    """Run the PDF library in a child process, killed at the timeout; its diagnostics never reach the log."""
    if timeout <= 0:
        raise DocumentTimeout('text extraction had no time left within the limit')
    with tempfile.TemporaryDirectory(prefix='oh-sso-') as tmp:
        src, dst = Path(tmp) / 'document.pdf', Path(tmp) / 'extracted.json'
        src.write_bytes(content)
        try:
            proc = subprocess.run(extract_argv(kind, src, dst), cwd=PIPELINE_DIR, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise DocumentTimeout(f'text extraction took longer than {timeout:.0f} s') from None
        try:
            result = json.loads(dst.read_text()) if dst.exists() else None
        except ValueError:
            result = None
    if proc.returncode or not isinstance(result, dict):
        raise ValueError(f'The PDF could not be read (the reading process ended with code {proc.returncode})')
    if result.get('error'):
        raise ValueError(f'The PDF could not be read ({result["error"]})')
    return result


class Extractor:
    """One document's PDF read in a child process, each kind once, within the document's deadline."""

    def __init__(self, content, deadline):
        self.content, self.deadline = content, deadline
        self.results, self.warnings = {}, 0

    def run(self, kind):
        if kind not in self.results:
            self.results[kind] = extract_isolated(self.content, kind, self.deadline - time.monotonic())
            self.warnings += int(self.results[kind].get('warnings') or 0)
        return self.results[kind]

    def text(self):
        return self.run('text')['text']

    def cells(self):
        got = self.run('cells')
        return ([[tuple(c) for c in page] for page in got['pages']],
                [[tuple(c) for c in page] for page in got['legacy']])


def _extract_child(kind, src, dst):
    """The child process: the PDF library's warnings are counted, never printed; any failure is one read error."""
    import logging

    class Count(logging.Handler):
        n = 0

        def emit(self, record):
            Count.n += 1

    log = logging.getLogger('pypdf')
    log.addHandler(Count())
    log.propagate = False
    content = Path(src).read_bytes()
    try:
        if kind == 'text':
            out = {'text': H.pdf_text(content)}
        elif kind == 'cells':
            pages, legacy = heights_cells(content, with_legacy=True)
            out = {'pages': pages, 'legacy': legacy}
        else:
            raise ValueError('Unknown extraction kind')
    except Exception as e:      # the PDF library raises many kinds; each is this document's read error
        out = {'error': error_text(e)}
    out['warnings'] = Count.n
    write_json(Path(dst), out)
    return 0


def fetch_document(session, url, headers, deadline):
    """(status, body, validators); a 304 has no body. The whole download is bounded by the deadline."""
    with hard_deadline(deadline - time.monotonic(), 'the download'):
        r = session.get(url, timeout=(20, 30), headers=headers, stream=True)
        status = getattr(r, 'status_code', 200)
        if status == 304:
            if not headers:
                raise ValueError('The host answered "not modified" to a plain request')
            return 304, None, {}
        r.raise_for_status()
        if hasattr(r, 'iter_content'):
            chunks = []
            for chunk in r.iter_content(1 << 16):
                chunks.append(chunk)
                if time.monotonic() > deadline:
                    r.close()
                    raise DocumentTimeout('the download took longer than its limit')
            body = b''.join(chunks)
        else:
            body = r.content
        h = getattr(r, 'headers', None) or {}
        return status, body, {'etag': h.get('ETag'), 'last_modified': h.get('Last-Modified')}


def cache_key(document):
    """What a saved parse rests on besides the bytes: the catalog entry (with the operator's crosswalks), a checked
    transcription file, and this reader's code."""
    obs = document.get('observations_file')
    path = DATA_DIR / 'reference' / obs if obs else None
    checked = hashlib.sha256(path.read_bytes()).hexdigest() if path and path.exists() else None
    blob = json.dumps({'document': document, 'checked': checked, 'code': CODE_VERSION}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def report_dir(path):
    """Each document's rows (with its older versions) in a file of its own beside the state: a checkpoint writes the
    small state and the one document it read, never every document's rows again (a single state of all of them grew
    past 100 MB with Cleveland Heights' matrices and was rewritten after every document)."""
    path = Path(path)
    return path.with_name(path.stem + '-documents')


def report_file(path, url):
    return report_dir(path) / (hashlib.sha256(url.encode()).hexdigest()[:16] + '.json')


def archive_file(path, operator_id):
    return report_dir(path) / ('editions-' + re.sub(r'[^a-z0-9-]+', '-', str(operator_id).lower()) + '.json')


# raw values that repeat on every row of a document (Cleveland Heights' matrix review list is about 4 KB on each of
# 8,300 rows): a row file keeps each distinct value once and the rows point at it
SHARED_RAW = ('matrix_review_issues', 'review_issues', 'legend_basis', 'water_basis')


def _docs_of(doc):
    while doc:
        yield doc
        doc = doc.get('previous')


def pack_report(doc):
    """A copy of a saved document whose repeated raw values (SHARED_RAW) are stored once under 'shared'."""
    shared, keys = {}, {}

    def key_of(v):
        if id(v) not in keys:   # the rows of one parse share one list: hash it once
            keys[id(v)] = (hashlib.sha256(json.dumps(v, sort_keys=True, default=str).encode()).hexdigest()[:16], v)
        return keys[id(v)][0]

    def pack(d):
        rows = []
        for r in d.get('records') or []:
            raw = r.get('raw')
            if isinstance(raw, dict) and any(isinstance(raw.get(k), (list, dict)) and raw.get(k) for k in SHARED_RAW):
                raw = dict(raw)
                for k in SHARED_RAW:
                    v = raw.get(k)
                    if isinstance(v, (list, dict)) and v and not (isinstance(v, dict) and '$shared' in v):
                        key = key_of(v)
                        shared.setdefault(key, v)
                        raw[k] = {'$shared': key}
                r = {**r, 'raw': raw}
            rows.append(r)
        out = {**d, 'records': rows}
        if d.get('previous'):
            out['previous'] = pack(d['previous'])
        return out

    out = pack(doc)
    if shared:
        out['shared'] = shared
    out['counts'] = [len(d.get('records') or []) for d in _docs_of(out)]     # checked on reading (read_report_file)
    return out


def unpack_report(doc):
    """The saved document as it was given to pack_report (the rows share one copy of each repeated value), or None
    when it is incomplete: a level's row count differs from the one written with it, or a shared value is missing."""
    counts = doc.pop('counts', None)
    shared = doc.pop('shared', None) or {}
    levels = list(_docs_of(doc))
    if any(not isinstance(d.get('records'), list) for d in levels):
        return None
    if counts is not None and counts != [len(d['records']) for d in levels]:
        return None
    for d in levels:
        for r in d['records']:
            raw = r.get('raw') if isinstance(r, dict) else None
            if not isinstance(raw, dict):
                continue
            for k in SHARED_RAW:
                v = raw.get(k)
                if isinstance(v, dict) and set(v) == {'$shared'}:
                    if v['$shared'] not in shared:
                        return None
                    raw[k] = shared[v['$shared']]
    return doc


def read_report_file(f):
    """A row file, or None when it is missing or cannot be read whole (a cut write, a damaged restore)."""
    try:
        doc = read_json(f, None)
    except (ValueError, OSError):
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get('records'), list):
        return None
    return unpack_report(doc)


def set_aside(f, now):
    """Keep a damaged row file beside the new one (not read again: no .json suffix)."""
    if f.exists():
        f.rename(f.with_name(f.name + '.unreadable-' + re.sub(r'[^0-9A-Za-z]', '', str(now))))


def load_report(path, url):
    return read_report_file(report_file(path, url))


def save_report(path, url, doc):
    write_json(report_file(path, url), pack_report({**doc, 'url': url}))


def held_reports(path, cache, archives=()):
    """(rows, unreadable): every saved document's rows, its retained older rows included, whether or not an index
    still links it, and the URLs of row files that could not be read. The current rows of a document confirmed
    unchanged carry that time as _last_seen_in_source."""
    rows, unreadable = [], []
    folder = report_dir(path)
    names = {report_file(path, u).name: u for u in cache}
    names.update({archive_file(path, a).name: f'editions:{a}' for a in archives})
    for f in sorted(folder.glob('*.json')) if folder.is_dir() else []:
        doc = read_report_file(f)
        if doc is None:
            if f.name in names:
                unreadable.append(names[f.name])
            continue
        seen = (cache.get(doc.get('url')) or {}).get('seen_at')
        if seen:
            missing = set(doc.get('retained_missing_ids') or [])
            for r in doc.get('records') or []:
                raw = r.get('raw')
                if r['event_id'] not in missing and isinstance(raw, dict) and (raw.get('_last_seen_in_source') or '') < seen:
                    raw['_last_seen_in_source'] = seen
        rows += H.retained_rows(doc)
    return rows, unreadable


def parse_retained(saved_doc, document, content, now, extract=None):
    """Parse one document; a saved row of the same identity keeps what this read does not state."""
    saved = {r['event_id']: r for r in H.retained_rows(saved_doc)}
    return [combine([saved[r['event_id']], r], include_negatives=True)[0] if r['event_id'] in saved else r
            for r in parse_document(content, document, now, extract)]


def migrate_state(state, path):
    """Merge old transport aliases (cache tokens), move rows kept inside the state into per-document files, and give a
    saved fetch failure (a request that got no document) the next-day retry."""
    for section, stamp_key in (('annual_reports', 'fetched_at'), ('operator_report_failures', 'checked_at'),
                               ('documents', 'checked_at')):
        merged = {}
        for url, item in sorted((state.get(section) or {}).items(), key=lambda pair: pair[1].get(stamp_key) or ''):
            key = document_url(url)
            item = copy.deepcopy(item)
            if section == 'annual_reports' and key in merged:
                item['records'] = combine(H.retained_rows(merged[key]) + H.retained_rows(item), include_negatives=True)
            merged[key] = item
        state[section] = merged
    state.setdefault('archives', {})
    cache, failures = state['documents'], state['operator_report_failures']
    for url, doc in state.pop('annual_reports').items():
        existing = load_report(path, url)
        if existing:
            doc['records'] = combine(H.retained_rows(existing) + H.retained_rows(doc), include_negatives=True)
        save_report(path, url, doc)
        entry = cache.setdefault(url, {})
        clocks = [c for c in (entry.get('checked_at'), doc.get('fetched_at'), (failures.get(url) or {}).get('checked_at')) if c]
        entry['checked_at'] = max(clocks)
        entry.setdefault('seen_at', doc.get('fetched_at'))
        entry['rows_saved'] = True
    for url, failure in failures.items():
        entry = cache.get(url) or {}
        if not (entry.get('fetch_error') or entry.get('parse') or entry.get('timeout')) and is_fetch_error(failure.get('error')):
            cache[url] = {**entry, 'fetch_error': failure['error'],
                          'checked_at': max(c for c in (entry.get('checked_at'), failure.get('checked_at')) if c)}
    return state


def consolidate_editions(path, state, superseded, time_left=None):
    """Move the saved rows of earlier cumulative editions (superseded: {url: operator id}, which collection no longer
    reads) into one file per operator: one row per identity, the newest edition's values with what it leaves unstated
    kept from older ones (absent rows and unstated values are retained, as in combine), every edition that holds the
    row cited by its address (raw.also_in_editions). Editions are merged one at a time (bounded memory) while the run
    has time (time_left); an edition's own file and cache entry go once it is in the archive. A damaged archive is
    left for the recovery of lost rows and nothing is merged into it."""
    cache, failures, archives = state['documents'], state['operator_report_failures'], state['archives']
    by_operator = defaultdict(list)
    for url, operator_id in (superseded or {}).items():
        if report_file(path, url).exists():
            by_operator[operator_id].append(url)
    for operator_id, urls in by_operator.items():
        f = archive_file(path, operator_id)
        archive = read_report_file(f) if f.exists() else {'records': [], 'editions': []}
        if archive is None:
            continue
        for url in sorted(urls):
            if time_left is not None and time_left() < MIN_START_S:
                return state
            doc = load_report(path, url)
            if doc is None:
                continue        # unreadable: left in place for the recovery of lost rows
            held = []
            for r in H.retained_rows(archive):
                r = copy.deepcopy(r)
                r['raw']['other_documents'] = [{'source_url': u, 'observations': []}
                                               for u in r['raw'].pop('also_in_editions', None) or []]
                held.append(r)
            merged = combine(held + H.retained_rows(doc), include_negatives=True)
            for r in merged:
                cited = {d.get('source_url') for d in r['raw'].pop('other_documents', None) or [] if d.get('source_url')}
                cited.discard(r['source_url'])
                if cited:
                    r['raw']['also_in_editions'] = sorted(cited)
            editions = [e for e in archive.get('editions') or [] if e.get('url') != url]
            editions.append({'url': url, 'fetched_at': doc.get('fetched_at'), 'records': len(doc.get('records') or [])})
            archive = {'url': f'editions:{operator_id}', 'operator': operator_id, 'records': merged,
                       'editions': editions, 'retained_missing_ids': []}
            write_json(f, pack_report(archive))
            archives[operator_id] = {'file': f.name, 'editions': [e['url'] for e in editions], 'records': len(merged)}
            report_file(path, url).unlink()
            cache.pop(url, None)
            failures.pop(url, None)
            write_json(path, state)
    return state


def lost_rows(path, state):
    """URLs whose saved rows should be on file and are not (a cached read whose row file is missing), with the
    archives whose file is missing."""
    lost = [u for u, e in state['documents'].items()
            if (e.get('rows_saved') or e.get('parse') == 'read') and not report_file(path, u).exists()]
    lost += [f'editions:{a}' for a in state['archives'] if not archive_file(path, a).exists()]
    return lost


def recover_rows(path, state, lost, previous_records, now):
    """Rows for documents whose row file is lost, from the last published events: every record that cites one of
    them (its source or another document it lists). The recovered rows are written back as that document's file."""
    recovered = []
    for key in lost:
        urls = set(state['archives'].get(key.split(':', 1)[1], {}).get('editions') or []) if key.startswith('editions:') else {key}
        rows = [r for r in previous_records or [] if r.get('source_url') in urls or
                urls & {d.get('source_url') for d in (r.get('raw') or {}).get('other_documents') or []} or
                urls & set((r.get('raw') or {}).get('also_in_editions') or [])]
        if not rows:
            continue
        target = archive_file(path, key.split(':', 1)[1]) if key.startswith('editions:') else report_file(path, key)
        if target.exists() and read_report_file(target) is None:
            set_aside(target, now)
        doc = {'records': copy.deepcopy(rows), 'fetched_at': now, 'retained_missing_ids': [],
               'recovered_from_published_events': now}
        if key.startswith('editions:'):
            operator_id = key.split(':', 1)[1]
            write_json(archive_file(path, operator_id), pack_report({**doc, 'url': key, 'operator': operator_id,
                                                                     'editions': [{'url': u} for u in sorted(urls)]}))
        else:
            save_report(path, key, doc)
        recovered.append(key)
    return recovered


def refresh_documents(documents, path, now, session=None, *, force=False, pause=True, budget=None,
                      clock=time.monotonic, started=None, superseded=None, previous_records=None):
    """Check each document when due: never read first, then the longest unchecked; within the run budget.

    Returns (rows, meta): meta listed, fetched, errors {url: error}, not_read {url: why}, still_to_read [url],
    deferred_failed_reports, parser_warnings, rows_recovered, rows_missing. The state (validators, digest, outcome per
    document) is written after each document, and a document's rows when it is parsed. budget None: no run budget (the
    per-document limits still apply). superseded: earlier cumulative editions to consolidate (collect_documents).
    previous_records: the last published records, or a callable giving them, for rows whose file is lost."""
    session = session or requests.Session()
    if hasattr(session, 'headers'):
        session.headers.update(HEADERS)
    started = clock() if started is None else started
    documents = [dict(d, url=document_url(d['url'])) for d in documents]
    lookup = {d['url']: d for d in documents}
    state = consolidate_editions(path, migrate_state(read_json(path, {}) or {}, path), superseded,
                                 None if budget is None else (lambda: budget - (clock() - started)))
    failures, cache = state['operator_report_failures'], state['documents']
    lost = set(lost_rows(path, state))
    for url in lost & set(lookup):
        cache[url] = {**cache[url], 'lost': True}      # read again now, with a plain request
    write_json(path, state)
    meta = {'listed': list(lookup), 'fetched': [], 'errors': {}, 'not_read': {}, 'still_to_read': [],
            'deferred_failed_reports': [], 'parser_warnings': {}, 'rows_recovered': [], 'rows_missing': []}
    loaded = []

    def published():
        if not loaded:
            loaded.append((previous_records() if callable(previous_records) else previous_records) or [])
        return loaded[0]

    recovered_before = set()
    at = _when(now)
    due = []
    for order, (url, d) in enumerate(lookup.items()):
        entry = cache.get(url) or {}
        clocks = [c for c in (entry.get('checked_at'), (failures.get(url) or {}).get('checked_at')) if c]
        if force or not clocks or entry.get('lost'):
            due.append((0, '', order, d))
            continue
        last = max(clocks)
        hours = (RETRY_HOURS if entry.get('timeout') or entry.get('parse') == 'timeout' or entry.get('fetch_error')
                 else DOC_HOURS)
        if (at - _when(last)).total_seconds() >= hours * 3600:
            due.append((1, last, order, d))
        elif failures.get(url):
            meta['deferred_failed_reports'].append(url)
    due.sort(key=lambda item: item[:3])
    requested = False
    for i, (_, _, _, d) in enumerate(due):
        url = d['url']
        left = None if budget is None else budget - (clock() - started)
        if left is not None and left < MIN_START_S:
            meta['still_to_read'] = [item[3]['url'] for item in due[i:]]
            break
        if requested and pause:
            time.sleep(2)       # one request at a time, a little apart, even on the refresh runner
        # cut: the run's budget, not the document's own limit, bounds this step
        cut = left is not None and left < DOWNLOAD_LIMIT_S
        deadline = time.monotonic() + (DOWNLOAD_LIMIT_S if left is None else min(DOWNLOAD_LIMIT_S, left))
        entry = dict(cache.get(url) or {})
        key = cache_key(d)
        reusable = (not force and entry.get('cache_key') == key and entry.get('parse') in ('read', 'error')
                    and not entry.get('timeout') and not entry.get('lost'))
        headers = {}
        if reusable and entry.get('etag'):
            headers['If-None-Match'] = entry['etag']
        if reusable and entry.get('last_modified'):
            headers['If-Modified-Since'] = entry['last_modified']
        body, digest, keep = None, None, True
        try:
            requested = True
            status, body, validators = fetch_document(session, url, headers, deadline)
            entry['checked_at'] = now
            entry.pop('fetch_error', None)
            entry.pop('timeout', None)
            if body is not None:
                digest = hashlib.sha256(body).hexdigest()
                entry.update(validators)
            if status == 304 or (reusable and digest == entry.get('sha256')):
                entry['seen_at'] = now          # the same document as last read: nothing to parse again
                if entry.get('parse') == 'error':
                    failures[url] = {'checked_at': now, 'error': entry.get('parse_error')}
            else:
                save_raw(SOURCE_ID, body, hashlib.sha256(url.encode()).hexdigest()[:12] +
                         ('.pdf' if body.startswith(b'%PDF') else '.bin'))
                left = None if budget is None else budget - (clock() - started)
                cut = left is not None and left < EXTRACT_LIMIT_S
                ex = (Extractor(body, time.monotonic() + (EXTRACT_LIMIT_S if left is None else min(EXTRACT_LIMIT_S, left)))
                      if body.startswith(b'%PDF') else None)
                saved = load_report(path, url)
                if saved is None and (report_file(path, url).exists() or entry.get('rows_saved')
                                      or entry.get('parse') == 'read'):
                    # the row file is lost or damaged: the published rows that cite it come back first, so the
                    # reread is merged with them (an identity it omits is retained and flagged), never replaces them
                    set_aside(report_file(path, url), now)
                    if recover_rows(path, state, [url], published(), now):
                        recovered_before.add(url)
                    saved = load_report(path, url)
                try:
                    rows = parse_retained(saved, d, body, now, ex)
                finally:
                    if ex and ex.warnings:
                        meta['parser_warnings'][url] = ex.warnings
                held = {'annual_reports': {url: saved} if saved else {}}
                omitted = H.store_reports_state(held, {url: rows}, now)
                save_report(path, url, held['annual_reports'][url])
                entry.update(sha256=digest, cache_key=key, parse='read', parse_error=None, omitted=omitted.get(url),
                             seen_at=now, rows_saved=True)
                entry.pop('lost', None)
                failures.pop(url, None)
                meta['fetched'].append(url)
        except Stopped:
            keep = False        # a half-checked document stays as it was saved, due again
            meta['still_to_read'] = [item[3]['url'] for item in due[i:]]
            meta['stopped'] = 'The run was stopped by a signal'
            break
        except DocumentTimeout as e:
            if cut:             # the run's budget ran out mid-document: still to read, not a slow document
                keep = False
                meta['still_to_read'] = [item[3]['url'] for item in due[i:]]
                break
            entry.update(checked_at=now, timeout=error_detail(e))
            if digest:
                entry.update(sha256=digest, cache_key=key, parse='timeout', parse_error=None)
        except Exception as e:     # one document's failure, whatever the PDF library raised, never stops the run
            err = error_text(e)
            entry['checked_at'] = now
            if digest:
                entry.update(sha256=digest, cache_key=key, parse='error', parse_error=err)
            else:
                entry['fetch_error'] = err
            failures[url] = {'checked_at': now, 'error': err}
        except BaseException:
            keep = False
            raise
        finally:
            if keep and entry:
                cache[url] = entry
            write_json(path, state)      # the checkpoint: a stop after this loses nothing read
    # What is known of every listed document, whether or not it was checked in this run.
    for url in lookup:
        entry = cache.get(url) or {}
        if entry.get('timeout') or entry.get('parse') == 'timeout':
            meta['not_read'][url] = (f'Not read: {entry.get("timeout") or "text extraction took longer than its limit"}'
                                     f'; we try again after {RETRY_HOURS} hours')
        elif entry.get('fetch_error'):
            meta['errors'][url] = entry['fetch_error']
        elif entry.get('parse') == 'error':
            meta['errors'][url] = entry.get('parse_error') or 'The document could not be read'
        elif failures.get(url):
            meta['errors'][url] = failures[url]['error']
        if entry.get('omitted') and url not in meta['errors']:
            meta['errors'][url] = entry['omitted']
    # recovered before a reread that then failed: the published rows stand in for it, and the run is partial
    meta['rows_recovered'] = sorted(u for u in recovered_before if u not in meta['fetched'])
    rows, unreadable = held_reports(path, cache, state['archives'])
    gone = sorted(set(lost_rows(path, state)) | set(unreadable))
    if gone:
        for url in gone:
            if url in cache:
                cache[url] = {**cache[url], 'lost': True}     # read again on the next run
        recovered = recover_rows(path, state, gone, published(), now)
        meta['rows_recovered'] = sorted(set(meta['rows_recovered']) | set(recovered))
        meta['rows_missing'] = [u for u in gone if u not in recovered]
        write_json(path, state)
        if recovered:
            rows, _ = held_reports(path, cache, state['archives'])
    return rows, meta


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


_UNRESERVED = frozenset('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~')


def _canonical_path(path):
    """The path with only unreserved characters decoded (%7E is ~), other escapes kept and upper-cased (%2F stays an
    escaped slash), and what may not appear literally escaped (a space is %20). Case is kept."""
    path = re.sub(r'%([0-9A-Fa-f]{2})', lambda m: chr(int(m[1], 16)) if chr(int(m[1], 16)) in _UNRESERVED
                  else '%' + m[1].upper(), path)
    return quote(path, safe="/%:@!$&'()*+,;=-._~")


def same_document_key(url):
    """A looser key that finds an index link to a catalog document under another spelling: a CivicPlus document
    number (/DocumentCenter/View/24779 and /DocumentCenter/View/24779/October-2026-...?bidId=), else the canonical
    percent-encoding of the path (Water%20Production and Water Production). Path case and reserved escapes (%2F, %3F,
    %23) stay significant. Identity stays document_url's."""
    parts=urlsplit(document_url(url))
    number=re.search(r'/DocumentCenter/View/(\d+)(?:/|$)',parts.path,re.I)
    return (parts.netloc.lower(),'civicplus',number[1]) if number else (parts.netloc.lower(),_canonical_path(parts.path),parts.query)


def newest_editions_only(op,known,catalog_urls,meta):
    """An operator whose monthly reports are cumulative (cumulative_editions: each edition restates the whole
    matrix): the catalog's editions and the newest index edition, when it is newer than every catalog edition, are
    read; the earlier index editions are listed as coverage gaps, not read. Reading all of them (Cleveland Heights
    links 99) stored about 75 MB of rows per edition and gave every row a citation for each edition."""
    rule=op.get('cumulative_editions')
    if not rule:return known
    editions=[u for u,d in known.items() if u not in catalog_urls and re.search(rule['match'],d.get('title') or '')]
    period=lambda d:(d.get('report_period') or '',int((re.search(r'/View/(\d+)',d['url']) or [0,0])[1]))
    newest_catalog=max((period(known[u]) for u in catalog_urls if known[u].get('format')==op.get('default_format')),default=('',0))
    keep=max(editions,key=lambda u:period(known[u]),default=None)
    if keep and period(known[keep])<=newest_catalog:keep=None
    for u in editions:
        if u!=keep:
            meta['coverage_gaps'].append({'operator':op['id'],'url':u,
                'reason':'An earlier edition of a cumulative report; the newest edition restates it. '+rule.get('note','')})
            meta['superseded_editions'][u]=op['id']     # its saved rows are consolidated (consolidate_editions)
    return {u:d for u,d in known.items() if u==keep or u not in editions}


def collect_documents(catalog,path,now,session=None,*,pause=True,hours=None,time_left=None):
    """Refresh operator indexes; remember discovered reports when a link disappears.

    hours: an index is fetched again only that long after its last check (the hourly run passes INDEX_HOURS, with a
    conditional request); None fetches every index. time_left: seconds left of the run's budget (a callable); each
    request is bounded by it (and by INDEX_LIMIT_S), and once it runs short, or on a stop signal (meta.stopped), the
    remaining indexes are listed in meta.indexes_unchecked and their saved links are used. A failed index keeps its
    links and its error until it is checked again. Known inaccessible covers remain in the inventory with their reason.
    They cannot be mistaken for an empty event table or a completed annual count.
    """
    session=session or requests.Session()
    if hasattr(session,'headers'):session.headers.update(HEADERS)
    held=read_json(path,{}) or {};documents={}
    meta={'indexes':[], 'errors':{}, 'coverage_gaps':[], 'indexes_unchecked':[], 'superseded_editions':{}}
    requested=halted=False
    for operator in catalog.get('operators',[]):
        op={k:v for k,v in operator.items() if k not in ('documents','indexes')}
        known={document_url(d['url']):dict(d,url=document_url(d['url'])) for d in operator.get('documents',[])}
        catalog_urls=set(known);catalog_keys={same_document_key(u) for u in known}

        def add(d):
            url=document_url(d['url'])
            if url not in known and same_document_key(url) not in catalog_keys:   # not a catalog document again
                known[url]=dict(d,url=url)
        for idx in operator.get('indexes',[]):
            url=idx['url'];previous=held.get(url,{});links=previous.get('documents',[])
            last=previous.get('checked_at') or previous.get('fetched_at')
            if hours is not None and last and (_when(now)-_when(last)).total_seconds()<hours*3600:
                if previous.get('error'):meta['errors'][url]=previous['error']
                for d in links:add(d)
                continue
            left=time_left() if time_left else None
            if halted or (left is not None and left-(2 if requested and pause else 0)<MIN_INDEX_S):
                halted=True;meta['indexes_unchecked'].append(url)
                for d in links:add(d)
                continue
            if requested and pause:time.sleep(2)
            requested=True
            left=time_left() if time_left else None
            cut=left is not None and left<INDEX_LIMIT_S
            headers={}
            if links and previous.get('etag'):headers['If-None-Match']=previous['etag']
            if links and previous.get('last_modified'):headers['If-Modified-Since']=previous['last_modified']
            try:
                with hard_deadline(INDEX_LIMIT_S if left is None else min(INDEX_LIMIT_S,left),'the index page'):
                    response=session.get(url,timeout=(20,90),headers=headers)
                    if headers and getattr(response,'status_code',200)==304:
                        held[url]={k:v for k,v in previous.items() if k!='error'};held[url]['checked_at']=now
                    else:
                        response.raise_for_status()
                        text=response.content.decode('utf-8',errors='replace')
                        if BROWSER_CHECK.search(text):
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
                        h=getattr(response,'headers',None) or {}
                        held[url]={'fetched_at':now,'checked_at':now,'documents':links,
                                   'etag':h.get('ETag'),'last_modified':h.get('Last-Modified')}
                        save_raw(SOURCE_ID,response.content,hashlib.sha256(url.encode()).hexdigest()[:12]+'.html')
                    meta['indexes'].append(url)
            except Stopped:
                halted=True;meta['stopped']='The run was stopped by a signal';meta['indexes_unchecked'].append(url)
            except DocumentTimeout as exc:
                if cut:     # the run's budget, not the index's own limit, ran out
                    halted=True;meta['indexes_unchecked'].append(url)
                else:
                    meta['errors'][url]=error_detail(exc)
                    held[url]={**previous,'checked_at':now,'error':meta['errors'][url]}
            except (requests.RequestException,ValueError,OSError) as exc:
                meta['errors'][url]=error_text(exc)
                held[url]={**previous,'checked_at':now,'error':meta['errors'][url]}
            for d in links:add(d)
        known=newest_editions_only(op,known,catalog_urls,meta)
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


# what a document states about a record, compared when a later document (a newer cumulative edition, a later report)
# states the same identity; status, precision and the estimate flag follow from these and are not compared
STATED_FIELDS = ('started_at', 'ended_at', 'event_type', 'volume_gal', 'volume_text', 'waterbody_text', 'outfall_name',
                 'npdes_permit')
STATED_RAW = ('cause', 'reached_water', 'no_overflow')


def keep_earlier_values(prev, r):
    """A later document's stated value is shown; every value an earlier document stated differently stays on the
    record (raw.earlier_edition_values: field, value, the edition's address and period), never silently erased. Rows
    of the same document (a reread) are not compared: that is the same row, corrected or not."""
    if prev.get('source_url') == r.get('source_url'):
        return
    found = list(r['raw'].get('earlier_edition_values') or [])
    for item in prev['raw'].get('earlier_edition_values') or []:
        if item not in found:
            found.append(item)
    stated = [(f, prev.get(f), r.get(f)) for f in STATED_FIELDS]
    stated += [('raw.' + f, prev['raw'].get(f), r['raw'].get(f)) for f in STATED_RAW]
    for field, old, new in stated:
        if old is not None and new is not None and old != new:
            item = {'field': field, 'value': old, 'edition': prev.get('source_url'),
                    'report_period': prev['raw'].get('report_period')}
            if item not in found:
                found.append(item)
    if found:
        r['raw']['earlier_edition_values'] = found


def combine(rows, *, include_negatives=False):
    result={}
    for row in sorted(rows,key=lambda r:(r.get('raw',{}).get('report_period') or '',r.get('fetched_at') or '',r['event_id'])):
        r=copy.deepcopy(row);key=r['event_id']
        if key in result:
            prev=result[key]
            keep_earlier_values(prev,r)
            r=retain_unstated_values(prev,r)
            citations=prev['raw'].get('other_documents',[])+r['raw'].get('other_documents',[])+[
                {'source_url':prev['source_url'],'observations':prev['raw']['observations']}]
            r['raw']['other_documents']=list({json.dumps(c,sort_keys=True):c for c in citations}.values())
        result[key]=r
    return sorted((r for r in result.values() if include_negatives or not r['raw'].get('no_overflow')
                   or any(o.get('record_kind')!='no_overflow' for d in r['raw'].get('other_documents',[]) for o in d['observations'])),
                  key=lambda r:r['event_id'])


def gap_cause(error):
    """The stable class of a document's or an index page's read error, for the standing-gap ledger."""
    e = str(error or '')
    if re.search(r'browser check|bot check', e, re.I):
        return 'bot-check'
    if 'serves a web page, not a PDF' in e:
        return 'html-not-pdf'
    if 'response is not a PDF' in e:
        return 'not-a-pdf'
    m = re.search(r'\bHTTP (\d{3})\b', e)
    if m:
        return f'http-{m.group(1)}'
    if re.search(r'^(?:\w*(?:Connection|Timeout|SSL|ProxyFetch|ChunkedEncoding)\w*)\b', e) or 'not fetched' in e:
        return 'fetch-failed'
    if 'reviewed table must be updated' in e:
        return 'reviewed-changed'
    if 'absent or image-only' in e:
        return 'table-absent'
    if 'no readable events' in e:
        return 'no-events'
    if 'no matching report links' in e:
        return 'index-no-links'
    if e.startswith('Not read:') or 'longer than its limit' in e:
        return 'timeout'
    return 'layout'


SOURCE_SIDE = {'bot-check', 'html-not-pdf', 'not-a-pdf', 'http-404', 'http-410'}
GAP_WORDS = {
    'bot-check': ('browser check (bot detection)',
                  'The address answers a browser check page instead of the report. We do not pass such checks.'),
    'html-not-pdf': ('web page where a PDF is listed', 'The address serves a web page, not the report.'),
    'not-a-pdf': ('file that is not the report PDF', 'The address serves a file that is not the report PDF.'),
    'http-404': ('address answers 404 (not found)', 'The address answers that the report is not there.'),
    'http-410': ('address answers 410 (gone)', 'The address answers that the report was removed.'),
    'reviewed-changed': ('changed scan awaiting review',
                         'The scanned report changed after we checked our reading of it. The earlier reading stands '
                         'until the new copy is checked.'),
    'table-absent': ('report with no table we can read',
                     'We find no overflow table we can read in this report; its tables may be scanned images.'),
    'no-events': ('report with no table we can read',
                  "The report's overflow table holds no dated rows and no statement of zero overflows."),
    'timeout': ('report not read within its time limit', 'The report took longer than its time limit to read.'),
    'fetch-failed': ('report not fetched', 'The report could not be fetched; the next runs try again.'),
    'index-no-links': ('operator page we do not read yet',
                       'The page that lists the operator\'s reports no longer shows report links we recognize.'),
    'layout': ('report in a layout we do not read yet', 'We do not read this report\'s table layout yet.'),
    'review-issue': ('rows held for review', 'Some rows of this report are held for review and not shown.'),
}


def standing_gap(url, error, document=None, *, index=False, cause=None):
    """One unread document or index page as a standing-gap entry (ingest/standing_gaps.py)."""
    cause = cause or gap_cause(error)
    if cause.startswith('http-') and cause not in GAP_WORDS:
        words = ('report not fetched', 'The report could not be fetched; the next runs try again.')
    else:
        words = GAP_WORDS.get(cause, GAP_WORDS['layout'])
    barrier, reason = words
    if index and cause not in SOURCE_SIDE:
        barrier, reason = 'operator page we could not read', 'The page that lists the operator\'s reports could not be read.'
    op = (document or {}).get('operator') or {}
    gap = {'key': url, 'url': url, 'cause': cause, 'barrier': barrier, 'reason': reason,
           'source_side': cause in SOURCE_SIDE, 'unit': 'page' if index else 'document',
           'label': (f"{op.get('name') or op.get('id')}: " if op else '') + ((document or {}).get('report_period') or
                                                                            ('report index' if index else 'report'))}
    # a catalog entry that notes the document holds no readable table (reviewed when the catalog was built)
    if document and document.get('note') and cause in ('table-absent', 'no-events'):
        gap['recorded'] = True
    return gap


def run(catalog=None, state_path=STATE_PATH, out=None, now=None, session=None, *, force=False,
        budget=RUN_BUDGET_S, clock=time.monotonic, pause=True):
    """One hourly run within its budget, index checks included; the events file is written however the run ends
    (budget, stop signal), partial with what is left."""
    started = clock()
    now = now or now_iso()
    state_path = Path(state_path)
    out_path = Path(out) if out else EVENTS_DIR / f'{SOURCE_ID}.json'
    catalog = read_json(CATALOG, {}) if catalog is None else catalog
    session = session or requests.Session()
    if hasattr(session, 'headers'):
        session.headers.update(HEADERS)
    index_meta = {'indexes': [], 'errors': {}, 'coverage_gaps': []}
    previous = read_json(out_path, {}) or {}
    published = lambda: (read_json(out_path, {}) or {}).get('records') or []
    documents = []
    try:
        documents, index_meta = collect_documents(
            catalog, state_path.with_name(state_path.stem + '-indexes.json'), now, session, pause=pause,
            hours=None if force else INDEX_HOURS,
            time_left=None if budget is None else (lambda: budget - (clock() - started)))
        # a stop during the index checks: no document is fetched, the due ones are counted as still to read
        rows, meta = refresh_documents(documents, state_path, now, session, force=force, pause=pause,
                                       budget=0 if index_meta.get('stopped') else budget, clock=clock, started=started,
                                       superseded=index_meta.get('superseded_editions'), previous_records=published)
    except Stopped:             # stopped outside both loops: what the state holds is written
        rows, _ = held_reports(state_path, (read_json(state_path, {}) or {}).get('documents') or {},
                               (read_json(state_path, {}) or {}).get('archives') or {})
        meta = {'errors': {}, 'not_read': {}, 'still_to_read': [], 'stopped': 'The run was stopped by a signal'}
    meta['errors'].update(index_meta.pop('errors'))
    if index_meta.get('stopped'):
        meta['stopped'] = index_meta.pop('stopped')
    meta.update(index_meta)
    rows = combine(rows)
    errors = meta['errors']
    issues = [{'url': r['source_url'], 'issues': r['raw'].get('review_issues') or r['raw'].get('matrix_review_issues')}
              for r in rows if r['raw'].get('review_issues') or r['raw'].get('matrix_review_issues')]
    meta['review_issues'] = list({v['url']: v for v in issues}.values())
    still, late = meta.get('still_to_read') or [], meta.get('not_read') or {}
    unchecked = meta.get('indexes_unchecked') or []
    # the gaps: documents and index pages not read, documents over their time limit, documents with rows held for
    # review; counted against the previous run's ledger (ingest/standing_gaps.py)
    by_url = {d['url']: d for d in documents}
    index_op = {i['url']: {'operator': {k: v for k, v in op.items() if k not in ('documents', 'indexes')}}
                for op in (catalog or {}).get('operators', []) for i in op.get('indexes', [])}
    gaps = [standing_gap(u, why, by_url.get(u) or index_op.get(u), index=u in index_op and u not in by_url)
            for u, why in errors.items()]
    gaps += [standing_gap(u, why, by_url.get(u), cause='timeout') for u, why in late.items() if u not in errors]
    gaps += [standing_gap(v['url'], None, by_url.get(v['url']), cause='review-issue') for v in meta['review_issues']
             if v['url'] not in errors and v['url'] not in late]
    prev_meta = previous.get('meta') or {}
    # the previous file's errors are keyed by host and file name (common.public_meta_errors)
    prev_errors = {k: why for k, why in (prev_meta.get('errors') or {}).items() if isinstance(why, str)}
    legacy = {g['url']: gap_cause(prev_errors[url_key(g['url'])]) for g in gaps if url_key(g['url']) in prev_errors}
    legacy.update({u: 'timeout' for u in (prev_meta.get('not_read') or {}) if u not in legacy})
    legacy.update({v.get('url'): 'review-issue' for v in prev_meta.get('review_issues') or []
                   if isinstance(v, dict) and v.get('url') not in legacy})
    verdict = G.reconcile(prev_meta, gaps, now, legacy=legacy, legacy_seen=previous.get('fetched_at'))
    meta.update(G.meta_fields(verdict))
    parts = []
    if unchecked:
        parts.append(f'{_plural(len(unchecked), "index page")} not checked')
    if still:
        parts.append(f'{_plural(len(still), "document")} still to read; the next run resumes')
    if late:
        parts.append(f'{_plural(len(late), "document")} not read within the time limit')
    if meta.get('rows_recovered'):
        parts.append(f'{_plural(len(meta["rows_recovered"]), "document")} had lost its saved rows; '
                     'we kept the last published rows')
    if meta.get('rows_missing'):
        parts.append(f'{_plural(len(meta["rows_missing"]), "document")} lost its saved rows and the last published '
                     'events do not hold them')
    if meta.get('stopped'):
        parts.append(meta['stopped'])
    hard = bool(parts)          # progress or state problems: the run fails whatever the gaps
    if verdict.problems():
        parts.append('Some operator reports could not be read: ' + '; '.join(verdict.problems()[:20]))
    elif gaps and not verdict.health_ok:
        parts.append(f'{_plural(len(gaps), "operator report")} we do not read yet (standing gaps)')
    meta['run_seconds'] = round(clock() - started, 1)
    meta['run_budget_s'] = budget
    incomplete = bool(parts)
    path = write_events(SOURCE_ID, rows, ok=not incomplete, partial=bool(incomplete and rows),
                        error='; '.join(parts) or None, meta=meta, path=out)
    print(f'{SOURCE_ID}: {len(rows)} records, {len(errors)} errors ({verdict.summary()}), {len(late)} not read in '
          f'time, {len(still)} still to read, {len(unchecked)} indexes not checked ({meta["run_seconds"]:.0f} s) -> '
          f'{path}', flush=True)
    return 1 if hard else verdict.exit_code


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ['--extract']:            # the child process of extract_isolated
        return _extract_child(*argv[1:4])
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true')
    ap.add_argument('--state', type=Path, default=STATE_PATH)
    ap.add_argument('--out', type=Path)
    ap.add_argument('--budget-s', type=float, default=RUN_BUDGET_S,
                    help='seconds of work in one run before it writes what it holds (default %(default)s)')
    args = ap.parse_args(argv)
    stop_on_term()
    return run(read_json(CATALOG, {}), args.state, args.out, force=args.force, budget=args.budget_s)


if __name__ == '__main__':
    raise SystemExit(main())
