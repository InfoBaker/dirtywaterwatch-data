"""DEC's spills search app, the detail of each spill (ingest/ny_dec_spills_app.py) and what it gives the records of
ingest/ny_dec_spills_farm.py. fixtures/ny_dec_spills_farm/app/<spill>.json are twenty-one real answers of the app's
detail call (2026-12-23), with each spill's name and address replaced by the invented ones of the dataset fixture;
moduleinfo.json, runtime.js and screen.js are cut copies of the app's module information and scripts with dummy
version marks and a dummy token in the places the reader reads.
Run from pipeline/: python -m pytest tests/test_ny_dec_spills_app.py -q
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import ny_dec_spills_app as A  # noqa: E402
from ingest import ny_dec_spills_farm as N  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ny_dec_spills_farm"
APPFIX = FIX / "app"
AT = "2026-12-23T16:00:00Z"
TOKEN, MODULE, CALL = "DummyAnonToken000000=", "DummyModuleVersion0000", "DummyCallVersion0000"
SPILLS = sorted(p.stem for p in APPFIX.glob("[0-9]*.json"))


def answer_of(num: str) -> dict:
    return json.loads((APPFIX / f"{num}.json").read_text(encoding="utf-8"))


class Resp:
    def __init__(self, body: bytes, status: int = 200, headers=None, redirect=False):
        self.body, self.status_code, self.headers, self.is_redirect = body, status, headers or {}, redirect

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        pass


def script_accepted(accept: str | None) -> bool:
    """The app's own rule, as it answered on Dec. 23, 2026: a script goes to a request whose Accept admits a script
    ("*/*", or a JavaScript type); to one that accepts only JSON it answers HTTP 406 (Not Acceptable)."""
    words = [w.split(";")[0].strip().lower() for w in (accept or "*/*").split(",")]
    return "*/*" in words or any("javascript" in w for w in words)


class App:
    """The app's answers from the fixtures; every request recorded (the token and versions it was sent with too, and
    each GET's Accept header)."""

    def __init__(self, answers=None, post_hook=None, get_hook=None):
        self.answers = answers if answers is not None else {n: answer_of(n) for n in SPILLS}
        self.gets, self.posts, self.sent, self.accepts = [], [], [], []
        self.post_hook, self.get_hook = post_hook, get_hook

    def get(self, url, **kw):
        self.gets.append(url)
        self.accepts.append(kw["headers"].get("Accept"))
        assert kw.get("allow_redirects") is False
        if self.get_hook:
            r = self.get_hook(url)
            if r is not None:
                return r
        if url == A.MODULE_INFO:
            return Resp((APPFIX / "moduleinfo.json").read_bytes())
        if url in (A.HOST + A.RUNTIME_SCRIPT + "?DummyRuntimeMark", A.HOST + A.SCREEN_SCRIPT + "?DummyScreenMark"):
            if not script_accepted(kw["headers"].get("Accept")):
                return Resp(b"<html><body>Not Acceptable</body></html>", 406, headers={"Content-Type": "text/html"})
            return Resp((APPFIX / ("runtime.js" if "OutSystems" in url else "screen.js")).read_bytes())
        return Resp(b"", 404)

    def post(self, url, **kw):
        assert url == A.DETAIL_CALL and kw.get("allow_redirects") is False
        body = json.loads(kw["data"])
        num = body["screenData"]["variables"]["SpillsID"]
        self.posts.append(num)
        self.sent.append((kw["headers"].get("X-CSRFToken"), body["versionInfo"]))
        if self.post_hook:
            r = self.post_hook(num, body)
            if r is not None:
                return r
        a = self.answers.get(num)
        if a is None:
            return Resp(json.dumps({"versionInfo": {"hasModuleVersionChanged": False, "hasApiVersionChanged": False},
                                    "data": {"SpillDetails": {}, "Error": True}}).encode())
        return Resp(json.dumps(a).encode())


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(N, "http_get", refuse)
    monkeypatch.setattr(A.requests, "get", refuse)
    monkeypatch.setattr(A.requests, "post", refuse)
    monkeypatch.setattr(A.time, "sleep", lambda s: None)


def base_state() -> dict:
    state = {}
    N.fold(state, N.saved_answer(str(FIX / "rows.json")), AT)
    return state


