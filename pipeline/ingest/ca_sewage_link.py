"""Post-feed links for private laterals and IBWC, preserving fetch health.

Uses the existing CIWQS/Cal OES linker for control and cited spill IDs. A private
lateral needs the same CIWQS ID and local start day, or the historical CIWQS
linker's exact minute/WDID/point/volume evidence. IBWC notices need a unique Board
row agreeing on named canyon, date and total, including explicitly listed episodes.
Continuous river summaries are related context, never identified with a new pulse
merely because it falls somewhere in the summary's multi-year interval.
"""
from collections import defaultdict
from pathlib import Path
import argparse
from common import EVENTS_DIR, read_json, write_json
from ingest import ca_caloes as O
from ingest import ca_ibwc_notices as I
from ingest import ca_sd_tijuana_table as T
from ingest import ca_swrcb_private_laterals as L
from ingest import ca_swrcb_ciwqs_sso_2006 as H

MARKER='ca_sewage_link'


def clear(record):
    raw=record.setdefault('raw',{})
    if raw.pop('_sewage_linker',None)==MARKER:
        record['duplicate_of']=None
        for k in ('_duplicate_basis','copy_of','_duplicate_candidates','_episode_volume_comparison'):
            raw.pop(k,None)


def set_link(record,target,basis):
    record['duplicate_of']=target.get('duplicate_of') or target['event_id']
    record['raw'].update(_sewage_linker=MARKER,_duplicate_basis=basis,
        copy_of={'event_id':record['duplicate_of'],'source_url':target.get('source_url'),'basis':basis})


def link_laterals(records,targets):
    by_id=defaultdict(list);by_wdid=defaultdict(list)
    for t in targets:
        raw=t.get('raw') or {};sid=str(raw.get('spill_id') or raw.get('spill_event_id') or t.get('source_record_id') or '')
        by_id[sid].append(t)
        if raw.get('wdid'):by_wdid[raw['wdid']].append(t)
    for r in records:
        clear(r)
        if r.get('duplicate_of'):continue
        raw=r.get('raw') or {};sid=str(raw.get('spill_id') or r.get('source_record_id') or '')
        start=r.get('started_at');matches={}
        if not start:continue
        for t in by_id[sid]+by_wdid.get(raw.get('wdid'),[]):
            if t['event_id']==r['event_id'] or not t.get('started_at'):continue
            tw=(t.get('raw') or {}).get('wdid')
            if raw.get('wdid') and tw and raw['wdid']!=tw:continue
            tsid=str((t.get('raw') or {}).get('spill_id') or (t.get('raw') or {}).get('spill_event_id') or t.get('source_record_id'))
            if sid==tsid and start[:10]==t['started_at'][:10]:
                matches[t.get('duplicate_of') or t['event_id']]=(t,'The same CIWQS spill ID and Pacific start date.')
            elif raw.get('wdid') and tw:
                relation=H.relation({**r,'npdes_permit':raw['wdid']},{**t,'npdes_permit':tw})
                if relation and relation[0]=='copy':matches[t.get('duplicate_of') or t['event_id']]=(t,relation[1])
        if len(matches)==1:
            target,basis=next(iter(matches.values()));set_link(r,target,basis)
        elif matches:r['raw'].update(_sewage_linker=MARKER,_duplicate_candidates=sorted(matches))


def link_ibwc(records,board):
    for r in records:
        clear(r)
        raw=r.setdefault('raw',{});raw.pop('related_river_summaries',None)
        if r.get('duplicate_of') or r.get('event_type')=='unknown':continue
        start=r.get('started_at');water=r.get('waterbody_text');matches=[]
        if not start:continue
        for t in board:
            if t.get('waterbody_text')!=water:continue
            traw=t.get('raw') or {}
            if 'river_transboundary_flow' in traw.get('event_kinds',[]):
                raw.setdefault('related_river_summaries',[]).append({'event_id':t['event_id'],'source_url':t.get('source_url'),
                    'basis':'The Board summarizes intermittent river flows over a longer period; it does not identify this pulse separately.'})
                continue
            if (t.get('started_at') or '')[:10]!=start[:10]:continue
            volume=r.get('volume_gal');episodes=raw.get('episodes') or []
            if episodes and all(e.get('volume_gal') is not None for e in episodes):
                volume=sum(e['volume_gal'] for e in episodes)
                if (t.get('ended_at') or '')[:10]!=raw.get('last_episode_day'):continue
            if volume is None or volume!=t.get('volume_gal'):continue
            matches.append(t)
        if len(matches)==1:
            set_link(r,matches[0],'The Board names the same canyon, start date and discharge volume; the notice retains its own timing and episode details.')
            if raw.get('episodes'):
                raw['_episode_volume_comparison']={'determined_by':'DirtyWaterWatch','formula':'sum of reported episode gallons',
                    'inputs':[e['volume_gal'] for e in raw['episodes']],
                    'result_gal':sum(e['volume_gal'] for e in raw['episodes']),
                    'basis':'Our calculation is used only to compare the Board total; it is not a reported total in this notice.'}
        elif matches:raw.update(_sewage_linker=MARKER,_duplicate_candidates=sorted(t['event_id'] for t in matches))


def link_ibwc_controls(records,notices):
    by_control=defaultdict(dict)
    for notice in notices:
        raw=notice.get('raw') or {}
        for control in (raw.get('caloes_control_number') or '').split(';'):
            if control.strip():by_control[control.strip()][notice.get('duplicate_of') or notice['event_id']]=notice
    for r in records:
        # CIWQS control links take precedence. Do not overwrite another linker's evidence.
        clear(r)
        if r.get('duplicate_of'):continue
        matches=by_control.get(r.get('source_record_id'),{})
        if len(matches)==1:set_link(r,next(iter(matches.values())),'The same Cal OES control number is stated in the IBWC release.')


def run(events_dir=EVENTS_DIR):
    sources=[*O.CIWQS_SOURCES,I.SOURCE_ID,T.SOURCE_ID,O.SOURCE_ID]
    docs={s:read_json(Path(events_dir)/f'{s}.json',{}) or {} for s in sources}
    records=lambda s:docs[s].get('records',[])
    current=records(L.CURRENT);history=records(L.HISTORY)
    public=records('ca-swrcb-ciwqs-spills-flatfile')+records('ca-swrcb-ciwqs-sso-2006-order')
    link_laterals(current,public);link_laterals(history,public+current)
    link_ibwc(records(I.SOURCE_ID),records(T.SOURCE_ID))
    targets=public+current+history
    if targets:
        for record in records(O.SOURCE_ID):clear(record)
        O.link_ciwqs(records(O.SOURCE_ID),targets)
    link_ibwc_controls(records(O.SOURCE_ID),records(I.SOURCE_ID))
    count=0
    for source in [L.CURRENT,L.HISTORY,I.SOURCE_ID,O.SOURCE_ID]:
        doc=docs[source]
        if not doc:continue
        n=sum(bool(r.get('duplicate_of')) for r in doc.get('records',[]));count+=n
        doc.setdefault('meta',{})['sewage_links']=n
        # Preserve ok, fetched_at and last_ok_at, including during an outage.
        write_json(Path(events_dir)/f'{source}.json',doc)
    print(f'California sewage links: {count} linked records')
    return 0


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__.splitlines()[0]);ap.add_argument('--events-dir',type=Path,default=EVENTS_DIR)
    return run(ap.parse_args(argv).events_dir)

if __name__ == '__main__':raise SystemExit(main())
