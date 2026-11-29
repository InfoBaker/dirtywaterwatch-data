"""Lima's paired 4-hour/7-day CSO forms, including their filled AcroForm values.

Identity is the index's notice day + outfall, shared by the initial and supplemental
forms. That day is an identity/notice label, never a missing discharge date. Blank
cells are never filled from another row. Retain all checked/populated outfalls,
including undated rows. Times are Eastern wall times; ambiguous/gap hours fail.
Public PDF text and field values are kept; removal requests apply at export.
Every GET uses the shared connection-only proxy fallback. State survives outages
and index removals. Revisit both readable and failed documents weekly.
Absent rows and blank cells retain their own saved evidence, never another row's.
Separate documents are ordered by document number, never by fetch time.
A scanned notice (an image with no text layer) is a recorded barrier, not a run failure: it is listed in the events
meta and carried on its day's records, or, when no paired form of that day is readable, the index's notice day is kept
as a day record with the site's 72-hour caution. The city's documents carry no ETag or Last-Modified, so a document is
recognised by its digest and parsed again only when its bytes change; weekly rechecks are spread over the hourly runs,
and a cold start reads new notices within a run budget and resumes in the next run.
"""
from __future__ import annotations

import argparse
import copy
from contextlib import nullcontext
import hashlib
import io
import logging
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

import requests
from pypdf.errors import PyPdfError
from common import (BUILD_DIR, HEADERS, event, error_detail, error_text, http_get, load_outfall_registry,
                    now_iso, read_json, save_raw, write_events, write_json)
from ingest.run_limits import DocumentTimeout, Stopped, hard_deadline, is_fetch_error, stop_held, stop_on_term

SOURCE_ID = 'oh-lima-cso-activity'
URL = 'https://www.limaohio.gov/410/Combined-Sewer-Overflow-Activity-Report'
PERMIT = 'OH0026069'
ZONE = ZoneInfo('America/New_York')
STATE = BUILD_DIR / 'oh-lima-cso-state.json'
SCANNED = 'scanned image, no text layer'
RUN_BUDGET_S = 240        # new notices read in one run; a cold start reads the rest in the next run
REVISITS_PER_RUN = 3      # weekly rechecks of saved notices in one run, spread over the hourly runs
REVISIT_BUDGET_S = 6      # no recheck is started after this many seconds of the run (a warm run stays near 10 s)


class ScannedNotice(ValueError):
    """The notice is a scanned image: no text layer and no form values to read."""


class _QuietRotatedText(logging.Filter):
    """The PDF library warns once per rotated label of the printed form; the form is read from its widgets and table
    lines, and the warning only filled the public log (82 lines in run 46224585867). Its other warnings still pass."""

    def filter(self, record):
        return not str(record.msg).startswith('Rotated text discovered')


_LAYOUT_LOG = logging.getLogger('pypdf._text_extraction._layout_mode._fixed_width_page')
if not any(type(f).__name__ == '_QuietRotatedText' for f in _LAYOUT_LOG.filters):
    _LAYOUT_LOG.addFilter(_QuietRotatedText())


class Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.href=''; self.label=''; self.links={}
    def handle_starttag(self, tag, attrs):
        if tag=='a': self.href=dict(attrs).get('href') or ''; self.label=''
    def handle_data(self, text): self.label+=text
    def handle_endtag(self, tag):
        if tag!='a' or '/DocumentCenter/View/' not in self.href: return
        label=' '.join(self.label.split())
        m=re.match(r'(\d{1,2})\s+([A-Za-z]+)\s+(20\d{2})\s*-?\s*(4\s*Hour|7\s*Day)',label,re.I)
        if m:
            day=datetime.strptime(f'{m[1]} {m[2][:3]} {m[3]}','%d %b %Y').date().isoformat()
            # One 2024 supplemental index label says Aug, while the paired URL and form say Sept.
            # Use the document's explicit filename date for pairing when present; keep the label too.
            date=re.search(r'(\d{1,2})_(\d{1,2})_(\d{2}|\d{4})$',urlsplit(self.href).path)
            if date:
                month,d,y=map(int,date.groups()); y=y+2000 if y<100 else y
                day=datetime(y,month,d).date().isoformat()
            self.links[urljoin(URL,self.href)]={'kind':'initial' if m[4].startswith('4') else 'supplemental',
                                               'notice_day':day,'label':label}


