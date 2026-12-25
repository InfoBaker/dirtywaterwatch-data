"""The California Water Boards' enforcement actions at dairies and other animal facilities whose description states a
discharge, spill or overflow (ingest/ca_swrcb_enforcement_animal.py), as farm waste releases.
fixtures/ca_swrcb_enforcement_animal/page.json is data.ca.gov's datastore_search_sql answer for the reader's page
(resource 64f25cad-2e10-4a66-8368-79293f56c2f1, 2026-12-24), cut to 61 of its 4,836 rows, every column as served;
resource.json is the resource's resource_show answer of the same day. They hold no telephone number or e-mail address.
Run from pipeline/: python -m pytest tests/test_ca_swrcb_enforcement_animal.py -q
"""
from __future__ import annotations

import copy
import json
import math
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import ca_swrcb_enforcement_animal as M  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ca_swrcb_enforcement_animal"
ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-24T08:00:00Z"
PAGE = json.loads((FIX / "page.json").read_text(encoding="utf-8"))
RESOURCE = json.loads((FIX / "resource.json").read_text(encoding="utf-8"))
ROWS = PAGE["result"]["records"]
BY_EID = {r[M.EID]: r for r in ROWS}
SELECTED = {"229915", "436928", "417236", "371213", "315617", "240322", "409182", "430090", "385535", "253936",
            "245014", "466216", "464769", "408231", "381299", "428274", "437576", "412046", "344309", "245758",
            "391954", "314590", "315605", "323736", "435522", "395883", "243075", "344331", "317738", "317739",
            "351195", "395860", "381336", "417231", "237852", "237854", "395933"}


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(M, "http_get", refuse)
    monkeypatch.setattr(M.time, "sleep", lambda s: None)


def write(path: Path, obj) -> Path:
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def run(tmp_path, rows=None, at=AT, state=None):
    out = tmp_path / "out.json"
    answer = copy.deepcopy(PAGE)
    if rows is not None:
        answer["result"]["records"] = rows
    argv = ["--at", at, "--state", str(state or tmp_path / "state.json"), "--out", str(out),
            "--rows", str(write(tmp_path / "rows.json", answer)),
            "--resource", str(write(tmp_path / "resource.json", RESOURCE))]
    rc = M.main(argv)
    return rc, json.loads(out.read_text())


@pytest.fixture(scope="module")
def first(tmp_path_factory):
    rc, d = run(tmp_path_factory.mktemp("first"))
    assert rc == 0 and d["ok"] is True
    return {r["source_record_id"]: r for r in d["records"]}, d


def row_with(text: str, **cells) -> dict:
    r = copy.deepcopy(BY_EID["229915"])
    r.update({"DESCRIPTION": text, **cells})
    return r


# ---------------------------------------------------------------- selection, both ways

@pytest.mark.parametrize("text", [
    "Discharge of manure wastewater to surface waters.",                                          # 229915
    "Staff observed wastewater from the dairy discharging to Black Rascal Creek",                 # 436928
    "NOV issued for an unpermitted manure wastewater discharge from the dairy into Black Rascal Creek on 19 October 2017.",
    "NOV for violation observed during inspection on 9/21/2006: w/w discharged directly and continously into pasture land",
    "CAO is issued requiring Discharger to cleanup and abate the effects of the discharge of waste from the Reeve Road "
    "Heifer Ranch.",                                                                             # an order names it
    "Order requires the immediate cessation of discharge from the dairy's primary wastewater storage lagoon to the "
    "adjacent land (Keith Moss Dairy).",                                                         # 453950
    "Violation of Order R5-2013-0122, Prohibition A. 10, which states:  The discharge of wastewater to surface waters "
    "from cropland is prohibited.",                                                              # 430090: violated
    "NOV issued for no drain for silage leachate, discharge of dairy wastewater into a pit",     # the "no" is the drain's
    "NOV 08/12/2026 for Silva, Manuel - Manuel & Maria Silva Dairy RE: Animal burning, weeds and manure overflow",
    "NOV issued for the following: 3) wastewater actively being discharged to an adjacent almond orchard",
    "Manure remove from the storage was spread on adjacent cropland and in a settling basin overflowed to the cropland.",
    "NOV issued for discharging wastewater to a pond prior to written authorization.",           # "prior" after the word
])
def test_a_text_that_states_a_discharge_spill_or_overflow_is_selected(text):
    r = M.read_text(text)
    assert r["class"] == M.SELECTED and r["statements"]


