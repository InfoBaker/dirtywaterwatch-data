"""ingest/mt_deq_pir_reading_room.py: Montana DEQ's complaint export as released to records requests and posted in the
state's public records reading room. The workbooks here are built in the test from rows shaped like the export of
2026-10-15 (its 50 columns, its date forms, its Water Body lines); names, places and numbers are made up (telephone
numbers 555-01xx, addresses at example.org).
Run from pipeline/: python -m pytest tests/test_mt_deq_pir_reading_room.py -q
"""
from __future__ import annotations

import copy
import io
import json
import re
import sys
import zipfile
from datetime import timedelta
from pathlib import Path
from xml.sax.saxutils import escape

import pytest
import requests
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as ST  # noqa: E402
from ingest import mt_deq_pir_reading_room as M  # noqa: E402
from tests.test_farm_release import RULES  # noqa: E402
from tests.test_status import NOW, iso, tmp_events, world  # noqa: E402
from tests.test_status_point_trace import _ma  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-24T07:00:00Z"
D = timedelta(days=1)
HEADER = ["ACTION_TAKEN", "AGENCY_CONTACTED", "ANONYMOUS", "ASGN_END_DT", "ASGN_START_DT", "ASSIGNED_TO",
          "CLEANUP_SUMMARY", "CLOSED_DT", "CLOSURE_COMMENTS", "COMPLAINANT", "COMPLAINT_TYPE", "COUNTY", "CVID",
          "DATE_REFERRED", "DESCRIPTION", "FACILITY", "FILE_CODE", "IMPACT_TO", "LOCATION", "NEAR_WATER", "OBSERVED_DT",
          "PERMIT", "PERMITTING_PROGRAM", "POLLUTANT_AMT", "POLLUTANT_COMMENTS", "POLLUTANT_TYPE", "POLLUTANT_UNIT",
          "RECEIVED_AGENCY", "RECEIVED_BUREAU", "RECEIVED_BY", "RECEIVED_DT", "REFERRAL_AGENCY", "REFERRAL_CONTACT",
          "REFERRAL_METHOD", "REFERRAL_PROGRAM", "RESP_PARTY", "RESPRTY_END_DT", "RESPRTY_START_DT", "SITE_CONTACT",
          "SITE_ID", "SITE_NAME", "STREET_1", "STREET_2", "CITY", "STATE", "ZIP", "STATUS_TYP", "VIOLATION_LIST",
          "LATITUDE", "LONGITUDE"]
NAME = "20261015_Qry_ENF_Complaints.xlsx"


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(M, "http_get", refuse)
    monkeypatch.setattr(M.time, "sleep", lambda s: None)
    monkeypatch.setattr(M, "_outline", lambda: None)


# ---------------------------------------------------------------- building workbooks

def row(cvid="28546", **kw) -> dict:
    """A complaint row shaped like the export's (CVID 28546 of 2026-10-15, its names made up; its COMPLAINANT,
    "SELF REPORT" there, is "ANONYMOUS" here unless a test gives it)."""
    r = {"CVID": cvid, "RECEIVED_DT": "46279.659027777801", "OBSERVED_DT": "09/12/2026",
         "DESCRIPTION": "CAFO had a couple of thousand gallons were discharged to state waters.",
         "COMPLAINT_TYPE": "MPDES Permit", "POLLUTANT_TYPE": "Manure/Nutrients",
         "POLLUTANT_COMMENTS": "Water Body: Dugout Coulee", "IMPACT_TO": "Surface Water", "COUNTY": "CHOUTEAU",
         "LOCATION": "100 Example Rd, Carter", "LATITUDE": "48.020069999999997", "LONGITUDE": "-111.06858",
         "STATUS_TYP": "Closed Referred to Program", "CLOSED_DT": "46281", "COMPLAINANT": "ANONYMOUS", "ANONYMOUS": "Y",
         "RESP_PARTY": "EXAMPLE HILLS COLONY, INC", "SITE_NAME": "CARTER 100 EXAMPLE RD", "PERMIT": "MTG010339",
         "RECEIVED_BY": "STAFF, EXAMPLE", "CLOSURE_COMMENTS": "Referred to the permit section.",
         "CLEANUP_SUMMARY": "Contacted the permit section."}
    r.update(kw)
    return r


