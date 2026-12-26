"""Iowa DNR's fish kills caused by animal waste (ingest/ia_fish_kills.py): farm waste releases from the Fish Kill
Database's list and event pages, and the tie to a field office spill record. The files in fixtures/ia_fish_kills/ are
real reads of programs.iowadnr.gov (2026-12-21): list.json holds 18 of the answer's 1,035 rows exactly as DNR wrote
them (the 13 animal-waste kills from 2019 on; 494, a hog confinement discharge; 873, a dairy feedlot's runoff; 466, a
kill with no point; 483, an animal-waste kill of 1999; 1084, a kill of another cause), its total set to the rows
kept; the event pages are whole. Run from pipeline/: python -m pytest tests/test_ia_fish_kills.py -q
"""
from __future__ import annotations

import copy
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import event  # noqa: E402
from ingest import ia_fish_kills as K  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ia_fish_kills"
AT = "2026-12-21T23:00:00Z"
PAGES = ("1077", "1078", "494", "873", "466", "991")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError(f"no network in tests: {a}")
    monkeypatch.setattr(K, "http_get", refuse)
    monkeypatch.setattr(K.time, "sleep", lambda s: None)


def answer() -> dict:
    return json.loads((FIX / "list.json").read_text(encoding="utf-8"))


def page(key: str) -> str:
    return (FIX / f"event-{key}.html").read_text(encoding="utf-8")


def state_of(pages=PAGES) -> dict:
    st: dict = {}
    K.fold_list(st, K.check_list(answer(), None), AT)
    for key in pages:
        st["events"][key].update(page=K.parse_page(page(key)), page_read_at=AT)
    return st


def rec(key: str, pages=PAGES) -> dict:
    return K.make_record(key, state_of(pages)["events"][key], AT)


def spill(sid="219999", county="Louisa County", day="2025-10-16", water="Otter Creek", fish_kill=False, **kw) -> dict:
    """A record as the field office spill reader writes it (the fields the tie reads)."""
    return event(source_id=K.SPILL_SOURCE, source_record_id=sid, event_type="farm_release", status="unknown",
                 waterbody_text=water, started_at=f"{day}T07:00:00-05:00" if day else None, time_precision="minute",
                 raw={"county": county, "state": "IA", "spill_number": f"{sid}-X"},
                 farm={"record_kind": "agency_record", "water_reached": "yes" if water else "not stated",
                       "fish_kill": fish_kill}, **kw)


# ---------------------------------------------------------------- the list

def test_the_list_keeps_animal_waste_kills_from_2000_and_counts_the_rest():
    st: dict = {}
    rows = K.check_list(answer(), None)
    got = K.fold_list(st, rows, AT)
    assert len(rows) == 18 and got["new"] == 16 and got["left_out"] == 1
    assert "483" not in st["events"]                    # an animal-waste kill of 1999-10-25: before 2000
    assert "1084" not in st["events"]                   # cause Ammonia/Fertilizer
    assert st["list"]["count"] == 18 and st["list"]["kept"] == 16
    assert st["list"]["left_out"] == {"before": "2000-01-01", "by_year": {"1999": 1}, "count": 1}
    assert {k for k in st["events"]} >= {"1077", "1078", "991", "494", "873", "466"}


def test_a_list_of_another_shape_or_short_of_the_last_good_count_is_refused():
    a = answer()
    with pytest.raises(ValueError, match="another shape"):
        K.check_list({"rows": a["rows"]}, None)                                 # no total
    with pytest.raises(ValueError, match="another shape"):
        K.check_list({"total": 19, "rows": a["rows"]}, None)                    # total differs from the rows
    bad = copy.deepcopy(a)
    del bad["rows"][3]["originWaterbody"]
    with pytest.raises(ValueError, match="lacks a field"):
        K.check_list(bad, None)
    bad = copy.deepcopy(a)
    bad["rows"][0]["date"] = "soon"
    with pytest.raises(ValueError, match="cannot be read"):
        K.check_list(bad, None)
    with pytest.raises(ValueError, match="another shape"):
        K.check_list([], None)
    short = {"total": 7, "rows": a["rows"][:7]}                # 11 fewer than 18: more than 10 and 5 per cent
    with pytest.raises(ValueError, match="short list"):
        K.check_list(short, 18)
    assert len(K.check_list({"total": 8, "rows": a["rows"][:8]}, 18)) == 8      # 10 fewer: taken
    assert len(K.check_list(a, 18)) == 18
    with pytest.raises(ValueError, match="short list"):
        K.check_list({"total": 17, "rows": a["rows"][1:]}, 400)                 # 383 of 400: more than 5 per cent
    assert len(K.check_list({"total": 18, "rows": a["rows"]}, 28)) == 18        # 10 fewer than 28: taken


def run(tmp_path, monkeypatch, at=AT, list_text=None, pages=None, spills=None, budget=None) -> tuple[dict, dict, int]:
    """One networked run with the host's answers replaced: (events file, state, requests)."""
    calls = []
    lt = list_text if list_text is not None else (FIX / "list.json").read_text(encoding="utf-8")
    pg = {k: page(k) for k in PAGES} if pages is None else pages

    def fake_get(url, counter):
        counter.take()
        calls.append(url)
        if url == K.LIST_URL:
            return lt
        key = url.rsplit("/", 1)[-1]
        if key not in pg:
            raise requests.ConnectionError("refused")
        return pg[key]
    monkeypatch.setattr(K, "get_text", fake_get)
    sp = tmp_path / "spills.json"
    if spills is not None:
        sp.write_text(json.dumps({"source_id": K.SPILL_SOURCE, "ok": True, "records": spills}))
    argv = ["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json"),
            "--raw-dir", str(tmp_path / "raw"), "--spills", str(sp)] + (["--budget", str(budget)] if budget else [])
    K.main(argv)
    return (json.loads((tmp_path / "out.json").read_text()), json.loads((tmp_path / "state.json").read_text()),
            len(calls))