def with_details(state: dict, nums=SPILLS) -> dict:
    state = copy.deepcopy(state)
    state["details"] = {}
    for n in nums:
        kept, why = A.taken(n, answer_of(n))
        assert kept, why
        state["details"][n] = {"detail": kept, "read_at": AT, "sig": A.signature(state["spills"][n]["lines"]),
                               "closed": A.close_day(kept["Close_Date"]) is not None}
    return state


@pytest.fixture(scope="module")
def both():
    st = base_state()
    before = {r["source_record_id"]: r for r in N.records(st, AT)[0]}
    after = {r["source_record_id"]: r for r in N.records(with_details(st), AT)[0]}
    return before, after


# ---------------------------------------------------------------- what a detail gives a record

def test_the_eighteen_gain_their_times_as_new_york_clock(both):
    _, after = both
    r = after["2607322"]
    assert r["started_at"] == "2026-11-04T11:30:00-05:00" and r["reported_at"] == "2026-11-04T11:47:00-05:00"
    assert r["time_precision"] == "minute" and r["raw"]["time_note"] == N.APP_TIME_NOTE
    assert after["2502289"]["started_at"] == "2025-06-19T08:55:00-04:00"
    assert all(after[n]["time_precision"] == "minute" for n in SPILLS)


def test_a_received_day_after_the_spill_day_keeps_each_clock_on_its_own_day(both):
    _, after = both
    r = after["2402207"]
    assert r["started_at"] == "2024-06-10T16:00:00-04:00" and r["reported_at"] == "2024-06-11T11:36:00-04:00"


def test_surface_water_makes_a_complaint_decs_record_with_the_glossary_quoted(both):
    before, after = both
    for n in ("2507837", "2605493", "2607031", "2607322"):
        assert before[n]["farm"]["record_kind"] == "complaint"
        f = after[n]["farm"]
        assert f["record_kind"] == "agency_record" and f["water_reached"] == "yes" and after[n]["raw"]["reached_water"]
        assert f["water_reached_words"].startswith("the search app's Resource Affected: \"")
        assert A.GLOSSARY in f["water_reached_words"]
        assert after[n]["waterbody_text"] is None             # the app's Waterbody is empty for these four


@pytest.mark.parametrize("num", ["2508581", "2605984", "2606075", "2606865"])
def test_unknown_soil_or_groundwater_alone_change_nothing(both, num):
    before, after = both
    assert after[num]["farm"]["record_kind"] == "complaint" == before[num]["farm"]["record_kind"]
    assert after[num]["farm"]["water_reached"] == "not stated"
    assert after[num]["raw"]["app"]["resource_affected"] == answer_of_resources(num)


def answer_of_resources(num):
    return [" ".join(m["Resource_Affected"].split()) for m in answer_of(num)["data"]["SpillDescriptionList"]["List"]]


def test_a_dataset_agency_record_stays_one_and_a_disagreement_is_kept_and_counted(both, tmp_path):
    _, after = both
    for n, res in (("2409452", "'Unknown'"), ("2503279", "'Soil'")):
        r = after[n]
        assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "yes"
        assert res in r["raw"]["app_disagreement"]
        assert r["farm"]["water_reached_words"].startswith("waterbody: ")
    assert "app_disagreement" not in after["2502289"]["raw"]


def test_the_apps_waterbody_names_the_water_only_where_the_datasets_is_blank():
    st = with_details(base_state(), ["2607031"])
    st["details"]["2607031"]["detail"]["Waterbody"] = "ONEIDA CREEK"
    r = {x["source_record_id"]: x for x in N.records(st, AT)[0]}["2607031"]
    assert r["waterbody_text"] == "ONEIDA CREEK" and r["raw"]["water_name_basis"].startswith("the search app")
    st["details"]["2607031"]["detail"]["Waterbody"] = "UNNAMED"
    r = {x["source_record_id"]: x for x in N.records(st, AT)[0]}["2607031"]
    assert r["waterbody_text"] is None and "UNNAMED" in r["raw"]["water_name_note"]
    st = with_details(base_state(), ["2502289"])
    st["details"]["2502289"]["detail"]["Waterbody"] = "OTHER CREEK"
    r = {x["source_record_id"]: x for x in N.records(st, AT)[0]}["2502289"]
    assert r["waterbody_text"] == "KESHEQUA CREEK"


