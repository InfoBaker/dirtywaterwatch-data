"""Georgia EPD's concluded complaints about confined animal operations (ingest/ga_epd_cts_animal_operations.py).

fixtures/ga_epd_cts_animal_operations/ holds pages of cts.gaepd.org as served on 2026-12-23 (the <main> part of each
page): the list of 2026 for the concern "Water Quality Confined Animal Operations" (7 complaints), a list that found
nothing (2027), and eleven complaints' public copies (2022 to 2026). Every person's name, every operation's name, each street address,
the permit number and the complaint's lead number are replaced by invented ones, telephone numbers by 555-01xx forms
and e-mail addresses by @example.org; the rest is as served.
Run from pipeline/: python -m pytest tests/test_ga_epd_cts_animal_operations.py -q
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

from build import status as S  # noqa: E402
from ingest import ga_epd_cts_animal_operations as G  # noqa: E402
from tests.test_farm_release import RULES  # noqa: E402
from tests.test_status import NOW, iso, tmp_events, world  # noqa: E402
from tests.test_status_point_trace import _ma  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "ga_epd_cts_animal_operations"
AT = "2026-12-23T14:00:00Z"
D = timedelta(days=1)
IDS_2026 = ["118151", "118061", "117573", "117519", "117239", "116444", "116028"]


def page(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(G, "http_get", refuse)
    monkeypatch.setattr(G.time, "sleep", lambda s: None)


def saved_of(cid: str, **fields) -> dict:
    f = G.parse_complaint(page(f"c-{cid}.html"))
    f.update(fields)
    return {"fields": f, "row": {}, "read_at": AT, "listed_at": AT, "first_seen_at": AT}


def rec(cid: str, **fields) -> dict:
    return G.make_record(cid, saved_of(cid, **fields), AT)


def with_actions(*texts: str, nature: str = "Manure runoff from a farm entering Example Creek.") -> dict:
    acts = [{"type": "Initial Investigation", "date": "2026-06-01", "date_as_written": "1-Jun-2026",
             "by": "Alex Rivers", "text": t} for t in texts]
    return G.make_record("118151", saved_of("118151", actions=acts, nature=nature), AT)


# ---------------------------------------------------------------- the list

def test_the_list_of_2026_reads_its_seven_complaints_and_its_total():
    d = G.parse_list(page("list-2026.html"))
    assert d["total"] == 7 and [r["id"] for r in d["rows"]] == IDS_2026
    r = d["rows"][0]
    assert r == {"id": "118151", "received": "2026-09-02", "status": "Approved/Closed on 8-Oct-2026",
                 "source": "Example Dairy Inc.",
                 "items": ["ID: GAG929999", "City: Boston", "Thomas County", "Contact location: Boston, Georgia"],
                 "staff": "Wood, Robin", "office": "Southwest Region",
                 "concerns": ["Water Quality Confined Animal Operations"]}
    assert d["rows"][-1]["concerns"] == ["Water Quality Confined Animal Operations", "Water Quality Stormwater Urban"]


def test_a_search_that_finds_nothing_is_an_empty_year():
    assert G.parse_list(page("list-2027-empty.html")) == {"total": 0, "first": None, "last": None, "rows": []}
    assert G.read_year(2027, lambda u: page("list-2027-empty.html")) == {"total": 0, "rows": []}


def _paged(total: int, rows: list[str], first: int) -> str:
    """The 2026 list page with its total, its range and its rows replaced (the rows by ID from the real page)."""
    t = page("list-2026.html")
    body = re.search(r"<tbody>(.*?)</tbody>", t, re.S).group(1)
    trs = {re.search(r'/Complaint/(\d+)"', tr).group(1): tr for tr in re.findall(r"<tr>.*?</tr>", body, re.S)}
    new = "".join(trs[i] for i in rows)
    t = t.replace(body, new).replace("Total: 7", f"Total: {total}\n<br />\nShowing: {first} – {first + len(rows) - 1}")
    return t


def test_a_list_that_pages_is_read_to_its_end(monkeypatch):
    monkeypatch.setattr(G, "PAGE_SIZE", 4)
    asked = []

    def get(url):
        asked.append(url)
        return _paged(7, IDS_2026[:4], 1) if "&p=" not in url else _paged(7, IDS_2026[4:], 5)
    d = G.read_year(2026, get)
    assert d["total"] == 7 and [r["id"] for r in d["rows"]] == IDS_2026
    assert asked == [G.list_url(2026), G.list_url(2026, 2)] and asked[1].endswith("&p=2")


@pytest.mark.parametrize("pages, why", [
    ({1: (8, IDS_2026[:4], 1), 2: (8, IDS_2026[4:], 5)}, "shows 7 rows where its total is 8"),
    ({1: (7, IDS_2026[:4], 1), 2: (7, IDS_2026[4:6] + ["118151"], 5)}, "repeats a complaint ID"),
    ({1: (7, IDS_2026[:4], 1), 2: (7, IDS_2026[4:], 4)}, "does not follow"),
    ({1: (7, IDS_2026[:4], 1), 2: (9, IDS_2026[4:], 5)}, "changed its total"),
])
def test_a_list_whose_rows_disagree_with_its_total_or_range_is_refused(monkeypatch, pages, why):
    monkeypatch.setattr(G, "PAGE_SIZE", 4)

    def get(url):
        n = int(url.split("&p=")[1]) if "&p=" in url else 1
        return _paged(*pages[n])
    with pytest.raises(G.ReadError, match=why):
        G.read_year(2026, get)


def test_a_year_of_many_pages_is_read_to_its_end_and_a_year_cut_by_the_time_limit_is_left_for_the_next_run(
        monkeypatch):
    monkeypatch.setattr(G, "PAGE_SIZE", 1)
    seven = {1 + i: _paged(7, [c], 1 + i) for i, c in enumerate(IDS_2026)}
    get = lambda u: seven[int(u.split("&p=")[1]) if "&p=" in u else 1]  # noqa: E731
    assert [r["id"] for r in G.read_year(2026, get)["rows"]] == IDS_2026
    asked = []
    with pytest.raises(G.RunLimit):
        G.read_year(2026, lambda u: asked.append(u) or get(u), out_of_time=lambda: len(asked) >= 3)
    assert len(asked) == 3


def test_a_run_stopped_inside_a_paged_year_folds_nothing_of_it_and_reads_it_whole_next(tmp_path, monkeypatch):
    clock = Clock(monkeypatch, 0)
    monkeypatch.setattr(G, "PAGE_SIZE", 4)
    h = Host(monkeypatch, lists={2026: _paged(7, IDS_2026[:4], 1)})
    get = G.http_get

    def paged(url, **kw):
        if "DateFrom=2026" in url:
            clock.t += 2000                           # the first page of 2026 takes the run past its limit
            if "&p=2" in url:
                return Resp(_paged(7, IDS_2026[4:], 5).encode())
        return get(url, **kw)
    monkeypatch.setattr(G, "http_get", paged)
    rc, d = run(tmp_path)
    assert [u for u in h.seen if "Search" in u] == [G.list_url(2026)] and d["records"] == []
    assert d["meta"]["queued_for_next_run"] == 27 and not d["meta"]["errors"]
    state = json.loads((tmp_path / "s.json").read_text())
    assert not state.get("complaints") and "2026" not in (state.get("years") or {})


@pytest.mark.parametrize("change, why", [
    (lambda t: t.replace("Total: 7", "Tot. 7"), "gives no total"),
    (lambda t: t.replace('aria-label="Complaint search results"', 'aria-label="Results"'), "no results table"),
    (lambda t: t.replace(">Staff/Office Assigned<", ">Staff<"), "columns changed"),
    (lambda t: t.replace("2&#x2011;Sep&#x2011;2026", "September 2"), "no complaint ID or date"),
    (lambda t: t.replace("2&#x2011;Sep&#x2011;2026", "2&#x2011;Sep&#x2011;2025"), "received in another year"),
])
def test_a_relaid_or_unreadable_list_is_refused(change, why):
    with pytest.raises(G.ReadError, match=why):
        G.read_year(2026, lambda u: change(page("list-2026.html")))


def test_the_list_asks_for_the_concern_one_year_at_a_time():
    assert G.list_url(2025) == ("https://cts.gaepd.org/Search?DateFrom=2025-01-01&DateTo=2025-12-31&Concern="
                                "8f8d8185-b08d-43b7-ba3f-a27d67684745")


@pytest.mark.parametrize("at, state, want", [
    (AT, {}, list(range(2026, 1999, -1))),
    (AT, {"years": {str(y): {"read_at": AT} for y in range(2000, 2027)}}, [2026, 2025]),
    (AT, {"years": {**{str(y): {"read_at": AT} for y in range(2000, 2027)}, "2023": {"last_failure": {}}}},
     [2026, 2025, 2023]),
    # Georgia's clock: 03:00Z on Jan. 1 is still Dec. 31 in Georgia
    ("2027-01-01T03:00:00Z", {"years": {str(y): {"read_at": AT} for y in range(2000, 2027)}}, [2026, 2025]),
    ("2027-01-01T06:00:00Z", {"years": {str(y): {"read_at": AT} for y in range(2000, 2027)}}, [2027, 2026]),
])
def test_the_years_read_are_the_current_one_the_one_before_and_any_not_yet_read_whole(at, state, want):
    assert G.years_to_read(state, at) == want


# ---------------------------------------------------------------- the complaint page

def test_a_complaint_page_reads_every_field_as_written():
    f = G.parse_complaint(page("c-118151.html"))
    assert f["complaint_id"] == "118151" and f["status"] == "Approved/Closed"
    assert f["received"] == "2026-09-02T10:00:00-04:00" and f["received_precision"] == "minute"
    assert f["received_as_written"] == "September 2, 2026 10:00 AM"
    assert f["closed"] == "2026-10-08T13:51:00-04:00" and f["review_comments"] is None
    assert f["nature"].startswith("A dairy farm is supposedly dumping urea around its property.")
    assert (f["source_name"], f["facility_id"], f["city"], f["county"]) == (
        "Example Dairy Inc.", "GAG929999", "Boston", "Thomas County")
    assert f["primary_concern"] == "Water Quality Confined Animal Operations" and f["secondary_concern"] is None
    assert f["contact_name"] == "Jordan Example" and f["source_address"] == "400 Example Hwy\nBoston,\nGeorgia\n31626"
    assert [(a["type"], a["date"], a["by"]) for a in f["actions"]] == [
        ("Follow-Up Investigation", "2026-10-08", "Robin Wood"), ("Follow-Up Investigation", "2026-09-30", "Robin Wood"),
        ("Follow-Up Investigation", "2026-09-16", "Robin Wood"), ("Follow-Up Investigation", "2026-09-08", "Robin Wood"),
        ("Initial Investigation", "2026-09-04", "Robin Wood")]
    assert f["actions"][0]["text"].startswith("I contacted the complainant to let him know that the facility was in "
                                              "compliance with their Nutrient Management Plan")
    assert "\n\nI also contacted Jordan from Example Dairy" in f["actions"][0]["text"]
    assert f["attachments"][0] == "Complainant Statement.pdf" and len(f["attachments"]) == 6


def test_not_entered_is_no_value_and_a_winter_time_takes_the_standard_offset():
    f = G.parse_complaint(page("c-102279.html"))
    assert f["city"] is None and f["facility_id"] is None
    assert f["received"] == "2023-01-03T14:30:00-05:00"
    assert [a["type"] for a in f["actions"]][1] == "Notice Of Violation"


@pytest.mark.parametrize("change, why", [
    (lambda t: t.replace("Public Copy", "Copy"), "public copy"),
    (lambda t: t.replace("Complaint ID 118151", "Complaint 118151"), "public copy"),
    (lambda t: t.replace(">Complaint Received<", ">Received<"), "lacks a field"),
    (lambda t: t.replace(">Facility ID Number<", ">Facility<"), "lacks a field"),
    (lambda t: t.replace("September&#xA0;2, 2026 10:00&#xA0;AM", "soon"), "received time"),
    (lambda t: t.replace("<h2>Nature of Complaint</h2>", "<h2>Nature</h2>"), "Nature of Complaint"),
    (lambda t: t.replace('<div class="text-break text-pre-line">I spoke with', '<div class="body">I spoke with'),
     "Actions entry"),
])
def test_a_relaid_complaint_page_is_a_failed_read(change, why):
    with pytest.raises(G.ReadError, match=why):
        G.parse_complaint(change(page("c-118151.html")))


def _open(t: str) -> str:
    """A closed complaint's page as an open one's public copy shows it: its status, no closing time, no Actions and no
    Attachments (the page of 115007, "Under Investigation", 2026-12-23)."""
    t = t.replace('<em class="text-info-emphasis">Approved/Closed</em>', '<em class="text-info-emphasis">Under '
                  'Investigation</em>')
    t = re.sub(r"\s*<dt[^>]*>Complaint Closed</dt>\s*<dd[^>]*>.*?</dd>", "", t, flags=re.S)
    return re.sub(r"<h2>Actions</h2>.*?(?=</div>\s*</div>\s*</div>\s*</main>)", "", t, flags=re.S)


def test_an_open_complaints_page_reads_with_no_actions_and_a_closed_ones_must_have_them():
    f = G.parse_complaint(_open(page("c-118151.html")))
    assert f["status"] == "Under Investigation" and f["actions"] == [] and f["attachments"] == [] and f["closed"] is None
    cut = re.sub(r"<h2>Actions</h2>.*?(?=<h2>Attachments</h2>)", "", page("c-118151.html"), flags=re.S)
    with pytest.raises(G.ReadError, match="lacks its Actions"):
        G.parse_complaint(cut)
    with pytest.raises(G.ReadError, match="lacks its Actions"):
        G.parse_complaint(re.sub(r"<h2>Attachments</h2>.*?(?=</main>)", "", page("c-118151.html"), flags=re.S))


@pytest.mark.parametrize("change, why", [
    (lambda t: t.split("<h2>Actions</h2>")[0], "ends before its last section"),
    (lambda t: t.split("</main>")[0], "ends before its last section"),
    (lambda t: re.sub(r'(<div class="text-break text-pre-line">)I spoke with[^<]*', r"\1 ", t), "has no text"),
    (lambda t: t.replace('<dt class="col-sm-4 col-lg-3">Contact Name</dt>',
                         '<dt class="col-sm-4 col-lg-3">Complainant Name</dt><dd>Casey Caller</dd>'
                         '<dt class="col-sm-4 col-lg-3">Contact Name</dt>'), "field for the complainant"),
    (lambda t: t.replace('<dt class="col-sm-4 col-lg-3">Contact Name</dt>',
                         '<dt class="col-sm-4 col-lg-3">Caller E-mail</dt><dd>caller@example.org</dd>'
                         '<dt class="col-sm-4 col-lg-3">Contact Name</dt>'), "field for the complainant"),
    (lambda t: t.replace(">Water Quality Confined Animal Operations<", ">Air Quality<"), "another concern"),
    (lambda t: t.replace(">City of Complaint<", ">City<"), "lacks a field"),
])
def test_a_truncated_or_changed_complaint_page_is_never_saved(change, why):
    with pytest.raises(G.ReadError, match=why):
        G.parse_complaint(change(page("c-118151.html")))


def test_a_list_row_of_another_concern_is_refused():
    t = page("list-2026.html").replace("Water Quality Confined Animal Operations                </td>",
                                       "Air Quality                </td>", 1)
    with pytest.raises(G.ReadError, match="another concern"):
        G.parse_list(t)


def test_a_reread_that_empties_a_field_keeps_the_saved_value_and_fewer_attachments_are_refused():
    prev = G.parse_complaint(page("c-118151.html"))
    new = dict(prev, city=None, facility_id=None)
    G.check_against(new, prev)
    G.keep_saved(new, prev)
    assert (new["city"], new["facility_id"], new["kept_fields"]) == ("Boston", "GAG929999", ["city", "facility_id"])
    with pytest.raises(G.ReadError, match="fewer attachments"):
        G.check_against(dict(prev, attachments=prev["attachments"][:2]), prev)


@pytest.mark.parametrize("change", [
    lambda t: t.replace('<div class="card">', '<div class="card shadow">', 1),
    lambda t: t.replace('<div class="card">', '<div class="shadow card">'),
])
def test_every_card_of_the_actions_is_an_entry_whatever_else_its_class_holds(change):
    assert len(G.parse_complaint(change(page("c-118151.html")))["actions"]) == 5


def test_a_complainant_field_is_found_wherever_its_value_stands():
    t = page("c-118151.html").replace('<dt class="col-sm-4 col-lg-3">Contact Name</dt>',
                                      '<dt>Reporter</dt><!-- separator --><dd>Casey Caller</dd>'
                                      '<dt class="col-sm-4 col-lg-3">Contact Name</dt>')
    with pytest.raises(G.ReadError, match="field for the complainant"):
        G.parse_complaint(t)


def test_a_reread_with_fewer_actions_keeps_the_saved_read():
    prev = G.parse_complaint(page("c-118151.html"))
    cut = dict(prev, actions=prev["actions"][:2])
    with pytest.raises(G.ReadError, match="fewer actions"):
        G.check_against(cut, prev)
    G.check_against(prev, cut)


# ---------------------------------------------------------------- the record

def test_every_2026_complaint_is_a_complaint_with_the_water_not_stated():
    for cid in IDS_2026:
        r = rec(cid)
        assert r["event_type"] == "farm_release" and r["status"] == "unknown"
        assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated", cid
        assert r["waterbody_text"] is None and "reached_water" not in r["raw"], cid
        assert r["lat"] is None and r["lon"] is None and r["volume_gal"] is None and r["material"] is None


def test_the_record_keeps_the_source_the_place_and_the_complaint_as_written():
    r = rec("118151")
    assert r["event_id"] == "ga-epd-cts-animal-operations:118151"
    assert r["source_url"] == "https://cts.gaepd.org/Complaint/118151"
    assert r["farm"]["facility_as_written"] == "Example Dairy Inc." and r["farm"]["case_status_as_written"] == \
        "Approved/Closed"
    raw = r["raw"]
    assert (raw["facility_id"], raw["county"], raw["city"], raw["state"]) == ("GAG929999", "Thomas County", "Boston", "GA")
    assert raw["complainant_allegation"].startswith("A dairy farm is supposedly dumping urea")
    assert "complainant's allegation" in raw["complainant_allegation_basis"]
    assert raw["source_contact"]["name"] == "Jordan Example" and len(raw["actions"]) == 5
    assert raw["scope"]["quote"] == G.SCOPE_QUOTE and raw["time_zone"] == "America/New_York"
    assert r["npdes_permit"] is None and r["discharger_id"] is None


def test_the_received_time_is_the_report_time_with_no_start_and_the_closure_is_never_an_end():
    r = rec("118151")
    assert r["reported_at"] == "2026-09-02T10:00:00-04:00" and r["time_precision"] == "minute"
    assert r["started_at"] is None and r["ended_at"] is None and "started_basis" not in r["raw"]
    assert r["raw"]["start_note"] == "the system gives no time of a release"
    assert r["raw"]["case"]["closed"] == "2026-10-08T13:51:00-04:00"


def test_epds_own_words_that_waste_reached_a_water_make_an_agency_record_with_the_sentence_quoted():
    r = with_actions("We found manure flowing into Example Pond.")
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "yes"
    assert r["farm"]["water_reached_words"] == "We found manure flowing into Example Pond"
    assert r["waterbody_text"] == "Example Pond" and r["raw"]["reached_water"] is True
    assert r["raw"]["record_kind_basis"] == ('EPD\'s Actions entry (Initial Investigation, 1-Jun-2026), by the shared '
                                             'clause rules: "We found manure flowing into Example Pond"')


def test_the_allegation_is_never_read_for_the_water_or_its_name():
    r = with_actions("Scheduled a site visit.", nature="Hog manure is flowing into Example Creek from the farm.")
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
    assert r["waterbody_text"] is None and r["farm"]["animal"] == "cattle"     # the source's name, never the allegation
    r = with_actions(nature="Manure entered Example Creek.")
    assert r["farm"]["water_reached"] == "not stated" and r["waterbody_text"] is None


@pytest.mark.parametrize("text, words", [
    ("No manure reached Example Creek.", "No manure reached Example Creek"),
    ("No waters of the state were impacted.", "No waters of the state were impacted"),
])
def test_a_plain_denial_in_epds_actions_is_a_no_quoted_and_stays_a_complaint(text, words):
    r = with_actions(text)
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "no"
    assert r["raw"]["_no_water_reason"].endswith(f'says: "{words}"') and r["raw"]["reached_water"] is False
    assert r["waterbody_text"] is None and "drain_entered_words" not in r["farm"]


@pytest.mark.parametrize("text", [
    "The creek is about 600 feet from the cattle feeding area and there was no evidence of a direct path of manure "
    "making that far to the creek.",
    "At this time, there is no evidence of chicken litter runoff at this property.",
    "He has confirmed that there is no state water knowingly being impacted by the horse manure runoff.",
    "NOV Issued",
])
def test_actions_that_found_nothing_without_a_plain_denial_are_not_stated(text):
    r = with_actions(text)
    assert r["farm"]["water_reached"] == "not stated" and "_no_water_reason" not in r["raw"]


@pytest.mark.parametrize("text, name", [
    ("Contacted complainant; they indicated that the neighboring property is allowing pig waste to run into a nearby "
     "creek.", None),
    ("The complainant stated that manure entered Example Creek.", None),
    ("Spoke with the county officer. He reported that manure entered Example Creek.", None),
])
def test_an_entry_epd_only_relays_is_not_stated_and_names_no_water(text, name):
    # the relayed words stay in raw; a water comes only from EPD's own parts
    r = with_actions(text)
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
    assert r["raw"]["water_relayed"] and r["raw"]["_water_words"] and r["waterbody_text"] == name
    assert "water_reached_words" not in r["farm"]


def test_a_relayed_water_beside_epds_own_finding_is_never_named_as_reached():
    r = with_actions("The complainant reported manure entering Mud Creek.",
                     "We observed manure entering Bear Creek.")
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Bear Creek"
    assert r["farm"]["water_reached_words"] == "We observed manure entering Bear Creek"
    r = with_actions("The complainant reported manure entering Mud Creek and we observed manure entering Bear Creek.")
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Bear Creek"
    r = with_actions("The complainant reported manure entering Mud Creek.")
    assert r["farm"]["water_reached"] == "not stated" and r["waterbody_text"] is None


@pytest.mark.parametrize("texts, answer, name", [
    (["The caller reports manure entering Mud Creek."], "not stated", None),
    (["The caller is reporting manure entering Mud Creek."], "not stated", None),
    (["The caller states that manure entered Mud Creek."], "not stated", None),
    (["The caller stated that manure entered Mud Creek and runoff entered Bear Creek."], "not stated", None),
    (["The caller stated that manure entered Mud Creek and we observed manure entering Bear Creek."], "yes",
     "Bear Creek"),
    (["The caller reported no manure entered Mud Creek.", "We observed manure entering Mud Creek."], "yes",
     "Mud Creek"),
    (["The caller reported manure entering Mud Creek.", "Manure may have entered Bear Creek."], "not stated",
     "Bear Creek"),                                          # EPD's own hedged words name their water
])
def test_a_relayed_account_carries_across_its_sentence_and_never_names_a_water_as_epds(texts, answer, name):
    r = with_actions(*texts)
    assert r["farm"]["water_reached"] == answer and r["waterbody_text"] == name
    assert r["farm"]["record_kind"] == ("agency_record" if answer == "yes" else "complaint")


@pytest.mark.parametrize("text", [
    "We investigated the complaint and observed manure entering Example Creek.",
    "Following the allegation, we observed manure entering Example Creek.",
    "See the trip report. Manure entered Example Creek.",
])
def test_a_noun_that_names_the_case_relays_nothing(text):
    r = with_actions(text)
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Example Creek" and "water_relayed" not in r["raw"]


def test_where_the_inspector_went_is_never_the_waste_entering_a_water():
    r = rec("102240")           # 2023: "1:31 PM: I went to the stream at the crossing on Poplar Creek Road"
    assert r["farm"]["water_reached"] == "not stated" and r["farm"]["record_kind"] == "complaint"
    assert "water_relayed" not in r["raw"]      # the shared water rules set the inspector's going aside
    for text in ("We then drove to the creek behind the barn.", "2:10 PM - I walked to the pond below the lagoon."):
        assert with_actions(text)["farm"]["water_reached"] == "not stated"
    r = with_actions("We visited the farm where manure was entering Example Creek.")
    assert r["farm"]["water_reached"] == "yes" and r["farm"]["record_kind"] == "agency_record"
    r = with_actions("I went to the creek. Manure was found in Example Creek.")
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Example Creek"


def test_the_complaints_content_described_by_epd_is_not_its_finding():
    r = with_actions("I then investigated the second part of the complaint which dealt with drains from the chicken "
                     "houses entering waters of the state.")
    assert r["farm"]["water_reached"] == "not stated" and r["raw"]["water_relayed"]
    assert with_actions("We dealt with manure flowing into Example Creek.")["farm"]["water_reached"] == "yes"
    r = with_actions("The investigation revealed that manure was also spread into a ponded area and stream.")
    assert r["farm"]["water_reached"] == "yes" and r["farm"]["record_kind"] == "agency_record"


def test_an_entry_typed_with_every_word_capitalised_is_read_through_its_reading_copy():
    text = ("Example Af Base Is Discharging Into This Creek From South Outfall. There Are Many Sources Discharging Into "
            "This Creek.")
    assert G.title_case(text) and not G.title_case("Manure entered Example Creek near the barn on Example Road today.")
    assert not G.title_case("NOV Issued") and not G.title_case("Manure entered Example Creek.")
    assert not G.title_case("MANURE ENTERED EXAMPLE CREEK FROM THE LAGOON AT THE DAIRY ON EXAMPLE ROAD TODAY")
    r = with_actions(text)                  # "This Creek" is no water's name
    assert r["farm"]["water_reached"] == "not stated" and r["waterbody_text"] is None and "water_note" not in r["raw"]
    r = with_actions("There Was A 3 Inch Rain The Night Before And It Was Clear Waste Was Entering Example Creek. "
                     "Pictures Were Taken.")
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Example Creek"
    assert r["farm"]["record_kind"] == "agency_record"
    assert r["farm"]["water_reached_words"].startswith("There Was A 3 Inch Rain")       # quoted as written
    r = with_actions("No manure reached Example Creek.", "Staff Visited The Site And Found Nothing Of Note On The Day "
                     "Of The Visit To The Farm.")
    assert r["farm"]["water_reached"] == "no"


def test_an_administratively_closed_complaint_is_closed():
    t = page("c-118151.html").replace("Approved/Closed</em>", "Administratively Closed</em>")
    f = G.parse_complaint(t)
    assert f["status"] == "Administratively Closed" and G.CLOSED.match("Administratively Closed on 3-Jan-2008")
    with pytest.raises(G.ReadError, match="lacks its Actions"):
        G.parse_complaint(re.sub(r"<h2>Actions</h2>.*?(?=<h2>Attachments</h2>)", "", t, flags=re.S))
    state = {"complaints": {"1": {"row": {"status": "Administratively Closed on 3-Jan-2008", "received": "2008-01-01"},
                                  "read_at": "2026-12-01T00:00:00Z"}}}
    assert G.to_read(state, AT) == []


def test_a_relayed_entry_beside_epds_own_finding_stays_a_yes():
    r = with_actions("Contacted complainant; they indicated that pig waste ran into Example Creek.",
                     "During the site visit we observed manure entering Example Creek.")
    assert r["farm"]["water_reached"] == "yes" and r["farm"]["record_kind"] == "agency_record"
    assert "water_relayed" not in r["raw"]


def test_a_relayed_clause_never_makes_a_no():
    r = with_actions("The complainant stated that no manure entered Example Creek.")
    assert r["farm"]["water_reached"] == "not stated"     # a denial comes from EPD's own parts only
    assert G.relayed("The complainant stated that no manure entered Example Creek") is True


def test_the_real_relayed_and_found_pages_read_as_the_rules_give():
    r = rec("107957")
    assert r["farm"]["water_reached"] == "not stated" and r["raw"]["water_relayed"]
    assert r["farm"]["animal"] == "swine" and r["farm"]["animal_basis"] == 'EPD\'s Actions entries: "pig waste"'
    assert rec("102279")["farm"]["record_kind"] == "complaint"
    # EPD's own finding of swine manure "eventually flowing into the complainant's pond": EPD's record; a private pond
    # has no name, so the record names no water
    r = rec("104888")
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "yes"
    assert "flowing into the complainant's pond" in r["farm"]["water_reached_words"]
    assert r["waterbody_text"] is None


def test_a_drain_entered_in_epds_actions_is_quoted_and_never_beside_a_no():
    r = with_actions("Manure entered the storm drain.")
    assert r["farm"]["drain_entered_words"] == "Manure entered the storm drain"
    assert r["farm"]["water_reached"] == "not stated"


def test_the_animal_from_epds_actions_then_the_sources_name():
    assert rec("117239")["farm"]["animal"] == "poultry"
    r = rec("118151")
    assert r["farm"]["animal"] == "cattle" and r["farm"]["animal_basis"] == 'EPD\'s Actions entries: "cow manure"'
    r = with_actions("Scheduled a site visit.")
    assert r["farm"]["animal"] == "cattle"
    assert r["farm"]["animal_basis"] == 'the source the complaint names: "Example Dairy Inc."'


def test_a_record_carries_no_operator_and_its_names_as_the_page_writes_them():
    r = rec("118061")
    assert r["farm"]["facility_as_written"] == "300 Example Road" and r["raw"]["staff"] is None
    assert r["raw"]["actions"][0]["by"] == "Sam Treat"


# ---------------------------------------------------------------- runs, saved state, failures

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
    """cts.gaepd.org's answers: the 2026 list, empty earlier years unless given, the fixture pages; each GET kept."""

    def __init__(self, monkeypatch, lists=None, pages=None, fail=()):
        self.lists = lists if lists is not None else {2026: page("list-2026.html")}
        self.pages = pages if pages is not None else {c: page(f"c-{c}.html") for c in IDS_2026}
        self.fail, self.seen = set(fail), []

        def get(url, *, get=None, source_id=None, request_budget=None, **kw):
            assert source_id == G.SOURCE_ID and kw.get("stream") is True and kw.get("allow_redirects") is False
            self.seen.append(url)
            if url in self.fail:
                raise requests.ConnectionError("refused")
            m = re.search(r"DateFrom=(\d{4})", url)
            if m:
                return Resp(self.lists.get(int(m.group(1)), page("list-2027-empty.html")).encode())
            cid = url.rsplit("/", 1)[1]
            return Resp(self.pages[cid].encode()) if cid in self.pages else Resp(b"", 404)
        monkeypatch.setattr(G, "http_get", get)


