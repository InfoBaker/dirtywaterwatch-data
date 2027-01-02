"""The waters step's time: no checkpoint in a run with a wall, the place pass's own end, the place pass's share of the
wall, one request a second with the deadline checked just before each request, and the two count lines after the
NHDPlus pass."""
import re
from collections import Counter
from types import SimpleNamespace

import pytest

from ingest import waters_from_nhd as N


@pytest.fixture(autouse=True)
def no_network(monkeypatch, tmp_path):
    """No request leaves: every requests call fails the test; the caches are empty folders."""
    def refuse(*a, **k):
        raise AssertionError("a request was made")
    monkeypatch.setattr(N.requests, "post", refuse)
    monkeypatch.setattr(N.requests, "get", refuse)
    monkeypatch.setattr(N.requests.Session, "get", refuse)
    monkeypatch.setattr(N, "CACHE_DIR", tmp_path / "nhd-waters")
    monkeypatch.setattr(N.WX, "CACHE_DIR", tmp_path / "osm-waters")
    monkeypatch.setattr(N.time, "sleep", lambda s: None)


# ---------------------------------------------------------------- A: no checkpoint in a run with --wall-s

def _checkpoint_run(monkeypatch, wall_s):
    writes = []
    monkeypatch.setattr(N, "assign_slugs", lambda *a, **k: None)
    monkeypatch.setattr(N, "finish_rows", lambda rows: rows)
    monkeypatch.setattr(N, "skipped_list", lambda r: [])
    monkeypatch.setattr(N, "write_output", lambda *a, **k: writes.append(len(a[0])) or {"written": len(a[0])})
    run = SimpleNamespace(feats={}, last_written=0, checkpoint_writes=0, checkpoint_s=0.0, existing={}, rows=[],
                          skipped_reason={}, args=SimpleNamespace(wall_s=wall_s),
                          http=SimpleNamespace(fetched={}, cached={}, failed={}))
    return run, writes


def _build_and_checkpoint(run, rounds):
    for r in range(rounds):                               # CHECKPOINT_EVERY new records each round
        for i in range(N.CHECKPOINT_EVERY):
            k = r * N.CHECKPOINT_EVERY + i
            run.feats[("line", "NY", str(k))] = {"slug": f"w{k}-ny"}
        N.Run.checkpoint(run, r, rounds)


def test_a_run_with_a_wall_writes_no_checkpoint(monkeypatch):
    run, writes = _checkpoint_run(monkeypatch, 300.0)
    _build_and_checkpoint(run, 6)
    assert writes == [] and run.checkpoint_writes == 0 and run.checkpoint_s == 0.0
    assert N.pass_lines(6, 6, 0, run.checkpoint_writes, run.checkpoint_s, 1.0, 0, 0)[0] == \
        "NHD pass: 6 of 6 targets reached, 0 requests, 0 checkpoint writes in 0 s, 1 s in all"


def test_a_run_without_a_wall_checkpoints_every_25_records(monkeypatch):
    run, writes = _checkpoint_run(monkeypatch, None)
    _build_and_checkpoint(run, 3)
    assert writes == [25, 50, 75] and run.checkpoint_writes == 3
    assert not hasattr(N, "CHECKPOINT_MIN_S")


# ---------------------------------------------------------------- C: the place pass has its own end

def _answer():
    return SimpleNamespace(status_code=200, headers={}, json=lambda: {"features": []}, text="",
                           raise_for_status=lambda: None)


def _place_run(monkeypatch, place_budget, client_end, now=5000.0, net_end=None, queue_done=None):
    clock = [now]
    ends = []
    monkeypatch.setattr(N.time, "monotonic", lambda: clock[0])
    http = N.Http(deadline=client_end, deadline_reason="--budget-s used", nldi_log=N.CACHE_DIR / "nldi.json")
    sent = []
    monkeypatch.setattr(http.session, "get", lambda *a, **k: sent.append(a) or _answer())

    def resolve(nhd, t, lon, lat):
        ends.append(nhd.http.deadline)
        if lon == -70.0:                                  # answered from the cache
            return {"type": "line", "gnis_id": "9", "gnis_name": "Mill Creek"}, "NLDI (cached)"
        nhd.http.get("nldi", "https://example.invalid/nldi", {"lon": lon})   # needs a request
        return None, "no NHDPlus water of the name here"

    monkeypatch.setattr(N, "resolve_point", resolve)
    t = {"key": "pa:mill creek", "name": "Mill Creek", "state": "PA"}
    row = {"how": ["the first place"], "_recs": [], "slugs": ["mill-creek-pa"], "reason": "x"}
    def places(t, row):                                   # building the queue takes time
        if queue_done is not None:
            clock[0] = queue_done
        return [(-70.0, 41.0, 2, 2), (-71.0, 42.0, 0, 1)]

    run = SimpleNamespace(args=SimpleNamespace(place_budget=place_budget), net_end=net_end,
                          nhd=SimpleNamespace(http=http),
                          feats={("line", "PA", "9"): {"_existing": "mill-creek-pa-2"}}, place_geoms=lambda row: [],
                          uncovered_places=places)
    run.place_one = lambda *a: N.Run.place_one(run, *a)
    run.ends = ends
    return run, http, sent, t, row


