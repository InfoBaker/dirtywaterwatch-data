"""The National Response Center's reports of manure and livestock waste (ingest/fed_nrc_farm_waste.py)."""
from __future__ import annotations

import hashlib
import io
import json
import re
import sys
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import check_farm  # noqa: E402
from export import build as X  # noqa: E402
from ingest import fed_nrc as N  # noqa: E402
from ingest import fed_nrc_farm_waste as F  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "fed_nrc_farm_waste"
AT = "2026-12-25T18:00:00Z"
NOW = datetime(2026, 11, 10, 18, tzinfo=UTC)      # a run's clock, far enough from the new year


def row(seq="1473027", desc="THE CALLER REPORTS THE DUMPING OF COW MANURE INTO EXAMPLE CREEK.", material="COW MANURE",
        reached="YES", state="NY", medium="WATER", body="EXAMPLE CREEK", potential="N", kind="FIXED", **extra):
    """A joined report as fed_nrc.read_workbook gives it (cells as the workbooks write them)."""
    r = {"CALLS": {"SEQNOS": seq, "DATE_TIME_RECEIVED": "46273.5", "CALLTYPE": "INC",
                   "RESPONSIBLE_COMPANY": "UNKNOWN", "RESPONSIBLE_ORG_TYPE": "UNKNOWN", "SOURCE": "TELEPHONE"},
         "INCIDENT_COMMONS": {"SEQNOS": seq, "DESCRIPTION_OF_INCIDENT": desc, "TYPE_OF_INCIDENT": kind,
                              "INCIDENT_CAUSE": "DUMPING", "INCIDENT_DATE_TIME": "9/7/2026 10:00",
                              "INCIDENT_DTG": "OCCURRED", "LOCATION_NEAREST_CITY": "EXAMPLETOWN",
                              "LOCATION_STATE": state, "LOCATION_COUNTY": "CHAUTAUQUA", "POTENTIAL_FLAG": potential},
         "INCIDENT_DETAILS": {"SEQNOS": seq, "MEDIUM_DESC": medium, "BODY_OF_WATER": body, "RELEASE_SECURED": "U"},
         "INCIDENTS": {"SEQNOS": seq},
         "MATERIAL_INVOLVED": [{"SEQNOS": seq, "NAME_OF_MATERIAL": material, "AMOUNT_OF_MATERIAL": "0",
                                "UNIT_OF_MEASURE": "UNKNOWN AMOUNT", "IF_REACHED_WATER": reached}]}
    for k, v in extra.items():
        sheet, col = k.split("__")
        r[sheet][col] = v
    return {k: {a: b for a, b in v.items() if b is not None} if isinstance(v, dict) else v for k, v in r.items()}


def _col(j: int) -> str:
    s = ""
    j += 1
    while j:
        j, rem = divmod(j - 1, 26)
        s = chr(65 + rem) + s
    return s


def workbook(reports: list[dict]) -> bytes:
    """An annual workbook holding these joined reports (the five sheets fed_nrc reads)."""
    buf = io.BytesIO()
    sheets = {n: [] for n in N.SHEETS}
    for r in reports:
        for n in N.SHEETS:
            v = r.get(n)
            sheets[n] += v if isinstance(v, list) else [v] if v else []
    with zipfile.ZipFile(buf, "w") as z:
        names = list(sheets)
        z.writestr("xl/workbook.xml", '<workbook xmlns="' + N.NS[1:-1] + '" xmlns:r="http://schemas.openxmlformats.org/'
                   'officeDocument/2006/relationships"><sheets>' + "".join(
                       f'<sheet name="{n}" r:id="r{i}"/>' for i, n in enumerate(names)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", "<Relationships>" + "".join(
            f'<Relationship Id="r{i}" Target="worksheets/sheet{i}.xml"/>' for i in range(len(names))) + "</Relationships>")
        for i, n in enumerate(names):
            heads = list(dict.fromkeys(["SEQNOS"] + [h for x in sheets[n] for h in x]))
            grid = [heads] + [[x.get(h, "") for h in heads] for x in sheets[n]]
            cells = "".join("<row>" + "".join(f'<c r="{_col(j)}{k + 1}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>'
                                              for j, v in enumerate(line)) + "</row>" for k, line in enumerate(grid))
            z.writestr(f"xl/worksheets/sheet{i}.xml", '<worksheet xmlns="' + N.NS[1:-1] + '"><sheetData>' + cells +
                       "</sheetData></worksheet>")
    return buf.getvalue()


# ---------------------------------------------------------------- selection

HAND = json.loads((FIXTURES / "candidates-2022-2026.json").read_text())
# where the rule and the 2022 to 2026 reading by hand part, each on the report's own words (module docstring)
DIFFERENT = {"1334436": "kept",       # "THE INDIVIDUAL IS ALSO DUMPING MANURE ONTO THE CALLER'S PROPERTY"
             "1422351": "left out",   # a chemical plant's digester basin: no livestock word
             "1445856": "kept",       # possibly chicken manure that "TRAVELS DOWNHILL TO AN UNNAMED CREEK"
             "1480913": "kept"}       # "LIVESTOCK WASTE AND BLOOD ENTERING ... THE SALINE RIVER" from a hog house


def test_the_96_candidates_of_2022_to_2026_are_the_candidates_and_the_hand_reading_is_reproduced():
    assert len(HAND) == 96 and all(F.candidate(r) for r in HAND)
    got = {r["INCIDENT_COMMONS"]["SEQNOS"]: ("kept" if F.classify(r)[0] in F.KEPT else "left out") for r in HAND}
    hand = {r["INCIDENT_COMMONS"]["SEQNOS"]: r["hand"] for r in HAND}
    assert sum(v == "kept" for v in hand.values()) == 52
    assert {s for s in got if got[s] != hand[s]} == set(DIFFERENT)
    assert all(got[s] == want for s, want in DIFFERENT.items())
    assert sum(v == "kept" for v in got.values()) == 54


