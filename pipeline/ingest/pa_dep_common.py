"""Public PA SSRS CSV helpers; development downloads use the approved external proxy helper.

Production uses the report server's published HTTP endpoint. Cached partitions are
atomic and individually dated; a failed or unread partition never erases history.
"""
from __future__ import annotations
import copy
import csv
import io
import hashlib
import json
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import requests
from common import BUILD_DIR, HEADERS, error_detail, now_iso, read_json, save_raw, write_json

BASE = 'http://cedatareporting.pa.gov/ReportServer?/Public/DEP/CW/SSRS/'
TZ = ZoneInfo('America/New_York')


def csv_rows(content, required):
    text = content.decode('utf-8-sig') if isinstance(content, bytes) else content.lstrip('\ufeff')
    reader = csv.DictReader(io.StringIO(text, newline=''), strict=True)
    if not required <= set(reader.fieldnames or []):
        raise ValueError('DEP CSV is missing required columns')
    rows = []
    for row in reader:
        if None in row or any(v is None for v in row.values()):
            raise ValueError('DEP CSV contains an incomplete row')
        rows.append(row)
    return rows


def day(value):
    return datetime.strptime(value, '%m/%d/%Y').replace(tzinfo=TZ).isoformat() if value else None


def instant(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')) if value else datetime.min.replace(tzinfo=timezone.utc)


def retain(records, previous, at):
    records = list(records)
    ids = {r['event_id'] for r in records}
    for old in previous:
        if old['event_id'] not in ids:
            r = copy.deepcopy(old)
            r.setdefault('raw', {}).setdefault('_missing_from_source_since', at)
            records.append(r)
    return records


def partitions(source_id, jobs, required, select, validate, *, from_raw=False, file_dir=None,
               refresh=False, budget=12):
    """Return available evidence and incomplete coverage; only validated reads replace caches.

    A budget limits new requests, not cached evidence. Reserve half the requests
    for due recent periods, then fill unread history. Failed reads have persisted
    backoff; neither a failed read nor an older replay replaces a good cache.
    --file-dir replays approved development downloads, never bypassing access controls.
    """
    cache_dir = BUILD_DIR / source_id
    available, pending, failures, reads = [], [], [], 0
    deadline = time.monotonic() + 360
    jobs = list(jobs)
    if file_dir:
        jobs = [j for j in jobs if (Path(file_dir) / (j[0] + '.csv')).exists()]
        if not jobs:
            raise ValueError('No DEP CSV partitions in the supplied directory')
    now = datetime.now(timezone.utc)
    retry_path = cache_dir / '_failures.json'
    retries = read_json(retry_path, {}) or {}
    caches = {j[0]: read_json(cache_dir / (j[0] + '.json'), {}) or {} for j in jobs}
    def due(job):
        return refresh or (now - instant(caches[job[0]].get('read_at'))).total_seconds() >= job[2]
    def retry_due(job):
        return refresh or now >= instant(retries.get(job[0], {}).get('next_retry_at'))
    recent = sorted((j for j in jobs if j[2] <= 21600 and due(j) and retry_due(j)),
                    key=lambda j: instant(caches[j[0]].get('read_at')))
    reserved = recent[:max(1, budget // 2)]
    rest = [j for j in jobs if j not in reserved]
    rest.sort(key=lambda j: bool(caches[j[0]]))
    jobs = reserved + rest
    for key, url, max_age in jobs:
        cache_path = cache_dir / (key + '.json')
        cached = caches[key]
        snap = cached
        age = float('inf')
        if cached.get('read_at'):
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(cached['read_at'].replace('Z', '+00:00'))).total_seconds()
        needed = not cached or refresh or age >= max_age
        if file_dir or (needed and not from_raw and retry_due((key, url, max_age))
                        and reads < budget and time.monotonic() < deadline):
            try:
                if file_dir:
                    path = Path(file_dir) / (key + '.csv')
                    content = path.read_bytes()
                    at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
                else:
                    if reads:
                        time.sleep(3)
                    reads += 1
                    response = requests.get(url, headers=HEADERS, timeout=(20, 90))
                    response.raise_for_status()
                    content, at = response.content, now_iso()
                rows = csv_rows(content, required)
                validate(key, rows)
                selected = select(rows)
                save_raw(source_id, content, f'{key}.csv')
                if instant(at) >= instant(cached.get('read_at')):
                    snap = {'key': key, 'url': url, 'read_at': at, 'rows': selected, 'returned_rows': len(rows)}
                    write_json(cache_path, snap)
                retries.pop(key, None)
            except Exception as exc:
                attempts = retries.get(key, {}).get('attempts', 0) + 1
                delay = min(604800, (21600 if max_age <= 21600 else 86400) * 2 ** min(attempts - 1, 5))
                retries[key] = {'partition': key, 'error': error_detail(exc), 'attempts': attempts,
                                'failed_at': now.isoformat(), 'next_retry_at': (now + timedelta(seconds=delay)).isoformat()}
                failures.append(retries[key])
        elif needed and key in retries:
            failures.append(retries[key])
        elif not cached or (needed and not from_raw):
            pending.append(key)
        if snap:
            available.append(snap)
    if not from_raw:
        write_json(retry_path, retries)
    return {'partitions': available, 'pending': pending, 'failures': failures,
            'complete': not pending and not failures, 'replay': bool(file_dir or from_raw),
            'requested_partitions': len(jobs), 'reads': reads}


def rows_of(snapshot):
    return [{**row, '_read_at': p['read_at'], '_url': p['url']} for p in snapshot['partitions'] for row in p['rows']]


def raw_row(row):
    return {k: v for k, v in row.items() if not k.startswith('_')}


def row_digest(row):
    """Recognize a superseded source row even when downloaded again under another URL."""
    return hashlib.sha256(json.dumps(raw_row(row), sort_keys=True).encode()).hexdigest()


def source_meta(snapshot, records):
    from collections import Counter
    return {'partitions': [{k: v for k, v in p.items() if k != 'rows'} for p in snapshot['partitions']],
            'pending_partitions': snapshot['pending'], 'failures': snapshot['failures'],
            'requested_partitions': snapshot['requested_partitions'], 'replay': snapshot['replay'],
            'by_year': dict(sorted(Counter((r.get('sampled_at') or r.get('started_at'))[:4]
                         for r in records if r.get('sampled_at') or r.get('started_at')).items()))}
