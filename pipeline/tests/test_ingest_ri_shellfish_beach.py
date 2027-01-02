"""Rhode Island: DEM's shellfish closure table (ingest/ri_dem_shellfish.py) and RIDOH's beach advisory feed
(ingest/ri_ridoh_beach_feed.py).

Fixtures, all public pages with no person named:
- ri_dem_shellfish_2026-11-16.html: the page the pipeline's runner read on 2026-11-16 (runner probe 43877571236),
  trimmed to the closures card up to its table, the footnote's first sentence and two rows of the growing-area table
  (the contact paragraph is not kept).
- ri_ridoh_beach_feed_2026-11-16.html: the feed page the runner read the same day, its list and 25 items as served.
- ri_ridohgis_beaches_view_2026-11-16.json: RIDOH's beach layer (points and master list, five fields) in the cache
  form ingest.ri_ridoh_beaches keeps; ri_ridoh_beaches_current_2026-11-16.csv: the sheet's current tab of that day.
Variants below are edited copies; invented text is marked so.
"""
import csv
import io
import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from ingest import ri_dem_shellfish as D
from ingest import ri_ridoh_beach_feed as F
from ingest import ri_ridoh_beaches as R

FIX = Path(__file__).parent / "fixtures"
PAGE = (FIX / "ri_dem_shellfish_2026-11-16.html").read_text()
FEED = (FIX / "ri_ridoh_beach_feed_2026-11-16.html").read_text()
T1, T2, T3 = "2026-11-16T14:00:00Z", "2026-11-16T15:00:00Z", "2026-11-17T15:00:00Z"
ROOT = Path(__file__).resolve().parents[2]


def by_codes(recs):
    return {tuple(r["raw"]["area_codes"]): r for r in recs}


def drop_row(page, text):
    m = re.search(r"<tr>\s*<td>(?:(?!</tr>).)*?" + re.escape(text) + r".*?</tr>", page, re.S)
    assert m, text
    return page[:m.start()] + page[m.end():]


# ================================================================ DEM shellfish closures

def test_every_row_of_the_runners_page_is_a_closure_record():
    recs, meta = D.build(PAGE, T1, [])
    got = sorted((r["waterbody_text"], tuple(r["raw"]["area_codes"]), r["water_slugs"][0], r["lat"], r["lon"],
                  r["raw"]["scheduled_reopen"]["text"]) for r in recs)
    assert got == sorted([
        ("Upper Bay Conditional Area (Area 1A)", ("1A",), "narragansett-bay-ri", 41.7, -71.329, "Noon 11/14"),
        ("Lower Providence River Conditional Area (Area 16E)", ("16E",), "providence-river-ri", 41.731, -71.365,
         "Noon 11/14"),
        ("Greenwich Bay Area (Areas 8A, 8C)", ("8A", "8C"), "narragansett-bay-ri", 41.676, -71.418, "Noon 11/14"),
        ("Mount Hope Bay (Area 17)", ("17",), "mount-hope-bay-ri", 41.678, -71.231, "Noon 11/14"),
        ("Kickemuit River (Area 5)", ("5",), "mount-hope-bay-ri", 41.708, -71.247, "Noon 11/14"),
        ("Pt Judith Pond Conditional Areas (Areas 10PJ-N, 10PJ-E)", ("10PJ-N", "10PJ-E"), "point-judith-pond-ri",
         41.412, -71.504, "Noon 11/14")])
    assert meta["closed"] == 6 and meta["open"] == 0 and meta["unread"] == [] and meta["table_updated"] == "2026-11-07"
    assert meta["rain_totals_text"] == 'Closure rain totals: TF Green Airport = 2.73", Taunton = 3.12", Westerly = 2.58"'
    for r in recs:
        assert r["event_type"] == "shellfish_closure" and r["status"] == "advisory_active" and r["ended_at"] is None
        # no start is invented: the first read, at poll precision; DEM's Updated date is the publication only
        assert r["started_at"] == T1 and r["time_precision"] == "poll" and r["raw"]["start_basis"] == D.START_BASIS
        assert r["published_at"] == "2026-11-07" and r["source_updated_at"] == "2026-11-07" and r["fetched_at"] == T1
        assert r["raw"]["status_text"] == "CLOSED" and r["raw"]["reason"] is None
        assert r["raw"]["_point_extent_only"] is True and r["raw"]["_poll_confirmed"] is True
        assert r["raw"]["scheduled_reopen"]["at"] == "2026-11-14T12:00:00-05:00"
        assert r["raw"]["scheduled_reopen_passed"] is True and "not a confirmed reopening" in r["advice_text"]
        assert "safe" not in json.dumps(r).lower()
    assert by_codes(recs)[("16E",)]["raw"]["footnote_mark"] is True
    assert by_codes(recs)[("1A",)]["raw"]["footnote_mark"] is False


def test_a_scheduled_reopening_is_never_an_end():
    first, _ = D.build(PAGE, "2026-11-12T14:00:00Z", [])
    a = by_codes(first)[("1A",)]
    assert a["raw"]["scheduled_reopen_passed"] is False and "scheduled_reopen_note" not in a["raw"]
    later, _ = D.build(PAGE, "2026-11-20T14:00:00Z", first)       # still listed CLOSED after noon 11/14
    b = by_codes(later)[("1A",)]
    assert b["event_id"] == a["event_id"] and b["status"] == "advisory_active" and b["ended_at"] is None
    assert b["started_at"] == "2026-11-12T14:00:00Z" and b["raw"]["scheduled_reopen_passed"] is True
    assert "still lists the area CLOSED" in b["raw"]["scheduled_reopen_note"]
    assert D.scheduled("Sunrise 11/14", date(2026, 11, 7)) == {"text": "Sunrise 11/14", "basis": D.REOPEN_BASIS}
    assert D.scheduled("1/3", date(2026, 11, 7))["at"] == "2027-01-03"
    assert D.scheduled("", date(2026, 11, 7))["text"] is None


def test_a_closure_that_leaves_a_complete_read_ends_there_and_a_return_is_a_new_record():
    prev, _ = D.build(PAGE, T1, [])
    gone = edit(drop_row(PAGE, "Mount Hope Bay (Area 17)"), "Updated 11/7/2026", "Updated 11/16/2026")
    opened = gone.replace('<h5 class="text-align-center">CLOSED</h5>\n</td>\n<td>\n<h5 class="text-align-center">Noon 11/14</h5>',
                          '<h5 class="text-align-center">OPEN</h5>\n</td>\n<td>\n<h5 class="text-align-center"></h5>', 1)
    recs, meta = D.build(opened, T2, prev)
    mh, ub = by_codes(recs)[("17",)], by_codes(recs)[("1A",)]
    assert mh["status"] == "advisory_lifted" and mh["ended_at"] == T2 and mh["raw"]["ended_at_precision"] == "poll"
    assert mh["raw"]["end_basis"] == D.END_BASIS and mh["raw"]["end_seen_as"] == "no longer listed"
    assert ub["status"] == "advisory_lifted" and ub["raw"]["end_seen_as"] == "listed OPEN"
    assert meta["open"] == 1 and meta["lifted_this_read"] == 2
    back, _ = D.build(PAGE, T3, recs)
    mhs = [r for r in back if r["raw"]["area_codes"] == ["17"]]
    assert len(mhs) == 2 and len({r["event_id"] for r in mhs}) == 2
    new = next(r for r in mhs if r["status"] == "advisory_active")
    assert new["started_at"] == T3 and next(r for r in mhs if r["status"] == "advisory_lifted")["ended_at"] == T2


@pytest.mark.parametrize("bad", [
    PAGE.replace("</html>", ""),                                                           # truncated
    PAGE.replace("Pollution-Related Conditional Area", "Pollution Closures"),                # heading renamed
    PAGE.replace("Updated 11/7/2026", "Revised 11/7/2026"),                                 # no Updated line
    PAGE.replace("Updated 11/7/2026", "Updated 11/30/2026"),                                # after the read
    PAGE.replace("Scheduled to Reopen</h3>", "Reopening</h3>"),                             # headings changed
    PAGE.replace("Status</h3>", "Condition</h3>"),
    PAGE.replace("</tbody>\n</table>\n<p>*Please", "</tbody>\n<p>*Please", 1).replace("</table>", "", 1),  # table cut
    PAGE.replace("<td>\n<h5 class=\"text-align-center\">Noon 11/14</h5>\n</td>", "", 1),    # a row of two cells
    re.sub(r"<tbody>.*?</tbody>", "<tbody></tbody>", PAGE, count=1, flags=re.S),           # no row
    "<html><body>Just a moment...</body></html>",                                          # a challenge page
    "",
])
def test_a_page_not_read_whole_raises(bad):
    with pytest.raises(ValueError):
        D.parse(bad, T1)


def test_negation_and_unknown_status_words_are_not_closures():
    page = edit(PAGE, '<h5 class="text-align-center">CLOSED</h5>', '<h5 class="text-align-center">NOT CLOSED</h5>')
    recs, meta = D.build(page, T1, [])
    assert [u["reason"] for u in meta["unread"]] == ["a status the reader does not take (not CLOSED or OPEN)"]
    assert ("1A",) not in by_codes(recs) and len(recs) == 5
    page = edit(PAGE, '<h5 class="text-align-center">CLOSED</h5>',
                        '<h5 class="text-align-center">CLOSED - emergency</h5>')                # invented wording
    assert by_codes(D.build(page, T1, [])[0])[("1A",)]["raw"]["status_text"] == "CLOSED - emergency"


def test_an_area_with_no_outline_is_listed_and_placed_on_no_water():
    page = edit(PAGE, "Kickemuit River</strong></a> (Area 5)",
                        "Bristol Harbor emergency closure</strong></a> (Area 3X)")                 # invented row
    r = by_codes(D.build(page, T1, [])[0])[("3X",)]
    assert r["raw"]["_placement"] == "listed_only" and r["water_slugs"] == [] and r["lat"] is None
    page = edit(PAGE, "Kickemuit River</strong></a> (Area 5)", "Kickemuit River</strong></a>")    # no code at all
    r = next(x for x in D.build(page, T1, [])[0] if x["waterbody_text"] == "Kickemuit River")
    assert r["raw"]["_placement"] == "listed_only" and r["raw"]["area_codes"] == []
    assert r["raw"]["area_key"] == "kickemuit-river"


def test_ids_do_not_depend_on_row_order():
    a, _ = D.build(PAGE, T1, [])
    rows = re.search(r"<tbody>(.*?)</tbody>", PAGE, re.S).group(1)
    trs = re.findall(r"<tr>.*?</tr>", rows, re.S)
    swapped = PAGE.replace(rows, "\n" + "\n".join(reversed(trs)) + "\n", 1)
    b, _ = D.build(swapped, T1, [])
    assert {r["event_id"] for r in a} == {r["event_id"] for r in b}


class _Resp:
    def __init__(self, text):
        self.text, self.headers, self.status_code = text, {}, 200

    def raise_for_status(self):
        return None


@pytest.fixture
def run_dem(tmp_path, monkeypatch):
    import common
    monkeypatch.setattr(D, "EVENTS_DIR", tmp_path)
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path)
    saved = []
    monkeypatch.setattr(D, "save_raw", lambda src, body, ext: saved.append((ext, body)) or tmp_path / "raw")

    def go(page, stamp):
        monkeypatch.setattr(D, "now_iso", lambda: stamp)
        monkeypatch.setattr(D.requests, "get", lambda *a, **k: _Resp(page))
        code = D.main([])
        return code, json.loads((tmp_path / f"{D.SOURCE_ID}.json").read_text())
    go.saved = saved
    return go


def test_a_failed_read_keeps_every_closure_and_fails_health(run_dem):
    code, doc = run_dem(PAGE, T1)
    assert code == 0 and doc["ok"] and len(doc["records"]) == 6
    code, doc = run_dem(PAGE.replace("Location</h3>", "Place</h3>"), T2)
    assert code == 1 and doc["ok"] is False and doc["last_ok_at"] is not None
    assert len(doc["records"]) == 6 and all(r["status"] == "advisory_active" for r in doc["records"])


def test_one_unreadable_row_holds_every_earlier_closure(run_dem):
    run_dem(PAGE, T1)
    page = drop_row(PAGE, "Mount Hope Bay (Area 17)").replace(
        '<h5 class="text-align-center">CLOSED</h5>', '<h5 class="text-align-center">PENDING</h5>', 1)   # invented
    code, doc = run_dem(page, T2)
    assert code == 1 and doc["ok"] is False and [u["reason"] for u in doc["meta"]["unread"]] == [
        "a status the reader does not take (not CLOSED or OPEN)",
        "a closed area is missing from a table with the same Updated date"]
    by = by_codes(doc["records"])
    assert by[("17",)]["status"] == "advisory_active" and by[("17",)]["raw"]["_held_unread"]       # absent, held
    assert by[("1A",)]["status"] == "advisory_active" and by[("1A",)]["raw"]["_held_unread"]       # unread, held
    assert by[("5",)]["raw"]["_last_seen_in_source"] == T2                                       # readable, updated


PRIVATE = ("Pat Example", "401-555-0100", "pat@example.org", "1234-A Example St")


def test_nothing_personal_reaches_any_save(run_dem):
    page = edit(PAGE, "Kickemuit River</strong></a> (Area 5)",
                        "Kickemuit River near the home of Pat Example, 1234-A Example St</strong></a> (Area 5)")
    page = edit(page, "Westerly = 2.58\"", "Westerly = 2.58\" Call Pat Example at 401-555-0100 or pat@example.org.")
    code, doc = run_dem(page, T1)
    assert code == 0
    blob = json.dumps(doc) + json.dumps(run_dem.saved)
    for p in PRIVATE:
        assert p in blob, p
    assert len(run_dem.saved) == 1 and run_dem.saved[0][0] == "json" and "<" not in run_dem.saved[0][1]
    # the refused read's path cleans carried records again
    bad = dict(doc)
    bad["records"] = [dict(r, advice_text=r["advice_text"] + " Call Pat Example at 401-555-0100.") for r in doc["records"]]
    Path(D.EVENTS_DIR / f"{D.SOURCE_ID}.json").write_text(json.dumps(bad))
    code, doc = run_dem("", T2)
    assert code == 1 and "Pat Example" in json.dumps(doc) and "401-555-0100" in json.dumps(doc)