@pytest.mark.parametrize("seq,cls", [
    ("1338048", "outside"), ("1404449", "outside"), ("1471161", "potential"), ("1463579", "processing"),
    ("1480247", "processing"), ("1480913", "waste_named"), ("1434342", "processing"), ("1479127", "processing"),
    ("1342602", "air"), ("1343191", "air"), ("1369061", "air"), ("1428475", "air"), ("1411676", "air"),
    ("1445856", "waste_named"), ("1418305", "whey_or_milk"), ("1468370", "whey_or_milk"),
    ("1460140", "dead_animals"), ("1376982", "pet_or_human"), ("1392010", "pet_or_human"),
    ("1412227", "other_material"), ("1466264", "other_material"), ("1410856", "other_material"),
    ("1422351", "no_livestock"), ("1344808", "no_livestock"),
    ("1428193", "farm_named"), ("1370505", "hauled"), ("1372132", "hauled"), ("1402798", "waste_named"),
    ("1428700", "waste_named"), ("1365889", "waste_named"), ("1468512", "waste_named"), ("1448114", "waste_named"),
])
def test_each_class_on_a_real_report(seq, cls):
    r = next(x for x in HAND if x["INCIDENT_COMMONS"]["SEQNOS"] == seq)
    assert F.classify(r)[0] == cls


@pytest.mark.parametrize("desc,material,extra,cls", [
    # lagoon and slurry alone are no candidate words; oil in a lagoon is none
    ("OIL RELEASED INTO A LAGOON.", "OIL: CRUDE", {}, None),
    ("CONCRETE SLURRY RELEASED.", "CONCRETE SLURRY", {}, None),
    # a continuous release report of a farm's emissions
    ("CONTINUOUS RELEASE OF AMMONIA FROM SWINE LAGOON", "", {"kind": "CONTINUOUS"}, "continuous"),
    # the Center's potential flag leaves a report out only where nothing is said to be released
    ("A MANURE PILE MAY IMPACT THE WELLS.", "HORSE MANURE", {"potential": "Y", "medium": "LAND"}, "potential"),
    ("CALLER IS REPORTING THE DUMPING OF RAW HOG MANURE ON TO THE CATTLE FIELDS.", "RAW HOG MANURE",
     {"potential": "Y", "medium": "AIR"}, "waste_named"),
    # the medium coded AIR for an odour leaves out an odour, never a spreading on a field
    ("THE SRP SPREADS CHICKEN WASTE ON THE FIELD ACROSS FROM HER HOUSE. THERE IS A STRONG ODOR.", "CHICKEN WASTE",
     {"medium": "AIR"}, "waste_named"),
    ("CALLER IS REPORTING THE SMELL OF LIQUID MANURE IN THE AIR.", "LIQUID MANURE", {"medium": "AIR"}, "air"),
    ("THERE IS A STRONG SMELL OF RAW HOG SEWAGE IN THE EXAMPLE RIVER FROM AN UNKNOWN SOURCE.", "RAW HOG SEWAGE",
     {"medium": "WATER"}, "waste_named"),
    ("THE RESIDENT HAS BEEN BURNING HORSE MANURE IN HIS BACK YARD. THE FUMES ARE BAD.", "HORSE MANURE",
     {"medium": "AIR"}, "air"),
    # a waste word that names a vehicle or a product is no waste
    ("A LIQUID MANURE SPREADER TRUCK WAS IN AN ACCIDENT CAUSING A SPILL OF DIESEL FUEL INTO A DITCH.", "OIL: DIESEL",
     {}, "other_material"),
    ("BAGS OF POULTRY LITTER TREATMENT SPILLED FROM A TRAILER.", "SODIUM HYDROGEN SULFATE", {}, "other_material"),
    ("NO MANURE WAS INVOLVED; A TRUCK SPILLED DIESEL.", "OIL: DIESEL", {}, "other_material"),
    # a farm word with no farm waste named
    ("CALLER STATES THE FARM HAS A CREEK THAT IS BEING POLLUTED WITH ANIMAL WASTE.", "ANIMAL WASTE", {}, "waste_named"),
    ("CALLER REPORTED WILD CANADIAN GEESE ARE DEPOSITING WASTE OUTSIDE OF THE CALLER'S RESIDENCE.", "ANIMAL WASTE",
     {}, "no_livestock"),
    ("CALLER IS REPORTING UNKNOWN AMOUNTS OF ANIMAL WASTE THAT RUNS INTO EXAMPLE CREEK.", "ANIMAL WASTE", {},
     "animal_waste"),
    ("A HOG FARM IS DUMPING AN UNKNOWN SLUDGE INTO THE RIVER.", "UNKNOWN SLUDGE", {}, "farm_named"),
    ("CALLER IS REPORTING A RUNOFF OF RAW SEWAGE INTO EXAMPLE CREEK FROM A DAIRY FARMER.", "RAW SEWAGE", {},
     "farm_named"),
    ("PROCESSING TANK FAILED: A DAIRY WASTE MATERIAL SPILLED INTO A STORM SEWER.", "DAIRY WASTE MATERIAL", {},
     "processing"),
    ("THE COMPANY IS DUMPING JET A FUEL ONTO THE GROUND AND COVERING IT WITH HORSE MANURE.", 'JET "A"', {},
     "other_material"),
    ("THE INDIVIDUAL IS FEEDING BIRDS THEN WASHING THE WASTE INTO YARDS. HE IS LEAVING DEAD CHICKEN AND PIG CARCASES.",
     "ANIMAL WASTE AND CARCASSES", {}, "dead_animals"),
    # blood is processing waste only where no livestock waste is named; a plant word decides on its own
    ("BLOOD AND ANIMAL WASTE ARE RUNNING FROM A TRAILER INTO A DITCH.", "BLOOD/ANIMAL WASTE", {}, "processing"),
    ("MANURE FROM A HOG HOUSE ENTERED A CREEK AND BLOOD WAS SEEN.", "MANURE", {}, "waste_named"),
    ("BLOOD AND ANIMAL WASTE FROM THE HOG FARM ARE RUNNING INTO A CREEK.", "BLOOD/ANIMAL WASTE", {}, "waste_named"),
    ("BLOOD AND MANURE FROM A SLAUGHTER HOUSE ENTERED A CREEK.", "BLOOD", {}, "processing"),
    # "ran off" is a release verb: the waste named in the description only, beside another material line
    ("LIQUID MANURE FROM A FIELD APPLICATION RAN OFF INTO A TILE INLET.", "FERTILIZER", {}, "waste_named"),
    ("LIQUID MANURE FROM A FIELD APPLICATION IS NEAR A TILE INLET.", "FERTILIZER", {}, "other_material"),
])
def test_the_rules_both_ways(desc, material, extra, cls):
    r = row(desc=desc, material=material, **extra)
    if cls is None:
        assert not F.candidate(r)
    else:
        assert F.candidate(r) and F.classify(r)[0] == cls