def test_c_the_place_pass_asks_after_the_client_end_has_passed(monkeypatch):
    run, http, sent, t, row = _place_run(monkeypatch, 30.0, client_end=4000.0)
    N.Run.place_pass(run, [(t, row)])
    assert len(sent) == 1 and http.requests == 1          # the place that needs a request gets it
    assert run.place_stats["resolved"] == 2
    assert row["places_failed"] == [{"lon": -71.0, "lat": 42.0, "reason": "no NHDPlus water of the name here"}]
    assert (http.deadline, http.deadline_reason) == (4000.0, "--budget-s used")    # put back


def test_c_a_place_budget_of_0_asks_nothing_and_resolves_cached_places(monkeypatch):
    run, http, sent, t, row = _place_run(monkeypatch, 0.0, client_end=4000.0)
    N.Run.place_pass(run, [(t, row)])
    assert sent == [] and http.requests == 0
    assert run.place_stats["resolved"] == 1 and row["slugs"] == ["mill-creek-pa", "mill-creek-pa-2"]
    assert row["places_failed"] == [{"lon": -71.0, "lat": 42.0,
                                     "reason": "not tried this run (--place-budget 0 s used)"}]
    assert (http.deadline, http.deadline_reason) == (4000.0, "--budget-s used")


def test_c_the_place_pass_end_is_taken_after_its_queue_is_built(monkeypatch):
    # the wall's end at 110, the queue done at 111: no request is started
    run, http, sent, t, row = _place_run(monkeypatch, 120.0, client_end=90.0, now=100.0, net_end=110.0,
                                         queue_done=111.0)
    N.Run.place_pass(run, [(t, row)])
    assert sent == [] and http.requests == 0 and run.ends == [111.0, 111.0]
    assert row["places_failed"] == [{"lon": -71.0, "lat": 42.0, "reason": "not tried this run (--wall-s used)"}]
    # the wall's end at 130, the queue done at 111: the client's end is 130, not later
    run, http, sent, t, row = _place_run(monkeypatch, 120.0, client_end=90.0, now=100.0, net_end=130.0,
                                         queue_done=111.0)
    N.Run.place_pass(run, [(t, row)])
    assert run.ends == [130.0, 130.0] and len(sent) == 1
    assert (http.deadline, http.deadline_reason) == (90.0, "--budget-s used")


# ---------------------------------------------------------------- D: the place pass's share of the wall

@pytest.mark.parametrize("targets_s,end", [(60.0, 180.0), (93.0, 191.0), (186.0, 222.0)])
def test_d_the_nhd_end_leaves_the_place_pass_a_third_of_what_is_left(targets_s, end):
    # --budget-s 150 --wall-s 300 (--finish-s 60): the run's end is 240 s after the start
    deadline, why = N.nhd_deadline(targets_s, 150.0, 240.0, 120.0)
    assert deadline == pytest.approx(end)
    assert why == "--wall-s used, less the place pass's share"


def test_d_the_share_is_at_most_the_place_budget_and_the_budget_end_can_be_earlier():
    assert N.nhd_deadline(0.0, 150.0, 900.0, 120.0) == (150.0, "--budget-s used")   # 780 s by the wall, 150 first
    assert N.nhd_deadline(0.0, None, 900.0, 120.0) == (780.0, "--wall-s used, less the place pass's share")
    assert N.nhd_deadline(250.0, 150.0, 240.0, 120.0) == (240.0, "--wall-s used")   # nothing left, no share


