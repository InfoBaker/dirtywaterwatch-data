"""PA DEP eDMR's exit code (refresh 46313967645, 2026-11-29: "129 outfall-month monitoring records", exit 1 after
276 s, no cause printed). The feed began its history on 2026-11-29 (9, 27, 63, 129 records in four runs): each run
reads 12 of the 210 regional monthly partitions (2024-01 on) and the rest wait for later runs, so every run was
"incomplete" and exited 1. A run whose only incompleteness is partitions left by the read budget now exits 0 with
health false; a partition that fails is a gap counted in the feed's meta (ingest/standing_gaps.py); and the 30-day
re-reads of older months are spread over a week so they no longer fall due on one day."""
import json

import common
from ingest import pa_dep_common as C, pa_dep_edmr as E
from test_pa_dep import erecords


def snap(**kw):
    out = {'partitions': [], 'complete': False, 'pending': [], 'failures': [], 'replay': False,
           'requested_partitions': 210, 'reads': 12}
    out.update(kw)
    out['complete'] = not out['pending'] and not out['failures']
    return out


def setup(tmp_path, monkeypatch, snapshots):
    saved = erecords()
    monkeypatch.setattr(E, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(common, 'EVENTS_DIR', tmp_path)
    monkeypatch.setattr(E, 'registry', lambda: {})
    monkeypatch.setattr(E, 'outfall_registry', lambda rows=None: {})
    it = iter(snapshots)
    monkeypatch.setattr(E, 'fetch_snapshot', lambda args: next(it))
    common.write_events(E.SOURCE_ID, saved)
    path = tmp_path / (E.SOURCE_ID + '.json')
    return lambda: (E.main([]), json.loads(path.read_text()))


def failure(key='edmr-2025-03-155', error='HTTP 500 at cedatareporting.pa.gov'):
    return {'partition': key, 'error': error, 'attempts': 1, 'failed_at': '2026-11-29T21:00:00+00:00',
            'next_retry_at': '2026-11-30T03:00:00+00:00'}


def test_partitions_left_by_the_read_budget_do_not_fail_the_run(tmp_path, monkeypatch):
    run = setup(tmp_path, monkeypatch, [snap(pending=['edmr-2024-01-155', 'edmr-2024-01-162'])])
    code, doc = run()
    assert code == 0 and doc['ok'] is False and doc['count'] > 0
    assert "2 of DEP's monthly reports are left for the next runs" in doc['error']
    assert doc['meta']['pending_partitions'] == ['edmr-2024-01-155', 'edmr-2024-01-162']


def test_a_replay_that_cannot_read_a_partition_still_fails(tmp_path, monkeypatch):
    run = setup(tmp_path, monkeypatch, [snap(pending=['unread'], replay=True, reads=0)])
    assert run()[0] == 1


def test_a_failed_partition_fails_three_runs_then_stands_and_health_stays_false(tmp_path, monkeypatch):
    run = setup(tmp_path, monkeypatch, [snap(failures=[failure()]) for _ in range(4)])
    codes = [run() for _ in range(4)]
    assert [c for c, _ in codes] == [1, 1, 0, 0]
    doc = codes[-1][1]
    assert doc['ok'] is False and doc['meta']['gap_ledger']['edmr-2025-03-155']['cause'] == 'http-500'
    (b,) = doc['meta']['barriers']
    assert b['barrier'] == 'DEP report not read' and b['items'][0]['label'] == 'March 2025, SERO'
    assert b['items'][0]['reason'] == ("DEP's report server returned an error (HTTP 500). We ask again after 03:00 UTC "
                                       "on Nov. 30.")
    assert b['note'] == ("1 of DEP's monthly regional reports was not read. Each is listed with what happened and when "
                         "we ask again.")
    assert doc['error'] == ("Some of DEP's monthly reports were not read. DEP's report server returned an error "
                            "(HTTP 500): March 2025, SERO. We ask again after 03:00 UTC on Nov. 30.")


def test_a_new_failure_beside_a_standing_one_fails_the_run(tmp_path, monkeypatch):
    two = [failure(), failure('edmr-2025-04-196', 'ReadTimeout at cedatareporting.pa.gov')]
    run = setup(tmp_path, monkeypatch, [snap(failures=[failure()])] * 3 + [snap(failures=two)])
    codes = [run()[0] for _ in range(4)]
    assert codes == [1, 1, 0, 1]


def test_older_months_are_read_again_on_days_spread_over_a_week(monkeypatch):
    seen = {}

    def capture(source_id, jobs, *a, **kw):
        seen['jobs'] = list(jobs)
        return snap()
    monkeypatch.setattr(C, 'partitions', capture)
    monkeypatch.setattr(E, 'outfall_registry', lambda: {'x': {}})
    E.fetch_snapshot(type('A', (), {'since': 2024, 'from_raw': False, 'file_dir': None, 'refresh': False,
                                    'budget': 12})())
    ages = {key: age for key, _, age in seen['jobs']}
    old = [a for a in ages.values() if a > 21600]
    recent = [a for a in ages.values() if a <= 21600]
    assert len(recent) == 18 and set(recent) == {21600}
    assert min(old) >= 30 * 86400 and max(old) < 38 * 86400 and len(set(old)) >= 6
    # the offset is the partition's own: the same key gets the same age on every run
    E.fetch_snapshot(type('A', (), {'since': 2024, 'from_raw': False, 'file_dir': None, 'refresh': False,
                                    'budget': 12})())
    assert {key: age for key, _, age in seen['jobs']} == ages
