"""Regressions from the saved annual PDFs and published feed, read Nov. 28, 2026."""
from collections import Counter
from datetime import datetime, timedelta
from itertools import permutations
import copy
import json
import pytest

from build import charts as C, status as S
import common
from test_alcosan_history import A, H, FIX, WATERS, records
from test_status import TEST_RULES


def saved(name):
    return json.loads((FIX / name).read_text())


def run_saved(tmp_path, monkeypatch, archives, previous=(), content=None, archive_errors=()):
    """Run the actual ingest/write path with saved source responses only."""
    monkeypatch.setattr(A, 'STATE_PATH', tmp_path / 'state.json')
    monkeypatch.setattr(common, 'EVENTS_DIR', tmp_path)
    state = {'entries': {}, 'archives': archives,
             'archive_links': {y: doc['url'] for y, doc in archives.items()}}
    common.write_json(A.STATE_PATH, state)
    common.write_events(A.SOURCE_ID, list(previous))
    prior_health = common.read_json(tmp_path / 'pa-alcosan.json')['last_ok_at']
    html = {'alert_date': 'October 14, 2026', 'status': H.STATUS['ceased'],
            'in': '10/14/2026 - 09:09 AM', 'out': '10/14/2026 - 09:32 AM', 'dry': None}
    monkeypatch.setattr(A, 'fetch_log', lambda *a: ([html], 1, True))
    monkeypatch.setattr(A, 'fetch_news', lambda *a: (0, None))
    monkeypatch.setattr(A, 'river_slugs', lambda: WATERS)
    monkeypatch.setattr(H, 'save_raw', lambda *a, **kw: None)
    if content is None:
        monkeypatch.setattr(H, 'fetch_archives', lambda *a, **kw: list(archive_errors))
    else:
        class Response:
            def raise_for_status(self): pass
        Response.content = content
        class Session:
            headers = {}
            def get(self, *a, **kw): return Response()
        monkeypatch.setattr(A.requests, 'Session', Session)
    code = A.main(['--backfill'])
    return code, common.read_json(tmp_path / 'pa-alcosan.json'), prior_health


def docs(entries):
    archives = {}
    for e in entries:
        doc = archives.setdefault(str(e['archive_year']), {
            'url': e['source_url'], 'checked_at': '2026-11-28T12:00:00Z', 'entries': []})
        doc['entries'].append(e)
    return archives


def test_season_gap_keeps_unresolved_status_limits(tmp_path, monkeypatch):
    _, payload, _ = run_saved(tmp_path, monkeypatch, docs(saved('season-gap.json')))
    r = next(r for r in payload['records'] if r['source_record_id'] == 'soak-20181031T1647')
    start = datetime.fromisoformat(r['started_at'])
    now = datetime(2019, 5, 5, tzinfo=A.TZ)
    ivs = S.event_intervals(r, 'PA', now, rules=TEST_RULES)
    reds = [(iv['start'], iv['end']) for iv in ivs if iv['color'] == 'red']
    assert sum((b-a for a, b in reds), timedelta()) == timedelta(days=7)
    assert S.status_at(ivs, start + timedelta(days=8))[0] == 'unresolved'
    assert S.status_at(ivs, start + timedelta(days=31))[0] == 'grey'
    chart = C.red_intervals(r, 'PA', now, Counter(), rules=TEST_RULES)
    assert sum((b-a for a, b in chart), timedelta()) == timedelta(days=7)
    assert r['ended_at'] is None and '_ended_before' not in r['raw']


def test_july_complementary_notifications_join_in_any_order():
    for entries in permutations(saved('july-2023.json')):
        r, = records(entries)
        assert r['event_id'] == 'pa-alcosan:soak-20230703T1432'
        assert r['started_at'] == '2023-07-03T14:32:00-04:00'
        assert r['ended_at'] == '2023-07-03T16:33:00-04:00'
        assert {e['notification_id'] for e in r['raw']['archive_entries']} == {
            '1044812535023038', '1044949973979148', '1044812535060897'}
        assert any(e['in'] == '07/03/02023 - 02:32 pm' for e in r['raw']['archive_entries'])
        assert any(e['out'] == '07/03/2033 - 04:33 pm' for e in r['raw']['archive_entries'])
        assert r['raw']['entry_problems']
        assert r['published_at'] is None and r['reported_at'] is None


