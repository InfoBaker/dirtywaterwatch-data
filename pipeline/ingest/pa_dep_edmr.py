"""PA DEP eDMR monthly CSO monitoring, six public SSRS regional CSVs per month.

Each permit/outfall/month is one monitoring record, never a timed incident. All
statistics and no-discharge rows are retained. Registry CSOs sharing an ordinary
plant discharge designation (DSW) are excluded. Plant coordinates never locate an
outfall. Default history begins January 2024; 12 uncached partitions per run allow
incremental backfill within the refresh budget. Incomplete coverage stays stale.

Exit code and health (refresh 46313967645, 2026-11-29: the history began that day and every run exited 1 while
the backfill read 12 of 210 partitions per run). A live run whose only incompleteness is partitions left for later
runs by the read budget exits 0, health false (partial: last_ok_at stays) until every partition is read. A partition
whose read fails is a gap counted in meta.gap_ledger (ingest/standing_gaps.py) and listed in meta.barriers: the run
exits 1 while the failure is new and 0 once the same partition has failed with the same cause in three consecutive
runs; health stays false. Its cause is the read's class (pa_dep_common.failure_cause: a timeout or a connection
failure is asked again 30 minutes on, doubling; a refusal or a report that fails its checks keeps the longer waits),
and its public sentence says what happened and when we ask again (pa_dep_common.failure_reason). A replay that cannot read a partition, or a failed read of the whole snapshot, exits 1.
The older months (30-day re-reads) are read again 30 to 37 days after their last read, a fixed offset per partition,
so a history read in one day does not fall due again on one day.
"""
from __future__ import annotations
import argparse
import calendar
import hashlib
import re
import sys
from collections import defaultdict
from datetime import datetime
from urllib.parse import urlencode
from common import (EVENTS_DIR,error_detail,event,load_outfall_registry,now_iso,outfall_key,
                    read_json,write_events)
from ingest import pa_dep_common as C
from ingest import standing_gaps as G
from ingest.pa_echo_violations import registry

SOURCE_ID = 'pa-dep-edmr'
REGIONS = {'155':'SERO','162':'NERO','181':'SCRO','580':'NCRO','196':'SWRO','229':'NWRO'}
REQUIRED = {'Permit_Number','Primary_Facility_ID','Primary_Facility_Name','Region','Outfall','Discharge',
            'Monitoring_Period_Begin_Date','Monitoring_Period_End_Date','DMR_Received_Date',
            'Monitoring_Location','Parameter_Name','Parameter_Code','DMR_Value','Units','Statistical_Base_Code'}
TOTAL_CODES = {'51500','52370','74063','82220'}
DURATION_CODES = {'81381','82517','50037'}
COUNT_CODES = {'51484','74062','84165'}


def report_url(year, region, month=10):
    return C.BASE+'EDMR&'+urlencode({'rs:Command':'Render','rs:Format':'CSV',
        'P_BEGIN_DATE':f'{month:02}/01/{year}',
        'P_END_DATE':f'{month:02}/{calendar.monthrange(year,month)[1]}/{year}','P_REGION':region})


def outfall_registry(rows=None):
    result = {}
    for row in load_outfall_registry(provisional=False) if rows is None else rows:
        tags = set(re.findall(r'[A-Z]+',(row.get('outfall_status') or '').upper()))
        if (row.get('state')=='PA' and row.get('outfall_kind','cso')=='cso'
                and 'CSO' in tags and not tags & {'DSW','CLS'}):
            result[outfall_key(row.get('npdes_permit'),row.get('outfall'))] = row
    return result


def selected(row, outfalls):
    return (outfall_key(row['Permit_Number'],row['Outfall']) in outfalls
            and (row['Monitoring_Location'] in ('Final Effluent','Effluent Gross','')
                 or row['Discharge']=='No' and not row['Parameter_Code']))


def validate(key, rows):
    _,year,month,region = key.split('-')
    for row in rows:
        if row['Region'] != REGIONS[region]:
            raise ValueError('DEP eDMR row is outside requested region')
        for field in ('Monitoring_Period_Begin_Date','Monitoring_Period_End_Date'):
            try:
                stamp=C.day(row[field])
            except ValueError:
                continue
            if stamp and stamp[:7] != f'{year}-{month}':
                raise ValueError('DEP eDMR row is outside requested month')


def reread_age(key):
    """Seconds before an older month's partition is read again: 30 days plus a fixed offset of 0 to 7 days from the
    partition's own key, so a history read in one day is read again over a week."""
    return 2592000 + int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % 8 * 86400