def test_a_short_or_reshaped_list_replaces_nothing(tmp_path, monkeypatch):
    out, st, n = run(tmp_path, monkeypatch)
    assert out["ok"] is False and out["count"] == 16          # pages of 10 events not in the fixtures failed
    assert n == 11 and st["list"]["count"] == 18
    later = "2026-12-22T20:00:00Z"                             # 21 hours later: the list is due
    a = answer()
    short = json.dumps({"total": 7, "rows": a["rows"][:7]})
    out2, st2, _ = run(tmp_path, monkeypatch, at=later, list_text=short, pages={})
    assert out2["count"] == 16 and set(st2["events"]) == set(st["events"])
    assert not any(e.get("off_list_since") for e in st2["events"].values())
    assert "short list" in st2["list"]["last_failure"]["reason"] and st2["list"]["count"] == 18
    reshaped = json.dumps({"total": 18, "items": a["rows"]})
    out3, st3, _ = run(tmp_path, monkeypatch, at="2026-12-23T18:00:00Z", list_text=reshaped, pages={})
    assert out3["count"] == 16 and "another shape" in st3["list"]["last_failure"]["reason"]
    assert not any(e.get("off_list_since") for e in st3["events"].values())


def test_the_budget_and_a_second_run(tmp_path, monkeypatch):
    every = {k: page(k) for k in PAGES}
    out, st, n = run(tmp_path, monkeypatch, pages=every)
    # the list and 10 pages, newest kill first: the 13 kills from 2019 on hold the first ten places
    assert n == 1 + K.PAGE_BUDGET
    read = {k for k, e in st["events"].items() if e.get("page_read_at")}
    assert read == {"1077", "1078"}                           # the other eight newest have no fixture: failed, kept
    assert sum(1 for e in st["events"].values() if e.get("failures")) == 8
    assert out["meta"]["requests"] == 11 and out["meta"]["pages_read"] == 2 and out["meta"]["pages_failed"] == 8
    # half an hour later: the list is not due, the failed pages wait their backoff, the rest of the queue is read
    out2, st2, n2 = run(tmp_path, monkeypatch, at="2026-12-21T23:30:00Z", pages=every)
    assert out2["meta"]["list"]["note"] == "not due" and n2 == 6          # the six events left in the queue
    assert {"494", "873", "466", "991"} <= {k for k, e in st2["events"].items() if e.get("page_read_at")}
    assert out2["count"] == 16
    # --budget can lower the pages a run, never raise them
    assert K.pages_to_read(st2, "2026-12-25T00:00:00Z", 50) == K.pages_to_read(st2, "2026-12-25T00:00:00Z", 10 ** 6)[:50]
    _, _, n3 = run(tmp_path, monkeypatch, at="2026-12-25T00:00:00Z", pages=every, budget=50)
    assert n3 <= 1 + K.PAGE_BUDGET


def test_a_changed_row_is_read_again_and_an_event_off_the_list_keeps_its_record():
    st = state_of()
    a = answer()
    rows = copy.deepcopy(a["rows"])
    for r in rows:
        if r["id"] == 1077:
            r["magnitude"]["estFishKilled"] = 10200
    K.fold_list(st, rows, AT)
    assert st["events"]["1077"]["changed"] is True
    assert "1077" in K.pages_to_read(st, AT, 10)
    rows2 = [r for r in rows if r["id"] != 1078]
    K.fold_list(st, rows2, "2026-12-22T23:00:00Z")
    assert st["events"]["1078"]["off_list_since"] == "2026-12-22T23:00:00Z"
    r = K.make_record("1078", st["events"]["1078"], AT)
    assert r["raw"]["_off_list_since"] == "2026-12-22T23:00:00Z"
    # a cause DNR changes takes the event out of the records once its page says the same
    rows3 = copy.deepcopy(rows)
    for x in rows3:
        if x["id"] == 1077:
            x["cause"] = "Unknown"
    K.fold_list(st, rows3, "2026-12-23T23:00:00Z")
    recs, _ = K.records(st, [], AT)
    assert "ia-dnr-fish-kills-animal-waste:1077" in {x["event_id"] for x in recs}
    K.apply_page(st["events"]["1077"], K.parse_page(page("1077").replace(
        '<dd class="col-7">Animal Waste</dd>', '<dd class="col-7">Unknown</dd>')), AT)
    recs, _ = K.records(st, [], AT)
    assert "ia-dnr-fish-kills-animal-waste:1077" not in {x["event_id"] for x in recs}


# ---------------------------------------------------------------- the page and the record

