"""Pacing of the readers that ask EPA ECHO (ingest/echo_pacing.py, 2026-12-09).

1. Spread renewals. Indiana's and West Virginia's readers kept each answer for a week and renewed every one on the same
   day: once a week a run asked ECHO for all of them (216 s and an HTTP 429 three times for IN0020770 84165 in refresh
   48199942388, 2026-12-09). Each key now renews on a day of its own; answers cached before the change renew on their
   key's day on or after the day the old rule would have renewed them, so no run after the change asks for much more
   than a seventh of the keys plus the keys that are new, and the request budget still holds.
2. Too many requests. An HTTP 429 is waited out as its Retry-After asks (seconds or an HTTP date), at most 60 s a wait
   and 180 s a run; without the header 15, 30 and 60 s; any other failure 3, 6 and 9 s as before. A failed pair still
   uses its earlier answer and still makes the run not ok.
3. Review 2026-12-09 (Luna): a stop never leaves a unit with nothing in an ok run (P1); no Retry-After value escapes
   the retry handler (P2); the request budgets count every HTTP try, retries included (P2).
4. Follow-ups (its re-read and the first round's notes): a state-file year with no earlier read that the wall clock or
   the download budget leaves unread is failed; the budgets count the requests the shared transport sends after a
   plain 403 (its proxy tiers); no wait after a failed try when the budget leaves no further request; New Jersey's
   permits renew on days of their own; a 503's Retry-After is waited out as a 429's.
5. Follow-ups (the evening of 2026-12-09): West Virginia pauses between permits, never after the last; New Jersey's
   permits with no cached answer are first asked three a day, and each not yet asked fails the run.

Synthetic permits, fixed days and stand-in answers throughout; nothing is asked of EPA."""
from __future__ import annotations

import json
import math
from collections import Counter
from datetime import UTC, date, datetime, timedelta

import pytest
import requests

import common
from ingest import echo_cso_dmr_monthly as MA
from ingest import echo_dmr_cso_states as ST
from ingest import echo_pacing as P
from ingest import in_echo_cso_monthly as IN
from ingest import nj_echo_monthly as NJ
from ingest import wv_echo_cso_monthly as WV
from tests.test_echo_dmr_cso_states import _doc, _reg_rows, _run, env  # noqa: F401 (env is a fixture)
from tests.test_ingest_in import _registry, _results

READERS = (IN, WV, MA, NJ, ST)
D = date(2026, 12, 9)                       # the day of the last burst: every cached answer fetched then
PARAMS = ("84165", "50037", "74063")


@pytest.fixture(autouse=True)
def fresh_throttles():
    for m in READERS:
        m.THROTTLE.reset()
    for m in (IN, WV):
        m.REQUESTS.reset(None)
    yield
    for m in READERS:
        m.THROTTLE.reset()
    for m in (IN, WV):
        m.REQUESTS.reset(None)


@pytest.fixture
def slept(monkeypatch):
    waits = []
    monkeypatch.setattr(P.time, "sleep", lambda s: waits.append(s))
    return waits


def per_day_max(keys) -> int:
    return max(Counter(P.offset(k, 7) for k in keys).values())


# ------------------------------------------------------------------------------------------------ 1. the renewal day

def test_a_keys_day_is_stable_and_a_week_apart():
    # sha1 of the key, never Python's salted hash(): the same day on every run and machine
    assert P.offset("IN0020770-84165", 7) == 5 and P.offset("WV0023094", 7) == 0
    for n in range(200):
        key = f"IN{n:07d}-84165"
        mine = P.offset(key, 7)
        for fetched in (D + timedelta(days=i) for i in range(10)):
            renew = P.renew_on(key, fetched, 7)
            assert fetched < renew <= fetched + timedelta(days=7)
            assert renew.toordinal() % 7 == mine
            if fetched.toordinal() % 7 == mine:            # asked on its own day: next asked a week later
                assert renew == fetched + timedelta(days=7)


def test_an_answer_cached_before_the_spread_renews_on_its_day_on_or_after_the_old_rule():
    for n in range(200):
        key = f"IN{n:07d}-50037"
        renew = P.renew_on(key, D, 7, spread=False)
        assert D + timedelta(days=8) <= renew <= D + timedelta(days=14)     # the old rule: asked when 8 days old
        assert renew.toordinal() % 7 == P.offset(key, 7)
        wv = P.renew_on(key, D, 7, spread=False, old_due=D + timedelta(days=7))
        assert D + timedelta(days=7) <= wv <= D + timedelta(days=13)
    # a cycle under a day renews every run (the tests' CACHE_DAYS = -1)
    assert P.renew_on("x", D, -1) == date.min and P.renew_on("x", D, 0, spread=False) == date.min


# ------------------------------------------------------------------------------------------------ Indiana's runs

def _in_registry(permits):
    return {(p, "1"): {"npdes_permit": p, "outfall": "001", "state": "IN", "outfall_kind": "cso",
                       "outfall_status": "active (IDEM layer)", "lat": 41.0, "lon": -86.0, "county": "LaPorte"}
            for p in permits}


def _in_env(tmp_path, monkeypatch, permits):
    monkeypatch.setattr(IN, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path / "events")
    monkeypatch.setattr(IN, "write_events", lambda sid, recs, **kw: common.write_events(
        sid, recs, path=tmp_path / "events" / f"{sid}.json", **kw))
    monkeypatch.setattr(IN, "registry_outfalls", lambda rows=None: _in_registry(permits))
    monkeypatch.setattr(IN, "dischargers", lambda state="IN": {})
    monkeypatch.setattr(IN, "SLEEP_S", 0)
    asked = []
    empty = {"Message": "Success", "CWPName": "EXAMPLE", "StartDate": "01/01/2025", "PermFeatures": []}
    monkeypatch.setattr(IN, "fetch", lambda p, code, since: (asked.append(f"{p}-{code}") or empty, "live"))
    return asked


def _legacy_cache(path, keys, fetched):
    """The cache as the reader left it before the change: every answer fetched on one day, no spread mark."""
    empty = IN.compact({"Message": "Success", "CWPName": "EXAMPLE", "StartDate": "01/01/2025", "PermFeatures": []})
    common.write_json(path, {"answers": {k: {"fetched": fetched.isoformat(), "since": "2025-01-01", "results": empty}
                                         for k in keys}})


@pytest.mark.parametrize("lands", [0, 1, 3, 6, 7, 8])
def test_no_indiana_run_after_the_change_asks_much_more_than_a_seventh_plus_new_keys(tmp_path, monkeypatch, lands):
    """90 permits (270 keys) all fetched on 2026-12-09 under the old rule; the change lands `lands` days later. Every
    day runs twice (the refresh is hourly); six permits join on day 20. No run asks more than the most keys any one
    day holds (within half again of a seventh) plus the keys that are new that day; the second run of a day asks
    nothing; the run's request budget is never passed; every answer is renewed within a week from its first renewal,
    and the answers cached before the change within 14 days of their fetch."""
    permits = [f"IN{n:07d}" for n in range(100, 190)]
    later = [f"IN{n:07d}" for n in range(190, 196)]
    keys = [f"{p}-{c}" for p in permits for c in PARAMS]
    new_keys = [f"{p}-{c}" for p in later for c in PARAMS]
    share = len(keys) / 7
    cap = per_day_max(keys + new_keys)
    assert cap <= math.ceil(1.5 * share)
    reg = list(permits)
    asked = _in_env(tmp_path, monkeypatch, reg)
    _legacy_cache(IN.CACHE_FILE, keys, D)
    last_asked = {k: D for k in keys}
    for day in (D + timedelta(days=i) for i in range(lands, lands + 36)):
        joined = 0
        if day == D + timedelta(days=lands + 20):
            reg.extend(later)
            joined = len(new_keys)
        for run in (1, 2):
            asked.clear()
            assert IN.main(["--since", "2025-01-01"], today=day) == 0
            assert len(asked) <= IN.MAX_LIVE_REQUESTS and len(set(asked)) == len(asked)
            if run == 2:
                assert asked == [], day
                continue
            assert len(asked) <= cap + joined, (day, len(asked))
            for k in asked:
                gap = (day - last_asked[k]).days if k in last_asked else None
                if k in keys and last_asked[k] == D:
                    assert 8 <= gap <= 14                  # the old rule's day (8 days old) or up to six days later
                elif gap is not None:
                    assert gap <= 7
                last_asked[k] = day
    # in the last fortnight every key, the new ones too, was asked at least once a week
    end = D + timedelta(days=lands + 35)
    assert all((end - last_asked[k]).days < 7 for k in keys + new_keys)
    doc = json.loads(IN.CACHE_FILE.read_text())["answers"]
    assert all(e.get("spread") is True for e in doc.values())


def test_the_request_budget_holds_when_every_answer_is_due_and_then_they_spread(tmp_path, monkeypatch):
    """A cache whose answers are all long overdue (a changed --since, a long outage): the first run asks the budget,
    the next runs of the day the rest, then nothing, and from the next day on no more than a day's keys."""
    permits = [f"IN{n:07d}" for n in range(100, 190)]
    keys = [f"{p}-{c}" for p in permits for c in PARAMS]
    asked = _in_env(tmp_path, monkeypatch, permits)
    _legacy_cache(IN.CACHE_FILE, keys, D - timedelta(days=60))
    counts = []
    for day in [D] * 4 + [D + timedelta(days=i) for i in range(1, 15)]:
        asked.clear()
        assert IN.main(["--since", "2025-01-01"], today=day) == 0
        counts.append(len(asked))
    assert counts[:4] == [120, 120, 30, 0] and IN.MAX_LIVE_REQUESTS == 120
    assert max(counts[4:]) <= per_day_max(keys) and sum(counts[4:]) == 2 * len(keys)