# ---- the status build: one marker in the area, the water never coloured whole ----------------------------------

@pytest.fixture(scope="module")
def ri_waters_real():
    from build import status as S
    allw = S.load_waters()
    return S, {k: allw[k] for k in ("narragansett-bay-ri", "mount-hope-bay-ri", "point-judith-pond-ri",
                                     "providence-river-ri")}


def _status(S, tmp_path, files, waters, now=datetime(2026, 11, 16, 15, 0, tzinfo=UTC), name="b"):
    d = tmp_path / name
    d.mkdir()
    for sid, recs in files.items():
        (d / f"{sid}.json").write_text(json.dumps({"source_id": sid, "ok": True, "records": recs,
                                                   "fetched_at": iso(now), "last_ok_at": iso(now)}))
    st, _ = S.build(now=now, events_dir=d, write=False, waters=waters, outfalls=[], placement_cache=False, reaches={},
                    flows=({}, {}), discharger_towns={}, discharger_waters={})
    return st


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_each_closure_is_one_red_marker_and_no_water_is_coloured_whole(ri_waters_real, tmp_path):
    S, waters = ri_waters_real
    assert waters["point-judith-pond-ri"]["kind"] == "lake" and waters["point-judith-pond-ri"]["area_km2"] < 50
    recs, _ = D.build(PAGE, T1, [])
    st = _status(S, tmp_path, {D.SOURCE_ID: recs}, waters)
    for slug in waters:
        assert st["waters"][slug]["status"] != "red", slug          # a part of the water never colours it whole
    pts = {p["event_id"]: p for p in st["advisory_points"]}
    assert set(pts) == {r["event_id"] for r in recs}                   # one marker per closure
    for r in recs:
        assert pts[r["event_id"]]["status"] == "red" and pts[r["event_id"]]["water_slugs"] == r["water_slugs"]
        assert st["placements"][r["event_id"]]["water_slugs"] == r["water_slugs"]
    assert {e for e in st["waters"]["point-judith-pond-ri"]["events"]} == {by_codes(recs)[("10PJ-N", "10PJ-E")]["event_id"]}


def test_listed_only_closures_are_not_placed_by_name_or_point(ri_waters_real):
    S, waters = ri_waters_real
    page = edit(PAGE, "Kickemuit River</strong></a> (Area 5)", "Mount Hope Bay emergency</strong></a> (Area 3X)")
    r = by_codes(D.build(page, T1, [])[0])[("3X",)]
    pl = S.Resolver(waters, [], placement_rules={}).resolve(r)
    assert pl["water_slugs"] == [] and pl["unplaced_reason"] == S.LISTED_ONLY_WHY      # never on Mount Hope Bay by name


def test_an_end_seen_late_never_colours_the_unread_time(ri_waters_real):
    S, _ = ri_waters_real
    recs, _ = D.build(PAGE, T1, [])
    r = by_codes(recs)[("17",)]
    late = "2027-01-05T15:00:00Z"                                    # unread for weeks, then no longer listed
    lifted, _ = D.build(edit(drop_row(PAGE, "Mount Hope Bay (Area 17)"), "Updated 11/7/2026", "Updated 1/5/2027"),
                        late, recs)
    r = by_codes(lifted)[("17",)]
    assert r["ended_at"] == late and r["raw"]["_last_seen_in_source"] == T1
    now = S.parse_time(late) + timedelta(days=1)
    ivs = S.event_intervals(r, "RI", now, None, S.load_rules())
    red = [iv for iv in ivs if iv.get("rule") == "advisory_active"]
    assert red and max(S.parse_time(iv["end"]) if isinstance(iv["end"], str) else iv["end"] for iv in red) \
        <= S.parse_time(T1) + timedelta(days=S.CONFIRM_DAYS)


# ================================================================ RIDOH beach feed