def filler(n: int, start: int = 1000) -> list[dict]:
    """n complaints that are no candidates (another pollutant and type), to give the file its size."""
    return [row(str(start + i), POLLUTANT_TYPE="Diesel", COMPLAINT_TYPE="Spills Impacting Soils Only",
                DESCRIPTION="Diesel on the shoulder.", POLLUTANT_COMMENTS="10 GALLONS DIESEL", IMPACT_TO="Soil")
            for i in range(n)]


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def xlsx(rows: list[dict], header: list[str] = HEADER, sheet: str = "Qry_ENF_Complaints", about: bool = True,
         inline: bool = False) -> bytes:
    """A workbook as the export lays it out: an "About" sheet first when about, then the complaint sheet; text in shared
    strings (or inline strings), day numbers and points as numbers."""
    strings: list[str] = []
    index: dict[str, int] = {}

    def cell(ref: str, v) -> str:
        if v is None:
            return ""
        t = str(v)
        if re.fullmatch(r"-?\d+(?:\.\d+)?", t):
            return f'<c r="{ref}"><v>{t}</v></c>'
        if inline:
            return f'<c r="{ref}" t="inlineStr"><is><t>{escape(t)}</t></is></c>'
        if t not in index:
            index[t] = len(strings)
            strings.append(t)
        return f'<c r="{ref}" t="s"><v>{index[t]}</v></c>'

    lines = ['<row r="1">' + "".join(cell(f"{_col(i)}1", h) for i, h in enumerate(header)) + "</row>"]
    for n, r in enumerate(rows, start=2):
        lines.append(f'<row r="{n}">' + "".join(cell(f"{_col(i)}{n}", r.get(h)) for i, h in enumerate(header))
                     + "</row>")
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rns = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    data = f'<?xml version="1.0"?><worksheet {ns}><sheetData>{"".join(lines)}</sheetData></worksheet>'
    sheets = ([("About", f'<?xml version="1.0"?><worksheet {ns}><sheetData/></worksheet>')] if about else []) + \
        [(sheet, data)]
    wb = (f'<?xml version="1.0"?><workbook {ns} {rns}><sheets>' +
          "".join(f'<sheet name="{n}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, (n, _) in enumerate(sheets)) +
          "</sheets></workbook>")
    rels = ('<?xml version="1.0"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
            "".join(f'<Relationship Id="rId{i + 1}" Target="worksheets/sheet{i + 1}.xml" '
                    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"/>'
                    for i in range(len(sheets))) + "</Relationships>")
    sst = (f'<?xml version="1.0"?><sst {ns} count="{len(strings)}">' +
           "".join(f"<si><t>{escape(s)}</t></si>" for s in strings) + "</sst>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        for i, (_, body) in enumerate(sheets):
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", body)
        if strings:
            z.writestr("xl/sharedStrings.xml", sst)
    return buf.getvalue()


def zipped(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in members.items():
            z.writestr(k, v)
    return buf.getvalue()


def recs_of(rows: list[dict]) -> dict:
    """The records of a workbook of these rows and five that are no candidates (every column the reader checks holds
    a value somewhere, as in the export)."""
    state: dict = {}
    M.fold(state, M.read_export(xlsx(rows + filler(5, start=9000))), {"request_id": "26-PIR-2505",
                                                                      "file_id": "235356", "file_name": NAME,
                                             "day": "2026-10-15", "published": "2026-10-21 19:06"}, AT)
    recs, _ = M.records(state, AT)
    return {r["source_record_id"]: r for r in recs}


def rec(**kw) -> dict:
    return recs_of([row(**kw)])["28546" if "cvid" not in kw else kw["cvid"]]


# ---------------------------------------------------------------- the export's name and the room's list

@pytest.mark.parametrize("name,day", [
    ("20261015_Qry_ENF_Complaints.xlsx", "2026-10-15"),
    ("26-PIR-1682Release_20260729_Qry_ENF_Complaints.xlsx", "2026-07-29"),
    ("20260722_Qry_ENF_Complaints-EscCase.xlsx", "2026-07-22"),
    ("20260123_Qry_ENF_Complaints.xlsx", "2026-01-23"),
    ("ENF_Complaints_06OCT25.xlsx", None),
    ("20261125_Qry_ENF_Cases_Formal.xlsx", None),
    ("26-PIR-1509-Release.zip", None),
    ("20261315_Qry_ENF_Complaints.xlsx", None),
])
def test_an_export_is_known_by_the_day_and_words_in_its_name(name, day):
    assert M.name_day(name) == day


def entry(rid, fid, name, pub, agency="DEQ - Department of Environmental Quality"):
    return {"requestId": rid, "requestTitle": "Spills List", "contentSearch": None,
            "file": {"fileId": fid, "fileName": name}, "description": None, "publishedDate": pub,
            "publicDescription": f"{rid}\nRecords request", "status": "Closed", "requestAgencies": [agency]}


ROOM = [entry("26-PIR-2505", "235356", NAME, "2026-10-21 19:06"),
        entry("26-PIR-0127", "128054", "20260123_Qry_ENF_Complaints.xlsx", "2026-01-26 23:27"),
        entry("26-PIR-1749", "207451", "26-PIR-1749Release_20260729_Qry_ENF_Complaints.xlsx", "2026-08-12 18:20"),
        entry("26-PIR-2577", "235867", NAME, "2026-10-22 18:17"),
        entry("26-PIR-1977", "213000", "Response Documents.zip", "2026-09-11 18:08"),
        entry("26-PIR-1509", "211116", "26-PIR-1509-Release.zip", "2026-08-19 21:06"),
        entry("26-PIR-9999", "999999", "20261201_Qry_ENF_Complaints.xlsx", "2026-12-02 10:00",
              agency="DLI - Department of Labor & Industry")]


def test_the_newest_export_is_deqs_with_the_latest_day_then_posting_then_file_id():
    named, zips = M.candidates(M.parse_list(json.dumps(ROOM)))
    assert sorted(e["file_id"] for e in named) == ["128054", "207451", "235356", "235867"]   # another agency's: none
    assert sorted(z["file_id"] for z in zips) == ["211116", "213000"]
    best = M.newest(named, {})
    assert (best["request_id"], best["file_id"], best["day"]) == ("26-PIR-2577", "235867", "2026-10-15")


def test_the_zips_posted_before_the_newest_named_export_are_never_opened():
    named, zips = M.candidates(M.parse_list(json.dumps(ROOM)))
    assert M.zips_to_open(named, zips, {}) == []
    later = entry("27-PIR-0001", "300001", "27-PIR-0001-Release.zip", "2027-01-05 10:00")
    named, zips = M.candidates(M.parse_list(json.dumps(ROOM + [later])))
    assert [z["file_id"] for z in M.zips_to_open(named, zips, {})] == ["300001"]
    assert M.zips_to_open(named, zips, {"zips": {"300001": {"day": None}}}) == []       # each zip once
    many = [entry(f"27-PIR-000{i}", f"30000{i}", "Release.zip", f"2027-01-0{i} 10:00") for i in range(2, 6)]
    named, zips = M.candidates(M.parse_list(json.dumps(ROOM + many)))
    assert [z["file_id"] for z in M.zips_to_open(named, zips, {})] == ["300005", "300004"]   # newest first, MAX_ZIPS


@pytest.mark.parametrize("text,why", [
    ('{"timestamp":"x","status":500,"error":"Internal Server Error"}', "not a list"),
    ("<html>busy</html>", "not JSON"),
    (json.dumps([entry(f"R{i}", str(i), NAME, "2026-10-21 19:06") for i in range(500)]), "its cap of 500"),
    ('["a"]', "not a request"),
])
def test_a_list_answer_out_of_its_form_or_at_the_cap_is_refused(text, why):
    with pytest.raises(M.ReadError, match=why):
        M.parse_list(text)


def test_the_list_address_asks_for_the_quoted_phrase():
    assert M.list_url() == ("https://mt-pir.arkcase.us/arkcase/external-portal/rest/request/readingroom?"
                            "contentSearch=%22Qry_ENF_Complaints%22&publicDescription=")
    assert M.file_url({"file_name": NAME, "file_id": "235356"}) == (
        "https://mt-pir.arkcase.us/arkcase/external-portal/rest/request/readingroom/document?downloadFileName="
        "20261015_Qry_ENF_Complaints.xlsx&id=235356")


# ---------------------------------------------------------------- the workbook

def test_the_complaint_sheet_is_found_by_its_columns_and_text_reads_from_shared_or_inline_strings():
    for inline in (False, True):
        read = M.read_export(xlsx([row()] + filler(3), inline=inline))
        assert read["stats"]["sheet"] == "Qry_ENF_Complaints" and read["stats"]["rows"] == 4
        assert read["stats"]["complaints"] == 4 and list(read["complaints"]) == ["28546"]
        assert read["complaints"]["28546"]["rows"][0]["DESCRIPTION"].startswith("CAFO had a couple")


def test_an_added_column_is_kept_and_a_missing_one_refuses_the_file():
    head = HEADER + ["RELATED CASE FID"]
    read = M.read_export(xlsx([row(**{"RELATED CASE FID": "2155"})], header=head))
    assert read["complaints"]["28546"]["rows"][0]["RELATED CASE FID"] == "2155"
    with pytest.raises(M.ReadError, match="no sheet with the complaint columns"):
        M.read_export(xlsx([row()], header=[h for h in HEADER if h != "IMPACT_TO"]))


@pytest.mark.parametrize("data,why", [
    (b"<html>not a workbook</html>", "not an xlsx workbook"),
    (b"PK\x03\x04broken", "not an xlsx workbook|damaged"),
])
def test_a_file_that_is_no_workbook_is_refused(data, why):
    with pytest.raises(M.ReadError, match=why):
        M.read_export(data)


def test_the_workbook_is_bounded_while_it_is_read(monkeypatch):
    data = xlsx([row()] + filler(5))
    monkeypatch.setattr(M, "MAX_UNZIPPED", 100)
    with pytest.raises(M.ReadError, match="expands to"):
        M.read_export(data)
    monkeypatch.setattr(M, "MAX_UNZIPPED", 10 ** 9)
    monkeypatch.setattr(M, "MAX_CELL", 20)
    with pytest.raises(M.ReadError, match="characters"):
        M.read_export(data)
    monkeypatch.setattr(M, "MAX_CELL", 32_767)
    monkeypatch.setattr(M, "MAX_ROWS", 3)
    with pytest.raises(M.ReadError, match="more than 3 rows"):
        M.read_export(data)


def test_one_complaint_over_several_rows_is_one_record_with_each_further_row_kept():
    rows = [row(COMPLAINANT="ANONYMOUS", ANONYMOUS="Y"), row(COMPLAINANT="EXAMPLE, PAT", ANONYMOUS=None),
            row(COMPLAINANT="EXAMPLE, PAT", ANONYMOUS=None),                  # the same row again: nothing new
            row(POLLUTANT_TYPE="Junk Vehicles", IMPACT_TO=None, POLLUTANT_COMMENTS=None, COMPLAINANT="ANONYMOUS",
                ANONYMOUS="Y")]
    r = recs_of(rows + filler(2))["28546"]
    assert r["raw"]["complainants"] == ["ANONYMOUS", "EXAMPLE, PAT"]
    assert r["raw"]["pollutant_types"] == ["Manure/Nutrients", "Junk Vehicles"]
    assert r["material"] == "Manure/Nutrients"                       # the farm rows' pollutant
    assert r["raw"]["other_rows"] == [{"COMPLAINANT": "EXAMPLE, PAT", "ANONYMOUS": None},
                                      {"POLLUTANT_TYPE": "Junk Vehicles", "IMPACT_TO": None,
                                       "POLLUTANT_COMMENTS": None}]


def test_complaints_received_before_2000_are_counted_by_year_and_kept_nowhere():
    read = M.read_export(xlsx([row("64", RECEIVED_DT="34383"), row("65", RECEIVED_DT="36160.5"),
                               row("66", RECEIVED_DT="36526")]))
    assert list(read["complaints"]) == ["66"]                          # 2000-01-01
    assert read["stats"]["before_by_year"] == {"1994": 1, "1998": 1} and read["stats"]["before"] == 2


# ---------------------------------------------------------------- selection

def cls(description, pollutant="Manure/Nutrients", ctype="Water Quality", comments=None, **kw):
    """The class of one row of these words (no permit number unless given: a CAFO permit number ties as a feedlot
    type does)."""
    kw.setdefault("PERMIT", None)
    return M.classify([row(DESCRIPTION=description, POLLUTANT_TYPE=pollutant, COMPLAINT_TYPE=ctype,
                           POLLUTANT_COMMENTS=comments, **kw)])[0]


@pytest.mark.parametrize("description,pollutant,ctype,want", [
    # kept: the words or the feedlot type tie it to livestock waste
    ("RP cleans out corral and dumps it on the bank of Example Creek.", "Manure/Nutrients", "Water Quality",
     "livestock_named"),
    ("When it rains, manure is getting washed into the creek.", "Manure/Nutrients", "Water Quality", "manure_named"),
    ("Bovine fecal material laden with antibiotics entering stream.", "Manure/Nutrients", "Water Quality",
     "livestock_named"),
    ("RP allows animals from his property to access the creek.", "Manure/Nutrients", "Water Quality", "animals_named"),
    ("Excess lagoon water is being dumped into the canal via a 3' pipe.", "Manure/Nutrients",
     "Concentrated Animal Feedlot Operation", "feedlot_type"),
    ("Pumping waste/sludge into the live creek by the feedlot; has noticed dead fish.", "Manure/Nutrients",
     "MPDES Permit", "livestock_named"),
    # left out, by reason
    ("Ms. Example is disposing of her dogs waste in Dry Creek.", "Manure/Nutrients", "Water Quality",
     "pet_or_human_waste"),
    ("The boat driver relieved himself into the Yellowstone River.", "Manure/Nutrients", "Water Quality",
     "pet_or_human_waste"),
    ("Semi carrying urea pellets overturned, spilling 22,000 pounds of urea pellets.", "Manure/Nutrients",
     "Spills Impacting Soils Only", "fertilizer"),
    ("Leaking sewage lagoon at the golf course.", "Manure/Nutrients", "Water Quality", "septic_or_sewage"),
    ("Nutrient/pesticide runoff drainage into the river from the growers.", "Manure/Nutrients", "Water Quality",
     "chemicals"),
    ("Complainant concerned about the manure odor coming from the colony.", "Odor",
     "Concentrated Animal Feedlot Operation", "odour_only"),
    ("RP built new stock pens without approval. Odor and flies are unbearable.", "Manure/Nutrients",
     "Concentrated Animal Feedlot Operation", "odour_only"),
    ("RP also has a dust problem from the cattle operation.", "Other", "Animal Feedlot Operation", "dust_only"),
    ("Complainant reported a dead horse in the Creek.", "Manure/Nutrients", "Water Quality", "dead_animals_alone"),
    ("12-20 Dead cows are stockpiled along Example Creek.", "Other", "Animal Feedlot Operation",
     "dead_animals_alone"),
    ("Wastewater from the greenhouse can be seen collecting behind the greenhouse.", "Manure/Nutrients",
     "Water Quality", "no_livestock_waste_named"),
    ("Eutrophic conditions (algae and other thick organic growth) in the north end of the lake.", "Manure/Nutrients",
     "Water Quality", "no_livestock_waste_named"),
])
def test_the_selection_by_the_complaints_words_and_type(description, pollutant, ctype, want):
    assert cls(description, pollutant, ctype, RESP_PARTY="EXAMPLE, PAT", SITE_NAME="EXAMPLE 1 MAIN ST",
               CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None) == want


def test_an_odour_beside_a_water_or_a_release_stays_and_an_animal_word_that_names_a_place_ties_nothing():
    blank = {"RESP_PARTY": None, "SITE_NAME": None, "CLOSURE_COMMENTS": None, "CLEANUP_SUMMARY": None}
    assert cls("The smell is bad and the lagoon overflows into the ditch.", ctype="Animal Feedlot Operation",
               **blank) == "feedlot_type"
    assert cls("Odor from the hog barn and runoff reaches the creek.", **blank) == "livestock_named"
    assert cls("Wastewater from the greenhouse drains to Cow Creek near Horse Prairie.", **blank) == \
        "no_livestock_waste_named"
    assert cls("Grease dumped behind the Dairy Queen on Turkey Road.", **blank) == "no_livestock_waste_named"


def test_the_departments_operation_words_tie_a_complaint_to_livestock_and_a_name_never_does():
    base = {"DESCRIPTION": "Complainant alleges the RP is polluting the creek by discharging from the lagoon.",
            "SITE_NAME": "EXAMPLE CO 1 HIGHWAY 287", "RESP_PARTY": "EXAMPLE COLONY INC", "CLOSURE_COMMENTS": None,
            "CLEANUP_SUMMARY": None, "POLLUTANT_COMMENTS": None, "PERMIT": None}
    assert M.classify([row(**base)])[0] == "no_livestock_waste_named"
    # a business name never ties a row to livestock
    assert M.classify([row(**dict(base, RESP_PARTY="EXAMPLE FEEDLOT INC", SITE_NAME="EXAMPLE DAIRY"))])[0] == \
        "no_livestock_waste_named"
    assert M.classify([row(**dict(base, CLEANUP_SUMMARY="It is a permitted CAFO site."))]) == ("livestock_named",
                                                                                              "CAFO")
    # the department's words tie by manure or an operation word only
    assert M.classify([row(**dict(base, CLEANUP_SUMMARY="No information on the number of cattle processed each "
                                                        "week."))])[0] == "no_livestock_waste_named"


def test_a_left_out_complaint_is_counted_by_reason_and_never_a_record():
    rows = [row("100"), row("101", DESCRIPTION="Ms. Example is disposing of her dogs waste in Dry Creek.",
                            RESP_PARTY="EXAMPLE, PAT", SITE_NAME="EXAMPLE 1 MAIN ST", COMPLAINT_TYPE="Water Quality",
                            CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None)]
    state: dict = {}
    M.fold(state, M.read_export(xlsx(rows)), {"day": "2026-10-15", "file_name": NAME}, AT)
    recs, counts = M.records(state, AT)
    assert [r["source_record_id"] for r in recs] == ["100"]
    assert counts["left_out_by_reason"]["pet_or_human_waste"] == 1 and "101" in state["complaints"]


# ---------------------------------------------------------------- what a record is

def kind(**kw):
    r = rec(**kw)
    return r["farm"]["record_kind"], r["raw"]["record_kind_basis"]


@pytest.mark.parametrize("field,text,words", [
    ("CLOSURE_COMMENTS", "Sent WQ violation letter.", "Sent WQ violation letter"),
    ("CLOSURE_COMMENTS", "As per programs recommendation closed the complaint. They sent a violation letter from the "
                         "program.", "They sent a violation letter from the program"),
    ("CLEANUP_SUMMARY", "5/6/02: BILL ISSUES A WQA VIOLATION LETTER WITH 30 DAY TIME FRAME.. 4/24/02: FI DONE.",
     "5/6/02: BILL ISSUES A WQA VIOLATION LETTER WITH 30 DAY TIME FRAME"),
    ("CLEANUP_SUMMARY", "01/13/04- Driveby inspection.\n11/17/03- BH wrote a violation letter.",
     "11/17/03- BH wrote a violation letter"),
    ("CLOSURE_COMMENTS", "Violations were documented during the inspection.",
     "Violations were documented during the inspection"),
    ("CLEANUP_SUMMARY", "Staff observed a discharge from the lagoon to the coulee.",
     "Staff observed a discharge from the lagoon to the coulee"),
])
def test_the_departments_own_finding_makes_an_agency_record_with_its_words_quoted(field, text, words):
    k, basis = kind(**{"CLOSURE_COMMENTS": None, "CLEANUP_SUMMARY": None, field: text, "STATUS_TYP": "Closed"})
    label = "closure comments" if field == "CLOSURE_COMMENTS" else "cleanup summary"
    assert (k, basis) == ("agency_record", f'the department\'s {label}: "{words}"')


@pytest.mark.parametrize("text", [
    "Sent WL to RP with cc to the county.",                                   # a warning letter
    "Ed Coleman will complete a field investigation report and send a CAFO permit warning letter.",
    "TB will contact the RP and send either a warning or violation letter.",  # not done
    "Recommend sending a violation letter.",
    "No WQA violation was observed.",
    "PM conducted FI observed no violations.",
    "The photographs display a potential violation of the WQA.",
    "Kari Smith who said R.P. was issued a violation letter by the county.",  # retold
    "Complainant stated that a violation letter was sent last year.",
    "Field validate to confirm either the need for a CAFO or a WQA violation.",
    "Satellite imagery indicates this is likely a CAFO. Send WL and conduct FI in the spring.",
    "Referred to the permit section; related enforcement case FID 2155.",
])
def test_anything_short_of_the_departments_own_finding_stays_a_complaint(text):
    assert kind(CLOSURE_COMMENTS=text, CLEANUP_SUMMARY=None, STATUS_TYP="Closed",
                VIOLATION_LIST="75-5-605 MCA", FILE_CODE="ENF CASE FID 2155") == ("complaint", M.COMPLAINT_BASIS)


def test_a_status_of_closed_no_violation_takes_no_violation_letter_and_no_status_is_a_finding():
    assert kind(CLOSURE_COMMENTS="Determined that there is no violation.", CLEANUP_SUMMARY="Sent Violation Letter "
                "to RP.", STATUS_TYP="Closed No Violation")[0] == "complaint"
    for status in ("Closed", "Closed By Program", "Closed Referred", "Closed Referred to Program", "Active",
                   "Closed Not Enough Info", "Enforcement Request"):
        assert kind(CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None, STATUS_TYP=status)[0] == "complaint"


@pytest.mark.parametrize("rows,said", [
    ([{"COMPLAINANT": "SELF REPORT"}], 'COMPLAINANT: "SELF REPORT"'),
    ([{"COMPLAINANT": "Self-Report"}], 'COMPLAINANT: "Self-Report"'),
    ([{"COMPLAINANT": "ANONYMOUS"}, {"COMPLAINANT": "SELF REPORT"}], 'COMPLAINANT: "SELF REPORT"'),
])
def test_the_party_reporting_its_own_release_makes_the_departments_record_of_a_reported_spill(rows, said):
    rs = [row(**dict(x, CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None)) for x in rows]
    r = recs_of(rs)["28546"]
    assert r["farm"]["record_kind"] == "agency_record" and r["raw"]["record_kind_case"] == "self_report"
    assert r["raw"]["record_kind_basis"] == f"{M.SELF_REPORT_BASIS}: {said}" and "finding_rule" not in r["raw"]


@pytest.mark.parametrize("complainant,description", [
    ("EXAMPLE, PAT", "RP is reported to be land applying pig manure on frozen ground."),
    ("EXAMPLE, PAT", "The RP did not self report the overflow of the manure lagoon."),
    ("ANONYMOUS", "Complainant wants to know if the feedlot will self report the manure spill."),
    ("SELF REPORTED BY NEIGHBOR?", "Manure in the ditch."),
    # the description's words never make a self report: only the COMPLAINANT field does
    ("EXAMPLE, PAT", "Self report of a potential release of an unknown amount of a water/manure mixture."),
    ("EXAMPLE, PAT", "The feedlot operator has been asked to self-report the manure spill."),
    ("EXAMPLE, PAT", "The contractor was notified to self-report the manure release."),
    ("EXAMPLE, PAT", "The RP failed to self report the manure discharge."),
])
def test_anyone_elses_account_stays_a_complaint(complainant, description):
    k = rec(COMPLAINANT=complainant, DESCRIPTION=description, CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None)
    assert (k["farm"]["record_kind"], k["raw"]["record_kind_case"]) == ("complaint", "complaint")


def test_an_agency_record_and_a_complaint_carry_the_record_kind_the_site_prints():
    r = rec(CLOSURE_COMMENTS="Sent WQ violation letter.", STATUS_TYP="Closed")
    assert r["farm"]["record_kind"] == "agency_record" and r["raw"]["finding_rule"] == "violation_letter"
    r = rec()
    assert r["farm"]["record_kind"] == "complaint" and "finding_rule" not in r["raw"]


# ---------------------------------------------------------------- water reached and the water's name

def test_impact_to_surface_water_is_yes_on_a_self_report_in_the_exports_own_words():
    r = rec(COMPLAINANT="SELF REPORT", DESCRIPTION="Manure lagoon overtopped at the feedlot.", CLOSURE_COMMENTS=None,
            CLEANUP_SUMMARY=None)
    assert r["farm"]["record_kind"] == "agency_record"
    assert (r["farm"]["water_reached"], r["farm"]["water_reached_words"]) == ("yes", 'IMPACT_TO: "Surface Water"')
    assert r["raw"]["reached_water"] is True and r["raw"]["water_reached_said_by"] == "the export's IMPACT_TO column"
    assert r["waterbody_text"] == "Dugout Coulee" and "intake_note" not in r["raw"]
    assert r["raw"]["impact_to_words"] == 'IMPACT_TO: "Surface Water"'


def test_on_a_record_of_the_departments_finding_impact_to_is_the_complainants_and_never_a_yes():
    # 9617: "They sent a violation letter from the program", IMPACT_TO "Surface Water" coded from the complaint
    r = rec(CLOSURE_COMMENTS="As per programs recommendation closed the complaint. They sent a violation letter from "
                             "the program.", CLEANUP_SUMMARY=None, STATUS_TYP="Closed",
            DESCRIPTION="Every two years, runoff from the feedlot comes down an irrigation return ditch and runs into "
                        "a private fish pond.")
    assert r["farm"]["record_kind"] == "agency_record" and r["raw"]["record_kind_case"] == "department_finding"
    assert r["farm"]["water_reached"] == "not stated" and "reached_water" not in r["raw"]
    assert r["raw"]["impact_to_words"] == 'IMPACT_TO: "Surface Water"' and r["raw"]["intake_note"] == M.INTAKE_NOTE


def test_a_self_report_whose_own_words_leave_it_unknown_is_not_stated_beside_impact_to():
    # 25161, its names made up
    d = ("Self report of a potential release of an unknown amount of a water/manure mixture stemming from a feed lot "
         "that discharges into the Example River. The cause of the release was due to severe weather conditions. "
         "The release had not been contained at the time of the call. Also unknown if any of the contents discharged "
         "into the Example River.")
    r = rec(COMPLAINANT="SELF REPORT", DESCRIPTION=d, CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None,
            POLLUTANT_COMMENTS="Water Body: Example River")
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "not stated"
    assert "unknown if any of the contents discharged" in r["raw"]["_water_words"]
    assert r["raw"]["impact_to_words"] == 'IMPACT_TO: "Surface Water"' and r["waterbody_text"] == "Example River"
    # 24882's form: the party's words say the material is entering the river: yes, in those words
    r = rec(COMPLAINANT="SELF REPORT", CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None,
            DESCRIPTION="The caller stated that manure is releasing from a facility at the location provided. The "
                        "material is releasing into the Example River.")
    assert r["farm"]["water_reached"] == "yes"
    assert r["raw"]["water_reached_said_by"] == "the party's own report, as the department recorded it"


def test_a_complaints_intake_fields_never_make_water_reached_and_stay_as_its_own():
    r = rec()                                                  # ANONYMOUS, IMPACT_TO "Surface Water", a Water Body line
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
    assert "water_reached_words" not in r["farm"] and "reached_water" not in r["raw"]
    assert r["raw"]["impact_to"] == ["Surface Water"] and r["raw"]["impact_to_words"] == 'IMPACT_TO: "Surface Water"'
    assert r["raw"]["intake_note"] == M.INTAKE_NOTE
    assert r["waterbody_text"] == "Dugout Coulee"                # the complaint's water name, as written
    for d in ("When it rains, manure is getting washed into Example Creek.",
              "Complainant stated that the runoff from the corral does not reach surface waters."):
        r = rec(IMPACT_TO=None, DESCRIPTION=d, CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None)
        assert r["farm"]["water_reached"] == "not stated" and "_no_water_reason" not in r["raw"]


@pytest.mark.parametrize("impact", ["Soil", "Ground Water", "Air", "Other", None])
def test_another_impact_is_never_a_no(impact):
    r = rec(IMPACT_TO=impact, DESCRIPTION="Manure piles near the barn.", CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None,
            COMPLAINANT="SELF REPORT")
    assert r["farm"]["record_kind"] == "agency_record"
    assert r["farm"]["water_reached"] == "not stated" and "reached_water" not in r["raw"]


def test_on_an_agency_record_the_shared_rules_read_the_departments_text_then_a_self_reports_own_words():
    r = rec(IMPACT_TO=None, DESCRIPTION="When it rains, manure is getting washed into the creek.",
            CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None, COMPLAINANT="SELF REPORT")
    assert (r["farm"]["water_reached"], r["farm"]["water_reached_words"]) == (
        "yes", "When it rains, manure is getting washed into the creek")
    assert r["raw"]["water_reached_said_by"] == "the party's own report, as the department recorded it"
    r = rec(IMPACT_TO=None, DESCRIPTION="Manure ran into Example Creek.", CLEANUP_SUMMARY=None,
            CLOSURE_COMMENTS="Sent WQ violation letter. Manure did not reach Example Creek.", STATUS_TYP="Closed")
    assert r["farm"]["water_reached"] == "no"
    assert r["raw"]["_no_water_reason"] == 'the department\'s text says: "Manure did not reach Example Creek"'
    r = rec(IMPACT_TO=None, DESCRIPTION="Manure ran into Example Creek.", CLEANUP_SUMMARY=None,
            CLOSURE_COMMENTS="Sent WQ violation letter.", STATUS_TYP="Closed")
    assert r["farm"]["water_reached"] == "not stated"          # a finding's record reads the department's words only
    r = rec(IMPACT_TO=None, CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None, COMPLAINANT="SELF REPORT",
            DESCRIPTION="The operator stated that the runoff from the corral does not reach surface waters.")
    assert r["farm"]["water_reached"] == "no" and r["raw"]["reached_water"] is False
    assert r["raw"]["_no_water_reason"] == ('the party\'s own report says: "The operator stated that the runoff from '
                                            'the corral does not reach surface waters"')


@pytest.mark.parametrize("description,word", [
    # a forecast: the shared clause rules read it as no entry themselves, so nothing is left for the reader to set aside
    ("Complainant is concerned that runoff from the feedlot will eventually run into the creek.", None),
    # sediment with no waste named before it is another material by the shared rules, and "unsure if" a hedge: no yes
    ("Flood irrigation causes large amounts of sediment from the corral to enter an unnamed tributary.", None),
    ("The corral is 200 feet from the river, but the operator is unsure if runoff reaches the river.", None),
    # a concern stays the reader's own word to set a yes aside
    ("The operator is concerned that runoff from the corral entered the creek.", "concerned"),
])
def test_a_yes_said_as_a_doubt_a_future_or_of_sediment_is_set_aside(description, word):
    r = rec(IMPACT_TO=None, DESCRIPTION=description, CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None,
            COMPLAINT_TYPE="Animal Feedlot Operation", COMPLAINANT="SELF REPORT")
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "not stated"
    assert [x["word"].lower() for x in r["raw"].get("yes_set_aside", [])] == ([word] if word else [])


@pytest.mark.parametrize("comments,near,name", [
    ("Water Body: Lake Rogers", None, "Lake Rogers"),
    ("CATTLE WASTE\nWater Body Impact: Clark's Fork of the Yellowstone River", None,
     "Clark's Fork of the Yellowstone River"),
    ("Water Body: Unnamed Tributary of Sun River", None, "Unnamed Tributary of Sun River"),
    ("Water Body: Unnamed Drainage", None, None),
    ("Water Body: Irrigation Ditch", None, None),
    ("Water Body Impact: GROUNDWATER", None, None),
    ("Water Body: Unknown", None, None),
    ("Water Body: Freshwater Emergent Wetland", None, None),
    ("Water Body: Example Creek", "Other Creek", "Other Creek"),
    ("PIG WASTE.", None, None),
])
def test_the_waters_name_comes_from_the_departments_fields_only(comments, near, name):
    r = rec(POLLUTANT_COMMENTS=comments, NEAR_WATER=near, IMPACT_TO=None, CLOSURE_COMMENTS=None,
            CLEANUP_SUMMARY=None, DESCRIPTION="Cows stand in Third Creek all winter.")
    assert r["waterbody_text"] == name


# ---------------------------------------------------------------- times, place, names and amounts

def test_received_is_the_clock_time_in_montana_and_observed_a_day():
    r = rec()
    assert r["reported_at"] == "2026-09-14T15:49:00-06:00" and r["raw"]["reported_precision"] == "minute"
    assert r["started_at"] == "2026-09-12T00:00:00-06:00" and r["raw"]["started_basis"] == "observed"
    assert r["time_precision"] == "day" and r["ended_at"] is None
    r = rec(RECEIVED_DT="46001", OBSERVED_DT=None)                   # a whole number: a day, in winter
    assert r["reported_at"] == "2025-12-10T00:00:00-07:00" and r["time_precision"] == "day"
    assert r["started_at"] is None and "started_basis" not in r["raw"]


@pytest.mark.parametrize("text,received,day", [
    ("09/12/2026", "2026-09-14", "2026-09-12"),
    ("9/2/2026", "2026-09-14", "2026-09-02"),
    ("18-FEB-94", "1994-02-20", "1994-02-18"),
    ("18-FEB-05", "2005-02-20", "2005-02-18"),
    ("01-JAN-27", "2026-12-30", "2027-01-01"),
    ("ongoing", "2026-09-14", None),
    ("April 2003", "2003-05-01", None),
    ("1998", "1998-05-01", None),
    ("~8/28/2003", "2003-09-01", None),
    ("01/11//2024", "2024-01-12", None),
    ("13/40/2024", "2024-01-12", None),
])
def test_only_a_whole_observed_date_gives_a_start(text, received, day):
    from datetime import date
    got = M.observed_day(text, date.fromisoformat(received))
    assert (got.isoformat() if got else None) == day


def test_an_observed_text_that_is_no_date_stays_as_written():
    r = rec(OBSERVED_DT="ongoing")
    assert r["started_at"] is None and r["raw"]["observed_as_written"] == "ongoing"


@pytest.mark.parametrize("v,day,hm", [
    ("46279.659027777801", "2026-09-14", (15, 49)),
    ("46281", "2026-09-16", None),
    ("46279.9999999", "2026-09-15", (0, 0)),
    ("ongoing", None, None),
    ("12", None, None),
])
def test_an_excel_day_number_and_its_fraction(v, day, hm):
    d, got = M.serial_parts(v)
    assert (d.isoformat() if d else None, got) == (day, hm)


@pytest.mark.parametrize("lat,lon,kept", [
    ("48.020069999999997", "-111.06858", True),
    ("0", "0", False),
    ("48.02", "111.06858", False),
    ("4600.5", "-111.0", False),
    ("44.0", "-111.0", False),                                        # south of Montana
    (None, None, False),
])
def test_a_point_only_as_given_and_inside_montana(lat, lon, kept):
    r = rec(LATITUDE=lat, LONGITUDE=lon)
    assert (r["lat"] is not None) == kept and (r["coord_source"] == "source") == kept


def test_the_names_place_numbers_and_status_are_kept_as_written():
    r = rec(COMPLAINANT="ANONYMOUS", ANONYMOUS="Y", SITE_CONTACT="CONTACT, EXAMPLE", FACILITY="MTG010339",
            COUNTY="LEWIS AND CLARK", CITY="Helena", VIOLATION_LIST="75-5-605 MCA")
    assert M._county("MCCONE") == "McCone County" and M._county("SILVER BOW") == "Silver Bow County"
    raw = r["raw"]
    assert raw["county"] == "Lewis and Clark County" and raw["county_as_written"] == "LEWIS AND CLARK"
    assert raw["complainants"] == ["ANONYMOUS"] and raw["anonymous"] == ["Y"]
    assert raw["responsible_parties"] == ["EXAMPLE HILLS COLONY, INC"] and raw["site_contacts"] == ["CONTACT, EXAMPLE"]
    assert raw["permits"] == ["MTG010339"] and raw["facility_numbers"] == ["MTG010339"]
    assert raw["violation_list"] == "75-5-605 MCA" and raw["location"] == "100 Example Rd, Carter"
    assert r["farm"]["facility_as_written"] == "CARTER 100 EXAMPLE RD"
    assert r["farm"]["case_status_as_written"] == "Closed Referred to Program"
    assert r["source_url"] == M.ROOM_URL and "CVID 28546" in raw["lookup"]
    assert r["discharger_id"] is None and r["npdes_permit"] is None


@pytest.mark.parametrize("amt,unit,q,gal", [
    ("3000", "GALLONS", "3000 GALLONS", 3000),
    ("1000", "POUNDS", "1000 POUNDS", None),
    ("21.1", "MG/L", None, None),
    ("40000", "GPM", None, None),
    ("30", "UNITS", None, None),
    ("0", "GALLONS", None, None),
    (None, "GALLONS", None, None),
])
def test_an_amount_only_in_an_amounts_unit(amt, unit, q, gal):
    r = rec(POLLUTANT_AMT=amt, POLLUTANT_UNIT=unit)
    assert r["farm"].get("quantity_as_written") == q and r["volume_gal"] == gal


def test_the_animal_by_the_shared_rule_quotes_its_words():
    r = rec(POLLUTANT_COMMENTS="CATTLE WASTE\nWater Body: Example Creek")
    assert (r["farm"]["animal"], r["farm"]["animal_basis"]) == ("cattle", 'the material: "CATTLE WASTE"')
    r = rec(POLLUTANT_COMMENTS=None, DESCRIPTION="Liquid hog manure ran into the coulee.")
    assert (r["farm"]["animal"], r["farm"]["animal_basis"]) == ("swine", 'the narrative: "hog manure"')
    r = rec(POLLUTANT_COMMENTS=None, DESCRIPTION="Manure ran into the coulee.", RESP_PARTY="EXAMPLE FEEDLOT INC")
    assert (r["farm"]["animal"], r["farm"]["animal_basis"]) == ("cattle", 'the responsible party: "EXAMPLE FEEDLOT '
                                                                          'INC"')


# ---------------------------------------------------------------- the saved state

def export(day="2026-10-15", fid="235356"):
    return {"request_id": "26-PIR-2505", "file_id": fid, "file_name": NAME, "day": day, "published": "x"}


def test_a_newer_export_replaces_rows_and_keeps_a_cvid_gone_from_it_or_refiled_with_that_exports_day():
    state: dict = {}
    base = [row(str(100 + i)) for i in range(30)] + filler(20)
    M.fold(state, M.read_export(xlsx(base)), export(), AT)
    newer = [row("100", STATUS_TYP="Closed"), row("102", POLLUTANT_TYPE="Diesel", COMPLAINT_TYPE="Water Quality")] + \
        [row(str(100 + i)) for i in range(3, 30)] + filler(20) + [row("200")]
    newer_export = dict(export("2026-12-20", "300000"), request_id="27-PIR-0100",
                        file_name="20261220_Qry_ENF_Complaints.xlsx")
    done = M.fold(state, M.read_export(xlsx(newer)), newer_export, "2027-01-30T07:00:00Z")
    assert done == {"added": 1, "updated": 1, "gone": 1, "refiled": ["102"], "unselected": []}
    recs = {r["source_record_id"]: r for r in M.records(state, AT)[0]}
    assert len(recs) == 31 and {"101", "102", "200"} <= set(recs)          # nothing saved is deleted
    assert recs["100"]["farm"]["case_status_as_written"] == "Closed"
    # the day of the export that dropped it, never the day of the run
    assert recs["101"]["raw"]["no_longer_listed_since"] == "2026-12-20"
    assert recs["101"]["raw"]["last_seen_in_export"] == "2026-10-15"
    assert recs["102"]["raw"]["no_longer_a_candidate_since"] == "2026-12-20"
    assert recs["102"]["raw"]["refiled_note"] == M.REFILED_NOTE and recs["102"]["material"] == "Manure/Nutrients"
    # each record cites the export it was last read from
    assert recs["101"]["raw"]["export"]["request_id"] == "26-PIR-2505" and NAME in recs["101"]["raw"]["lookup"]
    assert recs["101"]["raw"]["file_url"].endswith("&id=235356")
    assert recs["100"]["raw"]["export"]["file_name"] == "20261220_Qry_ENF_Complaints.xlsx"
    assert recs["100"]["raw"]["export"]["day"] == "2026-12-20" and "27-PIR-0100" in recs["100"]["raw"]["lookup"]
    again = M.fold(state, M.read_export(xlsx(newer)), newer_export, "2027-01-31T07:00:00Z")
    assert again == {"added": 0, "updated": 0, "gone": 0, "refiled": [], "unselected": []}
    assert len(M.records(state, AT)[0]) == 31
    back = M.fold(state, M.read_export(xlsx(base + [row("200")])), dict(newer_export, day="2027-01-05"), AT)
    assert back["added"] == 0
    recs = {r["source_record_id"]: r for r in M.records(state, AT)[0]}
    assert "no_longer_a_candidate_since" not in recs["102"]["raw"]
    assert "no_longer_listed_since" not in recs["101"]["raw"]


def test_a_short_older_or_emptied_export_is_refused_and_a_few_rows_short_is_taken():
    state: dict = {}
    full = [row(str(100 + i)) for i in range(20)] + filler(80)
    M.fold(state, M.read_export(xlsx(full)), export(), AT)
    with pytest.raises(M.ReadError, match="short file"):
        M.check_read(state, M.read_export(xlsx(full[:80])))
    with pytest.raises(M.ReadError, match="older file"):
        M.check_read(state, M.read_export(xlsx([dict(r, RECEIVED_DT="46001") for r in full])))
    with pytest.raises(M.ReadError, match="CLEANUP_SUMMARY"):
        M.check_read(state, M.read_export(xlsx([dict(r, CLEANUP_SUMMARY=None) for r in full])))
    lost = [dict(r, LATITUDE=None) if i % 2 else r for i, r in enumerate(full)]
    with pytest.raises(M.ReadError, match="LATITUDE are filled on fewer rows"):
        M.check_read(state, M.read_export(xlsx(lost)))
    M.check_read(state, M.read_export(xlsx(full[:19] + filler(79))))     # a few short: taken


# ---------------------------------------------------------------- the run

class Resp:
    def __init__(self, body: bytes, status: int = 200, headers=None, redirect=False):
        self.body, self.status_code, self.is_redirect = body, status, redirect
        self.headers = {"Content-Length": str(len(body)), **(headers or {})}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        pass


class Room:
    """The reading room: its list and its files by file id."""

    def __init__(self, monkeypatch, entries, files):
        self.entries, self.files, self.seen, self.status = entries, files, [], {}

        def get(url, **k):
            self.seen.append(url)
            assert k["source_id"] == M.SOURCE_ID and k["allow_redirects"] is False and k["stream"] is True
            if url == M.list_url():
                if "list" in self.status:
                    return Resp(b"busy", status=self.status["list"], redirect=self.status["list"] in (301, 302))
                return Resp(json.dumps(self.entries).encode())
            fid = re.search(r"&id=(\d+)$", url).group(1)
            if fid in self.status:
                return Resp(b"", status=self.status[fid], redirect=self.status[fid] in (301, 302))
            return Resp(self.files[fid])
        monkeypatch.setattr(M, "http_get", get)


def run(tmp_path, at=AT, *extra):
    out = tmp_path / "out.json"
    rc = M.main(["--at", at, "--state", str(tmp_path / "s.json"), "--out", str(out), *extra])
    return rc, json.loads(out.read_text())


BOOK = xlsx([row("100"), row("101", DESCRIPTION="Cattle wade in Example Creek all winter.", IMPACT_TO=None)] +
            filler(20))


def test_a_first_run_asks_the_list_then_the_newest_file_and_a_later_day_asks_the_list_alone(tmp_path, monkeypatch):
    room = Room(monkeypatch, ROOM[:3], {"235356": BOOK})
    slept = []
    monkeypatch.setattr(M.time, "sleep", lambda s: slept.append(s))
    rc, ev = run(tmp_path)
    assert rc == 0 and ev["ok"] is True and len(ev["records"]) == 2
    assert room.seen == [M.list_url(), M.file_url({"file_name": NAME, "file_id": "235356"})]
    assert slept == [M.PAUSE_S, M.PAUSE_S] and ev["meta"]["requests"] == 2
    assert ev["meta"]["export"]["day"] == "2026-10-15" and ev["meta"]["export"]["request_id"] == "26-PIR-2505"
    rc, ev = run(tmp_path, "2026-12-24T20:00:00Z")                     # within CHECK_H: nothing asked
    assert len(room.seen) == 2 and ev["meta"]["requests"] == 0 and len(ev["records"]) == 2
    rc, ev = run(tmp_path, "2026-12-25T07:00:00Z")                     # a day later: the list, no newer export
    assert room.seen[2:] == [M.list_url()] and ev["meta"]["requests"] == 1 and ev["ok"] is True
    assert ev["meta"]["note"].startswith("no newer export")


def test_a_second_posting_of_the_export_read_is_never_read_again_and_a_newer_one_is(tmp_path, monkeypatch):
    room = Room(monkeypatch, ROOM[:3], {"235356": BOOK, "235867": BOOK})
    run(tmp_path)
    room.entries = ROOM[:4]                                           # 26-PIR-2577, the same day
    run(tmp_path, "2026-12-25T07:00:00Z")
    assert room.seen[2:] == [M.list_url()]
    newer = entry("27-PIR-0100", "300100", "20270110_Qry_ENF_Complaints.xlsx", "2027-01-12 09:00")
    room.entries = ROOM[:4] + [newer]
    room.files["300100"] = xlsx([row("100", STATUS_TYP="Closed"), row("101", IMPACT_TO=None,
                                 DESCRIPTION="Cattle wade in Example Creek all winter."), row("102")] + filler(20))
    rc, ev = run(tmp_path, "2027-01-13T07:00:00Z")
    assert room.seen[-1].endswith("&id=300100") and len(ev["records"]) == 3
    assert ev["meta"]["export"]["day"] == "2027-01-10"


def test_a_zip_posted_later_is_opened_once_in_memory_and_its_export_read(tmp_path, monkeypatch):
    member = "20270110_Qry_ENF_Complaints-EscCase.xlsx"
    z = zipped({"26-PIR-9000/Formal.xlsx": b"x", f"../{member}": xlsx([row("100"), row("104")] + filler(20),
                                                                     header=HEADER + ["RELATED CASE FID"])})
    later = entry("27-PIR-0200", "300200", "27-PIR-0200-Release.zip", "2027-01-12 09:00")
    room = Room(monkeypatch, ROOM[:3] + [later], {"235356": BOOK, "300200": z})
    made = []
    real = M.tempfile.mkdtemp
    monkeypatch.setattr(M.tempfile, "mkdtemp", lambda **k: made.append(real(dir=tmp_path, **k)) or made[-1])
    rc, ev = run(tmp_path)
    assert [u.rsplit("=", 1)[1] for u in room.seen[1:]] == ["300200"]   # the zip, read from what was received
    assert ev["meta"]["export"]["member"] == member and ev["meta"]["export"]["day"] == "2027-01-10"
    assert sorted(r["source_record_id"] for r in ev["records"]) == ["100", "104"]
    assert all(not Path(m).exists() for m in made)                    # the scratch folder is removed
    assert not (tmp_path / ".." / member).exists()
    run(tmp_path, "2027-01-14T07:00:00Z")
    assert room.seen[-1] == M.list_url()                              # the zip is never opened again


def test_a_zip_with_no_export_is_remembered_and_the_named_export_read(tmp_path, monkeypatch):
    later = entry("27-PIR-0300", "300300", "27-PIR-0300-Release.zip", "2027-01-12 09:00")
    room = Room(monkeypatch, ROOM[:3] + [later], {"235356": BOOK, "300300": zipped({"Coal_Report.xlsx": b"x"})})
    rc, ev = run(tmp_path)
    assert [u.rsplit("=", 1)[1] for u in room.seen[1:]] == ["300300", "235356"]
    state = json.loads((tmp_path / "s.json").read_text())
    assert state["zips"]["300300"]["member"] is None and len(ev["records"]) == 2


@pytest.mark.parametrize("change,why", [
    ({"list": 500}, "HTTPError"),
    ({"list": 302}, "redirect"),
    ({"235356": 404}, "HTTPError"),
    ({"235356": 302}, "redirect"),
])
def test_a_failed_answer_keeps_the_saved_records_and_says_why(tmp_path, monkeypatch, change, why):
    room = Room(monkeypatch, ROOM[:3], {"235356": BOOK})
    run(tmp_path)
    room.entries = ROOM[:3] + [entry("27-PIR-0100", "235356", "20270110_Qry_ENF_Complaints.xlsx", "2027-01-12")]
    room.status = change
    rc, ev = run(tmp_path, "2027-01-13T07:00:00Z")
    assert rc == 0 and ev["ok"] is False and len(ev["records"]) == 2 and why in ev["error"]


def test_a_first_run_that_fails_writes_no_records(tmp_path, monkeypatch):
    room = Room(monkeypatch, ROOM[:3], {"235356": b"<html>busy</html>"})
    rc, ev = run(tmp_path)
    assert rc == 1 and ev["ok"] is False and ev["records"] == [] and "workbook or a zip" in ev["error"]
    room.files["235356"] = BOOK
    rc, ev = run(tmp_path, "2026-12-25T07:00:00Z")                    # the next day's check reads it
    assert rc == 0 and len(ev["records"]) == 2


def test_an_answer_over_its_bound_is_refused_before_or_while_it_is_received(tmp_path, monkeypatch):
    Room(monkeypatch, ROOM[:3], {"235356": BOOK})
    monkeypatch.setattr(M, "MAX_BYTES", 1000)
    rc, ev = run(tmp_path)
    assert ev["ok"] is False and "over the limit of 1000" in ev["error"]

    class NoLength(Resp):
        def __init__(self, body):
            super().__init__(body)
            self.headers = {}
    monkeypatch.setattr(M, "http_get", lambda url, **k: NoLength(json.dumps(ROOM[:3]).encode() if "contentSearch"
                                                                 in url else BOOK))
    rc, ev = run(tmp_path, "2026-12-25T07:00:00Z")
    assert ev["ok"] is False and "passed 1000 bytes" in ev["error"]


def test_the_run_limit_is_25_minutes_and_holds_before_each_request_while_receiving_and_before_the_fold(
        tmp_path, monkeypatch):
    assert M.RUN_LIMIT_S == 25 * 60 and M.CHECK_H == 20
    Room(monkeypatch, ROOM[:3], {"235356": BOOK})
    monkeypatch.setattr(M, "RUN_LIMIT_S", 0)
    rc, ev = run(tmp_path)
    assert ev["ok"] is False and "time limit" in ev["error"] and ev["meta"]["requests"] == 0
    monkeypatch.setattr(M, "RUN_LIMIT_S", 25 * 60)
    t = [0.0]
    monkeypatch.setattr(M.time, "monotonic", lambda: t[0])

    class Slow(Resp):
        def iter_content(self, n):
            for i in range(0, len(self.body), n):
                t[0] += 1000
                yield self.body[i:i + n]
    monkeypatch.setattr(M, "http_get", lambda url, **k: Slow(json.dumps(ROOM[:3]).encode() if "contentSearch" in url
                                                             else BOOK))
    rc, ev = run(tmp_path, "2026-12-25T07:00:00Z", "--force")
    assert ev["ok"] is False and "time limit" in ev["error"] and ev["records"] == []
    t[0] = 0.0
    Room(monkeypatch, ROOM[:3], {"235356": BOOK})
    real = M.read_export

    def slow_read(src, deadline=None):
        out = real(src, deadline)
        t[0] += 26 * 60
        return out
    monkeypatch.setattr(M, "read_export", slow_read)
    rc, ev = run(tmp_path, "2026-12-26T07:00:00Z")
    assert ev["ok"] is False and "before the read was folded" in ev["error"] and ev["records"] == []


def test_a_saved_file_replays_a_run(tmp_path):
    p = tmp_path / NAME
    p.write_bytes(BOOK)
    rc, ev = run(tmp_path, AT, "--export-file", str(p), "--request-id", "26-PIR-2505")
    assert rc == 0 and len(ev["records"]) == 2 and ev["meta"]["export"]["day"] == "2026-10-15"
    rc, ev = run(tmp_path, AT, "--list-file", str(tmp_path / "missing.json"))
    assert ev["ok"] is False and len(ev["records"]) == 2


# ---------------------------------------------------------------- status

def moved(r: dict, **kw) -> dict:
    out = copy.deepcopy(r)
    out["raw"] = {**out["raw"], "state": "MA"}
    out.update(kw)
    return out


def test_status_a_complaint_on_a_named_water_colours_nothing_and_an_agency_record_has_intervals(monkeypatch):
    monkeypatch.setattr(ST, "_RULES", RULES)
    r = moved(rec(), reported_at=iso(NOW - 2 * D), started_at=None, water_slugs=["other-pond-ma"], water_match="name",
              lat=None, lon=None, coord_source=None)
    assert ST.event_intervals(r, "MA", NOW) == []
    w = world(tmp_events([r]))
    w["reaches"] = {}
    st, _ = ST.build(now=NOW, write=False, state_outlines=_ma(), **w)
    assert st["waters"].get("other-pond-ma", {}).get("status", "grey") == "grey"
    assert st["placements"][r["event_id"]]["unconfirmed_complaint"]["label"] == "complaint, not confirmed"
    a = moved(rec(CLOSURE_COMMENTS="Sent WQ violation letter.", STATUS_TYP="Closed"), reported_at=iso(NOW - 2 * D),
              started_at=None, water_slugs=["other-pond-ma"], water_match="name", lat=None, lon=None,
              coord_source=None)
    assert ST.event_intervals(a, "MA", NOW) != []


# ---------------------------------------------------------------- unreadable files, abbreviations, pets, drift

def patched(data: bytes, method: int | None = None, flags: int | None = None) -> bytes:
    """A workbook with every member's compression method or flag bits rewritten in its local and central headers: 9
    is deflate64, which the library cannot expand; flag bit 1 marks a member encrypted."""
    import struct
    b = bytearray(data)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = z.infolist()
        pos = z.start_dir
    for info in infos:
        o = info.header_offset
        assert b[o:o + 4] == b"PK\x03\x04"
        if method is not None:
            b[o + 8:o + 10] = struct.pack("<H", method)
        if flags is not None:
            b[o + 6:o + 8] = struct.pack("<H", flags)
    for _ in infos:
        assert b[pos:pos + 4] == b"PK\x01\x02"
        if method is not None:
            b[pos + 10:pos + 12] = struct.pack("<H", method)
        if flags is not None:
            b[pos + 8:pos + 10] = struct.pack("<H", flags)
        n, x, c = struct.unpack("<HHH", bytes(b[pos + 28:pos + 34]))
        pos += 46 + n + x + c
    return bytes(b)


@pytest.mark.parametrize("change", [{"method": 9}, {"flags": 1}])
def test_a_workbook_the_library_cannot_open_is_a_refused_read_in_fixed_words(change):
    data = patched(xlsx([row()] + filler(5)), **change)
    with pytest.raises(M.ReadError) as err:
        M.read_export(data)
    assert str(err.value) in ("the export cannot be read whole: a damaged, encrypted or unsupported file",
                              "the export is not an xlsx workbook")
    z = zipped({"Release/20270110_Qry_ENF_Complaints.xlsx": xlsx([row()])})
    with pytest.raises(M.ReadError, match="cannot be read: a damaged, encrypted or unsupported member|not a zip"):
        p = Path(M.tempfile.mkdtemp()) / "r.zip"
        p.write_bytes(patched(z, **change))
        M.workbook_of(p, "27-PIR-0001-Release.zip")


@pytest.mark.parametrize("change", [{"method": 9}, {"flags": 1}])
def test_a_refused_file_keeps_the_saved_records_and_is_never_asked_for_again_while_the_room_lists_it(
        tmp_path, monkeypatch, change):
    room = Room(monkeypatch, ROOM[:3], {"235356": BOOK})
    run(tmp_path)
    bad = entry("27-PIR-0100", "300100", "20270110_Qry_ENF_Complaints.xlsx", "2027-01-12 09:00")
    room.entries = ROOM[:3] + [bad]
    room.files["300100"] = patched(xlsx([row("100"), row("101")] + filler(20)), **change)
    rc, ev = run(tmp_path, "2027-01-13T07:00:00Z")
    assert rc == 0 and ev["ok"] is False and len(ev["records"]) == 2
    assert "refused: 27-PIR-0100 20270110_Qry_ENF_Complaints.xlsx (file id 300100)" in ev["error"]
    assert "Traceback" not in ev["error"] and "password" not in ev["error"] and "compression" not in ev["error"]
    refused = ev["meta"]["refused_files"]
    assert [(x["request_id"], x["file_id"], x["day"], x["bytes"]) for x in refused] == [
        ("27-PIR-0100", "300100", "2027-01-10", len(room.files["300100"]))]
    rc, ev = run(tmp_path, "2027-01-14T07:00:00Z")                     # a day later: the list alone
    assert room.seen[-1] == M.list_url() and ev["ok"] is True and "was refused on 2027-01-13" in ev["meta"]["note"]
    room.entries = ROOM[:3] + [dict(bad, publishedDate="2027-01-20 09:00")]   # posted again: another file
    room.files["300100"] = xlsx([row("100"), row("101"), row("102")] + filler(20))
    rc, ev = run(tmp_path, "2027-01-21T07:00:00Z")
    assert room.seen[-1].endswith("&id=300100") and len(ev["records"]) == 3 and ev["ok"] is True


def test_a_refused_newest_file_lets_the_next_newest_be_read_in_the_same_run(tmp_path, monkeypatch):
    short = entry("27-PIR-0200", "300200", "20270201_Qry_ENF_Complaints.xlsx", "2027-02-02 09:00")
    full = entry("27-PIR-0100", "300100", "20270110_Qry_ENF_Complaints.xlsx", "2027-01-12 09:00")
    room = Room(monkeypatch, ROOM[:3], {"235356": xlsx([row(str(100 + i)) for i in range(20)] + filler(20))})
    run(tmp_path)
    room.entries = ROOM[:3] + [full, short]
    room.files["300200"] = xlsx([row("100")] + filler(20))             # a filtered release named like the export
    room.files["300100"] = xlsx([row(str(100 + i)) for i in range(21)] + filler(20))
    rc, ev = run(tmp_path, "2027-02-03T07:00:00Z")
    assert [u.rsplit("=", 1)[1] for u in room.seen[-2:]] == ["300200", "300100"]
    assert ev["meta"]["export"]["day"] == "2027-01-10" and len(ev["records"]) == 21
    assert "refused: 27-PIR-0200" in ev["error"] and "short file" in ev["error"]


def test_the_check_time_is_saved_before_the_first_request(tmp_path, monkeypatch):
    seen = []

    def get(url, **k):
        seen.append(json.loads((tmp_path / "s.json").read_text())["room"]["checked_at"])
        raise KeyboardInterrupt                              # the run stopped on the way: the cap, a crash
    monkeypatch.setattr(M, "http_get", get)
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path)
    assert seen == [AT]


def test_an_unexpected_error_names_its_class_and_never_its_text(tmp_path, monkeypatch):
    def get(url, **k):
        raise LookupError("secret words from a library")
    monkeypatch.setattr(M, "http_get", get)
    rc, ev = run(tmp_path)
    assert ev["ok"] is False and "an unexpected LookupError in the reader" in ev["error"]
    assert "secret" not in json.dumps(ev)


@pytest.mark.parametrize("field,text,words", [
    ("CLOSURE_COMMENTS", "As per programs recommendations closed. They sent a VL from the program.",
     "They sent a VL from the program"),
    ("CLOSURE_COMMENTS", "Sent VL/CL cc'ed appropriate parties", "Sent VL/CL cc'ed appropriate parties"),
    ("CLEANUP_SUMMARY", "SW conducted a site investigation 8/4 and sent a VL.",
     "SW conducted a site investigation 8/4 and sent a VL"),
    ("CLOSURE_COMMENTS", "Sent NOV to RP.", "Sent NOV to RP"),
])
def test_the_departments_abbreviations_vl_and_nov_are_its_violation_letter(field, text, words):
    k, basis = kind(**{"CLOSURE_COMMENTS": None, "CLEANUP_SUMMARY": None, field: text, "STATUS_TYP": "Closed"})
    assert k == "agency_record" and basis.endswith(f': "{words}"')


@pytest.mark.parametrize("text", [
    "Issue VL for unapproved operation.", "Send WQA VL.", "Contact RP; issue VL if necessarry.", "No VL. CL Sent.",
    "Response to VL from RP.", "sent a vl to the county.",
    "Sent letter to RP on Nov. 12, 2005.", "Mailed the closure letter in NOV 2004.", "Sent CL in Nov 2004.",
    "EC observed that the discharge had stopped.", "VERIFIED DISCHARGE TO BE STORM WATER FROM PARKING AREA.",
])
def test_an_instruction_a_month_or_a_stopped_discharge_is_no_finding(text):
    assert kind(CLOSURE_COMMENTS=text, CLEANUP_SUMMARY=None, STATUS_TYP="Closed")[0] == "complaint"


@pytest.mark.parametrize("description,pollutant,ctype,want", [
    ("RP was observed cleaning up dog manure in her yard and throwing it into Example Creek. There is not a noticeable "
     "stockpile of manure in the creek, it washes away.", "Manure/Nutrients", "Water Quality", "pet_or_human_waste"),
    ("Packing plant has 2-3 unlined lagoons close to Example Creek. Lagoon dimensions and number of cattle processed "
     "weekly at the plant are unknown.", "Manure/Nutrients", "Water Quality", "slaughter_or_processing"),
    ("R.P. operates a commercial turkey farm and pumps the waste water from the butchering operation into a coulee.",
     "Other", "Concentrated Animal Feedlot Operation", "livestock_named"),
    ("Tanker-truck rolled and spilled large quantity of milk on residential lawn in winter.", "Manure/Nutrients",
     "Spills Impacting Soils Only", "milk"),
    ("Grain elevator discharge, rotting grain and vegetable oil, draining toward the Milk River.", "Manure/Nutrients",
     "Water Quality", "no_livestock_waste_named"),
    ("RP has nine horses in a corral. Horse manure continues to be stockpiled and nutrients could leach into shallow "
     "aquifers. The odors are bad.", "Manure/Nutrients", "Solid Waste", "manure_named"),
    ("The complainant has concerns about a mink farm. The mink feces has been piled up outside of the mink building "
     "and runoff is directed into a drainage.", "Manure/Nutrients", "Water Quality", "livestock_named"),
    ("R.P. is applying liquid cow manure through a sprinkler gun. Neighbors are sick from the odor and drift from the "
     "sprinkler gun is coming onto their property.", "Other", "Concentrated Animal Feedlot Operation",
     "manure_named"),
    ("RP has a large amount of dead carcasses in a pile. The rain is causing the waste to go onto road. RP also has a "
     "dust problem.", "Solid Waste", "Concentrated Animal Feedlot Operation", "feedlot_type"),
    ("Hutterite colony is spreading lagoon waste on frozen ground. The odor is offensive.", "Other",
     "Concentrated Animal Feedlot Operation", "odour_only"),
    ("Burning urine- and manure-soaked straw from 20 horses. The wind carries the smoke and smell onto the "
     "complainant's property.", "Manure/Nutrients", "Air Quality Open Burning", "odour_only"),
    ("Odor and flies due to the hog operation. The DEQ investigator is welcome to come onto his property.", "Odor",
     "Concentrated Animal Feedlot Operation", "odour_only"),
    ("Lagoons fill up and overflow onto the complainant's property. The water is brown and smells of sewage.",
     "Manure/Nutrients", "Water Quality", "no_livestock_waste_named"),
    ("Algae growth in the stream. There are no septic systems or dog walking areas near it.", "Manure/Nutrients",
     "Water Quality", "no_livestock_waste_named"),
])
def test_the_selection_of_pets_slaughter_milk_leaching_fur_farms_drift_and_smells(description, pollutant, ctype, want):
    assert cls(description, pollutant, ctype, RESP_PARTY="EXAMPLE DAIRIES INC", SITE_NAME="EXAMPLE DAIRY",
               CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None) == want


def test_a_fur_farms_animal_is_named_as_written_and_the_shared_list_stays_as_it_is():
    r = rec(DESCRIPTION="The mink feces has been piled up outside of the mink building and runoff is directed into a "
                        "drainage.", POLLUTANT_COMMENTS=None, CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None)
    assert r["farm"]["animal"] == "not stated" and r["raw"]["animal_as_written"] == "mink"
    assert "mink" not in S_ANIMALS()


def S_ANIMALS() -> str:
    from ingest import ia_dnr_focomp_spills as SH
    return " ".join(rx.pattern for rx in SH.ANIMAL_WORDS.values())


def test_an_observed_day_after_the_day_received_gives_no_start_and_stays_as_written_with_a_note():
    # 11986: received 2008-03-12, observed "07/15/2008"; a later observation is not the release's start
    r = rec(OBSERVED_DT="09/20/2026")                                 # received 2026-09-14 15:49
    assert r["started_at"] is None and "started_basis" not in r["raw"] and r["raw"]["started_precision"] is None
    assert r["raw"]["observed_as_written"] == "09/20/2026" and r["raw"]["observed_note"] == M.OBSERVED_NOTE
    assert r["reported_at"] == "2026-09-14T15:49:00-06:00" and r["time_precision"] == "minute"
    same_day = rec(OBSERVED_DT="09/14/2026")
    assert same_day["started_at"] == "2026-09-14T00:00:00-06:00" and "observed_note" not in same_day["raw"]
    assert "observed_note" not in rec()["raw"] and rec()["started_at"] == "2026-09-12T00:00:00-06:00"
    assert M.OBSERVED_NOTE == ("The department wrote an observed day later than the day it received the complaint, "
                               "so we give no start.")


# ---------------------------------------------------------------- a farm's butchering waste, months, stopped
# discharges, doubts, smells, fur farms and a changed complaint

def test_a_farms_own_butchering_waste_is_farm_waste_and_a_packing_plant_or_butcher_stays_out():
    # 5824, its names made up: a CAFO's turkey farm pumping its butchering wastewater into a coulee
    r = rec(cvid="5824", DESCRIPTION="R.P. OPERATES A COMMERCIAL TURKEY FARM AND PUMPS THE WASTE WATER FROM THE "
                                     "BUTCHERING OPERATION AND THE WATER USED TO THAW FROZEN TURKEYS INTO A COULEE.",
            COMPLAINT_TYPE="Concentrated Animal Feedlot Operation", POLLUTANT_TYPE="Other", PERMIT=None,
            POLLUTANT_COMMENTS="UNKNOWN. WASH WATER FROM TURKEY-BUTCHERING OPERATION.\n"
                               "Water Body Impact: EXAMPLE RIVER",
            STATUS_TYP="Closed By Program",
            CLOSURE_COMMENTS="Example informs EC that the RP has returned to compliance.",
            CLEANUP_SUMMARY="12/4/02: EC discussed the analytical results with the permit section. They agreed to "
                            "accept the referral based on apparent discharge in violation of the permit.\n11/20/02: "
                            "The lab report received indicaes a wastewater discharge.\n12/10/01: CLOSE "
                            "COMPLAINT WITH COPY TO WPB FOR PERMIT#MTG010047.")
    assert r["raw"]["selection"] == {"class": "livestock_named", "words": "TURKEY FARM"}
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"   # "apparent"
    blank = {"RESP_PARTY": "EXAMPLE, PAT", "SITE_NAME": "EXAMPLE 1 MAIN ST", "CLOSURE_COMMENTS": None,
             "CLEANUP_SUMMARY": None}
    # an animal farm or ranch named as the source
    assert cls("R.P. operates a commercial hog farm and pumps wash water from the slaughter room into a coulee.",
               **blank) == "livestock_named"
    assert cls("The cattle ranch butchers steers and dumps the blood into the creek.", **blank) == "livestock_named"
    # a CAFO general permit number in PERMIT, FACILITY or the department's texts, or a feedlot type
    butcher = "The RP butchers cattle and rinses the blood into the ditch."
    assert cls(butcher, **blank) == "slaughter_or_processing"
    assert cls(butcher, PERMIT="MTG010047", **blank) == "livestock_named"
    assert cls(butcher, PERMIT=None, FACILITY="MT-G010140", **blank) == "livestock_named"
    assert cls(butcher, **dict(blank, CLEANUP_SUMMARY="Copy to the permit section for PERMIT#MTG010047.")) == \
        "livestock_named"
    assert cls(butcher, ctype="Animal Feedlot Operation", **blank) == "livestock_named"
    assert cls("Slaughter wastewater collects behind the barn.", ctype="Animal Feedlot Operation", **blank) == \
        "feedlot_type"
    assert M.classify([row(DESCRIPTION="Wastewater collects behind the barn.", COMPLAINT_TYPE="Water Quality",
                           PERMIT="MTG-010137", POLLUTANT_COMMENTS=None, **blank)]) == ("feedlot_type", "MTG-010137")
    # a butcher, a packing plant and a farm's name in a road's name stay out (7485, 9199)
    assert cls("The RP is butchering animals outside and rinses the waste into the local sewer system.",
               ctype="Municiple Waste Water", comments="Animal Waste.", **blank) == "slaughter_or_processing"
    assert cls("The butcher shop on Hog Farm Road rinses cattle blood into the ditch.", **blank) == \
        "slaughter_or_processing"


@pytest.mark.parametrize("text,kind_", [
    ("MAILED CLOSURE LETTER IN NOV, 2004.", "complaint"),
    ("Sent closure letter in NOV.", "complaint"),
    ("Sent closure letter in  NOV.", "complaint"),
    ("Mailed the closure letter NOV, 2004.", "complaint"),
    ("Closure letter sent at the end of NOV.", "complaint"),
    ("Sent NOV to RP.", "agency_record"),
    ("SENT NOV TO RP ON 11/3/04.", "agency_record"),
])
def test_nov_after_in_or_of_or_before_a_year_is_the_month(text, kind_):
    assert kind(CLOSURE_COMMENTS=text, CLEANUP_SUMMARY=None, STATUS_TYP="Closed")[0] == kind_


@pytest.mark.parametrize("text,kind_", [
    ("EC observed that the discharge has since stopped.", "complaint"),
    ("Staff observed that the discharge had already stopped.", "complaint"),
    ("EC observed the discharge was no longer occurring.", "complaint"),
    ("Staff observed a discharge, but it has since stopped.", "complaint"),
    ("EC observed discharge from the lagoon had stopped.", "complaint"),
    ("EC verified the discharge was from a neighbor's septic.", "complaint"),
    ("EC verified the discharge came from a broken water line.", "complaint"),
    ("Staff documented a discharge traced to another property.", "complaint"),
    # another's stop, or a source of the farm's own, leaves the finding standing
    ("EC observed a discharge from the lagoon to the coulee and the RP has stopped the pump.", "agency_record"),
    ("Staff observed a discharge from the lagoon that was flowing to the irrigation ditch.", "agency_record"),
    ("Staff observed a discharge coming from the feedlot during rain events.", "agency_record"),
])
def test_a_discharge_found_stopped_or_from_another_source_is_no_finding(text, kind_):
    assert kind(CLOSURE_COMMENTS=text, CLEANUP_SUMMARY=None, STATUS_TYP="Closed")[0] == kind_


@pytest.mark.parametrize("description,impact,words", [
    ("Manure lagoon overflowed. It is not known whether the creek was reached.", "Surface Water",
     "It is not known whether the creek was reached"),
    ("Manure lagoon overflowed into the ditch. Whether any reached Example River has not been determined.",
     "Surface Water", "Whether any reached Example River has not been determined"),
    ("Unknown whether any manure reached Example Creek.", "Surface Water",
     "Unknown whether any manure reached Example Creek"),
    ("It is about 200 feet to the river, but complainant is unsure if pollution reaches the river.", None,
     "It is about 200 feet to the river, but complainant is unsure if pollution reaches the river"),
    ("Complainant was unable to observe if waste has entered pond.", None,
     "Complainant was unable to observe if waste has entered pond"),
])
def test_a_self_report_that_leaves_open_whether_waste_reached_water_is_not_stated(description, impact, words):
    r = rec(COMPLAINANT="SELF REPORT", DESCRIPTION=description, IMPACT_TO=impact, CLOSURE_COMMENTS=None,
            CLEANUP_SUMMARY=None)
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["water_reached"] == "not stated"
    assert r["raw"]["_water_words"] == words and "water_reached_words" not in r["farm"]


def test_an_unknown_amount_name_or_cause_leaves_a_self_reports_water_reached_standing():
    for d, words in (("An unknown amount of manure entered Example Creek.",
                      "An unknown amount of manure entered Example Creek"),
                     ("The caller is unsure of the name of the creek. Manure ran into the creek.",
                      "Manure ran into the creek"),
                     ("Manure lagoon overtopped at the feedlot. The cause is unknown.", 'IMPACT_TO: "Surface Water"')):
        r = rec(COMPLAINANT="SELF REPORT", DESCRIPTION=d, CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None)
        assert (r["farm"]["water_reached"], r["farm"]["water_reached_words"]) == ("yes", words)


def test_a_smell_drifting_moves_no_waste_and_waste_spray_or_runoff_moving_off_does():
    blank = {"RESP_PARTY": "EXAMPLE, PAT", "SITE_NAME": "EXAMPLE 1 MAIN ST", "CLOSURE_COMMENTS": None,
             "CLEANUP_SUMMARY": None}
    assert cls("Hog odor drifts onto their property.", **blank) == "odour_only"
    assert cls("The smell drifts to the neighbors.", "Odor", "Concentrated Animal Feedlot Operation", **blank) == \
        "odour_only"
    assert cls("The manure smell drifts onto the road.", "Odor", "Concentrated Animal Feedlot Operation", **blank) == \
        "odour_only"
    for d in ("Hog odor drifts onto their property.", "The smell drifts to the neighbors.",
              "The wind carries the smell of manure onto the complainant's property."):
        assert M.left_the_farm(d) is None
    # 5723 and 11660: spray drift and waste carried onto a road
    assert M.left_the_farm("COMPLAINANT AND NEIGHBORS ARE GETTING SICK FROM THE ODOR AND ARE CONCERNED BECAUSE DRIFT "
                           "FROM THE SPRINKLER GUN IS COMING ONTO THEIR PROPERTY.")
    assert M.left_the_farm("The rain is causing the waste to go onto road.")
    assert M.left_the_farm("Runoff from the corral runs onto the county road.")
    assert cls("Manure spray drifts onto the neighbor's yard. The odor is bad.", "Odor",
               "Concentrated Animal Feedlot Operation", **blank) == "manure_named"


def test_a_fur_farms_animal_ties_and_an_animal_in_a_places_name_is_never_the_animal_or_the_source():
    blank = {"RESP_PARTY": "EXAMPLE, PAT", "SITE_NAME": "EXAMPLE 1 MAIN ST", "CLOSURE_COMMENTS": None,
             "CLEANUP_SUMMARY": None}
    assert cls("Fox farm feces piled by the barn.", **blank) == "livestock_named"
    assert cls("Chinchilla ranch waste is dumped in the ditch.", **blank) == "livestock_named"
    r = rec(DESCRIPTION="Fox farm feces piled by the barn.", POLLUTANT_COMMENTS=None, CLOSURE_COMMENTS=None,
            CLEANUP_SUMMARY=None)
    assert r["farm"]["animal"] == "not stated" and r["raw"]["animal_as_written"] == "Fox"
    # a road's name: no fox farm, no animal
    assert cls("Wastewater from the greenhouse at 12 Fox Farm Rd drains to the creek.", **blank) == \
        "no_livestock_waste_named"
    assert cls("Wastewater from the greenhouse at 12 Hog Farm Road drains to the creek.", **blank) == \
        "no_livestock_waste_named"
    r = rec(DESCRIPTION="Manure piled near the creek at 12 Fox Farm Rd.", POLLUTANT_COMMENTS=None,
            CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None, SITE_NAME="EXAMPLE 12 FOX FARM RD")
    assert r["farm"]["animal"] == "not stated" and "animal_as_written" not in r["raw"]
    # 24581's form: the mink farm on Fox Farm Rd is mink
    r = rec(DESCRIPTION="A mink farm on the property at 113 Fox Farm Rd. The mink feces has been piled up outside.",
            POLLUTANT_COMMENTS=None, CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None)
    assert r["raw"]["animal_as_written"] == "mink"
    # an animal word in the site's or the party's place name is no animal; a name that names one keeps it as written
    r = rec(DESCRIPTION="Manure piled near the creek.", POLLUTANT_COMMENTS=None, CLOSURE_COMMENTS=None,
            CLEANUP_SUMMARY=None, SITE_NAME="EXAMPLE 12 COW CREEK RD", RESP_PARTY="EXAMPLE HOG HOLLOW LLC")
    assert r["farm"]["animal"] == "not stated" and "animal_basis" not in r["farm"]
    r = rec(DESCRIPTION="Manure piled near the creek.", POLLUTANT_COMMENTS=None, CLOSURE_COMMENTS=None,
            CLEANUP_SUMMARY=None, SITE_NAME="EXAMPLE DAIRY 12 COW CREEK RD", RESP_PARTY="EXAMPLE, PAT")
    assert (r["farm"]["animal"], r["farm"]["animal_basis"]) == ("cattle",
                                                                'the site\'s name: "EXAMPLE DAIRY 12 COW CREEK RD"')


def test_a_kept_complaint_a_newer_export_takes_out_of_the_selection_keeps_its_record_with_that_exports_day():
    state: dict = {}
    base = [row(str(100 + i)) for i in range(30)] + filler(20) + \
        [row("300", DESCRIPTION="Wastewater from the greenhouse drains to the creek.", PERMIT=None,
             POLLUTANT_COMMENTS=None, CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None)]
    M.fold(state, M.read_export(xlsx(base)), export(), AT)
    # DEQ rewrites 100's words (dog manure) and 300's (still no livestock): 100 stops qualifying, 300 never did
    rewritten = dict(row("100"), DESCRIPTION="Ms. Example is disposing of her dogs waste in Dry Creek.", PERMIT=None,
                     COMPLAINT_TYPE="Water Quality", CLOSURE_COMMENTS=None, CLEANUP_SUMMARY=None)
    newer = [rewritten] + [row(str(100 + i)) for i in range(1, 30)] + filler(20) + \
        [dict(base[-1], DESCRIPTION="Wastewater from the greenhouse drains to Example Creek.")]
    newer_export = dict(export("2026-12-20", "300000"), request_id="27-PIR-0100",
                        file_name="20261220_Qry_ENF_Complaints.xlsx")
    done = M.fold(state, M.read_export(xlsx(newer)), newer_export, "2027-01-30T07:00:00Z")
    assert done["unselected"] == ["100"] and done["updated"] == 2
    recs = {r["source_record_id"]: r for r in M.records(state, AT)[0]}
    assert "100" in recs and "300" not in recs
    r = recs["100"]
    assert r["raw"]["description"] == row()["DESCRIPTION"]                # the words that were selected
    assert r["raw"]["no_longer_selected_since"] == "2026-12-20"
    assert r["raw"]["no_longer_selected_note"] == M.UNSELECTED_NOTE
    assert r["raw"]["export"]["file_name"] == NAME and NAME in r["raw"]["lookup"]    # cites the export it shows
    assert r["raw"]["last_seen_in_export"] == "2026-12-20" and r["fetched_at"] == AT
    assert state["complaints"]["100"]["rows"][0]["DESCRIPTION"] == rewritten["DESCRIPTION"]   # the newer rows saved
    # a later export that still leaves it out keeps the day it stopped qualifying
    later = [dict(rewritten, DESCRIPTION="Dog manure is thrown into Dry Creek.")] + newer[1:]
    M.fold(state, M.read_export(xlsx(later)), dict(newer_export, day="2027-01-05", file_id="300100"), AT)
    assert {r["source_record_id"]: r for r in M.records(state, AT)[0]}["100"]["raw"]["no_longer_selected_since"] == \
        "2026-12-20"
    # one that selects it again shows the newest words, unmarked
    again = [dict(rewritten, DESCRIPTION="Corral manure is thrown into Dry Creek.")] + newer[1:]
    done = M.fold(state, M.read_export(xlsx(again)), dict(newer_export, day="2027-02-05", file_id="300200"), AT)
    r = {r["source_record_id"]: r for r in M.records(state, AT)[0]}["100"]
    assert done["unselected"] == [] and "no_longer_selected_since" not in r["raw"] and "kept" not in \
        state["complaints"]["100"]
    assert r["raw"]["description"] == "Corral manure is thrown into Dry Creek."
    assert M.UNSELECTED_NOTE == ("The department's newer export changes this complaint and takes it out of our "
                                 "selection. The record shows the complaint as the earlier export gave it.")


def test_the_feeds_cap_is_above_its_run_limit():
    m = re.search(r"^export FEED_CAP_ingest_mt_deq_pir_reading_room \?= (\d+)$", (ROOT / "Makefile").read_text(), re.M)
    assert m and int(m.group(1)) > M.RUN_LIMIT_S


# ---------------------------------------------------------------- the tie to Montana's list of permits

def test_the_permit_number_as_written_ties_a_record_to_montanas_listing_of_that_permit_and_nothing_else():
    from export import operation_links as L
    from export import operations as OPS
    from operations.schema import operation
    ties = L.load_declarations(ROOT / "data" / "sources")
    assert ties[M.SOURCE_ID]["fields"] == ["raw.permits", "raw.facility_numbers"]
    assert ties[M.SOURCE_ID]["list_key"] == "source_key" and set(ties[M.SOURCE_ID]["never"]) == {"MTG010000"}

    def listing(key):
        o = operation("mt-deq-cafo", key, "MT", name_as_written="EXAMPLE COLONY", lat=48.0, lon=-111.0,
                      point_basis="not_stated", status_as_written="Effective", read_at=AT,
                      norm={"family": "cattle", "status": "in_force", "class_as_listed": None})
        return dict(o, drawn=True, detail_cell=OPS.cell(48.0, -111.0), releases=[])
    ops = [listing("MTG010339"), listing("MTG010140")]
    prep = {"states": ["MT"], "payloads": {"MT": {"state": "MT", "sources": [], "count": 2, "operations": ops}},
            "index": {"MT": {"detail_version": OPS.detail_version(ops, [])}}, "changed": set()}
    linker = L.Linker(prep, {M.SOURCE_ID: ties[M.SOURCE_ID]}, set())
    cases = {"1": {"PERMIT": "MTG010339"}, "2": {"PERMIT": None, "FACILITY": "MTG010339"},
             "3": {"PERMIT": "MTG 010140"}, "4": {"PERMIT": "MTG010000"}, "5": {"PERMIT": None},
             "6": {"PERMIT": "MTG010339", "FACILITY": "MTG010140"}}
    got = {}
    for n, kw in cases.items():
        r = recs_of([row(n, **kw)])[n]
        got[n] = linker.link({**r, "category": "farm", "state": "MT"})
    assert got["1"]["operation_id"] == "mt-deq-cafo:MTG010339" and got["1"]["number"] == "MTG010339"
    assert got["1"]["number_name"] == "permit number"
    assert got["2"]["operation_id"] == "mt-deq-cafo:MTG010339"          # FACILITY carries the number
    assert got["3"] is None and got["4"] is None and got["5"] is None   # as written only; the general permit never
    assert got["6"] is None                                             # two listings tie nothing


# ---------------------------------------------------------------- the files beside the reader

def test_the_source_file_step_list_law_and_register_name_the_reader():
    y = yaml.safe_load((ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text())
    assert y["id"] == M.SOURCE_ID and y["event_types"] == ["farm_release"] and y["states"] == ["MT"]
    assert y["name"] == "Montana Department of Environmental Quality complaints about manure and livestock waste"
    assert y["raw_fields"]["reporter_contact"][0] == "complainants"
    assert "responsible_parties" in y["raw_fields"]["customer_identifier"]
    assert "with no sign-in" in y["access_detail"] and "reported its own release" in y["access_detail"]
    assert y["operation_tie"] == {"fields": ["raw.permits", "raw.facility_numbers"], "list_key": "source_key",
                                  "number_name": "permit number", "never": ["MTG010000"]}
    assert "mt_deq_pir_reading_room (DEQ's complaint" in (ROOT / "Makefile").read_text()
    law = json.loads((ROOT / "data" / "farm-reporting-law.json").read_text())
    assert law["MT"]["read_by_site"] == [M.SOURCE_ID]
    reg = json.loads((ROOT / "data" / "notice-channels" / "mt.json").read_text())["channels"]
    rows = [c for c in reg if M.SOURCE_ID in (c.get("sources") or [])]
    assert [c["id"] for c in rows] == ["mt-pir-reading-room-deq-complaints"]
    assert rows[0]["feed_source_id"] == M.SOURCE_ID and rows[0]["unmonitored_reason"] == "feed_ingested"


def test_the_three_record_sentences_read_as_worded():
    assert M.SELF_REPORT_BASIS == "the department's record of a report by the party responsible"
    assert M.COMPLAINT_BASIS == "a complaint to the department; its notes in the export record no finding"
    assert M.INTAKE_NOTE == "The complainant's account fills a complaint's IMPACT_TO and Water Body fields at intake."


def test_the_public_texts_carry_no_verdict_and_no_contact():
    texts = [M.RECORD_NOTE, M.TIME_NOTE, M.DATE_BASIS, M.COORD_NOTE, M.DESCRIPTION_LABEL, M.DEQ_LABEL,
             M.COMPLAINT_BASIS, M.SELF_REPORT_BASIS, M.INTAKE_NOTE, M.OBSERVED_NOTE, M.REFILED_NOTE,
             M.UNSELECTED_NOTE,
             yaml.safe_load((ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text())[
                 "access_detail"]]
    for t in texts:
        assert not re.search(r"\b(?:safe|clean|green)\b", t, re.I), t
        assert not re.search(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", t) and not re.search(r"\d{3}[-.)\s]+\d{3}-\d{4}", t)
    src = Path(M.__file__).read_text() + Path(__file__).read_text()
    assert all(m.endswith(("@example.org", "@example.com")) for m in re.findall(r"[\w.+-]+@[\w.-]+\.[a-z]{2,}", src))
    assert not re.search(r"\b\d{3}[-.]\d{3}[-.]\d{4}\b", src)