def links(page):
    p=Links();p.feed(page)
    if not p.links: raise ValueError('No dated Lima CSO notice links found')
    return p.links


def form(content, info, url, now):
    """Read page widgets, whose field names have inconsistent nested numbering.

    Each named column must have one widget per printed outfall. Widget vertical
    order binds cells to the printed table order; canonical values are inherited
    through Parent, never inferred from appearance-rounded volume strings.
    """
    from pypdf import PdfReader
    reader=PdfReader(io.BytesIO(content))
    if len(reader.pages)!=1: raise ValueError('Lima notice is not a one-page form')
    page=reader.pages[0]
    text=page.extract_text(extraction_mode='layout') or ''
    kind=info['kind']
    title='4-Hour Public' if kind=='initial' else '7-Day Supplemental'
    if not text.strip():
        if has_image(page) and not any(str(w.get_object().get('/V') or '') not in ('', '/Off')
                                       for w in page.get('/Annots', [])):
            raise ScannedNotice('Scanned Lima notice has no readable text or form fields')
        raise ValueError('Lima notice has no readable text')
    if title not in text or 'City of Lima' not in text:
        raise ValueError('Unrecognized Lima notice form')
    table=re.findall(r'^\s*(\d{3})\s+(.+?)\s{2,}(Ottawa River|Pike Run Ditch)\b(.*)$',text,re.M)
    if len(table)!=19: raise ValueError('Lima form outfall table changed')
    columns=defaultdict(list); fields={}
    for ref in page.get('/Annots',[]):
        widget=ref.get_object()
        if widget.get('/Subtype')!='/Widget': continue
        obj=widget; names=[]; value=None
        while obj is not None:
            if value is None and '/V' in obj: value=str(obj['/V'])
            if obj.get('/T'): names.insert(0,str(obj['/T']))
            parent=obj.get('/Parent'); obj=parent.get_object() if parent else None
        if not names: continue
        name='.'.join(names); fields[name]=value
        columns[names[0].split(".")[0]].append((float(widget['/Rect'][1]),value or ''))
    mapping=({'Check Box1':'selected','DateStarted':'start_date','TimeStarted':'start_time',
              'DateEnded':'end_date','TimeEnded':'end_time','SD':'sd'} if kind=='initial' else
             {'Check Box1':'selected','Date CSO Started':'start_date','Date CSO Ended':'end_date',
              'Time CSO Ended':'end_time','Volume in MGD':'volume'})
    rows=[]
    for o,n,w,tail in table:
        label=re.search(r'\b(Calculated|Estimated)\s*$',tail)
        rows.append(dict(outfall=o,name=n,water=w,measurement=label[1] if label else None))
    for column,key in mapping.items():
        values=sorted(columns[column],reverse=True)
        if len(values)!=len(rows): raise ValueError('Lima form field column changed')
        for row,(_,value) in zip(rows,values):
            row[key]=(value not in ('','/Off')) if key=='selected' else value
    selected=[r for r in rows if r['selected'] or any(r.get(k) for k in
              ('start_date','start_time','end_date','end_time','volume','sd'))]
    if not selected: raise ValueError('Lima notice has no filled outfall rows')
    return {**info,'url':url,'fetched_at':now,'source_text':text,'pdf_fields':fields,'rows':selected,
            'volume_unit':'MG' if re.search(r'Million\s+Gallons',text,re.I) else None}


def has_image(obj, depth=0):
    """True when the page (or a form object drawn on it) paints an image."""
    resources = obj.get('/Resources')
    resources = resources.get_object() if resources is not None else {}
    xobjects = resources.get('/XObject')
    for ref in (xobjects.get_object() if xobjects is not None else {}).values():
        x = ref.get_object()
        if x.get('/Subtype') == '/Image' or (x.get('/Subtype') == '/Form' and depth < 3 and has_image(x, depth + 1)):
            return True
    return False