def test_an_app_date_that_differs_leaves_the_datasets_day_and_keeps_both():
    st = with_details(base_state(), ["2607322"])
    st["details"]["2607322"]["detail"]["Spill_Date"] = "2026-11-03"
    r = {x["source_record_id"]: x for x in N.records(st, AT)[0]}["2607322"]
    assert r["started_at"] == "2026-11-04T00:00:00-05:00" and r["reported_at"] == "2026-11-04T11:47:00-05:00"
    assert r["raw"]["app_dates_differ"] == ["spill"] and r["raw"]["app"]["spill_date"] == "2026-11-03"
    assert r["time_precision"] == "day"


def test_midnight_on_both_times_is_no_time():
    st = with_details(base_state(), ["2607322"])
    st["details"]["2607322"]["detail"].update(Spill_Time="00:00:00", Received_Time="00:00:00")
    r = {x["source_record_id"]: x for x in N.records(st, AT)[0]}["2607322"]
    assert r["started_at"] == "2026-11-04T00:00:00-05:00" and r["time_precision"] == "day"
    assert r["raw"]["app_time_note"]


def test_source_and_cause_as_written_and_the_page_in_raw(both):
    _, after = both
    app = after["2502289"]["raw"]["app"]
    assert app["source_name"] == "Private Dwelling" and app["cause_name"] == "Human Error"
    assert app["page"] == "https://appfactory.dec.ny.gov/DERExternalSearch/SpillsDetails?SpillsID=2502289"


def test_a_material_of_another_row_gives_no_resource(both):
    st = with_details(base_state(), ["2607031"])
    st["spills"]["2607031"]["lines"].append({**st["spills"]["2607031"]["lines"][0], "material_name": "milk"})
    st["details"]["2607031"]["detail"]["materials"] = [
        {"MatSpilled": "milk", "Resource_Affected": "Surface Water", "AmountSpilled": "Unknown"},
        {"MatSpilled": "manure", "Resource_Affected": "Soil", "AmountSpilled": "Unknown"}]
    r = {x["source_record_id"]: x for x in N.records(st, AT)[0]}["2607031"]
    assert r["farm"]["record_kind"] == "complaint" and r["raw"]["app"]["resource_affected"] == ["Soil"]


# ---------------------------------------------------------------- what is taken from an answer

def test_an_answer_is_taken_only_for_the_spill_asked_with_its_keys():
    a = answer_of("2607322")
    assert A.taken("2607322", a)[0]["Spill_Time"] == "11:30:00"
    assert A.taken("2607031", a) == (None, "not the spill asked for")
    b = copy.deepcopy(a)
    b["data"]["Error"] = True
    assert A.taken("2607322", b) == (None, "the app reports an error")
    c = copy.deepcopy(a)
    del c["data"]["SpillDetails"]["Received_Time"]
    assert A.taken("2607322", c) == (None, "keys missing")
    d = copy.deepcopy(a)
    del d["data"]["SpillDescriptionList"]["List"][0]["Resource_Affected"]
    assert A.taken("2607322", d) == (None, "keys missing")


# ---------------------------------------------------------------- the run

def run(tmp_path, app, at=AT, rows=None):
    """One run of the reader with the dataset answered from the fixture and the app from `app`."""
    d = rows or json.loads((FIX / "rows.json").read_text())

    def get(url, **kw):
        params = kw.get("params") or {}
        if params.get("$select", "").startswith("count"):
            return Resp(json.dumps([{"n": str(len(d["rows"])),
                                     "s": str(len({r["spill_number"] for r in d["rows"]}))}]).encode())
        return Resp(json.dumps(d["rows"]).encode(), headers={"X-SODA2-Fields": json.dumps(d["fields"])})
    out = tmp_path / "out.json"
    import ingest.ny_dec_spills_farm as mod
    mod.http_get = lambda url, **kw: get(url, **kw)
    rc = N.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out), "--raw-dir",
                 str(tmp_path / "raw")], app_get=app.get, app_post=app.post)
    return rc, json.loads(out.read_text())


def only(nums):
    return {n: answer_of(n) for n in nums}


