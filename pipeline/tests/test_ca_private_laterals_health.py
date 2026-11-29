"""Feed health of the private-lateral reader: a failed read keeps the saved file; one unreadable row is flagged.

Production run 46224585867 (2026-11-29): one historical notification time ("April 00:30") failed the whole
history source every run, and the failure branch passed no records to write_events.
"""
import csv
import io
import json
from types import SimpleNamespace

from ingest import ca_swrcb_private_laterals as L
from test_ca_private_laterals import current, history, NOW

LATER = '2026-11-29T19:00:00Z'


def tsv(*rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), delimiter='\t')
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buf.getvalue().encode()


def answer(content=b'', status=200, modified='Sat, 28 Nov 2026 14:00:40 GMT'):
    return SimpleNamespace(status_code=status, headers={'Last-Modified': modified} if modified else {},
                           content=content, raise_for_status=lambda: None)


def saved_file(out, historical, rows, ok=True, error=None, meta=None):
    records, stats = L.build(rows, NOW, [], historical=historical)
    doc = {'source_id': L.HISTORY if historical else L.CURRENT, 'fetched_at': NOW, 'ok': ok, 'error': error,
           'last_ok_at': NOW, 'count': len(records), 'records': records,
           'meta': {**stats, 'source_checked_at': NOW, 'file_last_modified': 'Sat, 28 Nov 2026 14:00:40 GMT',
                    **(meta or {})}}
    out.write_text(json.dumps(doc))
    return doc


def test_one_unreadable_notification_is_flagged_on_its_record_and_the_source_stays_ok(tmp_path, monkeypatch):
    out = tmp_path / 'plsd.json'
    rows = [history(), history(SPILL_ID='880002', AGENCY_NOTIFY_DT='April 00:30')]
    monkeypatch.setattr(L.requests, 'get', lambda *a, **k: answer(tsv(*rows)))
    monkeypatch.setattr(L, 'save_raw', lambda *a: None)
    assert L.run_file(True, out, fetched_at=NOW) == 0
    data = json.loads(out.read_text())
    assert data['ok'] is True and data['error'] is None and data['last_ok_at']
    assert data['count'] == 2 and data['meta']['parse_errors'] == 1
    bad = {r['source_record_id']: r for r in data['records']}['880002']
    assert bad['parse_error'] == 'notification could not be read; source text retained'
    assert bad['reported_at'] is None and bad['raw']['AGENCY_NOTIFY_DT'] == 'April 00:30'
    assert bad['started_at'] == '2007-09-15T17:00:00-07:00'


def test_failed_read_keeps_saved_records_meta_and_last_success(tmp_path, monkeypatch):
    out = tmp_path / 'plsd.json'
    before = saved_file(out, True, [history(), history(SPILL_ID='880002')])

    def refused(*a, **k):
        raise L.requests.ConnectionError('HTTPSConnectionPool(host): private words')
    monkeypatch.setattr(L.requests, 'get', refused)
    assert L.run_file(True, out, fetched_at='2026-12-06T20:00:00Z') == 1
    data = json.loads(out.read_text())
    assert data['records'] == before['records'] and data['count'] == 2
    assert data['ok'] is False and data['error'] and 'private words' not in data['error']
    assert data['last_ok_at'] == NOW
    for key in ('rows_in_file', 'water_records', 'by_year', 'registry_ids', 'file_last_modified'):
        assert data['meta'][key] == before['meta'][key]
    assert data['meta']['retry_at'] > '2026-12-06T20:00:00Z'


def test_failed_parse_keeps_saved_records(tmp_path, monkeypatch):
    out = tmp_path / 'plps.json'
    before = saved_file(out, False, [current()])
    monkeypatch.setattr(L.requests, 'get', lambda *a, **k: answer(b'SPILL_ID\tSPILL_START_DATE\n990001\n',
                                                                   modified='Sun, 29 Nov 2026 14:00:40 GMT'))
    assert L.run_file(False, out, fetched_at=LATER) == 1
    data = json.loads(out.read_text())
    assert data['records'] == before['records'] and data['ok'] is False and data['error']
    assert data['meta']['file_last_modified'] == before['meta']['file_last_modified']


def test_unchanged_file_after_a_transport_failure_restores_health(tmp_path, monkeypatch):
    # The frozen history file may never change again: a 304 after a failed read must not leave it failed for good.
    out = tmp_path / 'plsd.json'
    before = saved_file(out, True, [history()], ok=False, error='ConnectionError: reset at data.ca.gov',
                        meta={'attempted_at': NOW, 'retry_at': '2026-12-05T19:00:00Z'})
    sent = []

    def unchanged(url, headers=None, **k):
        sent.append(headers)
        return answer(status=304, modified=None)
    monkeypatch.setattr(L.requests, 'get', unchanged)
    assert L.run_file(True, out, fetched_at='2026-12-06T20:00:00Z') == 0
    data = json.loads(out.read_text())
    assert sent[0]['If-Modified-Since'] == before['meta']['file_last_modified']
    assert data['ok'] is True and data['error'] is None and data['records'] == before['records']
    assert 'retry_at' not in data['meta'] and data['meta']['source_checked_at'] == '2026-12-06T20:00:00Z'
    assert data['meta']['parse_errors'] == 0


def test_saved_review_failure_is_rechecked_once_and_then_follows_the_cadence(tmp_path, monkeypatch):
    # A file saved before per-record flags carries ok=False for one unreadable row and no retry clock.
    out = tmp_path / 'plsd.json'
    saved_file(out, True, [history(), history(SPILL_ID='880002', AGENCY_NOTIFY_DT='April 00:30')],
               ok=False, error='1 reports need review')
    calls = []

    def unchanged(*a, **k):
        calls.append(a)
        return answer(status=304, modified=None)
    monkeypatch.setattr(L.requests, 'get', unchanged)
    assert L.run_file(True, out, fetched_at=LATER) == 0
    data = json.loads(out.read_text())
    assert data['ok'] is True and data['meta']['parse_errors'] == 1
    assert L.run_file(True, out, fetched_at='2026-11-29T20:00:00Z') == 0
    assert len(calls) == 1


def test_main_exit_code_is_zero_with_only_flagged_rows(tmp_path, monkeypatch):
    files = {L.URLS[False]: tsv(current()),
             L.URLS[True]: tsv(history(), history(SPILL_ID='880002', AGENCY_NOTIFY_DT='April 00:30'))}
    monkeypatch.setattr(L.requests, 'get', lambda url, **k: answer(files[url]))
    monkeypatch.setattr(L, 'save_raw', lambda *a: None)
    assert L.main(['--out-dir', str(tmp_path)]) == 0