def test_a_place_outside_the_states_and_territories_is_left_out_and_a_territory_kept():
    assert F.classify(row(state="CN"))[0] == "outside"
    assert F.classify(row(state="PR"))[0] == "waste_named"


def test_every_left_out_reason_has_public_words():
    from ingest.left_out_words import label_fault
    assert set(F.LEFT_OUT_WORDS) == set(F.LEFT_OUT)
    assert not [k for k, v in F.LEFT_OUT_WORDS.items() if label_fault(v)]


# ---------------------------------------------------------------- who called

def test_no_field_for_who_called_makes_a_callers_report():
    k = F.kind_of(row())
    assert (k["kind"], k["report_kind"], k["case"]) == ("complaint", "caller_report", None)
    assert k["basis"] == "A caller's report. The report does not say who called."


@pytest.mark.parametrize("desc,words", [
    ("A NEIGHBOR CALLED TO REPORT MANURE RUNNING INTO EXAMPLE CREEK.", "A NEIGHBOR"),
    ("CALLER STATES THE COMPLAINANT STATED THAT MANURE IS IN EXAMPLE CREEK.", "COMPLAINANT STATED"),
])
def test_a_third_person_who_speaks_is_named_in_the_basis(desc, words):
    k = F.kind_of(row(desc=desc))
    assert (k["kind"], k["report_kind"], k["case"]) == ("complaint", "caller_report", "other")
    assert k["basis"] == f'A caller\'s report. The description names a third party ("{words}").'
    rec = F.make_record("1", saved(row(desc=desc)), AT)
    assert "_record_kind_undecided" not in rec["raw"]


@pytest.mark.parametrize("desc,word", [
    # the shared rules' deciding word names no one who speaks: the dumper, a witness verb, a complaint verb, the people
    # affected [NRC 1455766, 731087, 1319395]
    ("CALLER IS REPORTING A NEIGHBOR THAT IS DUMPING MANURE INTO EXAMPLE CREEK.", "NEIGHBOR"),
    ("CALLER REPORTING THE LOCAL FARM IS DUMPING LIQUID MANURE. CALLER HAS PERSONALLY WITNESSED THE DUMPING.",
     "WITNESSED"),
    ("CALLER STATED THAT CHICKEN LITTER HAS BEEN SPREAD. CALLER IS COMPLAINING OF THE SEVERE ODOR IN THE AIR.",
     "COMPLAINING"),
    ("THE CALLER STATED THE SRP HAD A LAGOON BURST RELEASING MANURE DOWN EXAMPLE LANE. THE MATERIAL IS RUNNING DOWN "
     "THE HILL AFFECTING THE RESIDENTS.", "RESIDENTS"),
])
def test_a_word_that_names_no_one_who_speaks_names_no_third_party(desc, word):
    k = F.kind_of(row(desc=desc))
    assert (k["kind"], k["report_kind"], k["case"], k["words"]) == ("complaint", "caller_report", "other", word)
    assert k["basis"] == "A caller's report. The report does not say who called."
    rec = F.make_record("1", saved(row(desc=desc)), AT)
    assert rec["raw"]["_record_kind_undecided"] and rec["raw"]["record_kind_case"] == "other"


# ---------------------------------------------------------------- "RP" is the reporting party

def test_rp_is_the_reporting_party_the_caller():
    from ingest import ia_dnr_focomp_spills as S
    desc = "THE RP REPORTED MANURE ENTERING THE CREEK."
    assert S.who_speaks([], [desc], F.AGENCY)[0] == "party"         # the shared rules read RP as the responsible party
    k = F.kind_of(row(desc=desc))
    assert (k["kind"], k["report_kind"]) == ("complaint", "caller_report")
    assert k["basis"] == "A caller's report. The report does not say who called."
    # the words of NRC 1392790, and of 1163416 (the clause-rule item that read "THE RP IS REPORTING" as the party)
    for d in ("THE RP REPORTED CHEST AND THROAT PAINS AFTER MANURE WAS SPILLED INTO THE CREEK.",
              "THE RP IS REPORTING A RELEASE OF LIQUID MANURE AND A DISCHARGE OF DIESEL FUEL DUE TO A TANKER TRUCK ROLL "
              "OVER. RP STATED THE MANURE ENTERED A DITCH."):
        assert F.kind_of(row(desc=d))["kind"] == "complaint"
    # the responsible party written out stays the party's own report
    k = F.kind_of(row(desc="THE RESPONSIBLE PARTY REPORTED MANURE ENTERING THE CREEK."))
    assert (k["kind"], k["case"], k["words"]) == ("agency_record", "party", "THE RESPONSIBLE PARTY REPORTED")


def test_the_record_keeps_the_centers_rp_and_quotes_it():
    desc = "THE RP REPORTED MANURE ENTERING THE CREEK."
    assert F.reading_copy(desc) == "THE REPORTING PARTY REPORTED MANURE ENTERING THE CREEK."
    assert F.reading_copy("THE SRP AND THE RP'S NEIGHBOR") == "THE SRP AND THE REPORTING PARTY'S NEIGHBOR"
    assert F.source_words("THE REPORTING PARTY STATES", ["THE RP STATES IT IS A HOG HOUSE."]) == "THE RP STATES"
    assert F.source_words("THE REPORTING PARTY STATES", ["THE REPORTING PARTY STATES IT."]) == "THE REPORTING PARTY STATES"
    rec = F.make_record("1", saved(row(desc=desc)), AT)
    assert rec["raw"]["INCIDENT_COMMONS"]["DESCRIPTION_OF_INCIDENT"] == desc
    src = (ROOT / "data" / "sources" / "fed-nrc-farm-waste.yaml").read_text()
    assert '1392790 "THE RP REPORTED CHEST AND THROAT PAINS"' in src


def test_the_responsible_partys_own_report_is_the_centers_record():
    k = F.kind_of(row(desc="THE RESPONSIBLE PARTY CALLED TO REPORT A SPILL OF LIQUID MANURE FROM A TANKER."))
    assert (k["kind"], k["report_kind"], k["case"]) == ("agency_record", None, "party")
    assert k["basis"].startswith("The Center's record of the responsible party's own report")


def test_an_officials_report_is_the_centers_record():
    k = F.kind_of(row(desc="THE FIRE DEPARTMENT REPORTED MANURE RUNNING FROM A TIPPED TANKER INTO A DITCH."))
    assert (k["kind"], k["case"]) == ("agency_record", "official")