def test_the_backlog_is_read_newest_first_with_the_token_and_versions_read_at_run_time(tmp_path):
    app = App()
    rc, d = run(tmp_path, app)
    assert d["ok"] is True and app.gets[0] == A.MODULE_INFO and len(app.gets) == 3
    assert len(app.posts) == 315                    # every spill that makes a record
    days = [max(a["spill_date"] for a in json.loads((tmp_path / "s.json").read_text())["spills"][n]["lines"])
            for n in app.posts]
    assert days == sorted(days, reverse=True)
    assert all(s == (TOKEN, {"moduleVersion": MODULE, "apiVersion": CALL}) for s in app.sent)
    saved = (tmp_path / "s.json").read_text() + (tmp_path / "out.json").read_text()
    assert TOKEN not in saved and MODULE not in saved and CALL not in saved
    assert d["meta"]["app"]["details_saved"] == 21 and d["meta"]["app"]["last"]["left"] == {
        "the app reports an error": 294}
    assert d["meta"]["app"]["agency_records_by_resource"] == 4
    assert d["meta"]["app"]["disagreements"] == ["2409452", "2503279"]
    assert d["meta"]["app"]["requests"] == 3 + 315


def only_rows():
    rows = json.loads((FIX / "rows.json").read_text())
    rows["rows"] = [a for a in rows["rows"] if a["spill_number"] in SPILLS]
    return rows


def test_the_scripts_are_asked_for_as_a_page_asks_for_a_script_and_the_module_info_as_json(tmp_path):
    app = App()
    rc, d = run(tmp_path, app)
    assert app.gets[:3] == [A.MODULE_INFO, A.HOST + A.RUNTIME_SCRIPT + "?DummyRuntimeMark",
                            A.HOST + A.SCREEN_SCRIPT + "?DummyScreenMark"]
    assert app.accepts[:3] == ["application/json", "*/*", "*/*"]
    assert not script_accepted(A.HEADERS["Accept"]) and script_accepted(A.SCRIPT_HEADERS["Accept"])
    assert A.SCRIPT_HEADERS["User-Agent"] == A.HEADERS["User-Agent"]
    assert len(app.posts) == 315 and "refused" not in (d["meta"]["app"].get("note") or "")


def test_a_script_asked_for_as_json_alone_is_refused_and_the_note_names_the_status(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "SCRIPT_HEADERS", A.HEADERS)
    app = App()
    rc, d = run(tmp_path, app)
    assert d["ok"] is True and app.posts == [] and len(app.gets) == 2
    assert "the app refused a request (HTTP 406)" in d["meta"]["app"]["note"]


def test_a_second_run_asks_only_for_new_or_changed_spills_and_never_a_closed_one(tmp_path):
    app = App()
    run(tmp_path, app, rows=only_rows())
    assert sorted(app.posts) == SPILLS
    app2 = App()
    rc, d = run(tmp_path, app2, "2026-12-24T16:00:00Z", rows=only_rows())
    assert app2.posts == []                          # every detail saved: nothing due
    rows = only_rows()
    for a in rows["rows"]:
        if a["spill_number"] in ("2607322", "2607031"):
            a["county"] = a["county"] + " "          # a changed row: 2607322 is closed, 2607031 is open
    app3 = App()
    rc, d = run(tmp_path, app3, "2026-12-25T16:00:00Z", rows=rows)
    assert app3.posts == ["2607031"]


def test_a_left_spill_is_asked_again_every_refresh_after_the_never_asked(tmp_path):
    app = App()
    run(tmp_path, app)
    left = [n for n in app.posts if n not in SPILLS]
    app2 = App()
    run(tmp_path, app2, "2026-12-23T17:00:00Z")
    assert sorted(app2.posts) == sorted(left)


def posting_clock(app, minutes=10):
    return lambda: len(app.posts) * minutes * 60


def test_the_time_limit_stops_the_apps_part_and_the_rest_waits(tmp_path, monkeypatch):
    app = App()
    monkeypatch.setattr(A, "clock", posting_clock(app))             # ten minutes a call
    rc, d = run(tmp_path, app)
    assert d["ok"] is True and len(app.posts) == 3 and "time limit" in d["meta"]["app"]["note"]
    assert A.WALL_S == 25 * 60


def test_a_slow_answer_counts_against_the_time_limit(tmp_path, monkeypatch):
    t = {"now": 0.0}
    monkeypatch.setattr(A, "clock", lambda: t["now"])

    class Slow(Resp):
        def iter_content(self, n):
            for i in range(0, len(self.body), 10):
                t["now"] += 100                       # a byte every ten seconds
                yield self.body[i:i + 10]
    app = App(get_hook=lambda u: Slow((APPFIX / "moduleinfo.json").read_bytes()) if u == A.MODULE_INFO else None)
    rc, d = run(tmp_path, app)
    assert "time limit" in d["meta"]["app"]["note"] and len(app.gets) == 1 and app.posts == []
    assert t["now"] <= A.WALL_S + 100