@pytest.mark.parametrize("text,cls", [
    ("Failure to submit Annual Report of Animal Waste Discharge.", "names_only"),
    ("Discharger failed to submit requested information by original due date of 5 October 2001.", "names_only"),
    ("Second request for the Report of Waste Discharge under the Waste Discharge Requirements.", "names_only"),
    ("Mr. Ameye provided that one of the wastewater retention pond overflow pipes recently plugged.", "names_only"),
    ("Discharge has agreed to implement mitigating action.", "names_only"),                    # 253154, for Discharger
    ("The records included lab results (including: manure, soil, tail water discharges, ect..) and a signed NMP.",
     "names_only"),                                                                              # 395984: a kind of record
    ("Discharge Point 002 Characterization Study not submitted.", "names_only"),
    ("During the monitoring period June 2010 the discharge violated the minimum pH effluent limitation contained in "
     "the WDRs.", "effluent_limits"),                                                            # 375871
    ("Alpers discharges water into the Owens River subject to numeric effluent limitations.", "effluent_limits"),
    ("Discharge of sub-surface ag drainage water to the Crescent Bypass (Kings River) exceeded the Basin Plan limit of "
     "1,000 umhos/cm.", "effluent_limits"),                                                      # 237490
    ("The discharge of wastewater to surface waters from cropland is prohibited. Any person who violates WDRs or a "
     "provision of the California Water Code is subject to civil liability of up to $5,000 per day of violation, or "
     "when the violation involves the discharge of pollutants, up to $10 per gallon discharged.", "condition_quoted"),
    ("Mr. Example (Discharger), owns the Dairy and is required to manage the discharge of waste and wastewater at the "
     "Dairy in compliance with the requirements contained in Order No. R9-2008-0130.", "condition_quoted"),
    ("Discharging with expired permit.", "operation_terms"),
    ("Increase discharge by 20% since submitting RWD in 10/98, no new RWD submitted.", "operation_terms"),
    ("Failure to submit RWD prior to initiating a discharge of waste to land", "operation_terms"),
    ("Submit plan to protect Riverside Ditch from discharges of manured stormwater.", "prevention"),
    ("SEL requests discharger to review management procedures and facilities and construct, maintain, and operate in "
     "order to prevent discharges.", "prevention"),
    ("REMOVE OR RELOCATE MOBILE HOME TO ALLOW FOR LEGAL DISCHARGE OF SOLID AND LIQUID WASTE.", "hypothetical"),
    ("Threatened off-site discharge of silage leachate.", "potential_or_threat"),
    ("Notice of Violation for threatening discharge of dairy wastes to Melga Canal.", "potential_or_threat"),
    ("(1) Select corrals can discharge off-property to major surface water.", "potential_or_threat"),
    ("NOV issued due to potential discharge of wastewater to groundwater.", "potential_or_threat"),
    ("(7) wastewater from the lagoon appears to have been discharged onto cropland", "potential_or_threat"),
    ("Pond # 2 inoperable due to holes in berm permitting discharges.", "potential_or_threat"),
    ("Some improvement, no documented discharges, not a significant violation.", "denial"),
    ("No discharge was observed during the inspection.", "denial"),
    ("Monitoring program requires measurement and reporting of amount and location of w/w discharge to application "
     "fields.", "reports_and_records"),
    ("Failure to report monitor tailwater/wastewater discharged from cropland.", "reports_and_records"),
])
def test_a_text_that_states_no_discharge_is_left_out_by_its_reason(text, cls):
    assert M.read_text(text)["class"] == cls


def test_the_board_s_control_board_name_is_no_prevention():
    t = ("On 14 November 2017, Regional Water Quality Control Board staff observed that wastewater from a dairy was "
         "discharged into the Modesto Irrigation Main Drain that drains into Miller Lake.")
    assert M.read_text(t)["class"] == M.SELECTED


def test_a_withdrawn_action_and_a_rescinded_violation_are_left_out_and_a_notice_closed_after_compliance_is_not():
    cls, _ = M.action_class(BY_EID["433386"])                 # ENF ACTION STATUS Withdrawn
    assert cls == "withdrawn"
    cls, _ = M.action_class(BY_EID["438309"])                 # "NOV and violation rescinded based on letter ..."
    assert cls == "withdrawn"
    closed = row_with("The Discharger has complied with the NOV requirements and therefore no further action is "
                      "required. NOV is rescinded effective 10/28/2014. Off-property discharge of wastewater.")
    assert M.action_class(closed)[0] == M.SELECTED


def test_the_date_decides_before_the_text():
    assert M.action_class(BY_EID["223427"])[0] == "before_2000"        # 1989, "MANURE DISCHARGES TO LOS BANOS CREEK"
    assert M.action_class(BY_EID["374595"])[0] == "no_date"
    assert M.action_class(row_with("Off property discharge of manure wastewater", **{M.DATE: "12/31/1999"}))[0] \
        == "before_2000"
    assert M.action_class(row_with("Off property discharge of manure wastewater", **{M.DATE: "01/01/2000"}))[0] \
        == M.SELECTED


def test_the_title_is_read_where_the_description_is_empty():
    r = row_with(math.nan, TITLE="NOV for discharge of manure wastewater into Example Creek")
    assert M.text_of(r) == ("NOV for discharge of manure wastewater into Example Creek", "title")
    assert M.action_class(r)[0] == M.SELECTED
    r = row_with("NaN", TITLE="NOV for Example Dairy")
    assert M.text_of(r)[1] == "title" and not M.candidate(r)


# ---------------------------------------------------------------- the fixture's records

def test_the_selected_actions_are_the_records_and_the_rest_are_counted_by_reason(first):
    recs, d = first
    assert set(recs) == SELECTED
    assert d["meta"]["left_out"]["by_class"] == {
        "no_date": 1, "before_2000": 1, "withdrawn": 2, "names_only": 4, "effluent_limits": 2, "condition_quoted": 3,
        "operation_terms": 2, "prevention": 1, "hypothetical": 0, "potential_or_threat": 2, "denial": 0,
        "reports_and_records": 1, "no_release_off_containment": 2, "complaint_not_confirmed": 2}
    assert d["meta"]["read_counts"]["candidates"] == 60 and d["meta"]["read_counts"]["not_candidates"] == 1
    assert all(r["event_type"] == "farm_release" and r["status"] == "unknown" and r["ended_at"] is None
               and r["farm"]["record_kind"] == "agency_record" for r in recs.values())


def test_the_action_s_date_is_its_publication_and_a_stated_date_of_the_release_its_start(first):
    recs, _ = first
    r = recs["417236"]
    assert r["published_at"] == "2017-11-30T00:00:00-08:00" and r["time_precision"] == "day"
    assert r["started_at"] == "2017-10-19T00:00:00-07:00" and r["raw"]["started_basis"] == "occurred"
    assert "on 19 October 2017" in r["raw"]["started_words"] and r["reported_at"] is None
    assert recs["371213"]["started_at"].startswith("2009-06-24") and recs["371213"]["raw"]["started_basis"] == "observed"
    assert recs["315617"]["started_at"].startswith("2006-09-21") and recs["315617"]["raw"]["started_basis"] == "observed"
    assert recs["240322"]["started_at"].startswith("2000-12-12")          # "OBSERVED ON 12/12/00, 12/14/00 AND 1/11/01"
    assert recs["428274"]["started_at"] == "2018-12-13T00:00:00-08:00"       # "On 13 December 2018, wastewater was observed
    assert recs["428274"]["raw"]["started_basis"] == "observed"             # draining ... into Lone Tree Drain"
    assert recs["229915"]["started_at"] is None and recs["229915"]["published_at"] == "2000-03-01T00:00:00-08:00"
    assert recs["229915"]["raw"]["time_note"] == M.TIME_NOTE