def test_an_official_passing_on_a_citizens_call_is_a_callers_report():
    k = F.kind_of(row(desc="THE SHERIFF REPORTED THAT A CITIZEN CALLED ABOUT MANURE IN EXAMPLE CREEK."))
    assert (k["kind"], k["report_kind"]) == ("complaint", "caller_report")


# ---------------------------------------------------------------- water reached

def test_a_callers_report_reaches_no_water_by_the_centers_field_and_keeps_the_words():
    w = F.water_answer(row(), "complaint")
    assert w["answer"] == "not stated"
    assert "IF_REACHED_WATER: YES" in w["hedged"] and "BODY_OF_WATER: EXAMPLE CREEK" in w["hedged"]


def test_the_agency_record_takes_the_centers_field_and_the_words():
    assert F.water_answer(row(), "agency_record")["answer"] == "yes"
    w = F.water_answer(row(reached="NO", medium="LAND", body=None,
                           desc="MANURE SPILLED ONTO THE ROAD. NO WATERWAYS WERE IMPACTED."), "agency_record")
    assert w["answer"] == "no" and "NO WATERWAYS" in w["words"]
    w = F.water_answer(row(reached="NO", medium="LAND", body=None, desc="MANURE SPILLED ONTO THE ROAD."),
                       "agency_record")
    assert w["answer"] == "not stated"                  # a coded NO alone is no "no"


# ---------------------------------------------------------------- the record

def saved(r, year=2026):
    return {"row": F.slim(r), "file_year": year, "first_seen_at": AT, "last_seen_at": AT}


def test_the_record_of_a_callers_report():
    rec = F.make_record("1473027", saved(row()), AT)
    farm = rec["farm"]
    check_farm(farm, rec["event_type"])
    assert rec["event_id"] == "fed-nrc-farm-waste:1473027" and rec["event_type"] == "farm_release"
    assert (farm["record_kind"], farm["report_kind"], farm["water_reached"]) == ("complaint", "caller_report",
                                                                                "not stated")
    assert farm["material_as_written"] == "COW MANURE" and farm["animal"] == "cattle"
    assert farm["animal_basis"] == 'the material: "COW MANURE"' and farm["cause_as_written"] == "DUMPING"
    assert "facility_as_written" not in farm and "quantity_as_written" not in farm   # UNKNOWN, 0 UNKNOWN AMOUNT
    assert rec["waterbody_text"] == "EXAMPLE CREEK" and rec["volume_gal"] is None and rec["ended_at"] is None
    assert rec["started_at"] == "2026-09-07" and rec["time_precision"] == "day" and rec["raw"]["started_basis"] == "occurred"
    assert rec["reported_at"] == "2026-09-08" and rec["source_url"] == "https://nrc.uscg.mil/FOIAFiles/CY26.xlsx"
    assert rec["raw"]["_water_words"] and rec["raw"]["_record_kind_undecided"]
    assert rec["raw"]["INCIDENT_COMMONS"]["DESCRIPTION_OF_INCIDENT"].startswith("THE CALLER REPORTS")


def test_a_discovered_time_is_no_start_and_an_old_one_is_not_used():
    rec = F.make_record("1", saved(row(INCIDENT_COMMONS__INCIDENT_DTG="DISCOVERED")), AT)
    assert rec["started_at"] is None and "started_basis" not in rec["raw"]
    rec = F.make_record("1", saved(row(INCIDENT_COMMONS__INCIDENT_DATE_TIME="12/31/1979 12:00")), AT)
    assert rec["started_at"] is None and rec["raw"]["_start_not_used"] and rec["time_precision"] == "day"


def test_quantity_and_point_as_given():
    r = row()
    r["MATERIAL_INVOLVED"][0].update(AMOUNT_OF_MATERIAL="1000", UNIT_OF_MEASURE="GALLON(S)")
    r["INCIDENT_COMMONS"].update(LAT_DEG="0", LAT_MIN="0", LAT_SEC="0", LAT_QUAD="N", LONG_DEG="0", LONG_MIN="0",
                                 LONG_SEC="0", LONG_QUAD="W")
    rec = F.make_record("1", saved(r), AT)
    assert rec["farm"]["quantity_as_written"] == "1000 GALLON(S)" and rec["volume_gal"] == 1000.0
    assert rec["lat"] is None and rec["coord_source"] is None


def test_the_partys_report_reaches_water_by_the_centers_field():
    r = row(desc="THE RESPONSIBLE PARTY CALLED TO REPORT A SPILL OF MANURE INTO EXAMPLE CREEK.",
            CALLS__RESPONSIBLE_COMPANY="EXAMPLE DAIRY LLC")
    rec = F.make_record("1", saved(r), AT)
    assert rec["farm"]["record_kind"] == "agency_record" and "report_kind" not in rec["farm"]
    assert rec["farm"]["water_reached"] == "yes" and rec["raw"]["reached_water"] is True
    assert rec["farm"]["facility_as_written"] == "EXAMPLE DAIRY LLC"


def test_the_farm_block_takes_report_kind_only_on_a_complaint():
    check_farm({"record_kind": "complaint", "report_kind": "caller_report"}, "farm_release")
    with pytest.raises(ValueError):
        check_farm({"record_kind": "agency_record", "report_kind": "caller_report"}, "farm_release")
    with pytest.raises(ValueError):
        check_farm({"record_kind": "complaint", "report_kind": "hotline"}, "farm_release")


def test_the_slim_list_keeps_the_report_kind():
    assert "report_kind" in X.SLIM_FARM
    rec = F.make_record("1473027", saved(row()), AT)
    slim = X.slim_event({**rec, "category": "farm"})
    assert slim["farm"]["report_kind"] == "caller_report" and slim["farm"]["record_kind"] == "complaint"


