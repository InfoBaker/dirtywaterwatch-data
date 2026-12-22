"""DCNR parks read concurrently by a small bounded pool: same records, order, timeouts and retention as one by one."""
import json
import random
import threading
import time

import pytest

import common
from ingest import pa_dcnr as D

AT = '2026-11-28T18:00:00Z'
PARKS = [{'icsorg': str(6400 + i), 'park_name': f'Park {i}', 'swimming': 'Yes', 'swim_beach': 'Yes'} for i in range(14)]
BEACHES = [{'park_id': p['icsorg'], 'name': f'{p["park_name"]} beach', 'aliases': [f'{p["park_name"]} beach'],
            'water': f'{p["park_name"]} Lake', 'lat': 40.0 + i / 100, 'lon': -76.0, 'source_url': f'https://example.gov/b/{i}',
            'point_basis': 'Synthetic fixture beach point'} for i, p in enumerate(PARKS)]


def rows_for(park, version=1):
    n = int(park['icsorg']) - 6400
    if n % 4 == 3:
        return [{'IsAlert': False, 'Message': 'Firewood quarantine.'}]
    reason = ['bacteria', 'sewage', 'a harmful algal bloom'][n % 3]
    rows = [{'IsAlert': True, 'Message': f'{park["park_name"]} beach closed on July {n % 28 + 1}, 2026 due to {reason}.'}]
    if version == 2 and n % 2:
        rows[0]['Message'] += f' The beach reopened on July {n % 28 + 2}, 2026.'
    return rows


def run(tmp_path, fetch, monkeypatch, workers, name='events.json', previous=None):
    path = tmp_path / name
    if previous is not None:
        path.write_bytes(previous)
    monkeypatch.setattr(D, 'fetch', fetch)
    monkeypatch.setattr(D, 'now_iso', lambda: AT)
    # The write stamps the saved file, and a carried notice's unread gap, with the time of the write: hold that
    # clock too, or two reads a second apart differ in it.
    monkeypatch.setattr(common, 'now_iso', lambda: AT)
    code = D.run(PARKS, BEACHES, path=path, pause=0, workers=workers)
    return code, json.loads(path.read_text())


def jittered(version=1, fail=()):
    rnd = random.Random(11)
    delays = {p['icsorg']: rnd.random() / 50 for p in PARKS}

    def fetch(park):
        time.sleep(delays[park['icsorg']])     # completion order differs from park order
        if park['icsorg'] in fail:
            raise ConnectionError('down')
        return rows_for(park, version)
    return fetch


def comparable(doc):
    return {k: v for k, v in doc.items() if k not in ('fetched_at', 'last_ok_at', 'prev_ok_at')}


def test_concurrent_fetch_gives_the_same_records_in_the_same_order_as_sequential(tmp_path, monkeypatch):
    code1, one = run(tmp_path, jittered(), monkeypatch, workers=1, name='one.json')
    code6, six = run(tmp_path, jittered(), monkeypatch, workers=6, name='six.json')
    assert code1 == code6 == 0
    assert six['records'] == one['records'] and len(six['records']) > 5
    assert comparable(six) == comparable(one)
    # a second read over the saved file (revisions, reopenings) also matches
    code1, one2 = run(tmp_path, jittered(2), monkeypatch, workers=1, name='one.json')
    code6, six2 = run(tmp_path, jittered(2), monkeypatch, workers=6, name='six.json')
    assert six2['records'] == one2['records'] and any(r['ended_at'] for r in six2['records'])


def test_concurrent_failed_park_keeps_its_records(tmp_path, monkeypatch):
    _, first = run(tmp_path, jittered(), monkeypatch, workers=6)
    before = {r['event_id']: r for r in first['records']}
    failed = {PARKS[1]['icsorg'], PARKS[2]['icsorg']}
    code, after = run(tmp_path, jittered(2, fail=failed), monkeypatch, workers=6)
    assert code == 1
    assert after['ok'] is False and after['last_ok_at'] == first['last_ok_at']
    assert after['meta']['parks_read'] == len(PARKS) - 2
    assert set(after['meta']['park_errors']) == failed
    for r in after['records']:
        if r['raw']['park_id'] in failed:
            assert r == before[r['event_id']]
    assert {r['event_id'] for r in first['records']} <= {r['event_id'] for r in after['records']}
    # the same failure read one by one leaves the same file
    _, first1 = run(tmp_path, jittered(), monkeypatch, workers=1, name='one.json')
    _, after1 = run(tmp_path, jittered(2, fail=failed), monkeypatch, workers=1, name='one.json')
    assert after1['records'] == after['records']


def test_pool_is_bounded_and_concurrent(tmp_path, monkeypatch):
    active, peak, lock = [0], [0], threading.Lock()

    def fetch(park):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.02)
        with lock:
            active[0] -= 1
        return rows_for(park)
    assert run(tmp_path, fetch, monkeypatch, workers=D.WORKERS)[0] == 0
    assert D.WORKERS == 6
    assert 1 < peak[0] <= D.WORKERS


def test_each_worker_keeps_the_pause_between_its_own_requests(tmp_path, monkeypatch):
    starts = {}

    def fetch(park):
        starts.setdefault(threading.get_ident(), []).append(time.monotonic())
        return []
    monkeypatch.setattr(D, 'fetch', fetch)
    monkeypatch.setattr(D, 'now_iso', lambda: AT)
    D.run(PARKS, BEACHES, path=tmp_path / 'e.json', pause=0.05, workers=3)
    gaps = [b - a for times in starts.values() for a, b in zip(times, times[1:])]
    assert gaps and min(gaps) >= 0.045


def test_fetch_keeps_the_timeout_and_saves_each_park_under_its_own_name(monkeypatch):
    seen, saved = [], []

    class Reply:
        url = D.API + '6413'
        def raise_for_status(self): pass
        def json(self): return [{'IsAlert': False, 'Message': 'Firewood quarantine.'}]
    monkeypatch.setattr(D.requests, 'get', lambda url, **kw: seen.append(kw) or Reply())
    monkeypatch.setattr(D, 'save_raw', lambda sid, content, ext: saved.append(ext))
    D.fetch({'icsorg': '6413', 'park_name': 'Tuscarora'})
    assert seen[0]['timeout'] == (20, 45)
    assert saved == ['6413.json']
