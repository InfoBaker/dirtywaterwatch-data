"""PA DEP wastewater violations, public SSRS CSV; regulatory dates are not discharge ends.

Default history starts in 2024. --file-dir replays approved downloaded annual CSVs;
--from-raw replays validated caches. No generic pollution or CSO management codes
are presented as individual sewage discharges. Complete original rows are retained.
"""
from __future__ import annotations
import argparse
import sys
from datetime import datetime
from urllib.parse import urlencode
from common import EVENTS_DIR, error_detail, event, now_iso, read_json, write_events
from ingest import pa_dep_common as C
from ingest.pa_echo_violations import registry

SOURCE_ID = 'pa-dep-wms-violations'
REQUIRED = {'VIOLATION_ID','PERMIT','FACILITY','FACILITY_KIND','PRMRY_FAC_ID',
            'VIOLATION_DATE','VIOLATION_TYPE','VIOLATION_TYPE_DESCRIPTION','RESOLVED_DATE','INSPECTION_ID'}
KINDS = (145,82,136,81,137,28,95,62,147,94,80,29,30,78,79,58,59)
STATUSES = (6,163,7,8,1,243,11,9,263,226,10,21,22)
SEWAGE = {'Sewage Publicly Owned (Muni)','Sewage Non-Publicly Owned (Non-Muni)','Collection System'}


def report_url(year):
    params = [('rs:Command','Render'),('rs:Format','CSV'),('P_VIOL_BEGIN_DATE',f'01/01/{year}'),
              ('P_VIOL_END_DATE',f'12/31/{year}'),('P_INSP_CATEGORY:isnull','true')]
    params += [('P_PF_KIND',v) for v in KINDS] + [('P_PF_STATUS',v) for v in STATUSES]
    return C.BASE + 'WMS_Violations_ext&' + urlencode(params)


def classify(row):
    code, desc = row['VIOLATION_TYPE'], row['VIOLATION_TYPE_DESCRIPTION'].lower()
    if code == '92A.47(C)':
        return 'sso'
    if code == 'CSL201' and 'discharge of sewage' in desc:
        return 'unknown'  # sewage is explicit; SSO versus CSO is not
    if row['FACILITY_KIND'] in SEWAGE:
        return {'92A.41(A)13B':'bypass','92A.1(B)':'unknown'}.get(code)
    return None


def validate(key, rows):
    year = int(key.split('-')[1])
    if not rows:
        raise ValueError('DEP annual violations report is unexpectedly empty')
    for row in rows:
        try:
            stamp = C.day(row['VIOLATION_DATE'])
        except ValueError:
            continue  # retained with a parse error
        if stamp and int(stamp[:4]) != year:
            raise ValueError('DEP violation date is outside requested year')


def fetch_snapshot(args):
    year = datetime.now(C.TZ).year
    jobs = [(f'wms-{y}',report_url(y),21600 if y==year else 2592000) for y in range(year,args.since-1,-1)]
    return C.partitions(SOURCE_ID,jobs,REQUIRED,lambda rows:[r for r in rows if classify(r) is not None],
                        validate,from_raw=args.from_raw,file_dir=args.file_dir,refresh=args.refresh,budget=12)


def normalize(rows, fetched, previous, operators):
    records, seen = [], {}
    for row in rows:
        kind = classify(row)
        if kind is None:
            continue
        vid = row['VIOLATION_ID']
        if not vid:
            raise ValueError('DEP violation has no identity')
        original = C.raw_row(row)
        if vid in seen:
            if seen[vid] != original:
                raise ValueError('DEP violation ID has conflicting rows')
            continue
        seen[vid] = original
        errors = []
        try:
            start = C.day(row['VIOLATION_DATE'])
            if not start:
                errors.append('DEP gives no violation date.')
        except ValueError:
            start = None
            errors.append('DEP violation date could not be parsed.')
        permit = row['PERMIT'] or None
        op = operators.get(permit, {})
        at = row.get('_read_at',fetched)
        raw = {'row': original, 'time_zone': str(C.TZ), '_placement':'named_water_only',
               'source_end_date':row['RESOLVED_DATE'] or None,
               'source_end_text':'The violation resolution date does not confirm when the discharge ended.',
               'time_basis':'Violation date, to the day. We encode the local date at midnight; no clock time is reported.',
               'note':'Reported to regulators; not a public advisory. The violation category is not an incident narrative.',
               'water_basis':'This report names no receiving water or discharge location.',
               '_first_seen_at':(previous.get(f'{SOURCE_ID}:{vid}',{}).get('raw') or {}).get('_first_seen_at') or at}
        records.append(event(source_id=SOURCE_ID,source_record_id=vid,event_type=kind if start else 'unknown',
             status='unknown',npdes_permit=permit,discharger_id=op.get('id'),discharger_name=row['FACILITY'] or None,
             started_at=start,ended_at=None,time_precision='day',fetched_at=at,
             authority='Pennsylvania Department of Environmental Protection',raw=raw,
             source_url=row.get('_url') or report_url(int(start[:4]) if start else datetime.now(C.TZ).year),
             parse_error=' '.join(errors) or None))
    return records


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--since',type=int,default=2024)
    parser.add_argument('--from-raw',action='store_true')
    parser.add_argument('--file-dir')
    parser.add_argument('--refresh',action='store_true')
    args=parser.parse_args(argv)
    old=(read_json(EVENTS_DIR/f'{SOURCE_ID}.json',{}) or {}).get('records',[])
    try:
        snapshot=fetch_snapshot(args)
        records=normalize(C.rows_of(snapshot),now_iso(),{r['event_id']:r for r in old},registry())
        records=C.retain(records,old,now_iso())
        from ingest.pa_dep_link import link_records, targets
        link_records(records,targets())
        meta=C.source_meta(snapshot,records)
        write_events(SOURCE_ID,records,ok=snapshot['complete'],partial=not snapshot['complete'],meta=meta,
                     error=None if snapshot['complete'] else 'Some DEP report partitions have not been read successfully.')
    except Exception as exc:
        err=error_detail(exc)
        write_events(SOURCE_ID,[],ok=False,error=err)
        print(f'{SOURCE_ID}: FAILED {err}',file=sys.stderr)
        return 1
    print(f'{SOURCE_ID}: {len(records)} records; {sum(bool(r.get("duplicate_of")) for r in records)} linked copies')
    return 0 if snapshot['complete'] else 1


if __name__ == '__main__':
    sys.exit(main())