def test_the_event_page_fields():
    p = K.parse_page(page("1077"))
    assert p["event_id"] == "1077" and p["kill_date"] == "11/23/2025" and p["mode"] == "Pumping Incident"
    assert p["created"] == "8/26/2026 2:17:21 PM" and p["last_update"] == "8/26/2026 3:24:43 PM"
    assert p["kill_length"] == "2.00 miles" and p["valuation"] == "$1,821.07" and p["county"] == "Franklin"
    assert p["onsite_comments"].startswith("Fishkill was caused by a manure dragline setup failure")
    assert p["place_words"] == "Popejoy" and p["lat"] == "42.58113"
    assert "Otter Creek & Otter Creek" in K.parse_page(page("1078"))["onsite_comments"]
    with pytest.raises(ValueError, match="not a fish kill event page"):
        K.parse_page("<html><title>Error</title></html>")
    cut = page("1077").replace("Created Date", "Created")
    with pytest.raises(ValueError, match="lacks Created Date"):
        K.parse_page(cut)


def test_a_hog_confinement_discharge():
    r = rec("494")
    assert r["event_type"] == "farm_release" and r["status"] == "unknown" and r["ended_at"] is None
    assert r["started_at"] == "2001-09-06T00:00:00-05:00" and r["time_precision"] == "day"
    assert r["reported_at"] is None and r["waterbody_text"] == "South Fork Iowa River"
    assert r["farm"] == {"record_kind": "agency_record", "material_as_written": "Animal Waste", "animal": "swine",
                         "water_reached": "yes", "fish_kill": True, "animal_basis": 'the Animal Type field: "Hogs"',
                         "water_reached_words": "Cause: Animal Waste; Origin Waterbody: South Fork Iowa River",
                         "cause_as_written": "Cause Origin: Anthropogenic; Mode: Discharge; Animal Waste Source: "
                                             "Confinement"}
    assert r["raw"]["reached_water"] is True and r["raw"]["started_basis"] == "fish kill"
    assert r["volume_gal"] is None and r["volume_text"] is None and "quantity_as_written" not in r["farm"]
    assert r["source_url"] == "https://programs.iowadnr.gov/fishkill/events/494"
    assert r["raw"]["onsite_comments"].startswith("The loss of fish occurred as a result of a discharge of hog manure")


def test_a_feedlot_runoff_kill():
    r = rec("873")
    assert r["farm"]["animal"] == "cattle" and r["farm"]["animal_basis"] == 'the Animal Type field: "Cattle (Dairy)"'
    assert r["farm"]["cause_as_written"] == "Cause Origin: Anthropogenic; Mode: Runoff; Animal Waste Source: Feedlot"
    assert r["waterbody_text"] == "Unnamed Tributary to Wapsipinicon River" and r["farm"]["water_reached"] == "yes"


def test_the_noon_is_never_a_time_and_the_created_date_is_the_publication_time():
    r = rec("1077")
    assert r["raw"]["row"]["date"] == "2025-11-23T12:00:00"
    assert r["started_at"] == "2025-11-23T00:00:00-06:00" and r["time_precision"] == "day"
    assert r["published_at"] == "2026-08-26T14:17:21-05:00" and r["source_updated_at"] == "2026-08-26T15:24:43-05:00"
    assert r["raw"]["created_as_written"] == "8/26/2026 2:17:21 PM"
    old = rec("466")
    assert old["published_at"] == "2001-07-26T00:00:00-05:00" and old["raw"]["created_as_written"] == "7/26/2001 12:00:00 AM"
    unread = K.make_record("1070", state_of(())["events"]["1070"], AT)        # no page read yet
    assert unread["published_at"] is None and unread["started_at"] == "2025-03-10T00:00:00-05:00"


def test_an_estimated_point_says_so_and_a_kill_with_no_point_has_none():
    r = rec("991")
    assert (r["lat"], r["lon"], r["coord_source"]) == (42.00722, -92.42936, "source")
    assert r["raw"]["_coord_note"] == "Iowa DNR marks this location as estimated"
    assert r["raw"]["estimated_location"] is True and r["coord_precision_m"] is None
    assert "_coord_note" not in rec("1077")["raw"]
    n = rec("466")
    assert n["lat"] is None and n["lon"] is None and n["coord_source"] is None and n["waterbody_text"] == "Pond"
    assert n["raw"]["page"]["no_location_note"] is True and "_coord_note" not in n["raw"]


def test_the_animal_by_fixed_words():
    assert K.animal_of("Hogs")[0] == "swine"
    for c in ("Cattle (Dairy)", "Cattle (Beef)", "Cattle (Unspecified)"):
        assert K.animal_of(c)[0] == "cattle"
    assert K.animal_of("Poultry")[0] == "poultry" and K.animal_of("Turkeys")[0] == "poultry"
    assert K.animal_of("Multiple Animals")[0] == "mixed" and K.animal_of("Hogs and Cattle")[0] == "mixed"
    assert K.animal_of("Unknown/Unspecified") == ("not stated", 'the Animal Type field: "Unknown/Unspecified"')
    assert K.animal_of(None) == ("not stated", None)


# ---------------------------------------------------------------- the tie to a spill record

def test_a_spill_record_with_the_same_county_days_and_water_ties():
    k = rec("1078")                                    # Louisa, 2025-10-17, "Unnamed Tributary to Otter Creek ..."
    k["waterbody_text"] = "Otter Creek"                # the pipeline's comparison reads names of six words at most
    s = spill()
    dup, basis, n = K.tie_for(k, [s])
    assert dup == s["event_id"] and n == 1
    assert basis == ("Iowa DNR's field office spill record 219999-X names the same county (Louisa County) and the same "
                     'water ("Otter Creek"), and the spill was discovered on 2025-10-16, within 2 days before the kill '
                     "on 2025-10-17.")
    for day in ("2025-10-15", "2025-10-17"):          # two days before and the kill's day both tie
        assert K.tie_for(k, [spill(day=day)])[0] == s["event_id"]
    tri = dict(k, waterbody_text="Unnamed Tributary to Otter Creek")
    assert K.tie_for(tri, [spill(water="tributary of Otter Creek")])[0]