def test_july_published_ids_survive_reconciliation(tmp_path, monkeypatch):
    previous = saved('july-2023-published.json')
    _, payload, _ = run_saved(tmp_path, monkeypatch, docs(saved('july-2023.json')), previous)
    by_id = {r['event_id']: r for r in payload['records']}
    assert {r['event_id'] for r in previous} <= by_id.keys()
    target = 'pa-alcosan:soak-20230703T1432'
    alias = by_id['pa-alcosan:soak-unparsed-2023-1044812535060897']
    assert alias['duplicate_of'] == target
    assert alias['started_at'] is None
    assert by_id[target]['ended_at'] == '2023-07-03T16:33:00-04:00'


def test_partial_first_page_preserves_2024_ids_and_health(tmp_path, monkeypatch):
    cache = saved('cache-2024.json')
    previous = records(cache['entries'])
    assert len(previous) == 52
    content = (FIX / '2024-first-page.pdf').read_bytes()
    assert len(records(H.parse_pdf(content, 2024, cache['url']))) == 11
    code, payload, last_ok = run_saved(tmp_path, monkeypatch, {'2024': cache}, previous, content)
    assert {r['event_id'] for r in previous} <= {r['event_id'] for r in payload['records']}
    assert code == 1 and not payload['ok'] and payload['last_ok_at'] == last_ok
    assert payload['meta']['archive_errors']
    stored = common.read_json(A.STATE_PATH)['archives']['2024']
    assert stored['checked_at'] == cache['checked_at']
    # An ordinary run must retry the degraded document, not call it a fresh monthly cache.
    assert stored.get('partial') is True


@pytest.mark.parametrize('mode', ['fewer', 'same_count', 'degraded_notice'])
def test_partial_cache_unions_new_evidence_retries_and_recovers(monkeypatch, mode):
    cache = saved('cache-2024.json')
    # A fresh cache must still retry after a forced refresh detects a partial read.
    cache['checked_at'] = '2026-11-28T12:00:00Z'
    cache['parser_version'] = H.PARSER_VERSION
    state = {'archives': {'2024': copy.deepcopy(cache)}}
    old_entries = cache['entries']
    new = {**old_entries[0], 'notification_id': 'test-new-notice'}
    incoming = [copy.deepcopy(old_entries[0]), new]
    if mode == 'same_count':
        incoming = copy.deepcopy(old_entries[:-1]) + [new]
    elif mode == 'degraded_notice':
        incoming = copy.deepcopy(old_entries)
        incoming[1]['out'] = None
    class Response:
        content = b'parsed separately below'
        def raise_for_status(self): pass
    class Session:
        calls = 0
        def get(self, *a, **kw):
            self.calls += 1
            return Response()
    session = Session()
    monkeypatch.setattr(H, 'parse_pdf', lambda *a: incoming)
    monkeypatch.setattr(H, 'save_raw', lambda *a, **kw: None)
    stamp = '2026-11-28T13:00:00Z'
    assert H.fetch_archives(session, state, {2024: cache['url']}, stamp, refresh=True)
    retained = state['archives']['2024']
    assert {H.entry_identity(e) for e in old_entries + incoming} == {
        H.entry_identity(e) for e in retained['entries']}
    assert retained['sha256'] == cache['sha256']
    assert retained['checked_at'] == cache['checked_at']
    old_keys = {H.entry_identity(e) for e in old_entries}
    assert all(e['fetched_at'] == (cache['checked_at'] if H.entry_identity(e) in old_keys else stamp)
               for e in retained['entries'])
    assert H.fetch_archives(session, state, {2024: cache['url']}, stamp)
    assert session.calls == 2
    # Recovery reads the real complete archive, never the accumulated damaged union.
    incoming = copy.deepcopy(old_entries if mode == 'degraded_notice' else old_entries + [new])
    assert not H.fetch_archives(session, state, {2024: cache['url']}, stamp)
    assert not state['archives']['2024']['partial']
    assert state['archives']['2024']['checked_at'] == stamp
    assert not H.fetch_archives(session, state, {2024: cache['url']}, stamp)
    assert session.calls == 3