def test_no_start_from_a_date_of_another_act_or_after_the_action():
    s = ["NOV issued on 3/1/2020 for discharge of wastewater into Example Creek."]
    assert M.start_of(s, "2020-03-01") is None
    s = ["Discharge of wastewater into Example Creek on 19 October 2017."]
    assert M.start_of(s, "2017-10-01") is None and M.start_of(s, "2017-11-30")["day"] == "2017-10-19"
    s = ["On 21 March 2019, Regional Board staff observed manure discharged on cropland."]
    assert M.start_of(s, "2019-04-19") == {"day": "2019-03-21", "basis": "observed", "words": s[0]}
    s = ["From complaint inspection conducted on 6 February 2018, for unauthorized discharge of wastewater."]
    assert M.start_of(s, "2018-02-28") is None


def test_the_record_quotes_the_board_s_words_and_carries_the_numbers_for_ties(first):
    recs, _ = first
    r = recs["436928"]
    assert r["raw"]["record_kind_basis"] == ('the board\'s description states: "Staff observed wastewater from the '
                                             'dairy discharging to Black Rascal Creek"')
    assert r["raw"]["facility_id"].isdigit() and r["raw"]["facility_id"] == str(BY_EID["436928"]["FACILITY ID"])
    raw = recs["417236"]["raw"]
    for k in ("eid", "facility_id", "wdid", "reg_measure_id", "reg_measure_type", "region", "action_type",
              "effective_date", "county", "county_as_written", "address"):
        assert k in raw
    assert raw["county"].endswith(" County") and raw["state"] == "CA"
    assert raw["facility_report_url"] == M.FACILITY_PAGE + raw["facility_id"]
    assert recs["417236"]["source_url"].startswith(M.ROW_URL + "?resource_id=" + M.RESOURCE)
    assert "417236" in recs["417236"]["source_url"]


def test_water_reached_by_the_shared_rules_and_the_water_named_where_the_waste_went(first):
    recs, _ = first
    assert recs["436928"]["farm"]["water_reached"] == "yes" and recs["436928"]["waterbody_text"] == "Black Rascal Creek"
    assert recs["253936"]["farm"]["water_reached"] == "yes" and recs["253936"]["waterbody_text"] == "White River"
    # the Board's notice of violation: "Discharge of manure wastewater to surface waters." (the shared rules read the
    # noun "discharge"); a water with no name
    assert recs["229915"]["farm"]["water_reached"] == "yes" and recs["229915"]["waterbody_text"] is None
    assert recs["245014"]["waterbody_text"] == "Tule River"               # "into south branch of Tule River"
    assert recs["417236"]["waterbody_text"] == "Black Rascal Creek"
    assert recs["381299"]["waterbody_text"] is None                       # "to groundwater of the Mojave River"
    assert recs["229915"]["raw"]["reached_water"] is True and recs["436928"]["raw"]["reached_water"] is True
    # a rule's words and a drain's course are no release reaching a water
    assert recs["430090"]["farm"]["water_reached"] == "not stated"
    # a named drain is a water ("corral runoff entering Palmer Drain, which flows to Dry Creek ..."): yes, Palmer Drain
    assert recs["391954"]["farm"]["water_reached"] == "yes" and recs["391954"]["waterbody_text"] == "Palmer Drain"
    assert all(r["farm"]["water_reached"] != "no" for r in recs.values())


def test_the_material_the_animal_the_quantity_and_the_point(first):
    recs, _ = first
    assert recs["229915"]["material"] == "manure wastewater" == recs["229915"]["farm"]["material_as_written"]
    r = recs["409182"]
    assert r["farm"]["quantity_as_written"] == "129,048 gallons" and r["volume_gal"] == 129048
    assert r["farm"]["material_as_written"] == "dairy wastewater" and r["farm"]["animal"] == "cattle"
    assert recs["466216"]["farm"]["animal"] == "cattle" and "Dairy" in recs["466216"]["farm"]["animal_basis"]
    assert recs["240322"]["lat"] is None and recs["240322"]["coord_source"] is None    # no point in the row
    r = recs["436928"]
    assert r["coord_source"] == "source" and 32 < r["lat"] < 42.1 and -124.6 < r["lon"] < -114
    assert r["raw"]["place_basis"] == M.PLACE_BASIS


def test_a_point_outside_california_at_zero_or_empty_is_none():
    assert M.point_of({"PLACE LATITUDE": "0", "PLACE LONGITUDE": 0.0}) == (None, None)
    assert M.point_of({"PLACE LATITUDE": "45.5", "PLACE LONGITUDE": -122.6}) == (None, None)
    assert M.point_of({"PLACE LATITUDE": "NaN", "PLACE LONGITUDE": math.nan}) == (None, None)
    assert M.point_of({"PLACE LATITUDE": "36.80975", "PLACE LONGITUDE": -121.76101}) == (36.80975, -121.76101)


def test_the_regional_board_is_the_authority():
    assert M.authority_of({"REGION": "5F"}) == ("California Regional Water Quality Control Board, Central Valley Region "
                                                "(an enforcement action)")
    assert M.authority_of({"REGION": "NaN"}) == M.STATE_BOARD


def test_materials_quantities_and_destinations_by_fixed_words():
    assert M.materials(["Dairy waste discharged from wastewater pond to fallow field"]) == ["Dairy waste"]
    assert M.materials(["Portable pump discharging stormwater runoff from corral area into Modoc Irrigation ditch"]) \
        == ["stormwater runoff"]
    assert M.materials(["NOV issued for the off-property discharge"]) == []
    assert M.quantity(["The discharging rate was approximately 100 gal/min"]) == (None, None)
    assert M.quantity(["unauthorized discharge of 129,048 gallons of dairy wastewater"]) == ("129,048 gallons", 129048)
    assert M.destination_waters(["discharge of dairy wastewater into south branch of Tule River"]) == ("Tule River", [])
    assert M.destination_waters(["Discharging nitrate to groundwaters of the Mojave River"]) == (None, [])
    assert M.destination_waters(["evidence that wastewater has been discharged from facility into adjacent surface "
                                 "water feature (White River)"]) == ("White River", [])
    assert M.destination_waters(["corral runoff entering Palmer Drain, which flows to Dry Creek and then into the "
                                 "Tuolumne River"]) == (None, ["Dry Creek", "Tuolumne River"])


