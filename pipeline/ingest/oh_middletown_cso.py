"""Middletown's undated overflow-level display, observed without invented event times.

The overflow level persists for a minimum of 72 hours after initiation. It is not
an ongoing-discharge flag and supplies no start/end, volume, cause or outfall.
Keep one unknown-status observation per level change, with observation bounds in
raw, never in discharge times. A first red sighting cannot date a new overflow.
Use the image's identity as explained by the page's own legend, never image color
inference. Outages and missing/unrecognized displays preserve previous evidence.
"""
from __future__ import annotations

import argparse
import copy
import re
from html import unescape
from pathlib import Path

import requests
from common import (BUILD_DIR, HEADERS, event, error_text, http_get, now_iso, read_json,
                    save_raw, write_events, write_json)

SOURCE_ID='oh-middletown-overflow-notifications'
URL='https://www.cityofmiddletown.org/485/Overflow-Notifications'
PERMIT='OH0026522'
STATE=BUILD_DIR/'oh-middletown-cso-state.json'


def level(page):
    if 'Overflow Notifications' not in page: raise ValueError('Middletown overflow page not recognized')
    legends={}
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>',page,re.I|re.S):
        img=re.search(r'<img\b[^>]*src=["\']([^"\']+)',row,re.I)
        text=' '.join(unescape(re.sub('<[^>]+>',' ',row)).split())
        if not img: continue
        for label,key in [('No Overflow Level','no_overflow'),('Pre-Overflow Level','pre_overflow'),('Overflow Level','overflow')]:
            if text.startswith(label): legends[unescape(img[1])]=key;break
    if set(legends.values())!={'no_overflow','pre_overflow','overflow'}:
        raise ValueError('Middletown overflow legend changed')
    current=re.search(r'<h[1-6]\b[^>]*>\s*Current Overflow Level\s*</h[1-6]>(.{0,1500})',page,re.I|re.S)
    img=re.search(r'<img\b[^>]*src=["\']([^"\']+)',current[1],re.I) if current else None
    key=legends.get(unescape(img[1])) if img else None
    if key is None: raise ValueError('Middletown current level image not recognized')
    return key,unescape(img[1])


def observe(state,page,now):
    value,image=level(page)
    rows=state.setdefault('records',[])
    last=rows[-1] if rows else None
    if last and last['raw']['level']==value:
        last['raw']['last_observed_at']=now
        last['fetched_at']=now
    else:
        rows.append(event(source_id=SOURCE_ID,source_record_id=now,event_type='unknown',status='unknown',
            discharger_name='City of Middletown',npdes_permit=PERMIT,authority='City of Middletown',
            source_url=URL,fetched_at=now,
            raw={'state':'OH','level':value,'image':image,'source_html':page,
                 'first_observed_at':now,'last_observed_at':now,
                 'previous_observation':{'level':last['raw']['level'],'at':last['raw']['last_observed_at']} if last else None,
                 'status_note':'The city gives an overflow level without a date or outfall. The overflow and pre-overflow levels remain for at least 72 hours. Our observation does not date a discharge or its end.'}))
    return copy.deepcopy(rows)


def run(out=None,state_path=STATE,now=None,*,get=None):
    now=now or now_iso();get=get or (lambda u:http_get(u,source_id=SOURCE_ID,headers=HEADERS,timeout=(20,90)))
    state=read_json(state_path,{}) or {}
    try:
        response=get(URL);response.raise_for_status()
        rows=observe(state,response.text,now)
    except (requests.RequestException,ValueError) as e:
        write_events(SOURCE_ID,[],ok=False,error=error_text(e),path=out);return 1
    save_raw(SOURCE_ID,response.content,'html');write_json(state_path,state)
    write_events(SOURCE_ID,rows,path=out,meta={'registry_ids':[SOURCE_ID],'url':URL,
        'current_level':rows[-1]['raw']['level'],'dated_discharge_count':0,
        'limitation':'The city publishes an undated level, not individual dated outfall reports.'})
    return 0


def main(argv=None):
    p=argparse.ArgumentParser();p.add_argument('--out');a=p.parse_args(argv)
    out=Path(a.out) if a.out else None
    return run(out,out.with_suffix('.state.json') if out else STATE)


if __name__ == '__main__':raise SystemExit(main())