def test_each_condition_missing_ties_nothing():
    k = rec("1078")
    k["waterbody_text"] = "Otter Creek"
    assert K.tie_for(k, [spill(county="Henry County")])[0] is None                 # another county
    assert K.tie_for(k, [spill(day="2025-10-14")])[0] is None                      # three days before
    assert K.tie_for(k, [spill(day="2025-10-18")])[0] is None                      # after the kill
    assert K.tie_for(k, [spill(day=None)])[0] is None                              # no start
    assert K.tie_for(k, [spill(water="Mud Creek")])[0] is None                     # another water
    assert K.tie_for(k, [spill(water=None)])[0] is None                            # the spill names no water
    assert K.tie_for(rec("1077"), [spill(county="Franklin County", day="2025-11-23", water="Drainage Ditch 2")])[0] \
        is None                                                                    # a ditch names no particular water
    two = K.tie_for(k, [spill(sid="1"), spill(sid="2")])
    assert two == (None, None, 2)                                                  # two candidates tie neither
    nocounty = copy.deepcopy(k)
    nocounty["raw"]["county"] = None
    assert K.tie_for(nocounty, [spill()])[0] is None


def test_a_tie_marks_the_record_and_an_unreadable_spill_file_keeps_the_saved_ties(tmp_path, monkeypatch):
    st = state_of()
    st["events"]["1056"]["row"]["originWaterbody"] = "Mud Creek"
    s = spill(sid="300", county="O'Brien County", day="2024-07-17", water="Mud Creek")
    recs, counts = K.records(st, [s], AT)
    tied = {r["event_id"]: r for r in recs if r["duplicate_of"]}
    assert set(tied) == {"ia-dnr-fish-kills-animal-waste:1056"} and counts["tied"] == 1
    assert tied["ia-dnr-fish-kills-animal-waste:1056"]["duplicate_of"] == s["event_id"]
    assert "O'Brien County" in tied["ia-dnr-fish-kills-animal-waste:1056"]["raw"]["duplicate_basis"]
    recs2, counts2 = K.records(st, None, AT)                       # the spill file cannot be read
    assert counts2["from_saved"] is True and counts2["tied"] == 1
    recs3, counts3 = K.records(st, [], AT)                         # read, and the spill record is gone
    assert counts3["tied"] == 0 and not any(r["duplicate_of"] for r in recs3)
    assert K.load_spills(tmp_path / "missing.json") is None
    (tmp_path / "bad.json").write_text("{")
    assert K.load_spills(tmp_path / "bad.json") is None


def test_the_spill_reader_runs_before_this_reader_in_the_feed_loop():
    # the Makefile runs the feeds in sorted module order: the spill file a run ties to is that run's
    assert sorted(["ia_fish_kills", "ia_dnr_focomp_spills", "ia_dnr_focomp"])[-1] == "ia_fish_kills"


# ---------------------------------------------------------------- the status build

def test_a_tied_record_colours_nothing_and_an_untied_one_is_placed_on_its_named_water():
    from build import status as S
    from tests.test_status import NOW, ev, iso, tmp_events, world

    def as_ma(rid, dup=None):
        r = rec("1056")
        # no point: a farm record's name is matched where its town is among the water's towns (status.py
        # Resolver.farm_name_place; this test world holds no county outlines for Massachusetts)
        return ev(rid, event_type="farm_release", status="unknown", water_slugs=[], waterbody_text="Test River",
                  started_at=iso(NOW - timedelta(days=2)), time_precision="day", farm=r["farm"],
                  raw={"reached_water": True, "started_basis": "fish kill", "municipality": "Testville"},
                  duplicate_of=dup)

    def world_t(d):
        w = world(d)
        w["waters"]["test-river-ma"]["towns"] = ["Testville"]
        return w
    spill_rec = ev("s", event_type="farm_release", status="unknown", water_slugs=["other-pond-ma"],
                   started_at=iso(NOW - timedelta(days=3)), time_precision="day",
                   farm={"record_kind": "agency_record", "water_reached": "yes"})
    untied = as_ma("k")
    st, hist = S.build(now=NOW, write=False, **world_t(tmp_events([untied])))
    pl = st["placements"]["ma-test:k"]
    assert "test-river-ma" in pl["water_slugs"] and not pl.get("duplicate_of")
    assert st["waters"]["test-river-ma"]["status_by_category"]["farm"] == "yellow"
    tied = as_ma("k", dup="ma-test:s")
    st2, _ = S.build(now=NOW, write=False, **world_t(tmp_events([tied, spill_rec])))
    assert st2["placements"]["ma-test:k"]["duplicate_of"] == "ma-test:s"
    assert st2["waters"].get("test-river-ma", {}).get("status", "grey") == "grey"
    assert st2["waters"]["other-pond-ma"]["status_by_category"]["farm"] == "yellow"


# ---------------------------------------------------------------- staged changes, strict reads, withdrawals