def timestamp(date, clock=''):
    if not date: return None,None
    date=date.strip().replace("-","/")
    fmt='%m/%d/%Y' if len(date.split('/')[-1])==4 else '%m/%d/%y'
    d=datetime.strptime(date,fmt)
    if not clock: return d.date().isoformat(),'day'
    clock=clock.strip()
    if re.fullmatch(r'\d{3,4}',clock):
        clock=clock.zfill(4);clock=clock[:2]+':'+clock[2:]
    fmt='%I:%M %p' if re.search('[ap]m$',clock,re.I) else '%H:%M'
    t=datetime.strptime(clock.upper(),fmt)
    dt=d.replace(hour=t.hour,minute=t.minute,tzinfo=ZONE)
    if dt.utcoffset()!=dt.replace(fold=1).utcoffset():
        raise ValueError('Ambiguous or nonexistent Eastern wall time in Lima form')
    if dt.astimezone(UTC).astimezone(ZONE).replace(tzinfo=None)!=dt.replace(tzinfo=None):
        raise ValueError('Nonexistent Eastern wall time in Lima form')
    return dt.isoformat(),'minute'


def records(notices, registry=None):
    points={str(r['outfall']).zfill(3):r for r in (registry if registry is not None else load_outfall_registry())
            if r.get('npdes_permit')==PERMIT}
    groups=defaultdict(list)
    for n in notices:
        for r in n['rows']:
            evidence = r.get('_source_notice')
            cited = {**n, **evidence, 'rows': [r]} if evidence else n
            groups[(n['notice_day'],r['outfall'])].append((cited,r))
    out=[]
    for (day,number),group in sorted(groups.items()):
        group.sort(key=lambda pair:(pair[0]['kind']=='supplemental',int(document_id(pair[0]['url']))))
        n,last=group[-1]; start=end=precision=end_precision=volume=measurement=unit=None
        ongoing=False
        for notice,row in group:
            s,p=timestamp(row.get('start_date'),row.get('start_time'))
            # A supplemental day refines the date without erasing the initial clock on that same day.
            if s and not (p=='day' and precision=='minute' and start[:10]==s): start,precision=s,p
            e,ep=timestamp(row.get('end_date'),row.get('end_time'))
            if e: end,end_precision=e,ep
            if row.get('volume'):
                volume=row['volume']; measurement=row.get('measurement'); unit=notice.get('volume_unit')
            ongoing=bool(row.get('sd'))
        time_problem=None
        if (start and end and end[:10]<start[:10]) or (precision==end_precision=='minute' and end<start):
            time_problem='The published end precedes the start. We retain it in the source fields and leave the end unconfirmed.'
            end=end_precision=None
        o=points.get(number,{})
        raw={'state':'OH','time_zone':'America/New_York','notice_day':day,
             'notices':[copy.deepcopy(x) for x,_ in group], 'measurement':measurement,
             'time_note':'Times are read as Eastern local time. Blank cells are not filled from other outfalls.',
             'identity_note':'The notice date and outfall identify the paired forms; the notice date is not a discharge time.'}
        if time_problem: raw['time_problem']=time_problem
        if end_precision: raw['ended_at_precision']=end_precision
        gal=None
        if volume and unit=='MG':
            # The printed total's unit is million gallons. The PDF internal field is misleadingly named MGD.
            if not re.fullmatch(r'(?:\d+(?:\.\d*)?|\.\d+)',volume.replace(',','')):
                raise ValueError('Unreadable Lima volume cell')
            gal=float(Decimal(volume.replace(',',''))*1_000_000)
            raw['volume_basis']='Our conversion to gallons uses million gallons, the unit printed on the supplemental form.'
            raw['volume_conversion']={'input_mg':volume,'formula':'MG × 1,000,000','gallons':gal}
        if o.get('water_name') and o['water_name']!=last['water']:
            raw['registry_receiving_water']=o['water_name']
            raw['water_note']='The city form supplies the receiving-water name; the registry supplies outfall identity.'
        point=o.get('coords_from')=='permitted_feature'
        # Explicit named-water correction: the form calls these Pike Run Ditch; EPA has Ottawa River.
        slug=('pike-run-oh' if last['water']=='Pike Run Ditch' else
              o.get('water_slug') if o.get('water_name')==last['water'] else None)
        out.append(event(source_id=SOURCE_ID,source_record_id=f'{day}:{number}',event_type='cso',
            status='ended' if end else ('ongoing' if ongoing and start else 'unknown'),
            discharger_name='City of Lima',npdes_permit=PERMIT,outfall_id=number,outfall_name=last['name'],
            waterbody_text=last['water'],water_slugs=[slug] if slug else [],
            water_match='outfall_registry' if slug else 'none',
            lat=o.get('lat') if point else None,lon=o.get('lon') if point else None,
            coord_source='outfall_layer' if point else None,started_at=start,ended_at=end,time_precision=precision,
            fetched_at=max(x['fetched_at'] for x,_ in group),volume_gal=gal,
            volume_text=(f'{volume} MG' if unit=='MG' else f'{volume} (unit not stated)') if volume else None,
            estimate_flag='estimated' if measurement=='Estimated' else 'unknown',
            material='combined sewage and stormwater',authority='City of Lima',source_url=n['url'],raw=raw))
    return out