def stop_cases():
    page = b"<!DOCTYPE html><html><title>Just a moment...</title>captcha</html>"
    return [
        ("a bot check on a post", None, lambda n, b: Resp(page), "bot check or a sign-in"),
        ("a sign-in redirect", None, lambda n, b: Resp(b"", 302, redirect=True), "redirect"),
        ("a refusal", None, lambda n, b: Resp(b"", 403), "refused"),
        ("a challenge header", None, lambda n, b: Resp(b"{}", headers={"cf-mitigated": "challenge"}), "bot check"),
        ("a timeout", None, lambda n, b: (_ for _ in ()).throw(requests.Timeout("secret text")), "did not answer"),
        ("not json", None, lambda n, b: Resp(b"secret text"), "did not answer JSON"),
        ("the version changed twice", None,
         lambda n, b: Resp(json.dumps({"versionInfo": {"hasApiVersionChanged": True}, "data": {}}).encode()),
         "twice in a row"),
        ("no token in the script", lambda u: Resp(b"no token here") if u.endswith("?DummyRuntimeMark") else None,
         None, "no longer carries"),
        ("no call version", lambda u: Resp(b"nothing") if u.endswith("?DummyScreenMark") else None, None,
         "no longer names its call"),
        ("a module info refused", lambda u: Resp(b"", 503) if u == A.MODULE_INFO else None, None, "refused"),
        ("a module info changed", lambda u: Resp(b'{"manifest": {}}') if u == A.MODULE_INFO else None, None,
         "module information"),
        ("an empty object", None, lambda n, b: Resp(b"{}"), "another form"),
        ("details without their keys", None,
         lambda n, b: Resp(json.dumps({"data": {"Error": False, "SpillDetails": {"Spill_Number": n},
                                                "SpillDescriptionList": {"List": []}}}).encode()), "another form"),
    ]


@pytest.mark.parametrize("what,get_hook,post_hook,word", stop_cases())
def test_a_stop_keeps_every_saved_detail_and_never_fails_the_datasets_read(tmp_path, what, get_hook, post_hook, word):
    st = with_details(base_state(), SPILLS[:6])
    st["table"]["checked_at"] = AT
    (tmp_path / "s.json").write_text(json.dumps(st))
    app = App(post_hook=post_hook, get_hook=get_hook)
    rc, d = run(tmp_path, app, "2026-12-23T17:00:00Z")
    assert d["ok"] is True, what
    assert word in d["meta"]["app"]["note"], what
    saved = json.loads((tmp_path / "s.json").read_text())
    assert {n for n, x in saved["details"].items() if x.get("detail")} == set(SPILLS[:6]), what
    assert len(app.posts) <= 2, what
    assert "secret text" not in json.dumps(d) and TOKEN not in json.dumps(d), what
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert recs[SPILLS[0]]["time_precision"] == "minute", what


def test_a_version_changed_once_reads_the_versions_again_and_goes_on(tmp_path):
    said = {"n": 0}

    def hook(n, b):
        if said["n"] == 0:
            said["n"] = 1
            return Resp(json.dumps({"versionInfo": {"hasModuleVersionChanged": True}, "data": {}}).encode())
        return None
    app = App(post_hook=hook)
    rc, d = run(tmp_path, app)
    assert len(app.gets) == 6 and d["meta"]["app"]["details_saved"] == 21


def test_the_app_is_asked_on_every_refresh_while_a_detail_is_due(tmp_path, monkeypatch):
    app = App()
    monkeypatch.setattr(A, "clock", posting_clock(app))
    run(tmp_path, app)
    first = list(app.posts)
    app2 = App()
    monkeypatch.setattr(A, "clock", posting_clock(app2))
    rc, d = run(tmp_path, app2, "2026-12-23T17:00:00Z")      # the dataset is not due; the app's backlog is
    # the spill cut by the time limit is asked first, the left ones after every never-asked one
    assert app2.posts[0] == first[-1] and first[0] not in app2.posts[:10] and d["meta"]["requests"] == 0


# ---------------------------------------------------------------- a run whose dataset is not due

LATER = "2026-12-23T17:00:00Z"          # an hour after the dataset's read at AT: the dataset is not due