def test_d_a_negative_place_budget_leaves_the_end_at_the_wall():
    assert N.nhd_deadline(100.0, None, 240.0, -30.0) == (240.0, "--wall-s used")


def test_d_without_the_wall_nothing_changes():
    assert N.nhd_deadline(60.0, 150.0, None, 120.0) == (210.0, "--budget-s used")
    assert N.nhd_deadline(60.0, None, None, 120.0) == (None, "--budget-s used")


def test_d_the_stop_reason_reads_in_public_voice():
    text, found = N.public_voice(f"{N.NOT_REACHED} (--wall-s used, less the place pass's share); the next run resumes",
                                 "2027-01-01")
    assert found == ["(--wall-s used, less the place pass's share)"] and "time or request limit" in text


# ---------------------------------------------------------------- E: one request a second

def test_e_one_request_a_second(monkeypatch):
    assert N.PAUSE_S == 1.0
    slept = []
    monkeypatch.setattr(N.time, "sleep", slept.append)
    monkeypatch.setattr(N.time, "time", lambda: 7000.0)
    http = N.Http(nldi_log=N.CACHE_DIR / "nldi.json")
    monkeypatch.setattr(http.session, "get", lambda *a, **k: _answer())
    http.get("epa", "https://example.invalid/a", {"x": 1})
    http.get("epa", "https://example.invalid/b", {"x": 2})
    assert slept == [1.0] and http.requests == 2


def _clocked_http(monkeypatch, deadline):
    clock = [100.0]
    monkeypatch.setattr(N.time, "time", lambda: clock[0])
    monkeypatch.setattr(N.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(N.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    http = N.Http(deadline=deadline, nldi_log=N.CACHE_DIR / "nldi.json")
    http.last = 100.0                                     # the last request went at 100
    sent = []
    monkeypatch.setattr(http.session, "get", lambda *a, **k: sent.append(clock[0]) or _answer())
    return http, sent


def test_e_the_deadline_is_checked_after_the_pause(monkeypatch):
    http, sent = _clocked_http(monkeypatch, 100.75)
    with pytest.raises(N.BudgetExhausted):
        http.get("nldi-position", "https://example.invalid/a", {"x": 1})
    assert sent == [] and http.requests == 0
    assert not (N.CACHE_DIR / "nldi.json").exists()       # the NLDI hour log is unchanged
    http, sent = _clocked_http(monkeypatch, 102.0)
    http.get("nldi-position", "https://example.invalid/b", {"x": 2})
    assert len(sent) == 1 and sent[0] >= 101.0 and http.requests == 1


@pytest.mark.parametrize("wakes,sent", [(108.0, False), (106.0, True)])
def test_e_a_wait_for_the_nldi_hour_limit_that_passes_the_deadline_sends_nothing(monkeypatch, wakes, sent):
    clock = [100.0]
    monkeypatch.setattr(N.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(N.time, "sleep", lambda s: clock.__setitem__(0, wakes))
    log = N.CACHE_DIR / "nldi.json"
    log.parent.mkdir(parents=True, exist_ok=True)
    now = 10_000.0
    monkeypatch.setattr(N.time, "time", lambda: now)
    log.write_text(N.json.dumps([now - 3595.0] + [now - 10.0] * 2))      # full: the oldest ages out in 5 s
    http = N.Http(deadline=107.0, nldi_log=log, nldi_per_hour=3)
    if sent:
        http.spend("nldi-position")
        assert http.requests == 1 and N.json.loads(log.read_text())[-1] == now      # noted and counted
    else:
        with pytest.raises(N.BudgetExhausted):
            http.spend("nldi-position")
        assert http.requests == 0 and len(N.json.loads(log.read_text())) == 3


# ---------------------------------------------------------------- F: the two lines after the NHDPlus pass

def test_f_the_two_lines_hold_counts_and_fixed_labels_only():
    a, b = N.pass_lines(603, 12136, 0, 2, 9.4, 151.6, 51234, 116709)
    assert a == "NHD pass: 603 of 12136 targets reached, 0 requests, 2 checkpoint writes in 9 s, 152 s in all"
    assert b == "not reached: 11533 targets carrying 51234 of 116709 event names"
    for line in (a, b):
        assert re.fullmatch(r"[A-Za-z :,]*", re.sub(r"\d+", "", line))   # no name, address or path
        assert "/" not in line and "@" not in line