def run(tmp_path, at=AT):
    out = tmp_path / "out.json"
    rc = G.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out), "--raw-dir", str(tmp_path / "raw")])
    return rc, json.loads(out.read_text())


def test_a_first_run_reads_every_year_from_2000_and_each_page_once_and_a_second_neither_duplicates_nor_rereads(
        tmp_path, monkeypatch):
    h = Host(monkeypatch)
    rc, d = run(tmp_path)
    assert rc == 0 and d["ok"] is True and len(d["records"]) == 7
    assert [u for u in h.seen if "Search" in u] == [G.list_url(y) for y in range(2026, 1999, -1)]
    assert [u.rsplit("/", 1)[1] for u in h.seen if "/Complaint/" in u] == IDS_2026          # newest first
    assert d["meta"]["requests"] == 34 and d["meta"]["years_read"]["2026"] == 7 and len(d["meta"]["years_read"]) == 27
    assert set(d["meta"]["years_read"].values()) == {7, 0} and d["meta"]["queued_for_next_run"] == 0
    h.seen.clear()
    rc, d2 = run(tmp_path, "2026-12-23T15:00:00Z")
    assert h.seen == [G.list_url(2026), G.list_url(2025)] and d2["meta"]["requests"] == 2
    assert [r["event_id"] for r in d2["records"]] == [r["event_id"] for r in d["records"]]
    assert d2["records"][0]["reported_at"] == "2026-09-02T10:00:00-04:00"