def saved_state(rows: dict, nums=()) -> dict:
    """The state a good dataset read at AT leaves (its attempt at AT), with the details of `nums` saved."""
    st = {"table": {"checked_at": AT}}
    N.fold(st, {"count": len(rows["rows"]), "spills": len({a["spill_number"] for a in rows["rows"]}),
                "fields": rows["fields"], "rows": rows["rows"]}, AT)
    return with_details(st, nums)


def run_not_due(tmp_path, monkeypatch, capsys, app, state: dict):
    """One run at LATER from `state`, the dataset refusing every request: (rc, events file, the run's line, the state
    before, the state after, the dataset requests asked)."""
    asked = []

    def dataset(*a, **k):
        asked.append(a)
        raise AssertionError("the dataset is asked on a run whose dataset is not due")
    monkeypatch.setattr(N, "http_get", dataset)
    (tmp_path / "s.json").write_text(json.dumps(state))
    assert not N.due(state, LATER)
    capsys.readouterr()
    rc = N.main(["--at", LATER, "--state", str(tmp_path / "s.json"), "--out", str(tmp_path / "out.json"),
                 "--raw-dir", str(tmp_path / "raw")], app_get=app.get, app_post=app.post)
    line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith(N.SOURCE_ID + ":"))
    return (rc, json.loads((tmp_path / "out.json").read_text()), line, state,
            json.loads((tmp_path / "s.json").read_text()), asked)


def head_of(d: dict) -> str:
    """The run's line up to the spills search's part, from its events file."""
    kinds = [r["farm"]["record_kind"] for r in d["records"]]
    return (f"{N.SOURCE_ID}: dataset not due; {len(kinds)} records ({kinds.count('complaint')} complaints), "
            f"{sum(d['meta']['left_out'].values())} spills left out; 0 dataset requests; ")


def test_a_run_whose_dataset_is_not_due_asks_the_app_for_each_missing_detail_and_saves_it(tmp_path, monkeypatch,
                                                                                           capsys):
    st = saved_state(only_rows())                        # every spill without its detail
    app = App()
    rc, d, line, before, after, asked = run_not_due(tmp_path, monkeypatch, capsys, app, st)
    assert rc == 0 and d["ok"] is True
    assert asked == [] and d["meta"]["requests"] == 0 and not (tmp_path / "raw").exists()     # the dataset not asked
    assert len(app.gets) == 3 and sorted(app.posts) == SPILLS
    assert {n for n, x in after["details"].items() if x.get("detail")} == set(SPILLS)
    assert after["spills"] == before["spills"] and after["table"] == before["table"]          # the dataset's part as saved
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert set(recs) == set(SPILLS) and all(recs[n]["raw"].get("app") for n in SPILLS)
    assert line == head_of(d) + "spills search: read 21 details; 24 requests, 21 due, 21 read, 0 answers not taken"
    saved = json.dumps(after) + json.dumps(d) + line
    assert TOKEN not in saved and MODULE not in saved and CALL not in saved


def test_a_run_whose_dataset_is_not_due_with_every_detail_saved_makes_no_request(tmp_path, monkeypatch, capsys):
    st = saved_state(only_rows(), SPILLS)
    app = App()
    rc, d, line, before, after, asked = run_not_due(tmp_path, monkeypatch, capsys, app, st)
    assert rc == 0 and d["ok"] is True
    assert asked == [] and app.gets == [] and app.posts == [] and d["meta"]["app"]["requests"] == 0
    assert after["details"] == before["details"] and after["spills"] == before["spills"]
    assert line == head_of(d) + "spills search: no detail due; 0 requests, 0 due, 0 read, 0 answers not taken"