def test_the_existing_budget_run_still_asks_the_never_fetched_key_first(tmp_path, monkeypatch):
    """The pins of test_the_dmr_cache_is_compact_and_a_run_keeps_to_its_request_budget, with answers in both shapes."""
    c = IN.compact(_results()[("IN0000004", "84165")])
    today = date(2026, 11, 14)
    cache = {"IN0000004-84165": {"fetched": "2026-11-14", "since": "2025-01-01", "results": c, "spread": True},
             "IN0000004-50037": {"fetched": "2026-10-01", "since": "2025-01-01", "results": c}}
    assert IN.cached(cache, "IN0000004", "84165", date(2025, 1, 1), today)[1].startswith("cache (fetched 2026-11-14;")
    assert IN.cached(cache, "IN0000004", "50037", date(2025, 1, 1), today) == (None, None)
    monkeypatch.setattr(IN, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path / "events")
    monkeypatch.setattr(IN, "write_events", lambda sid, recs, **kw: common.write_events(
        sid, recs, path=tmp_path / "events" / f"{sid}.json", **kw))
    common.write_json(IN.CACHE_FILE, {"answers": cache})
    monkeypatch.setattr(IN, "registry_outfalls", lambda rows=None: _registry())
    monkeypatch.setattr(IN, "MAX_LIVE_REQUESTS", 1)
    monkeypatch.setattr(IN, "SLEEP_S", 0)
    asked = []
    monkeypatch.setattr(IN, "fetch", lambda p, code, since: (asked.append(code) or _results()[(p, code)], "live"))
    assert IN.main(["--since", "2025-01-01"], today=today) == 0
    assert asked == ["74063"]
    doc = json.loads((tmp_path / "events" / "in-echo-dmr-cso.json").read_text())
    assert doc["meta"]["fetch"]["IN0000004-50037"] == ("stale cache (fetched 2026-10-01; not asked this run: request "
                                                        "budget)")
    assert json.loads(IN.CACHE_FILE.read_text())["answers"]["IN0000004-74063"]["spread"] is True


# ------------------------------------------------------------------------------------------------ West Virginia's runs

def test_west_virginia_spreads_its_permits_and_its_old_cache_does_not_burst(tmp_path, monkeypatch):
    permits = [f"WV{n:07d}" for n in range(100, 161)]
    clock = [datetime(2026, 12, 9, 13, 0, tzinfo=UTC)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock[0]
    monkeypatch.setattr(WV, "datetime", Clock)
    monkeypatch.setattr(WV, "now_iso", lambda: clock[0].strftime("%Y-%m-%dT%H:%M:%SZ"))
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path)
    monkeypatch.setattr(WV, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(WV, "cso_outlets", lambda: {p: {"C002": {"npdes_permit": p, "outfall": "C002"}}
                                                    for p in permits})
    monkeypatch.setattr(WV.time, "sleep", lambda s: None)
    asked = []
    monkeypatch.setattr(WV, "fetch", lambda p, since: (asked.append(p) or {"CWPName": "EXAMPLE", "PermFeatures": []},
                                                       "live"))
    (tmp_path / "cache.json").write_text(json.dumps({"since": "2025-01-01", "permits": {
        p: {"name": "EXAMPLE", "lines": {}, "asked_at": "2026-12-09T12:00:00Z", "answered_at": "2026-12-09T12:00:00Z"}
        for p in permits}}))
    cap = per_day_max(permits)
    assert cap <= math.ceil(1.5 * len(permits) / 7)
    first = {}
    for i in range(0, 29):
        for hour in (13, 14):
            clock[0] = datetime(2026, 12, 9, hour, 0, tzinfo=UTC) + timedelta(days=i)
            asked.clear()
            assert WV.main([]) == 0
            assert len(asked) <= cap and (hour == 13 or asked == [])
            for p in asked:
                first.setdefault(p, i)
    # the old rule asked every permit on 2026-12-16; now each on its own day from then to 2026-12-22, then weekly
    assert all(7 <= first[p] <= 13 for p in permits) and len(first) == len(permits)
    cache = json.loads((tmp_path / "cache.json").read_text())["permits"]
    assert all(e["spread"] is True for e in cache.values())
    assert all(WV.renews_on(e, p) > date(2026, 12, 9) + timedelta(days=28) for p, e in cache.items())


# ------------------------------------------------------------------------------------------------ 2. the waits

def test_retry_after_reads_seconds_and_http_dates():
    now = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)
    assert P.retry_after_s("7", now) == 7 and P.retry_after_s(" 12 ", now) == 12
    assert P.retry_after_s("Wed, 09 Dec 2026 10:00:30 GMT", now) == 30
    assert P.retry_after_s("Wed, 09 Dec 2026 09:59:00 GMT", now) == 0          # a date already past
    for bad in (None, "", "soon", "-5", "1.5", "Wed, 99 Dec 2026"):
        assert P.retry_after_s(bad, now) is None


class Answer:
    """A stand-in answer: its status, headers and JSON body."""
    def __init__(self, status=200, js=None, headers=None, url=IN.URL):
        self.status_code, self.js, self.headers, self.url = status, js, headers or {}, url
        self.content = json.dumps(js or {"note": "Jane Example asked you to slow down"}).encode()

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error for Jane Example", response=self)

    def json(self):
        return self.js


def too_many(after=None):
    return Answer(429, headers={"Retry-After": after} if after is not None else {})


def test_a_429_waits_as_its_header_asks_and_other_failures_wait_as_before():
    t = P.Throttle()
    assert t.wait_s(requests.HTTPError(response=too_many("7")), 0) == 7
    assert [t.wait_s(requests.HTTPError(response=too_many()), i) for i in range(3)] == [15, 30, 60]
    assert all(w > (3, 6, 9)[i] for i, w in enumerate(P.THROTTLE_BACKOFF_S))
    t = P.Throttle()
    assert [t.wait_s(requests.HTTPError(response=Answer(500)), i) for i in range(3)] == [3, 6, 9]
    assert [t.wait_s(requests.ReadTimeout("slow"), i) for i in range(3)] == [3, 6, 9]
    assert [t.wait_s(ValueError("answer not Success"), i) for i in range(3)] == [3, 6, 9]
    assert t.waited == 0 and not t.spent
    # the header in another case, as a requests answer gives it
    cid = requests.structures.CaseInsensitiveDict({"retry-after": "4"})
    assert P.Throttle().wait_s(requests.HTTPError(response=Answer(429, headers=cid)), 0) == 4