# ---------------------------------------------------------------- saved state

def test_a_second_read_neither_duplicates_nor_loses_and_a_row_gone_keeps_its_record(tmp_path):
    rc, d = run(tmp_path)
    assert rc == 0 and len(d["records"]) == len(SELECTED)
    rows = [r for r in ROWS if r[M.EID] != "436928"] + [copy.deepcopy(BY_EID["226997"])]   # one gone, one new
    rows[-1][M.EID] = "999999"
    rc, d = run(tmp_path, rows=rows, at="2026-12-31T08:00:00Z")
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert rc == 0 and set(recs) == SELECTED
    assert recs["436928"]["raw"]["no_longer_listed_since"] == "2026-12-31"
    assert recs["436928"]["raw"]["last_seen_in_source"] == "2026-12-24"
    assert d["meta"]["not_listed"] == ["436928"]


def test_a_description_a_later_read_gives_empty_keeps_the_saved_one(tmp_path):
    run(tmp_path)
    rows = copy.deepcopy(ROWS)
    for r in rows:
        if r[M.EID] == "229915":
            r["DESCRIPTION"] = "NaN"
    rc, d = run(tmp_path, rows=rows, at="2026-12-31T08:00:00Z")
    r = next(x for x in d["records"] if x["source_record_id"] == "229915")
    assert r["raw"]["description"] == "Discharge of manure wastewater to surface waters."
    assert r["raw"]["cells_from_an_earlier_read"] == {"DESCRIPTION": "2026-12-24"}


def test_a_short_read_keeps_the_saved_records(tmp_path):
    run(tmp_path)
    rc, d = run(tmp_path, rows=ROWS[:20], at="2026-12-31T08:00:00Z")
    assert d["ok"] is False and "short read" in d["error"] and len(d["records"]) == len(SELECTED)


@pytest.mark.parametrize("change,words", [
    (lambda rows: rows.append(copy.deepcopy(rows[0])), "repeats"),
    (lambda rows: rows[3].pop("DESCRIPTION"), "lacks a column"),
    (lambda rows: rows[3].update({M.EID: "12a"}), "not a whole number"),
])
def test_a_re_laid_out_read_is_refused_and_keeps_the_saved_records(tmp_path, change, words):
    run(tmp_path)
    rows = copy.deepcopy(ROWS)
    change(rows)
    rc, d = run(tmp_path, rows=rows, at="2026-12-31T08:00:00Z")
    assert d["ok"] is False and words in d["error"] and len(d["records"]) == len(SELECTED)


# ---------------------------------------------------------------- the network

class Resp:
    def __init__(self, body: bytes, status=200, headers=None, redirect=False):
        self.body, self.status_code, self.headers, self.is_redirect = body, status, headers or {}, redirect

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        pass


class Host:
    """data.ca.gov's answers to the reader's requests, each one recorded."""

    def __init__(self, monkeypatch, rows=None, resource=None, count=None, fail=None, truncated=False):
        self.rows = ROWS if rows is None else rows
        self.resource = RESOURCE if resource is None else resource
        self.count, self.fail, self.truncated, self.seen = count, fail, truncated, []

        def get(url, *, params=None, **kw):
            assert kw.get("stream") is True and kw.get("allow_redirects") is False and kw.get("request_budget")
            assert kw.get("source_id") == M.SOURCE_ID
            sql = (params or {}).get("sql", "")
            what = "resource" if url == M.RESOURCE_URL else "count" if "count(*)" in sql else "page"
            assert url in (M.RESOURCE_URL, M.SQL_URL)
            if what != "resource":
                assert M.SQL_WHERE in sql and f'"{M.RESOURCE}"' in sql
            self.seen.append(what)
            if self.fail == what:
                raise requests.ConnectionError("Max retries exceeded with url: /api?sql=secret (Caused by x)")
            if what == "resource":
                return Resp(json.dumps(self.resource).encode())
            if what == "count":
                n = self.count if self.count is not None else len(self.rows)
                return Resp(json.dumps({"success": True, "result": {"records": [{"n": n}]}}).encode())
            offset = int(sql.rsplit("OFFSET", 1)[1])
            result = {"records": self.rows[offset:offset + M.PAGE]}
            if self.truncated:
                result["records_truncated"] = True
            return Resp(json.dumps({"success": True, "result": result}).encode())
        monkeypatch.setattr(M, "http_get", get)