def test_an_update_is_the_duplicate_of_the_report_it_names_and_a_sewage_record_is_not_shown_twice():
    first = row(seq="1455766", desc="CALLER REPORTING THE LOCAL FARM IS DUMPING LIQUID MANURE AT THE LOCATION.")
    update = row(seq="1455769", desc="// UPDATE TO NRC REPORT 1455766 //\n\nORIGINAL REPORT: CALLER REPORTING THE "
                                     "LOCAL FARM IS DUMPING LIQUID MANURE AT THE LOCATION.")
    both = row(seq="1473866", desc="RELEASE OF SEWAGE AND ANIMAL FECES FROM THE FEED LOT.",
               material="SEWAGE/ANIMAL FECES")
    state = {"candidates": {r["CALLS"]["SEQNOS"]: saved(r) for r in (first, update, both)}}
    recs, found = F.records(state, AT, {"1473866": "fed-nrc-incidents:1473866"})
    by = {r["source_record_id"]: r for r in recs}
    assert by["1455769"]["duplicate_of"] == "fed-nrc-farm-waste:1455766" and by["1455766"]["duplicate_of"] is None
    assert by["1473866"]["duplicate_of"] == "fed-nrc-incidents:1473866"
    assert "_placement" not in by["1455766"]["raw"]
    assert found["counts"]["duplicates_of_updates"] == 1 and found["counts"]["duplicates_of_sewage"] == 1


# ---------------------------------------------------------------- the run

class Host:
    """The workbooks by year, answering conditional requests as the host does."""

    def __init__(self, books, fail=None):
        self.books, self.fail, self.calls = books, fail or {}, []

    def __call__(self, year, headers):
        self.calls.append((year, dict(headers)))
        if year in self.fail:
            raise self.fail.pop(year)
        body = self.books.get(year, workbook([row(seq=str(9000000 + year), desc="NOTHING FARM", material="OIL")]))
        tag = '"' + hashlib.sha256(body).hexdigest()[:12] + '"'
        if headers.get("If-None-Match") == tag:
            return 304, b"", {}
        return 200, body, {"ETag": tag, "Last-Modified": "Mon, 21 Dec 2026 14:06:17 GMT"}


def paths(tmp_path):
    return dict(out_path=tmp_path / "events.json", state_path=tmp_path / "state.json", raw_dir=tmp_path / "raw",
                sewage_path=tmp_path / "sewage.json", sewage_state_path=tmp_path / "sewage-state.json",
                sleep=lambda s: None)


def sewage_saved(tmp_path, year, body, *, checked, stamp="20261226T010000Z", etag='"sewage"',
                 record=("raw_file", "bytes", "sha256")):
    """The sewage reader's saved copy of a year and its state's record of it (fed_nrc.run: raw_file, bytes, sha256
    beside the answer's validator)."""
    raw = tmp_path / "raw"
    raw.mkdir(exist_ok=True)
    name = f"{stamp}.{year}.xlsx"
    (raw / name).write_bytes(body)
    full = {"raw_file": name, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
    path = tmp_path / "sewage-state.json"
    doc = json.loads(path.read_text()) if path.exists() else {"years": {}}
    doc["years"][str(year)] = {"complete": True, "checked_at": checked.isoformat(), "etag": etag,
                               "last_modified": "Sat, 26 Dec 2026 01:00:00 GMT", **{k: full[k] for k in record}}
    path.write_text(json.dumps(doc))
    return raw / name


def test_a_first_run_reads_every_year_and_a_later_run_asks_for_nothing(tmp_path):
    host = Host({2026: workbook([row()]), 2004: workbook([row(seq="700001", desc="HOG MANURE INTO A CREEK.",
                                                              material="HOG MANURE")])})
    assert F.run([], fetch=host, now=NOW, **paths(tmp_path)) == 0
    assert [y for y, _ in host.calls] == [2026] + list(range(2000, 2026))
    doc = json.loads((tmp_path / "events.json").read_text())
    assert {r["source_record_id"] for r in doc["records"]} == {"1473027", "700001"} and doc["ok"]
    assert doc["meta"]["missing_years"] == [] and doc["meta"]["callers_reports"] == 2
    host.calls.clear()
    assert F.run([], fetch=host, now=NOW + timedelta(hours=1), **paths(tmp_path)) == 0
    assert host.calls == []
    # the current year after eight days (a day after the sewage reader's weekly check), conditional: 304
    assert F.run([], fetch=host, now=NOW + timedelta(days=8, hours=1), **paths(tmp_path)) == 0
    assert [y for y, _ in host.calls] == [2026] and host.calls[0][1].get("If-None-Match")
    # every other year once thirty days have passed
    host.calls.clear()
    F.run([], fetch=host, now=NOW + timedelta(days=31), **paths(tmp_path))
    assert len(host.calls) == 27 and all(h.get("If-None-Match") for _, h in host.calls)


def test_the_sewage_readers_recorded_copy_is_read_with_no_request_under_its_validator(tmp_path):
    host = Host({2026: workbook([row()])})
    F.run([], fetch=host, now=NOW, **paths(tmp_path))
    body = workbook([row(), row(seq="1480001")])
    host.books[2026] = body
    tag = '"' + hashlib.sha256(body).hexdigest()[:12] + '"'          # the answer the sewage reader saved
    sewage_saved(tmp_path, 2026, body, checked=NOW + timedelta(hours=20), etag=tag)
    host.calls.clear()
    F.run([], fetch=host, now=NOW + timedelta(days=1), **paths(tmp_path))
    assert host.calls == []
    state = json.loads((tmp_path / "state.json").read_text())
    year = state["years"]["2026"]
    assert "1480001" in state["candidates"] and year["read_from"] == "the sewage reader's copy"
    assert year["etag"] == tag and state["last_run"]["years_from_copies"] == [2026]
    # the same copy again: nothing read
    F.run([], fetch=host, now=NOW + timedelta(days=2), **paths(tmp_path))
    assert json.loads((tmp_path / "state.json").read_text())["years"]["2026"]["checked_at"] == year["checked_at"]
    # the copy's validator asks the host: unchanged (304), the rows kept
    F.run([], fetch=host, now=NOW + timedelta(days=10), **paths(tmp_path))
    assert host.calls == [(2026, {"If-None-Match": tag, "If-Modified-Since": "Sat, 26 Dec 2026 01:00:00 GMT"})]
    state = json.loads((tmp_path / "state.json").read_text())
    assert "1480001" in state["candidates"] and state["years"]["2026"]["read_from"] == "the sewage reader's copy"


def _later_run(tmp_path, host, days=9):
    host.calls.clear()
    F.run([], fetch=host, now=NOW + timedelta(days=days), **paths(tmp_path))
    return json.loads((tmp_path / "state.json").read_text())


def test_a_one_row_stray_copy_is_never_read(tmp_path):
    # the sewage reader's tests leave a one-row CY26 workbook in the raw area; nothing records it
    host = Host({2026: workbook([row()] + [row(seq=str(1490000 + i), desc="OIL", material="OIL") for i in range(20)])})
    F.run([], fetch=host, now=NOW, **paths(tmp_path))
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "20261225T182527Z.2026.xlsx").write_bytes(workbook([row(seq="1480002")]))
    state = _later_run(tmp_path, host, days=1)
    assert host.calls == [] and "1480002" not in state["candidates"] and "error" not in state["years"]["2026"]
    state = _later_run(tmp_path, host)                     # due: the host, as for any year
    assert [y for y, _ in host.calls] == [2026] and "1480002" not in state["candidates"]
    assert "error" not in state["years"]["2026"] and "retry_after" not in state["years"]["2026"]