def test_a_pause_longer_than_the_cap_is_not_waited_and_stops_the_run():
    t = P.Throttle()
    assert t.wait_s(requests.HTTPError(response=too_many("3600")), 0) == 0 and t.spent
    assert t.stop == ("HTTP 429 asking for a pause of 3600 s, longer than the 60 s this reader waits; nothing more "
                      "asked this run")
    later = (datetime.now(UTC) + timedelta(hours=2)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    t = P.Throttle()
    assert t.wait_s(requests.HTTPError(response=too_many(later)), 0) == 0 and t.spent
    t = P.Throttle()
    assert t.wait_s(requests.HTTPError(response=too_many("60")), 0) == 60 and not t.spent     # the cap itself is waited


def test_a_run_waits_at_most_its_allowance_on_429_answers():
    t = P.Throttle()
    waits = [t.wait_s(requests.HTTPError(response=too_many("50")), 0) for _ in range(5)]
    assert waits == [50, 50, 50, 0, 0] and t.waited == 150 <= P.RUN_THROTTLE_CAP_S and t.spent
    assert "the run's 180 s of waiting on them is spent" in t.stop
    t.reset()
    assert not t.spent and t.waited == 0


def _fetchers(monkeypatch):
    """Each per-permit reader's fetch, with its raw saves kept off disk: name -> call."""
    for m in (IN, MA, NJ):
        monkeypatch.setattr(m, "save_raw", lambda *a, **k: None)
    since = date(2025, 1, 1)
    return {"IN": lambda: IN.fetch("IN0000004", "84165", since),
            "WV": lambda: WV.fetch("WV0000003", since),
            "MA": lambda: MA.fetch("MA0101613", "51484", since, MA.Budget()),
            "NJ": lambda: NJ.fetch("NJ0108880", since)}


OK_BODY = {"Results": {"Message": "Success", "CWPName": "EXAMPLE", "StartDate": "01/01/2025", "PermFeatures": []}}


@pytest.mark.parametrize("reader", ["IN", "WV", "MA", "NJ"])
def test_each_reader_waits_out_a_429_then_reads_the_answer(monkeypatch, slept, reader):
    answers = [too_many("7"), Answer(200, OK_BODY)]
    monkeypatch.setattr(requests, "get", lambda url, **kw: answers.pop(0))
    res, how = _fetchers(monkeypatch)[reader]()
    assert how == "live" and res["Message"] == "Success" and slept == [7]


@pytest.mark.parametrize("reader", ["IN", "WV", "MA", "NJ"])
def test_each_reader_backs_off_longer_on_a_429_without_the_header_and_still_fails(monkeypatch, slept, reader):
    calls = []
    monkeypatch.setattr(requests, "get", lambda url, **kw: calls.append(url) or too_many())
    res, how = _fetchers(monkeypatch)[reader]()
    assert res is None and how.startswith("failed (") and "429" in how and "Jane" not in how
    assert slept == [15, 30, 60] and len(calls) == 3


@pytest.mark.parametrize("reader", ["IN", "WV", "MA", "NJ"])
def test_each_reader_asks_nothing_more_once_the_run_has_stopped(monkeypatch, slept, reader):
    calls = []
    monkeypatch.setattr(requests, "get", lambda url, **kw: calls.append(url) or too_many("900"))
    fetch = _fetchers(monkeypatch)[reader]
    res, how = fetch()
    assert res is None and "429" in how and slept == [] and len(calls) == 1
    res, how = fetch()
    assert res is None and len(calls) == 1 and "pause of 900 s" in how
    assert how.startswith("not asked (ECHO HTTP 429" if reader == "MA" else "failed (not asked: ECHO HTTP 429")


@pytest.mark.parametrize("reader", ["IN", "WV", "MA", "NJ"])
def test_other_failures_still_wait_three_six_and_nine_seconds(monkeypatch, slept, reader):
    monkeypatch.setattr(requests, "get", lambda url, **kw: Answer(503))
    res, how = _fetchers(monkeypatch)[reader]()
    assert res is None and "503" in how and slept == [3, 6, 9]


def test_the_state_files_head_waits_out_a_429_and_stops_past_the_cap(monkeypatch, slept):
    answers = [too_many("5"), Answer(200, headers={"Last-Modified": "Sun, 06 Dec 2026 02:06:12 GMT",
                                                   "Content-Length": "123"})]
    monkeypatch.setattr(ST.requests, "head", lambda url, **kw: answers.pop(0))
    assert ST.head("https://echo.epa.gov/x.zip") == (200, "Sun, 06 Dec 2026 02:06:12 GMT", 123, "ok")
    assert slept == [5]
    monkeypatch.setattr(ST.requests, "head", lambda url, **kw: too_many("7200"))
    assert ST.head("https://echo.epa.gov/x.zip") == (None, None, None, "HTTP 429") and slept == [5]
    assert ST.THROTTLE.spent


def test_once_the_state_files_reader_has_stopped_the_years_come_from_the_cache(env, monkeypatch):
    """FY2026 read before (cached), FY2027 never read: under a stop the cached year is read from the cache and the
    year with no earlier read is failed, so the run is not ok (review 2026-12-09 P1; this test had pinned ok)."""
    S, M, tmp = env
    assert _run(S, tmp, "KY") == 0
    n = len(_doc(tmp, "ky-echo-dmr-cso")["records"])
    asked = []
    monkeypatch.setattr(S, "head", lambda url: asked.append(url) or (200, "changed", 1, "ok"))
    S.THROTTLE.stop = "HTTP 429 asking for a pause of 3600 s, longer than the 60 s this reader waits; nothing more " \
                      "asked this run"
    assert S.run_state("KY", date(2025, 10, 1), date(2026, 11, 21), S.Budget(None, None), _reg_rows()) == 1
    doc = _doc(tmp, "ky-echo-dmr-cso")
    assert asked == [] and len(doc["records"]) == n and doc["ok"] is False
    assert doc["meta"]["fetch"]["FY2026"].startswith("stale cache (file of ") and \
        "not asked this run: EPA HTTP 429 asking for a pause of 3600 s" in doc["meta"]["fetch"]["FY2026"]
    assert doc["meta"]["fetch"]["FY2027"].startswith("failed (not asked: EPA HTTP 429 asking for a pause of 3600 s")


# ------------------------------------------------------------------------------------------------ a failure's meaning

def _in_main_env(tmp_path, monkeypatch, cache):
    monkeypatch.setattr(IN, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path / "events")
    monkeypatch.setattr(IN, "write_events", lambda sid, recs, **kw: common.write_events(
        sid, recs, path=tmp_path / "events" / f"{sid}.json", **kw))
    monkeypatch.setattr(IN, "registry_outfalls", lambda rows=None: _registry())
    monkeypatch.setattr(IN, "save_raw", lambda *a, **k: None)
    monkeypatch.setattr(IN, "SLEEP_S", 0)
    common.write_json(IN.CACHE_FILE, {"answers": cache})


def test_a_pair_that_fails_on_429s_keeps_its_earlier_answer_and_the_run_is_not_ok(tmp_path, monkeypatch, slept):
    old = {f"IN0000004-{c}": {"fetched": "2026-11-01", "since": "2025-01-01", "results": IN.compact(_results()[
        ("IN0000004", c)])} for c in PARAMS}
    _in_main_env(tmp_path, monkeypatch, old)
    monkeypatch.setattr(requests, "get", lambda url, params, **kw: (
        too_many() if params["parameter_code"] == "84165" else Answer(200, {"Results": _results()[
            ("IN0000004", params["parameter_code"])]})))
    assert IN.main(["--since", "2025-01-01"], today=D) == 1
    doc = json.loads((tmp_path / "events" / "in-echo-dmr-cso.json").read_text())
    assert doc["ok"] is False and "IN0000004-84165 failed (HTTP 429)" in doc["error"]
    assert doc["meta"]["fetch"]["IN0000004-50037"] == "live"
    # the earlier answer of the failed pair still counts: the August month's events come from it
    assert [r["source_record_id"] for r in doc["records"]] == ["IN0000004:002:2025-08"]
    assert doc["records"][0]["volume_text"].startswith("1 discharge event, 4 hours")
    assert [w for w in slept if w] == [15, 30, 60]       # SLEEP_S, 0 here, is slept between requests
    cache = json.loads(IN.CACHE_FILE.read_text())["answers"]
    assert cache["IN0000004-84165"]["fetched"] == "2026-11-01" and "spread" not in cache["IN0000004-84165"]


def test_a_429_past_the_cap_stops_the_run_and_the_pairs_not_asked_keep_their_answers(tmp_path, monkeypatch, slept):
    # 74063 never fetched: asked first and refused; the two others overdue and not asked
    old = {f"IN0000004-{c}": {"fetched": "2026-11-01", "since": "2025-01-01", "results": IN.compact(_results()[
        ("IN0000004", c)])} for c in ("84165", "50037")}
    _in_main_env(tmp_path, monkeypatch, old)
    calls = []
    monkeypatch.setattr(requests, "get", lambda url, params, **kw: calls.append(params["parameter_code"]) or
                        too_many("3600"))
    assert IN.main(["--since", "2025-01-01"], today=D) == 1
    doc = json.loads((tmp_path / "events" / "in-echo-dmr-cso.json").read_text())
    fetch = doc["meta"]["fetch"]
    assert calls == ["74063"] and slept == []
    assert fetch["IN0000004-74063"] == "failed (HTTP 429)"
    for c in ("84165", "50037"):
        assert fetch[f"IN0000004-{c}"] == ("stale cache (fetched 2026-11-01; not asked this run: ECHO HTTP 429 asking "
                                           "for a pause of 3600 s, longer than the 60 s this reader waits; nothing "
                                           "more asked this run)")
    assert doc["ok"] is False and doc["meta"]["not_asked_this_run"] == ["IN0000004-50037", "IN0000004-84165"]
    assert [r["source_record_id"] for r in doc["records"]] == ["IN0000004:002:2025-08"]
    assert "Jane" not in "".join(p.read_text() for p in tmp_path.rglob("*.json"))
    # the next run (the throttle reset) asks again
    monkeypatch.setattr(requests, "get", lambda url, params, **kw: calls.append(params["parameter_code"]) or Answer(
        200, {"Results": _results()[("IN0000004", params["parameter_code"])]}))
    assert IN.main(["--since", "2025-01-01"], today=D) == 0 and sorted(calls[1:]) == sorted(PARAMS)


# ------------------------------------------------------------------------------------------------ overdue before the change

def test_an_answer_the_old_rule_had_already_left_overdue_is_renewed_at_once():
    key = "IN0020770-84165"
    # fetched ten days before the change: the old rule's day (8 days old) came two days before it, so at once
    assert P.renew_on(key, D - timedelta(days=10), 7, spread=False, started=D) == D - timedelta(days=2)
    # the old rule's day on the change's day or later: spread as before
    for lands in range(0, 9):
        renew = P.renew_on(key, D, 7, spread=False, started=D + timedelta(days=lands))
        assert renew == P.renew_on(key, D, 7, spread=False) and renew >= D + timedelta(days=8)


def test_a_pair_failing_before_the_change_is_still_asked_every_run_and_the_run_stays_not_ok(tmp_path, monkeypatch):
    """270 answers fetched on 2026-12-09 and three whose asks have failed since 2026-11-29 (the old rule's day was
    2026-12-07). The change lands on 2026-12-10: its first run asks the three at once and nothing else; while they fail
    the run is not ok and each next run asks them again; the 270 wait for their own days."""
    permits = [f"IN{n:07d}" for n in range(100, 190)]
    keys = [f"{p}-{c}" for p in permits for c in PARAMS]
    # three whose own day, counted from the old rule's day, would come after the change: only the rule asks them now
    failing = [k for k in keys if P.renew_on(k, date(2026, 11, 29), 7, spread=False) > D + timedelta(days=1)][:3]
    assert len(failing) == 3
    asked = _in_env(tmp_path, monkeypatch, permits)
    _legacy_cache(IN.CACHE_FILE, keys, D)
    doc = json.loads(IN.CACHE_FILE.read_text())
    for k in failing:
        doc["answers"][k]["fetched"] = "2026-11-29"
    common.write_json(IN.CACHE_FILE, doc)
    empty = {"Message": "Success", "CWPName": "EXAMPLE", "StartDate": "01/01/2025", "PermFeatures": []}
    monkeypatch.setattr(IN, "fetch", lambda p, code, since: asked.append(f"{p}-{code}") or (
        (None, "failed (HTTP 503)") if f"{p}-{code}" in failing else (empty, "live")))
    day = D + timedelta(days=1)
    for run in range(3):
        asked.clear()
        assert IN.main(["--since", "2025-01-01"], today=day) == 1
        assert sorted(asked) == sorted(failing)
        events = json.loads((tmp_path / "events" / "in-echo-dmr-cso.json").read_text())
        assert events["ok"] is False and all(f"{k} failed (HTTP 503)" in events["error"] for k in failing)
        assert json.loads(IN.CACHE_FILE.read_text())["spread_since"] == "2026-12-10"
    monkeypatch.setattr(IN, "fetch", lambda p, code, since: (asked.append(f"{p}-{code}") or empty, "live"))
    asked.clear()
    assert IN.main(["--since", "2025-01-01"], today=day) == 0 and sorted(asked) == sorted(failing)
    asked.clear()
    assert IN.main(["--since", "2025-01-01"], today=day) == 0 and asked == []
    # the change's first day stays recorded: a later run never treats the 270 as overdue before it
    assert json.loads(IN.CACHE_FILE.read_text())["spread_since"] == "2026-12-10"


def test_west_virginia_asks_a_permit_overdue_before_the_change_at_once(tmp_path, monkeypatch):
    permits = [f"WV{n:07d}" for n in range(100, 161)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 10, 13, 0, tzinfo=UTC)
    monkeypatch.setattr(WV, "datetime", Clock)
    monkeypatch.setattr(WV, "now_iso", lambda: "2026-12-10T13:00:00Z")
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path)
    monkeypatch.setattr(WV, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(WV, "cso_outlets", lambda: {p: {"C002": {"npdes_permit": p, "outfall": "C002"}}
                                                    for p in permits})
    monkeypatch.setattr(WV.time, "sleep", lambda s: None)
    asked = []
    monkeypatch.setattr(WV, "fetch", lambda p, since: (asked.append(p) or {"CWPName": "EXAMPLE", "PermFeatures": []},
                                                       "live"))
    cache = {p: {"name": "EXAMPLE", "lines": {}, "asked_at": "2026-12-09T12:00:00Z"} for p in permits}
    cache[permits[0]]["asked_at"] = "2026-11-30T12:00:00Z"        # the old rule's day was 2026-12-07
    (tmp_path / "cache.json").write_text(json.dumps({"since": "2025-01-01", "permits": cache}))
    assert WV.main([]) == 0 and asked == [permits[0]]
    assert json.loads((tmp_path / "cache.json").read_text())["spread_since"] == "2026-12-10"


# ------------------------------------------------------------------------------------------------ 4. review 2026-12-09

@pytest.mark.parametrize("keep_previous", [True, False])
def test_a_stop_in_one_state_leaves_the_next_state_not_ok_when_a_year_has_no_earlier_read(env, monkeypatch, slept,
                                                                                         keep_previous):
    """P1: the state files reader's stop is shared by every state of a run. Ohio's first HEAD answers 429 asking for an
    hour; Kentucky, next, has FY2026 cached and FY2027 never read. Kentucky's run is not ok (FY2027 failed, not merely
    "not asked") and keeps FY2026's records: from its previous file, or, with none, written from the cached rows."""
    S, M, tmp = env
    assert _run(S, tmp, "KY") == 0
    n = len(_doc(tmp, "ky-echo-dmr-cso")["records"])
    assert n
    if not keep_previous:
        (tmp / "events" / "ky-echo-dmr-cso.json").unlink()
    heads = []
    monkeypatch.setattr(S.requests, "head", lambda url, **kw: heads.append(url) or too_many("3600"))
    monkeypatch.setattr(S.common, "load_outfall_registry", lambda *a, **k: _reg_rows())
    assert S.main(["--state", "OH", "--state", "KY", "--since", "2025-10-01"]) == 1
    assert len(heads) == 1 and "OH_FY2026" in heads[0] and slept == []
    oh = _doc(tmp, "oh-echo-dmr-cso")
    assert oh["ok"] is False and "HTTP 429" in oh["error"]
    ky = _doc(tmp, "ky-echo-dmr-cso")
    assert ky["ok"] is False and len(ky["records"]) == n
    fetch = ky["meta"]["fetch"]
    assert fetch["FY2026"].startswith("stale cache (file of ")
    assert fetch["FY2027"] == ("failed (not asked: EPA HTTP 429 asking for a pause of 3600 s, longer than the 60 s "
                               "this reader waits; nothing more asked this run); no earlier read")
    assert "FY2027" in ky["error"] and ky["meta"]["not_asked_this_run"] == ["FY2026"]


def test_a_stop_past_the_wall_clock_is_still_a_failure_for_a_year_with_no_earlier_read(env, monkeypatch):
    """P1: when the wall clock has also run out, a stop still makes a year with nothing to read failed."""
    S, M, tmp = env
    assert _run(S, tmp, "KY") == 0
    monkeypatch.setattr(S, "head", lambda url: pytest.fail("nothing is asked after a stop"))
    S.THROTTLE.stop = "HTTP 429 answers; the run's 180 s of waiting on them is spent, nothing more asked this run"
    expired = S.Budget(None, 1)
    expired.until = 0
    assert S.run_state("KY", date(2025, 10, 1), date(2026, 11, 21), expired, _reg_rows()) == 1
    assert _doc(tmp, "ky-echo-dmr-cso")["meta"]["fetch"]["FY2027"].startswith("failed (not asked: EPA HTTP 429")


HUGE = ("9" * 5000, "1" + "0" * 400)       # int() refuses the first (4,300 digits at most), float() the second


def test_retry_after_is_bounded_before_it_is_converted():
    """P2: a number is read only as ASCII digits; more than six (leading zeros aside) is longer than every cap and is
    never converted; anything else unreadable is no header. Nothing raises."""
    now = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)
    for big in (*HUGE, "1000000", "9" * 7):
        assert P.retry_after_s(big, now) == math.inf
    assert P.retry_after_s("999999", now) == 999999
    assert P.retry_after_s("0" * 5000 + "7", now) == 7 and P.retry_after_s(" 120 ", now) == 120
    for bad in ("inf", "nan", "-inf", "1e999", "1 20", "+30", "0x10", "²", "³⁰", "1_000", "x" * 100_000, b"30"):
        assert P.retry_after_s(bad, now) is None, bad
    # HTTP dates at the calendar's ends, with offsets that push them past it
    for when in ("Fri, 31 Dec 9999 23:59:59 -2359", "Mon, 01 Jan 0001 00:00:00 +2359", "Mon, 01 Jan 0001 00:00:00 GMT"):
        assert P.retry_after_s(when, now) is not None