def live(tmp_path, at=AT, clock=None):
    out = tmp_path / "out.json"
    kw = {"clock": clock} if clock else {}
    rc = M.main(["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(out)], **kw)
    return rc, json.loads(out.read_text())


def test_a_run_reads_the_resource_then_the_count_and_the_pages_and_a_later_one_only_when_it_changes(
        tmp_path, monkeypatch):
    h = Host(monkeypatch)
    rc, d = live(tmp_path)
    assert rc == 0 and h.seen == ["resource", "count", "page"] and d["meta"]["requests"] == 3
    assert len(d["records"]) == len(SELECTED)
    rc, d = live(tmp_path, "2026-12-24T20:00:00Z")          # within CHECK_H: no request
    assert h.seen == ["resource", "count", "page"] and d["meta"]["requests"] == 0 and len(d["records"]) == len(SELECTED)
    rc, d = live(tmp_path, "2026-12-25T06:00:00Z")          # due, unchanged: the description only
    assert h.seen[3:] == ["resource"] and d["meta"]["resource"]["note"].startswith("unchanged")
    h.resource = {**RESOURCE, "result": {**RESOURCE["result"], "metadata_modified": "2026-12-29T20:09:27.434375"}}
    rc, d = live(tmp_path, "2026-12-30T06:00:00Z")
    assert h.seen[4:] == ["resource", "count", "page"] and d["ok"] is True


def test_the_pages_follow_the_count(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "PAGE", 10)
    h = Host(monkeypatch)
    rc, d = live(tmp_path)
    assert rc == 0 and h.seen == ["resource", "count"] + ["page"] * 7 and len(d["records"]) == len(SELECTED)


def test_the_run_limit_is_25_minutes_and_a_read_that_passes_it_keeps_the_saved_records(tmp_path, monkeypatch):
    assert M.RUN_WALL_S == 25 * 60
    monkeypatch.setattr(M, "PAGE", 10)
    Host(monkeypatch)
    ticks = iter([0, 0, 10, M.RUN_WALL_S + 1] + [M.RUN_WALL_S + 2] * 10)
    rc, d = live(tmp_path, clock=lambda: next(ticks))
    assert rc == 1 and d["ok"] is False and f"passed {M.RUN_WALL_S} seconds" in d["error"]


def test_the_feed_runs_under_the_makefile_s_default_cap():
    # a first run is three requests, about 7 seconds from the Mac on 2026-12-24 (the whole history in one page), far
    # inside the default cap, so the feed has no cap of its own; a run the cap stops writes nothing and keeps its state
    make = (ROOT / "Makefile").read_text()
    assert "FEED_CAP_S ?= 600" in make and "FEED_CAP_ingest_ca_swrcb_enforcement_animal" not in make


def test_a_count_that_differs_from_the_rows_or_a_truncated_page_is_refused(tmp_path, monkeypatch):
    Host(monkeypatch, count=len(ROWS) + 1)
    rc, d = live(tmp_path)
    assert d["ok"] is False and "61 rows read where the data set states 62" in d["error"]
    Host(monkeypatch, truncated=True)
    (tmp_path / "b").mkdir()
    rc, d = live(tmp_path / "b")
    assert d["ok"] is False and "truncated" in d["error"]


def test_a_count_out_of_bounds_is_refused(tmp_path, monkeypatch):
    Host(monkeypatch, count=M.MAX_ROWS + 1)
    rc, d = live(tmp_path)
    assert d["ok"] is False and "outside 1 to" in d["error"]


def test_a_failed_request_names_no_text_of_the_library_and_keeps_the_saved_records(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    live(tmp_path)
    h.fail = "page"
    h.resource = {**RESOURCE, "result": {**RESOURCE["result"], "metadata_modified": "2026-12-29T20:09:27.434375"}}
    rc, d = live(tmp_path, "2026-12-30T06:00:00Z")
    assert d["ok"] is False and "secret" not in d["error"] and "Max retries" not in d["error"]
    assert len(d["records"]) == len(SELECTED)
    rc, d = live(tmp_path, "2026-12-30T08:00:00Z")          # within CHECK_H: the failure is told, no request
    assert "failed" in d["error"] and h.seen.count("page") == 2


def test_an_unsuccessful_answer_a_missing_modified_time_and_a_redirect_are_refused(tmp_path, monkeypatch):
    Host(monkeypatch, resource={"success": False, "error": {"message": "x"}})
    rc, d = live(tmp_path)
    assert d["ok"] is False and "not a successful result" in d["error"]
    Host(monkeypatch, resource={"success": True, "result": {"id": M.RESOURCE}})
    (tmp_path / "b").mkdir()
    rc, d = live(tmp_path / "b")
    assert d["ok"] is False and "no metadata_modified" in d["error"]

    def redirect(url, **kw):
        return Resp(b"", status=302, redirect=True)
    monkeypatch.setattr(M, "http_get", redirect)
    (tmp_path / "c").mkdir()
    rc, d = live(tmp_path / "c")
    assert d["ok"] is False and "redirect" in d["error"]


def test_an_answer_over_the_size_limit_is_refused_while_it_is_received(tmp_path, monkeypatch):
    Host(monkeypatch)
    monkeypatch.setattr(M, "MAX_BYTES", 2000)
    rc, d = live(tmp_path)
    assert d["ok"] is False and "passed 2000 bytes" in d["error"]


def test_the_request_budget_is_never_passed(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    monkeypatch.setattr(M, "MAX_REQUESTS", 2)
    rc, d = live(tmp_path)
    assert h.seen == ["resource", "count"] and d["ok"] is False and "budget" in d["error"]


# ---------------------------------------------------------------- the registry, the step list, the law, the register

def test_the_source_file_step_list_law_and_register_name_the_reader():
    y = (ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text()
    assert f'id: "{M.SOURCE_ID}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["CA"]' in y
    assert ('name: "California Water Boards enforcement actions that state a release at a dairy or animal '
            'facility"') in y
    assert "whose description (or title), as the board wrote it, states a release of waste" in y
    assert ("a leak from storage, a pipe or a valve, or a flow of waste from storage, into a water, a ditch or a road, "
            "or off the property.") in y
    assert "ca_swrcb_enforcement_animal (the Water Boards' enforcement actions" in (ROOT / "Makefile").read_text()
    law = json.loads((ROOT / "data" / "farm-reporting-law.json").read_text())
    assert law["CA"]["read_by_site"] == [M.SOURCE_ID] and law["CA"]["published"] == "dated_rows"
    assert law["CA"]["barrier"] == "not_posted"
    reg = json.loads((ROOT / "data" / "notice-channels" / "ca.json").read_text())["channels"]
    row = [c for c in reg if M.SOURCE_ID in (c.get("sources") or [])]
    assert [c["id"] for c in row] == ["ca-swrcb-enforcement-actions"] and row[0]["feed_source_id"] == M.SOURCE_ID


def test_our_sentences_say_what_the_record_is_in_the_positive():
    for s in (M.TIME_NOTE, M.RECORD_NOTE, M.PLACE_BASIS):
        assert not any(w in s.lower().split() for w in ("safe", "clean", "never", "not"))


# ---------------------------------------------------------------- the release words beside discharge, spill, overflow

@pytest.mark.parametrize("text", [
    "Staff observed evidence that the lagoon had recently overtopped the eastern embankment.",          # 437576
    "NOV issued due to the following: overtopping wastewater lagoon, no freeboard in wastewater lagoon",
    "NOV issued for the following: 1) Primary wastewater storage lagoon leaking through the east embankment",
    "Leaky valve leaking wastewater into the canal.",
    "Runoff from corrals released into public roadway.",                                                # 228845
    "On 13 December 2018, wastewater was observed draining from fields through an open pipe into Lone Tree Drain.",
    "Calf hutches located on irrigation canal bank so that manure and stormwater runoff drain into canal.",
    "NOV for manure wastewater was flowing off of there property",                                      # 344309
    "stormwater runoff from manured area draining off-site",                                            # 245758
    "Staff also noted evidence that the leachate had flowed off-property.",                             # 382925
    "for violation of corral runoff entering Palmer Drain, which flows to Dry Creek",                   # 391954
    "Manure slurry ran off onto the neighbor's pasture.",
])
def test_a_widened_release_word_that_states_a_release_is_selected(text):
    assert M.read_text(text)["class"] == M.SELECTED


@pytest.mark.parametrize("text,cls", [
    ("Wastewater was discovered in a earthen ditch that drains to an adjacent sensitive area",
     "no_release_off_containment"),                              # 441160: the ditch drains, not the waste
    ("Calf hutches in area where runoff drained to cropland; silage leachate running off to cropland",
     "no_release_off_containment"),                              # 436147: the dairy's own cropland
    ("w/w leaking from cow wash pen/milking parlor through corrals and into area of unculviated ground adjacent to "
     "irrigation canal.", "no_release_off_containment"),        # 314590: the ground beside the canal
    ("Silage leachate flowing off asphalt.", "no_release_off_containment"),
    ("The bond can be released to the operator.", "potential_or_threat"),
    ("Use of and apparent leakage from an unauthrozied wastewater retention pond.", "potential_or_threat"),
    ("Order prohibits cows from entering creek, evidence of noted along creek.", "condition_quoted"),
    ("Cattle were entering the creek.", "no_release_off_containment"),       # an animal enters, never the waste
    ("Corral runoff was not able to flow into the settling basin and instead ponded in the corral.", "denial"),
    ("Production area not bermed to prevent the flow of runoff onto the road.", "prevention"),
    ("Wastewater shall not be draining onto the road.", "condition_quoted"),
    ("Submits deficient flow monitoring information.", "reports_and_records"),
])
def test_a_widened_release_word_that_states_no_release_off_the_containment_is_left_out(text, cls):
    assert M.read_text(text)["class"] == cls


# ---------------------------------------------------------------- a complaint's words

def test_a_complaint_the_board_quotes_and_does_not_confirm_is_left_out():
    cls, rd = M.action_class(BY_EID["438704"])     # "The complaint states that a dairy ... discharged wastewater ..."
    assert cls == "complaint_not_confirmed" and rd["alleged"] and not rd["statements"]


def test_a_complaint_staff_noted_violations_of_is_not_confirmed_and_names_no_water():
    cls, rd = M.action_class(BY_EID["435084"])     # "... received a complaint indicating that wastewater ... was
    assert cls == "complaint_not_confirmed"        # discharged into the Modesto Irrigation Main Drain ... Staff
    assert rd["alleged"] and not rd["statements"]  # inspected the area and noted the violations of the WDRs."


@pytest.mark.parametrize("text", [
    "The complaint states that manure wastewater was discharged into Example Creek. Staff observed manure in the corral.",
    "Received a complaint that the dairy discharged wastewater into Dry Creek. Staff inspected the site and found no "
    "evidence of a discharge.",
    "Received a complaint that the dairy discharged wastewater into Dry Creek. Staff inspected the dairy and found the "
    "berm intact.",
    "Received a complaint that the dairy discharged wastewater into Dry Creek. Staff did not observe a discharge.",
])
def test_a_complaint_is_confirmed_only_by_the_board_s_own_statement_of_the_release(text):
    assert M.read_text(text)["class"] == "complaint_not_confirmed"


def test_a_complaint_beside_the_board_s_own_statement_keeps_the_record_and_never_names_or_reaches_its_water():
    row = row_with("The complaint states that manure wastewater was discharged into Example Creek. Staff observed "
                   "wastewater discharging onto the county road.")
    cls, rd = M.action_class(row)
    assert cls == M.SELECTED and rd["alleged"] and rd["quotes"] == ["Staff observed wastewater discharging onto the "
                                                                    "county road."]
    rec = M.make_record("229915", {"row": M.slim(row), "last_seen_at": AT}, AT)
    assert rec["farm"]["water_reached"] == "not stated" and rec["waterbody_text"] is None
    assert rec["raw"]["record_kind_basis"] == ('the board\'s description states: "Staff observed wastewater '
                                               'discharging onto the county road."')
    assert rec["raw"]["complaint_words"] == ["The complaint states that manure wastewater was discharged into Example "
                                             "Creek."]


def test_staff_as_the_subject_make_the_words_the_board_s_beside_a_complaint():
    r = M.read_text("Staff received a complaint and observed wastewater discharging into the TID canal.")
    assert r["class"] == M.SELECTED and not r["alleged"]


@pytest.mark.parametrize("text", [
    "The ACL Complaint is for discharging waste to groundwater.",                    # the board's own complaint
    "From complaint inspection conducted on 6 February 2018, for unauthorized discharge of wastewater.",
    "Administrative Civil Liability Complaint R7-2004-170 issued for discharge of wastewater into Dixie Drain 5.",
])
def test_the_board_s_own_complaint_documents_and_inspections_are_its_words(text):
    r = M.read_text(text)
    assert r["class"] == M.SELECTED and not r["alleged"]


# ---------------------------------------------------------------- denials after the word, places past "and", conditions

@pytest.mark.parametrize("text,cls", [
    ("Discharge of wastewater was not observed.", "denial"),
    ("Wastewater discharge to Dry Creek was not observed at the time of inspection.", "denial"),
    ("Discharge of dairy wastewater into a pit that has not been certified to meet Title 27.", M.SELECTED),
    ("Wastewater flowed across the road and into Dry Creek.", M.SELECTED),
    ("Manure water flowed through the corral and into the county road ditch.", M.SELECTED),
    ("Staff observed wastewater discharging into Dry Creek, which is prohibited.", M.SELECTED),
    ("Staff observed wastewater discharging into Dry Creek, and the Discharger shall not allow it to recur.",
     M.SELECTED),
    ("Corral runoff drained to cropland.", "no_release_off_containment"),
    ("Failure to submit an annual report. Dischager was notified.", "names_only"),
])
def test_a_word_is_judged_in_its_own_item_both_ways(text, cls):
    assert M.read_text(text)["class"] == cls


@pytest.mark.parametrize("eid,cls", [
    ("357788", "condition_quoted"),       # "III. Discharge Prohibitions, A. Discharge of wastewater in a manner ..."
    ("417231", M.SELECTED),               # "NOV issued for the discharge of hazardous wastes and the collection, ..."
    ("463700", "condition_quoted"),       # the prohibition and the penalty provision, no event
    ("430090", M.SELECTED),               # "Violation of Order R5-2013-0122, Prohibition A. 10, which states: ..."
    ("351195", M.SELECTED),               # "Prohibition A.4  Evidence of leakage through south pond's ... liner"
    ("323736", M.SELECTED),               # "the dsichage wastewater from the pipelines", the board's spelling
    ("395883", M.SELECTED),               # "The flush lane is leaking into/ponding in the corral."
    ("315605", M.SELECTED),               # "wastewater leaking from flush lane into bare ground in northeastern corrals"
    ("435522", M.SELECTED),               # "wastewater was allowed to flow by gravity from the lagoon to cropland"
    ("314590", M.SELECTED),               # leaking ... into area of unculviated ground ... did not drain into w/w
    ("436147", "no_release_off_containment"),   # "runoff drained to cropland; silage leachate running off to cropland"
])
def test_the_borderline_actions_are_classed_by_the_rules(eid, cls):
    assert M.action_class(BY_EID[eid])[0] == cls


def test_the_board_s_words_that_put_the_ground_off_the_containment_are_quoted(first):
    recs, _ = first
    assert recs["314590"]["raw"]["off_containment_words"].startswith("Area between the corral and canal was innudated")


def test_a_water_downstream_of_the_drain_the_waste_entered_stays_in_raw(first):
    recs, _ = first
    # the named drain the waste entered is the water reached; the waters it flows on to stay in raw
    assert recs["428274"]["waterbody_text"] == "Lone Tree Drain"
    assert recs["428274"]["raw"]["downstream_waters_as_written"] == ["Lone Tree Creek"]
    assert recs["391954"]["waterbody_text"] == "Palmer Drain"
    assert recs["391954"]["raw"]["downstream_waters_as_written"] == ["Dry Creek", "Tuolumne River"]
    assert recs["436928"]["waterbody_text"] == "Black Rascal Creek"


def test_the_same_text_at_the_same_facility_is_one_release(first):
    recs, d = first
    assert recs["344331"]["duplicate_of"] == "ca-swrcb-enforcement-animal:243075" and recs["243075"]["duplicate_of"] is None
    assert recs["317738"]["duplicate_of"] == "ca-swrcb-enforcement-animal:317739"
    assert "243075" in recs["344331"]["raw"]["duplicate_basis"] and d["meta"]["duplicates"] == 2
    # the same facility, a different text: two actions, two records ("... and informed of the discharge." and the same
    # with "Follow-up with staff enforcement letter to operator, ...")
    assert recs["237852"]["raw"]["facility_id"] == recs["237854"]["raw"]["facility_id"]
    assert recs["237852"]["duplicate_of"] is None and recs["237854"]["duplicate_of"] is None


def test_quotes_are_whole_sentences(first):
    recs, _ = first
    assert recs["430090"]["raw"]["record_kind_basis"].startswith(
        'the board\'s description states: "Violation of Order R5-2013-0122, Prohibition A. 10, which states:')
    assert recs["381336"]["raw"]["statements"][0].endswith("may be a violation of the Federal Clean Water Act.")
    assert "Order No. R5-2007-0035 and of the Confined" in recs["381336"]["raw"]["statements"][0]
    q = recs["395860"]["raw"]["statements"][0]
    assert q.startswith("NOV issued due to the following: Onsite Violations: 1.") and "overtopping lagoons and 6." in q
    t = "Discharge of manured runoff. $5,000 suspended. Order No. R5-2007-0035 applies. III.A. was violated."
    assert [t[a:b] for a, b in M.whole_sentences(t)] == ["Discharge of manured runoff.", "$5,000 suspended.",
                                                         "Order No. R5-2007-0035 applies.", "III.A. was violated."]


def test_an_unreadable_state_stops_the_run_and_keeps_the_saved_records_and_the_state(tmp_path):
    rc, d = run(tmp_path)
    assert rc == 0 and len(d["records"]) == len(SELECTED)
    (tmp_path / "state.json").write_text("{not json", encoding="utf-8")
    rc, d = run(tmp_path, at="2026-12-31T08:00:00Z")
    assert rc == 1 and d["ok"] is False and M.UNREADABLE_STATE in d["error"]
    assert len(d["records"]) == len(SELECTED)
    assert (tmp_path / "state.json").read_text(encoding="utf-8") == "{not json"


# ---------------------------------------------------------------- doubts, complaint frames, places, labels, provisions

@pytest.mark.parametrize("text", [
    "Discharge to Dry Creek has not been observed.",
    "A discharge to Dry Creek could not be confirmed by staff.",
    "Wastewater discharges to the creek were never observed.",
    "Discharge of wastewater into the creek was alleged but not observed.",
    "Discharge of wastewater to Dry Creek, reported by a neighbor, was not observed during the inspection.",
    "The discharge to Dry Creek was unconfirmed.",
    "Staff did not find any discharge to the creek.",
    "There was no evidence of a discharge of manure to the road.",
    "A spill of manure to the ditch did not occur.",
])
def test_a_negation_or_doubt_of_the_release_leaves_it_out(text):
    assert M.read_text(text)["class"] == "denial"


@pytest.mark.parametrize("text", [
    "Wastewater discharged onto the road, but the creek was not observed to be impacted.",
    "Discharge of dairy wastewater into a pit that has not been certified to meet Title 27.",
    "Staff observed wastewater discharging onto the county road; no fish were found.",
])
def test_a_negation_of_something_else_leaves_the_release_standing(text):
    assert M.read_text(text)["class"] == M.SELECTED


def test_no_water_is_named_from_a_sentence_that_denies_the_release():
    row = row_with("Staff observed wastewater discharging onto the county road. A discharge to Dry Creek has not been "
                   "observed.")
    rec = M.make_record("229915", {"row": M.slim(row), "last_seen_at": AT}, AT)
    assert rec["waterbody_text"] is None and rec["farm"]["water_reached"] == "not stated"


@pytest.mark.parametrize("text", [
    "According to a complaint, wastewater was discharged into Dry Creek.",
    "Staff responded to a complaint that wastewater was discharging into Dry Creek.",
    "A neighbor complained that wastewater was discharged into Dry Creek.",
    "Complaint received regarding wastewater discharge into Dry Creek.",
    "Complaint of manure wastewater discharging to the road ditch.",
    "Staff received a complaint and noted that the caller saw wastewater discharging into Dry Creek.",
    "The complaint states that the dairy, which staff observed in 2015, discharged wastewater into Dry Creek.",
    "Wastewater discharging into Dry Creek was reported by a neighbor.",
    "It was reported that manure overflowed the lagoon onto the road.",
])
def test_a_release_in_a_complaint_s_frame_is_the_complaint_s_account(text):
    assert M.read_text(text)["class"] == "complaint_not_confirmed"


@pytest.mark.parametrize("text", [
    "Staff received a complaint and observed wastewater discharging into the TID canal.",
    "In response to a complaint, staff observed manure wastewater flowing off the property.",
    "ACL Complaint R5-2012-0561 for manure discharge to ground water.",
    "From complaint inspection conducted on 4 January 2019, for unauthorized discharge of process wastewater.",
])
def test_staff_as_the_subject_of_the_release_words_make_them_the_board_s(text):
    r = M.read_text(text)
    assert r["class"] == M.SELECTED and not r["alleged"]


def test_water_is_never_yes_from_a_complaint_s_frame():
    row = row_with("A neighbor complained that wastewater was discharged into Dry Creek. Staff observed wastewater "
                   "discharging onto the county road.")
    rec = M.make_record("229915", {"row": M.slim(row), "last_seen_at": AT}, AT)
    assert rec["farm"]["water_reached"] == "not stated" and rec["waterbody_text"] is None
    assert rec["raw"]["complaint_words"] == ["A neighbor complained that wastewater was discharged into Dry Creek."]


@pytest.mark.parametrize("text,cls", [
    ("Corral runoff drained to the retention pond and the ditch was dry.", "no_release_off_containment"),
    ("Runoff drained to cropland and the irrigation canal was full.", "no_release_off_containment"),
    ("Wastewater flowed onto the cropland and the road was flooded with stormwater.", "no_release_off_containment"),
    ("Runoff from the corrals drained to the swale and Dry Creek was sampled upstream.", "no_release_off_containment"),
    ("Leachate drained off the pad and onto the county road.", M.SELECTED),
    ("Manure water flowed through the corral and then into the county road ditch.", M.SELECTED),
])
def test_the_place_search_reads_past_and_only_into_a_destination(text, cls):
    assert M.read_text(text)["class"] == cls


@pytest.mark.parametrize("text,cls", [
    ("Prohibition A.2: Discharge of wastewater to surface waters.", "condition_quoted"),
    ("Prohibition A.2 - The discharge of manure to surface waters.", "condition_quoted"),
    ("Prohibition A.1 (the discharge of wastes to surface waters).", "condition_quoted"),
    ("Standard Provision I.G.3: the discharge of waste in a manner different from that described in the permit.",
     "condition_quoted"),
    ("Specification B.3. Waste shall not overflow the lagoon.", "condition_quoted"),
    ("Prohibition A.1 Discharge of wastewater to Dry Creek was observed during the 3 March 2020 inspection.", M.SELECTED),
    ("Discharge Prohibition A.1. The discharge of manure to Dry Creek was observed on 3 March 2020.", M.SELECTED),
    ("Dairy wastes discharged to land in violation of Title 27, Section 22563.", M.SELECTED),
])
def test_a_quoted_prohibition_is_one_with_no_event_of_its_own(text, cls):
    assert M.read_text(text)["class"] == cls


def test_a_provision_is_read_in_the_release_word_s_own_clause():
    t = ("Staff observed wastewater discharging into Dry Creek, and any person who discharges waste without WDRs is "
         "subject to civil liability.")
    r = M.read_text(t)
    assert r["class"] == M.SELECTED and "condition_quoted" in r["reasons"]


@pytest.mark.parametrize("text", [
    "1) Corral runoff drained to the land application area; 2) the new heifer corral does not drain to the wastewater "
    "retention system.",
    "Runoff from the corrals drained onto the ground near the barn. The calf barn does not drain into the wastewater "
    "retention pond.",
])
def test_the_retention_system_words_count_only_for_the_ground_they_describe(text):
    assert M.read_text(text)["class"] == "no_release_off_containment"


def test_a_downstream_water_ends_at_a_comma_and_a_relative_clause_of_the_waste_is_the_waste_s():
    assert M.destination_waters(["Wastewater discharged into the Highline Canal, which connects to Dry Creek, and into "
                                 "Bear Creek."]) == ("Bear Creek", ["Dry Creek"])
    assert M.destination_waters(["Staff observed manure wastewater that drains into Dry Creek from the corral."]) == \
        ("Dry Creek", [])
    assert M.destination_waters(["Dairy wastewater discharging from dairy into a community drain tributary to San "
                                 "Luis Creek"]) == (None, ["San Luis Creek"])


def test_a_shared_rule_s_name_downstream_of_the_drain_stays_in_raw(first):
    recs, _ = first
    r = recs["395933"]                    # "... into a community drain tributary to San Luis Creek"
    assert r["waterbody_text"] is None and r["raw"]["downstream_waters_as_written"] == ["San Luis Creek"]
    assert r["farm"]["water_reached"] == "yes"


def test_417231_quotes_the_board_s_own_sentence(first):
    recs, _ = first
    assert recs["417231"]["raw"]["record_kind_basis"] == (
        'the board\'s description states: "NOV issued for the discharge of hazardous wastes and the collection, '
        'treatment, storage, discharge or disposal of wastes at an existing milk cow dairy."')
