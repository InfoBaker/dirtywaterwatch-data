"""USIBWC public transboundary-flow releases and PDFs, 2024 onward.

The WordPress media index supplies dated documents; its posts supply publication
links and any post text. Free-form releases are interpreted by reviewed excerpts
in research/ca/ibwc-notice-evidence.json. Every excerpt must still occur in the
live document. An unfamiliar release stays as an unknown review record. Changed
wording on a known event flags its saved facts for review without erasing them.
Reviewed withdrawals are explicit; omitted facts survive partial reads.
Daily updates and replacement uploads merge by the documented event key. Raw
public text and contact blocks are retained; requested removals use build.redact.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta
import html
import io
from pathlib import Path
import re
import sys
import time
from urllib.parse import urljoin, urlparse, parse_qsl, urlencode, urlunparse

import requests

from common import (BUILD_DIR, EVENTS_DIR, HEADERS, ROOT, error_detail, error_text, event,
                    now_iso, read_json, save_raw, write_events, write_json)
from ingest import ca_sd_tijuana_table as T

SOURCE_ID='ca-ibwc-transboundary-notices'
BASE='https://www.ibwc.gov'
MEDIA_URL=BASE+'/wp-json/wp/v2/media?search=flow&per_page=100&after=2024-01-01T00:00:00'
POSTS_URL=BASE+'/wp-json/wp/v2/posts?search=flow&per_page=100&after=2024-01-01T00:00:00'
EVIDENCE=ROOT/'research/ca/ibwc-notice-evidence.json'
STATE_FILE=BUILD_DIR/'ca-ibwc-notices-state.json'


def evidence():return read_json(EVIDENCE,{})


def norm(value):
    value=html.unescape(value).replace('’',"'").replace('“','"').replace('”','"')
    return re.sub(r'\s+',' ',value).replace(' -','-').replace('- ','-').strip().casefold()


def stamp(value):
    return value+'Z' if value and not value.endswith('Z') else value or None


def document_url(value):
    """Cache-busting parameters are not document identity or a new citation."""
    u = urlparse(urljoin(BASE, value))
    transient = {'t', 'v', 'ts', '_', 'cb', 'cache', 'cachebuster', 'timestamp', 'ver', 'version'}
    query = urlencode([(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True)
                       if k.casefold() not in transient])
    return urlunparse(u._replace(query=query, fragment=''))


def parse(document,text,fetched_at,placed=None):
    ident=str(document['id']);spec=evidence().get(ident)
    url=document_url(document.get('source_url') or document.get('link') or '')
    raw={'state':'CA','time_zone':T.TZ,'document_text':text,'wordpress_id':ident,
         'upload_at':stamp(document.get('date_gmt')),'document_modified_at':stamp(document.get('modified_gmt')),
         'post_id':document.get('post'),'post_url':document.get('_post_url'),
         'document_fetched_at':document.get('_document_fetched_at') or fetched_at,
         'post_text':document.get('_post_text'),'_placement':'named_water_only'}
    if not spec or not all(norm(quote) in norm(text) for quote in spec['evidence']):
        keys = [a['key'] for a in (spec or {}).get('events', [])] or [f'notice-{ident}']
        return [event(source_id=SOURCE_ID,source_record_id=key,source_url=url,
            fetched_at=fetched_at,authority=T.DISCHARGER_NAME,raw=deepcopy(raw),
            published_at=(spec or {}).get('release_date'),
            source_updated_at=stamp(document.get('modified_gmt')),
            parse_error='This notice needs review: its event wording is new or has changed.') for key in keys]
    placed=T.valley_waters() if placed is None else placed
    records=[]
    for facts in spec['events']:
        a=deepcopy(facts);key=a.pop('key');water=a.pop('waterbody_text')
        withdrawn=a.pop('withdrawn_fields', [])
        details={**raw,'evidence':spec['evidence'],'review_note':spec['review_note'],
                 'release_date':spec['release_date'],'reached_water':True,
                 '_withdrawn_fields':withdrawn}
        for k in ('cause','rate','duration_text','volume_qualifier','episodes','caloes_control_number',
                  'last_episode_day','notes','placement_note','volume_lower_bound_gal'):
            if k in a:details[k]=a.pop(k)
        if details.get('rate') and not a.get('volume_text'):a['volume_text']=details['rate']
        facility=a.pop('facility',False)
        slugs=list((placed.get(water) or {}).get('slugs') or [])
        match='name' if slugs else 'none'
        if water=='ocean':
            slugs=['pacific-ocean-ca'];match='inferred'
            details['_water_basis']=details['placement_note']
            details['_placement_determined_by']='DirtyWaterWatch'
            details['_placement_source_url']=T.PAGE_URL
        if a.get('ended_at'):details['ended_at_precision']='day' if len(a['ended_at'])==10 else 'minute'
        details['_time_basis']='Event dates and clocks are from the release in Pacific time; upload and fetch times are separate.'
        records.append(event(source_id=SOURCE_ID,source_record_id=key,source_url=url,fetched_at=fetched_at,
            event_type=a.pop('event_type','sso'),status='ended' if a.get('ended_at') else 'unknown',
            authority=T.DISCHARGER_NAME,published_at=spec['release_date'],source_updated_at=stamp(document.get('modified_gmt')),
            discharger_id=T.DISCHARGER_ID if facility else None,discharger_name=T.DISCHARGER_NAME if facility else None,
            npdes_permit=T.PERMIT if facility else None,waterbody_text=water,water_slugs=slugs,water_match=match,
            estimate_flag='estimated',material='wastewater',raw=details,**a))
    return records


def notice_for(r):
    return {'source_url': document_url(r['source_url']),
            'published_at': r.get('published_at'), 'source_updated_at': r.get('source_updated_at'),
            'document_text': r['raw'].get('document_text'), 'evidence': r['raw'].get('evidence'),
            'wordpress_id': r['raw']['wordpress_id']}


def version(notice):
    # Publication and source revision clocks, never the time we happened to read it.
    return (notice.get('published_at') or '', notice.get('source_updated_at') or '')


def merge(parsed,previous):
    """Merge only same-event statements; omissions and degraded reads retain facts.

    A reviewed non-null field replaces that field. A reviewed withdrawn_fields
    entry clears it explicitly. Each field keeps the winning statement's citation
    and source clock, so reading an older document cannot undo a correction.
    """
    out={r['event_id']:deepcopy(r) for r in previous}
    for r in sorted(parsed, key=lambda r: version(notice_for(r))):
        key=r['event_id']; old=out.get(key); notice=notice_for(r)
        if r.get('parse_error'):
            if old:
                pending=old['raw'].setdefault('pending_notices', [])
                if notice not in pending:pending.append(notice)
                old['parse_error']=r['parse_error']
            else:out[key]=deepcopy(r)
            continue
        if not old or old.get('event_type') == 'unknown':
            old=deepcopy(r); out[key]=old
            old['raw']['notices']=[]
        notices=old['raw'].setdefault('notices', [])
        # Older saved records predate field provenance: conservatively give their
        # facts the newest accepted source clock, not the oldest publication date.
        baseline=max(notices or [notice_for(old)], key=version)
        sources=old['raw'].setdefault('_field_sources', {})
        withdrawn=set(r['raw'].get('_withdrawn_fields') or [])
        for k,v in r.items():
            if k in {'raw','published_at','parse_error'}:continue
            if (v is not None or k in withdrawn) and version(notice)>=version(sources.get(k,baseline)):
                old[k]=deepcopy(v)
                sources[k]={k:notice[k] for k in ('source_url','published_at','source_updated_at','wordpress_id')}
        # Raw facts use the same field-level ordering and explicit withdrawals.
        for k,v in r['raw'].items():
            if k in {'notices','_field_sources','pending_notices'}:continue
            field='raw.'+k
            if (v is not None or field in withdrawn) and version(notice)>=version(sources.get(field,baseline)):
                old['raw'][k]=deepcopy(v)
                sources[field]={k:notice[k] for k in ('source_url','published_at','source_updated_at','wordpress_id')}
        if notice not in notices:notices.append(notice)
        old['published_at']=min(x for x in (old.get('published_at'),r.get('published_at')) if x)
        pending=[n for n in old['raw'].get('pending_notices', [])
                 if n['wordpress_id']!=notice['wordpress_id'] or version(n)>version(notice)]
        if pending:old['raw']['pending_notices']=pending
        else:
            old['raw'].pop('pending_notices',None);old['parse_error']=None
        old['status']='ended' if old.get('ended_at') else 'unknown'
        if not old.get('ended_at'):old['raw'].pop('ended_at_precision',None)
        out.pop(f'{SOURCE_ID}:notice-{r["raw"]["wordpress_id"]}',None)
    return sorted(out.values(),key=lambda r:r['event_id'])


def listing(get,url):
    result=[];page=1
    while True:
        response=get(url+f'&page={page}');response.raise_for_status();rows=response.json()
        if not isinstance(rows,list):raise ValueError('WordPress listing is not a list')
        result.extend(rows)
        pages=int(response.headers.get('X-WP-TotalPages') or (page+1 if len(rows)==100 else page))
        if page>=pages:break
        page+=1;time.sleep(2)
        if page>100:raise ValueError('WordPress pagination exceeds the review limit')
    return result


def pdf_text(content):
    from pypdf import PdfReader
    if not content.startswith(b'%PDF'):raise ValueError('notice did not return a PDF')
    text='\n'.join(p.extract_text() or '' for p in PdfReader(io.BytesIO(content)).pages)
    if not text.strip():raise ValueError('notice PDF has no readable text layer')
    return text


def run(out=None,state_path=STATE_FILE,get=None,now=None,media=None,pdf_dir=None,posts=None,force=False):
    now=now or now_iso();out=out or EVENTS_DIR/f'{SOURCE_ID}.json'
    old=read_json(out,{}) or {};state=read_json(state_path,{}) or {};cached=state.get('documents',{})
    failures=state.get('failures',{})
    get=get or (lambda url:requests.get(url,headers=HEADERS,timeout=(20,90)))
    try:
        if media is None:
            checked=state.get('checked_at')
            if not force and checked and datetime.fromisoformat(now.replace('Z','+00:00'))-datetime.fromisoformat(checked.replace('Z','+00:00'))<timedelta(hours=24):return int(not old.get('ok',True))
            media=listing(get,MEDIA_URL);time.sleep(2);posts=listing(get,POSTS_URL)
        if not media:raise ValueError('empty IBWC media listing')
        post_by_id={p['id']:p for p in posts or []}
        documents=[d for d in media if (d.get('date') or '')>='2024' and urlparse(d.get('source_url','')).path.lower().endswith('.pdf')]
        if not documents:raise ValueError('no notice PDFs in IBWC listing')
    except Exception as exc:
        write_json(state_path, {**state, 'checked_at':now, 'listing_error':error_text(exc)})
        write_events(SOURCE_ID,[],ok=False,error=error_text(exc),path=out)
        print(f'{SOURCE_ID}: FAILED {error_detail(exc)}',file=sys.stderr);return 1
    errors=[];parsed=[];excluded=[];placed=T.valley_waters()
    for doc in documents:
        ident=str(doc['id']);url=document_url(doc['source_url']);held=cached.get(ident,{})
        if urlparse(url).hostname not in {'www.ibwc.gov','ibwc.gov'}:
            errors.append(f'notice {ident}: unexpected document host');continue
        post=post_by_id.get(doc.get('post'))
        if post:doc={**doc,'_post_url':post.get('link'),'_post_text':post.get('content',{}).get('rendered')}
        failure=failures.get(ident,{})
        if not force and not pdf_dir and failure.get('retry_at','')>now:
            errors.append(f'notice {ident}: {failure["error"]}')
            if held:parsed.extend(parse(held['document'],held['text'],held['fetched_at'],placed))
            continue
        try:
            pdf_fetched_at=now
            recent=held.get('fetched_at') and datetime.fromisoformat(now.replace('Z','+00:00'))-datetime.fromisoformat(held['fetched_at'].replace('Z','+00:00'))<timedelta(days=7)
            if pdf_dir:
                text=pdf_text((Path(pdf_dir)/f'ibwc-{ident}.pdf').read_bytes())
            elif held and held.get('modified_gmt')==doc.get('modified_gmt') and recent and not force:
                text=held['text'];pdf_fetched_at=held['fetched_at']
            else:
                response=get(url);response.raise_for_status();text=pdf_text(response.content)
                save_raw(SOURCE_ID,response.content,'pdf');time.sleep(2)
            doc={**doc,'_document_fetched_at':pdf_fetched_at}
            cached[ident]={'document':doc,'text':text,'modified_gmt':doc.get('modified_gmt'),'fetched_at':pdf_fetched_at}
            failures.pop(ident,None)
            rows=parse(doc,text,now,placed)
            if not rows:excluded.append({'id':ident,'source_url':url,'reason':evidence()[ident]['review_note']})
            for row in rows:
                if row.get('parse_error'):errors.append(f'notice {ident}: event wording needs review')
            parsed.extend(rows)
        except Exception as exc:
            message=error_text(exc)
            failures[ident]={'error':message,'attempted_at':now,
                'retry_at':(datetime.fromisoformat(now.replace('Z','+00:00'))+timedelta(days=7)).isoformat().replace('+00:00','Z')}
            errors.append(f'notice {ident}: {message}')
            if held:parsed.extend(parse(held['document'],held['text'],held['fetched_at'],placed))
    # A document disappearing from the index must not erase its report or its
    # earlier facts when a currently listed update omits them.
    listed={str(d['id']) for d in documents}
    for ident,held in cached.items():
        if ident not in listed:parsed.extend(parse(held['document'],held['text'],held['fetched_at'],placed))
    records=merge(parsed,old.get('records',[]))
    from build.redact import redact_events
    records=redact_events(records)
    meta={'registry_ids':[SOURCE_ID],'documents':len(documents),'excluded_documents':excluded,
          'by_year':dict(sorted(Counter((r.get('started_at') or r.get('published_at') or 'unknown')[:4] for r in records if not r.get('parse_error')).items())),
          'unparsed':sum(bool(r.get('parse_error')) for r in records),'statewide':False}
    write_events(SOURCE_ID,records,ok=not errors,partial=bool(errors),error='; '.join(errors) or None,meta=meta,path=out)
    write_json(state_path,{'documents':cached,'failures':failures,'checked_at':now})
    print(f'{SOURCE_ID}: {len(records)} event records, {len(documents)} PDFs, {len(errors)} review/read errors')
    return int(bool(errors))


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__.splitlines()[0]);ap.add_argument('--media-file');ap.add_argument('--posts-file')
    ap.add_argument('--pdf-dir',type=Path);ap.add_argument('--out',type=Path);ap.add_argument('--state',type=Path,default=STATE_FILE)
    ap.add_argument('--force',action='store_true');a=ap.parse_args(argv)
    return run(out=a.out,state_path=a.state,media=read_json(Path(a.media_file),[]) if a.media_file else None,
               posts=read_json(Path(a.posts_file),[]) if a.posts_file else None,pdf_dir=a.pdf_dir,force=a.force)

if __name__ == '__main__':sys.exit(main())