@pytest.mark.parametrize("after", [*HUGE, "1000000", " 120 "])
def test_a_throttle_given_an_oversized_pause_stops_without_converting_it(after):
    t = P.Throttle()
    assert t.wait_s(requests.HTTPError(response=too_many(after)), 0) == 0 and t.spent and t.waited == 0
    pause = "120 s" if after.strip() == "120" else "more than 999999 s"
    assert t.stop == (f"HTTP 429 asking for a pause of {pause}, longer than the 60 s this reader waits; nothing more "
                      "asked this run")


@pytest.mark.parametrize("after", ["inf", "nan", "1e999", "1 20", "²"])
def test_an_unreadable_pause_is_no_header(after):
    t = P.Throttle()
    assert t.wait_s(requests.HTTPError(response=too_many(after)), 0) == 15 and not t.spent


def test_a_throttle_never_lets_a_parse_error_escape(monkeypatch):
    def broken(*a, **k):
        raise OverflowError("a parser that fails in a way not foreseen")
    monkeypatch.setattr(P, "retry_after_s", broken)
    t = P.Throttle()
    assert t.wait_s(requests.HTTPError(response=too_many("7")), 0) == 15 and not t.spent


@pytest.mark.parametrize("after", HUGE)
@pytest.mark.parametrize("reader", ["IN", "WV", "MA", "NJ"])
def test_each_reader_stops_on_an_oversized_retry_after_and_raises_nothing(monkeypatch, slept, reader, after):
    calls = []
    monkeypatch.setattr(requests, "get", lambda url, **kw: calls.append(url) or too_many(after))
    res, how = _fetchers(monkeypatch)[reader]()
    assert res is None and how.startswith("failed (") and "429" in how and len(calls) == 1 and slept == []
    assert {"IN": IN, "WV": WV, "MA": MA, "NJ": NJ}[reader].THROTTLE.spent