@pytest.mark.parametrize("what,get_hook,post_hook,word", stop_cases())
def test_an_app_failure_on_a_day_the_dataset_is_not_due_keeps_every_saved_record_and_detail(
        tmp_path, monkeypatch, capsys, what, get_hook, post_hook, word):
    st = saved_state(json.loads((FIX / "rows.json").read_text()), SPILLS[:7])
    st["details"][SPILLS[6]]["sig"] = "an earlier read of its rows"            # a changed spill: asked again, last
    was, _ = N.records(copy.deepcopy(st), LATER)
    app = App(post_hook=post_hook, get_hook=get_hook)
    rc, d, line, before, after, asked = run_not_due(tmp_path, monkeypatch, capsys, app, st)
    assert rc == 0 and d["ok"] is True and asked == [], what
    assert after["spills"] == before["spills"] and after["table"] == before["table"], what
    assert {n: x for n, x in after["details"].items() if x.get("detail")} == before["details"], what
    now = {r["source_record_id"]: r for r in d["records"]}
    assert set(now) == {r["source_record_id"] for r in was}, what
    for r in was:
        n = now[r["source_record_id"]]
        assert (n["started_at"], n["reported_at"], n["time_precision"], n["farm"]) == (
            r["started_at"], r["reported_at"], r["time_precision"], r["farm"]), what
        assert n["raw"].get("app") == r["raw"].get("app"), what
    assert line.startswith(head_of(d) + "spills search: ") and word in line.split("spills search: ")[1], what
    assert "secret text" not in line and TOKEN not in line, what


def test_a_slow_app_on_a_day_the_dataset_is_not_due_stops_at_the_time_limit_and_keeps_what_it_read(
        tmp_path, monkeypatch, capsys):
    app = App()
    monkeypatch.setattr(A, "clock", posting_clock(app))             # ten minutes a call
    rc, d, line, before, after, asked = run_not_due(tmp_path, monkeypatch, capsys, app, saved_state(only_rows()))
    assert rc == 0 and d["ok"] is True and asked == [] and len(app.posts) == 3
    assert {n for n, x in after["details"].items() if x.get("detail")} == set(app.posts[:2])
    assert line == head_of(d) + ("spills search: time limit of 25 minutes reached: the rest in the next refresh; "
                                 "6 requests, 21 due, 2 read, 0 answers not taken")


def test_the_line_says_when_the_app_is_not_asked(tmp_path, monkeypatch, capsys):
    rc = N.main(["--at", AT, "--state", str(tmp_path / "s.json"), "--out", str(tmp_path / "out.json"),
                 "--file", str(FIX / "rows.json")], app_get=App().get, app_post=App().post)
    line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith(N.SOURCE_ID + ":"))
    assert rc == 0 and line.endswith("; spills search: not asked: a saved answer is read; 0 requests, 0 due, 0 read, "
                                     "0 answers not taken")
    assert json.loads((tmp_path / "out.json").read_text())["meta"]["app"]["note"] == "not asked: a saved answer is read"
    monkeypatch.setattr(N, "http_get", lambda *a, **k: Resp(b"", 503))      # a first read that fails: nothing saved
    app = App()
    rc = N.main(["--at", AT, "--state", str(tmp_path / "s2.json"), "--out", str(tmp_path / "out2.json"),
                 "--raw-dir", str(tmp_path / "raw")], app_get=app.get, app_post=app.post)
    line = next(x for x in capsys.readouterr().out.splitlines() if x.startswith(N.SOURCE_ID + ":"))
    assert rc == 1 and app.gets == [] and line.endswith("; spills search: not asked: no spill saved; 0 requests, 0 due, "
                                                        "0 read, 0 answers not taken")


def test_the_source_file_and_register_name_both_publications():
    root = Path(__file__).resolve().parents[2]
    src = (root / "data" / "sources" / f"{N.SOURCE_ID}.yaml").read_text()
    assert "appfactory.dec.ny.gov/DERExternalSearch" in src and "data.ny.gov" in src
    assert "three weeks" not in src
    reg = json.loads((root / "data" / "notice-channels" / "ny.json").read_text())
    row = next(r for r in reg["channels"] if r["id"] == "ny-dec-spill-incidents")
    assert any("appfactory.dec.ny.gov" in u for u in row["urls"])


def test_an_open_spill_is_read_again_when_its_row_changes_and_its_empty_close_date_is_none(both):
    _, after = both
    assert A.close_day("1900-01-01") is None and A.close_day("") is None and A.close_day("2026-11-19") == "2026-11-19"
    assert after["2607031"]["raw"]["app"]["close_date"] is None


def test_two_dataset_rows_of_one_material_and_one_app_material(both):
    before, after = both
    r = after["0405840"]
    assert len(r["raw"]["lines"]) == 2 and r["raw"]["app"]["resource_affected"] == ["Soil"]
    assert r["farm"]["record_kind"] == "complaint" == before["0405840"]["farm"]["record_kind"]
    assert r["started_at"] == "2004-08-27T16:45:00-04:00" and r["reported_at"] == "2004-08-27T19:55:00-04:00"