def _beaches(tmp_path, monkeypatch):
    cache = json.loads((FIX / "ri_ridohgis_beaches_view_2026-11-16.json").read_text())
    cache["fetched_at"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    p = tmp_path / "bv.json"
    p.write_text(json.dumps(cache))
    monkeypatch.setattr(R, "BV_CACHE", p)
    return R.load_beaches(None)


@pytest.fixture
def beaches(tmp_path, monkeypatch):
    return _beaches(tmp_path, monkeypatch)


def _sheet(beaches):
    rows = list(csv.reader(io.StringIO((FIX / "ri_ridoh_beaches_current_2026-11-16.csv").read_text())))
    head = [h.strip() for h in rows[0]]
    items = [{"sheet": "current", "row": n, "cells": dict(zip(head, r))} for n, r in enumerate(rows[1:], start=2)]
    return [R.row_to_record(it, "u", beaches, date(2026, 11, 16), T1) for it in items]


def edit(page, old, new):
    """page with old replaced once; old must be there, so no variant is the unchanged page."""
    assert old in page, old
    return page.replace(old, new, 1)


def feed_key(r):
    return (r["raw"]["beach"], r["raw"]["town"], r["started_at"])


def test_every_item_on_the_runners_feed_page(beaches):
    sheet = _sheet(beaches)
    recs, meta = F.build(FEED, T1, [], sheet, beaches)
    assert meta["on_page"] == 25 and meta["items_read"] == 22 and meta["notices"] == 3 and meta["unread"] == []
    assert meta["closing_items"] == 9 and meta["reopening_items"] == 13 and meta["unmatched_reopenings"] == []
    got = sorted((r["raw"]["beach"], r["raw"]["town"], r["started_at"], r["ended_at"]) for r in recs)
    assert got == sorted([
        ("Easton’s Beach", "Newport", "2026-05-29T19:11:34Z", "2026-06-01T16:02:24Z"),
        ("Easton’s Beach", "Newport", "2026-06-16T19:53:23Z", "2026-06-18T19:34:39Z"),
        ("Oakland Beach", "Warwick", "2026-06-16T19:53:23Z", "2026-06-25T19:52:23Z"),
        ("Briar Point Beach", "Coventry", "2026-06-16T19:53:23Z", "2026-06-18T19:34:39Z"),
        ("Mackerel Cove Beach", "Jamestown", "2026-06-24T19:52:24Z", "2026-06-26T13:34:10Z"),
        ("Hazards Beach", "Newport", "2026-06-24T19:52:24Z", "2026-06-27T12:33:37Z"),
        ("Gooseberry Beach", "Newport", "2026-06-24T19:52:24Z", "2026-06-27T12:33:37Z"),
        ("Fogland Beach", "Tiverton", "2026-06-24T19:52:24Z", "2026-06-26T20:27:43Z"),
        ("Grinnell's Beach", "Tiverton", "2026-06-24T19:52:24Z", "2026-06-26T20:27:43Z"),
        ("City Park Beach", "Warwick", "2026-07-08T20:14:47Z", "2026-07-10T20:48:05Z"),
        ("Third Beach", "Middletown", "2026-07-08T20:14:47Z", "2026-07-10T20:48:05Z"),
        ("Sandy Point Beach", "Portsmouth", "2026-07-08T20:14:47Z", "2026-07-09T20:16:59Z"),
        ("Georgiaville Pond Beach", "Smithfield", "2026-07-21T19:03:07Z", "2026-07-24T19:02:43Z"),
        ("Sandy Point Beach", "Portsmouth", "2026-07-23T18:49:26Z", "2026-07-24T19:02:43Z"),
        ("Bristol Town Beach", "Bristol", "2026-07-23T18:49:26Z", "2026-07-24T19:02:43Z"),
        ("Warren Town Beach", "Warren", "2026-07-23T18:49:26Z", "2026-07-27T14:31:07Z"),
        ("City Park Beach", "Warwick", "2026-07-23T18:49:26Z", "2026-07-28T19:02:55Z"),
        ("Oakland Beach", "Warwick", "2026-08-04T19:06:25Z", "2026-08-07T14:06:22Z"),
        ("Conimicut Beach", "Warwick", "2026-08-04T19:06:25Z", "2026-08-07T14:06:22Z"),
        ("Bristol Town Beach", "Bristol", "2026-08-12T18:49:22Z", "2026-08-14T16:33:44Z"),
        ("King Park Beach", "Newport", "2026-08-13T19:16:04Z", None)])
    for r in recs:
        assert r["event_type"] == "beach_closure" and r["raw"]["reason"] == "high bacteria counts"
        assert r["time_precision"] == "minute" and r["published_at"] == r["started_at"]
        assert r["status"] == ("advisory_lifted" if r["ended_at"] else "advisory_active")
        if r["ended_at"]:
            assert r["raw"]["ended_at_precision"] == "minute" and r["raw"]["end_basis"] == F.END_BASIS
        assert r["lat"] is not None               # the beach's point, 0.001 degree
        assert "safe" not in json.dumps(r).lower() and "222-2751" not in json.dumps(r)
        assert r["advice_text"].startswith("RIDOH recommends closing the swimming area at ")
    # one advisory, one listing: every 2026 closure is the sheet's record of the same beach and day
    assert meta["same_as_sheet"] == 21 and meta["shown_on_their_own"] == 0
    hz = next(r for r in recs if r["raw"]["beach"] == "Hazards Beach")
    assert hz["duplicate_of"] == "ri-ridoh-beaches:hazards-beach:newport:2026-06-24"
    assert hz["raw"]["same_as_sheet"]["basis"] == F.SAME_AS_SHEET and "name_basis" not in hz["raw"]
    gr = next(r for r in recs if r["raw"]["beach"] == "Grinnell's Beach")
    assert gr["duplicate_of"] == "ri-ridoh-beaches:grinelles-beach:tiverton:2026-06-24"      # the sheet's typo


def test_the_feed_shows_once_beside_the_sheet(beaches, ri_waters_real, tmp_path):
    S, _ = ri_waters_real
    sheet = _sheet(beaches)
    recs, _ = F.build(FEED, T1, [], sheet, beaches)
    st = _status(S, tmp_path, {F.SOURCE_ID: recs, R.SOURCE_ID: sheet}, {}, now=datetime(2026, 8, 13, 22, tzinfo=UTC))
    for r in recs:
        assert st["duplicates"].get(r["event_id"]) == r["duplicate_of"]
        assert r["duplicate_of"] not in st["duplicates"]


def test_without_the_sheets_record_a_closure_shows_on_its_own(beaches):
    recs, meta = F.build(FEED, T1, [], [], beaches)
    assert meta["same_as_sheet"] == 0 and all(r["duplicate_of"] is None for r in recs)
    sheet = [dict(s, started_at=s["started_at"].replace("2026-08-13", "2026-08-12")) for s in _sheet(beaches)]
    kp = next(r for r in F.build(FEED, T1, [], sheet, beaches)[0] if r["raw"]["beach"] == "King Park Beach")
    assert kp["duplicate_of"] is None                                 # another day is not evidence of the same closure


def test_negation_and_conditions_are_not_a_reopening(beaches):
    for text in ("The Rhode Island Department of Health (RIDOH) does not recommend re-opening the swimming area at "
                 "Bristol Town Beach",
                 "The Rhode Island Department of Health (RIDOH) will recommend re-opening the swimming area at Bristol "
                 "Town Beach when bacteria counts allow"):                                       # invented
        page = edit(FEED, "The Rhode Island Department of Health (RIDOH) recommends re-opening the swimming area at "
                    "Bristol Town Beach because bacteria counts have returned to safe levels.", text + ".")
        recs, meta = F.build(page, T1, [], [], beaches)
        b = [r for r in recs if r["raw"]["beach"] == "Bristol Town Beach" and r["started_at"] == "2026-08-12T18:49:22Z"]
        assert b[0]["status"] == "advisory_active" and b[0]["ended_at"] is None
        assert [u["reason"] for u in meta["unread"]] == ["an item about an advisory in a form the reader does not take"]


def test_a_season_notice_ends_nothing_and_a_reissue_is_a_new_record(beaches):
    recs, _ = F.build(FEED, T1, [], [], beaches)
    kp = [r for r in recs if r["raw"]["beach"] == "King Park Beach"]
    assert len(kp) == 1 and kp[0]["status"] == "advisory_active"         # "Beach Monitoring ... Has Ended" ends nothing
    sp = [r for r in recs if r["raw"]["beach"] == "Sandy Point Beach"]
    assert len(sp) == 2 and len({r["event_id"] for r in sp}) == 2


def test_a_rerun_and_an_item_scrolled_off_keep_ids_and_ends(beaches):
    first, _ = F.build(FEED, T1, [], [], beaches)
    again, meta = F.build(FEED, T2, first, [], beaches)
    assert {r["event_id"]: (r["status"], r["ended_at"]) for r in first} == \
        {r["event_id"]: (r["status"], r["ended_at"]) for r in again}
    assert meta["opened"] == 0
    # the closing item of Easton's 5/29 scrolls off the page: its record is kept with its end
    m = re.search(r'<article\b(?:(?!</article>).)*?/node/48701".*?</article>', FEED, re.S)
    later, _ = F.build(FEED.replace(m.group(0), ""), T3, again, [], beaches)
    e = next(r for r in later if r["raw"]["node"] == "48701")
    assert e["status"] == "advisory_lifted" and e["ended_at"] == "2026-06-01T16:02:24Z"
    assert e["raw"]["_last_seen_in_source"] == T2
    # a reopening read before its closing was ever seen ends nothing and invents no record
    m2 = re.search(r'<article\b(?:(?!</article>).)*?/node/49446".*?</article>', FEED, re.S)
    recs, meta = F.build(FEED.replace(m2.group(0), ""), T1, [], [], beaches)
    assert not any(r["raw"]["beach"] == "King Park Beach" for r in recs)


def test_a_reason_naming_cyanobacteria_is_a_bloom_advisory(beaches):
    page = edit(FEED, "King Park Beach in Newport due to high bacteria counts",
                "King Park Beach in Newport due to a cyanobacteria bloom")                     # invented
    kp = next(r for r in F.build(page, T1, [], [], beaches)[0] if r["raw"]["beach"] == "King Park Beach")
    assert kp["event_type"] == "hab_advisory" and kp["raw"]["reason"] == "a cyanobacteria bloom"


def test_a_beach_the_layer_does_not_hold_is_listed_only(beaches):
    page = edit(FEED, "King Park Beach in Newport due to", "Example Cove Beach in Newport due to")    # invented
    r = next(r for r in F.build(page, T1, [], [], beaches)[0] if r["raw"]["beach"] == "Example Cove Beach")
    assert r["raw"]["_placement"] == "listed_only" and r["lat"] is None and r["water_slugs"] == []


@pytest.mark.parametrize("bad", [
    FEED.replace("</html>", ""),                                                     # truncated
    FEED.replace("view-ridoh-feed-beaches", "view-ridoh-feed-news"),                 # another list
    FEED.replace("<h1>Beach Advisories</h1>", "<h1>News</h1>"),
    FEED.replace("</article>", "", 1),                                               # an item cut open
    re.sub(r"<article\b.*</article>", "", FEED, flags=re.S),                          # no item
    "<html><body>Just a moment...</body></html>",
    "",
])
def test_a_feed_page_not_read_whole_raises(bad):
    with pytest.raises(ValueError):
        F.parse(bad)


def test_split_beaches_forms():
    assert F.split_beaches("Oakland and Conimicut beach in Warwick") == [
        {"name": "Oakland Beach", "town": "Warwick", "name_basis": "RIDOH's shared word 'beach' completed for this name"},
        {"name": "Conimicut Beach", "town": "Warwick"}]
    assert F.split_beaches("Easton’s Beach in Newport, Oakland Beach in Warwick, and Briar Point Beach in Coventry") \
        == [{"name": "Easton’s Beach", "town": "Newport"}, {"name": "Oakland Beach", "town": "Warwick"},
            {"name": "Briar Point Beach", "town": "Coventry"}]
    # a comma never carries a town over
    assert F.split_beaches("Oakland Beach, Third Beach in Middletown") == [
        {"name": "Oakland Beach", "town": None}, {"name": "Third Beach", "town": "Middletown"}]
    assert F.split_beaches("Sandy Point Beach in Portsmouth, ") is None                  # an empty part


@pytest.fixture
def run_feed(tmp_path, monkeypatch):
    import common
    _beaches(tmp_path, monkeypatch)
    monkeypatch.setattr(F, "EVENTS_DIR", tmp_path)
    monkeypatch.setattr(common, "EVENTS_DIR", tmp_path)
    saved = []
    monkeypatch.setattr(F, "save_raw", lambda src, body, ext: saved.append((ext, body)) or tmp_path / "raw")

    def go(page, stamp):
        monkeypatch.setattr(F, "now_iso", lambda: stamp)
        monkeypatch.setattr(F.requests, "get", lambda *a, **k: _Resp(page))
        code = F.main([])
        return code, json.loads((tmp_path / f"{F.SOURCE_ID}.json").read_text())
    go.saved = saved
    return go


def test_feed_failed_and_partial_reads(run_feed):
    code, doc = run_feed(FEED, T1)
    assert code == 0 and doc["ok"] and len(doc["records"]) == 21
    code, doc = run_feed(FEED.replace("</html>", ""), T2)
    assert code == 1 and doc["ok"] is False and len(doc["records"]) == 21
    page = edit(FEED, "King Park Beach in Newport due to high bacteria counts", "King Park Beach in Newport")  # invented
    code, doc = run_feed(page, T3)
    assert code == 1 and doc["ok"] is False and doc["meta"]["unread"][0]["node"] == "49446"
    assert len(doc["records"]) == 21


def test_feed_nothing_personal_reaches_any_save(run_feed):
    page = edit(FEED, '<a href="/node/49446" rel="bookmark"> RIDOH Recommends',
                '<a href="/node/49446" rel="bookmark"> Call Pat Example 401-555-0100 or pat@example.org: RIDOH Recommends')
    page = edit(page, "high bacteria counts.\u202f</span><span>&nbsp;</span></p>",
                "high bacteria counts.</span></p><p>Contact Pat Example at 401-555-0100, 1234-A Example St.</p>")  # invented
    code, doc = run_feed(page, T1)
    assert code == 0
    blob = json.dumps(doc) + json.dumps(run_feed.saved)
    for p in ['401-555-0100', 'Pat Example', 'pat@example.org']:
        assert p in blob
    assert "222-2751" not in blob                         # RIDOH's closing paragraph is never read
    assert len(run_feed.saved) == 1 and run_feed.saved[0][0] == "json" and "<" not in run_feed.saved[0][1]


# ================================================================ register, sources and texts

def test_the_register_rows_and_sources_say_what_is_collected():
    import yaml
    doc = json.loads((ROOT / "data" / "notice-channels" / "ri.json").read_text())
    rows = {r["id"]: r for r in doc["channels"]}
    assert rows["ri-ridem-shellfish-closures"]["feed_source_id"] == D.SOURCE_ID
    assert rows["ri-ridem-shellfish-closures"]["unmonitored_reason"] == "feed_ingested"
    assert rows["ri-ridoh-beach-feed"]["feed_source_id"] == F.SOURCE_ID
    for rid in ("ri-ridem-press-releases", "ri-ridoh-press-releases"):
        assert rows[rid]["monitored"] is True and rows[rid].get("records") is False and not rows[rid].get("barrier")
    for sid, et in ((D.SOURCE_ID, ["shellfish_closure"]), (F.SOURCE_ID, ["beach_closure", "hab_advisory"])):
        src = yaml.safe_load((ROOT / "data" / "sources" / f"{sid}.yaml").read_text())
        assert src["id"] == sid and src["event_types"] == et
    research = {r["id"]: r for r in json.loads((ROOT / "research" / "ri" / "sources.json").read_text())}
    assert research[D.SOURCE_ID]["status"] == "used" and research[F.SOURCE_ID]["status"] == "used"
    assert "not collected yet" not in research[D.SOURCE_ID]["status_reason"]


# ================================================================ Astra review 2026-11-16 (reviews/astra-ri-feeds-review.md)

def test_review_p1_1_a_row_missing_from_an_unchanged_table_ends_nothing():
    prev, _ = D.build(PAGE, T1, [])
    recs, meta = D.build(drop_row(PAGE, "Mount Hope Bay (Area 17)"), T2, prev)        # same Updated date
    assert meta["lifted_this_read"] == 0 and meta["unread"]
    assert meta["unread"][0]["reason"] == "a closed area is missing from a table with the same Updated date"
    assert all(r["status"] == "advisory_active" for r in recs) and len(recs) == 6
    # DEM republished the table (a new Updated date) without the area: that read ends it
    moved = edit(drop_row(PAGE, "Mount Hope Bay (Area 17)"), "Updated 11/7/2026", "Updated 11/16/2026")
    recs, meta = D.build(moved, T2, prev)
    assert meta["unread"] == [] and by_codes(recs)[("17",)]["status"] == "advisory_lifted"


def test_review_p1_3_area_codes_take_a_strict_form_and_nothing_personal_is_saved():
    page = edit(PAGE, "(Area 5)", "(Area 5; contact Pat Example at 401-555-0100 or pat@example.org)")   # invented
    parsed = D.parse(page, T1)
    blob = D.saved_form(parsed)
    for p in ("Pat Example", "401-555-0100", "pat@example.org"):
        assert p in blob, p
    assert [u["reason"] for u in parsed["unread"]] == ["area codes the reader cannot take"]


def test_review_p1_2_a_partial_feed_read_ends_nothing(beaches):
    neg = FEED.replace("recommends re-opening", "does not recommend re-opening")       # invented: no reopenings
    prev, _ = F.build(neg, T1, [], [], beaches)
    assert all(r["status"] == "advisory_active" for r in prev)
    page = edit(FEED, "King Park Beach in Newport due to high bacteria counts", "King Park Beach in Newport")
    recs, meta = F.build(page, T2, prev, [], beaches)
    assert meta["unread"] and meta["ended_this_read"] == 0
    assert all(r["status"] == "advisory_active" and r["ended_at"] is None for r in recs)


def test_review_p2_4_a_bacteria_reopening_does_not_lift_a_bloom_advisory(beaches):
    page = FEED.replace("due to high bacteria counts", "due to a cyanobacteria bloom")                 # invented
    assert page != FEED
    bt = next(r for r in F.build(page, T1, [], [], beaches)[0] if r["raw"]["node"] == "49426")
    assert bt["event_type"] == "hab_advisory" and bt["status"] == "advisory_active" and bt["ended_at"] is None


def test_review_p2_5_a_carried_record_gains_its_sheet_link(beaches):
    first, _ = F.build(FEED, T1, [], [], beaches)
    m = re.search(r'<article\b(?:(?!</article>).)*?/node/49446".*?</article>', FEED, re.S)
    recs, _ = F.build(FEED.replace(m.group(0), ""), T2, first, _sheet(beaches), beaches)
    kp = next(r for r in recs if r["raw"]["beach"] == "King Park Beach")
    assert kp["duplicate_of"] == "ri-ridoh-beaches:king-park-beach:newport:2026-08-13"


# ---- 2026-11-29: DEM wrote "CLOSED Noon 11/27" in Point Judith Pond's status cell (refresh 46313967645: "PARTIAL 1
# row(s) unread"; the page as read on 2026-11-29 has the same table form with Updated 11/27/2026)

PJ_CLOSED = '<h5 class="text-align-center">CLOSED&nbsp;</h5>'
PAGE_1129 = edit(edit(PAGE, PJ_CLOSED, '<h5 class="text-align-center">CLOSED Noon 11/27</h5>'),
                 "Updated 11/7/2026", "Updated 11/27/2026")
T29 = "2026-11-29T23:45:00Z"


def test_closed_with_the_time_dem_closed_it_is_a_closure_and_keeps_that_time_as_dems():
    recs, meta = D.build(PAGE_1129, T29, [])
    assert meta["unread"] == []
    pj = by_codes(recs)[("10PJ-N", "10PJ-E")]
    assert pj["status"] == "advisory_active" and pj["raw"]["status_text"] == "CLOSED Noon 11/27"
    assert pj["raw"]["closed_time"] == {"text": "Noon 11/27", "at": "2026-11-27T12:00:00-05:00", "precision": "hour",
                                        "basis": D.CLOSED_TIME_BASIS}
    assert pj["started_at"] == T29 and pj["time_precision"] == "poll"       # the start rule is unchanged
    # words after CLOSED that are not a time stay unread
    for words in ("CLOSED pending results", "CLOSED Noon 11/27 unless rain", "CLOSED 11/27 or later"):  # invented
        recs, meta = D.build(edit(PAGE, PJ_CLOSED, f'<h5 class="text-align-center">{words}</h5>'), T1, [])
        assert [u["reason"] for u in meta["unread"]] == ["a status the reader does not take (not CLOSED or OPEN)"], words


def test_an_unread_row_fails_three_runs_then_stands_and_health_stays_false(run_dem):
    page = edit(PAGE, PJ_CLOSED, '<h5 class="text-align-center">PENDING</h5>')                    # invented
    stamps = ["2026-11-16T14:00:00Z", "2026-11-16T15:00:00Z", "2026-11-16T16:00:00Z", "2026-11-16T17:00:00Z"]
    codes = [run_dem(page, s) for s in stamps]
    assert [c for c, _ in codes] == [1, 1, 0, 0]
    doc = codes[-1][1]
    assert doc["ok"] is False and doc["meta"]["gap_ledger"]["areas-10pj-e-10pj-n"]["runs"] == 4
    (b,) = doc["meta"]["barriers"]
    assert b["barrier"] == "status in a wording we do not read yet" and b["items"][0]["first_seen"] == stamps[0]
    # read again: the gap leaves the ledger and the run is healthy
    code, doc = run_dem(PAGE, "2026-11-16T18:00:00Z")
    assert code == 0 and doc["ok"] and doc["meta"]["barriers"] == [] and doc["meta"]["gap_ledger"] == {}


# ================================================================ DEM's page of December 2026
# ri_dem_shellfish_2026-12-26.html: the page read on 2026-12-26, trimmed to the closures card up to the end of its
# table. The heading now reads "... Emergency Shellfish Closure"; an excess-rain notice (its own heading, two
# paragraphs and lists) stands between the "Updated" line and the table; the first row names a place inside Area 1A.
# The reader refused it on every run since December 24 ("the 'Updated' line does not follow the closures heading",
# then "the closures heading is not on the page once").
DEC = (FIX / "ri_dem_shellfish_2026-12-26.html").read_text()
DEC_UPDATED = '<h4 class="text-align-center">Updated 12/25/2026</h4>\n'
DEC_NOTICE_END = '<li>Salt Pond areas GA10PJ'


def test_the_december_page_with_a_notice_before_the_table_is_read_whole():
    parsed = D.parse(DEC, "2026-12-26T11:40:00Z")
    assert parsed["updated"] == "2026-12-25" and parsed["unread"] == []
    assert parsed["rain_totals_text"].startswith("Closure rain totals: TF Green Airport = 4.52")
    assert [(r["codes"], r["kind"], r["scheduled_reopen"]["text"]) for r in parsed["rows"]] == [
        (["1A"], "closed", "SUNRISE 1/4"), (["16E"], "closed", "SUNRISE 1/4"), (["8A", "8C"], "closed", "SUNRISE 1/1"),
        (["17"], "closed", "SUNRISE 1/1"), (["5"], "closed", "SUNRISE 1/1"), (["10PJ-N", "10PJ-E"], "closed", "SUNRISE 1/1")]
    # the place DEM names inside Area 1A stays in the location; the code alone keys the area
    assert parsed["rows"][0]["location"] == "Upper Bay Conditional Area (Area 1A including Mill Gut in Colt State Park)"
    assert D.area_codes("Upper Bay Conditional Area (Area 1A including Mill Gut in Colt State Park)") == ["1A"]


def test_the_december_page_continues_the_earlier_closures_under_their_ids():
    prev, _ = D.build(PAGE, T1, [])
    recs, meta = D.build(DEC, "2026-12-26T11:40:00Z", prev)
    table = [r for r in recs if r["raw"].get("listed_by") != "notice"]
    assert {r["event_id"] for r in prev} == {r["event_id"] for r in table}
    assert meta["closed"] == 6 and meta["unread"] == [] and meta["lifted_this_read"] == 0
    a = by_codes(recs)[("1A",)]
    assert a["status"] == "advisory_active" and a["started_at"] == T1 and a["published_at"] == "2026-12-25"
    assert a["water_slugs"] == ["narragansett-bay-ri"]


def test_the_updated_line_is_read_wherever_dem_puts_it_before_the_table():
    # DEM's form of December 24 (edited copy): the notice first, then the "Updated" line
    moved = edit(edit(DEC, DEC_UPDATED, ""), DEC_NOTICE_END, DEC_UPDATED + DEC_NOTICE_END)
    assert D.parse(moved, "2026-12-26T11:40:00Z")["updated"] == "2026-12-25"
    para = edit(DEC, DEC_UPDATED, '<p class="text-align-center"><strong>Updated 12/25/2026</strong></p>\n')
    assert D.parse(para, "2026-12-26T11:40:00Z")["updated"] == "2026-12-25"


@pytest.mark.parametrize("bad", [
    edit(DEC, "Emergency Shellfish Closure</h3>", "Emergency Notices</h3>"),               # no closures section
    edit(DEC, DEC_UPDATED, ""),                                                            # no Updated line
    edit(DEC, DEC_UPDATED, DEC_UPDATED + DEC_UPDATED),                                     # two Updated lines
    edit(edit(DEC, DEC_UPDATED, ""), "</table>", "</table>\n" + DEC_UPDATED),              # Updated only after the table
    edit(DEC, "Updated 12/25/2026", "Updated 12/28/2026"),                                 # after the read
    edit(DEC, "<thead>", "</table><table><thead>"),                                        # the table cut short
])
def test_the_december_page_still_refuses_a_page_not_read_whole(bad):
    with pytest.raises(ValueError):
        D.parse(bad, "2026-12-26T11:40:00Z")


# DEM's emergency-closure notice (December 2026): the areas it names that the table does not list
NOTICE_CODES = {("1B",): "Upper Bay area 1B", ("3",): "Narragansett Bay area GA3", ("9",): "Narragansett Bay area GA9",
                ("10PJ",): "Salt Pond area GA10PJ (Pt. Judith Pond)",
                ("10PP",): "Salt Pond area GA10PP (Potter Pond)", ("11NG",): "Salt Pond area GA11NG (Ninigret Pond)",
                ("11Q",): "Salt Pond area GA11Q (Quonochontaug Pond)", ("11W",): "Salt Pond area GA11W (Winnapaug Pond)"}
DEC_READ, DEC_LATER = "2026-12-26T11:40:00Z", "2026-12-26T12:40:00Z"


def notice_of(recs):
    return {k: r for k, r in by_codes(recs).items() if r["raw"].get("listed_by") == "notice"}


def test_the_areas_dems_notice_closes_and_the_table_leaves_out_are_closures():
    recs, meta = D.build(DEC, DEC_READ, [])
    n = notice_of(recs)
    assert {k: r["waterbody_text"] for k, r in n.items()} == NOTICE_CODES
    assert meta["notice_records"] == 8 and meta["closed"] == 6 and meta["advisory_active"] == 14
    assert meta["notice_heading"] == "EXCESS RAIN EMERGENCY SHELLFISH CLOSURES:"
    b = n[("1B",)]
    assert b["status"] == "advisory_active" and b["event_type"] == "shellfish_closure"
    assert b["started_at"] == "2026-12-25T00:00:00-05:00" and b["time_precision"] == "day"
    assert b["published_at"] == "2026-12-25" and b["water_slugs"] == ["narragansett-bay-ri"]
    assert (b["lat"], b["lon"]) == (41.669, -71.341) and b["raw"]["_point_extent_only"] is True
    assert b["raw"]["reason"] == "excess rain" and b["raw"]["notice_close_text"] == "SUNRISE on 12/25/2026"
    assert b["raw"]["scheduled_reopen"]["at"] == "2027-01-04" and b["raw"]["scheduled_reopen_passed"] is False
    assert b["raw"]["notice_item"] == "Upper Bay area 1B" and "_placement" not in b["raw"]
    assert b["advice_text"].startswith("Shellfish harvest closure (Rhode Island DEM's emergency closure notice, for "
                                       "excess rain): Upper Bay area 1B. DEM's notice gives the closing as sunrise on "
                                       "12/25/2026 and the reopening as sunrise on 1/4/2027")
    assert n[("3",)]["raw"]["scheduled_reopen"]["at"] == "2027-01-01"
    # the areas the table lists under the same code (16E, 1A) stay the table's records; GA10PJ, Point Judith Pond's
    # open water, is an area of its own beside the table's conditional pair 10PJ-N and 10PJ-E
    assert not {("16E",), ("1A",)} & set(n) and n[("10PJ",)]["raw"]["area_polygon"]["objectids"] == [31]


def test_a_notice_closure_keeps_its_id_and_ends_when_the_notice_no_longer_names_it():
    first, _ = D.build(DEC, DEC_READ, [])
    again, meta = D.build(DEC, DEC_LATER, first)
    assert {r["event_id"] for r in again} == {r["event_id"] for r in first} and meta["opened"] == 0
    assert notice_of(again)[("1B",)]["started_at"] == "2026-12-25T00:00:00-05:00"
    # a later page names only GA3 and GA9: the other five end, the table's six stay
    later = re.sub(r"<li>Upper Bay area 1B</li>\s*", "", DEC)
    later = re.sub(r"<li>Salt Pond areas GA10PJ.*?</li>", "<li>Salt Pond areas GA10PJ (Pt. Judith Pond)</li>", later)
    recs, meta = D.build(later, "2026-12-27T12:40:00Z", again)
    ended = {k: r for k, r in by_codes(recs).items() if r["status"] == "advisory_lifted"}
    assert set(ended) == {("1B",), ("10PP",), ("11NG",), ("11Q",), ("11W",)} and meta["lifted_this_read"] == 5
    assert {r["raw"]["end_seen_as"] for r in ended.values()} == {"no longer named in DEM's notice"}
    assert {r["ended_at"] for r in ended.values()} == {"2026-12-27T12:40:00Z"}
    assert set(notice_of([r for r in recs if r["status"] == "advisory_active"])) == {("3",), ("9",), ("10PJ",)}
    assert meta["closed"] == 6 and meta["advisory_active"] == 9
    # no notice at all: every notice closure ends, nothing else
    gone = re.sub(r'<h3 class="text-align-center"><strong>EXCESS RAIN.*?</ul>\s*(?=<p class="text-align-center">&nbsp;</p>\s*<table)',
                  "", DEC, flags=re.S)
    assert "will CLOSE" not in gone
    recs, meta = D.build(gone, "2026-12-27T12:40:00Z", again)
    assert meta["lifted_this_read"] == 8 and meta["advisory_active"] == 6 and meta["unread"] == []


@pytest.mark.parametrize("bad, reason", [
    (edit(DEC, "<p>The following areas will CLOSE at SUNRISE on 12/25/2026 and are scheduled to reopen at sunrise on "
               "1/1/2027:</p>", "<p>The following areas CLOSE at SUNRISE on 12/25/2026 and are scheduled to reopen at "
               "sunrise on 1/1/2027:</p>"), "a list of DEM's notice the reader cannot take"),
    (edit(DEC, "<li>Upper Bay area 1B</li>", "<li>Upper Bay near the bridge</li>"), "no code the reader can take"),
    (edit(DEC, "are scheduled to reopen at sunrise on 1/1/2027", "are scheduled to reopen soon"), "without its closing"),
    (edit(DEC, "<strong>EXCESS RAIN EMERGENCY SHELLFISH CLOSURES:</strong>", "<strong>Notice</strong>"), "no notice heading"),
    (edit(DEC, "<li>Upper Bay area 1B</li>", "<li>Upper Bay areas 1B north of the bridge</li>"), "no code the reader can take"),
])
def test_a_notice_not_read_whole_ends_nothing(bad, reason):
    first, _ = D.build(DEC, DEC_READ, [])
    recs, meta = D.build(edit(bad, "Updated 12/25/2026", "Updated 12/26/2026"), DEC_LATER, first)
    assert any(reason in u["reason"] for u in meta["unread"]), meta["unread"]
    assert meta["lifted_this_read"] == 0 and not [r for r in recs if r["status"] == "advisory_lifted"]
    active = {r["event_id"] for r in recs if r["status"] == "advisory_active"}
    assert {r["event_id"] for r in first} <= active             # every closure held, the notice's seven included


# Each part of DEM's notice on its own (2026-12-28: a run read the table, Updated 12/28/2026, and listed the notice
# unread as "a list of DEM's notice the reader cannot take", keeping none of DEM's words). Edited copies of the page of
# 2026-12-26: DEM's own words moved, cut or put in another form; no word is invented. A part is a closing paragraph
# and its list; P1 is the 1/4/2027 paragraph with its list, P2 the 1/1/2027 paragraph with GA3 and GA9 alone, and
# P3 the same paragraph with the salt ponds, so the notice can hold three parts.
DEC_P1 = re.search(r"<p>The following areas will CLOSE[^<]*1/4/2027:</p>\s*<ul>.*?</ul>\n", DEC, re.S).group(0)
DEC_P2P3 = re.search(r"<p>The following areas will CLOSE[^<]*1/1/2027:</p>\s*<ul>.*?</ul>\n", DEC, re.S).group(0)
DEC_P2_HEAD = re.match(r"<p>.*?</p>\n", DEC_P2P3).group(0)
DEC_SALT = re.search(r"<li>Salt Pond areas.*?</li>\n", DEC_P2P3).group(0)
DEC_P2 = DEC_P2P3.replace(DEC_SALT, "")
DEC_P3 = DEC_P2_HEAD + "<ul>\n" + DEC_SALT + "</ul>\n"
DEC_RAIN = re.search(r'<p class="text-align-center">Closure rain totals:.*?</p>\n', DEC).group(0)
SALT = {("10PJ",), ("10PP",), ("11NG",), ("11Q",), ("11W",)}


def other_form(part):
    """A part in a form the reader does not take: DEM's paragraph without "will"."""
    return part.replace("will CLOSE", "CLOSE", 1)


def with_notice(*parts):
    """The page of 2026-12-26 with its notice's parts in the order given."""
    return edit(DEC, DEC_P1 + DEC_P2P3, "".join(parts))


def words_of(part):
    return D.part_words(re.match(r"<p>(.*?)</p>", part).group(1), re.search(r"<ul>(.*?)</ul>", part, re.S).group(1))


def test_the_december_25_notice_is_read_record_for_record_as_before():
    gold = json.loads((FIX / "ri_dem_shellfish_2026-12-26_records.json").read_text())
    first, m1 = D.build(DEC, DEC_READ, [])
    again, m2 = D.build(DEC, DEC_LATER, first)
    assert json.loads(json.dumps({"first": {"records": first, "meta": m1}, "again": {"records": again, "meta": m2}},
                                 ensure_ascii=False)) == gold
    # the three parts the tests below move are the same notice
    assert with_notice(DEC_P1, DEC_P2, DEC_P3) != DEC
    assert D.parse(with_notice(DEC_P1, DEC_P2, DEC_P3), DEC_READ)["notice"]["areas"] == \
        D.parse(DEC, DEC_READ)["notice"]["areas"]


@pytest.mark.parametrize("order", ["before", "between", "after"])
def test_a_part_in_another_form_before_between_or_after_the_parts_read(order):
    unknown = other_form(DEC_P2)
    parts = {"before": (unknown, DEC_P1, DEC_P3), "between": (DEC_P1, unknown, DEC_P3),
             "after": (DEC_P1, DEC_P3, unknown)}[order]
    page = with_notice(*parts)
    parsed = D.parse(page, DEC_READ)
    assert sorted(a["code"] for a in parsed["notice"]["areas"]) == sorted(
        ["16E", "1A", "1B", "GA10PJ", "GA10PP", "GA11NG", "GA11Q", "GA11W"])
    assert parsed["unread"] == [{"row": None, "part": "notice", "text": words_of(unknown),
                                 "reason": "a list of DEM's notice the reader cannot take"}]
    assert words_of(unknown) == ("The following areas CLOSE at SUNRISE on 12/25/2026 and are scheduled to reopen at "
                                 "sunrise on 1/1/2027: Narragansett Bay areas GA3 and GA9")
    # the parts read make their records; nothing ends, and the areas only the unknown part names are held as they were
    first, _ = D.build(DEC, DEC_READ, [])
    recs, meta = D.build(edit(page, "Updated 12/25/2026", "Updated 12/26/2026"), DEC_LATER, first)
    assert meta["lifted_this_read"] == 0 and meta["opened"] == 0
    held = {k for k, r in notice_of(recs).items() if r["raw"].get("_held_unread")}
    assert held == {("3",), ("9",)}
    assert {r["event_id"] for r in first} == {r["event_id"] for r in recs if r["status"] == "advisory_active"}
    # no record takes a day from the unknown part
    assert {r["raw"]["scheduled_reopen"]["at"] for k, r in notice_of(recs).items() if k in {("3",), ("9",)}} == \
        {"2027-01-01"}


def test_a_closure_in_a_part_read_is_shown_while_another_part_is_not():
    without_1b = edit(DEC, "<li>Upper Bay area 1B</li>\n", "")
    first, _ = D.build(without_1b, DEC_READ, [])
    page = with_notice(DEC_P1, other_form(DEC_P2), DEC_P3)
    recs, meta = D.build(edit(page, "Updated 12/25/2026", "Updated 12/26/2026"), DEC_LATER, first)
    assert meta["opened"] == 1 and set(notice_of(recs)) == set(notice_of(first)) | {("1B",)}
    assert notice_of(recs)[("1B",)]["status"] == "advisory_active" and meta["lifted_this_read"] == 0


def test_two_parts_in_another_form_are_two_entries_with_their_own_words():
    page = with_notice(other_form(DEC_P1), other_form(DEC_P2P3))
    parsed = D.parse(page, DEC_READ)
    assert parsed["notice"]["areas"] == []
    assert [u["text"] for u in parsed["unread"]] == [words_of(other_form(DEC_P1)), words_of(other_form(DEC_P2P3))]
    keys = {D.unread_key(u) for u in parsed["unread"]}
    assert len(keys) == 2 and all(k.startswith("notice ") for k in keys)
    first, _ = D.build(DEC, DEC_READ, [])
    recs, meta = D.build(page, DEC_LATER, first)
    assert meta["lifted_this_read"] == 0 and meta["held_unread"] == 8 and meta["advisory_active"] == 14


@pytest.mark.parametrize("page, reason, words", [
    # a closing paragraph whose list is cut: the paragraph alone
    (with_notice(DEC_P1, DEC_P2_HEAD), "a paragraph of DEM's notice the reader cannot take",
     "The following areas will CLOSE at SUNRISE on 12/25/2026 and are scheduled to reopen at sunrise on 1/1/2027:"),
    # a list without its paragraph
    (with_notice(DEC_P1, DEC_P2P3.replace(DEC_P2_HEAD, "")), "a list of DEM's notice the reader cannot take",
     "Narragansett Bay areas GA3 and GA9 | Salt Pond areas GA10PJ (Pt. Judith Pond), GA10PP (Potter Pond), GA11NG "
     "(Ninigret Pond), GA11Q (Quonochontaug Pond), GA11W (Winnapaug Pond)"),
    # the list numbered
    (with_notice(DEC_P1, DEC_P2P3.replace("<ul>", "<ol>").replace("</ul>", "</ol>")),
     "a list of DEM's notice the reader cannot take", words_of(DEC_P2P3)),
    # one item the reader cannot take: the whole part, its other items included
    (with_notice(DEC_P1, DEC_P2P3.replace("Narragansett Bay areas GA3 and GA9", "Narragansett Bay")),
     "an area of DEM's notice with no code the reader can take", words_of(DEC_P2P3).replace(
         "Narragansett Bay areas GA3 and GA9", "Narragansett Bay")),
    # an item in a paragraph inside the list
    (with_notice(DEC_P1, DEC_P2P3.replace("<li>Narragansett Bay areas GA3 and GA9</li>",
                                          "<p>Narragansett Bay areas GA3 and GA9</p>")),
     "a list of DEM's notice the reader cannot take", words_of(DEC_P2P3)),
    # an item without its closing tag: every word kept
    (with_notice(DEC_P1, DEC_P2P3.replace("GA3 and GA9</li>", "GA3 and GA9")),
     "a list of DEM's notice the reader cannot take", words_of(DEC_P2P3)),
    # the paragraph in a <div>: the list without its paragraph, and the paragraph's words
    (with_notice(DEC_P1, DEC_P2P3.replace("<p>", "<div>", 1).replace("</p>", "</div>", 1)),
     "words of DEM's notice in a form the reader cannot take",
     "The following areas will CLOSE at SUNRISE on 12/25/2026 and are scheduled to reopen at sunrise on 1/1/2027:"),
    # an area named in two parts: both parts
    (with_notice(DEC_P1, DEC_P2P3.replace("<li>Narragansett", "<li>Upper Bay area 1B</li>\n<li>Narragansett")),
     "an area named twice in DEM's notice", words_of(DEC_P1)),
])
def test_a_part_not_whole_is_unread_with_all_its_words_and_ends_nothing(page, reason, words):
    parsed = D.parse(page, DEC_READ)
    texts = [(u["reason"], u["text"]) for u in parsed["unread"]]
    assert (reason, words) in texts, texts
    assert all(u["part"] == "notice" for u in parsed["unread"])
    assert not {"GA3", "GA9"} & {a["code"] for a in parsed["notice"]["areas"]}
    first, _ = D.build(DEC, DEC_READ, [])
    recs, meta = D.build(edit(page, "Updated 12/25/2026", "Updated 12/26/2026"), DEC_LATER, first)
    assert meta["lifted_this_read"] == 0 and meta["advisory_active"] == 14


@pytest.mark.parametrize("part", [
    # an item in a block of its own, and the part's reopening moved to Jan. 2
    DEC_P2P3.replace("<li>Narragansett Bay areas GA3 and GA9</li>",
                     "<li><section>Narragansett Bay areas GA3 and GA9</section></li>").replace("1/1/2027", "1/2/2027"),
    # an empty paragraph inside the list
    DEC_P2P3.replace("<ul>", "<ul>\n<p></p>").replace("1/1/2027", "1/2/2027"),
])
def test_a_part_with_block_markup_in_its_list_is_not_taken_and_changes_no_day(part):
    page = with_notice(DEC_P1, part)
    parsed = D.parse(page, DEC_READ)
    assert [u["reason"] for u in parsed["unread"]] == ["a list of DEM's notice the reader cannot take"]
    assert not {"GA3", "GA9"} & {a["code"] for a in parsed["notice"]["areas"]}
    first, _ = D.build(DEC, DEC_READ, [])
    recs, meta = D.build(edit(page, "Updated 12/25/2026", "Updated 12/26/2026"), DEC_LATER, first)
    assert meta["lifted_this_read"] == 0 and meta["advisory_active"] == 14
    assert {notice_of(recs)[k]["raw"]["scheduled_reopen"]["at"] for k in (("3",), ("9",))} == {"2027-01-01"}


@pytest.mark.parametrize("p1, p2, reason", [
    # the first part's reopening moved to Jan. 5; the second names 1B too, beside an item the reader cannot take
    (DEC_P1.replace("1/4/2027", "1/5/2027"),
     DEC_P2P3.replace("<li>Narragansett", "<li>Upper Bay area 1B</li>\n<li>Narragansett Bay</li>\n<li>Narragansett"),
     "an area of DEM's notice with no code the reader can take"),
    # the second part names 1B as GA1B, the same area
    (DEC_P1.replace("1/4/2027", "1/5/2027"),
     DEC_P2P3.replace("<li>Narragansett", "<li>Upper Bay area GA1B</li>\n<li>Narragansett"),
     "an area named twice in DEM's notice"),
])
def test_an_area_named_in_two_parts_leaves_both_untaken_and_keeps_its_day(p1, p2, reason):
    page = with_notice(p1, p2)
    parsed = D.parse(page, DEC_READ)
    assert sorted(u["reason"] for u in parsed["unread"]) == sorted([reason, "an area named twice in DEM's notice"])
    assert parsed["notice"]["areas"] == []
    first, _ = D.build(DEC, DEC_READ, [])
    recs, meta = D.build(edit(page, "Updated 12/25/2026", "Updated 12/26/2026"), DEC_LATER, first)
    assert meta["lifted_this_read"] == 0 and meta["advisory_active"] == 14
    assert notice_of(recs)[("1B",)]["raw"]["scheduled_reopen"]["at"] == "2027-01-04"


def test_with_no_notice_heading_or_two_every_word_of_the_notice_is_kept():
    heading = re.search(r'<h3 class="text-align-center"><strong>EXCESS RAIN.*?</h3>\n', DEC).group(0)
    none = edit(edit(DEC, heading, ""), DEC_P1, DEC_P1.replace("<p>", "<div>", 1).replace("</p>", "</div>", 1))
    (u,) = D.parse(none, DEC_READ)["unread"]
    assert u["reason"] == "DEM's closing words with no notice heading"
    assert "Upper Bay area 1B" in u["text"] and "Winnapaug Pond" in u["text"]
    assert "Updated" not in u["text"] and "rain totals" not in u["text"]
    twice = edit(DEC, DEC_P2P3, heading + DEC_P2P3)
    (u,) = D.parse(twice, DEC_READ)["unread"]
    assert u["reason"] == "DEM's notice heading is on the page twice"
    assert "Upper Bay area 1B" in u["text"] and "Winnapaug Pond" in u["text"]


def test_the_barriers_note_fits_however_many_parts_are_unread():
    texts = [words_of(other_form(DEC_P2P3)).replace("1/1/2027", f"1/{n}/2027") for n in range(1, 10)]
    for k in range(1, 10):
        note = D.notice_note([{"part": "notice", "text": t} for t in texts[:k]])
        assert len(note) <= D.NOTE_MAX and note.startswith("DEM's words: \"The following areas"), (k, note)
    assert note.endswith(" | 2 more parts") and note.count('"') // 2 < 9


def test_an_empty_paragraph_between_a_notice_paragraph_and_its_list_is_read():
    spaced = edit(DEC, DEC_P2_HEAD + "<ul>", DEC_P2_HEAD + '<p>&nbsp;</p>\n<ul>')
    parsed = D.parse(spaced, DEC_READ)
    assert parsed["unread"] == [] and parsed["notice"] == D.parse(DEC, DEC_READ)["notice"]


def test_the_rain_totals_and_updated_lines_after_the_notice_are_read_as_such():
    moved = edit(edit(edit(DEC, DEC_RAIN, ""), DEC_UPDATED, ""), DEC_P2P3, DEC_P2P3 + DEC_UPDATED + DEC_RAIN)
    parsed = D.parse(moved, DEC_READ)
    assert parsed["unread"] == [] and parsed["updated"] == "2026-12-25"
    assert parsed["rain_totals_text"].startswith("Closure rain totals: TF Green Airport")


def test_a_run_with_a_part_unread_quotes_dems_words_in_the_barrier_and_keeps_them_out_of_the_log(run_dem, capsys):
    page = with_notice(other_form(DEC_P1), other_form(DEC_P2P3))
    code, doc = run_dem(page, DEC_READ)
    assert code == 1 and doc["ok"] is False
    w1, w2 = words_of(other_form(DEC_P1)), words_of(other_form(DEC_P2P3))
    assert [u["text"] for u in doc["meta"]["unread"]] == [w1, w2]
    (b,) = doc["meta"]["barriers"]
    assert b["barrier"] == "part of DEM's notice in a form we do not read yet" and len(b["barrier"]) <= 60
    assert [i["label"] for i in b["items"]] == [
        f'"{w1}"', '"' + w2[:D.WORDS_LABEL_MAX].rstrip() + f' ..." (first {D.WORDS_LABEL_MAX} characters)']
    assert len(w1) <= D.WORDS_LABEL_MAX < len(w2)
    assert {i["reason"] for i in b["items"]} == {"No earlier closure ends on this read."}
    assert doc["error"] == ("unread rows: DEM's notice: a list of DEM's notice the reader cannot take; "
                            "DEM's notice: a list of DEM's notice the reader cannot take")
    assert b["note"].startswith("DEM's words: \"The following areas CLOSE at SUNRISE on 12/25/2026") \
        and len(b["note"]) <= D.NOTE_MAX and b["note"].count(' ..."') == 2 and ' | "' in b["note"]
    # our words say what the barrier is; no sentence of ours says an area is open, closed or safe
    ours = " ".join([b["barrier"], *{i["reason"] for i in b["items"]}, b["note"].split(":", 1)[0]])
    assert not re.search(r"\b(open|opened|closed|safe|clean)\b", ours, re.I)
    # the run's log keeps counts only
    err = capsys.readouterr().err
    assert "PARTIAL 2 row(s) unread" in err and "CLOSE at" not in err and "Narragansett" not in err
    assert json.loads(run_dem.saved[-1][1])["unread"][1]["text"] == w2
    # the same parts on the next run stand as the same two gaps
    code, doc = run_dem(page, DEC_LATER)
    assert sorted(g["runs"] for g in doc["meta"]["gap_ledger"].values()) == [2, 2]


def test_the_source_tally_shows_the_barrier_with_dems_words(run_dem, tmp_path):
    from test_source_tally import NOW, T, make_project, sections
    code, doc = run_dem(with_notice(DEC_P1, other_form(DEC_P2P3)), DEC_READ)
    root = tmp_path / "proj"
    obl = make_project(root)
    sources = json.loads((root / "out/sources.json").read_text())
    sources["feeds"][0]["meta"] = {"barriers": doc["meta"]["barriers"]}
    (root / "out/sources.json").write_text(json.dumps(sources))
    assert T.main(["--root", str(root), "--now", NOW, "--obl-dir", str(obl)]) == 0
    (line,) = [x for x in sections((root / "docs/source-tally.md").read_text())["MA"].splitlines()
               if "DEM's notice" in x]
    assert line == ("- Feed A name: part of DEM's notice in a form we do not read yet (since 2026-12-26): DEM's words: "
                    + D.quoted(words_of(other_form(DEC_P2P3)), D.NOTE_MAX - len("DEM's words: ") - 6))


def test_a_table_row_that_later_lists_a_notice_area_carries_its_record():
    first, _ = D.build(DEC, DEC_READ, [])
    row = ('<tr>\n<td>Upper Bay Conditional Area (Area 1B)</td>\n<td>CLOSED</td>\n<td>SUNRISE 1/4</td>\n</tr>\n</tbody>')
    listed = edit(DEC, "</tbody>", row)
    recs, meta = D.build(listed, DEC_LATER, first)
    b = by_codes(recs)[("1B",)]
    assert b["event_id"] == notice_of(first)[("1B",)]["event_id"] and b["status"] == "advisory_active"
    assert b["raw"].get("listed_by") != "notice" and b["started_at"] == "2026-12-25T00:00:00-05:00"
    assert meta["notice_records"] == 7 and meta["closed"] == 7 and meta["lifted_this_read"] == 0


def test_a_notice_for_a_later_day_makes_no_record_yet():
    ahead = DEC.replace("CLOSE at SUNRISE on 12/25/2026", "CLOSE at SUNRISE on 12/28/2026")
    recs, meta = D.build(ahead, "2026-12-27T12:40:00Z", [])
    # the areas the table lists stay its records; the other seven wait for their day
    assert meta["notice_records"] == 0 and meta["closed"] == 6
    assert sorted(meta["notice_not_yet"]) == ["1B", "GA10PJ", "GA10PP", "GA11NG", "GA11Q", "GA11W", "GA3", "GA9"]


PJ_ROW = "(Areas 10PJ-N, 10PJ-E)"


def by_sorted_codes(recs):
    return {tuple(sorted(r["raw"]["area_codes"])): r for r in recs}


def test_point_judith_ponds_open_water_is_its_own_notice_area_and_the_tables_pair_keeps_its_record():
    live = "2026-12-26T15:06:51Z"                         # the table's pair as the live record has it
    first, _ = D.build(DEC, live, [])
    pair, pj = by_sorted_codes(first)[("10PJ-E", "10PJ-N")], by_sorted_codes(first)[("10PJ",)]
    assert pair["event_id"].endswith("areas-10pj-e-10pj-n:20261226T150651Z") and pair["started_at"] == live
    assert pair["raw"].get("listed_by") != "notice" and pair["raw"]["area_polygon"]["objectids"] == [110, 111]
    assert pj["raw"]["listed_by"] == "notice" and pj["raw"]["area_key"] == "areas-10pj"
    assert pj["started_at"] == "2026-12-25T00:00:00-05:00" and pj["raw"]["area_polygon"]["objectids"] == [31]
    assert pj["water_slugs"] == ["point-judith-pond-ri"] and "Succotash Pond" in pj["raw"]["area_note"]
    # every later read keeps both, with their ids and starts
    again, meta = D.build(DEC, "2026-12-28T01:40:00Z", first)
    a = by_sorted_codes(again)
    assert (a[("10PJ-E", "10PJ-N")]["event_id"], a[("10PJ-E", "10PJ-N")]["started_at"]) == (pair["event_id"], live)
    assert a[("10PJ",)]["event_id"] == pj["event_id"] and meta["lifted_this_read"] == 0 and meta["unread"] == []
    # the pair gone from a table with the same Updated date: held, never ended by the notice's code
    without = drop_row(DEC, PJ_ROW)
    held, meta = D.build(without, "2026-12-28T02:40:00Z", again)
    assert meta["lifted_this_read"] == 0 and by_sorted_codes(held)[("10PJ-E", "10PJ-N")]["status"] == "advisory_active"
    # the pair gone from a table DEM republished: the pair ends as no longer listed; the notice's area stays open
    later = edit(without, "Updated 12/25/2026", "Updated 12/27/2026")
    ended, meta = D.build(later, "2026-12-28T03:40:00Z", again)
    e = by_sorted_codes(ended)
    assert e[("10PJ-E", "10PJ-N")]["status"] == "advisory_lifted"
    assert e[("10PJ-E", "10PJ-N")]["raw"]["end_seen_as"] == "no longer listed"
    assert e[("10PJ",)]["status"] == "advisory_active" and e[("10PJ",)]["event_id"] == pj["event_id"]


def test_a_pair_record_the_notice_carried_under_the_earlier_rule_stays_the_tables():
    # the earlier rule: GA10PJ took the pair's key, so a table that dropped the pair left its record "listed by" the
    # notice; under this rule that record is the table's again
    first, _ = D.build(DEC, "2026-12-26T15:06:51Z", [])
    carried = []
    for r in first:
        r = json.loads(json.dumps(r))
        if r["raw"]["area_key"] == "areas-10pj-e-10pj-n":
            r["raw"].update(listed_by="notice", notice_code="GA10PJ", notice_close_text="SUNRISE on 12/25/2026")
        if r["raw"]["area_key"] != "areas-10pj":
            carried.append(r)
    pair_id = next(r["event_id"] for r in carried if r["raw"]["area_key"] == "areas-10pj-e-10pj-n")
    without = drop_row(DEC, PJ_ROW)
    held, meta = D.build(without, "2026-12-28T02:40:00Z", carried)          # same Updated date: held
    h = {r["event_id"]: r for r in held}
    assert h[pair_id]["status"] == "advisory_active" and meta["lifted_this_read"] == 0
    assert any("same Updated date" in u["reason"] for u in meta["unread"])
    assert by_sorted_codes(held)[("10PJ",)]["status"] == "advisory_active"   # the notice's own area, a new record
    ended, meta = D.build(edit(without, "Updated 12/25/2026", "Updated 12/27/2026"), "2026-12-28T03:40:00Z", carried)
    e = {r["event_id"]: r for r in ended}[pair_id]
    assert e["status"] == "advisory_lifted" and e["raw"]["end_seen_as"] == "no longer listed"
    assert e["started_at"] == "2026-12-26T15:06:51Z"


def test_succotash_pond_is_drawn_in_neither_pond():
    assert not any(25 in a["objectids"] for a in D.AREAS.values())
    for codes in (("10PJ",), ("10PP",)):
        assert "Succotash Pond" in D.AREAS[frozenset(codes)]["area_note"]
    from shapely.geometry import Point
    lat, lon = D.AREAS[frozenset({"10PJ"})]["point"]
    assert not _polygon(25).contains(Point(lon, lat))


def test_a_notice_that_moves_its_closing_day_later_keeps_the_closures_it_still_names():
    first, _ = D.build(DEC, DEC_READ, [])
    later = DEC.replace("CLOSE at SUNRISE on 12/25/2026", "CLOSE at SUNRISE on 12/28/2026")
    recs, meta = D.build(later, "2026-12-27T12:40:00Z", first)
    assert meta["lifted_this_read"] == 0 and meta["notice_not_yet"] == [] and meta["notice_records"] == 8
    assert notice_of(recs)[("1B",)]["started_at"] == "2026-12-25T00:00:00-05:00"


def test_a_table_row_that_carries_a_notice_closure_keeps_its_day_and_basis():
    first, _ = D.build(DEC, DEC_READ, [])
    row = ('<tr>\n<td>Upper Bay Conditional Area (Area 1B)</td>\n<td>CLOSED</td>\n<td>SUNRISE 1/4</td>\n'
           '</tr>\n</tbody>')
    listed = edit(DEC, "</tbody>", row)
    recs, _ = D.build(listed, DEC_LATER, first)
    twice, _ = D.build(listed, "2026-12-26T13:40:00Z", recs)          # and at every later read of the table
    for got in (recs, twice):
        b = by_codes(got)[("1B",)]
        assert b["time_precision"] == "day" and b["raw"]["start_basis"] == D.NOTICE_START_BASIS
        assert b["raw"]["notice_close_text"] == "SUNRISE on 12/25/2026"
        assert b["started_at"] == "2026-12-25T00:00:00-05:00" and b["status"] == "advisory_active"


# The seven open-water areas DEM's notice closes, drawn from DEM's polygons as RIGIS publishes them
RIGIS_AREAS = json.loads((FIX / "ri_dem_shellfish_areas_rigis_2026-12-28.json").read_text())["features"]
NOTICE_AREAS = {("1B",): (88, "narragansett-bay-ri", 99.9), ("3",): (76, "narragansett-bay-ri", 99.8),
                ("9",): (101, "narragansett-bay-ri", 99.9), ("10PP",): (29, "potter-pond-ri", 98.1),
                ("11NG",): (96, "ninigret-pond-ri", 93.1), ("11Q",): (10, "quonochontaug-pond-ri", 98.9),
                ("11W",): (9, "winnapaug-pond-ri", 98.6), ("10PJ",): (31, "point-judith-pond-ri", 97.3)}


def _polygon(oid):
    from shapely.geometry import shape
    return shape(next(f for f in RIGIS_AREAS if f["objectid"] == oid))


@pytest.mark.parametrize("codes", sorted(NOTICE_AREAS))
def test_each_notice_area_is_dems_polygon_on_its_water(ri_waters_real_all, codes):
    from shapely.geometry import Point
    S, waters = ri_waters_real_all
    oid, slug, share = NOTICE_AREAS[codes]
    area = D.AREAS[frozenset(codes)]
    assert area["objectids"] == [oid] and area["water"] == slug and area["published_by"] == "RIGIS"
    assert area["layer_title"] == "Shellfishing Restriction Areas (June 2026)" and area["read"] == "2026-12-28"
    assert f"{share} percent" in area["water_basis"]
    poly, water = _polygon(oid), S.water_geometry(slug, waters)
    lat, lon = area["point"]
    assert poly.contains(Point(lon, lat)) and water.contains(Point(lon, lat))        # inside DEM's area and the water
    assert abs(poly.intersection(water).area / poly.area * 100 - share) < 1.0        # the stated share, about 20 m
    # the notice's code takes the area's key: one record id however DEM lists it
    assert D.notice_codes(codes[0]) == list(codes) and D.key_of({"codes": list(codes)}) == "areas-" + codes[0].lower()


def test_the_table_areas_read_again_from_rigis_give_the_saved_points():
    for codes, oid in ((("1A",), 104), (("17",), 117)):
        lat, lon = D.AREAS[frozenset(codes)]["point"]
        from shapely.geometry import Point
        assert _polygon(oid).contains(Point(lon, lat))
        assert "published_by" not in D.AREAS[frozenset(codes)]          # still cited as read from DEM's host


@pytest.fixture(scope="module")
def ri_waters_real_all():
    from build import status as S
    allw = S.load_waters()
    return S, {k: allw[k] for k in ("narragansett-bay-ri", "mount-hope-bay-ri", "point-judith-pond-ri",
                                     "providence-river-ri", "potter-pond-ri", "ninigret-pond-ri",
                                     "quonochontaug-pond-ri", "winnapaug-pond-ri")}


def test_each_notice_closure_is_one_red_marker_and_no_water_is_coloured_whole(ri_waters_real_all, tmp_path):
    S, waters = ri_waters_real_all
    recs, _ = D.build(DEC, DEC_READ, [])
    n = notice_of(recs)
    assert set(n) == set(NOTICE_AREAS)
    for codes, r in n.items():
        assert r["water_slugs"] == [NOTICE_AREAS[codes][1]] and r["raw"]["_point_extent_only"] is True
        assert r["raw"]["area_polygon"]["published_by"] == "RIGIS" and "RIGIS" in r["raw"]["point_basis"]
        assert "_placement" not in r["raw"]
    st = _status(S, tmp_path, {D.SOURCE_ID: recs}, waters, now=datetime(2026, 12, 26, 17, 0, tzinfo=UTC))
    for slug in waters:
        assert st["waters"][slug]["status"] != "red", slug          # a part of the water never colours it whole
    pts = {p["event_id"]: p for p in st["advisory_points"]}
    for r in n.values():
        assert pts[r["event_id"]]["status"] == "red", r["event_id"]
        assert st["placements"][r["event_id"]]["water_slugs"] == r["water_slugs"]


def test_every_point_inside_a_dem_area_is_labelled_as_ours():
    recs, _ = D.build(DEC, DEC_READ, [])
    placed = [r for r in recs if r["lat"] is not None]
    assert placed and {r["coord_source"] for r in placed} == {"area_point"}
    assert all(r["coord_precision_m"] is None for r in placed)
    assert all(r["coord_source"] is None for r in recs if r["lat"] is None)


# DEM's notice of 2026-12-28 (the runner's read at 23:41:56Z, its words kept in that read's unread entries): the same
# lists under "The following areas are CLOSED and are scheduled to reopen at sunrise on <day>:", the 1/1/2027 part
# first and the 1/4/2027 part naming Upper Bay area 1B alone, and the table updated 12/28/2026 with every row
# SUNRISE 1/5. Edited copies of the page of 2026-12-26 in DEM's words of that read; other words are marked.
# ri_dem_shellfish_2026-12-28_records.json: the 20 records the runner saved at that read (the read that listed both
# parts unread), as the runner wrote them.
DEC_P1_1B = edit(DEC_P1, "<li>Lower Providence River area 16E</li>\n<li>Upper Bay area 1A</li>\n", "")
READ_1228, READ_1229 = "2026-12-28T23:41:56Z", "2026-12-29T00:40:00Z"
DEC_25_PARA = "The following areas will CLOSE at SUNRISE on 12/25/2026 and are scheduled to reopen at sunrise on 1/4/2027:"
DEC_28_PARA = "The following areas are CLOSED and are scheduled to reopen at sunrise on 1/4/2027:"
RUNNER_1228 = json.loads((FIX / "ri_dem_shellfish_2026-12-28_records.json").read_text())


def closed_form(part):
    """A part in DEM's form of 2026-12-28: the closing day dropped, the reopening kept."""
    return edit(part, "will CLOSE at SUNRISE on 12/25/2026 and are scheduled", "are CLOSED and are scheduled")


def dec_1228(*parts):
    page = edit(with_notice(*parts), "Updated 12/25/2026", "Updated 12/28/2026")
    return re.sub(r"SUNRISE 1/[14]</h5>", "SUNRISE 1/5</h5>", page)


DEC_1228 = dec_1228(closed_form(DEC_P2P3), closed_form(DEC_P1_1B))


def test_the_runners_read_of_december_28_continues_every_closure_record_for_record(run_dem):
    prev = RUNNER_1228["records"]
    assert RUNNER_1228["fetched_at"] == READ_1228 and len(prev) == 20
    recs, meta = D.build(DEC_1228, READ_1229, prev)
    assert meta["unread"] == [] and meta["lifted_this_read"] == 0 and meta["opened"] == 0 and meta["held_unread"] == 0
    assert meta["advisory_active"] == 14 and meta["notice_records"] == 8 and meta["closed"] == 6
    was = {r["source_record_id"]: r for r in prev}
    assert set(was) == {r["source_record_id"] for r in recs}
    same = ("source_record_id", "event_id", "started_at", "ended_at", "status", "time_precision", "waterbody_text",
            "water_slugs", "lat", "lon")
    for r in recs:
        p = was[r["source_record_id"]]
        assert {k: r[k] for k in same} == {k: p[k] for k in same}, r["source_record_id"]
        if r["status"] != "advisory_active":
            assert r == p                                           # the six ended on Dec. 4 stay as they were
        elif r["raw"].get("listed_by") == "notice":                 # the 8: DEM's closing words and reopening kept
            assert r["raw"]["notice_close_text"] == p["raw"]["notice_close_text"] == "SUNRISE on 12/25/2026"
            assert r["raw"]["scheduled_reopen"] == p["raw"]["scheduled_reopen"]
            assert r["raw"]["start_basis"] == p["raw"]["start_basis"] == D.NOTICE_START_BASIS
            assert r["raw"]["notice_paragraph"].startswith("The following areas are CLOSED and are scheduled")
            assert len(r["raw"]["notice_updates"]) == 2 and "_held_unread" not in r["raw"]
        else:                                                       # the table's 6, as the table gives them
            assert r["raw"]["scheduled_reopen"] == p["raw"]["scheduled_reopen"]
            assert r["raw"]["table_updates"] == p["raw"]["table_updates"]
    assert sum(1 for r in recs if r["status"] == "advisory_active" and r["raw"].get("listed_by") != "notice") == 6
    # the run reads it whole: health back, no barrier, and the raw save reads the notice as the records do
    (D.EVENTS_DIR / f"{D.SOURCE_ID}.json").write_text(json.dumps({"records": prev, "meta": {}}))
    code, doc = run_dem(DEC_1228, READ_1229)
    assert code == 0 and doc["ok"] is True and doc["meta"]["unread"] == [] and not doc["meta"].get("barriers")
    assert json.loads(run_dem.saved[-1][1])["unread"] == []


def test_dems_notice_of_december_28_keeps_dems_earlier_words_in_order():
    first, _ = D.build(DEC, DEC_READ, [])
    recs, meta = D.build(DEC_1228, READ_1228, first)
    assert meta["unread"] == [] and {r["event_id"] for r in recs} == {r["event_id"] for r in first}
    b = notice_of(recs)[("1B",)]
    assert b["advice_text"] == ("Shellfish harvest closure (Rhode Island DEM's emergency closure notice, for excess "
                                "rain): Upper Bay area 1B. DEM's notice gave the closing as sunrise on 12/25/2026 and "
                                "now gives the reopening as sunrise on 1/4/2027 (DEM's schedule, not a confirmed "
                                "reopening). DEM's page updated 2026-12-28.")
    assert b["raw"]["notice_updates"] == [
        {"updated": "2026-12-25", "paragraph": DEC_25_PARA, "item": "Upper Bay area 1B",
         "scheduled_reopen": "sunrise on 1/4/2027", "seen_at": DEC_READ},
        {"updated": "2026-12-28", "paragraph": DEC_28_PARA, "item": "Upper Bay area 1B",
         "scheduled_reopen": "sunrise on 1/4/2027", "seen_at": READ_1228}]
    # a second read of the same page adds nothing to DEM's words kept
    again, m2 = D.build(DEC_1228, READ_1229, recs)
    assert m2["unread"] == [] and notice_of(again)[("1B",)]["raw"]["notice_updates"] == b["raw"]["notice_updates"]


def test_a_part_in_each_form_is_read_and_each_keeps_its_own_closing_words():
    first, _ = D.build(DEC, DEC_READ, [])
    recs, meta = D.build(dec_1228(closed_form(DEC_P2P3), DEC_P1_1B), READ_1228, first)
    assert meta["unread"] == [] and meta["lifted_this_read"] == 0
    n = notice_of(recs)
    assert n[("1B",)]["raw"]["notice_paragraph"] == DEC_25_PARA and "notice_updates" not in n[("1B",)]["raw"]
    assert n[("3",)]["raw"]["notice_close_text"] == "SUNRISE on 12/25/2026"
    assert n[("3",)]["advice_text"].split(". ")[1].startswith("DEM's notice gave the closing as sunrise on 12/25/2026")


def test_a_closed_form_area_the_table_lists_is_its_rows_record():
    first, _ = D.build(DEC, DEC_READ, [])
    # the 1/4/2027 list as on 2026-12-26, 16E and 1A with 1B, in the form of 2026-12-28: the table lists 16E and 1A
    recs, meta = D.build(dec_1228(closed_form(DEC_P2P3), closed_form(DEC_P1)), READ_1228, first)
    assert meta["unread"] == [] and meta["notice_areas"][:3] == ["GA3", "GA9", "GA10PJ"]
    assert {r["event_id"] for r in recs} == {r["event_id"] for r in first} and meta["lifted_this_read"] == 0
    assert by_codes(recs)[("16E",)]["raw"].get("listed_by") is None


FIRST_READ = ("our first read of DEM's notice that listed the closure: the notice in this form gives no closing day, "
              "and its 'Updated' date is the page's publication, not the closure's start")


@pytest.mark.parametrize("case", ["no records", "1B ended"])
def test_an_area_new_in_the_closed_form_starts_at_our_first_read(case):
    if case == "no records":
        prev, new = [], set(NOTICE_CODES)
    else:
        first, _ = D.build(DEC, DEC_READ, [])
        ended = re.sub(r"<li>Upper Bay area 1B</li>\s*", "", edit(DEC, "Updated 12/25/2026", "Updated 12/27/2026"))
        prev, m = D.build(ended, "2026-12-27T12:40:00Z", first)
        assert m["lifted_this_read"] == 1 and notice_of(prev)[("1B",)]["status"] == "advisory_lifted"
        new = {("1B",)}
    recs, meta = D.build(DEC_1228, READ_1228, prev)
    assert meta["unread"] == [] and meta["lifted_this_read"] == 0 and meta["notice_records"] == 8
    active = {k: r for k, r in notice_of([r for r in recs if r["status"] == "advisory_active"]).items()}
    for codes in new:
        r = active[codes]
        assert (r["started_at"], r["time_precision"], r["raw"]["start_basis"]) == (READ_1228, "poll", FIRST_READ)
        assert r["raw"]["listed_by"] == "notice" and r["raw"]["notice_close_text"] is None
        assert r["source_record_id"].endswith(":20261228T234156Z")
        assert "gave the closing" not in r["advice_text"] and "gives the closing" not in r["advice_text"]
        assert "_held_unread" not in r["raw"] and "notice_updates" not in r["raw"]
    assert active[("1B",)]["advice_text"] == (
        "Shellfish harvest closure (Rhode Island DEM's emergency closure notice, for excess rain): Upper Bay area 1B. "
        "DEM's notice lists the area as CLOSED and gives the reopening as sunrise on 1/4/2027 (DEM's schedule, not a "
        "confirmed reopening). DEM's page updated 2026-12-28.")
    if case == "1B ended":                                      # the ended record stays as it ended
        assert {r["source_record_id"] for r in recs if r["status"] == "advisory_lifted" and
                r["raw"].get("listed_by") == "notice"} == {notice_of(prev)[("1B",)]["source_record_id"]}
    # it ends by the notice's rule: the first complete read whose notice no longer names it
    out, m2 = D.build(dec_1228(closed_form(DEC_P2P3)), READ_1229, recs)
    gone = notice_of([r for r in out if r["source_record_id"] == active[("1B",)]["source_record_id"]])[("1B",)]
    assert gone["status"] == "advisory_lifted" and gone["ended_at"] == READ_1229 and m2["unread"] == []
    assert gone["raw"]["end_seen_as"] == "no longer named in DEM's notice" and gone["started_at"] == READ_1228


def test_a_new_reopening_day_is_dems_and_moves_no_start_or_end():
    first, _ = D.build(DEC, DEC_READ, [])
    moved = edit(closed_form(DEC_P1_1B), "sunrise on 1/4/2027", "sunrise on 1/1/2027")        # DEM's 1/1/2027
    recs, meta = D.build(dec_1228(closed_form(DEC_P2P3), moved), READ_1228, first)
    assert meta["unread"] == [] and meta["lifted_this_read"] == 0 and meta["opened"] == 0
    b, was = notice_of(recs)[("1B",)], notice_of(first)[("1B",)]
    assert (b["source_record_id"], b["started_at"], b["time_precision"], b["ended_at"]) == (
        was["source_record_id"], "2026-12-25T00:00:00-05:00", "day", None)
    assert b["raw"]["scheduled_reopen"]["at"] == "2027-01-01" and b["raw"]["notice_close_text"] == "SUNRISE on 12/25/2026"
    assert [(u["paragraph"], u["scheduled_reopen"]) for u in b["raw"]["notice_updates"]] == [
        (DEC_25_PARA, "sunrise on 1/4/2027"),
        ("The following areas are CLOSED and are scheduled to reopen at sunrise on 1/1/2027:", "sunrise on 1/1/2027")]
    assert "now gives the reopening as sunrise on 1/1/2027 (DEM's schedule, not a confirmed reopening)" in b["advice_text"]


@pytest.mark.parametrize("case", ["an area with no record", "a closure on record"])
def test_a_reopening_day_before_the_closures_start_leaves_the_part_unread(case):
    early = edit(closed_form(DEC_P1_1B), "sunrise on 1/4/2027", "sunrise on 12/25/2026")      # DEM's 12/25/2026
    if case == "an area with no record":
        prev, at = [], READ_1228                                 # the start would be the read, 2026-12-28
    else:
        late = edit(DEC_P1_1B, "will CLOSE at SUNRISE on 12/25/2026", "will CLOSE at SUNRISE on 12/28/2026")
        prev, _ = D.build(dec_1228(DEC_P2P3, late), READ_1228, [])
        assert notice_of(prev)[("1B",)]["started_at"] == "2026-12-28T00:00:00-05:00"
        at = READ_1229
    recs, meta = D.build(dec_1228(closed_form(DEC_P2P3), early), at, prev)
    assert [u["reason"] for u in meta["unread"]] == ["a reopening day of DEM's notice before the closure's start"]
    assert meta["unread"][0]["text"].endswith("Upper Bay area 1B") and meta["lifted_this_read"] == 0
    b = by_codes(recs).get(("1B",))
    if case == "an area with no record":
        assert b is None                                         # no record takes a start from the part
    else:
        assert b["raw"]["_held_unread"] and b["raw"]["scheduled_reopen"]["at"] == "2027-01-04"


def test_a_reopening_day_before_the_start_of_a_table_rows_closure_leaves_the_part_unread():
    first, _ = D.build(DEC, DEC_READ, [])
    # the notice's only part names 16E, 1A and 1B (the table lists 16E and 1A, read first on 2026-12-26) with DEM's
    # 12/25/2026 as the reopening day: the part is unread, and the seven areas it leaves out do not end
    early = edit(closed_form(DEC_P1), "sunrise on 1/4/2027", "sunrise on 12/25/2026")
    recs, meta = D.build(dec_1228(early), READ_1228, first)
    assert [u["reason"] for u in meta["unread"]] == ["a reopening day of DEM's notice before the closure's start"]
    assert meta["lifted_this_read"] == 0 and not [r for r in recs if r["status"] == "advisory_lifted"]
    assert {r["event_id"] for r in first} == {r["event_id"] for r in recs if r["status"] == "advisory_active"}


def test_an_area_in_a_will_close_part_and_an_are_closed_part_leaves_both_untaken():
    first, _ = D.build(DEC, DEC_READ, [])
    recs, meta = D.build(dec_1228(closed_form(DEC_P2P3), DEC_P1_1B, closed_form(DEC_P1_1B)), READ_1228, first)
    assert [u["reason"] for u in meta["unread"]] == ["an area named twice in DEM's notice"] * 2
    assert meta["lifted_this_read"] == 0 and meta["notice_areas"] == ["GA3", "GA9", "GA10PJ", "GA10PP", "GA11NG",
                                                                      "GA11Q", "GA11W"]
    b = notice_of(recs)[("1B",)]
    assert b["raw"]["_held_unread"] and b["raw"]["notice_paragraph"] == DEC_25_PARA


@pytest.mark.parametrize("form", [lambda p: p, closed_form])
def test_an_area_the_table_lists_in_another_group_leaves_the_part_unread_and_ends_nothing(form):
    first, _ = D.build(DEC, DEC_READ, [])
    # the table's Greenwich Bay row with Area 8A alone, and the notice naming Greenwich Bay area 8A: DEM's words
    # moved; the notice's record for 8A would be the table's 8A and 8C (areas-8a-8c), which would then end
    page = edit(dec_1228(closed_form(DEC_P2P3), form(edit(DEC_P1_1B, "<li>Upper Bay area 1B</li>",
                                                          "<li>Upper Bay area 1B</li>\n<li>Greenwich Bay area 8A</li>"))),
                "Greenwich Bay Area (Areas 8A, 8C)", "Greenwich Bay Area (Area 8A)")
    recs, meta = D.build(page, READ_1228, first)
    assert [u["reason"] for u in meta["unread"]] == ["an area of DEM's notice the table lists in another group of areas"]
    assert meta["lifted_this_read"] == 0
    assert by_codes(recs)[("8A", "8C")]["status"] == "advisory_active"


def test_a_notice_closure_the_table_takes_over_keeps_dems_notice_words():
    first, _ = D.build(DEC, DEC_READ, [])
    recs, _ = D.build(DEC_1228, READ_1228, first)
    # DEM's table with a row for Upper Bay (Area 1B) (DEM's words moved from the 17 row and the notice) and the notice
    # without its 1/4/2027 part
    row17 = re.search(r"<tr>\s*<td>(?:(?!</tr>).)*?Mount Hope Bay \(Area 17\).*?</tr>", DEC_1228, re.S).group(0)
    page = dec_1228(closed_form(DEC_P2P3))
    page = edit(page, row17, row17 + "\n" + row17.replace("Mount Hope Bay (Area 17)", "Upper Bay (Area 1B)"))
    out, meta = D.build(page, READ_1229, recs)
    assert meta["unread"] == [] and meta["lifted_this_read"] == 0
    b = by_codes(out)[("1B",)]
    assert b["source_record_id"] == notice_of(recs)[("1B",)]["source_record_id"] and b["status"] == "advisory_active"
    assert b["raw"]["notice_updates"] == notice_of(recs)[("1B",)]["raw"]["notice_updates"]
    assert b["raw"]["start_basis"] == D.NOTICE_START_BASIS and b["raw"]["notice_close_text"] == "SUNRISE on 12/25/2026"


def test_a_table_closure_carried_by_the_notice_keeps_no_first_read_of_the_notice_it_did_not_have():
    first, _ = D.build(DEC, DEC_READ, [])
    # DEM's table without the Mount Hope Bay row and a new Updated date, and the notice naming Mount Hope Bay area 17
    # (DEM's words moved): the table's record continues under the notice, then under the form of 2026-12-28
    moved = edit(DEC_P1_1B, "<li>Upper Bay area 1B</li>", "<li>Upper Bay area 1B</li>\n<li>Mount Hope Bay area 17</li>")
    will = drop_row(dec_1228(DEC_P2P3, moved), "Mount Hope Bay (Area 17)")
    mid, m1 = D.build(will, READ_1228, first)
    r17 = by_codes(mid)[("17",)]
    assert m1["unread"] == [] and r17["raw"]["listed_by"] == "notice"
    assert r17["started_at"] == by_codes(first)[("17",)]["started_at"] and r17["raw"]["start_basis"] == D.START_BASIS
    assert r17["source_record_id"] == by_codes(first)[("17",)]["source_record_id"]
    out, m2 = D.build(drop_row(dec_1228(closed_form(DEC_P2P3), closed_form(moved)), "Mount Hope Bay (Area 17)"),
                      READ_1229, mid)
    r = by_codes(out)[("17",)]
    assert m2["unread"] == [] and r["source_record_id"] == r17["source_record_id"]
    assert r["raw"]["notice_updates"][0]["seen_at"] is None and r["raw"]["notice_updates"][1]["seen_at"] == READ_1229


@pytest.mark.parametrize("para, reason", [
    # DEM's two forms in one paragraph, and two scheduled reopenings (DEM's words moved together)
    ("The following areas will CLOSE at SUNRISE on 12/25/2026 and are CLOSED and are scheduled to reopen at sunrise on "
     "1/4/2027:", "a paragraph of DEM's notice with more than one closing or scheduled reopening"),
    ("The following areas are CLOSED and are scheduled to reopen at sunrise on 1/4/2027 and are scheduled to reopen at "
     "sunrise on 1/1/2027:", "a paragraph of DEM's notice with more than one closing or scheduled reopening"),
    # the reopening day cut
    ("The following areas are CLOSED and are scheduled to reopen at sunrise:",
     "a paragraph of DEM's notice without its reopening day"),
    # one closing and no scheduled reopening ("until further notice" invented)
    ("The following areas will CLOSE at SUNRISE on 12/30/2026 until further notice:",
     "a paragraph of DEM's notice without its closing and reopening days"),
])
def test_a_closed_form_paragraph_not_whole_is_not_taken(para, reason):
    first, _ = D.build(DEC, DEC_READ, [])
    part = edit(closed_form(DEC_P1_1B), DEC_28_PARA, para)
    recs, meta = D.build(dec_1228(closed_form(DEC_P2P3), part), READ_1228, first)
    assert [u["reason"] for u in meta["unread"]] == [reason]
    assert meta["unread"][0]["text"].startswith(para) and meta["lifted_this_read"] == 0
    assert notice_of(recs)[("1B",)]["raw"]["_held_unread"]


@pytest.mark.parametrize("form", [lambda p: p, closed_form])
def test_another_sentence_about_reopening_beside_the_schedule_is_part_of_the_paragraph(form):
    first, _ = D.build(DEC, DEC_READ, [])
    para = DEC_25_PARA if form is not closed_form else DEC_28_PARA
    part = edit(form(DEC_P1_1B), para, para + " Reopening depends on sampling.")      # invented sentence
    recs, meta = D.build(dec_1228(closed_form(DEC_P2P3), part), READ_1228, first)
    assert meta["unread"] == [] and notice_of(recs)[("1B",)]["raw"]["notice_paragraph"].endswith("on sampling.")


def test_parse_takes_the_closed_form_and_checks_its_day_against_the_start():
    parsed = D.parse(DEC_1228, READ_1228)
    assert len(parsed["notice"]["areas"]) == 8 and parsed["unread"] == []
    assert {a["form"] for a in parsed["notice"]["areas"]} == {"closed"}
    assert {a["close_day"] for a in parsed["notice"]["areas"]} == {None}
    later = D.parse(DEC_1228, READ_1228, {"areas-1b": "2027-01-05"})                 # a start after the reopening
    assert [u["reason"] for u in later["unread"]] == ["a reopening day of DEM's notice before the closure's start"]
    assert len(later["notice"]["areas"]) == 7


# DEM's notice of 2027-01-01 (the runner's read at 22:15:57Z, its words kept in that read's unread entry): one part,
# "In addition to the conditional closures listed below, the following areas are CLOSED due to excess rain on
# 12/24/2026 and are scheduled to reopen at sunrise on 1/4/2027:" with Upper Bay area 1B, the rain totals line of that
# read, and the table updated 1/1/2027 with its six rows CLOSED, SUNRISE 1/5. An edited copy of the page of 2026-12-26
# in DEM's words of that read. ri_dem_shellfish_2027-01-01_records.json: the 20 records the runner saved at that read,
# as the runner wrote them.
JAN_1_PARA = ("In addition to the conditional closures listed below, the following areas are CLOSED due to excess rain "
              "on 12/24/2026 and are scheduled to reopen at sunrise on 1/4/2027:")
JAN_1_RAIN = 'Closure rain totals: TF Green Airport = 1.31.", Taunton = 1.31", Westerly = 1.60"'
READ_0101, READ_0102 = "2027-01-01T22:15:57Z", "2027-01-02T15:00:00Z"
RUNNER_0101 = json.loads((FIX / "ri_dem_shellfish_2027-01-01_records.json").read_text())
NOTICE_SEVEN = {("3",), ("9",), ("10PJ",), ("10PP",), ("11NG",), ("11Q",), ("11W",)}


def jan_1(para=JAN_1_PARA, items="<li>Upper Bay area 1B</li>\n"):
    page = edit(with_notice(f"<p>{para}</p>\n<ul>\n{items}</ul>\n"), "Updated 12/25/2026", "Updated 1/1/2027")
    page = edit(page, re.search(r"Closure rain totals:[^<]*", page).group(0), JAN_1_RAIN)
    return re.sub(r"SUNRISE 1/[14]</h5>", "SUNRISE 1/5</h5>", page)


JAN_1 = jan_1()


def test_the_runners_read_of_january_1_takes_dems_third_form(run_dem):
    prev = RUNNER_0101["records"]
    assert RUNNER_0101["fetched_at"] == READ_0101 and len(prev) == 20
    assert sum(1 for r in prev if r["status"] == "advisory_active") == 14
    recs, meta = D.build(JAN_1, READ_0102, prev)
    assert meta["unread"] == [] and meta["opened"] == 0 and meta["held_unread"] == 0
    assert meta["lifted_this_read"] == 7 and meta["advisory_active"] == 7 and meta["closed"] == 6
    assert meta["notice_areas"] == ["1B"] and meta["notice_records"] == 1
    was = {r["source_record_id"]: r for r in prev}
    assert set(was) == {r["source_record_id"] for r in recs}
    n = notice_of(recs)
    b, pb = n[("1B",)], notice_of(prev)[("1B",)]
    assert b["source_record_id"] == pb["source_record_id"] and b["status"] == "advisory_active"
    assert (b["started_at"], b["time_precision"], b["ended_at"]) == ("2026-12-25T00:00:00-05:00", "day", None)
    assert b["raw"]["start_basis"] == D.NOTICE_START_BASIS
    assert b["raw"]["notice_close_text"] == "SUNRISE on 12/25/2026"
    assert b["raw"]["scheduled_reopen"]["text"] == "sunrise on 1/4/2027" and b["raw"]["scheduled_reopen"]["at"] == "2027-01-04"
    assert b["raw"]["notice_paragraph"] == JAN_1_PARA and b["raw"]["notice_item"] == "Upper Bay area 1B"
    assert b["raw"]["notice_cause_text"] == "excess rain on 12/24/2026" and b["raw"]["reason"] == "excess rain"
    assert "_held_unread" not in b["raw"] and b["raw"]["table_updated"] == "2027-01-01"
    assert b["raw"]["notice_updates"][:2] == pb["raw"]["notice_updates"]
    assert b["raw"]["notice_updates"][2] == {"updated": "2027-01-01", "paragraph": JAN_1_PARA,
                                             "item": "Upper Bay area 1B", "scheduled_reopen": "sunrise on 1/4/2027",
                                             "cause": "excess rain on 12/24/2026", "seen_at": READ_0102}
    assert b["advice_text"] == ("Shellfish harvest closure (Rhode Island DEM's emergency closure notice, for excess "
                                "rain): Upper Bay area 1B. DEM's notice gave the closing as sunrise on 12/25/2026 and "
                                "now gives the reopening as sunrise on 1/4/2027 (DEM's schedule, not a confirmed "
                                "reopening). DEM's page updated 2027-01-01.")
    # the seven areas DEM's notice no longer names end at this read; their starts stay
    ended = {k: r for k, r in n.items() if r["status"] == "advisory_lifted"}
    assert set(ended) == NOTICE_SEVEN
    for k, r in ended.items():
        assert r["ended_at"] == READ_0102 and r["raw"]["end_seen_as"] == "no longer named in DEM's notice"
        assert r["started_at"] == was[r["source_record_id"]]["started_at"] == "2026-12-25T00:00:00-05:00"
    # the table's six, as the table gives them; the six ended on Dec. 4 stay as they were
    same = ("source_record_id", "event_id", "started_at", "ended_at", "status", "time_precision", "waterbody_text",
            "water_slugs", "lat", "lon")
    table = [r for r in recs if r["raw"].get("listed_by") != "notice"]
    assert len(table) == 12
    for r in table:
        p = was[r["source_record_id"]]
        assert {k: r[k] for k in same} == {k: p[k] for k in same}, r["source_record_id"]
        if r["status"] == "advisory_active":
            assert r["raw"]["scheduled_reopen"] == p["raw"]["scheduled_reopen"]
            assert r["raw"]["table_updates"] == p["raw"]["table_updates"] and "_held_unread" not in r["raw"]
        else:
            assert r == p
    assert sum(1 for r in table if r["status"] == "advisory_active") == 6
    # the run reads it whole: health back, no barrier
    (D.EVENTS_DIR / f"{D.SOURCE_ID}.json").write_text(json.dumps({"records": prev, "meta": {}}))
    code, doc = run_dem(JAN_1, READ_0102)
    assert code == 0 and doc["ok"] is True and doc["meta"]["unread"] == [] and not doc["meta"].get("barriers")
    # a second read of the same page changes nothing and keeps every id
    again, m2 = D.build(JAN_1, "2027-01-02T16:00:00Z", recs)
    assert m2["unread"] == [] and m2["lifted_this_read"] == 0 and m2["opened"] == 0
    assert {r["event_id"]: r["status"] for r in again} == {r["event_id"]: r["status"] for r in recs}
    b2 = notice_of(again)[("1B",)]
    assert b2["raw"]["notice_updates"] == b["raw"]["notice_updates"] and b2["started_at"] == b["started_at"]


def test_the_cause_day_is_never_a_closing_day():
    parsed = D.parse(JAN_1, READ_0102)
    assert parsed["unread"] == [] and len(parsed["notice"]["areas"]) == 1
    a = parsed["notice"]["areas"][0]
    assert (a["form"], a["close_day"], a["close_text"]) == ("closed", None, None)
    assert (a["cause_text"], a["cause_day"]) == ("excess rain on 12/24/2026", "2026-12-24")
    assert a["paragraph"] == JAN_1_PARA


def test_an_area_no_open_record_holds_starts_at_our_first_read():
    recs, meta = D.build(JAN_1, READ_0102, [])
    assert meta["unread"] == [] and meta["notice_records"] == 1
    b = notice_of(recs)[("1B",)]
    assert (b["started_at"], b["time_precision"], b["raw"]["start_basis"]) == (READ_0102, "poll", FIRST_READ)
    assert b["raw"]["notice_close_text"] is None and b["raw"]["notice_cause_text"] == "excess rain on 12/24/2026"
    assert b["source_record_id"].endswith(":20270102T150000Z") and "notice_updates" not in b["raw"]
    assert "gave the closing" not in b["advice_text"] and "12/24/2026" not in b["advice_text"]


@pytest.mark.parametrize("para, reason", [
    # the cause day after the day of the read (DEM's 12/24/2026 moved to 1/3/2027)
    (JAN_1_PARA.replace("12/24/2026", "1/3/2027"), "a day of DEM's notice after the read"),
    # a cause with digits or punctuation (invented words)
    (JAN_1_PARA.replace("excess rain", "2 inches of rain"), "a paragraph of DEM's notice whose cause the reader cannot take"),
    (JAN_1_PARA.replace("excess rain", "excess rain, runoff"),
     "a paragraph of DEM's notice whose cause the reader cannot take"),
    # a cause with the word "and" (invented words)
    (JAN_1_PARA.replace("excess rain", "excess rain and runoff"),
     "a paragraph of DEM's notice whose cause the reader cannot take"),
    (JAN_1_PARA.replace("excess rain", "excess rain AND runoff"),
     "a paragraph of DEM's notice whose cause the reader cannot take"),
    # a cause day that is no date
    (JAN_1_PARA.replace("12/24/2026", "13/45/2026"), "a paragraph of DEM's notice whose cause the reader cannot take"),
    # two closings in the one paragraph
    (JAN_1_PARA.replace("are scheduled", "are CLOSED and are scheduled"),
     "a paragraph of DEM's notice with more than one closing or scheduled reopening"),
])
def test_a_third_form_paragraph_not_whole_is_unread_and_ends_nothing(para, reason):
    prev = RUNNER_0101["records"]
    recs, meta = D.build(jan_1(para), READ_0102, prev)
    assert [u["reason"] for u in meta["unread"]] == [reason]
    assert meta["unread"][0]["text"] == f"{para} Upper Bay area 1B"
    assert meta["lifted_this_read"] == 0 and not [r for r in recs if r["status"] == "advisory_lifted"
                                                  and r["raw"].get("listed_by") == "notice"]
    b = notice_of(recs)[("1B",)]
    assert b["raw"]["_held_unread"] and b["raw"]["notice_paragraph"] == DEC_28_PARA
    assert "notice_cause_text" not in b["raw"]