@pytest.mark.parametrize("after", HUGE)
def test_the_state_files_head_stops_on_an_oversized_retry_after_and_raises_nothing(monkeypatch, slept, after):
    monkeypatch.setattr(ST.requests, "head", lambda url, **kw: too_many(after))
    assert ST.head("https://echo.epa.gov/x.zip") == (None, None, None, "HTTP 429") and slept == [] and ST.THROTTLE.spent


def _in_live_env(tmp_path, monkeypatch, permits=None, cache=None):
    """Indiana's main with the real fetch: requests.get stands in for ECHO."""
    monkeypatch.setattr(IN, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path / "events")
    monkeypatch.setattr(IN, "write_events", lambda sid, recs, **kw: common.write_events(
        sid, recs, path=tmp_path / "events" / f"{sid}.json", **kw))
    monkeypatch.setattr(IN, "registry_outfalls", (lambda rows=None: _in_registry(permits)) if permits else
                        (lambda rows=None: _registry()))
    monkeypatch.setattr(IN, "dischargers", lambda state="IN": {})
    monkeypatch.setattr(IN, "save_raw", lambda *a, **k: None)
    monkeypatch.setattr(IN, "SLEEP_S", 0)
    common.write_json(IN.CACHE_FILE, {"answers": cache or {}})


def test_indianas_budget_counts_every_request_and_retries_included(tmp_path, monkeypatch, slept):
    """P2: 120 pairs never fetched, each answering 503 to its first try and the answer to its second. The run makes
    exactly the budget's 120 requests (it made 240 when the budget counted pairs): 60 pairs answered, the other 60
    failed (no earlier answer), so the run is not ok."""
    permits = [f"IN{n:07d}" for n in range(100, 140)]
    _in_live_env(tmp_path, monkeypatch, permits)
    tries, calls = Counter(), []

    def get(url, params, **kw):
        k = f"{params['p_id']}-{params['parameter_code']}"
        calls.append(k)
        tries[k] += 1
        return Answer(503) if tries[k] == 1 else Answer(200, OK_BODY)
    monkeypatch.setattr(requests, "get", get)
    assert IN.MAX_LIVE_REQUESTS == 120
    assert IN.main(["--since", "2025-01-01"], today=D) == 1
    assert len(calls) == 120 == IN.REQUESTS.made
    fetch = json.loads((tmp_path / "events" / "in-echo-dmr-cso.json").read_text())["meta"]["fetch"]
    assert Counter(v for v in fetch.values()) == {
        "live": 60, "failed (not asked: request budget); no earlier answer": 60}
    assert set(tries.values()) == {2} and [w for w in slept if w] == [3] * 60
    cache = json.loads(IN.CACHE_FILE.read_text())["answers"]
    assert len(cache) == 60 and all(e["spread"] is True for e in cache.values())


def test_a_pair_whose_retry_the_budget_cannot_pay_for_keeps_its_answer_and_the_run_is_not_ok(tmp_path, monkeypatch,
                                                                                            slept):
    """P2: a budget of four requests and three overdue pairs; 84165 (asked last) answers 503. 50037 and 74063 take one
    each, 84165 its first try and one retry; its third try is not made nor waited for. It keeps its earlier answer
    (the August month's events come from it) and the run is not ok."""
    old = {f"IN0000004-{c}": {"fetched": "2026-11-01", "since": "2025-01-01", "results": IN.compact(_results()[
        ("IN0000004", c)])} for c in PARAMS}
    _in_live_env(tmp_path, monkeypatch, cache=old)
    monkeypatch.setattr(IN, "MAX_LIVE_REQUESTS", 4)
    calls = []
    monkeypatch.setattr(requests, "get", lambda url, params, **kw: calls.append(params["parameter_code"]) or (
        Answer(503) if params["parameter_code"] == "84165" else Answer(200, {"Results": _results()[
            ("IN0000004", params["parameter_code"])]})))
    assert IN.main(["--since", "2025-01-01"], today=D) == 1
    assert calls == ["50037", "74063", "84165", "84165"]
    assert [w for w in slept if w] == [3]             # the wait before the one retry the budget paid for
    doc = json.loads((tmp_path / "events" / "in-echo-dmr-cso.json").read_text())
    assert doc["ok"] is False
    assert doc["meta"]["fetch"]["IN0000004-84165"] == "failed (HTTP 503; not retried: the run's 4 requests are spent)"
    assert [r["source_record_id"] for r in doc["records"]] == ["IN0000004:002:2025-08"]
    assert doc["records"][0]["volume_text"].startswith("1 discharge event, 4 hours")
    cache = json.loads(IN.CACHE_FILE.read_text())["answers"]
    assert cache["IN0000004-84165"]["fetched"] == "2026-11-01" and "spread" not in cache["IN0000004-84165"]


def test_indianas_steady_state_day_stays_well_inside_its_budget():
    """The registry's pairs renew about a seventh a day: the fullest day (45 of 273 on 2026-12-09) is under half the
    120 requests, so a day's pairs can each be retried once and still fit."""
    keys = [f"{p}-{c}" for p in IN.permits_to_read(IN.registry_outfalls()) for c in IN.PARAMS]
    assert len(keys) > 200
    assert 2 * per_day_max(keys) <= IN.MAX_LIVE_REQUESTS