def test_a_changed_row_waits_for_its_page_and_a_failed_page_keeps_the_whole_saved_record():
    st = state_of()
    rows = copy.deepcopy(answer()["rows"])
    for r in rows:
        if r["id"] == 1077:
            r["originWaterbody"] = "Changed Creek"
    K.fold_list(st, rows, "2026-12-22T23:00:00Z")
    before = K.make_record("1077", st["events"]["1077"], AT)
    assert before["waterbody_text"] == "Drainage Ditch 2" and before["raw"]["row"]["originWaterbody"] == "Drainage Ditch 2"
    K.note_failure(st["events"]["1077"], "2026-12-22T23:00:00Z")
    assert K.make_record("1077", st["events"]["1077"], AT)["waterbody_text"] == "Drainage Ditch 2"
    K.apply_page(st["events"]["1077"], K.parse_page(page("1077")), "2026-12-23T00:00:00Z")
    after = K.make_record("1077", st["events"]["1077"], AT)
    assert after["waterbody_text"] == "Changed Creek" and "pending_row" not in st["events"]["1077"]


def test_a_page_that_disagrees_with_the_staged_row_is_a_failed_read():
    st = state_of()
    rows = copy.deepcopy(answer()["rows"])
    for r in rows:
        if r["id"] == 1077:
            r["county"] = "Hardin"
    K.fold_list(st, rows, "2026-12-22T23:00:00Z")
    with pytest.raises(ValueError, match="disagree"):
        K.apply_page(st["events"]["1077"], K.parse_page(page("1077")), AT)
    assert K.make_record("1077", st["events"]["1077"], AT)["raw"]["county"] == "Franklin County"


@pytest.mark.parametrize("change", [
    lambda r: r.update(cause=None),                              # a null cause
    lambda r: r.update(magnitude={}),                            # an empty nested object where one was filled
    lambda r: r.update(awEvent={}),
    lambda r: r["magnitude"].update(estFishKilled="many"),
    lambda r: r.update(lat="42.5"),
    lambda r: r.update(lat=None),                                # a latitude without its longitude
    lambda r: r.update(estLoc="false"),
    lambda r: r.update(impactedSegs=[{}]),
    lambda r: r.update(date="2025-02-30T12:00:00"),              # not a day
    lambda r: r.update(originWaterbody=None),
])
def test_a_row_of_another_shape_fails_the_whole_list_and_nothing_saved_changes(change):
    st = state_of()
    saved = copy.deepcopy(st)
    a = answer()
    for r in a["rows"]:
        if r["id"] == 1077:
            change(r)
    with pytest.raises(ValueError):
        K.check_list(a, 18)
    assert st == saved


def test_a_repeated_id_fails_the_list():
    a = answer()
    twin = copy.deepcopy(next(r for r in a["rows"] if r["id"] == 1077))
    twin["originWaterbody"] = "Other Creek"
    a["rows"].append(twin)
    a["total"] = len(a["rows"])
    with pytest.raises(ValueError, match="repeats an event"):
        K.check_list(a, None)


def test_a_page_cut_short_or_laid_out_anew_is_a_failed_read_and_an_empty_section_is_kept_as_empty():
    whole = page("1077")
    with pytest.raises(ValueError):
        K.parse_page(whole[:whole.index("</dl>")])                       # cut before the list of fields closes
    with pytest.raises(ValueError):
        K.parse_page(whole[:whole.index("</main>")])                     # cut before the page's end
    no_comments = whole.replace("Onsite Comments", "Notes")
    with pytest.raises(ValueError, match="onsite comments"):
        K.parse_page(no_comments)
    no_segments = whole.replace("Impacted Assessment Segments", "Segments")
    with pytest.raises(ValueError, match="segments"):
        K.parse_page(no_segments)
    extra = whole.replace('<div class="card-body">', '<div class="card-body extra">')
    assert K.parse_page(extra)["onsite_comments"].startswith("Fishkill was caused by a manure dragline")
    empty = K.parse_page(whole.replace(
        "<p>Fishkill was caused by a manure dragline setup failure that killed fish along a two mile stretch of "
        "Drainage Ditch 2.</p>", ""))
    assert empty["onsite_comments"] == ""
    bad_point = whole.replace("<span>42.58113</span>", "<span>north</span>")
    with pytest.raises(ValueError, match="point"):
        K.parse_page(bad_point)


def test_no_value_from_an_answer_enters_an_error_text(tmp_path, monkeypatch):
    a = answer()
    a["total"] = "PRIVATE_SENTINEL"
    out, st, _ = run(tmp_path, monkeypatch, list_text=json.dumps(a), pages={})
    assert "PRIVATE_SENTINEL" not in json.dumps(out) and "PRIVATE_SENTINEL" not in json.dumps(st)
    b = answer()
    b["rows"][0]["cause"] = {"PRIVATE_SENTINEL": 1}
    out, st, _ = run(tmp_path, monkeypatch, at="2026-12-22T20:00:00Z", list_text=json.dumps(b), pages={})
    assert "PRIVATE_SENTINEL" not in json.dumps(out) and "PRIVATE_SENTINEL" not in json.dumps(st)
    wrong = page("1077").replace("Fish Kill Event #1077", "Fish Kill Event #PRIVATE_SENTINEL")
    with pytest.raises(ValueError) as e:
        K.parse_page(wrong)
    assert "PRIVATE_SENTINEL" not in str(e.value)


def tie_run(tmp_path, monkeypatch, at, spill_file):
    """A run with no list due and no page to read, over a state whose event 1056 names Mud Creek."""
    sp = tmp_path / "spills.json"
    sp.write_text(json.dumps(spill_file) if not isinstance(spill_file, str) else spill_file)
    monkeypatch.setattr(K, "get_text", lambda url, counter: pytest.fail("no request"))
    K.main(["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json"),
            "--raw-dir", str(tmp_path / "raw"), "--spills", str(sp), "--budget", "0"])
    out = json.loads((tmp_path / "out.json").read_text())
    return {r["event_id"]: r for r in out["records"]}["ia-dnr-fish-kills-animal-waste:1056"], out