def fetch_snapshot(args):
    today=datetime.now(C.TZ)
    jobs=[]
    for year in range(today.year,args.since-1,-1):
        for month in range(12,0,-1):
            if (year,month)>(today.year,today.month):
                continue
            recent=year*12+month >= today.year*12+today.month-2
            for region in REGIONS:
                key=f'edmr-{year}-{month:02}-{region}'
                jobs.append((key,report_url(year,region,month),21600 if recent else reread_age(key)))
    outfalls=outfall_registry()
    if not outfalls:
        raise ValueError('PA CSO outfall registry is empty')
    return C.partitions(SOURCE_ID,jobs,REQUIRED,lambda rows:[r for r in rows if selected(r,outfalls)],validate,
         from_raw=args.from_raw,file_dir=args.file_dir,refresh=args.refresh,budget=args.budget)


def numeric(value):
    if re.fullmatch(r'\d+(?:\.\d+)?',value.strip()):
        return float(value)
    return None


def figures(rows):
    """Only a stated monthly total becomes a volume, duration or event count."""
    totals, durations, counts, conflicts = [], [], [], []
    texts=[]
    conversion=None
    for row in rows:
        code=row['Parameter_Code']
        if code not in TOTAL_CODES | DURATION_CODES | COUNT_CODES:
            continue
        text=f"{row['Parameter_Name']}: {row['DMR_Value']} {row['Units']} ({row['Statistical_Base_Code']})"
        texts.append(text)
        if row['Statistical_Base_Code'] not in ('Total Monthly','Monthly Total'):
            continue
        n=numeric(row['DMR_Value'])
        if n is None:
            continue
        unit=row['Units'].strip().lower()
        if code in TOTAL_CODES and unit in ('gal','gallons'):
            totals.append(n)
        elif code in TOTAL_CODES and unit in ('mgal','mg','million gallons'):
            totals.append(n*1_000_000)
            conversion=f"We convert {row['DMR_Value']} {row['Units']} to gallons by multiplying by 1,000,000."
        elif code in DURATION_CODES and unit in ('hours','hr','hrs'):
            durations.append((n,f"{row['DMR_Value']} {row['Units']} ({row['Statistical_Base_Code']})"))
        elif code in COUNT_CODES and unit in ('count','number','events','occurrences'):
            counts.append(n)
    volume=totals[0] if totals and len(set(totals))==1 else None
    duration=durations[0][1] if durations and len({v for v,_ in durations})==1 else None
    count=counts[0] if counts and len(set(counts))==1 else None
    if len(set(totals))>1 or len({v for v,_ in durations})>1 or len(set(counts))>1:
        conflicts.append('The report contains differing monthly totals; we retain each source value without summing them.')
    flags={r['Discharge'] for r in rows}
    positive=any(n>0 for n in totals+counts+[n for n,_ in durations])
    discharged='Yes' in flags or positive or flags!={'No'}
    if ('Yes' in flags and volume==0) or ('No' in flags and (positive or 'Yes' in flags)):
        conflicts.append('The discharge flag and the reported values disagree; both are retained as filed.')
    return volume,duration,count,discharged,conflicts,'; '.join(sorted(set(texts))) or None,conversion


def measurement_key(row):
    """Source dimensions identify a measurement; its value, units and receipt can change."""
    return tuple(row.get(k, '') for k in ('Permit_Number', 'Outfall', 'Monitoring_Period_Begin_Date',
                 'Monitoring_Period_End_Date', 'Monitoring_Location', 'Parameter_Code', 'Statistical_Base_Code'))


def placement(water):
    if re.search(r'\b(?:unnamed|unamed|unnammed|ut)\b|\btrib(?:utary)?\.?\s+to\b', water or '', re.I):
        return {'_placement': 'listed_only', '_placement_reason':
                'The registry identifies an unnamed water or tributary. We retain that description without placing it on the named downstream water.'}
    return {'_placement': 'named_water_only'}


def measurement_revision(item):
    try:
        receipt = C.day(item['row']['DMR_Received_Date'])
    except ValueError:
        receipt = None
    # A later download of an older filing is not a new correction.
    return C.instant(receipt), C.instant(item['read_at'])