def test_west_virginias_budget_counts_every_request_and_retries_included(tmp_path, monkeypatch, slept):
    """P2: 20 permits never asked, each answering 503 to its first try and the answer to its second. The run makes the
    budget's 25 requests (40 when it counted permits): 12 permits answered, the 13th's retry not made, 7 not asked;
    the 8 with nothing are failed and the run is not ok."""
    permits = [f"WV{n:07d}" for n in range(100, 120)]
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path)
    monkeypatch.setattr(WV, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(WV, "cso_outlets", lambda: {p: {"C002": {"npdes_permit": p, "outfall": "C002"}}
                                                    for p in permits})
    tries, calls = Counter(), []

    def get(url, params, **kw):
        calls.append(params["p_id"])
        tries[params["p_id"]] += 1
        return Answer(503) if tries[params["p_id"]] == 1 else Answer(200, OK_BODY)
    monkeypatch.setattr(requests, "get", get)
    assert WV.MAX_LIVE_REQUESTS == 25
    assert WV.main([]) == 1
    assert len(calls) == 25 == WV.REQUESTS.made
    fetch = json.loads((tmp_path / f"{WV.SOURCE_ID}.json").read_text())["meta"]["fetch"]
    assert sorted(Counter(fetch.values()).items()) == [
        ("failed (HTTPError: HTTP 503 at echodata.epa.gov; not retried: the run's 25 requests are spent)", 1),
        ("failed (not asked: request budget); no earlier answer", 7), ("live", 12)]


# ------------------------------------------------------------------------------------------------ 5. follow-ups
# The re-read of 2026-12-09 and the first round's notes: an uncached state-file year skipped by a budget is failed;
# the request budgets count what the shared transport sends after a plain 403; no wait after a failed try when the
# budget leaves no further request; New Jersey's renewals spread; a 503's Retry-After is honoured as a 429's.

def unavailable(after=None):
    return Answer(503, headers={"Retry-After": after} if after is not None else {})


def test_a_503_waits_as_its_retry_after_asks_and_without_one_as_before():
    t = P.Throttle()
    assert t.wait_s(requests.HTTPError(response=unavailable("7")), 0) == 7
    when = (datetime.now(UTC) + timedelta(seconds=20)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    assert 18 <= t.wait_s(requests.HTTPError(response=unavailable(when)), 1) <= 20
    assert [P.Throttle().wait_s(requests.HTTPError(response=unavailable()), i) for i in range(3)] == [3, 6, 9]
    assert [P.Throttle().wait_s(requests.HTTPError(response=unavailable("soon")), i) for i in range(3)] == [3, 6, 9]
    assert not t.spent


def test_a_503_asking_longer_than_the_cap_stops_the_run():
    t = P.Throttle()
    assert t.wait_s(requests.HTTPError(response=unavailable("3600")), 0) == 0 and t.spent and t.waited == 0
    assert t.stop == ("HTTP 503 asking for a pause of 3600 s, longer than the 60 s this reader waits; nothing more "
                      "asked this run")
    t = P.Throttle()
    assert t.wait_s(requests.HTTPError(response=unavailable(HUGE[0])), 0) == 0 and t.spent
    assert "pause of more than 999999 s" in t.stop


def test_429_and_503_waits_share_the_runs_allowance():
    t = P.Throttle()
    waits = [t.wait_s(requests.HTTPError(response=r), 0) for r in (too_many("50"), unavailable("50"), too_many("50"),
                                                                    unavailable("50"))]
    assert waits == [50, 50, 50, 0] and t.waited == 150 and t.spent
    assert t.stop == ("HTTP 429 and 503 answers; the run's 180 s of waiting on them is spent, nothing more asked this "
                      "run")
    t = P.Throttle()
    assert [t.wait_s(requests.HTTPError(response=unavailable("60")), 0) for _ in range(4)] == [60, 60, 60, 0]
    assert t.stop.startswith("HTTP 503 answers; the run's 180 s")


@pytest.mark.parametrize("reader", ["IN", "WV", "MA", "NJ"])
def test_each_reader_waits_out_a_503_as_its_retry_after_asks(monkeypatch, slept, reader):
    answers = [unavailable("11"), Answer(200, OK_BODY)]
    monkeypatch.setattr(requests, "get", lambda url, **kw: answers.pop(0))
    res, how = _fetchers(monkeypatch)[reader]()
    assert how == "live" and res["Message"] == "Success" and slept == [11]


@pytest.mark.parametrize("reader", ["IN", "WV", "MA", "NJ"])
def test_each_reader_stops_on_a_503_asking_longer_than_the_cap(monkeypatch, slept, reader):
    calls = []
    monkeypatch.setattr(requests, "get", lambda url, **kw: calls.append(url) or unavailable("900"))
    fetch = _fetchers(monkeypatch)[reader]
    res, how = fetch()
    assert res is None and "503" in how and slept == [] and len(calls) == 1
    res, how = fetch()
    assert res is None and len(calls) == 1 and "HTTP 503 asking for a pause of 900 s" in how


def test_the_state_files_head_waits_out_a_503_as_its_retry_after_asks(monkeypatch, slept):
    answers = [unavailable("5"), Answer(200, headers={"Last-Modified": "Sun, 06 Dec 2026 02:06:12 GMT",
                                                      "Content-Length": "123"})]
    monkeypatch.setattr(ST.requests, "head", lambda url, **kw: answers.pop(0))
    assert ST.head("https://echo.epa.gov/x.zip") == (200, "Sun, 06 Dec 2026 02:06:12 GMT", 123, "ok")
    assert slept == [5]


# --- 1. the state files: a year with no earlier read that a budget skips is failed

def _ky_cached_fy2026(S, tmp):
    """Kentucky with FY2026 read (its rows cached) and FY2027 never read."""
    assert _run(S, tmp, "KY") == 0
    n = len(_doc(tmp, "ky-echo-dmr-cso")["records"])
    cache = json.loads((tmp / "ky-echo-dmr-cso-cache.json").read_text())
    assert cache["files"]["FY2026"]["rows"] and "FY2027" not in cache["files"]
    return n


def test_a_year_never_read_that_the_wall_clock_skips_is_failed(env, monkeypatch):
    S, M, tmp = env
    n = _ky_cached_fy2026(S, tmp)
    monkeypatch.setattr(S, "head", lambda url: pytest.fail("no request starts after the wall clock"))
    expired = S.Budget(None, 1)
    expired.until = S.time.monotonic() - 1
    assert S.run_state("KY", date(2025, 10, 1), date(2026, 11, 21), expired, _reg_rows()) == 1
    doc = _doc(tmp, "ky-echo-dmr-cso")
    fetch = doc["meta"]["fetch"]
    assert fetch["FY2026"].startswith("stale cache (file of ") and fetch["FY2026"].endswith(
        "not asked this run: wall clock)")
    assert fetch["FY2027"] == "failed (not asked: wall clock); no earlier read"
    assert doc["ok"] is False and "FY2027" in doc["error"] and len(doc["records"]) == n
    assert doc["meta"]["not_asked_this_run"] == ["FY2026"]


def test_a_year_never_read_that_the_download_budget_skips_is_failed(env, monkeypatch):
    S, M, tmp = env
    n = _ky_cached_fy2026(S, tmp)
    cache = json.loads((tmp / "ky-echo-dmr-cso-cache.json").read_text())["files"]["FY2026"]
    # FY2026 unchanged (from the cache); FY2027 published, larger than the bytes left
    monkeypatch.setattr(S, "head", lambda url: (200, cache["last_modified"], cache["length"], "ok") if "FY2026" in url
                        else (200, "Sun, 06 Dec 2026 02:06:12 GMT", 50_000_000, "ok"))
    monkeypatch.setattr(S, "download", lambda *a, **k: pytest.fail("past the budget nothing is downloaded"))
    assert S.run_state("KY", date(2025, 10, 1), date(2026, 11, 21), S.Budget(1_000, None), _reg_rows()) == 1
    doc = _doc(tmp, "ky-echo-dmr-cso")
    assert doc["meta"]["fetch"]["FY2026"].startswith("cache (file of ")
    assert doc["meta"]["fetch"]["FY2027"] == "failed (not asked: download budget); no earlier read"
    assert doc["ok"] is False and len(doc["records"]) == n


def test_a_year_never_read_whose_download_the_budget_stops_is_failed(env, monkeypatch):
    S, M, tmp = env
    n = _ky_cached_fy2026(S, tmp)
    cache = json.loads((tmp / "ky-echo-dmr-cso-cache.json").read_text())["files"]["FY2026"]
    monkeypatch.setattr(S, "head", lambda url: (200, cache["last_modified"], cache["length"], "ok") if "FY2026" in url
                        else (200, "Sun, 06 Dec 2026 02:06:12 GMT", None, "ok"))     # no length: the stream stops
    monkeypatch.setattr(S, "download", lambda url, dest, budget=None: "budget")
    assert S.run_state("KY", date(2025, 10, 1), date(2026, 11, 21), S.Budget(1_000, None), _reg_rows()) == 1
    doc = _doc(tmp, "ky-echo-dmr-cso")
    assert doc["meta"]["fetch"]["FY2027"] == "failed (not read this run: download budget); no earlier read"
    assert doc["ok"] is False and len(doc["records"]) == n


def test_a_file_run_still_leaves_the_other_years_unasked_and_ok(env):
    """The intentional omission: a --file run reads its own year and asks EPA nothing."""
    S, M, tmp = env
    assert _run(S, tmp, "KY") == 0
    doc = _doc(tmp, "ky-echo-dmr-cso")
    assert doc["meta"]["fetch"]["FY2027"] == "not asked this run (a --file run); no earlier read" and doc["ok"] is True


# --- 2. the request budgets count what the shared transport sends after a plain 403 (its proxy tiers)

from tests.test_http_fallback import PLAIN_403, http, response as transport_answer  # noqa: E402,F401 (http: fixture)


def _proxied_get(direct=None, proxied=None):
    """requests.get as ECHO and the proxies answer it: each call's route kept (True: through a proxy)."""
    calls = []

    def get(url, **kw):
        calls.append("proxies" in kw)
        answer = (proxied if "proxies" in kw else direct) or (lambda: transport_answer(403, PLAIN_403, url=url))
        return answer()
    return get, calls


@pytest.mark.parametrize("reader", ["IN", "WV"])
def test_a_readers_budget_counts_the_proxy_tries_after_a_plain_403(http, monkeypatch, reader):
    """ECHO and both proxy tiers answer a plain 403. A budget of three: the pair's first try, then the data-centre and
    ISP tiers' requests take the other two, so no retry is made (it made five requests, counting three)."""
    m = {"IN": IN, "WV": WV}[reader]
    get, calls = _proxied_get()
    monkeypatch.setattr(requests, "get", get)
    m.REQUESTS.reset(3)
    m.REQUESTS.take()                       # main's take for the first try
    res, how = _fetchers(monkeypatch)[reader]()
    assert res is None and calls == [False, True, True] and m.REQUESTS.made == 3
    err = "HTTP 403" if reader == "IN" else "HTTPError: HTTP 403 at echodata.epa.gov"
    assert how == f"failed ({err}; not retried: the run's 3 requests are spent)"


def test_indianas_run_holds_its_budget_when_reads_go_through_a_proxy(http, tmp_path, monkeypatch):
    """Every direct read answers a plain 403 and the data-centre proxy reads each pair: two requests a pair. A budget
    of five reads two pairs (four requests); the third pair's direct try takes the fifth, and the transport sends no
    proxy request for it. Five requests in all (it made six, counting three)."""
    _in_live_env(tmp_path, monkeypatch, permits=["IN0000100"])
    monkeypatch.setattr(IN, "MAX_LIVE_REQUESTS", 5)
    get, calls = _proxied_get(proxied=lambda: transport_answer(200, json.dumps(OK_BODY).encode(), url=IN.URL))
    monkeypatch.setattr(requests, "get", get)
    assert IN.main(["--since", "2025-01-01"], today=D) == 1
    assert len(calls) == 5 == IN.REQUESTS.made and calls == [False, True, False, True, False]
    fetch = json.loads((tmp_path / "events" / "in-echo-dmr-cso.json").read_text())["meta"]["fetch"]
    assert sorted(fetch.values()) == ["failed (HTTP 403; not retried: the run's 5 requests are spent)", "live", "live"]


def test_west_virginias_run_holds_its_budget_when_reads_go_through_a_proxy(http, tmp_path, monkeypatch):
    permits = [f"WV{n:07d}" for n in range(100, 103)]
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path)
    monkeypatch.setattr(WV, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(WV, "MAX_LIVE_REQUESTS", 5)
    monkeypatch.setattr(WV, "cso_outlets", lambda: {p: {"C002": {"npdes_permit": p, "outfall": "C002"}}
                                                    for p in permits})
    get, calls = _proxied_get(proxied=lambda: transport_answer(200, json.dumps(OK_BODY).encode(), url=WV.URL))
    monkeypatch.setattr(requests, "get", get)
    assert WV.main([]) == 1
    assert len(calls) == 5 == WV.REQUESTS.made
    fetch = json.loads((tmp_path / f"{WV.SOURCE_ID}.json").read_text())["meta"]["fetch"]
    assert sorted(fetch.values()) == [
        "failed (HTTPError: HTTP 403 at echodata.epa.gov; not retried: the run's 5 requests are spent)", "live", "live"]


# --- 3. no wait after a failed try when the budget leaves no further request

@pytest.mark.parametrize("reader", ["IN", "WV"])
def test_no_wait_after_the_last_try_the_budget_pays_for(monkeypatch, slept, reader):
    """Three tries, each answering 429 asking for 7 s, and a budget of three: the waits before the two retries are
    made, the one after the third try is not (no request follows it)."""
    m = {"IN": IN, "WV": WV}[reader]
    monkeypatch.setattr(requests, "get", lambda url, **kw: too_many("7"))
    m.REQUESTS.reset(3)
    m.REQUESTS.take()
    res, how = _fetchers(monkeypatch)[reader]()
    assert res is None and "429" in how and m.REQUESTS.made == 3
    assert slept == [7, 7] and m.THROTTLE.waited == 14


@pytest.mark.parametrize("reader", ["IN", "WV"])
def test_the_wait_after_the_last_try_stays_when_the_budget_has_more(monkeypatch, slept, reader):
    """With requests left, the third try's wait stays: it is the pause before the run's next request."""
    m = {"IN": IN, "WV": WV}[reader]
    monkeypatch.setattr(requests, "get", lambda url, **kw: too_many("7"))
    m.REQUESTS.reset(10)
    m.REQUESTS.take()
    res, how = _fetchers(monkeypatch)[reader]()
    assert res is None and slept == [7, 7, 7] and m.REQUESTS.made == 3


@pytest.mark.parametrize("reader", ["IN", "WV"])
def test_no_wait_after_a_try_whose_proxy_requests_spent_the_budget(http, monkeypatch, reader):
    """The pair's first try and both proxy tiers spend a budget of three: the try's failure is not waited on."""
    m = {"IN": IN, "WV": WV}[reader]
    waits = []
    get, calls = _proxied_get(direct=lambda: transport_answer(403, PLAIN_403, url=m.URL))
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(m.THROTTLE, "pause", lambda error, attempt: waits.append(attempt))
    m.REQUESTS.reset(3)
    m.REQUESTS.take()
    _fetchers(monkeypatch)[reader]()
    assert waits == [] and m.REQUESTS.made == 3


# --- 4. New Jersey: each permit renews on a day of its own, about once a month

NJ_PERMITS = [f"NJ{n:07d}" for n in range(100, 125)]
NJ_SINCE = "01/01/2024"                    # nj_echo_monthly.DEFAULT_SINCE as ECHO writes it


def _nj_answer(permit):
    return {"Results": {"Message": "Success", "CWPName": "EXAMPLE", "StartDate": NJ_SINCE, "PermFeatures": [
        {"PermFeatureNmbr": "002", "PermFeatureTypeDesc": "External Outfall", "Parameters": [
            {"ParameterCode": "81381", "ParameterDesc": "Duration of discharge", "MonitoringLocationDesc":
             "Effluent Gross", "DischargeMonitoringReports": [
                {"MonitoringPeriodEndDate": "31-AUG-25", "DMRValueNmbr": "2", "DMRUnitDesc": "d",
                 "StatisticalBaseDesc": "MO TOTAL", "ValueReceivedDate": "20-SEP-25", "DMRValueId": f"{permit}-1",
                 "VersionNmbr": "0", "LimitSetScheduleId": "1", "NODICode": None, "NODIDesc": None,
                 "StreetAddress": "1 Example Way"}]}]}]}}


@pytest.fixture
def nj_env(tmp_path, monkeypatch):
    """New Jersey's main with a clock the test moves: requests.get stands in for ECHO (each call's permit kept) and
    every raw copy and the cache live in tmp_path."""
    clock = [datetime(2026, 12, 9, 13, 0, tzinfo=UTC)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock[0]
    monkeypatch.setattr(NJ, "datetime", Clock)
    monkeypatch.setattr(common, "stamp", lambda: clock[0].strftime("%Y%m%dT%H%M%SZ"))
    monkeypatch.setattr(common, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(NJ, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(NJ, "CACHE_FILE", tmp_path / "nj-echo-monthly-cache.json", raising=False)
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path / "events")
    monkeypatch.setattr(NJ, "write_events", lambda sid, recs, **kw: common.write_events(
        sid, recs, path=tmp_path / "events" / f"{sid}.json", **kw))
    monkeypatch.setattr(NJ, "permits", lambda: {p: {"npdes_permit": p, "kind": "cso"} for p in NJ_PERMITS})
    monkeypatch.setattr(NJ, "outfall_tables", lambda: ({}, {}))
    monkeypatch.setattr(NJ, "SLEEP_S", 0)
    monkeypatch.setattr(P.time, "sleep", lambda s: None)
    asked, answers = [], {}

    def get(url, params, **kw):
        asked.append(params["p_id"])
        answer = answers.get(params["p_id"]) or (lambda p: Answer(200, _nj_answer(p), url=NJ.URL))
        return answer(params["p_id"])
    monkeypatch.setattr(requests, "get", get)
    return clock, asked, answers, tmp_path


def _nj_legacy_copies(tmp, fetched: datetime):
    """The month's raw copies as the reader left them before the change: one per permit, all fetched at one time."""
    d = tmp / "raw" / NJ.SOURCE_ID
    d.mkdir(parents=True, exist_ok=True)
    for p in NJ_PERMITS:
        (d / f"{fetched.strftime('%Y%m%dT%H%M%SZ')}.{p}-81381.json").write_text(json.dumps(_nj_answer(p)))


@pytest.mark.parametrize("lands", [datetime(2026, 12, 9, 13, tzinfo=UTC), datetime(2027, 1, 1, 0, 30, tzinfo=UTC)])
def test_new_jersey_spreads_its_permits_and_its_month_cache_does_not_burst(nj_env, lands):
    """All 25 permits were fetched on the first run of December (the old rule renewed every one on the first run of
    each month). The change lands mid-month or at the next month's first run; for 75 days, two runs a day. No run asks
    more than the most permits one day of the cycle holds; the second run of a day asks nothing; each permit is first
    asked within 30 days of the change, then every 30 days; the records come from the cached answers all along."""
    clock, asked, answers, tmp = nj_env
    _nj_legacy_copies(tmp, datetime(2026, 12, 1, 0, 40, tzinfo=UTC))
    cap = max(Counter(P.offset(p, 30) for p in NJ_PERMITS).values())
    assert cap <= 3
    last = {}
    for i in range(75):
        for hour in (0, 1):
            clock[0] = lands + timedelta(days=i, hours=hour)
            asked.clear()
            assert NJ.main([]) == 0
            doc = json.loads((tmp / "events" / f"{NJ.SOURCE_ID}.json").read_text())
            assert len(doc["records"]) == len(NJ_PERMITS)
            assert len(asked) <= cap and (hour == 0 or asked == []), (clock[0], asked)
            for p in asked:
                if p in last:
                    assert (clock[0] - last[p]).days == 30, p
                else:
                    assert (clock[0] - lands).days < 30
                last[p] = clock[0]
    assert sorted(last) == NJ_PERMITS and NJ.CACHE_DAYS == 30
    cache = json.loads((tmp / "nj-echo-monthly-cache.json").read_text())
    assert all(e["spread"] is True for e in cache["answers"].values())
    assert "1 Example Way" not in json.dumps(cache)         # the cache keeps what the records read, not the address


def test_new_jersey_renews_a_failed_permit_every_run_and_keeps_its_answer(nj_env):
    clock, asked, answers, tmp = nj_env
    _nj_legacy_copies(tmp, datetime(2026, 12, 1, 0, 40, tzinfo=UTC))
    assert NJ.main([]) == 0
    cache = json.loads((tmp / "nj-echo-monthly-cache.json").read_text())
    due = min(NJ_PERMITS, key=lambda p: NJ.renews_on(cache["answers"][p], p, date(2026, 12, 9)))
    day = NJ.renews_on(cache["answers"][due], due, date(2026, 12, 9))
    answers[due] = lambda p: Answer(500)
    for hour in (13, 14):
        clock[0] = datetime(day.year, day.month, day.day, hour, tzinfo=UTC)
        asked.clear()
        assert NJ.main([]) == 1 and due in asked                      # asked again on every run while it fails
        doc = json.loads((tmp / "events" / f"{NJ.SOURCE_ID}.json").read_text())
        assert doc["ok"] is False and f"{due} failed (HTTPError: HTTP 500" in doc["error"]
        assert doc["meta"]["records_per_permit"][due] == 1              # its earlier answer still read
    answers.pop(due)
    clock[0] = datetime(day.year, day.month, day.day, 15, tzinfo=UTC)
    asked.clear()
    assert NJ.main([]) == 0 and asked == [due]


def test_new_jerseys_refresh_and_a_new_start_date_ask_every_permit_then_they_spread_again(nj_env):
    """--refresh (and a new start date) asks all 25 at once; from then on each is renewed on its own day, within 30
    days, so 30 days later they are not all due together."""
    clock, asked, answers, tmp = nj_env
    _nj_legacy_copies(tmp, datetime(2026, 12, 1, 0, 40, tzinfo=UTC))
    assert NJ.main([]) == 0 and len(asked) <= 3
    asked.clear()
    assert NJ.main(["--refresh"]) == 0 and sorted(asked) == NJ_PERMITS
    asked.clear()
    assert NJ.main(["--since", "2025-01-01"]) == 0 and sorted(asked) == NJ_PERMITS
    seen = Counter()
    for i in range(1, 31):
        clock[0] = datetime(2026, 12, 9, 13, tzinfo=UTC) + timedelta(days=i)
        asked.clear()
        assert NJ.main(["--since", "2025-01-01"]) == 0 and len(asked) <= 3
        seen.update(asked)
    assert sorted(seen) == NJ_PERMITS and set(seen.values()) == {1}


# -------------------------------------------------------------------------------------------- 5. follow-ups, evening

@pytest.mark.parametrize("budget, asked_n", [(25, 3), (2, 2)])
def test_west_virginia_pauses_between_requests_never_after_the_last(tmp_path, monkeypatch, budget, asked_n):
    """West Virginia waited a second after every permit, the last included. The pause now comes only before a
    permit's request that follows another: three permits due, two pauses; a budget of two requests, one pause (the
    third permit is not asked, so nothing follows the second)."""
    permits = ["WV0000100", "WV0000101", "WV0000102"]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 10, 13, 0, tzinfo=UTC)
    monkeypatch.setattr(WV, "datetime", Clock)
    monkeypatch.setattr(WV, "now_iso", lambda: "2026-12-10T13:00:00Z")
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path)
    monkeypatch.setattr(WV, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(WV, "MAX_LIVE_REQUESTS", budget)
    monkeypatch.setattr(WV, "cso_outlets", lambda: {p: {"C002": {"npdes_permit": p, "outfall": "C002"}}
                                                    for p in permits})
    events = []
    monkeypatch.setattr(WV.time, "sleep", lambda s: events.append(("sleep", s)))
    monkeypatch.setattr(WV, "fetch", lambda p, since: (events.append(("ask", p)) or
                                                       ({"CWPName": "EXAMPLE", "PermFeatures": []}, "live")))
    WV.main([])
    asks = [e for e in events if e[0] == "ask"]
    assert len(asks) == asked_n
    assert events[0][0] == "ask" and events[-1][0] == "ask"            # no pause before the first or after the last
    assert [e for e in events if e[0] == "sleep"] == [("sleep", 1)] * (asked_n - 1)


def _nj_run(clock, asked, tmp, at, args=()):
    """One New Jersey run at `at`: (exit code, the permits asked, the events file)."""
    clock[0] = at
    asked.clear()
    rc = NJ.main(list(args))
    return rc, list(asked), json.loads((tmp / "events" / f"{NJ.SOURCE_ID}.json").read_text())


def test_new_jerseys_three_a_day_is_the_most_one_day_of_the_cycle_holds():
    real = NJ.permits()
    assert len(real) == 25
    assert NJ.NEW_PER_DAY == max(Counter(P.offset(p, NJ.CACHE_DAYS) for p in real).values()) == 3


def test_new_jersey_with_an_empty_cache_asks_three_new_permits_a_day_and_fails_each_not_yet_asked(nj_env):
    """No cache and no raw copies (a lost state): the first run asked all 25. Now three permits with no cached answer
    are asked a day (two runs a day here); each not yet asked is failed for the run, which is not ok until every permit
    has an answer (day 8: 3 x 8 + 1). A new permit whose request fails is asked again on the day's next run without
    taking another of the day's three. From then on every permit renews on its own day, one answer every 30 days."""
    clock, asked, answers, tmp = nj_env
    start = datetime(2026, 12, 9, 13, 0, tzinfo=UTC)
    flaky = NJ_PERMITS[1]
    answers[flaky] = lambda p: Answer(500)
    first, per_day, renewals = {}, Counter(), Counter()
    rc, got, doc = _nj_run(clock, asked, tmp, start)
    assert rc == 1 and len(set(got)) == 3 and flaky in got
    assert doc["ok"] is False and len({r["npdes_permit"] for r in doc["records"]}) == 2
    fetch = doc["meta"]["fetch"]
    waiting = [p for p in NJ_PERMITS if fetch[p].startswith("failed (not asked yet")]
    assert len(waiting) == 22
    assert fetch[waiting[0]] == ("failed (not asked yet: permits with no cached answer are first asked three a day); "
                                 "no earlier answer")
    assert all(f"{p} failed (not asked yet" in doc["error"] for p in waiting)
    # the day's next run: the failed one again, no other new permit
    answers.pop(flaky)
    rc, got, doc = _nj_run(clock, asked, tmp, start + timedelta(hours=1))
    assert got == [flaky] and rc == 1
    seen = set(NJ_PERMITS) - set(waiting)
    for i in range(1, 75):
        for hour in (0, 1):
            rc, got, doc = _nj_run(clock, asked, tmp, start + timedelta(days=i, hours=hour))
            new = [p for p in got if p not in seen]
            assert len(new) <= NJ.NEW_PER_DAY and (hour == 0 or got == []), (i, got)
            per_day[i] += len(new)
            renewals[i] += len(got) - len(new)
            for p in new:
                first[p] = i
            seen |= set(new)
            assert (rc == 0) == (seen == set(NJ_PERMITS)) == doc["ok"], (i, rc)
            if seen == set(NJ_PERMITS):
                assert len({r["npdes_permit"] for r in doc["records"]}) == 25
    assert seen == set(NJ_PERMITS) and max(first.values()) == 8 and all(per_day[i] == 3 for i in range(1, 8))
    assert max(per_day.values()) <= 3 and max(renewals.values()) <= 3
    cache = json.loads((tmp / "nj-echo-monthly-cache.json").read_text())
    assert all(e["spread"] is True for e in cache["answers"].values()) and len(cache["answers"]) == 25


def test_new_jerseys_partial_takeover_asks_the_permits_it_missed_three_a_day(nj_env):
    """The cache's first run takes the month's raw copies; 10 of the 25 permits have one (the others' copies missing,
    unreadable or from before last month). The 10 renew on their own days as before; the 15 are first asked three a
    day, each failed until asked, so the run is not ok for five days. No run asks more than three new permits."""
    clock, asked, answers, tmp = nj_env
    d = tmp / "raw" / NJ.SOURCE_ID
    d.mkdir(parents=True)
    have = NJ_PERMITS[::2][:10]
    for p in have:
        (d / f"20261201T004000Z.{p}-81381.json").write_text(json.dumps(_nj_answer(p)))
    (d / f"20261201T004000Z.{NJ_PERMITS[1]}-81381.json").write_text("{not json")                 # unreadable
    (d / f"20261001T004000Z.{NJ_PERMITS[3]}-81381.json").write_text(json.dumps(_nj_answer(NJ_PERMITS[3])))  # too old
    missed = [p for p in NJ_PERMITS if p not in have]
    start = datetime(2026, 12, 9, 13, 0, tzinfo=UTC)
    seen, renewed = set(), Counter()
    for i in range(30):
        rc, got, doc = _nj_run(clock, asked, tmp, start + timedelta(days=i))
        new = [p for p in got if p in missed and p not in seen]
        assert len(new) <= NJ.NEW_PER_DAY
        renewed.update(p for p in got if p in have)
        seen |= set(new)
        assert (rc == 0) == (seen == set(missed)) == doc["ok"], (i, got)
        if i == 0:
            assert len(new) == 3 and all(f"{p} failed (not asked yet" in doc["error"] for p in missed if p not in got)
            assert doc["meta"]["fetch"][have[0]].startswith(("cache (fetched 2026-12-01", "live"))
        if i == 4:
            assert seen == set(missed)
    # the takeover's answers renew over the 30 days after the change, once each, as before
    assert sorted(renewed) == sorted(have) and set(renewed.values()) == {1}


def test_new_jerseys_damaged_tally_never_lets_more_than_three_new_permits_through(nj_env):
    """A cache whose day's tally lists six new permits (and one twice, and junk): only its first three keep their place,
    so the run asks at most three permits with no cached answer."""
    clock, asked, answers, tmp = nj_env
    (tmp / "nj-echo-monthly-cache.json").write_text(json.dumps({
        "source_id": NJ.SOURCE_ID, "spread_since": "2026-12-01", "answers": {},
        "first_asks": {"day": "2026-12-09", "permits": [NJ_PERMITS[0], NJ_PERMITS[0], {"x": 1}] + NJ_PERMITS[1:6]}}))
    rc, got, doc = _nj_run(clock, asked, tmp, datetime(2026, 12, 9, 15, tzinfo=UTC))
    assert sorted(set(got)) == sorted(NJ_PERMITS[:3]) and rc == 1 and doc["ok"] is False
    cache = json.loads((tmp / "nj-echo-monthly-cache.json").read_text())
    assert cache["first_asks"] == {"day": "2026-12-09", "permits": NJ_PERMITS[:3]}

def test_new_jerseys_refresh_still_asks_every_permit_with_an_empty_cache(nj_env):
    clock, asked, answers, tmp = nj_env
    rc, got, doc = _nj_run(clock, asked, tmp, datetime(2026, 12, 9, 13, tzinfo=UTC), ["--refresh"])
    assert rc == 0 and sorted(got) == NJ_PERMITS and doc["ok"] is True