def test_an_old_spill_reported_days_later_keeps_each_clock_on_its_day(both):
    _, after = both
    r = after["0175402"]
    assert r["started_at"] == "2001-10-21T12:00:00-04:00" and r["reported_at"] == "2001-10-25T10:00:00-04:00"
    assert r["waterbody_text"] is None and r["farm"]["record_kind"] == "agency_record"
    assert "app_disagreement" not in r["raw"]


def test_a_material_the_record_does_not_hold_gives_no_resource_even_on_a_farm_only_spill():
    st = with_details(base_state(), ["2607031"])
    st["details"]["2607031"]["detail"]["materials"] = [
        {"MatSpilled": "manure", "Resource_Affected": "Soil", "AmountSpilled": "Unknown"},
        {"MatSpilled": "diesel", "Resource_Affected": "Surface Water", "AmountSpilled": "Unknown"}]
    r = {x["source_record_id"]: x for x in N.records(st, AT)[0]}["2607031"]
    assert r["farm"]["record_kind"] == "complaint" and r["raw"]["app"]["resource_affected"] == ["Soil"]


def test_an_app_material_spelled_otherwise_counts_only_when_it_is_itself_farm_waste():
    st = with_details(base_state(), ["2607031"])
    st["details"]["2607031"]["detail"]["materials"] = [
        {"MatSpilled": "liquid manure", "Resource_Affected": "Surface Water", "AmountSpilled": "Unknown"}]
    r = {x["source_record_id"]: x for x in N.records(st, AT)[0]}["2607031"]
    assert r["farm"]["record_kind"] == "agency_record"
    st["details"]["2607031"]["detail"]["materials"].append(
        {"MatSpilled": "diesel", "Resource_Affected": "Surface Water", "AmountSpilled": "Unknown"})
    r = {x["source_record_id"]: x for x in N.records(st, AT)[0]}["2607031"]
    assert r["farm"]["record_kind"] == "complaint"


@pytest.mark.parametrize("change", [{"materials": []}, {"Spill_Time": ""}, {"Received_Time": ""}])
def test_a_second_answer_with_less_keeps_the_saved_detail(tmp_path, change):
    rows = only_rows()
    app = App()
    run(tmp_path, app, rows=rows)
    for a in rows["rows"]:
        if a["spill_number"] == "2607031":
            a["county"] = a["county"] + " "
    thin = answer_of("2607031")
    if "materials" in change:
        thin["data"]["SpillDescriptionList"]["List"] = []
    else:
        thin["data"]["SpillDetails"].update(change)
    app2 = App(answers={**only(SPILLS), "2607031": thin})
    rc, d = run(tmp_path, app2, "2026-12-24T16:00:00Z", rows=rows)
    r = {x["source_record_id"]: x for x in d["records"]}["2607031"]
    assert app2.posts == ["2607031"]
    assert r["farm"]["record_kind"] == "agency_record" and r["started_at"] == "2026-10-24T09:47:00-04:00"
    app3 = App()
    run(tmp_path, app3, "2026-12-25T16:00:00Z", rows=rows)
    assert app3.posts == []                         # asked again at the next change of its rows


@pytest.mark.parametrize("day,clock_text,word", [("2026-03-08", "02:30:00", "does not exist"),
                                                 ("2026-11-01", "01:30:00", "occurs twice")])
def test_a_clock_the_clock_change_skips_or_repeats_keeps_the_day(day, clock_text, word):
    assert A.clock_iso(day, clock_text, N.TZ)[0] is None and word in A.clock_iso(day, clock_text, N.TZ)[1]
    assert A.clock_iso("2026-11-01", "03:30:00", N.TZ) == ("2026-11-01T03:30:00-05:00", None)
    st = with_details(base_state(), ["2607322"])
    st["spills"]["2607322"]["lines"][0]["spill_date"] = day + "T00:00:00.000"
    st["details"]["2607322"]["detail"].update(Spill_Date=day, Spill_Time=clock_text)
    r = {x["source_record_id"]: x for x in N.records(st, AT)[0]}["2607322"]
    assert r["started_at"].startswith(day + "T00:00:00") and word in r["raw"]["app_clock_notes"][0]


def test_the_record_note_names_both_ways_a_spill_is_decs_record(both):
    _, after = both
    assert "Surface Water as the resource affected" in after["2607031"]["raw"]["record_note"]