def merge_measurements(group, prior, fetched):
    saved = prior.get('raw') or {}
    evidence = saved.get('measurements')
    if evidence is None:
        evidence = [{'row': r, 'read_at': prior.get('fetched_at') or fetched,
                     'url': prior.get('source_url')} for r in saved.get('rows', [])]
    evidence = list(evidence)
    for r in group:
        try:
            begin = C.day(r['Monitoring_Period_Begin_Date'])
        except ValueError:
            begin = None
        url = r.get('_url') or (report_url(int(begin[:4]), next(k for k,v in REGIONS.items() if v==r['Region']),
                                          int(begin[5:7])) if begin else C.BASE+'EDMR')
        evidence.append({'row': C.raw_row(r), 'read_at': r.get('_read_at', fetched), 'url': url})
    by_key = defaultdict(list)
    for item in evidence:
        by_key[measurement_key(item['row'])].append(item)
    merged = []
    for items in by_key.values():
        superseded = {digest for item in items for digest in item.get('superseded', [])}
        items = [item for item in items if C.row_digest(item['row']) not in superseded]
        newest = max(measurement_revision(item) for item in items)
        # Simultaneous conflicting values are evidence, not an ordered correction.
        unique = {tuple(sorted(item['row'].items())): item for item in items
                  if measurement_revision(item) == newest}
        current = {C.row_digest(item['row']) for item in unique.values()}
        superseded.update(C.row_digest(item['row']) for item in items if C.row_digest(item['row']) not in current)
        merged.extend({**unique[k], 'superseded': sorted(superseded)} for k in sorted(unique))
    return sorted(merged, key=lambda item: tuple(sorted(item['row'].items())))


def normalize(rows, fetched, previous, operators, outfalls):
    groups=defaultdict(list)
    for row in rows:
        if not selected(row,outfalls):
            continue
        groups[(row['Permit_Number'],row['Outfall'],row['Monitoring_Period_Begin_Date'],row['Monitoring_Period_End_Date'])].append(row)
    records=[]
    for (permit,outfall,begin,end), group in sorted(groups.items()):
        problems=[]
        try:
            sampled=C.day(begin)
            period_end=C.day(end)
            start_dt=datetime.fromisoformat(sampled)
            if start_dt.day!=1 or period_end[:10]!=f'{start_dt.year}-{start_dt.month:02}-{calendar.monthrange(start_dt.year,start_dt.month)[1]}':
                raise ValueError('not a month')
            month=sampled[:7]
        except (ValueError,TypeError):
            sampled=None
            month='unparsed-'+hashlib.sha256(f'{begin}|{end}'.encode()).hexdigest()[:12]
            problems.append('The monitoring period could not be read as a complete calendar month.')
        rid=f'{permit}-{outfall}-{month}'
        prior = previous.get(f'{SOURCE_ID}:{rid}', {})
        measurements = merge_measurements(group, prior, fetched)
        original = [item['row'] for item in measurements]
        receipts=[]
        for row in original:
            try:
                if (value:=C.day(row['DMR_Received_Date'])):
                    receipts.append(value)
            except ValueError:
                problems.append('A DEP receipt date could not be parsed.')
        volume,duration,count,discharged,conflicts,text,conversion=figures(original)
        of=outfalls[outfall_key(permit,outfall)]
        at=max((item['read_at'] for item in measurements), key=C.instant)
        raw={'rows':original,'measurements':measurements,'monitoring_only':True,'discharged':discharged,'time_zone':str(C.TZ),
             **placement(of.get('receiving_water_echo')),
             'monitoring_period_begin':begin,'monitoring_period_end':end,'duration_text':duration,
             'event_count':count,'conflicts':conflicts,'volume_conversion':conversion,
             'receipt_dates':sorted(set(receipts)),'reported_at_precision':'day',
             'time_basis':'Monthly monitoring period. Individual discharge dates and start or end times are not supplied.',
             'note':'Monthly monitoring values reported to DEP; not a public advisory. Each statistic retains its source units.',
             'water_basis':'The receiving water and outfall coordinates come from the EPA outfall registry, matched by permit and outfall.',
             'outfall_evidence':{k:of.get(k) for k in ('npdes_permit','outfall','outfall_status','receiving_water_echo','echo_url')},
             'source_urls':sorted({item['url'] for item in measurements if item.get('url')}),
             '_first_seen_at':(previous.get(f'{SOURCE_ID}:{rid}',{}).get('raw') or {}).get('_first_seen_at') or at}
        records.append(event(source_id=SOURCE_ID,source_record_id=rid,event_type='cso' if sampled else 'unknown',
              status='unknown',npdes_permit=permit,outfall_id=outfall,discharger_id=operators.get(permit,{}).get('id'),
              discharger_name=original[0]['Primary_Facility_Name'] or None,started_at=None,ended_at=None,
              sampled_at=sampled,time_precision='month',reported_at=max(receipts) if receipts else None,fetched_at=at,
              volume_gal=volume,volume_text=text,waterbody_text=of.get('receiving_water_echo') or None,
              lat=of.get('lat'),lon=of.get('lon'),coord_source='outfall_layer',
              authority='Pennsylvania Department of Environmental Protection',
              source_url=raw['source_urls'][0] if raw['source_urls'] else C.BASE+'EDMR',raw=raw,
              parse_error=' '.join(sorted(set(problems))) or None))
    return records