def test_a_failed_malformed_or_shorter_spill_file_keeps_the_saved_ties(tmp_path, monkeypatch):
    st = state_of()
    st["events"]["1056"]["row"]["originWaterbody"] = "Mud Creek"
    st["list"]["checked_at"] = AT
    for e in st["events"].values():
        e["page_read_at"] = e.get("page_read_at") or AT
    (tmp_path / "state.json").write_text(json.dumps(st))
    s = spill(sid="300", county="O'Brien County", day="2024-07-17", water="Mud Creek")
    other = spill(sid="301", county="Lyon County", day="2020-01-01", water="Rock River")
    good = {"source_id": K.SPILL_SOURCE, "ok": True, "records": [s, other]}
    k, _ = tie_run(tmp_path, monkeypatch, "2026-12-22T00:00:00Z", good)
    assert k["duplicate_of"] == s["event_id"]
    for bad in ({"source_id": K.SPILL_SOURCE, "ok": False, "records": []},
                {"source_id": K.SPILL_SOURCE, "ok": True, "records": [None]},
                {"source_id": K.SPILL_SOURCE, "ok": True, "records": [other]},           # shorter than before
                {"source_id": K.SPILL_SOURCE, "ok": True, "records": "none"},
                "{"):
        k, out = tie_run(tmp_path, monkeypatch, "2026-12-22T01:00:00Z", bad)
        assert k["duplicate_of"] == s["event_id"], bad
        assert out["meta"]["tie"]["from_saved"] is True
    gone = {"source_id": K.SPILL_SOURCE, "ok": True, "records": [other, spill(sid="302", county="Lyon County")]}
    k, _ = tie_run(tmp_path, monkeypatch, "2026-12-22T02:00:00Z", gone)
    assert k["duplicate_of"] is None                       # a whole file without that spill unties it


def test_a_corrected_date_before_2000_withdraws_the_record():
    st = state_of()
    rows = copy.deepcopy(answer()["rows"])
    for r in rows:
        if r["id"] == 1077:
            r["date"] = "1999-11-23T12:00:00"
    K.fold_list(st, rows, "2026-12-22T23:00:00Z")
    recs, _ = K.records(st, [], AT)
    assert {r["started_at"][:10] for r in recs if r["event_id"].endswith(":1077")} == {"2025-11-23"}
    K.apply_page(st["events"]["1077"], K.parse_page(page("1077").replace("11/23/2025", "11/23/1999")), AT)
    recs, _ = K.records(st, [], AT)
    assert not any(r["event_id"].endswith(":1077") for r in recs)
    assert all(r["started_at"] >= "2000-01-01" for r in recs)
    assert K.withdrawn(st) == {"1077": "DNR's record now dates the kill before 2000-01-01"}


def test_the_created_date_in_both_forms_by_the_iowa_clock_rule():
    assert K.page_clock("8/26/2026 2:17 PM") == "2026-08-26T14:17:00-05:00"
    assert K.page_clock("8/26/2026 2:17:21 PM") == "2026-08-26T14:17:21-05:00"
    assert K.page_clock("7/26/2001 12:00:00 AM") == "2001-07-26T00:00:00-05:00"
    assert K.page_clock("3/8/2026 2:30:00 AM") == "2026-03-08T02:30:00-06:00"     # the spring gap: standard, as typed
    assert K.page_clock("11/1/2026 1:30:00 AM") == "2026-11-01T01:30:00-05:00"    # the repeated hour: the first
    assert K.page_clock("8/26/2026 14:17 PM") is None and K.page_clock("soon") is None
    st = state_of()
    rows = copy.deepcopy(answer()["rows"])
    for r in rows:
        if r["id"] == 1077:
            r["magnitude"]["estFishKilled"] = 10200
    K.fold_list(st, rows, "2026-12-22T23:00:00Z")
    K.apply_page(st["events"]["1077"], K.parse_page(page("1077").replace("8/26/2026 2:17:21 PM", "pending")), AT)
    r = K.make_record("1077", st["events"]["1077"], AT)
    assert r["published_at"] == "2026-08-26T14:17:21-05:00" and r["raw"]["created_as_written"] == "8/26/2026 2:17:21 PM"


def test_every_request_counts_against_a_finite_budget_follow_ups_included(tmp_path, monkeypatch):
    from http_fallback import RequestBudgetSpent

    class Answer:
        def __init__(self, text):
            self.text = text

        def raise_for_status(self):
            return None
    texts = {K.LIST_URL: (FIX / "list.json").read_text(encoding="utf-8")}
    sent = []

    def transport(url, request_budget=None, **kw):
        if not request_budget.take():                # each read sends one follow-up request (a redirect hop)
            raise RequestBudgetSpent("spent")
        sent.append(url)
        key = url.rsplit("/", 1)[-1]
        return Answer(texts.get(url) or (page(key) if key in PAGES else page("1077").replace("#1077", f"#{key}")))
    monkeypatch.setattr(K, "http_get", transport)
    K.main(["--at", AT, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json"),
            "--raw-dir", str(tmp_path / "raw"), "--spills", str(tmp_path / "none.json")])
    out = json.loads((tmp_path / "out.json").read_text())
    assert out["meta"]["requests"] <= K.REQUEST_BUDGET == 11
    # the list, then four pages of two requests each; the fifth page's follow-up finds the budget spent
    assert out["meta"]["pages_read"] + out["meta"]["pages_failed"] == 4 and out["count"] == 16