def document_id(url):
    """CivicPlus document numbers survive filenames and all query/fragment changes."""
    match = re.search(r'/View/(\d+)(?:/|$)', urlsplit(url).path, re.I)
    if not match:
        raise ValueError('Lima notice has no document ID')
    return match[1]


def merge_notice(old, doc):
    """Missing rows/cells are not retractions. A supplied value corrects that same row.

    Carry the original citation with retained evidence. The forms have no explicit
    withdrawal field, so a blank never withdraws a previously stated measurement.
    """
    if not old:
        return doc
    doc = copy.deepcopy(doc)
    doc['notice_day'] = old['notice_day']  # the saved document keeps its identity
    rows = {r['outfall']: copy.deepcopy(r) for r in old['rows']}
    citation = {k: v for k, v in old.items() if k != 'rows'}
    if not doc.get('volume_unit') and old.get('volume_unit'):
        doc['volume_unit'] = old['volume_unit']
        doc['_retained_unit_citation'] = old.get('_retained_unit_citation') or {
            'url': old['url'], 'fetched_at': old['fetched_at']}
    for row in rows.values():
        row.setdefault('_source_notice', citation)
    for row in doc['rows']:
        prior = rows.get(row['outfall'], {})
        merged = copy.deepcopy(row)
        for key, value in prior.items():
            if key.startswith('_') or not value or merged.get(key):
                continue
            merged[key] = value
            merged.setdefault('_retained_fields', {})[key] = (
                prior.get('_retained_fields', {}).get(key) or prior.get('_source_notice') or citation)
        rows[row['outfall']] = merged
    doc['rows'] = list(rows.values())
    return doc


def _plural(n, word):
    return f'{n} {word}' + ('' if n == 1 else 's')


def scanned_notices(attempts):
    """[{url, kind, notice_day, label, not_read, checked_at}] of the notices last read as scanned images."""
    out = []
    for attempt in attempts.values():
        if attempt.get('scanned') and attempt.get('url') and (attempt.get('notice') or {}).get('notice_day'):
            n = attempt['notice']
            out.append({'url': attempt['url'], 'kind': n.get('kind'), 'notice_day': n['notice_day'],
                        'label': n.get('label'), 'not_read': SCANNED,
                        'checked_at': attempt.get('attempted_at')})    # when its bytes were read as a scan
    return sorted(out, key=lambda n: (n['notice_day'], n['kind'] != 'initial', int(document_id(n['url']))))


