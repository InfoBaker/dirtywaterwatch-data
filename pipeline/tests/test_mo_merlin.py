"""Missouri DNR's Environmental Incident Search (MERLIN), material "Water Pollutant-Animal Waste" (ingest/
mo_dnr_merlin.py). The files in fixtures/mo_dnr_merlin/ are real reads of apps5.mo.gov (2026-12-21): the search
answer for material 253 (all 38 incidents) and 13 incident pages, whole. Telephone numbers are replaced by dummy ones
(573-555-01NN) and e-mail addresses by dummy ones (personNN@example.org) in every file, and the page monitor's request
ids by zeros. Run from pipeline/: python -m pytest tests/test_mo_merlin.py -q
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import mo_dnr_merlin as M  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "mo_dnr_merlin"
AT = "2026-12-21T21:00:00Z"
PAGES = ("4212", "1482", "881", "2839", "4282", "4222", "1545", "3185", "3153", "2023", "2305", "114", "106")


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError(f"no network in tests: {a}")
    monkeypatch.setattr(M, "http_get", refuse)
    monkeypatch.setattr(M.requests, "post", refuse)
    monkeypatch.setattr(M.time, "sleep", lambda s: None)


def listing() -> str:
    return (FIX / "listing.html").read_text(encoding="utf-8")


def page(iid: str) -> str:
    return (FIX / f"incident-{iid}.html").read_text(encoding="utf-8")


# ---------------------------------------------------------------- the listing

def test_listing_reads_every_row_as_written():
    rows = M.parse_listing(listing())
    assert len(rows) == 38
    assert rows[0] == {"iid": "106", "number": "211223-0831-TGR",
                       "address": "35710 East 161st Street, Pleasant Hill, MO, 64080, Cass", "cause": "Other",
                       "report_date": "12/23/21", "report_day": "2021-12-23"}
    last = rows[-1]
    assert (last["iid"], last["number"], last["cause"], last["report_day"]) == \
        ("4282", "261013-1244-MES", "Equipment Malfunction/Failure", "2026-10-13")
    assert len({r["iid"] for r in rows}) == 38
    assert min(r["report_day"] for r in rows) == "2021-12-23" and max(r["report_day"] for r in rows) == "2026-10-13"


@pytest.mark.parametrize("change, why", [
    (lambda t: t.replace('id="searchResults"', 'id="results"'), "no results table"),
    (lambda t: t.replace("</tbody>", ""), "not complete"),
    (lambda t: t.replace("<th scope=\"col\">Incident Cause</th>", "<th scope=\"col\">Cause</th>"), "columns changed"),
    (lambda t: t.replace("<td>Other</td>", "", 1), "four cells"),
])
def test_a_listing_in_another_form_is_a_failed_read(change, why):
    with pytest.raises(ValueError, match=why):
        M.parse_listing(change(listing()))


def test_a_listing_link_outside_the_rows_read_is_a_failed_read():
    t = listing().replace("</tbody>", '<tr><td colspan="4"><a href="/merlin/publicIncidentDetails_find.action?'
                                      'incidentId=9999">more</a></td></tr></tbody>')
    with pytest.raises(ValueError):
        M.parse_listing(t)


def test_two_digit_years_are_this_century():
    assert M.four_digit("9/20/26") == "9/20/2026"
    assert M.report_day("12/23/21") == "2021-12-23"
    assert M.report_day("") is None and M.report_day("unknown") is None


# ---------------------------------------------------------------- the incident page

def test_swine_cafo_page_fields_as_written():
    f = M.parse_incident(page("4212"))
    assert f["number"] == "260920-1500-CDW"
    assert (f["discovery_date"], f["discovery_time"]) == ("9/20/26", "3:00:00 PM")
    assert (f["report_date"], f["report_time"]) == ("9/20/26", "3:00:00 PM")
    assert (f["incident_range"], f["incident_time"]) == ("9/20/26", "3:00:00 PM")
    assert (f["address"], f["city"], f["state"], f["county"], f["region"]) == \
        ("13134 Poinsettia Trail", "Livonia", "MO", "Putnam", "NERO")
    assert f["property_use"] == "Agricultural Facility-Concentrated Animal Feeding Operation-Swine"
    assert (f["cause"], f["party"], f["party_contact"]) == ("Blockage/Bypass", "Unknown", "Unknown Unknown")
    assert (f["lat"], f["lon"]) == ("40.54160955", "-92.76325391")
    assert len(f["texts"]) == 2
    assert f["texts"][0].startswith("Steven Moss with the Missouri Department of Natural Resource (MoDNR) conducted")
    assert "a nearby CAFO had discharged their waste into Turkey Creek" in f["texts"][0]
    assert f["texts"][1].startswith("Montana Homann contacted the spill line")
    assert f["field_data"] is None and f["documents"] == []


def test_a_page_with_a_material_line_and_its_quantity():
    f = M.parse_incident(page("1545"))
    fd = f["field_data"]
    assert fd["materials"] == [
        {"material": "Combustible Liquid-Diesel Fuel", "quantity": "15", "units": "Gallons",
         "comments": "less than 15 gallons"},
        {"material": "Water Pollutant - Animal Waste", "quantity": "50", "units": "gallons",
         "comments": "less than 50 gallons total"}]
    assert fd["product_released"] == "Yes"
    assert len(fd["observations"]) == 2 and fd["observations"][1]["work_date"] == "8/30/23"
    assert [c["phone"] for c in fd["contacts"]] == ["573-555-0104", "573-555-0105"]
    assert len(fd["photos"]) == 6 and fd["photos"][0] == "photoorder_1.jpg"


def test_a_page_with_no_incident_date_or_time():
    f = M.parse_incident(page("3185"))
    assert (f["incident_range"], f["incident_time"]) == ("", "")
    assert (f["discovery_date"], f["discovery_time"]) == ("7/28/25", "5:00:00 PM")
    assert f["field_data"]["materials"] == [
        {"material": "Water Pollutant - Animal Waste", "quantity": "unknown", "units": "unknown",
         "comments": "Hog waste was being released for up to two weeks, unsure on the quantity released"}]
    assert f["field_data"]["observations"][0]["observation"].startswith("State On Scene Coordinators (SOSCs)")


def test_documents_are_read_as_written():
    assert M.parse_incident(page("881"))["documents"] == [
        {"date": "11/30/2022", "name": "Disposal Manifest.pdf"}, {"date": "11/08/2022", "name": "Site Map.pdf"},
        {"date": "11/01/2022", "name": "Incident Map.pdf"}]
    assert M.parse_incident(page("4222"))["documents"] == []


def test_every_saved_page_reads():
    for iid in PAGES:
        f = M.parse_incident(page(iid))
        assert f["number"] and f["texts"], iid


@pytest.mark.parametrize("change, why", [
    (lambda t: t.replace("<b>Property Use</b>", "<b>Use</b>"), "Property Use"),
    (lambda t: t.replace("<b>Latitude</b>", "<b>Lat</b>"), "Latitude"),
    (lambda t: t.replace("Field Data Details", "Field Data"), "Field Data Details"),
    (lambda t: t.replace("<h1>Incident Report</h1>", "<h1>Please wait</h1>").replace("Incident Report", ""),
     "not a MERLIN incident page"),
])
def test_an_incident_page_in_another_form_is_a_failed_read(change, why):
    with pytest.raises(ValueError, match=why):
        M.parse_incident(change(page("4212")))


def test_a_material_table_whose_head_changed_is_a_failed_read():
    t = page("1545").replace("\t\t\t\t\t\t\t\tQuantity\n", "\t\t\t\t\t\t\t\tAmount\n", 1)
    assert t != page("1545")
    with pytest.raises(ValueError, match="materials"):
        M.parse_incident(t)


def test_a_re_read_that_reads_less_keeps_the_saved_values():
    saved = M.parse_incident(page("881"))
    poorer = dict(saved, texts=saved["texts"][1:], documents=[], lat="", report_date="",
                  field_data=dict(saved["field_data"], observations=[]))
    M.keep_saved(poorer, saved)
    assert poorer["texts"] == saved["texts"] and poorer["documents"] == saved["documents"]
    assert (poorer["lat"], poorer["report_date"]) == (saved["lat"], saved["report_date"])
    assert poorer["field_data"] == saved["field_data"]
    assert set(poorer["kept_fields"]) == {"texts", "documents", "lat", "report_date", "field_data"}
    richer = dict(saved, texts=["A new text."] + saved["texts"], cause="Other")
    M.keep_saved(richer, saved)
    assert len(richer["texts"]) == 3 and richer["cause"] == "Other" and "kept_fields" not in richer
    first = dict(saved)
    M.keep_saved(first, None)
    assert "kept_fields" not in first


def test_an_observation_cell_whose_class_changed_is_a_failed_read():
    t = page("3185").replace('<div class="col-lg-7 col-md-7 col-sm-12 text-left">',
                             '<div class="col-lg-8 col-md-7 col-sm-12 text-left">', 2)
    with pytest.raises(ValueError, match="observations"):
        M.parse_incident(t)


def test_a_narrative_cell_whose_class_changed_is_a_failed_read():
    t = page("4212").replace('class="col-xl-8 col-lg-8 col-md-8 col-sm-8 text-left"',
                             'class="col-xl-9 col-lg-8 col-md-8 col-sm-8 text-left"')
    with pytest.raises(ValueError, match="Additional Details"):
        M.parse_incident(t)


def test_a_page_cut_short_is_a_failed_read():
    t = page("881")
    with pytest.raises(ValueError, match="cut short"):
        M.parse_incident(t[:t.index("Documents Added to Incident") + len("Documents Added to Incident")])
    with pytest.raises(ValueError, match="cut short"):
        M.parse_incident(t[:t.rindex("</html>")])


def test_a_document_row_the_reader_cannot_read_is_a_failed_read():
    t = page("881").replace("11/30/2022", "30 Nov 2022", 1)
    with pytest.raises(ValueError, match="documents"):
        M.parse_incident(t)


def test_a_material_row_the_reader_cannot_read_is_a_failed_read():
    t = page("1545").replace('<div class="col-lg-1 col-md-1 col-sm-12 text-left">',
                             '<div class="col-lg-1 col-md-2 col-sm-12 text-left">', 2)
    with pytest.raises(ValueError, match="materials"):
        M.parse_incident(t)


def test_a_renamed_heading_or_a_new_block_is_a_failed_read():
    with pytest.raises(ValueError, match="outside the fields"):
        M.parse_incident(page("4212").replace(">Additional Details<", ">Additional Information<"))
    block = '<div class="row"><div class="col-12">Inspection summary: the lagoon was pumped down.</div></div>\n</form>'
    with pytest.raises(ValueError, match="outside the fields"):
        M.parse_incident(page("4212").replace("</form>", block, 1))
    head = '<h1>Incident Report</h1>\n<div class="subHeading">Inspection</div><p>The lagoon was pumped down.</p>'
    with pytest.raises(ValueError, match="outside the fields"):
        M.parse_incident(page("2839").replace("<h1>Incident Report</h1>", head, 1))
    with pytest.raises(ValueError, match="outside the fields"):
        M.parse_incident(page("881").replace(">Weather Condition:<", ">Sky Condition:<"))


def test_every_word_of_each_saved_page_is_read():
    for iid in PAGES:
        M.check_accounted(page(iid), M.parse_incident(page(iid)))


def test_a_field_data_label_reads_every_value_cell_after_it():
    fd = M.parse_incident(page("881"))["field_data"]
    assert (fd["eer_time_on_scene"], fd["contractor_time_on_scene"]) == ("11/1/22 11/1/22 16:00", "11/1/22 17:30")
    assert M.parse_incident(page("1545"))["field_data"]["contractor_time_on_scene"] is None


OBSERVATION_881 = "A truck carrying chicken manure overturned and over half the load was released to the embankment"


def _observation_blanked(text: str = "") -> str:
    t = page("881")
    i = t.index(OBSERVATION_881)
    j = t.index("</div>", i)
    return t[:i] + text + t[j:]


def test_a_re_read_keeps_a_cell_emptied_in_a_row_that_survives():
    saved = M.parse_incident(page("881"))
    poorer = M.parse_incident(_observation_blanked())
    obs = poorer["field_data"]["observations"]
    assert obs[0]["observation"] == "" and obs[0]["work_date"] == "11/1/22"
    assert M.make_record("881", poorer, row_of("881"), AT)["farm"]["water_reached"] == "not stated"
    M.keep_saved(poorer, saved)
    assert poorer["field_data"]["observations"] == saved["field_data"]["observations"]
    assert poorer["kept_fields"] == {"field_data": "a value or a cell empty on this read"}
    e = M.make_record("881", poorer, row_of("881"), AT)
    assert e["farm"]["water_reached"] == "yes" and "made it into the creek" in e["farm"]["water_reached_words"]
    # a text that reads anew is taken; a value emptied outside the tables is kept too
    edited = M.parse_incident(_observation_blanked("The load was removed."))
    M.keep_saved(edited, saved)
    assert edited["field_data"]["observations"][0]["observation"] == "The load was removed."
    assert "kept_fields" not in edited
    no_weather = M.parse_incident(page("881").replace("\t\t\t\t\t\t\tSunny\n", "\t\t\t\t\t\t\t\n", 1))
    assert no_weather["field_data"]["weather"] is None
    M.keep_saved(no_weather, saved)
    assert no_weather["field_data"]["weather"] == "Sunny" and "field_data" in no_weather["kept_fields"]


def test_a_document_cell_emptied_in_a_row_that_survives_is_kept():
    saved = M.parse_incident(page("881"))
    poorer = copy.deepcopy(saved)
    poorer["documents"][0]["name"] = ""
    M.keep_saved(poorer, saved)
    assert poorer["documents"] == saved["documents"] and poorer["kept_fields"] == {"documents": "a cell empty on this read"}


# ---------------------------------------------------------------- the state and the budget

def test_listing_fold_queues_new_marks_changed_and_unlisted():
    rows = M.parse_listing(listing())
    st: dict = {}
    assert M.fold_listing(st, rows, AT) == 38
    assert M.fold_listing(st, rows, AT) == 0
    st["incidents"]["4212"].update(read_at=AT, fields={"number": "x"})
    st["incidents"]["4282"].update(read_at=AT, fields={"number": "y"})
    later = "2026-12-22T21:00:00Z"
    rows2 = [dict(r, cause="Other") if r["iid"] == "4212" else r for r in rows if r["iid"] != "4282"]
    M.fold_listing(st, rows2, later)
    assert st["incidents"]["4212"].get("changed") is True
    assert st["incidents"]["4282"]["unlisted_since"] == later
    assert st["incidents"]["4282"]["fields"] == {"number": "y"}            # the record stays
    M.fold_listing(st, rows, later)
    assert "unlisted_since" not in st["incidents"]["4282"]


def test_a_short_listing_is_a_failed_read():
    rows = M.parse_listing(listing())
    st: dict = {}
    M.fold_listing(st, rows, AT)
    with pytest.raises(ValueError, match="short answer"):
        M.check_listing_size(st, rows[:18])
    M.check_listing_size(st, rows[:19])


def test_budget_new_incidents_newest_first_never_more_than_twenty():
    st: dict = {}
    M.fold_listing(st, M.parse_listing(listing()), AT)
    first = M.pages_to_read(st, AT, M.PAGE_BUDGET)
    assert len(first) == 20 and first[0] == "4282" and first[1] == "4222"
    for iid in first:
        st["incidents"][iid]["read_at"] = AT
    second = M.pages_to_read(st, AT, M.PAGE_BUDGET)
    assert len(second) == 18 and not set(first) & set(second)
    for iid in second:
        st["incidents"][iid]["read_at"] = AT
    assert M.pages_to_read(st, AT, M.PAGE_BUDGET) == []
    assert M.pages_to_read(st, AT, 10 ** 6) == []
    st["incidents"]["106"]["changed"] = True
    assert M.pages_to_read(st, AT, M.PAGE_BUDGET) == ["106"]


def test_new_incidents_come_before_retries_and_retries_take_at_most_half_while_one_waits():
    st: dict = {}
    M.fold_listing(st, M.parse_listing(listing()), AT)
    inc = st["incidents"]
    ids = sorted(inc, key=int)
    for iid in ids[:-1]:                                                   # every incident but 4282 read, then failed
        inc[iid].update(read_at=AT, fields={"number": "x"})
        M.note_failure(inc[iid], AT)
    later = "2026-12-21T23:00:00Z"
    q = M.pages_to_read(st, later, M.PAGE_BUDGET)
    assert q[0] == "4282" and len(q) == 1 + M.PAGE_BUDGET // 2           # the new incident, then ten retries
    assert len(M.pages_to_read(st, later, 1)) == 1 and M.pages_to_read(st, later, 1) == ["4282"]
    inc["4282"].update(read_at=AT, fields={"number": "y"})                 # no new incident waits: retries fill it
    assert len(M.pages_to_read(st, later, M.PAGE_BUDGET)) == M.PAGE_BUDGET


def test_failed_reads_back_off_and_stop():
    st: dict = {}
    M.fold_listing(st, M.parse_listing(listing()), AT)
    r = st["incidents"]["4212"]
    M.note_failure(r, AT)
    assert "4212" not in M.pages_to_read(st, AT, 100)                     # waits an hour
    later = M.pages_to_read(st, "2026-12-21T22:00:00Z", 100)
    assert later.index("4212") == 37                                       # then right after the 37 new incidents
    for _ in range(M.MAX_READ_FAILURES - 1):
        M.note_failure(r, AT)
    assert r.get("unread_failing") == AT
    assert "4212" not in M.pages_to_read(st, "2026-12-22T21:00:00Z", 100)
    assert M.pages_to_read(st, "2026-12-28T21:00:00Z", 100)[-1] == "4212"  # once a week, last
    read = copy.deepcopy(st["incidents"]["4282"])
    read.update(read_at=AT, fields={"number": "x"})
    for _ in range(M.MAX_READ_FAILURES):
        M.note_failure(read, AT)
    assert read.get("not_reread") == AT and read["fields"] == {"number": "x"}
    M.note_success(r)
    assert not any(k in r for k in ("failures", "failed_at", "unread_failing", "retry"))


# ---------------------------------------------------------------- the record

def fields(iid: str) -> dict:
    return M.parse_incident(page(iid))


def row_of(iid: str) -> dict:
    return next(r for r in M.parse_listing(listing()) if r["iid"] == iid)


def rec(iid: str, f: dict | None = None) -> dict | None:
    return M.make_record(iid, f or fields(iid), row_of(iid), AT)


def test_swine_cafo_discharge_into_a_creek_with_a_fish_kill():
    e = rec("4212")
    assert e["event_id"] == "mo-dnr-merlin-animal-waste:4212" and e["event_type"] == "farm_release"
    assert e["status"] == "unknown" and e["authority"] == M.AUTHORITY
    assert e["source_url"] == "https://apps5.mo.gov/merlin/publicIncidentDetails_find.action?incidentId=4212"
    assert (e["started_at"], e["time_precision"], e["reported_at"], e["ended_at"]) == \
        ("2026-09-20T15:00:00-05:00", "minute", "2026-09-20T15:00:00-05:00", None)
    assert (e["lat"], e["lon"], e["coord_source"]) == (40.54160955, -92.76325391, "source")
    assert e["waterbody_text"] == "Turkey Creek"
    fm = e["farm"]
    assert fm["record_kind"] == "agency_record"
    assert fm["water_reached"] == "yes" and "discharged their waste into Turkey Creek" in fm["water_reached_words"]
    assert fm["fish_kill"] is True
    assert (fm["animal"], fm["animal_basis"]) == \
        ("swine", 'the Property Use: "Agricultural Facility-Concentrated Animal Feeding Operation-Swine"')
    assert fm["material_as_written"] == "Water Pollutant-Animal Waste" and fm["cause_as_written"] == "Blockage/Bypass"
    assert "facility_as_written" not in fm                                 # the party is "Unknown"
    assert e["raw"]["reached_water"] is True
    assert e["raw"]["incident_number"] == "260920-1500-CDW" and e["raw"]["county"] == "Putnam County"
    assert e["raw"]["farm_rule"]["rule"] == "operation waste"
    assert e["raw"]["texts"][1].startswith("Montana Homann contacted the spill line")     # callers as posted


def test_a_haulers_road_spill():
    e = rec("1482")
    assert e["raw"]["farm_rule"]["rule"] == "livestock waste" and e["raw"]["property_use"] == "Road/Highway/ROW"
    fm = e["farm"]
    assert (fm["animal"], fm["animal_basis"]) == ("swine", 'the narrative: "swine manure"')
    assert fm["water_reached"] == "not stated" and "reached_water" not in e["raw"]
    assert "facility_as_written" not in fm and e["raw"]["responsible_party"] == \
        "Bio-Resources Application Management LLC"
    assert (e["started_at"], e["reported_at"]) == ("2023-08-03T11:00:00-05:00", "2023-08-03T11:55:00-05:00")
    e = rec("881")
    fm = e["farm"]
    assert e["raw"]["farm_rule"]["rule"] == "livestock waste" and fm["animal"] == "poultry"
    assert fm["water_reached"] == "yes" and fm["water_reached_words"] == \
        "Some of the chicken manure made it into the creek"
    assert e["material"] == "Combustible Liquid-Diesel Fuel; Oil-Used; Water Pollutant - Animal Waste"
    assert fm["material_as_written"] == "Water Pollutant - Animal Waste"


def test_a_denial_is_no_and_lists_the_record_with_its_words():
    e = rec("2839")
    assert e["farm"]["water_reached"] == "no" and e["raw"]["reached_water"] is False
    assert e["raw"]["_no_water_reason"] == 'the report says: "There are no waterways impacted"'
    assert "drain_entered_words" not in e["farm"] and e["waterbody_text"] is None


def test_processing_waste_is_not_kept_and_is_counted():
    for iid in ("4282", "4222"):
        assert rec(iid) is None, iid
        c = M.farm_class(fields(iid))
        assert c["reason"] == "processing_or_packing_waste", iid
    assert M.farm_class(fields("4282"))["words"] == ["lift station", "Foods"]
    assert M.farm_class(fields("1545"))["reason"] == "processing_or_packing_waste"
    assert M.farm_class(fields("2305"))["reason"] == "carcasses"


@pytest.mark.parametrize("party", ["Tyson Foods Inc.", "Tyson", "Unknown", ""])
def test_a_plants_lift_station_wastewater_is_not_kept_whoever_the_party_is(party):
    f = dict(fields("4282"), party=party)
    assert M.farm_class(f)["kept"] is False and M.make_record("4282", f, row_of("4282"), AT) is None


@pytest.mark.parametrize("iid, kept, rule", [
    ("4212", True, "operation waste"), ("2839", True, "livestock waste"), ("2023", True, "livestock waste"),
    ("106", True, "livestock waste"), ("1482", True, "livestock waste"), ("881", True, "livestock waste"),
    ("3153", True, "livestock waste"), ("3185", True, "livestock waste"), ("114", True, "livestock waste"),
    ("4282", False, None), ("4222", False, None), ("1545", False, None), ("2305", False, None)])
def test_the_rule_on_each_saved_page(iid, kept, rule):
    c = M.farm_class(fields(iid))
    assert (c["kept"], c["rule"]) == (kept, rule)


@pytest.mark.parametrize("use, text, party, kept", [
    # a lagoon or wastewater is livestock waste by a livestock source in its own clause or a Property Use that names
    # a livestock CAFO; "Agricultural Facility-Other" and the party's name supply none
    ("Agricultural Facility-Concentrated Animal Feeding Operation-Swine", "The lagoon overflowed into the ditch.",
     "Smith Farms", True),
    ("Agricultural Facility-Other", "The lagoon overflowed into the ditch.", "Smith Farms", False),
    ("Agricultural Facility-Other", "The hog farm's lagoon overflowed into the ditch.", "Smith Farms", True),
    ("Agricultural Facility-Concentrated Animal Feeding Operation-Swine",
     "Wastewater was land applied on frozen ground.", "Smith Farms", True),
    ("Agricultural Facility-Other", "Wastewater was land applied on frozen ground.", "Smith Farms", False),
    ("Agricultural Facility-Other", "Wastewater from the dairy was land applied on frozen ground.", "Smith Farms", True),
    ("Agricultural Facility-Other", "A lift station released 2,000 gallons of wastewater.", "Example Foods Inc.",
     False),
    ("Agricultural Facility-Other", "Blood waste overflowed a tank while land applying.", "Smith Farms", False),
    ("Agricultural Facility-Other", "Two dead cows were found in the pond.", "Smith Farms", False),
    ("Road/Highway/ROW", "A tanker hauling dairy manure overturned.", "Example Trucking", True),
    ("Road/Highway/ROW", "A trailer of poultry litter spilled on the shoulder.", "Example Trucking", True),
    ("Road/Highway/ROW", "A tanker hauling chicken process water overturned.", "Example Trucking", False),
    ("Road/Highway/ROW", "An unknown truck released wastewater along the road.", "Unknown", False),
    ("Water-River/Stream/Creek/Ditch", "Cattle manure was seen in the creek.", "Unknown", True),
    ("Agricultural Facility-Other", "Dead cattle were found in Turkey Creek. No manure was released.", "Smith Farms",
     False),
    ("Water-River/Stream/Creek/Ditch", "A CAFO lagoon overflowed into Turkey Creek.", "Unknown", True),
    ("Water-River/Stream/Creek/Ditch", "Runoff from a poultry litter stockpile reached Turkey Creek.", "Unknown",
     True),
    ("Agricultural Facility-Concentrated Animal Feeding Operation-Swine",
     "Sludge from the CAFO lagoon overflowed into Turkey Creek.", "Unknown", True),
    ("Water-River/Stream/Creek/Ditch", "Milk-house wastewater from the dairy ran into Turkey Creek.", "Unknown",
     True),
    ("Water-River/Stream/Creek/Ditch", "Sludge from the packing plant's lagoon reached Turkey Creek.", "Unknown",
     False),
    ("Road/Highway/ROW", "No manure was spilled; the truck carried feed.", "Example Trucking", False),
    ("Water-River/Stream/Creek/Ditch", "A farm upstream is pumping hog manure into the creek.", "Unknown", True),
    ("Residence - Single Family", "Manure from the neighbor's field ran onto the yard.", "Unknown", True),
])
def test_the_rule_both_ways(use, text, party, kept):
    f = dict(fields("4212"), property_use=use, party=party, texts=[text], field_data=None)
    assert M.farm_class(f)["kept"] is kept


WATERWAY = "Water-River/Stream/Creek/Ditch"


@pytest.mark.parametrize("use, text, kept", [
    # a negation covers only the assertion of its own clause, wherever it stands
    (WATERWAY, "Manure was not released. Dead cattle were found in Turkey Creek.", False),
    (WATERWAY, "Manure was released. Dead cattle were found in Turkey Creek.", True),
    (WATERWAY, "No fish kill was observed after manure entered Turkey Creek.", True),
    (WATERWAY, "No manure entered Turkey Creek after the storm.", False),
    (WATERWAY, "Manure spilled without reaching Turkey Creek.", True),
    (WATERWAY, "Lagoon No. 2 at the hog farm overflowed into Turkey Creek.", True),
    # wastewater, sludge, effluent or waste by its stated livestock source in the same clause, under any Property Use
    (WATERWAY, "A dairy lagoon overflowed into Turkey Creek.", True),
    ("Road/Highway/ROW", "A dairy lagoon overflowed into Turkey Creek.", True),
    ("Residence - Single Family", "A dairy lagoon overflowed into Turkey Creek.", True),
    (WATERWAY, "Wastewater from a tomato farm entered Turkey Creek.", False),
    (WATERWAY, "Wastewater from a hog farm entered Turkey Creek.", True),
    (WATERWAY, "A lagoon overflowed into Turkey Creek. The dairy is upstream.", False),
    (WATERWAY, "Wastewater from the Best Beef facility entered Turkey Creek.", False),
    # processing waste is excluded only when the clause that names the released waste ties it to processing
    (WATERWAY, "Poultry wastewater from the processing plant entered Turkey Creek.", False),
    (WATERWAY, "Poultry wastewater from the turkey barn entered Turkey Creek.", True),
    (WATERWAY, "The CAFO lagoon overflowed into Turkey Creek. No processing plant was involved.", True),
    (WATERWAY, "The CAFO lagoon overflowed into Turkey Creek. A processing plant is a mile away.", True),
    ("Agricultural Facility-Concentrated Animal Feeding Operation-Swine",
     "The CAFO lagoon overflowed into Turkey Creek with sludge from the processing plant.", False),
])
def test_livestock_waste_is_read_clause_by_clause(use, text, kept):
    f = dict(fields("4212"), property_use=use, party="Unknown", texts=[text], field_data=None)
    assert M.farm_class(f)["kept"] is kept


SWINE_CAFO = "Agricultural Facility-Concentrated Animal Feeding Operation-Swine"


@pytest.mark.parametrize("use, text, kept", [
    (SWINE_CAFO, "The lagoon overflowed into the creek.", True),
    ("Agricultural Facility-Concentrated Animal Feeding Operation-Cattle", "The pit overflowed into the creek.", True),
    ("Agricultural Facility-Concentrated Animal Feeding Operation-Dairy", "Effluent ran into the creek.", True),
    ("Agricultural Facility-Concentrated Animal Feeding Operation-Poultry", "Wastewater entered the creek.", True),
    ("Agricultural Facility-Other", "The lagoon overflowed into the creek.", False),
    ("Agricultural Facility-Non Concentrated Animal Feeding Operation", "The lagoon overflowed into the creek.", False),
    (WATERWAY, "The lagoon overflowed into the creek.", False),
    # the Property Use never decides alone: the clause still needs a release and a waste word, without a denial
    (SWINE_CAFO, "The lagoon did not overflow into the creek.", False),
    (SWINE_CAFO, "The creek was black after a storm.", False),
    (SWINE_CAFO, "A truck released sludge from the processing plant into the creek.", False),
    (SWINE_CAFO, "No fish kill was observed after the lagoon overflowed into the creek.", True),
])
def test_a_livestock_cafo_property_use_is_the_source_of_an_operation_waste_word(use, text, kept):
    f = dict(fields("4212"), property_use=use, party="Unknown", texts=[text], field_data=None)
    c = M.farm_class(f)
    assert c["kept"] is kept
    if kept and "Agricultural" in use:
        assert c["rule"] == "operation waste" and f"Property Use: {use}" in c["words"]


def test_a_denied_release_beside_dead_cattle_is_counted_as_carcasses():
    f = dict(fields("4212"), property_use=WATERWAY, party="Unknown", field_data=None,
             texts=["Manure was not released. Dead cattle were found in Turkey Creek."])
    c = M.farm_class(f)
    assert (c["kept"], c["reason"]) == (False, "carcasses") and M.make_record("4212", f, row_of("4212"), AT) is None


def test_the_kept_words_are_the_clause_evidence():
    assert M.farm_class(fields("4212"))["words"] == ["waste", "CAFO"]
    c = M.farm_class(dict(fields("4212"), texts=["No fish kill was observed after manure entered Turkey Creek."],
                          field_data=None))
    assert (c["rule"], c["words"]) == ("livestock waste", ["manure"])
    assert M.own_clauses("No fish kill was observed after manure entered Turkey Creek.") == \
        ["No fish kill was observed", "manure entered Turkey Creek"]


def test_an_incident_with_no_incident_time_starts_at_its_discovery():
    e = rec("3185")
    assert (e["started_at"], e["time_precision"]) == ("2025-07-28T17:00:00-05:00", "minute")
    assert e["raw"]["start_basis"] == "the Discovery Date and Discovery Time: the page gives no incident date"
    assert (e["raw"]["started_basis"], rec("4212")["raw"]["started_basis"]) == ("discovered", "incident")
    assert e["reported_at"] == "2025-07-29T08:00:00-05:00" and e["ended_at"] is None
    assert "quantity_as_written" not in e["farm"] and e["volume_gal"] is None          # "unknown unknown"


def test_an_incident_date_with_no_time_is_the_incidents_day():
    e = M.make_record("4212", dict(fields("4212"), incident_time=""), row_of("4212"), AT)
    assert (e["started_at"], e["time_precision"]) == ("2026-09-20T00:00:00-05:00", "day")
    assert e["raw"]["started_basis"] == "incident"
    assert e["raw"]["start_basis"] == "the Incident Date Range (the page gives no Incident Time)"


def test_a_range_with_an_end_gives_the_end_at_day_precision():
    # no saved incident gives a range with an end: the 4212 page with its range cell holding two days
    t = page("4212").replace("\t\t\t\t9/20/26\n\t\t\t</div>\n\t\t\t<div class=\"col-lg-2 col-md-2 col-sm-2 col-xs-2 "
                             "text-left\">\n\t\t\t\t<b>Incident Time</b>",
                             "\t\t\t\t9/20/26 - 9/22/26\n\t\t\t</div>\n\t\t\t<div class=\"col-lg-2 col-md-2 col-sm-2 "
                             "col-xs-2 text-left\">\n\t\t\t\t<b>Incident Time</b>")
    assert t != page("4212")
    e = M.make_record("4212", M.parse_incident(t), row_of("4212"), AT)
    assert e["started_at"] == "2026-09-20T15:00:00-05:00" and e["ended_at"] == "2026-09-22T00:00:00-05:00"
    assert e["raw"]["ended_at_precision"] == "day"
    one_day = M.make_record("4212", dict(fields("4212"), incident_range="9/20/26 - 9/20/26"), row_of("4212"), AT)
    assert one_day["ended_at"] is None and "first day" in one_day["raw"]["end_note"]
    odd = M.make_record("4212", dict(fields("4212"), incident_range="Ongoing"), row_of("4212"), AT)
    assert odd["ended_at"] is None and odd["started_at"] == "2026-09-20T15:00:00-05:00"
    assert "not a date the reader can read" in odd["raw"]["start_basis"]


def test_clock_and_daylight_change():
    assert M.clock("3:00:00 PM") == "15:00" and M.clock("12:00:00 AM") == "00:00" and M.clock("12:18:00 PM") == "12:18"
    assert M.clock("") is None and M.clock("25:00:00 PM") is None
    assert M.local("11/5/23", "9:00:00 AM") == ("2023-11-05T09:00:00-06:00", "minute")
    assert M.local("3/8/26", "2:30:00 AM")[0] == "2026-03-08T02:30:00-06:00"      # skipped: standard offset as typed
    assert M.local("11/1/26", "1:30:00 AM")[0] == "2026-11-01T01:30:00-05:00"     # repeated: the first one
    assert M.local("", "1:00:00 PM") == (None, None)


def test_a_material_line_with_a_quantity():
    lines = M.waste_lines(fields("1545"))
    assert M.quantity(lines) == {"quantity_as_written": "50 gallons", "volume_gal": 50.0, "volume_text": "50 gallons"}
    assert M.quantity([{"quantity": "<50", "units": "Gallons"}]) == {"quantity_as_written": "<50 Gallons"}
    assert M.quantity([{"quantity": "unknown", "units": "unknown"}]) == {}


def test_a_total_needs_every_line_readable_in_one_unit():
    assert M.quantity([{"quantity": "50", "units": "gallons"}, {"quantity": "unknown", "units": "gallons"}]) == \
        {"quantity_as_written": "50 gallons; unknown gallons"}
    assert M.quantity([{"quantity": "50", "units": "gallons"}, {"quantity": "2", "units": "tons"}]) == \
        {"quantity_as_written": "50 gallons; 2 tons"}
    both = [{"quantity": "50", "units": "gallons"}, {"quantity": "1,000", "units": "Gallons"}]
    assert M.quantity(both)["volume_gal"] == 1050.0


def test_every_kept_record_is_valid_and_carries_no_other_category():
    for iid in PAGES:
        e = rec(iid)
        if e is None:
            continue
        assert e["event_type"] == "farm_release" and e["farm"]["record_kind"] in ("agency_record", "complaint")
        assert e["discharger_id"] is None and e["npdes_permit"] is None


# ---------------------------------------------------------------- the run, offline

def run(tmp_path, *extra, pages=PAGES, listing_file=None, at=AT) -> dict:
    args = ["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json"),
            "--raw-dir", str(tmp_path / "raw"), "--listing-file", str(listing_file or FIX / "listing.html")]
    for iid in pages:
        args += ["--page-file", f"{iid}={FIX / f'incident-{iid}.html'}"]
    assert M.main(args + list(extra)) == 0
    return json.loads((tmp_path / "out.json").read_text())


def test_offline_run_keeps_and_counts(tmp_path):
    out = run(tmp_path)
    ids = sorted(r["source_record_id"] for r in out["records"])
    assert ids == sorted(["106", "114", "4212", "1482", "881", "2839", "3185", "3153", "2023"])
    assert out["ok"] is True
    meta = out["meta"]
    assert meta["not_farm_waste"] == {"carcasses": 1, "processing_or_packing_waste": 3}
    assert meta["requests"] == 0 and meta["listed_rows"] == 38 and meta["pages_read"] == 13
    assert not (tmp_path / "raw").exists()


def test_a_failed_page_keeps_the_saved_record(tmp_path):
    run(tmp_path)
    broken = tmp_path / "broken.html"
    broken.write_text(page("4212").replace("<b>County</b>", "<b>Parish</b>"), encoding="utf-8")
    args = ["--at", "2026-12-22T21:00:00Z", "--state", str(tmp_path / "state.json"), "--out",
            str(tmp_path / "out.json"), "--listing-file", str(FIX / "listing.html"), "--page-file", f"4212={broken}"]
    M.main(args)
    out = json.loads((tmp_path / "out.json").read_text())
    assert out["ok"] is False and "incident 4212" in out["error"]
    e = next(r for r in out["records"] if r["source_record_id"] == "4212")
    assert e["waterbody_text"] == "Turkey Creek" and e["raw"]["_read_at"] == AT
    st = json.loads((tmp_path / "state.json").read_text())
    assert st["incidents"]["4212"]["failures"] == 1


def test_a_changed_listing_layout_deletes_nothing(tmp_path):
    run(tmp_path)
    changed = tmp_path / "listing.html"
    changed.write_text(listing().replace("<th scope=\"col\">Report Date</th>", "<th scope=\"col\">Date</th>"),
                       encoding="utf-8")
    args = ["--at", "2026-12-22T21:00:00Z", "--state", str(tmp_path / "state.json"), "--out",
            str(tmp_path / "out.json"), "--listing-file", str(changed)]
    M.main(args)
    out = json.loads((tmp_path / "out.json").read_text())
    assert out["ok"] is False and out["meta"]["listing_failed"] is True
    assert len(out["records"]) == 9 and not any(r["raw"].get("_unlisted_since") for r in out["records"])
    st = json.loads((tmp_path / "state.json").read_text())
    assert len(st["incidents"]) == 38 and not any(r.get("unlisted_since") for r in st["incidents"].values())


def test_an_empty_answer_is_a_short_listing_and_deletes_nothing(tmp_path):
    run(tmp_path)
    empty = tmp_path / "empty.html"
    t = listing()
    head_end = t.index("<tbody>") + len("<tbody>")
    empty.write_text(t[:head_end] + t[t.index("</tbody>"):], encoding="utf-8")
    args = ["--at", "2026-12-22T21:00:00Z", "--state", str(tmp_path / "state.json"), "--out",
            str(tmp_path / "out.json"), "--listing-file", str(empty)]
    M.main(args)
    out = json.loads((tmp_path / "out.json").read_text())
    assert out["ok"] is False and "short answer" in out["error"] and len(out["records"]) == 9


def test_a_re_read_with_a_blank_point_and_a_lost_text_keeps_the_saved_record(tmp_path):
    run(tmp_path)
    poorer = page("4212").replace("\t\t\t\t40.54160955\n", "\t\t\t\t\n", 1)
    poorer = poorer.replace("Steven Moss with the Missouri Department of Natural Resource (MoDNR) conducted", "", 1)
    i = poorer.index('<div class="col-xl-8 col-lg-8 col-md-8 col-sm-8 text-left">')
    j = poorer.index("</div>", i)
    poorer = poorer[:i] + poorer[j + len("</div>"):]       # the first text's cell is gone: a row is left unread
    bad = tmp_path / "poorer.html"
    bad.write_text(poorer, encoding="utf-8")
    M.main(["--at", "2026-12-22T21:00:00Z", "--state", str(tmp_path / "state.json"), "--out",
            str(tmp_path / "out.json"), "--listing-file", str(FIX / "listing.html"), "--page-file", f"4212={bad}"])
    out = json.loads((tmp_path / "out.json").read_text())
    e = next(r for r in out["records"] if r["source_record_id"] == "4212")
    assert e["lat"] == 40.54160955 and e["waterbody_text"] == "Turkey Creek"
    blank = tmp_path / "blank.html"
    blank.write_text(page("4212").replace("\t\t\t\t40.54160955\n", "\t\t\t\t\n", 1), encoding="utf-8")
    M.main(["--at", "2026-12-23T21:00:00Z", "--state", str(tmp_path / "state.json"), "--out",
            str(tmp_path / "out.json"), "--listing-file", str(FIX / "listing.html"), "--page-file", f"4212={blank}"])
    out = json.loads((tmp_path / "out.json").read_text())
    e = next(r for r in out["records"] if r["source_record_id"] == "4212")
    assert e["lat"] == 40.54160955 and out["ok"] is True
    st = json.loads((tmp_path / "state.json").read_text())
    assert st["incidents"]["4212"]["fields"]["kept_fields"] == {"lat": "empty on this read"}


# ---------------------------------------------------------------- the schedule and the online run (mocked)

def test_read_pages_are_read_again_daily_then_weekly_then_not():
    st: dict = {}
    M.fold_listing(st, M.parse_listing(listing()), AT)
    for r in st["incidents"].values():
        r["read_at"] = AT
    inc = st["incidents"]
    inc["4282"]["row"]["report_day"] = "2026-12-10"                       # 11 days old: daily
    assert M.reread_every_h(inc["4282"]["row"], AT) == 24
    assert M.reread_every_h(inc["4212"]["row"], AT) == 7 * 24            # 92 days old: weekly
    assert M.reread_every_h(inc["106"]["row"], AT) is None                # five years old: none
    assert M.pages_to_read(st, "2026-12-22T20:00:00Z", 20) == []
    assert M.pages_to_read(st, "2026-12-22T21:00:00Z", 20) == ["4282"]
    week = "2026-12-28T21:00:00Z"
    assert sorted(M.pages_to_read(st, week, 20)) == ["4188", "4212", "4222", "4282"]
    inc["4188"]["read_at"] = None                                         # a new incident comes first
    assert M.pages_to_read(st, week, 2) == ["4188", "4212"]
    assert M.pages_to_read(st, "2027-12-21T21:00:00Z", 20) == ["4188"]   # past 180 days: only the unread one


class FakeResponse:
    def __init__(self, text, status=200, redirect=False):
        self.text, self.status_code, self.is_redirect = text, status, redirect

    def raise_for_status(self):
        if self.status_code >= 400:
            raise M.requests.HTTPError(f"HTTP {self.status_code}")


class FakeSession:
    def __init__(self, answer=None, error=None):
        self.calls, self.answer, self.error = [], answer, error

    def post(self, url, **kw):
        self.calls.append((url, kw))
        if self.error:
            raise self.error
        return self.answer or FakeResponse(listing())


@pytest.fixture
def online(monkeypatch):
    rows = {r["iid"]: r for r in M.parse_listing(listing())}
    got = []

    def fake_get(url, get=None, source_id=None, headers=None, timeout=None, request_budget=None):
        iid = url.rsplit("=", 1)[1]
        got.append(iid)
        f = FIX / f"incident-{iid}.html"
        text = f.read_text(encoding="utf-8") if f.exists() else \
            page("4282").replace("261013-1244-MES", rows[iid]["number"])
        return FakeResponse(text)
    monkeypatch.setattr(M, "http_get", fake_get)
    return got


def online_run(tmp_path, at, session, *extra) -> dict:
    M.main(["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json"),
            "--raw-dir", str(tmp_path / "raw"), *extra], session=session)
    return json.loads((tmp_path / "out.json").read_text())


def test_online_runs_post_the_search_and_read_twenty_pages_then_the_rest(tmp_path, online):
    sess = FakeSession()
    out = online_run(tmp_path, AT, sess, "--budget", "50")
    assert len(sess.calls) == 1
    url, kw = sess.calls[0]
    assert url == M.SEARCH_URL and kw["data"] == M.search_body() and kw["data"]["materialId"] == "253"
    assert kw["allow_redirects"] is False and kw["headers"]["Referer"] == M.SEARCH_URL
    assert len(online) == 20 and online[:2] == ["4282", "4222"]             # the limit holds over --budget
    assert out["meta"]["requests"] == 21 and out["meta"]["pages_read"] == 20 and out["meta"]["page_budget"] == 20
    assert out["meta"]["incidents_unread"] == 18
    first = set(online)
    online.clear()
    out = online_run(tmp_path, "2026-12-21T22:00:00Z", FakeSession())
    assert len(online) == 18 and not first & set(online)
    assert out["meta"]["requests"] == 19 and out["meta"]["incidents_unread"] == 0 and out["ok"] is True
    online.clear()
    out = online_run(tmp_path, "2026-12-21T23:00:00Z", FakeSession())
    assert online == [] and out["meta"]["requests"] == 1
    assert len(list((tmp_path / "raw").glob("*.json"))) >= 1


def test_an_online_listing_that_fails_marks_nothing_and_says_so(tmp_path, online):
    online_run(tmp_path, AT, FakeSession())
    online.clear()
    out = online_run(tmp_path, "2026-12-21T22:00:00Z", FakeSession(error=M.requests.ConnectionError("refused")))
    assert out["ok"] is False and out["meta"]["listing_failed"] is True
    assert out["error"].startswith("listing: ConnectionError")
    st = json.loads((tmp_path / "state.json").read_text())
    assert not any(r.get("unlisted_since") for r in st["incidents"].values())
    out = online_run(tmp_path, "2026-12-21T23:00:00Z", FakeSession(answer=FakeResponse("", redirect=True)))
    assert out["meta"]["listing_failed"] is True and "redirect" in out["error"]
    out = online_run(tmp_path, "2026-12-22T00:00:00Z", FakeSession(answer=FakeResponse("", status=503)))
    assert out["meta"]["listing_failed"] is True and "HTTP 503" in out["error"]


def test_a_first_online_run_with_no_listing_writes_a_failed_file(tmp_path, online):
    args = ["--at", AT, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json")]
    assert M.main(args, session=FakeSession(error=M.requests.ConnectionError("x"))) == 1
    out = json.loads((tmp_path / "out.json").read_text())
    assert out["ok"] is False and out["records"] == [] and online == []


# ---------------------------------------------------------------- who speaks (kind_of)

def test_the_fixture_pages_by_who_speaks():
    kinds = {iid: (rec(iid) or {}).get("farm", {}).get("record_kind") for iid in PAGES}
    assert kinds["106"] == "complaint" and kinds["114"] == "complaint"          # a neighbour's account via the NRC
    assert kinds["4212"] == kinds["2023"] == kinds["881"] == kinds["3153"] == "agency_record"
    e = rec("4212")
    assert e["raw"]["record_kind_basis"].startswith("The department's record, with its own staff's finding or report: ")
    assert "concluded a nearby CAFO had discharged" in e["raw"]["record_kind_basis"]
    assert rec("2023")["raw"]["record_kind_basis"].startswith(
        "The department's record, with the responsible party's own report: ")
    assert rec("106")["raw"]["record_kind_basis"].startswith("Complaint. The record gives a third party's account: ")
    for iid in ("3153", "881", "1482"):                                          # kept as they were, undecided
        assert rec(iid)["raw"]["_record_kind_undecided"], iid
    assert "_record_kind_undecided" not in rec("4212")["raw"]


@pytest.mark.parametrize("texts, kind, rule", [
    # the department's own staff find or report the release
    (["Staff with the department's Example Regional Office conducted a site investigation and concluded the farm had "
      "discharged manure into Example Creek."], "agency_record", "finding"),
    # a responder saw it, even where a neighbour is named in the record
    (["A conservation agent reported he observed hog waste flowing from a cut lagoon dam.",
      "The neighbor was not home."], "agency_record", "responder"),
    # the party reports its own release
    (["The caller contacted the duty officer to report a manure release from a pump at their finishing barn. "
      "There were no prior complaints."], "agency_record", "own report"),
    # a third party's account
    (["The caller reported that a neighbor is spreading manure that runs into a creek."], "complaint", "third party"),
    (["The caller states that the hog facility located north of her home is dumping waste water on frozen ground."],
     "complaint", "third party"),
    (["The caller, a neighboring property owner, reported manure running into the creek."], "complaint", "third party"),
    # a denial after the finding verb is no finding
    (["NERO staff observed no manure entering the creek.", "The caller said a neighbor's lagoon overflowed."],
     "complaint", "third party"),
    # a finding verb with no official as its subject
    (["The caller observed manure entering the creek from the neighboring farm."], "complaint", "third party"),
    # staff retelling a caller
    (["NERO staff reported that the caller saw a neighbor's manure in the creek."], "complaint", "third party"),
    # an official still on the way, and an enforcement step to come, are no finding
    (["A conservation agent is on the way to investigate a neighbor's report of manure in the creek."], "complaint",
     "third party"),
    (["NERO will issue a letter to the neighboring farm about the discharge."], "complaint", "third party"),
    # an official's report beside a third party's account, the official not said to have seen it: kept, undecided
    (["MDC staff called and reported that a neighboring farm is pumping manure into the creek."], "agency_record",
     "undecided"),
    # no speaker named: kept, undecided
    (["A truck carrying manure overturned in the ditch."], "agency_record", "undecided"),
])
def test_who_speaks(texts, kind, rule):
    # a closing line with no speaker, so that every case is farm waste by the reader's rule
    e = rec("106", dict(fields("106"), texts=texts + ["Hog manure spilled."]))
    assert e is not None and e["farm"]["record_kind"] == kind
    assert e["raw"].get("record_kind_basis", "").startswith(M.KIND_BASIS[rule])
    assert bool(e["raw"].get("_record_kind_undecided")) == (rule == "undecided")


def test_a_third_partys_account_reaches_no_water_and_an_own_report_keeps_its_yes():
    f = fields("106")
    told = dict(f, texts=["The caller reported that a neighbor's hog manure ran into Example Creek."])
    e = rec("106", told)
    assert e["farm"]["record_kind"] == "complaint" and e["farm"]["water_reached"] == "not stated"
    assert e["waterbody_text"] is None and "water_reached_words" not in e["farm"]
    assert "ran into Example Creek" in e["raw"]["_water_words"]
    own = dict(f, texts=["The caller contacted the duty officer to report that hog manure from their barn ran into "
                         "Example Creek."])
    e = rec("106", own)
    assert e["farm"]["record_kind"] == "agency_record" and e["farm"]["water_reached"] == "yes"
    assert e["waterbody_text"] == "Example Creek"


def test_the_run_counts_the_kinds_and_lists_the_undecided(tmp_path):
    out = run(tmp_path)
    kinds = out["meta"]["record_kinds"]
    assert kinds["agency_record"] + kinds["complaint"] == len(out["records"]) and kinds["complaint"] == 2
    assert "3153" in out["meta"]["record_kind_undecided"] and "4212" not in out["meta"]["record_kind_undecided"]


def _kind(texts, party=None):
    e = rec("106", dict(fields("106"), texts=texts + ["Hog manure spilled."], party=party))
    return e["farm"]["record_kind"], e["raw"]["record_kind_basis"], e["raw"].get("_record_kind_undecided")


NEIGHBOUR = "The caller reported that a neighbor is pumping manure into Example Creek."


@pytest.mark.parametrize("texts, kind, rule", [
    # a denial between the subject and the verb
    (["NERO staff have not found any discharge of manure to Example Creek.", NEIGHBOUR], "complaint", "third party"),
    # an allegation is no finding
    (["NERO staff reported an alleged discharge of hog manure into Example Creek.", "A neighbor called."],
     "complaint", "third party"),
    # the guards read the verb's own object only, and a retelling only right after the verb
    (["A neighbor called about the creek.", "NERO staff observed manure entering Example Creek and no dead fish were "
      "seen."], "agency_record", "finding"),
    (["A neighbor called about the creek.", "NERO staff observed manure entering Example Creek and will follow up with "
      "the operator."], "agency_record", "finding"),
    (["A neighbor called.", "SLRO staff observed hog manure from the neighboring farm entering Example Creek."],
     "agency_record", "finding"),
    (["The caller, a neighbor, reported manure in the creek.", "NERO staff investigated and confirmed the discharge "
      "the caller reported."], "agency_record", "finding"),
    # a finding held back only by a hedge is undecided, never a complaint
    (["An MDC agent observed what appeared to be manure in Example Creek.", "A neighbor called."], "agency_record",
     "undecided"),
    # an official retelling a third party: the third party's account
    (["The sheriff reported that a citizen saw a manure truck overturn into Example Creek."], "complaint",
     "third party"),
    (["MDC staff reported that a resident saw manure in the creek."], "complaint", "third party"),
    # a third party who owns or runs something else, or speaks from home
    (["The pond owner called to report that the neighboring hog farm was pumping manure into his pond."],
     "complaint", "third party"),
    (["A downstream owner called to report manure in the creek."], "complaint", "third party"),
    (["A wastewater treatment plant operator called to report hog manure entering Example Creek."], "complaint",
     "third party"),
    (["The caller reported manure at their home flowing into Example Creek from the farm next door."], "complaint",
     "third party"),
    # a denial anchored to its part, however long; every third-party word read
    (["A truck carrying manure overturned.", "There have not been any complaints from the nearby residents."],
     "agency_record", "undecided"),
    (["A truck carrying manure overturned.", "There have been no complaints but the neighbor says manure is in the "
      "creek."], "complaint", "third party"),
    (["The caller reported a release of manure from their hog barn into a ditch.", "There have not been any "
      "complaints from the nearby residents."], "agency_record", "own report"),
])
def test_the_guards_of_who_speaks(texts, kind, rule):
    got, basis, undecided = _kind(texts)
    assert got == kind and basis.startswith(M.KIND_BASIS[rule])
    assert bool(undecided) == (rule == "undecided")


def test_an_owner_or_operator_is_the_party_only_where_the_record_names_it():
    said = ["Example Acres' owner called to report a manure release from the barn."]
    assert _kind(said, party="Example Acres")[0:2] == ("agency_record", M.KIND_BASIS["own report"] + ': "' + said[0]
                                                        .rstrip(".") + '".')
    kind, basis, undecided = _kind(said, party="Unknown Organization")
    assert kind == "agency_record" and basis.startswith(M.KIND_BASIS["undecided"]) and undecided


def test_a_retold_or_third_party_account_leaves_no_water_standing():
    f = fields("106")
    e = rec("106", dict(f, texts=["The sheriff reported that a citizen saw a manure truck overturn into Example "
                                  "Creek."]))
    assert e["farm"]["record_kind"] == "complaint" and e["farm"]["water_reached"] == "not stated"
    assert e["waterbody_text"] is None
