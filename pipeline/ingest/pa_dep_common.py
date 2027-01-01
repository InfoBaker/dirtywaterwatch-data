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
# A read that timed out or could not connect is asked again SHORT_RETRY seconds after it failed, the wait doubling
# with each further failure to MAX_RETRY; any other failure (a refusal, a page that is not the report, a report that
# fails its checks) keeps the longer waits (6 h for a recent partition, 24 h for an older one, doubling to MAX_RETRY).
# After STOP_AFTER timeouts or connection failures in a row, a step asks nothing more in that run: each partition it
# would still have asked is held to the third failure's retry time and counted as a failure with the same cause.
SHORT_RETRY = 1800
MAX_RETRY = 604800
STOP_AFTER = 3
SHORT_CAUSES = ('timeout', 'connection')
BARRIER = 'DEP report not read'
CAUSE_WORDS = {'timeout': "DEP's report server did not answer in time",
               'connection': "DEP's report server could not be reached",
               'tls': "The secure connection to DEP's report server failed",
               'proxy': "The request to DEP's report server could not be sent",
               'read-failed': "DEP's report server did not return a report we could read"}
ERROR_FIELD = 1000       # the events error's length (common.write_events, common.public_error)
MONTHS = ('Jan.', 'Feb.', 'March', 'April', 'May', 'June', 'July', 'Aug.', 'Sept.', 'Oct.', 'Nov.', 'Dec.')


def failure_cause(exc):
    """The class of a failed read: 'timeout', 'connection', 'tls', 'proxy', 'http-<status>' or 'read-failed' (any
    other error: a page that is not the report, a report that fails its checks). A proxy's or a certificate's refusal
    is not a connection that failed: it keeps the longer waits."""
    if isinstance(exc, requests.exceptions.ProxyError):
        return 'proxy'
    if isinstance(exc, requests.exceptions.SSLError):
        return 'tls'
    if isinstance(exc, requests.Timeout):
        return 'timeout'
    if isinstance(exc, requests.ConnectionError):
        return 'connection'
    status = getattr(getattr(exc, 'response', None), 'status_code', None)
    if isinstance(exc, requests.HTTPError) and status:
        return f'http-{status}'
    return 'read-failed'


def cause_of(item):
    """A failure entry's cause: its own, or for an entry written before causes were kept, the class its error names."""
    if item.get('cause'):
        return item['cause']
    import re
    error = item.get('error') or ''
    m = re.search(r'\bHTTP (\d{3})\b', error)
    if m:
        return f'http-{m.group(1)}'
    if re.search(r'timeout|timed out', error, re.I):
        return 'timeout'
    if re.search(r'\btls\b', error, re.I):
        return 'tls'
    if re.search(r'\b(?:refused|reset|dns|unreachable)\b|connect|resolve', error, re.I):
        return 'connection'
    return 'read-failed'


def retry_delay(cause, attempts, max_age):
    """Seconds from a failed read to the next ask (attempts: the failures in a row, this one included)."""
    if cause in SHORT_CAUSES:
        return min(MAX_RETRY, SHORT_RETRY * 2 ** min(attempts - 1, 12))
    return min(MAX_RETRY, (21600 if max_age <= 21600 else 86400) * 2 ** min(attempts - 1, 5))


def ap_time(value):
    """A UTC time as the public text gives it: '05:36 UTC on Dec. 29'."""
    t = instant(value).astimezone(timezone.utc)
    return f"{t:%H:%M} UTC on {MONTHS[t.month - 1]} {t.day}"


def failure_what(item):
    """What happened to a report not read, in plain words (no closing period)."""
    cause = cause_of(item)
    if item.get('not_asked'):
        return f"Not asked after DEP's report server did not answer {STOP_AFTER} requests in a row"
    if cause.startswith('http-'):
        code = cause[5:]
        if code in ('404', '410'):           # the server answers that the report is not at that address
            return f"DEP's report server did not find the report (HTTP {code})"
        return (f"DEP's report server refused the request (HTTP {code})" if code.startswith('4') else
                f"DEP's report server returned an error (HTTP {code})")
    return CAUSE_WORDS.get(cause, CAUSE_WORDS['read-failed'])


def failure_next(item):
    nxt = item.get('next_retry_at')
    return f"We ask again after {ap_time(nxt)}." if nxt else ''


def failure_reason(item):
    """The public sentence for a report not read: what happened, then when we ask again."""
    return (failure_what(item) + '. ' + failure_next(item)).strip()


def barrier_note(reports):
    """The note under the barrier (the source tally shows it): how many of DEP's reports of this kind were not read."""
    return lambda n: (f"{n} of DEP's {reports} {'was' if n == 1 else 'were'} not read. Each is listed with what "
                      "happened and when we ask again.")