def test_an_older_copy_is_never_read(tmp_path):
    host = Host({2026: workbook([row()])})
    F.run([], fetch=host, now=NOW, **paths(tmp_path))
    # recorded, but the sewage reader checked the year before this reader did: this reader's rows are the newer
    sewage_saved(tmp_path, 2026, workbook([row(), row(seq="1480003")]), checked=NOW - timedelta(days=3))
    state = _later_run(tmp_path, host, days=1)
    assert "1480003" not in state["candidates"] and state["years"]["2026"]["read_from"] == "host"
    # an older file beside the recorded one is not the recorded one
    sewage_saved(tmp_path, 2026, workbook([row(), row(seq="1480004")]), checked=NOW + timedelta(days=2))
    (tmp_path / "raw" / "20261101T000000Z.2026.xlsx").write_bytes(workbook([row(), row(seq="1480005")]))
    state = _later_run(tmp_path, host, days=3)
    assert "1480004" in state["candidates"] and "1480005" not in state["candidates"]


@pytest.mark.parametrize("how", ["not recorded", "another file", "size", "digest", "incomplete", "no validator"])
def test_a_copy_the_sewage_state_does_not_record_is_never_read(tmp_path, how):
    host = Host({2026: workbook([row()])})
    F.run([], fetch=host, now=NOW, **paths(tmp_path))
    body = workbook([row(), row(seq="1480006")])
    copy = sewage_saved(tmp_path, 2026, body, checked=NOW + timedelta(hours=20),
                        record=() if how == "not recorded" else ("raw_file", "bytes", "sha256"))
    doc = json.loads((tmp_path / "sewage-state.json").read_text())
    year = doc["years"]["2026"]
    if how == "another file":
        year["raw_file"] = "20261226T020000Z.2026.xlsx"
    elif how == "size":
        copy.write_bytes(body + b"\0")
    elif how == "digest":
        year.pop("bytes")
        copy.write_bytes(body[:-1] + bytes([body[-1] ^ 1]))
    elif how == "incomplete":
        year.pop("complete")
    elif how == "no validator":
        year.pop("etag"), year.pop("last_modified")
    (tmp_path / "sewage-state.json").write_text(json.dumps(doc))
    state = _later_run(tmp_path, host, days=1)
    assert host.calls == [] and "1480006" not in state["candidates"]       # not due yet: nothing read at all
    assert state["years"]["2026"]["read_from"] == "host"


def test_a_recorded_copy_refused_goes_on_to_the_host_and_sets_no_retry_clock(tmp_path):
    many = [row()] + [row(seq=str(1490000 + i), desc="OIL SPILL", material="OIL") for i in range(20)]
    host = Host({2026: workbook(many)})
    F.run([], fetch=host, now=NOW, **paths(tmp_path))
    sewage_saved(tmp_path, 2026, workbook(many[:5]), checked=NOW + timedelta(days=8, hours=20))
    state = _later_run(tmp_path, host)
    assert [y for y, _ in host.calls] == [2026]                  # due: read from the host after the copy was refused
    year = state["years"]["2026"]
    assert year["read_from"] == "host" and year["incident_rows"] == 21 and "retry_after" not in year
    assert state["last_run"]["copies_refused"][0].startswith("2026: ")


def test_a_read_takes_no_validator_of_another_answer(tmp_path):
    host = Host({2026: workbook([row()])})
    F.run([], fetch=host, now=NOW, **paths(tmp_path))
    assert json.loads((tmp_path / "state.json").read_text())["years"]["2026"]["etag"]
    folder = tmp_path / "books"
    folder.mkdir()
    (folder / "CY26.xlsx").write_bytes(workbook([row(), row(seq="1480007")]))
    F.run(["--from-dir", str(folder)], now=NOW + timedelta(hours=1), **paths(tmp_path))
    year = json.loads((tmp_path / "state.json").read_text())["years"]["2026"]
    assert year["read_from"] == "file" and year["etag"] is None and year["last_modified"] is None
    assert "document_modified_at" not in year
    host.books[2026] = workbook([row(), row(seq="1480007")])
    state = _later_run(tmp_path, host)
    assert host.calls == [(2026, {})] and "1480007" in state["candidates"]   # asked whole, never "unchanged"
    assert "error" not in state["years"]["2026"] and state["years"]["2026"]["etag"]


# ---------------------------------------------------------------- a re-laid-out workbook

def _renamed(rows, sheet, old, new):
    out = []
    for r in rows:
        r = json.loads(json.dumps(r))
        for x in (r[sheet] if isinstance(r[sheet], list) else [r[sheet]]):
            if old in x:
                x[new] = x.pop(old)
        out.append(r)
    return out


@pytest.mark.parametrize("sheet,column", [("INCIDENT_COMMONS", "DESCRIPTION_OF_INCIDENT"),
                                          ("MATERIAL_INVOLVED", "NAME_OF_MATERIAL"),
                                          ("INCIDENT_COMMONS", "POTENTIAL_FLAG"),
                                          ("INCIDENT_DETAILS", "BODY_OF_WATER")])
def test_a_workbook_with_a_renamed_column_is_a_failed_read_and_keeps_every_saved_record(tmp_path, sheet, column):
    rows = [row()] + [row(seq=str(1490000 + i), desc="OIL SPILL", material="OIL") for i in range(20)]
    host = Host({2026: workbook(rows)})
    F.run([], fetch=host, now=NOW, **paths(tmp_path))
    before = json.loads((tmp_path / "state.json").read_text())
    records = json.loads((tmp_path / "events.json").read_text())["records"]
    assert f"{sheet}.{column}" in before["years"]["2026"]["columns"]
    host.books[2026] = workbook(_renamed(rows, sheet, column, column.replace("_", " ")))
    state = _later_run(tmp_path, host)
    assert [y for y, _ in host.calls] == [2026]
    assert state["candidates"] == before["candidates"]
    assert column in state["years"]["2026"]["error"] and state["years"]["2026"]["retry_after"]
    assert state["years"]["2026"]["sha256"] == before["years"]["2026"]["sha256"]
    assert json.loads((tmp_path / "events.json").read_text())["records"] == records