def test_original_archive_recovers_health_ids_times_and_monthly_schedule(tmp_path, monkeypatch):
    cache = saved('cache-2024.json')
    previous = records(cache['entries'])
    expected = {r['event_id']: (r['started_at'], r['ended_at']) for r in previous}
    incoming = copy.deepcopy(cache['entries'])
    assert incoming[1]['out']
    incoming[1]['out'] = None
    monkeypatch.setattr(H, 'parse_pdf', lambda *a: copy.deepcopy(incoming))
    monkeypatch.setattr(A, 'now_iso', lambda: '2026-11-28T13:00:00Z')
    code, payload, last_ok = run_saved(tmp_path, monkeypatch, {'2024': cache}, previous, b'damaged')
    assert code == 1 and not payload['ok'] and payload['last_ok_at'] == last_ok
    assert expected.items() <= {
        r['event_id']: (r['started_at'], r['ended_at']) for r in payload['records']}.items()

    # An ordinary run must retry immediately, using only the original full entries.
    incoming = cache['entries']
    calls = []
    class Response:
        content = b'restored original archive'
        def raise_for_status(self): pass
    def get(*a, **kw):
        calls.append(a)
        return Response()
    monkeypatch.setattr(A.requests.Session, 'get', get)
    recovered_at = '2026-11-28T14:00:00Z'
    monkeypatch.setattr(A, 'now_iso', lambda: recovered_at)
    assert A.main([]) == 0
    payload = common.read_json(tmp_path / 'pa-alcosan.json')
    stored = common.read_json(A.STATE_PATH)['archives']['2024']
    assert payload['ok'] and not payload['meta']['archive_errors']
    assert not stored['partial'] and stored['checked_at'] == recovered_at
    assert expected.items() <= {
        r['event_id']: (r['started_at'], r['ended_at']) for r in payload['records']}.items()
    assert len(calls) == 1
    assert A.main([]) == 0
    assert len(calls) == 1  # recovered cache resumes the ordinary 30-day interval
    monkeypatch.setattr(A, 'now_iso', lambda: '2026-12-28T14:00:00Z')
    assert A.main([]) == 0
    assert len(calls) == 2


@pytest.mark.parametrize('change', [
    {'notification_id': 'another-notice'}, {'archive_year': 2023},
    {'sent_at': '2024-04-01T15:00:00-04:00'}, {'status': H.STATUS['effect']},
    {'in': '04/02/2024 - 03:51 AM'}, {'dry': '04/03/2024 - 02:14 PM'},
    {'notification_id': None},
])
def test_restored_variant_cannot_cover_conflicting_or_unidentified_notice(monkeypatch, change):
    cache = saved('cache-2024.json')
    original = copy.deepcopy(cache['entries'][1])
    assert original['out']
    degraded = {**original, 'out': None, **change}
    # Include an old-format polluted cache: no new migration fields are required.
    if change == {'notification_id': None}:
        original['notification_id'] = None
    cache['entries'] = [original, degraded]
    cache['partial'] = True
    state = {'archives': {'2024': cache}}
    before = copy.deepcopy(cache)
    class Response:
        content = b'restored notice'
        def raise_for_status(self): pass
    class Session:
        def get(self, *a, **kw): return Response()
    monkeypatch.setattr(H, 'parse_pdf', lambda *a: [original])
    monkeypatch.setattr(H, 'save_raw', lambda *a, **kw: None)
    assert H.fetch_archives(Session(), state, {2024: cache['url']}, '2026-11-28T14:00:00Z')
    stored = state['archives']['2024']
    assert stored['partial'] and stored['checked_at'] == before['checked_at']
    assert {H.entry_identity(e) for e in stored['entries']} == {
        H.entry_identity(e) for e in before['entries']}


def test_partial_run_retains_published_records_missing_from_cache(tmp_path, monkeypatch):
    previous = saved('july-2023-published.json')
    _, payload, _ = run_saved(tmp_path, monkeypatch, docs(saved('season-gap.json')), previous,
                              archive_errors=['archive 2023 unavailable'])
    assert {r['event_id'] for r in previous} <= {r['event_id'] for r in payload['records']}


@pytest.mark.parametrize('alteration', ['different_day', 'different_half_day', 'conflicting_end', 'other_year'])
def test_complementary_match_requires_unique_compatible_start(alteration):
    entries = saved('july-2023.json')
    orphan = next(e for e in entries if e['notification_id'] == '1044812535060897')
    if alteration == 'different_day':
        orphan['in'] = '07/04/02023 - 02:32 pm'
    elif alteration == 'different_half_day':
        orphan['in'] = '07/03/02023 - 02:32 am'
    elif alteration == 'conflicting_end':
        entries[0]['out'] = '07/03/2023 - 05:33 pm'
    else:
        entries.append({**entries[-1], 'in': '07/03/2022 - 02:32 pm', 'notification_id': 'test-other-year'})
        # The explicit Out year rules out the otherwise identical prior-year start.
        rs = records(entries)
        assert len(rs) == 2
        assert next(r for r in rs if r['started_at'].startswith('2023'))['ended_at'] is not None
        return
    assert len(records(entries)) == 2