def test_the_animal_from_the_sources_values():
    assert K.animal_of("Mixed Hogs")[0] == "swine"
    assert K.animal_of("Mixed feed")[0] == "not stated"
    assert K.animal_of("Multiple Animals")[0] == "mixed"
    assert K.animal_of("Hogs and Cattle")[0] == "mixed"
    assert K.animal_of("Cattle (Dairy)")[0] == "cattle"


def test_the_registry_says_a_point_when_recorded():
    import yaml
    reg = yaml.safe_load((Path(__file__).resolve().parents[2] / "data/sources/ia-dnr-fish-kills-animal-waste.yaml")
                         .read_text(encoding="utf-8"))
    assert "a point when recorded" in reg["access_detail"]
    assert "at least 20 hours apart" in reg["cadence"]


# ---------------------------------------------------------------- the list a few events short, and the point tie

def test_a_list_a_few_events_short_is_taken_and_an_event_gone_keeps_its_record(tmp_path, monkeypatch):
    out, st, _ = run(tmp_path, monkeypatch)
    a = answer()
    nine = [r for r in a["rows"] if r["id"] not in (1077, 1078, 1070, 1056, 1048, 1023, 1008, 1021, 1022)]
    out2, st2, _ = run(tmp_path, monkeypatch, at="2026-12-22T20:00:00Z",
                       list_text=json.dumps({"total": len(nine), "rows": nine}), pages={})
    assert st2["list"]["count"] == 9 and out2["count"] == 16
    gone = {r["event_id"]: r for r in out2["records"]}["ia-dnr-fish-kills-animal-waste:1077"]
    assert gone["raw"]["_off_list_since"] == "2026-12-22T20:00:00Z"
    assert gone["raw"]["_last_seen_in_source"] == AT


def test_a_spill_with_its_fish_kill_box_within_1000_m_ties_without_a_water_name():
    k = rec("1077")                                     # Franklin, 2025-11-23, "Drainage Ditch 2", 42.58113, -93.38585
    s = spill(sid="209322", county="Franklin County", day="2025-11-23", water=None, fish_kill=True,
              lat=42.58015, lon=-93.379518)
    dup, basis, n = K.tie_for(k, [s])
    assert dup == s["event_id"] and n == 1
    assert basis == ("Iowa DNR's field office spill record 209322-X names the same county (Franklin County) and marks "
                     "a fish kill, its point is 530 m from the kill's, and the spill was discovered on 2025-11-23, "
                     "within 2 days before the kill on 2025-11-23.")
    assert K.tie_for(k, [dict(s, farm=dict(s["farm"], fish_kill=False))])[0] is None      # box not checked
    assert K.tie_for(k, [dict(s, lat=42.5911)])[0] is None                                  # 1,120 m away
    assert K.tie_for(k, [dict(s, lat=None, lon=None)])[0] is None                           # no point
    assert K.tie_for(k, [dict(s, raw=dict(s["raw"], county="Hardin County"))])[0] is None   # another county
    assert K.tie_for(k, [s, spill(sid="2", county="Franklin County", day="2025-11-22", water=None, fish_kill=True,
                                  lat=42.581, lon=-93.384)]) == (None, None, 2)            # two qualify: no tie


# ---------------------------------------------------------------- whole spill records, valid points, whole pages

def test_a_spill_file_of_records_without_the_tie_fields_is_not_used_and_the_health_says_so(tmp_path, monkeypatch):
    st = state_of()
    st["events"]["1056"]["row"]["originWaterbody"] = "Mud Creek"
    st["list"]["checked_at"] = AT
    for e in st["events"].values():
        e["page_read_at"] = e.get("page_read_at") or AT
    (tmp_path / "state.json").write_text(json.dumps(st))
    s = spill(sid="300", county="O'Brien County", day="2024-07-17", water="Mud Creek")
    k, _ = tie_run(tmp_path, monkeypatch, "2026-12-22T00:00:00Z",
                   {"source_id": K.SPILL_SOURCE, "ok": True, "records": [s]})
    assert k["duplicate_of"] == s["event_id"]
    bare = [{"event_id": f"{K.SPILL_SOURCE}:{i}", "source_id": K.SPILL_SOURCE} for i in range(3)]
    for at in ("2026-12-22T01:00:00Z", "2026-12-22T02:00:00Z"):
        k, out = tie_run(tmp_path, monkeypatch, at, {"source_id": K.SPILL_SOURCE, "ok": True, "records": bare})
        assert k["duplicate_of"] == s["event_id"] and out["meta"]["tie"]["from_saved"] is True
        assert out["ok"] is False and "spill file" in out["error"]
    for broken in (dict(s, farm={"record_kind": "agency_record"}), dict(s, raw={"state": "IA"}),
                   dict(s, lat="42.9"), {k2: v for k2, v in s.items() if k2 != "started_at"}):
        assert K.load_spills_checked(_write(tmp_path, [broken]))[0] is None


def _write(tmp_path, records):
    p = tmp_path / "spill-file.json"
    p.write_text(json.dumps({"source_id": K.SPILL_SOURCE, "ok": True, "records": records}))
    return p