def failure_summary(failures, gap_of, verdict, limit=ERROR_FIELD):
    """The events error's words for the reports not read, standing or new, at most `limit` characters: grouped by what
    happened ("DEP's report server did not answer in time (new): November 2026, SCRO; October 2026, SERO. We ask again
    after 05:36 UTC on Dec. 29."), the next ask the group's earliest ("at the earliest" when they differ). Where the
    reports do not fit, each group names as many as fit and the number left out, or only its count."""
    groups = {}
    for f in failures:
        g = gap_of(f)
        mark = ' (a new cause)' if g['key'] in verdict.changed else ' (new)' if g['key'] in verdict.new else ''
        e = groups.setdefault((failure_what(f), mark), {'labels': [], 'next': []})
        e['labels'].append(g['label'])
        if f.get('next_retry_at'):
            e['next'].append(f['next_retry_at'])

    def next_words(times):
        if not times:
            return ''
        words = {ap_time(x) for x in times}
        first = ap_time(min(times, key=instant))
        return f" We ask again after {first}" + ('' if len(words) == 1 else ' at the earliest') + '.'

    def render(n):
        out = []
        for (what, mark), e in groups.items():
            labels = e['labels']
            if n == 0:
                shown = [f"{len(labels)} report{'' if len(labels) == 1 else 's'}"]
            else:
                shown = labels if len(labels) <= n else labels[:n] + [f'and {len(labels) - n} more']
            out.append(f"{what}{mark}: {'; '.join(shown)}.{next_words(e['next'])}")
        return ' '.join(out)
    n = max((len(e['labels']) for e in groups.values()), default=0)
    text = render(n)
    while len(text) > limit and n > 0:
        n -= 1
        text = render(n)
    return text if len(text) <= limit else f"{len(failures)} reports were not read."


def failure_gap(item, label, url):
    """A partition not read, as a gap of the standing-gap ledger (ingest/standing_gaps.py)."""
    cause = cause_of(item)
    return {'key': item.get('partition') or label, 'url': url, 'cause': cause,
            'source_side': cause in ('http-404', 'http-410'), 'barrier': BARRIER, 'unit': 'page', 'label': label,
            'reason': failure_reason(item)}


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
               refresh=False, budget=12, ask_again=None, stale=None):
    """Return available evidence and incomplete coverage; only validated reads replace caches.

    A budget limits new requests, not cached evidence. Reserve half the requests
    for due recent periods, then fill unread history. Failed reads have persisted
    backoff (retry_delay, from each request's own time); neither a failed read nor an older replay replaces a good
    cache. After STOP_AFTER timeouts or connection failures in a row the step asks nothing more: each partition it
    would still have asked within the budget is held to the third failure's retry time and listed as a failure with
    that cause (not_asked). ask_again(key, entry): a saved failure for which it is true is asked at this run, whatever
    its retry time (a reader's rule for a failure saved under a check it no longer makes). stale(key, cache): a saved
    read for which it is true is needed at this run, whatever its age (a reader's rule for a read its checks would no
    longer pass), and is never counted as a complete read until it is read again. --file-dir replays approved
    development downloads, never bypassing access controls.
    """
    cache_dir = BUILD_DIR / source_id
    available, pending, failures, reads, held_now = [], [], [], 0, 0
    in_a_row, stopped = 0, None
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
    def is_stale(key):
        return bool(stale and caches[key] and stale(key, caches[key]))

    def due(job):
        return (refresh or is_stale(job[0])
                or (now - instant(caches[job[0]].get('read_at'))).total_seconds() >= job[2])
    def retry_due(job):
        saved = retries.get(job[0], {})
        return (refresh or now >= instant(saved.get('next_retry_at'))
                or bool(saved and ask_again and ask_again(job[0], saved)))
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
        needed = not cached or refresh or age >= max_age or is_stale(key)
        asks = file_dir or (needed and not from_raw and retry_due((key, url, max_age))
                            and reads + held_now < budget and time.monotonic() < deadline)
        if asks and stopped and not file_dir:
            # the host did not answer STOP_AFTER requests in a row: this partition is held, not asked
            held_now += 1
            retries[key] = {'partition': key, 'error': f'not asked after {STOP_AFTER} failures in a row',
                            'cause': stopped['cause'], 'not_asked': True,
                            'attempts': retries.get(key, {}).get('attempts', 0), 'failed_at': stopped['failed_at'],
                            'next_retry_at': stopped['next_retry_at']}
            failures.append(retries[key])
        elif asks:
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
                in_a_row = 0
            except Exception as exc:
                failed = datetime.now(timezone.utc)          # this request's own time
                cause = failure_cause(exc)
                attempts = retries.get(key, {}).get('attempts', 0) + 1
                delay = retry_delay(cause, attempts, max_age)
                retries[key] = {'partition': key, 'error': error_detail(exc), 'cause': cause, 'attempts': attempts,
                                'failed_at': failed.isoformat(),
                                'next_retry_at': (failed + timedelta(seconds=delay)).isoformat()}
                failures.append(retries[key])
                in_a_row = in_a_row + 1 if cause in SHORT_CAUSES and not file_dir else 0
                if in_a_row >= STOP_AFTER:
                    stopped = retries[key]
        elif needed and key in retries:
            failures.append(retries[key])
        elif not cached or (needed and not from_raw) or is_stale(key):
            pending.append(key)
        if snap:
            available.append(snap)
    if not from_raw:
        write_json(retry_path, retries)
    return {'partitions': available, 'pending': pending, 'failures': failures,
            'complete': not pending and not failures, 'replay': bool(file_dir or from_raw),
            'requested_partitions': len(jobs), 'reads': reads, 'held': held_now}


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