def test_a_changed_list_row_rereads_that_page_only(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    h.lists[2026] = page("list-2026.html").replace("Wood, Robin", "Wood, Robin K.")
    h.seen.clear()
    run(tmp_path, "2026-12-23T15:00:00Z")
    assert [u for u in h.seen if "/Complaint/" in u] == ["https://cts.gaepd.org/Complaint/118151"]


def test_an_open_complaint_is_read_again_after_a_day_and_a_closed_one_never(tmp_path, monkeypatch):
    lst = page("list-2026.html").replace("Approved/Closed\n                        on <span class=\"text-nowrap\">8&#x2011;"
                                         "Oct&#x2011;2026</span>", "Under Investigation")
    assert lst != page("list-2026.html")
    h = Host(monkeypatch, lists={2026: lst})
    run(tmp_path)
    h.seen.clear()
    run(tmp_path, "2026-12-23T20:00:00Z")
    assert not [u for u in h.seen if "/Complaint/" in u]
    run(tmp_path, "2026-12-24T15:00:00Z")
    assert [u for u in h.seen if "/Complaint/" in u] == ["https://cts.gaepd.org/Complaint/118151"]


def test_a_complaint_gone_from_a_whole_list_keeps_its_record_marked(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "SHORT_SHARE", 0.5)
    h = Host(monkeypatch)
    run(tmp_path)
    h.lists[2026] = _paged(6, IDS_2026[1:], 1)
    rc, d = run(tmp_path, "2026-12-24T15:00:00Z")
    r = {x["source_record_id"]: x for x in d["records"]}
    assert len(r) == 7 and r["118151"]["raw"]["no_longer_listed_since"] == "2026-12-24"
    assert r["118151"]["raw"]["last_seen_in_source"] == "2026-12-23" and d["meta"]["no_longer_listed"] == ["118151"]
    h.lists[2026] = page("list-2026.html")
    rc, d = run(tmp_path, "2026-12-25T15:00:00Z")
    assert "no_longer_listed_since" not in {x["source_record_id"]: x for x in d["records"]}["118151"]["raw"]


def test_a_short_list_is_refused_and_a_few_short_is_taken(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    h.lists[2026] = _paged(5, IDS_2026[:5], 1)
    rc, d = run(tmp_path, "2026-12-24T15:00:00Z")
    assert d["ok"] is False and "short answer" in d["error"] and len(d["records"]) == 7
    assert not any(x["raw"].get("no_longer_listed_since") for x in d["records"])
    state = json.loads((tmp_path / "s.json").read_text())
    assert state["years"]["2026"]["total"] == 7 and state["years"]["2026"]["last_failure"]
    h.lists[2026] = _paged(7, IDS_2026, 1)
    rc, d = run(tmp_path, "2026-12-25T15:00:00Z")
    assert d["ok"] is True


def _rows(n: int) -> dict:
    return {"total": n, "rows": [{"id": str(100 + i), "received": "2026-03-01", "status": "Approved/Closed on 2-Mar-2026",
                                  "source": None, "items": [], "staff": None, "office": None, "concerns": []}
                                 for i in range(n)]}


@pytest.mark.parametrize("n, taken", [(18, True), (17, False)])
def test_a_list_a_few_short_of_the_saved_is_taken_and_under_nine_tenths_refused(n, taken):
    state = {}
    G.fold_year(state, 2026, _rows(20), AT)
    if taken:
        G.fold_year(state, 2026, _rows(n), "2026-12-24T15:00:00Z")
        gone = [k for k, c in state["complaints"].items() if c.get("gone_at")]
        assert sorted(gone) == [str(100 + i) for i in range(n, 20)] and state["years"]["2026"]["total"] == n
    else:
        before = copy.deepcopy(state)
        with pytest.raises(G.ReadError, match="short answer"):
            G.fold_year(state, 2026, _rows(n), "2026-12-24T15:00:00Z")
        assert state == before


def test_a_failed_list_keeps_the_saved_and_says_so_until_it_reads(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    h.fail.add(G.list_url(2026))
    rc, d = run(tmp_path, "2026-12-24T15:00:00Z")
    assert rc == 0 and d["ok"] is False and len(d["records"]) == 7
    assert any(e.startswith("list 2026: ConnectionError") for e in d["meta"]["errors"])
    h.fail.clear()
    assert run(tmp_path, "2026-12-25T15:00:00Z")[1]["ok"] is True


def test_a_failed_page_keeps_the_saved_read_and_is_tried_again(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    run(tmp_path)
    url = "https://cts.gaepd.org/Complaint/118151"
    h.lists[2026] = page("list-2026.html").replace("Wood, Robin", "Wood, R.")
    h.fail.add(url)
    rc, d = run(tmp_path, "2026-12-24T15:00:00Z")
    assert d["ok"] is False and any(e.startswith("complaint 118151:") for e in d["meta"]["errors"])
    assert {x["source_record_id"] for x in d["records"]} == set(IDS_2026)
    h.fail.clear()
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-25T15:00:00Z")
    assert url in h.seen and d["ok"] is True


def test_a_page_that_never_reads_is_tried_once_a_week_after_five_failures(tmp_path, monkeypatch):
    h = Host(monkeypatch, pages={c: page(f"c-{c}.html") for c in IDS_2026[1:]})
    for i in range(5):
        run(tmp_path, f"2026-12-2{3 + i % 5}T1{i}:00:00Z")
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-28T20:00:00Z")
    assert not [u for u in h.seen if "/Complaint/" in u] and "118151" in d["meta"]["complaints_unread"]
    assert d["ok"] is False


def test_a_first_read_that_fails_writes_no_records_and_fails(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    h.fail.update(G.list_url(y) for y in range(2000, 2027))
    rc, d = run(tmp_path)
    assert rc == 1 and d["ok"] is False and d["records"] == []


class Clock:
    """The run's clock: each pause and each page answer moves it on."""

    def __init__(self, monkeypatch, page_s: float):
        self.t, self.page_s = 0.0, page_s
        monkeypatch.setattr(G.time, "sleep", self.sleep)
        monkeypatch.setattr(G.time, "monotonic", lambda: self.t)

    def sleep(self, s):
        self.t += s


def test_a_run_stops_reading_at_25_minutes_and_the_next_run_reads_the_rest(tmp_path, monkeypatch):
    assert G.RUN_WALL_S == 25 * 60 and G.PAUSE_S == 1.0
    clock = Clock(monkeypatch, 400)
    h = Host(monkeypatch)
    get = G.http_get

    def slow(url, **kw):
        if "/Complaint/" in url:
            clock.t += clock.page_s
        return get(url, **kw)
    monkeypatch.setattr(G, "http_get", slow)
    rc, d = run(tmp_path)
    pages = [u.rsplit("/", 1)[1] for u in h.seen if "/Complaint/" in u]
    # 27 lists at one second each, then pages of 401 seconds: the fourth starts at 1,230 s, the fifth would at 1,631 s
    assert pages == IDS_2026[:4] and len(d["records"]) == 4 and d["meta"]["queued_for_next_run"] == 3
    assert d["ok"] is True and not d["meta"]["errors"]
    h.seen.clear()
    clock.t = 0.0
    rc, d = run(tmp_path, "2026-12-23T15:00:00Z")
    assert [u.rsplit("/", 1)[1] for u in h.seen if "/Complaint/" in u] == IDS_2026[4:] and len(d["records"]) == 7


def test_lists_left_at_the_time_limit_are_read_at_the_next_run(tmp_path, monkeypatch):
    clock = Clock(monkeypatch, 0)
    monkeypatch.setattr(G, "RUN_WALL_S", 10)
    h = Host(monkeypatch)
    rc, d = run(tmp_path)
    assert len([u for u in h.seen if "Search" in u]) == 11 and d["meta"]["queued_for_next_run"] == 16 + 7
    clock.t = 0.0
    monkeypatch.setattr(G, "RUN_WALL_S", 25 * 60)
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-23T15:00:00Z")
    assert [u for u in h.seen if "Search" in u] == [G.list_url(y) for y in range(2026, 1999, -1)
                                                     if y in (2026, 2025) or y < 2016]


def test_the_state_is_saved_after_each_page_so_a_stopped_run_keeps_what_it_read(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    get = G.http_get
    n = {"pages": 0}

    def stop_on_third(url, **kw):
        if "/Complaint/" in url:
            n["pages"] += 1
            if n["pages"] == 3:
                raise SystemExit(124)          # the refresh's cap stops the feed
        return get(url, **kw)
    monkeypatch.setattr(G, "http_get", stop_on_third)
    with pytest.raises(SystemExit):
        run(tmp_path)
    state = json.loads((tmp_path / "s.json").read_text())
    assert sorted(k for k, c in state["complaints"].items() if c.get("read_at")) == sorted(IDS_2026[:2])
    monkeypatch.setattr(G, "http_get", get)
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-23T15:00:00Z")
    assert [u.rsplit("/", 1)[1] for u in h.seen if "/Complaint/" in u] == IDS_2026[2:] and len(d["records"]) == 7


def test_the_refresh_gives_the_feed_its_run_limit_and_a_minute():
    mk = (Path(__file__).resolve().parents[2] / "Makefile").read_text()
    assert re.search(r"^export FEED_CAP_ingest_ga_epd_cts_animal_operations \?= (\d+)$", mk, re.M).group(1) == \
        str(G.RUN_WALL_S + 60)


@pytest.mark.parametrize("resp, why", [
    (Resp(b"", 302, {"Location": "/Account/Login"}, redirect=True), "redirect"),
    (Resp(b"x" * 10, 200, {"Content-Length": "9000000"}), "states more than"),
    (Resp(b"x" * 3_000_000), "passed"),
    (Resp(b"\xff\xfe\xfa"), "not text"),
    (Resp(b"", 503), "HTTP 503"),
])
def test_a_redirect_an_oversized_or_unreadable_answer_is_a_failed_read(monkeypatch, resp, why):
    monkeypatch.setattr(G, "http_get", lambda *a, **k: resp)
    from ingest.echo_pacing import Requests
    with pytest.raises((G.ReadError, requests.HTTPError), match=why):
        G.get_page(G.list_url(2026), Requests(5))


def test_a_bot_check_fails_the_read_with_the_transports_words(tmp_path, monkeypatch):
    from http_fallback import BotCheck

    def get(*a, **k):
        raise BotCheck("bot check at cts.gaepd.org")
    monkeypatch.setattr(G, "http_get", get)
    rc, d = run(tmp_path)
    assert d["ok"] is False and all("bot check at cts.gaepd.org" in e for e in d["meta"]["errors"][:4])


def test_the_reader_goes_through_the_shared_transport_with_its_budget(monkeypatch):
    seen = {}

    def get(url, **kw):
        seen.update(kw, url=url)
        return Resp(page("list-2027-empty.html").encode())
    monkeypatch.setattr(G, "http_get", get)
    from ingest.echo_pacing import Requests
    c = Requests(3)
    G.get_page(G.list_url(2027), c)
    assert seen["request_budget"] is c and c.made == 1 and seen["source_id"] == G.SOURCE_ID
    assert seen["headers"]["User-Agent"].startswith("Mozilla/5.0")


# ---------------------------------------------------------------- a host that gives no answer

def test_three_reads_in_a_row_with_no_answer_stop_the_run_and_keep_the_saved_records(tmp_path, monkeypatch, capsys):
    h = Host(monkeypatch)
    run(tmp_path)
    state = json.loads((tmp_path / "s.json").read_text())
    for y in range(2010, 2025):                       # years due again: more than three lists to read
        state["years"][str(y)].pop("read_at")
    (tmp_path / "s.json").write_text(json.dumps(state))
    saved = json.loads((tmp_path / "s.json").read_text())["complaints"]
    h.fail.update(G.list_url(y) for y in range(2000, 2027))
    h.seen.clear()
    capsys.readouterr()
    rc, d = run(tmp_path, "2026-12-24T15:00:00Z")
    assert G.STOP_AFTER == 3
    assert h.seen == [G.list_url(y) for y in (2026, 2025, 2024)]       # then nothing more is asked
    assert rc == 0 and d["ok"] is False and len(d["records"]) == 7
    assert json.loads((tmp_path / "s.json").read_text())["complaints"] == saved
    assert d["meta"]["queued_for_next_run"] == 14 and d["meta"]["requests"] == 3
    assert d["meta"]["errors"][0] == ("stopped after 3 reads in a row failed (ConnectionError: refused); 14 reads "
                                      "left for the next run")
    assert d["error"].startswith("stopped after 3 reads in a row failed (ConnectionError: refused)")
    line = [x for x in capsys.readouterr().out.splitlines() if x.startswith(G.SOURCE_ID)]
    assert line[-1].endswith("3 requests; stopped after 3 reads in a row failed: ConnectionError: refused")
    h.fail.clear()
    h.seen.clear()
    rc, d = run(tmp_path, "2026-12-24T16:00:00Z")          # the next run reads what was left
    assert d["ok"] is True and len([u for u in h.seen if "Search" in u]) == 17


def test_an_answer_between_failures_starts_the_count_again(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    h.fail.update(G.list_url(y) for y in (2026, 2025, 2023, 2022, 2020, 2019))
    rc, d = run(tmp_path)
    assert len([u for u in h.seen if "Search" in u]) == 27 and not any(e.startswith("stopped") for e in
                                                                       d["meta"]["errors"])


@pytest.mark.parametrize("failure", [
    lambda: requests.HTTPError("HTTP 503", response=type("R", (), {"status_code": 503})()),
    lambda: __import__("http_fallback").BotCheck("bot check at cts.gaepd.org"),
])
def test_an_error_status_and_a_bot_check_count_toward_the_stop(tmp_path, monkeypatch, failure):
    seen = []

    def get(url, **kw):
        seen.append(url)
        raise failure()
    monkeypatch.setattr(G, "http_get", get)
    rc, d = run(tmp_path)
    assert len(seen) == 3 and d["meta"]["errors"][0].startswith("stopped after 3 reads in a row failed (")
    assert d["meta"]["queued_for_next_run"] == 24


def test_the_stop_line_comes_first_after_earlier_failures_between_answers(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    # eleven failures, each followed by an answer (2026, 2024 ... 2006), then three in a row (2004, 2003, 2002)
    h.fail.update(G.list_url(y) for y in [*range(2026, 2005, -2), 2004, 2003, 2002])
    rc, d = run(tmp_path)
    assert len([u for u in h.seen if "Search" in u]) == 25 and d["meta"]["queued_for_next_run"] == 2
    assert d["meta"]["errors"][0].startswith("stopped after 3 reads in a row failed (ConnectionError: refused)")
    assert d["error"].startswith("stopped after 3 reads in a row failed")
    assert sum(e.startswith("list ") for e in d["meta"]["errors"]) == 14


def test_pages_that_get_no_answer_stop_the_run_too(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    h.fail.update(G.DETAIL_URL.format(cid=c) for c in IDS_2026)
    rc, d = run(tmp_path)
    assert [u.rsplit("/", 1)[1] for u in h.seen if "/Complaint/" in u] == IDS_2026[:3]
    assert d["meta"]["queued_for_next_run"] == 4 and d["ok"] is False


def test_pages_that_answer_but_cannot_be_read_never_stop_the_run(tmp_path, monkeypatch):
    h = Host(monkeypatch, pages={c: "<main>a page laid out anew</main>" for c in IDS_2026})
    rc, d = run(tmp_path)
    assert [u.rsplit("/", 1)[1] for u in h.seen if "/Complaint/" in u] == IDS_2026
    assert not any(e.startswith("stopped") for e in d["meta"]["errors"])


class Wire:
    """The runner's view of cts.gaepd.org through the shared transport (common.http_get, with three proxies a tier):
    every direct request gets no connection; `proxied` answers each proxied request (an exception or a response).
    Each call moves the clock on by what it costs: the connect timeout for a failed connection, the connect and read
    timeouts for a request left unanswered after it was sent, half a second for an answer."""

    def __init__(self, clock, proxied):
        self.clock, self.proxied, self.calls = clock, proxied, []

    def __call__(self, url, **kw):
        connect, read = kw["timeout"]
        port = kw["proxies"]["https"].rsplit(":", 1)[1] if "proxies" in kw else None
        self.calls.append((port or "direct", url))
        if port is None:
            self.clock.t += connect
            raise requests.ConnectTimeout(request=requests.Request("GET", url))
        answer = self.proxied(port, url)
        if isinstance(answer, requests.ReadTimeout):
            self.clock.t += connect if getattr(answer, "connecting", False) else connect + read
            raise answer
        if isinstance(answer, Exception):
            self.clock.t += connect
            raise answer
        self.clock.t += 0.5
        return answer
    http_method = "GET"


@pytest.fixture
def transport(monkeypatch, tmp_path):
    """The shared transport with synthetic proxies: three in each tier, as Webshare's plans give."""
    import common
    import http_fallback as hf
    monkeypatch.setenv("WEBSHARE_API", "synthetic-api-value")
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(hf, "RESIDENTIAL_HOSTS", tmp_path / "no-residential-hosts.json")
    monkeypatch.setattr(hf, "RESIDENTIAL_DIR", tmp_path / "proxy-residential")
    monkeypatch.setattr(hf, "_announced_here", set(), raising=False)
    hf._hosts_cache.clear()
    state = hf.ProxyState(limit=300_000_000)
    state.loaded = True
    state.proxies = {"proxy-datacenter": "http://synthetic-user:synthetic-pass@192.0.2.90:18888",
                     "proxy-isp": "http://synthetic-user:synthetic-pass@192.0.2.91:18889"}
    state.spares = {"proxy-datacenter": ["http://dc-user-2:dc-pass-2@192.0.2.92:18890",
                                         "http://dc-user-3:dc-pass-3@192.0.2.93:18891"],
                    "proxy-isp": ["http://isp-user-2:isp-pass-2@192.0.2.94:18892",
                                  "http://isp-user-3:isp-pass-3@192.0.2.95:18893"]}
    monkeypatch.setattr(hf, "_state", state)
    for memory in (hf._route, hf._barriers, hf._withheld, hf._pins):
        memory.set({})
    monkeypatch.setattr(G, "http_get", common.http_get)
    yield hf, state
    for memory in (hf._route, hf._barriers, hf._withheld, hf._pins):
        memory.set({})


DATA_CENTRE, ISP = {"18888", "18890", "18891"}, {"18889", "18892", "18893"}


def served(url):
    from test_http_fallback import response
    m = re.search(r"DateFrom=(\d{4})", url)
    if m:
        body = page("list-2026.html") if m.group(1) == "2026" else page("list-2027-empty.html")
    else:
        body = page(f"c-{url.rsplit('/', 1)[1]}.html")
    return response(body=body.encode(), url=url)


def main_with(tmp_path, wire):
    return G.main(["--at", AT, "--state", str(tmp_path / "s.json"), "--out", str(tmp_path / "out.json"),
                   "--raw-dir", str(tmp_path / "raw")], get=wire)


def test_a_run_whose_every_request_fails_stops_after_three_reads_in_under_three_minutes(tmp_path, transport, monkeypatch,
                                                                                       capsys):
    assert G.TIMEOUT == (10, 30)
    clock = Clock(monkeypatch, 0)
    wire = Wire(clock, lambda port, url: requests.ConnectTimeout(request=requests.Request("GET", url)))
    assert main_with(tmp_path, wire) == 1
    d = json.loads((tmp_path / "out.json").read_text())
    # the first list: direct, three data-centre proxies, three ISP proxies; then no proxy connects to the host and
    # each of the next two lists is one direct request
    assert [p for p, _ in wire.calls] == ["direct", "18888", "18890", "18891", "18889", "18892", "18893",
                                          "direct", "direct"]
    assert d["meta"]["requests"] == 9 and d["ok"] is False and d["records"] == []
    assert clock.t <= 180                                         # 105 s: 3 x 10 s direct, 6 x (2 + 10) s, 3 x 1 s
    # the transport's own words: the first list's tries ended with no proxy connecting, the next two had the direct
    # read's error (a library's timeout names its host on the runner; this one is raised by the test)
    assert d["meta"]["errors"][1:4] == ["list 2026: ProxyFetchError: timeout at cts.gaepd.org",
                                        "list 2025: ConnectTimeout: timeout", "list 2024: ConnectTimeout: timeout"]
    line = [x for x in capsys.readouterr().out.splitlines() if x.startswith(G.SOURCE_ID)][-1]
    assert line.endswith("9 requests; stopped after 3 reads in a row failed: ConnectTimeout: timeout")


def test_a_run_whose_proxied_requests_go_unanswered_after_they_are_sent_stops_in_under_three_minutes(
        tmp_path, transport, monkeypatch):
    clock = Clock(monkeypatch, 0)
    wire = Wire(clock, lambda port, url: requests.ReadTimeout())         # sent, then no answer: never retried
    assert main_with(tmp_path, wire) == 1
    assert [p for p, _ in wire.calls] == ["direct", "18888"] * 3
    assert json.loads((tmp_path / "out.json").read_text())["meta"]["requests"] == 6
    assert clock.t <= 180                                         # 3 x (10 + 2 + 10 + 30 + 1) s = 159 s


def test_the_runners_failed_run_replayed_reads_through_the_isp_tier(tmp_path, transport, monkeypatch):
    # Refresh 51370710637: no direct connection; each data-centre proxy did not answer the CONNECT request within the
    # connect timeout (urllib3 called it a read timeout, and the tries ended there); the ISP tier reads the host.
    from test_http_fallback_boundary import stalled
    hf, state = transport
    clock = Clock(monkeypatch, 0)
    stalls = {}

    def proxied(port, url):
        if port in DATA_CENTRE:
            if port not in stalls:
                stalls[port] = stalled("proxy never answers the CONNECT request", None)[0]   # a real stall
                stalls[port].connecting = True
            return stalls[port]
        return served(url)
    wire = Wire(clock, proxied)
    assert main_with(tmp_path, wire) == 0
    d = json.loads((tmp_path / "out.json").read_text())
    assert d["ok"] is True and len(d["records"]) == 7 and len(d["meta"]["years_read"]) == 27
    ports = [p for p, _ in wire.calls]
    # 34 reads: the first tries the three data-centre proxies once; every read is direct, then the ISP proxy
    assert ports[:5] == ["direct", "18888", "18890", "18891", "18889"] and ports[5:] == ["direct", "18889"] * 33
    assert d["meta"]["requests"] == 71 == len(ports) and d["meta"]["fetch_route"] == "proxy-isp"
    assert state.unreachable("cts.gaepd.org") == {"proxy-datacenter": [0, 1, 2]}
    assert clock.t < G.RUN_WALL_S          # 495 s: 34 x (10 s direct + 2 s + 0.5 s + 1 s), and 3 x (2 + 10) s once


def test_offline_pages_replay_a_run(tmp_path):
    out = tmp_path / "o.json"
    args = ["--at", AT, "--state", str(tmp_path / "s.json"), "--out", str(out), "--list-file",
            f"2026={FIX / 'list-2026.html'}"]
    for c in IDS_2026:
        args += ["--page-file", f"{c}={FIX / f'c-{c}.html'}"]
    assert G.main(args) == 0
    d = json.loads(out.read_text())
    assert d["ok"] is True and len(d["records"]) == 7 and d["meta"]["requests"] == 0


# ---------------------------------------------------------------- status

def moved(r: dict, **kw) -> dict:
    out = copy.deepcopy(r)
    out["raw"] = {**out["raw"], "state": "MA"}
    out.update(kw)
    return out


def build(records, monkeypatch):
    monkeypatch.setattr(S, "_RULES", RULES)
    w = world(tmp_events(records))
    w["reaches"] = {}
    return S.build(now=NOW, write=False, state_outlines=_ma(), **w)


def test_status_a_complaint_on_a_named_water_colours_nothing(monkeypatch):
    c = with_actions("The complainant stated that manure entered Example Creek.")
    r = moved(c, reported_at=iso(NOW - 2 * D), water_slugs=["other-pond-ma"], water_match="name")
    assert S.event_intervals(r, "MA", NOW) == []
    st, _ = build([r], monkeypatch)
    assert st["waters"].get("other-pond-ma", {}).get("status", "grey") == "grey"
    assert st["placements"][r["event_id"]]["unconfirmed_complaint"]["label"] == "complaint, not confirmed"


def test_status_epds_finding_on_a_named_water_takes_the_farm_caution(monkeypatch):
    a = with_actions("We found manure flowing into Example Pond.")
    r = moved(a, reported_at=iso(NOW - 2 * D), water_slugs=["other-pond-ma"], water_match="name")
    st, _ = build([r], monkeypatch)
    assert st["waters"]["other-pond-ma"]["status_by_category"]["farm"] == "yellow"


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_step_list_law_and_register_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    y = (root / "data" / "sources" / f"{G.SOURCE_ID}.yaml").read_text()
    assert f'id: "{G.SOURCE_ID}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["GA"]' in y
    assert G.SCOPE_QUOTE in y and G.SCOPE_URL in y and "farm waste complaint" in y
    assert "ga_epd_cts_animal_operations (EPD's Complaint Tracking" in (root / "Makefile").read_text()
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert law["GA"]["read_by_site"] == [G.SOURCE_ID] and law["GA"]["published"] == "complaints_only"
    reg = json.loads((root / "data" / "notice-channels" / "ga.json").read_text())["channels"]
    rows = [c for c in reg if G.SOURCE_ID in (c.get("sources") or [])]
    assert [c["id"] for c in rows] == ["ga-epd-cts-complaints-animal-operations"]
    assert rows[0]["feed_source_id"] == G.SOURCE_ID and "farm waste complaint" in rows[0]["note"]


def test_the_fixtures_carry_no_real_contact():
    for p in FIX.glob("*.html"):
        t = p.read_text(encoding="utf-8")
        assert all(m.endswith("@example.org") for m in re.findall(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", t)), p.name
        assert all(re.search(r"555-01\d\d$", m) for m in re.findall(r"\b\d{3}-\d{3}-\d{4}\b", t)), p.name
        for tag in re.findall(r"<input\b[^>]*>", t, re.I):
            attrs = {k.lower(): v1 or v2 or v3 for k, v1, v2, v3 in
                     re.findall(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", tag)}
            if attrs.get("name") == "__RequestVerificationToken":
                assert attrs.get("value") == "DUMMY-FORM-TOKEN", p.name
        if p.name.startswith("list-"):
            assert 'value="DUMMY-FORM-TOKEN"' in t, p.name
        assert not re.search(r"CfDJ8\w{20,}|\.AspNetCore\.|Set-Cookie", t), p.name


def test_what_a_complaint_was_about_is_never_epds_finding():
    r = with_actions("I met with Mr. Example at his property to investigate the complaint of a CAFO operation that had "
                     "flooded from all of the recent rain and washed the hog feces off his property and in to the "
                     "nearby creek. The hog pen was no longer flooded at the time of my visit.")
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
    r = with_actions("There had been a report of a suspect discharge into Example Creek originating from the dairy. The "
                     "discharge was determined to be returning creek water and not a concern.")
    assert r["farm"]["water_reached"] == "not stated" and r["waterbody_text"] is None
    r = with_actions("We investigated the complaint about manure in Example Creek and observed manure entering Example "
                     "Creek from the barn lot.")
    assert r["farm"]["record_kind"] == "agency_record" and r["waterbody_text"] == "Example Creek"