def test_a_point_outside_the_globe_or_not_finite_is_no_point():
    k = rec("1077")
    s = spill(sid="209322", county="Franklin County", day="2025-11-23", water=None, fish_kill=True,
              lat=42.58015, lon=-93.379518)
    assert K.tie_for(k, [s])[0]
    assert K.tie_for(k, [dict(s, lat=402.58015)])[0] is None
    assert K.tie_for(k, [dict(s, lon=float("nan"))])[0] is None
    assert K.tie_for(dict(k, lat=402.58113), [s])[0] is None
    st = state_of()
    st["events"]["1077"]["row"]["lat"] = 402.58113
    r = K.make_record("1077", st["events"]["1077"], AT)
    assert r["lat"] is None and r["lon"] is None and r["raw"]["row"]["lat"] == 402.58113
    a = answer()
    for row in a["rows"]:
        if row["id"] == 1077:
            row["lon"] = float("inf")
    assert len(K.check_list(a, None)) == 18                     # kept, with no point
    p = K.parse_page(page("1077").replace("<span>42.58113</span>", "<span>402.58113</span>"))
    assert p["lat"] is None and p["lon"] is None


def test_a_label_missing_from_a_reread_page_keeps_the_saved_record_and_an_empty_one_is_kept_empty():
    st = state_of()
    whole = page("1077")
    cut = re.sub(r'<dt class="col-5 text-right">Kill Length</dt>\s*<dd class="col-7">.*?</dd>', "", whole, flags=re.S)
    assert "Kill Length" not in cut
    with pytest.raises(ValueError, match="lacks a field"):
        K.apply_page(st["events"]["1077"], K.parse_page(cut), AT)
    assert K.make_record("1077", st["events"]["1077"], AT)["raw"]["kill_length"] == "2.00 miles"
    empty = re.sub(r'(<dt class="col-5 text-right">Kill Length</dt>\s*<dd class="col-7">).*?(</dd>)', r"\1\2", whole,
                   flags=re.S)
    K.apply_page(st["events"]["1077"], K.parse_page(empty), AT)
    assert K.make_record("1077", st["events"]["1077"], AT)["raw"]["kill_length"] == ""


def test_the_comments_are_the_whole_block_and_unexpected_markup_fails():
    whole = page("1077")
    old = ("<p>Fishkill was caused by a manure dragline setup failure that killed fish along a two mile stretch of "
           "Drainage Ditch 2.</p>")
    two = whole.replace(old, "<div>First sentence.</div><div>Second sentence.</div>")
    assert K.parse_page(two)["onsite_comments"] == "First sentence.\nSecond sentence."
    table = whole.replace(old, "<p>Kill.</p><table><tbody><tr><td>Species</td><td>Number</td></tr></tbody></table>")
    assert K.parse_page(table)["onsite_comments"] == "Kill.\nSpecies Number"
    with pytest.raises(ValueError, match="comments"):
        K.parse_page(whole.replace(old, "<p>Kill.</p><iframe src='x'></iframe>"))
    with pytest.raises(ValueError, match="comments"):
        K.parse_page(whole.replace(old, "<div>Kill."))             # a block that never closes
    for key in ("1078", "494", "873", "466", "991"):
        assert K.parse_page(page(key))["onsite_comments"]


def test_the_segments_keep_their_ids_and_names():
    whole = page("1078")
    filled = whole.replace('<div id="adbNetSegs" class="list-group"></div>',
                           '<div id="adbNetSegs" class="list-group"><a href="/fishkill/adbnet/segments/123">Mud Creek'
                           '</a></div>')
    p = K.parse_page(filled)
    assert p["impacted_segments"] == [{"id": "123", "name": "Mud Creek"}] and p["segments_listed"] is True
    assert K.parse_page(page("1077"))["impacted_segments"] == []


def test_the_list_allowance_is_exact_and_an_empty_list_fails():
    def rows(n):
        return [dict(answer()["rows"][0], id=i) for i in range(n)]
    with pytest.raises(ValueError, match="short list"):
        K.check_list({"total": 199, "rows": rows(199)}, 210)        # 11 fewer than 210: more than 10.5
    assert len(K.check_list({"total": 200, "rows": rows(200)}, 210)) == 200
    with pytest.raises(ValueError, match="empty"):
        K.check_list({"total": 0, "rows": []}, 10)
    with pytest.raises(ValueError, match="empty"):
        K.check_list({"total": 0, "rows": []}, None)


def test_the_request_budget_counts_the_transports_redirects(tmp_path, monkeypatch):
    import common
    for k in ("WEBSHARE_API", "WEBSHARE_SOCKET"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(K, "http_get", common.http_get)
    sent = []

    def send(self, request, **kw):
        sent.append(request.url)
        r = requests.Response()
        r.request, r.url = request, request.url
        if request.url == K.LIST_URL:
            r.status_code, r._content = 200, (FIX / "list.json").read_bytes()
        elif "moved=1" not in request.url:                   # every page answers first with a redirect
            r.status_code, r.headers["Location"], r._content = 302, request.url + "?moved=1", b""
        else:
            key = request.url.split("?")[0].rsplit("/", 1)[-1]
            r.status_code, r._content = 200, (page(key) if key in PAGES else "<html></html>").encode()
        r.encoding = "utf-8"
        return r
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    K.main(["--at", AT, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json"),
            "--raw-dir", str(tmp_path / "raw"), "--spills", str(tmp_path / "none.json")])
    out = json.loads((tmp_path / "out.json").read_text())
    assert len(sent) == out["meta"]["requests"] <= K.REQUEST_BUDGET
    assert out["meta"]["pages_read"] + out["meta"]["pages_failed"] == 5     # the list, then five pages of two
