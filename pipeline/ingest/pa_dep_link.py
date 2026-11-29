"""Refresh PA DEP links after EPA and operator readers (not a feed).

We count compatible violation citations from one inspection/facility/date as one
occurrence. Cross-source links additionally require permit, local violation day,
compatible overflow category and no contradictory closure or location. Ambiguous
multiple inspections remain separate. Monthly values are never linked to a dated
incident merely because it falls within that month.
"""
from collections import Counter, defaultdict
from common import EVENTS_DIR, read_json, write_json
from ingest.pa_echo_violations import compatible_location, local_day, LOCAL_SOURCES

SOURCE_ID='pa-dep-wms-violations'


def targets():
    return [r for sid in ('pa-echo-violations',*LOCAL_SOURCES)
            for r in (read_json(EVENTS_DIR/f'{sid}.json',{}) or {}).get('records',[])]


def category(record):
    if record.get('source_id')==SOURCE_ID:
        return {'92A.47(C)':'sso','92A.41(A)13B':'bypass','CSL201':'unpermitted',
                '92A.1(B)':'unpermitted'}.get(record['raw']['row']['VIOLATION_TYPE'])
    if record.get('source_id')=='pa-echo-violations':
        return {'F024S':'sso','A0020':'sso','F036S':'bypass','A0011':'bypass',
                'D0011':'unpermitted'}.get((record.get('raw') or {}).get('row',{}).get('VIOLATION_CODE'))
    return record.get('event_type')


def root(record, by_id):
    seen=set()
    while record.get('duplicate_of'):
        if record['event_id'] in seen or record['duplicate_of'] not in by_id:
            return None
        seen.add(record['event_id'])
        record=by_id[record['duplicate_of']]
    return record


def link_records(records, others):
    by_id={r['event_id']:r for r in others}
    groups=defaultdict(list)
    for r in records:
        r['duplicate_of']=None
        for key in ('_other_source_record','_duplicate_basis','possible_matches','count_basis'):
            r['raw'].pop(key,None)
        if r['raw'].get('_withdrawn_by_correction'):
            continue
        row=r['raw']['row']
        # Without an inspection and facility we cannot join separate state citations.
        identity=(row.get('PRMRY_FAC_ID') or row.get('SITE_ID'))
        key=(r.get('npdes_permit'),identity,row.get('INSPECTION_ID'),local_day(r.get('started_at')))
        if not identity or not key[2] or not key[3]:
            key=(r['event_id'],)
        groups[key].append(r)
    plans=[]
    for group in groups.values():
        # Different explicit discharge types from one inspection stay separate.
        types={category(r) for r in group}-{'unpermitted'}
        closures={r['raw'].get('source_end_date') for r in group} - {None, ''}
        parts=[[r] for r in group] if len(types)>1 or len(closures)>1 else [group]
        for part in parts:
            part.sort(key=lambda r:(category(r)=='unpermitted',r['source_record_id']))
            primary=part[0]
            candidates=[r for r in others if primary.get('npdes_permit')
                        and r.get('npdes_permit')==primary['npdes_permit']
                        and local_day(r.get('started_at'))==local_day(primary.get('started_at'))
                        and primary.get('started_at')]
            confirmed=[]
            for target in candidates:
                if target.get('source_id') not in ('pa-echo-violations',*LOCAL_SOURCES):
                    continue
                if target.get('time_precision') in ('poll','bound','month','year'):
                    continue
                if not any(category(r)==category(target) for r in part):
                    continue
                if not all(compatible_location(r,target) for r in part):
                    continue
                b=(target.get('raw') or {}).get('source_end_date')
                if any(r['raw'].get('source_end_date') and b and r['raw']['source_end_date']!=b for r in part):
                    continue
                resolved=root(target,by_id)
                if resolved:
                    confirmed.append((target,resolved))
            roots={r['event_id'] for _,r in confirmed}
            chosen=sorted(confirmed,key=lambda pair:pair[0]['event_id'])[0] if len(roots)==1 else None
            plans.append((part,candidates,chosen))
    uses=Counter(choice[1]['event_id'] for _,_,choice in plans if choice)
    for part,candidates,choice in plans:
        primary=part[0]
        if choice and uses[choice[1]['event_id']]==1:
            direct,target=choice
            primary['duplicate_of']=target['event_id']
            primary['raw']['_other_source_record']=direct['event_id']
            primary['raw']['_duplicate_basis']=(
                'We link compatible regulatory records by permit, local violation date and discharge category, '
                'with no conflicting reported location or resolution date. The link is our interpretation; '
                'each source date remains unchanged.')
        elif candidates:
            primary['raw']['possible_matches']=sorted(r['event_id'] for r in candidates)
        if len(part)>1:
            primary['raw']['count_basis']='We count compatible violation citations from one inspection, facility and date as one occurrence.'
        for r in part[1:]:
            r['duplicate_of']=primary.get('duplicate_of') or primary['event_id']
            r['raw']['_other_source_record']=primary['event_id']
            r['raw']['_duplicate_basis']=primary['raw']['count_basis']


def main():
    path=EVENTS_DIR/f'{SOURCE_ID}.json'
    doc=read_json(path,{}) or {}
    if not doc.get('records'):
        return 0
    link_records(doc['records'],targets())
    doc.setdefault('meta',{})['duplicates']=sum(bool(r.get('duplicate_of')) for r in doc['records'])
    write_json(path,doc)  # preserve source health, last_ok_at and fetch times even during outages
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