def latest_observations(records):
    latest = {}
    for r in records:
        if not r.get('sampled_at'):
            continue
        key = f"{r['npdes_permit']}|{r['outfall_id']}"
        month = r['sampled_at'][:7]
        if key not in latest or month > latest[key]['month']:
            latest[key] = {'month': month, 'discharged': r['raw'].get('discharged'),
                           'received_at': r.get('reported_at'), 'retrieved_at': r.get('fetched_at')}
    return latest


def failure_gap(item):
    """A partition not read, as a gap: labelled by month and region, with the public sentence of
    pa_dep_common.failure_reason (what happened, and when we ask again)."""
    key=item.get('partition') or ''
    m=re.fullmatch(r'edmr-(\d{4})-(\d{2})-(\d+)',key)
    label=(f"{calendar.month_name[int(m.group(2))]} {m.group(1)}, {REGIONS.get(m.group(3),m.group(3))}" if m else key)
    return C.failure_gap(item,label,report_url(int(m.group(1)),m.group(3),int(m.group(2))) if m else C.BASE+'EDMR')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--since',type=int,default=2024)
    parser.add_argument('--from-raw',action='store_true')
    parser.add_argument('--file-dir')
    parser.add_argument('--refresh',action='store_true')
    parser.add_argument('--budget',type=int,default=12)
    args=parser.parse_args(argv)
    prev=read_json(EVENTS_DIR/f'{SOURCE_ID}.json',{}) or {}
    old=prev.get('records',[])
    try:
        snapshot=fetch_snapshot(args)
        records=normalize(C.rows_of(snapshot),now_iso(),{r['event_id']:r for r in old},registry(),outfall_registry())
        records=C.retain(records,old,now_iso())
        for record in records:
            record['raw'].update(placement(record.get('waterbody_text')))
        meta=C.source_meta(snapshot,records)
        meta.update(monitoring_records=len(records),positive_months=sum(r['raw'].get('discharged') is True for r in records),
                    latest_month_by_outfall=latest_observations(records))
        verdict=G.reconcile(prev.get('meta'),[failure_gap(f) for f in snapshot['failures']],now_iso())
        meta.update(G.meta_fields(verdict,{C.BARRIER:C.barrier_note('monthly regional reports')}))
        pending=snapshot['pending']
        # partitions left for later runs by the read budget: the backfill goes on, health false, not a failure
        budget_only=bool(pending) and not snapshot['replay'] and snapshot.get('reads',0)>0
        parts=[]
        if pending:
            parts.append(f"{len(pending)} of DEP's monthly reports are left for the next runs" if budget_only else
                         f"{len(pending)} of DEP's monthly reports have not been read")
        if snapshot['failures']:
            lead="Some of DEP's monthly reports were not read. "
            room=C.ERROR_FIELD-len(lead)-sum(len(x)+2 for x in parts)
            parts.append(lead+C.failure_summary(snapshot['failures'],failure_gap,verdict,room))
        write_events(SOURCE_ID,records,ok=snapshot['complete'],partial=not snapshot['complete'],meta=meta,
                     error='; '.join(parts) or None)
    except Exception as exc:
        err=error_detail(exc)
        write_events(SOURCE_ID,[],ok=False,error=err)
        print(f'{SOURCE_ID}: FAILED {err}',file=sys.stderr)
        return 1
    print(f"{SOURCE_ID}: {len(records)} outfall-month monitoring records; {snapshot.get('reads',0)} partitions read, "
          f"{len(pending)} left for later runs, {len(snapshot['failures'])} failed"
          + (f", {snapshot['held']} of them not asked after {C.STOP_AFTER} failures in a row" if snapshot.get('held') else '')
          + f" ({verdict.summary()})")
    if snapshot['replay'] and (pending or snapshot['failures']):
        return 1                         # a replay that cannot read a report fails, standing or not
    if pending and not budget_only:
        return 1
    return verdict.exit_code


if __name__ == '__main__':
    sys.exit(main())