def listing_record(day, notices):
    """A notice day whose every listed form is a scanned image: the index's day, kind and links, nothing more."""
    first = notices[0]
    return event(source_id=SOURCE_ID, source_record_id=f'{day}:listing', event_type='cso', status='unknown',
                 discharger_name='City of Lima', npdes_permit=PERMIT, authority='City of Lima',
                 source_url=first['url'], started_at=day, time_precision='day', water_slugs=[], water_match='none',
                 fetched_at=max(n['checked_at'] for n in notices), material='combined sewage and stormwater',
                 raw={'state': 'OH', 'time_zone': 'America/New_York', 'notice_day': day,
                      'listing_labels': [n['label'] for n in notices if n.get('label')],
                      'unread_notices': copy.deepcopy(notices), 'not_read': SCANNED,
                      'time_note': ("The city's CSO activity page lists an overflow notice for this day. The notice is a "
                                    "scanned image with no text layer, so we cannot read its outfalls, times or volume; "
                                    "we show the day only."),
                      'place_basis': ("The page names no outfall or water for this notice and the scanned form cannot be "
                                      "read, so no outfall, water or point is tied. Lima's combined sewer outfalls "
                                      "discharge to the Ottawa River and Pike Run Ditch.")})


def run(out=None,state_path=STATE,now=None,*,get=None,force=False,clock=time.monotonic,budget=RUN_BUDGET_S):
    now=now or now_iso(); get=get or (lambda u:http_get(u,source_id=SOURCE_ID,headers=HEADERS,timeout=(20,90)))
    started=clock()
    state=read_json(state_path,{}) or {}; errors={}
    previous=read_json(out or BUILD_DIR/'events'/f'{SOURCE_ID}.json',{}) or {}
    held={}
    # Saved events also carry their supporting forms. Recover a missing cache part
    # from that evidence before joining; an incomplete state must not erase facts.
    recovered={}
    for row in previous.get('records',[]):
        for doc in (row.get('raw') or {}).get('notices',[]):
            ident=document_id(doc['url'])
            recovered[ident]=merge_notice(recovered.get(ident),doc)
    for ident,doc in recovered.items():
        held[ident]=copy.deepcopy(doc)
    # Migrate URL-keyed caches, coalescing aliases without deleting missing rows.
    for doc in sorted(state.get('notices',{}).values(), key=lambda n:n['fetched_at']):
        ident=document_id(doc['url'])
        held[ident]=merge_notice(held.get(ident),doc)
    state['notices']=held
    attempts=state.setdefault('attempts',{})
    # Saved before scans were told apart (run 46224585867): a scanned notice is a barrier, not a read error.
    for attempt in attempts.values():
        if str(attempt.get('error') or '').startswith('ValueError: Scanned Lima notice'):
            attempt.pop('error'); attempt['scanned']=True
        # a saved request that got no document is tried again the next day, whenever it was saved
        if is_fetch_error(attempt.get('error')) and not attempt.get('sha256') and attempt.get('attempted_at'):
            day=(datetime.fromisoformat(attempt['attempted_at'].replace('Z','+00:00'))+timedelta(days=1)).isoformat()
            if not attempt.get('next_retry_at') or attempt['next_retry_at']>day: attempt['next_retry_at']=day
    at=datetime.fromisoformat(now.replace('Z','+00:00'))
    stopped=None
    try:
        with (nullcontext() if force else hard_deadline(budget,'the notice index')):
            r=get(URL);r.raise_for_status(); page=r.text; listed=links(page)
    except (requests.RequestException,ValueError) as e:
        write_events(SOURCE_ID,[],ok=False,error=error_text(e),path=out);return 1
    except DocumentTimeout as e:
        write_events(SOURCE_ID,[],ok=False,error=error_detail(e),path=out);return 1
    except Stopped:
        # stopped before the index was read: the held records are written, partial, with the saved notices now due
        stopped='The run was stopped by a signal';listed=None
    registry=load_outfall_registry()
    # New notices first (within the run budget), then the weekly rechecks that are due, oldest first and only a few
    # per run, so a week's rechecks are spread over the hourly runs instead of falling due together.
    new,due=[],[]
    for url,info in (listed or {}).items():
        ident=document_id(url);old=held.get(ident);attempt=attempts.get(ident,{})
        if not force and attempt.get('next_retry_at') and at < datetime.fromisoformat(attempt['next_retry_at']):
            continue
        # never read (no form held, no confirmed scan; perhaps a failed try): read like a new notice, within the
        # run's budget, not in the few seconds of weekly rechecks
        if not force and not old and not attempt.get('scanned'):
            new.append((url,info));continue
        if old and not force and not attempt and (at-
                 datetime.fromisoformat(old['fetched_at'].replace('Z','+00:00'))).total_seconds()<7*86400: continue
        due.append((attempt.get('next_retry_at') or (old or {}).get('fetched_at') or '',url,info))
    still=[];cut=[];rechecked=0
    queue=[(url,info,True) for url,info in new]+[(url,info,False) for _,url,info in sorted(due,key=lambda d:d[0])]
    for i,(url,info,fresh) in enumerate(queue):
        spent=clock()-started;left=budget-spent
        if not force and fresh and left<=0:
            still.append(url);continue
        if not force and not fresh and (rechecked>=REVISITS_PER_RUN or spent>=REVISIT_BUDGET_S or left<=0):
            continue
        rechecked+=not fresh
        ident=document_id(url);old=held.get(ident);attempt=attempts.get(ident,{});digest=None;doc=None
        retry=(at+timedelta(days=7)).isoformat()
        try:
            # the run's budget bounds the request and the read of a notice already started, not only its start
            with (nullcontext() if force else hard_deadline(left,'reading the notice')):
                r=get(url);r.raise_for_status();content=r.content;digest=hashlib.sha256(content).hexdigest()
                unchanged=(not force and digest==attempt.get('sha256') and
                           (attempt.get('scanned') or (old and not attempt.get('error'))))
                if not unchanged:
                    save_raw(SOURCE_ID,content,ident+'.pdf')    # kept even when the form cannot be read
                    doc=form(content,info,url,now)
                    records([doc],registry) # validate before replacing saved evidence
            if unchanged:
                # the same bytes as the last read: nothing to parse again; a failed recheck before it is over
                attempts[ident]={**{k:v for k,v in attempt.items() if k not in ('error','recheck_error','recheck_failed_at')},
                                 'checked_at':now,'next_retry_at':retry}
            else:
                if old and old.get('rows')!=doc['rows']:
                    state.setdefault('revisions',{}).setdefault(ident,[]).append(old)
                held[ident]=merge_notice(old,doc)
                attempts[ident]={'attempted_at':now,'next_retry_at':retry,'sha256':digest}
        except Stopped:
            stopped='The run was stopped by a signal'
            still+=[u for u,_,f in queue[i:] if f]
            break
        except DocumentTimeout:
            # not read in this run's time: a new notice is read first next run, a recheck stays due; either way the
            # run is partial
            (still if fresh else cut).append(url)
        except ScannedNotice:
            attempts[ident]={'attempted_at':now,'next_retry_at':retry,'sha256':digest,'scanned':True,
                             'url':url,'notice':info}
        except (requests.RequestException,ValueError,OSError,PyPdfError) as e:
            errors[url]=error_text(e)
            if isinstance(e,requests.RequestException) and digest is None:
                retry=(at+timedelta(days=1)).isoformat()    # not fetched: tried again the next day, not in a week
            if attempt.get('scanned'):
                # a failed recheck is not a correction: the confirmed scan (its notice, digest and time) stands, and
                # the failure is kept beside it until a recheck succeeds
                attempts[ident]={**attempt,'recheck_error':errors[url],'recheck_failed_at':now,'next_retry_at':retry}
            else:
                attempts[ident]={'attempted_at':now,'next_retry_at':retry,
                                 'error':errors[url],'url':url,'notice':info,**({'sha256':digest} if digest else {})}
        try:
            with stop_held():       # the checkpoint finishes; a stop during it is raised once it is written
                write_json(state_path,state)
        except Stopped:
            stopped='The run was stopped by a signal'
            still+=[u for u,_,f in queue[i+1:] if f]
            break
    try:
        with stop_held():      # the events file is written whole; a stop during it comes after
            # Deferred failures remain visible even if a partial index omits their links.
            for attempt in attempts.values():
                if attempt.get('error') or attempt.get('recheck_error'):
                    errors.setdefault(attempt['url'],attempt.get('error') or attempt['recheck_error'])
            write_json(state_path,state)
            recs=records(list(held.values()),registry)
            scans=scanned_notices(attempts)
            scanned_ids={document_id(n['url']) for n in scans}
            readable_days={n['notice_day'] for n in held.values()}
            by_day=defaultdict(list)
            for n in scans:
                by_day[n['notice_day']].append(n)
            for rec in recs:
                if rec['raw']['notice_day'] in by_day:
                    rec['raw']['unread_notices']=copy.deepcopy(by_day[rec['raw']['notice_day']])
            recs+=[listing_record(day,notices) for day,notices in sorted(by_day.items()) if day not in readable_days]
            current={r['event_id']:r for r in recs}
            previous_by_id={r['event_id']:r for r in previous.get('records',[])}
            for url,why in errors.items():
                ident=document_id(url)
                if ident in held or ident in scanned_ids: continue     # read before, or a confirmed scan
                unknown=event(source_id=SOURCE_ID,source_record_id='document:'+ident,
                              event_type='unknown',status='unknown',npdes_permit=PERMIT,
                              discharger_name='City of Lima',authority='City of Lima',source_url=url,
                              fetched_at=attempts[ident]['attempted_at'],parse_error=why,
                              raw={'state':'OH','notice_label':attempts[ident]['notice'],
                                  'notice_note':'We could not read the form. Its index date is not used as a discharge date.'})
                current[unknown['event_id']]=previous_by_id.get(unknown['event_id'],unknown)
            for old in previous.get('records',[]):
                rid=old['source_record_id']
                # a read-failure placeholder ends when its document is read or found to be a scan
                if rid.startswith('document:') and (document_id(old['source_url']) in held or
                                                    document_id(old['source_url']) in scanned_ids): continue
                # a scanned notice's day record ends when a paired form of the same notice is read
                if rid.endswith(':listing') and (old.get('raw') or {}).get('notice_day') in readable_days: continue
                current.setdefault(old['event_id'],old)
            listed_scans=[{k:n[k] for k in ('url','notice_day','kind','label')} for n in scans]
            if listed is None:      # the index was not read: count the saved notices now due
                still=[a.get('url') for a in attempts.values() if a.get('next_retry_at') and
                       datetime.fromisoformat(a['next_retry_at'])<=at]
            meta={'registry_ids':[SOURCE_ID],'url':URL,'listed':len(listed) if listed is not None else None,
                  'index_read':listed is not None,'not_read_in_time':len(cut),'notices_held':len(held),'errors':errors,
                  'scanned_notices':listed_scans,'still_to_read':len(still),
                  'barriers':[{'barrier':SCANNED,'documents':len(scans),
                               'note':(f"{_plural(len(scans),'notice')} on the city's CSO activity page "
                                       f"{'is a scanned image' if len(scans)==1 else 'are scanned images'} with no text "
                                       "layer, so we cannot read the outfalls, times or volumes. We list each one; where the "
                                       "paired notice for the same day is readable, that day's records carry the overflow.")}]
                             if scans else [],
                  'annual_reports':'Annual reports are separate historical summaries; this feed reads paired event notices.'}
            parts=[]
            if still: parts.append(f"{_plural(len(still),'notice')} still to read; the next run resumes")
            if cut: parts.append(f"{_plural(len(cut),'notice')} not read within the run's time; the next run tries again")
            if errors: parts.append('Some Lima notices could not be read')
            if stopped: parts.append(stopped)
            write_events(SOURCE_ID,list(current.values()),ok=not parts,partial=bool(parts),
                         error='; '.join(parts) or None,meta=meta,path=out)
            print(f'{SOURCE_ID}: {len(current)} records; {len(scans)} scanned notices listed; {len(errors)} read errors; '
                  f'{len(still)} still to read ({clock()-started:.0f} s)',flush=True)
    except Stopped:
        pass                    # the stop came while writing; what was read is written
    return int(bool(parts))


def main(argv=None):
    p=argparse.ArgumentParser();p.add_argument('--out');p.add_argument('--force',action='store_true');a=p.parse_args(argv)
    out=Path(a.out) if a.out else None
    stop_on_term()      # the feed cap's SIGTERM: write what is held, partial, before the KILL
    return run(out,out.with_suffix('.state.json') if out else STATE,force=a.force)


if __name__ == '__main__': raise SystemExit(main())