def test_a_first_read_without_a_core_column_is_refused():
    state = {"years": {}, "candidates": {}}
    book = workbook(_renamed([row()], "INCIDENT_COMMONS", "DESCRIPTION_OF_INCIDENT", "DESCRIPTION"))
    with pytest.raises(ValueError, match="DESCRIPTION_OF_INCIDENT"):
        F.read_year(state, 2026, book, AT, {}, "host")
    assert state["candidates"] == {} and not state["years"]["2026"].get("complete")
    F.read_year(state, 2026, workbook([row()]), AT, {}, "host")       # a column no read had is no fault
    assert "INCIDENT_DETAILS.ADDITIONAL_INFO" in state["years"]["2026"]["columns_missing"]


# ---------------------------------------------------------------- the sewage reader's record of its copy

def test_the_sewage_reader_records_its_copy_and_this_reader_reads_it_with_no_request(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    raw.mkdir()

    def save_raw(source_id, content, ext):
        out = raw / f"20261110T180500Z.{ext}"
        out.write_bytes(content)
        return out
    monkeypatch.setattr(N, "save_raw", save_raw)
    body = workbook([row(), row(seq="1480008")])
    sewage = tmp_path / "sewage-state.json"
    assert N.run(["--since-year", "2026"], fetch=lambda y, h: (200, body, {"ETag": '"cy26"'}), now=NOW,
                 out_path=tmp_path / "sewage.json", state_path=sewage, sleep=lambda s: None) == 0
    year = json.loads(sewage.read_text())["years"]["2026"]
    assert year["raw_file"] == "20261110T180500Z.2026.xlsx" and year["bytes"] == len(body)
    assert year["sha256"] == hashlib.sha256(body).hexdigest() and year["etag"] == '"cy26"'
    host = Host({})
    F.run([], fetch=host, now=NOW + timedelta(minutes=10), **paths(tmp_path))
    state = json.loads((tmp_path / "state.json").read_text())
    assert 2026 not in [y for y, _ in host.calls] and {"1473027", "1480008"} <= set(state["candidates"])
    assert state["years"]["2026"]["etag"] == '"cy26"'


# ---------------------------------------------------------------- the size bound

class Streamed:
    """A static workbook answered as Requests answers a streamed GET: the response hooks run on the status line and
    headers, the body is read from raw (ranges and a strong ETag as nrc.uscg.mil answers them)."""

    def __init__(self, body, declared=True):
        self.body, self.declared, self.bodies = body, declared, []

    def get(self, url, headers=None, hooks=None, stream=False, **kwargs):
        import requests
        m = re.fullmatch(r"bytes=(\d+)-(\d+)", (headers or {}).get("Range", ""))
        r = requests.models.Response()
        r.url, r.headers["ETag"] = url, '"v1"'
        if m:
            start, end = int(m.group(1)), min(int(m.group(2)), len(self.body) - 1)
            part, r.status_code = self.body[start:end + 1], 206
            r.headers["Content-Range"] = f"bytes {start}-{end}/{len(self.body)}"
        else:
            part, r.status_code = self.body, 200
            if self.declared:
                r.headers["Content-Length"] = str(len(part))
        r.raw = io.BytesIO(part)
        self.bodies.append(r.raw)
        for hook in (hooks or {}).get("response", []):
            r = hook(r) or r
        if not stream:
            r.content
        return r


@pytest.fixture
def direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def test_an_answer_over_the_bound_is_refused_before_its_body_and_while_it_is_received(direct, monkeypatch):
    assert F.MAX_WORKBOOK_BYTES > 3 * 19_251_612              # CY06, the largest workbook measured
    cost = F.RunCost(limit=1000)
    host = Streamed(bytes(5000))
    with pytest.raises(F.WorkbookTooLarge, match="declared"):
        cost.wrap(host.get)(N.url(2026), headers={})
    assert cost.bytes == 0 and host.bodies[0].closed           # refused on its Content-Length, its body never read
    monkeypatch.setattr(F, "RECEIVE_CHUNK", 100)
    cost, host = F.RunCost(limit=1000), Streamed(bytes(5000), declared=False)
    with pytest.raises(F.WorkbookTooLarge, match="received"):
        cost.wrap(host.get)(N.url(2026), headers={})
    assert 1000 < cost.bytes <= 1100                            # stopped while the body came in
    assert not N.transient(F.WorkbookTooLarge("x"))


def test_the_bound_counts_every_part_of_a_year(direct, monkeypatch):
    monkeypatch.setattr(N, "CHUNK_BYTES", 400)
    cost = F.RunCost(limit=1000)
    get = cost.wrap(Streamed(bytes(range(256)) * 3 + bytes(132)).get)     # 900 bytes in three parts
    code, content, _ = N.fetch_year(2026, {}, get=get, sleep=lambda s: None)
    assert code == 200 and len(content) == 900 and cost.requests == 3 and cost.bytes == 900
    with pytest.raises(F.WorkbookTooLarge, match="received"):
        N.fetch_year(2026, {}, get=get, sleep=lambda s: None)       # the same year again, never begun anew
    cost.begin()
    assert N.fetch_year(2026, {}, get=get, sleep=lambda s: None)[1] == content
    with pytest.raises(F.WorkbookTooLarge, match="declared"):     # a part whose Content-Range total is over it
        N.fetch_year(2026, {}, get=F.RunCost(limit=800).wrap(Streamed(bytes(900)).get), sleep=lambda s: None)


def test_an_answer_over_the_bound_waits_a_week_and_the_run_goes_on(tmp_path):
    host = Host({2026: workbook([row()])}, fail={2001: F.WorkbookTooLarge("NRC workbook answer larger than 1 bytes")})
    assert F.run([], fetch=host, now=NOW, **paths(tmp_path)) == 1
    assert 2002 in [y for y, _ in host.calls]
    year = json.loads((tmp_path / "state.json").read_text())["years"]["2001"]
    assert "larger than" in year["error"] and "transport_failures" not in year
    assert datetime.fromisoformat(year["retry_after"]) == NOW + N.FAILED_RETRY


def test_a_connection_failure_ends_the_reading_and_keeps_what_was_read(tmp_path):
    import requests
    host = Host({2026: workbook([row()])}, fail={2001: requests.exceptions.ConnectionError("reset at nrc.uscg.mil")})
    assert F.run([], fetch=host, now=NOW, **paths(tmp_path)) == 1
    assert [y for y, _ in host.calls] == [2026, 2000, 2001]
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["years"]["2001"]["transport_failures"] == 1 and "1473027" in state["candidates"]
    doc = json.loads((tmp_path / "events.json").read_text())
    assert not doc["ok"] and [r["source_record_id"] for r in doc["records"]] == ["1473027"]
    host.calls.clear()
    F.run([], fetch=host, now=NOW + timedelta(minutes=10), **paths(tmp_path))
    assert 2001 not in [y for y, _ in host.calls] and 2002 in [y for y, _ in host.calls]   # retried after its wait


def test_a_short_or_broken_workbook_is_refused_and_nothing_saved_is_lost(tmp_path):
    many = [row()] + [row(seq=str(1490000 + i), desc="OIL SPILL", material="OIL") for i in range(20)]
    host = Host({2026: workbook(many)})
    F.run([], fetch=host, now=NOW, **paths(tmp_path))
    host.books[2026] = workbook(many[:5])
    F.run([], fetch=host, now=NOW + timedelta(days=9), **paths(tmp_path))
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["years"]["2026"]["error"] and state["years"]["2026"]["incident_rows"] == 21
    assert "1473027" in state["candidates"]
    host.books[2026] = b"<html>enable JavaScript</html>"
    F.run([], fetch=host, now=NOW + timedelta(days=30), **paths(tmp_path))
    assert "1473027" in json.loads((tmp_path / "state.json").read_text())["candidates"]


def test_a_report_gone_from_a_reread_year_keeps_its_record_marked(tmp_path):
    others = [row(seq=str(1490000 + i), desc="OIL SPILL", material="OIL") for i in range(20)]
    host = Host({2026: workbook([row()] + others)})
    F.run([], fetch=host, now=NOW, **paths(tmp_path))
    host.books[2026] = workbook(others + [row(seq="1490099", desc="OIL", material="OIL")])
    F.run([], fetch=host, now=NOW + timedelta(days=9), **paths(tmp_path))
    rec = next(r for r in json.loads((tmp_path / "events.json").read_text())["records"]
               if r["source_record_id"] == "1473027")
    assert rec["raw"]["no_longer_listed_since"] == (NOW + timedelta(days=9)).date().isoformat()


def test_a_changed_row_replaces_the_saved_one_and_keeps_the_earlier(tmp_path):
    host = Host({2026: workbook([row()])})
    F.run([], fetch=host, now=NOW, **paths(tmp_path))
    host.books[2026] = workbook([row(body="EXAMPLE RIVER")])
    F.run([], fetch=host, now=NOW + timedelta(days=9), **paths(tmp_path))
    rec = json.loads((tmp_path / "events.json").read_text())["records"][0]
    assert rec["waterbody_text"] == "EXAMPLE RIVER" and rec["raw"]["earlier_rows"][0]["row"]["INCIDENT_DETAILS"][
        "BODY_OF_WATER"] == "EXAMPLE CREEK"


def test_the_run_limit_starts_no_year_after_it(tmp_path):
    host = Host({})
    ticks = iter([0, 0] + [F.RUN_LIMIT_S] * 100)
    F.run([], fetch=host, now=NOW, clock=lambda: next(ticks), **paths(tmp_path))
    assert [y for y, _ in host.calls] == [2026]
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["last_run"]["stopped_at_limit"]


def test_the_run_limit_and_the_feed_cap():
    assert F.RUN_LIMIT_S == 25 * 60 and F.FROM_YEAR == 2000
    m = re.search(r"^export FEED_CAP_ingest_fed_nrc_farm_waste \?= (\d+)$", (ROOT / "Makefile").read_text(), re.M)
    assert m and int(m.group(1)) > F.RUN_LIMIT_S


def test_the_reader_runs_after_the_sewage_reader():
    names = sorted(p.stem for p in (ROOT / "pipeline" / "ingest").glob("fed_nrc*.py"))
    assert names.index("fed_nrc") < names.index("fed_nrc_farm_waste")


def test_the_farm_exemption_names_the_agency_that_keeps_each_row():
    text = json.loads((ROOT / "data" / "rules.json").read_text())["farm"]["exemption"]["text"]
    assert text.endswith(" Each farm waste row is a record kept by the agency it names.")
    assert "reported to the state" not in text and "releases listed here" not in text


def test_the_record_page_detail_carries_the_callers_description_and_no_coded_water_answer():
    from export import detail as D
    rec = F.make_record("1473027", saved(row()), AT)
    d = D.detail_of(rec)
    assert d["description"].startswith("THE CALLER REPORTS") and d["cause"] == "DUMPING" and d["town"] == "EXAMPLETOWN"
    assert "water_reach" not in d


def test_the_new_years_workbook_before_it_is_posted_is_asked_again_the_next_day(tmp_path):
    import requests

    class NotFound(requests.HTTPError):
        pass
    response = requests.Response()
    response.status_code = 404
    host = Host({2026: workbook([row()])})
    F.run([], fetch=host, now=NOW, **paths(tmp_path))
    host.fail = {2027: NotFound("404 Client Error", response=response)}
    host.calls.clear()
    january = datetime(2027, 1, 2, 18, tzinfo=UTC)
    assert F.run([], fetch=host, now=january, **paths(tmp_path)) == 0
    asked = [y for y, _ in host.calls]
    assert asked[0] == 2027 and 2026 in asked              # the new year first, the year before in January
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["years"]["2027"]["not_posted_at"] and "error" not in state["years"]["2027"]
    doc = json.loads((tmp_path / "events.json").read_text())
    assert doc["ok"] and doc["meta"]["missing_years"] == []
    host.calls.clear()
    F.run([], fetch=host, now=january + timedelta(hours=2), **paths(tmp_path))
    assert 2027 not in [y for y, _ in host.calls]
    F.run([], fetch=host, now=january + timedelta(days=1, hours=1), **paths(tmp_path))
    assert 2027 in [y for y, _ in host.calls]
