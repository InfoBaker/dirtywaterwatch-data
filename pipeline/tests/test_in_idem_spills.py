"""IDEM's spill log rows that name manure or other livestock waste (ingest/in_idem_spills.py): farm waste releases from
the two spill workbooks. fixtures/in_idem_spills/rows.json holds each workbook's header as served (leading spaces kept)
and 17 of its rows as the workbooks of 2026-11-02 (current) and 2026-04-29 (old) store them; the tests build small
workbooks from them (build_workbook). Run from pipeline/: python -m pytest tests/test_in_idem_spills.py -q
"""
from __future__ import annotations

import copy
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as ST  # noqa: E402
from ingest import in_idem_spills as M  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "in_idem_spills"
DATA = json.loads((FIX / "rows.json").read_text(encoding="utf-8"))
AT = "2026-12-21T23:00:00Z"
LM = {"current": "Mon, 02 Nov 2026 21:06:11 GMT", "old": "Wed, 29 Apr 2026 20:34:33 GMT"}
CURRENT = {"126363", "126231", "126172", "126084", "116052", "126075", "73118", "108963", "66667", "44093"}
OLD = {"201011115", "201011027", "201011003", "201006235", "200808167", "200910091", "201008218"}


# ---------------------------------------------------------------- a workbook from rows

def _ref(col: int, row: int) -> str:
    s, n = "", col + 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return f"{s}{row}"


def _sheet_xml(rows: list[list], strings: dict) -> str:
    out = []
    for i, r in enumerate(rows, 1):
        cells = []
        for j, v in enumerate(r):
            if v is None:
                continue
            v = str(v)
            if v.replace(".", "", 1).isdigit():
                cells.append(f'<c r="{_ref(j, i)}"><v>{v}</v></c>')
            else:
                k = strings.setdefault(v, len(strings))
                cells.append(f'<c r="{_ref(j, i)}" t="s"><v>{k}</v></c>')
        out.append(f'<row r="{i}">{"".join(cells)}</row>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org'
            f'/spreadsheetml/2006/main"><sheetData>{"".join(out)}</sheetData></worksheet>')


def build_workbook(path: Path, which: str, rows=None, header=None, sheets=None) -> Path:
    """An xlsx laid out as IDEM's workbook (shared strings, numbers as numbers): sheets is [(name, rows with header)];
    by default the file's own sheet (and, for the old file, its second sheet with no log)."""
    d = DATA[which]
    header = d["head"] if header is None else header
    rows = d["rows"] if rows is None else rows
    if sheets is None:
        sheets = [(d["sheet"], [header] + rows)]
        if which == "old":
            sheets.append(("Sheet1", [["Column1"], ["x"]]))
    strings: dict[str, int] = {}
    parts = {f"xl/worksheets/sheet{i}.xml": _sheet_xml(content, strings) for i, (_, content) in enumerate(sheets, 1)}
    ns = "http://schemas.openxmlformats.org"
    wb = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="{ns}/spreadsheetml/2006/main" '
          f'xmlns:r="{ns}/officeDocument/2006/relationships"><sheets>' +
          "".join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i, (n, _) in enumerate(sheets, 1)) +
          "</sheets></workbook>")
    rels = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{ns}/package/2006/'
            'relationships">' + "".join(
                f'<Relationship Id="rId{i}" Type="{ns}/officeDocument/2006/relationships/worksheet" '
                f'Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1)) + "</Relationships>")
    sst = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><sst xmlns="{ns}/spreadsheetml/2006/main" '
           f'count="{len(strings)}" uniqueCount="{len(strings)}">' +
           "".join(f'<si><t xml:space="preserve">{escape(s)}</t></si>' for s in strings) + "</sst>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types/>')
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/sharedStrings.xml", sst)
        for name, xml in parts.items():
            z.writestr(name, xml)
    return path


def rows_of(which: str, drop=(), change=None) -> list[list]:
    """The fixture rows of a file, without the incidents in drop, each changed by change(row) when given."""
    num = 0
    out = []
    for r in copy.deepcopy(DATA[which]["rows"]):
        if r[num] in drop:
            continue
        out.append(change(r) if change else r)
    return out


def run(tmp_path, *extra, current=None, old=None, session=None, at=AT):
    args = ["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json")]
    if current:
        args += ["--current", str(current)]
    if old:
        args += ["--old", str(old)]
    code = M.main(args + list(extra), session=session)
    return code, json.loads((tmp_path / "out.json").read_text())


@pytest.fixture
def books(tmp_path):
    return build_workbook(tmp_path / "current.xlsx", "current"), build_workbook(tmp_path / "old.xlsx", "old")


@pytest.fixture
def good(tmp_path, books):
    code, out = run(tmp_path, current=books[0], old=books[1])
    assert code == 0 and out["ok"] is True
    return {r["source_record_id"]: r for r in out["records"]}, out


@pytest.fixture(autouse=True)
def _no_pause(monkeypatch):
    monkeypatch.setattr(M, "PAUSE_S", 0)


# ---------------------------------------------------------------- reading and selection

def test_each_workbook_is_read_by_its_header_and_its_rows_selected(books):
    kept, stats = M.read_workbook(books[0], "current")
    assert set(kept) == CURRENT and stats["sheet"] == "ER_Spills_Report_10.01.2026"
    assert stats["rows"] == 17 and stats["selected_rows"] == 13 and stats["selected"] == 10
    assert len(kept["126231"]["rows"]) == 2 and len(kept["126075"]["rows"]) == 2
    assert kept["126363"]["rows"][0]["Receiving Water"] == "Wabash River"        # names read stripped
    assert stats["left_out"]["materials"] == {} and stats["other_rows"] == 0
    kept, stats = M.read_workbook(books[1], "old")
    assert set(kept) == OLD and stats["sheet"] == "er_spills_report_old"
    assert stats["left_out"]["before"] == {"from": "2000-01-01", "by_year": {"1969": 1}, "rows": 1}
    assert stats["left_out"]["odour_or_burning"] == 1 and stats["left_out"]["dog_manure"] == 1
    assert stats["left_out"]["materials"] == {"DOG manure": 1, "Hog Waste odor": 1, "Milk": 1}
    assert [r["Material Name"] for r in kept["201006235"]["other_rows"]] == ["CINDER MATERIAL"]


@pytest.mark.parametrize("material", [
    "Manure", "MANURE", "HOG MANURE", "manure, dairy", "Turkey Manure Runoff", "POSSIBLE MANURE", "hog maneur",
    "DAIRYmanure", "Swine Waste", "HOG WASTE", "Animal Waste", "Dairy Waste", "COW WASTE", "Bovine Waste",
    "Animal Wastes", "Cattle Wast", "HOG LAGOON WASTE AND STORM WATER", "municipal and animal waste",
    "Dairy Farm Waste Suspecte", "Wastewater (cattle)", "Sewage (cow)", "RUNOFF FROM DAIRY FARM", "Turkey Run-Off",
    "COMPLAINT - MANURE ODORS AND LAND APPLICATION", "MILK BARN WASTE AND MANURE",
    "smell from overflowing hog waste", "overflowing lagoon manure odor",
])
def test_the_farm_waste_spellings_are_kept(material):
    assert M.select(material) == (True, None)


@pytest.mark.parametrize("material,why", [
    ("manure odor", "an odour or a burning only"), ("MANURE ODOR", "an odour or a burning only"),
    ("swine manure odor", "an odour or a burning only"), ("animal waste smell", "an odour or a burning only"),
    ("Hog Waste odor", "an odour or a burning only"), ("BURNING MANURE", "an odour or a burning only"),
    ("odor of hog manure", "an odour or a burning only"), ("odor of liquid swine manure", "an odour or a burning only"), ("smell from manure", "an odour or a burning only"),
    ("DOG manure", "dog manure"), ("DEAD ANIMAL WASTE", None), ("Milk", None), ("PARLOR WASH WATER", None),
    ("SILAGE LEACHATE", None), ("dead swine", None), ("Animal Fat", None), ("litter", None), ("lagoon water", None),
    ("Egg wash water", None), ("SUSPECT ANIMAL OR HUMAN WASTE", None), ("Hog Carcass / Waste", None),
    ("Dairy Plant Waste Water", None), ("PIGEON WASTE", None), ("Fecal Coliform, General", None),
])
def test_odours_dogs_carcasses_and_other_materials_are_left_out(material, why):
    assert M.select(material) == (False, why)


@pytest.mark.parametrize("value,kind,name", [
    ("None", "none", None), ("NONE", "none", None), ("none", "none", None), ("NONE*", "none", None),
    ("NONE*-", "none", None), ("*NONE REPORTED", "none", None), ("*NONE FOUND", "none", None),
    ("none reported", "none", None), ("NONE-TO SOIL", "none", None), ("NONE-TO PAVEMENT", "none", None),
    ("NONE* *NO SPILL*", "none", None), ("None - Documented", "none", None), ("No", "none", None),
    (None, "nothing", None), ("", "nothing", None), ("**", "nothing", None), ("?", "nothing", None),
    ("N/A", "nothing", None), ("NA-TO SOIL", "nothing", None), ("*NA - TO DITCH", "nothing", None),
    ("*NA (TESTED ULERICH DITCH)", "nothing", None), ("UNKNOWN", "nothing", None), ("* UNKNOWN", "nothing", None),
    ("UNK", "nothing", None), ("undetermined", "nothing", None), ("#NAME?", "nothing", None),
    ("Same", "nothing", None), ("LOG ONLY", "nothing", None), ("AIR", "nothing", None), ("Ground", "nothing", None),
    ("Nrc#474819", "nothing", None), ("@ None-By Mississinewa River", "nothing", None),
    ("Complaint-Referred To Oshwm", "nothing", None), ("**WATER", "nothing", None),
    ("Wabash River", "name", "Wabash River"), ("Unnamed Tributary", "name", "Unnamed Tributary"),
    ("No Name Creek", "name", "No Name Creek"), ("*MANSON KINGERY DITCH", "name", "MANSON KINGERY DITCH"),
    ("WILDCAT CREEK*-", "name", "WILDCAT CREEK"), ("Otter Creek?", "name", "Otter Creek?"),
    ("UNKNOWN, POSSIBLY CAMPFIRE CREEK", "name", "UNKNOWN, POSSIBLY CAMPFIRE CREEK"),
    ("Nation D-Coon C", "name", "Nation D-Coon C"), ("Private Pond", "name", "Private Pond"),
])
def test_every_kind_of_receiving_water_value(value, kind, name):
    assert M.receiving(value) == (kind, name)


# ---------------------------------------------------------------- the records

def test_a_complaint_names_its_water_and_says_nothing_of_reaching_it(good):
    recs, out = good
    r = recs["126363"]
    assert r["event_id"] == "in-idem-spills-farm:126363" and r["event_type"] == "farm_release"
    assert r["status"] == "unknown" and r["ended_at"] is None and r["lat"] is None and r["lon"] is None
    assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
    assert r["waterbody_text"] == "Wabash River" and "reached_water" not in r["raw"]
    assert r["started_at"] == "2026-09-28T00:00:00-04:00" and r["time_precision"] == "day"
    assert r["reported_at"] == "2026-09-28T09:59:00-04:00" and r["raw"]["reported_precision"] == "minute"
    assert r["raw"]["times_to_the_second"] == {"reported": ["2026-09-28T09:59:01-04:00"]}   # the log's seconds kept
    assert r["raw"]["started_basis"] == "incident" and r["raw"]["time_zone"] == "America/Indiana/Indianapolis"
    assert r["raw"]["county"] == "Huntington County" and r["raw"]["incident_status"] == "Closed"
    assert "Emergency Response-Other" in r["raw"]["record_kind_basis"]
    assert r["material"] == "Manure" and r["farm"]["animal"] == "not stated"
    assert "quantity_as_written" not in r["farm"] and r["volume_gal"] is None        # units with no amount
    for k in ("facility_as_written", "cause_as_written", "fish_kill"):
        assert k not in r["farm"]
    assert r["raw"]["rows"][0]["Spill Location"].startswith("lagoon is on northeast corner")


def test_an_incident_with_two_waters_is_one_record_naming_both(good):
    r = good[0]["126231"]
    assert r["waterbody_text"] == "Symonds Creek; Unnamed Tributary" and len(r["raw"]["rows"]) == 2
    assert r["raw"]["receiving_water"] == "Symonds Creek; Unnamed Tributary"


def test_the_earliest_report_is_the_report_time_and_every_row_is_read_on_indianas_clock(good):
    r = good[0]["116052"]
    assert r["raw"]["time_zone"] == "America/Indiana/Indianapolis" and r["raw"]["county"] == "Jasper County"
    assert r["started_at"] == "2025-01-23T09:00:00-05:00" and r["time_precision"] == "minute"
    assert r["reported_at"] == "2025-01-23T10:13:00-05:00"
    assert r["raw"]["later_reported"] == ["2025-01-23T11:12:38-05:00"]                  # to the second
    assert r["raw"]["times_to_the_second"]["reported"] == ["2025-01-23T10:13:40-05:00", "2025-01-23T11:12:38-05:00"]
    assert r["farm"]["record_kind"] == "agency_record" and r["farm"]["quantity_as_written"] == "6000 gallons"
    assert r["volume_gal"] == 6000 and r["volume_text"] == "6,000 gallons"
    r = good[0]["126075"]
    assert r["reported_at"] == "2026-09-11T16:52:00-04:00" and r["raw"]["later_reported"] == ["2026-09-11T21:00:00-04:00"]
    assert r["started_at"] == "2026-09-18T16:56:00-04:00"         # as the log gives it, after the report
    assert r["raw"]["incident_status"] == "Assigned to Staff"


def test_amounts_spill_types_and_a_missing_incident_date(good):
    recs = good[0]
    assert recs["66667"]["farm"]["quantity_as_written"] == "3 Cubic feet" and recs["66667"]["volume_gal"] is None
    assert recs["108963"]["volume_gal"] == 50 and recs["108963"]["farm"]["record_kind"] == "agency_record"
    assert recs["73118"]["farm"]["record_kind"] == "agency_record"                       # Emergency Response-Emergency
    assert recs["126172"]["waterbody_text"] is None and recs["126172"]["farm"]["water_reached"] == "not stated"
    r = recs["44093"]
    assert r["started_at"] is None and "started_basis" not in r["raw"] and r["parse_error"] is None
    assert r["reported_at"] == "2014-03-07T15:48:00-05:00" and r["time_precision"] == "minute"


def test_a_receiving_water_of_none_is_a_no_with_the_field_quoted(good):
    recs = good[0]
    r = recs["201011115"]
    assert r["farm"]["water_reached"] == "no" and r["raw"]["reached_water"] is False
    assert r["farm"]["water_reached_words"] == 'Receiving Water: "NONE*"'
    assert r["raw"]["_no_water_reason"] == 'the spill log\'s Receiving Water reads "NONE*"'
    assert ST.no_water_flag(r) == r["raw"]["_no_water_reason"]
    assert r["farm"]["record_kind"] == "complaint" and r["waterbody_text"] is None
    assert "fish_kill" not in r["farm"]                                                  # Number Fish Killed 0
    assert recs["201011027"]["farm"]["water_reached_words"] == 'Receiving Water: "*NONE REPORTED"'
    assert r["started_at"] == "2010-11-22T00:00:00-05:00" and r["time_precision"] == "day"


def test_the_old_files_fish_kills_recovered_amounts_and_other_rows(good):
    recs = good[0]
    r = recs["201006235"]
    assert r["farm"]["fish_kill"] is True and r["raw"]["fish_kill_basis"] == 'the spill log\'s Spill Type: "Fish Kill"'
    assert r["material"] == "manure; CINDER MATERIAL" and r["farm"]["material_as_written"] == "manure"
    assert r["raw"]["other_rows"][0]["Material Name"] == "CINDER MATERIAL"
    assert r["waterbody_text"] == "drainage ditch, trib of White River"
    r = recs["200808167"]
    assert r["farm"]["fish_kill"] is True and r["raw"]["fish_kill_basis"] == "the spill log's Number Fish Killed: 300"
    assert r["farm"]["animal"] == "swine" and "POSSIBLE HOG MANURE" in r["farm"]["animal_basis"]
    assert r["farm"]["record_kind"] == "agency_record" and r["waterbody_text"] == "PRIVATE POND"
    r = recs["200910091"]
    assert r["farm"]["quantity_as_written"] == "15000 Gallons" and r["volume_gal"] == 15000
    assert r["farm"]["recovered_as_written"] == "300000"                                  # no unit given
    assert recs["201011003"]["farm"]["animal"] == "cattle" and recs["201011003"]["waterbody_text"] == "BROOKS CREEK"


def test_an_air_release_is_left_out_and_counted_and_the_same_row_of_another_type_is_kept(tmp_path):
    # the fixture's 200708217 is a MANURE row whose Spill Type is "Air": a release to the air, not to water
    old = build_workbook(tmp_path / "old.xlsx", "old")
    kept, stats = M.read_workbook(old, "old")
    assert "200708217" not in kept and stats["left_out"]["air_release"] == 1
    code, out = run(tmp_path, current=build_workbook(tmp_path / "current.xlsx", "current"), old=old)
    assert "200708217" not in {r["source_record_id"] for r in out["records"]}
    assert out["meta"]["left_out"]["old"]["air_release"] == 1
    # the same row with Spill Type "Other" is a complaint the log holds, and is kept
    t = DATA["old"]["head"].index("Spill Type")
    rows = rows_of("old", change=lambda r: r[:t] + ["Other"] + r[t + 1:] if r[0] == "200708217" else r)
    kept, stats = M.read_workbook(build_workbook(tmp_path / "old2.xlsx", "old", rows=rows), "old")
    assert "200708217" in kept and stats["left_out"]["air_release"] == 0


def test_an_out_of_state_row_keeps_its_state(good):
    recs = good[0]
    r = recs["201008218"]
    assert r["raw"]["state"] == "OH" and r["raw"]["county"] is None
    assert r["raw"]["time_zone"] == "America/Indiana/Indianapolis"                      # IDEM's log entry
    assert r["waterbody_text"] == "OUT OF STATE WATERS, TRIB TO WABASH R" and r["started_at"] is None
    assert r["reported_at"] == "2010-08-14T00:00:00-04:00"


def test_the_clock_dst_and_indianas_rule_before_2006():
    E = M.EASTERN_TZ
    assert M.local_time("38177", E) == ("2004-07-09T00:00:00-05:00", "day")            # no DST in Indiana then
    assert M.local_time("39000.5", E) == ("2006-10-10T12:00:00-04:00", "minute")       # after April 2006
    # 2026-03-08 02:30 does not exist: the standard offset as typed; 2026-11-01 01:30 repeats: the first
    assert M.local_time(str(46089 + 2.5 / 24), E) == ("2026-03-08T02:30:00-05:00", "minute")
    assert M.local_time(str(46327 + 1.5 / 24), E) == ("2026-11-01T01:30:00-04:00", "minute")
    assert M.local_time("46293.999999999", E) == ("2026-09-29T00:00:00-04:00", "day")  # rounds to the next day
    assert M.local_time("46293.4159837", E)[0] == "2026-09-28T09:59:00-04:00"          # seconds dropped
    for bad in ("", None, "abc", "12/31/1899", "10", "-5"):
        assert M.local_time(bad, E) == (None, None)
    for county, state in (("Lake", "IN"), ("La Porte", "IN"), ("Marion", "IN"), (None, "IN"), ("Unknown (KY)", "KY")):
        assert M.zone_of(county, state) == E


# ---------------------------------------------------------------- failed, short and changed reads

def test_a_second_run_neither_duplicates_nor_loses(tmp_path, books):
    run(tmp_path, current=books[0], old=books[1])
    code, out = run(tmp_path, current=books[0], old=books[1], at="2026-12-22T23:00:00Z")
    assert out["ok"] is True and out["count"] == len(CURRENT | OLD)
    assert len({r["event_id"] for r in out["records"]}) == out["count"]


def test_an_incident_gone_from_the_file_keeps_its_record(tmp_path, books):
    run(tmp_path, current=books[0], old=books[1])
    fewer = build_workbook(tmp_path / "c2.xlsx", "current", rows=rows_of("current", drop={"126172"}))
    code, out = run(tmp_path, current=fewer, at="2026-12-22T23:00:00Z")
    assert out["ok"] is True and out["count"] == len(CURRENT | OLD)
    r = {x["source_record_id"]: x for x in out["records"]}["126172"]
    assert r["raw"]["no_longer_listed_since"] == "2026-12-22" and r["raw"]["last_seen_in_file"] == "2026-12-21"
    assert r["raw"]["incident_status"] == "Assigned to Staff" and out["meta"]["not_in_file"] == ["126172"]
    code, out = run(tmp_path, current=books[0], at="2026-12-23T23:00:00Z")          # listed again
    r = {x["source_record_id"]: x for x in out["records"]}["126172"]
    assert "no_longer_listed_since" not in r["raw"] and out["meta"]["not_in_file"] == []


def test_an_incident_listed_with_another_material_keeps_its_record(tmp_path, books):
    run(tmp_path, current=books[0], old=books[1])

    def milk(r):
        if r[0] == "126172":
            r[9] = "Milk"
        return r
    changed = build_workbook(tmp_path / "c2.xlsx", "current", rows=rows_of("current", change=milk))
    code, out = run(tmp_path, current=changed, at="2026-12-22T23:00:00Z")
    r = {x["source_record_id"]: x for x in out["records"]}["126172"]
    assert r["material"] == "Manure" and r["raw"]["material_changed_since"] == "2026-12-22"
    assert "no_longer_listed_since" not in r["raw"] and out["meta"]["material_changed"] == ["126172"]


def _state(tmp_path):
    return json.loads((tmp_path / "state.json").read_text())


def test_a_short_file_is_refused_and_a_few_rows_short_is_taken(tmp_path, books):
    run(tmp_path, current=books[0], old=books[1])
    before = _state(tmp_path)
    half = build_workbook(tmp_path / "c2.xlsx", "current",
                          rows=rows_of("current", drop={"126363", "126231", "126172", "126084", "18998"}))
    code, out = run(tmp_path, current=half, at="2026-12-22T23:00:00Z")
    assert out["ok"] is False and "short file" in out["error"] and out["count"] == len(CURRENT | OLD)
    assert _state(tmp_path)["incidents"] == before["incidents"]
    assert out["meta"]["files"]["current"]["last_failure"]["at"] == "2026-12-22T23:00:00Z"
    one_less = build_workbook(tmp_path / "c3.xlsx", "current", rows=rows_of("current", drop={"18998"}))
    code, out = run(tmp_path, current=one_less, at="2026-12-23T23:00:00Z")
    assert out["ok"] is True and "last_failure" not in out["meta"]["files"]["current"]


def test_cells_lost_under_a_kept_header_are_refused(tmp_path, books):
    run(tmp_path, current=books[0], old=books[1])

    def blank(r):
        r[13] = None                     # Spill Type
        return r
    lost = build_workbook(tmp_path / "c2.xlsx", "current", rows=rows_of("current", change=blank))
    code, out = run(tmp_path, current=lost, at="2026-12-22T23:00:00Z")
    assert out["ok"] is False and "Spill Type" in out["error"] and out["count"] == len(CURRENT | OLD)

    def some(r):
        if r[0] in {"126363", "126231", "126172", "126084", "116052"}:
            r[5] = None                  # County, on five rows of seventeen
        return r
    fewer = build_workbook(tmp_path / "c3.xlsx", "current", rows=rows_of("current", change=some))
    code, out = run(tmp_path, current=fewer, at="2026-12-23T23:00:00Z")
    assert out["ok"] is False and "County" in out["error"]


def test_a_changed_layout_a_damaged_file_and_the_bounds_are_refused(tmp_path, monkeypatch):
    head = list(DATA["current"]["head"])
    head[12] = " Receiving Waterbody"
    with pytest.raises(ValueError, match="no sheet with the log's columns"):
        M.read_workbook(build_workbook(tmp_path / "a.xlsx", "current", header=head), "current")
    with pytest.raises(ValueError, match="no sheet"):
        M.read_workbook(build_workbook(tmp_path / "b.xlsx", "current"), "old")
    (tmp_path / "c.xlsx").write_bytes(b"<html>not found</html>")
    with pytest.raises(ValueError, match="not an xlsx"):
        M.read_workbook(tmp_path / "c.xlsx", "current")
    good = build_workbook(tmp_path / "d.xlsx", "current").read_bytes()
    (tmp_path / "e.xlsx").write_bytes(good[: len(good) // 2])
    with pytest.raises(ValueError):
        M.read_workbook(tmp_path / "e.xlsx", "current")
    p = build_workbook(tmp_path / "f.xlsx", "current")
    monkeypatch.setattr(M, "MAX_CELL", 20)
    with pytest.raises(ValueError, match="characters"):
        M.read_workbook(p, "current")
    monkeypatch.setattr(M, "MAX_CELL", 32_767)
    monkeypatch.setattr(M, "MAX_ROWS", 5)
    with pytest.raises(ValueError, match="rows"):
        M.read_workbook(p, "current")
    monkeypatch.setattr(M, "MAX_ROWS", 1_048_576)
    monkeypatch.setattr(M, "MAX_UNZIPPED", 1000)
    with pytest.raises(ValueError, match="expands"):
        M.read_workbook(p, "current")
    monkeypatch.setattr(M, "MAX_UNZIPPED", 400_000_000)
    monkeypatch.setattr(M, "MAX_STRINGS", 3)
    with pytest.raises(ValueError, match="shared strings"):
        M.read_workbook(p, "current")


def test_a_failed_read_of_one_file_keeps_the_other_and_every_saved_record(tmp_path, books):
    run(tmp_path, current=books[0], old=books[1])
    (tmp_path / "bad.xlsx").write_bytes(b"PK broken")
    code, out = run(tmp_path, current=tmp_path / "bad.xlsx", old=books[1], at="2026-12-22T23:00:00Z")
    assert code == 0 and out["ok"] is False and out["count"] == len(CURRENT | OLD)
    assert out["error"].startswith("current workbook: ") and out["meta"]["files"]["old"]["note"] == "read (saved file)"


def test_a_number_in_both_files_is_read_from_the_current_file(tmp_path, books):
    def renumber(r):
        if r[0] == "201011003":
            r[0] = "126084"
        return r
    old = build_workbook(tmp_path / "o2.xlsx", "old", rows=rows_of("old", change=renumber))
    code, out = run(tmp_path, current=books[0], old=old)
    r = {x["source_record_id"]: x for x in out["records"]}["126084"]
    assert r["material"] == "Manure" and out["meta"]["file_counts"]["old"]["number_in_both"] == 1


# ---------------------------------------------------------------- the network: requests, budget, size limit

class Answer:
    def __init__(self, status=200, headers=None, body=b"", redirect=False):
        self.status_code, self.headers, self.body, self.is_redirect = status, headers or {}, body, redirect
        self.read = 0

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            self.read += 1
            yield self.body[i:i + n]

    def close(self):
        pass


class Server:
    """www.in.gov as the reader sees it: HEAD gives each workbook's Last-Modified, GET the workbook."""

    def __init__(self, bodies: dict, lm=None, length=None):
        self.bodies, self.lm, self.length = bodies, dict(lm or LM), length or {}
        self.calls, self.fail, self.answer = [], None, None

    def _which(self, url):
        return next(w for w, u in M.URLS.items() if u == url)

    def head(self, url, **kw):
        assert kw["allow_redirects"] is False
        w = self._which(url)
        self.calls.append(("HEAD", w))
        if self.fail == "head":
            import requests
            raise requests.ConnectionError("refused")
        return Answer(headers={"Last-Modified": self.lm[w], "Content-Length": str(len(self.bodies[w]))})

    def get(self, url, **kw):
        assert kw["stream"] is True and kw["allow_redirects"] is False
        w = self._which(url)
        self.calls.append(("GET", w))
        self.answer = Answer(headers={"Content-Length": str(self.length.get(w) or len(self.bodies[w]))},
                             body=self.bodies[w])
        return self.answer


def _server(books, **kw):
    return Server({"current": books[0].read_bytes(), "old": books[1].read_bytes()}, **kw)


def test_a_run_asks_once_a_day_and_downloads_only_a_new_posting(tmp_path, books):
    srv = _server(books)
    code, out = run(tmp_path, session=srv)                               # no state: HEAD and GET for each
    assert srv.calls == [("HEAD", "current"), ("GET", "current"), ("HEAD", "old"), ("GET", "old")]
    assert out["ok"] is True and out["meta"]["requests"] == 4 and out["count"] == len(CURRENT | OLD)
    assert out["meta"]["bytes"]["old"] == len(srv.bodies["old"])
    srv.calls.clear()
    code, out = run(tmp_path, session=srv, at="2026-12-22T00:00:00Z")    # an hour on: no request
    assert srv.calls == [] and out["meta"]["requests"] == 0 and out["ok"] is True
    code, out = run(tmp_path, session=srv, at="2026-12-22T20:00:00Z")    # a day on, unchanged: two HEADs
    assert srv.calls == [("HEAD", "current"), ("HEAD", "old")] and out["meta"]["requests"] == 2
    srv.calls.clear()
    srv.lm["current"] = "Mon, 07 Dec 2026 21:06:11 GMT"
    code, out = run(tmp_path, session=srv, at="2026-12-23T20:00:00Z")    # a new posting of the current file
    assert srv.calls == [("HEAD", "current"), ("GET", "current"), ("HEAD", "old")]
    assert _state(tmp_path)["files"]["current"]["last_modified"] == srv.lm["current"]
    assert not list(Path(M.tempfile.gettempdir()).glob("in-idem-*.xlsx"))           # the downloads are deleted


def test_a_failed_check_or_download_keeps_the_records_and_waits_a_day(tmp_path, books):
    srv = _server(books)
    run(tmp_path, session=srv)
    srv.calls.clear()
    srv.fail = "head"
    code, out = run(tmp_path, session=srv, at="2026-12-22T20:00:00Z")
    assert out["ok"] is False and out["count"] == len(CURRENT | OLD) and code == 0
    srv.calls.clear()
    code, out = run(tmp_path, session=srv, at="2026-12-22T21:00:00Z")    # the failure stays in the output
    assert srv.calls == [] and out["ok"] is False and "the check of" in out["error"]
    srv.fail = None
    code, out = run(tmp_path, session=srv, at="2026-12-23T17:00:00Z")    # a good check clears it
    assert out["ok"] is True
    srv.lm["old"], srv.length["old"] = "Mon, 07 Dec 2026 21:06:11 GMT", len(srv.bodies["old"]) + 100
    code, out = run(tmp_path, session=srv, at="2026-12-24T14:00:00Z")    # a body short of its stated length
    assert out["ok"] is False and "old workbook" in out["error"] and out["count"] == len(CURRENT | OLD)
    assert _state(tmp_path)["files"]["old"]["last_modified"] == LM["old"]       # the failed posting is asked again


def test_the_size_limit_the_request_budget_and_a_redirect(tmp_path, books, monkeypatch):
    srv = _server(books, length={"current": M.MAX_BYTES + 1})
    code, out = run(tmp_path, session=srv)
    assert out["ok"] is False and "current workbook" in out["error"] and "over the limit" in out["error"]
    assert out["count"] == len(OLD)
    assert M.MAX_REQUESTS == 4
    c = M.Requests(M.MAX_REQUESTS)
    for _ in range(4):
        M.head_workbook(M.URLS["old"], c, srv)
    with pytest.raises(ValueError, match="budget"):
        M.head_workbook(M.URLS["old"], c, srv)

    class Moved(Server):
        def head(self, url, **kw):
            self.calls.append(("HEAD", "x"))
            return Answer(status=302, headers={"Location": "https://example.org/login"}, redirect=True)
    (tmp_path / "m").mkdir()
    code, out = run(tmp_path / "m", session=Moved({}))
    assert code == 1 and out["ok"] is False and "redirect" in out["error"]
    monkeypatch.setattr(M, "MAX_BYTES", 1000)
    (tmp_path / "n").mkdir()
    code, out = run(tmp_path / "n", session=_server(books))
    assert out["ok"] is False and re.search(r"states \d+ bytes, over the limit of 1000", out["error"])

    class Unstated(Server):
        def get(self, url, **kw):
            a = super().get(url, **kw)
            a.headers = {}
            return a
    (tmp_path / "u").mkdir()
    srv = Unstated({"current": books[0].read_bytes(), "old": books[1].read_bytes()})
    code, out = run(tmp_path / "u", session=srv)
    assert out["ok"] is False and "passed the limit of 1000 bytes" in out["error"]
    assert not list(Path(M.tempfile.gettempdir()).glob("in-idem-*.xlsx"))


def test_a_page_in_place_of_the_workbook_is_refused(tmp_path, books):
    srv = Server({"current": b"<html>moved</html>", "old": books[1].read_bytes()})
    code, out = run(tmp_path, session=srv)
    assert out["ok"] is False and "did not answer with an xlsx file" in out["error"]
    assert out["count"] == len(OLD)


# ---------------------------------------------------------------- the meta

def test_the_meta_states_the_cost_the_counts_and_the_clock(good):
    meta = good[1]["meta"]
    assert meta["registry_ids"] == ["in-idem-spills-farm"] and meta["request_budget"] == 4
    assert meta["complaints"] == 5 and meta["no_water"] == 2 and meta["fish_kill"] == 2
    assert meta["by_file"] == {"current": len(CURRENT), "old": len(OLD)}
    assert "America/Indiana/Indianapolis" in meta["time_reading"] and meta["backfill_from"] == "2000-01-01"
    assert meta["left_out"]["old"]["dog_manure"] == 1


# ---------------------------------------------------------------- hostile and changed workbooks

def test_a_column_or_its_dates_lost_on_a_later_read_keep_the_saved_values(tmp_path, books):
    run(tmp_path, current=books[0], old=books[1])
    before = _state(tmp_path)["incidents"]
    for col, value, word in ((12, None, "Receiving Water"), (2, None, "Incident Date"), (10, None, "Amt. Spilled"),
                             (3, "not a date", "Reported Date")):
        def change(r, col=col, value=value):
            r[col] = value
            return r
        bad = build_workbook(tmp_path / f"c{col}.xlsx", "current", rows=rows_of("current", change=change))
        code, out = run(tmp_path, current=bad, at="2026-12-22T23:00:00Z")
        assert out["ok"] is False and word in out["error"], (word, out["error"])
        assert _state(tmp_path)["incidents"] == before


def test_a_bad_shared_string_index_is_refused_with_a_fixed_message(tmp_path):
    p = build_workbook(tmp_path / "a.xlsx", "current")
    with zipfile.ZipFile(p) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["xl/worksheets/sheet1.xml"] = parts["xl/worksheets/sheet1.xml"].replace(
        b't="s"><v>0</v>', b't="s"><v>PRIVATE_SENTINEL</v>', 1)
    with zipfile.ZipFile(tmp_path / "b.xlsx", "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    code, out = run(tmp_path, current=tmp_path / "b.xlsx")
    assert out["ok"] is False and "shared-string index" in out["error"]
    assert "PRIVATE_SENTINEL" not in json.dumps(out) and "PRIVATE_SENTINEL" not in (tmp_path / "state.json").read_text()


def test_a_cell_past_excels_last_column_is_refused(tmp_path):
    p = build_workbook(tmp_path / "a.xlsx", "current")
    with zipfile.ZipFile(p) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["xl/worksheets/sheet1.xml"] = parts["xl/worksheets/sheet1.xml"].replace(b'<c r="A2"', b'<c r="ZZZZZZZZ2"', 1)
    with zipfile.ZipFile(tmp_path / "b.xlsx", "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    with pytest.raises(ValueError, match="last column"):
        M.read_workbook(tmp_path / "b.xlsx", "current")


def test_two_sheets_with_the_logs_header_are_refused(tmp_path, books):
    d = DATA["current"]
    rows = d["rows"]
    p = build_workbook(tmp_path / "two.xlsx", "current",
                       sheets=[("A", [d["head"]] + rows[:9]), ("B", [d["head"]] + rows[9:])])
    with pytest.raises(ValueError, match="more than one sheet"):
        M.read_workbook(p, "current")
    run(tmp_path, current=books[0], old=books[1])
    code, out = run(tmp_path, current=p, at="2026-12-22T23:00:00Z")
    assert out["ok"] is False and out["meta"]["not_in_file"] == []


@pytest.mark.parametrize("amount,units,want,gal", [
    ("1,500", "gallons", "1,500 gallons", 1500), ("<10", "gallons", "<10 gallons", None),
    ("5000.0", "gallons", "5000 gallons", 5000), ("0.5", "gallons", "0.5 gallons", 0.5),
    ("0010", "gallons", "0010 gallons", 10), ("1.50", "gallons", "1.50 gallons", 1.5),
    ("3", "Cubic feet", "3 Cubic feet", None), ("1000", None, "1000", None),
])
def test_an_amount_is_kept_as_written(amount, units, want, gal):
    q = M.quantity([{"Amt. Spilled": amount, "Units": units}], M.FIELD["current"])
    assert q["quantity_as_written"] == want and q.get("volume_gal") == gal


@pytest.mark.parametrize("amount", [None, "", "0", "0.0"])
def test_a_blank_or_zero_amount_gives_no_quantity(amount):
    assert M.quantity([{"Amt. Spilled": amount, "Units": "gallons"}], M.FIELD["current"]) == {}


def _patched(tmp_path, old: bytes, new: bytes) -> Path:
    p = build_workbook(tmp_path / "a.xlsx", "current")
    with zipfile.ZipFile(p) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    assert old in parts["xl/worksheets/sheet1.xml"]
    parts["xl/worksheets/sheet1.xml"] = parts["xl/worksheets/sheet1.xml"].replace(old, new, 1)
    out = tmp_path / "patched.xlsx"
    with zipfile.ZipFile(out, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    return out


def test_a_non_ascii_digit_index_is_refused_with_the_fixed_message(tmp_path):
    p = _patched(tmp_path, b't="s"><v>0</v>', 't="s"><v>\u00b2</v>'.encode())
    code, out = run(tmp_path, current=p)
    assert out["ok"] is False and "shared-string index" in out["error"] and "\u00b2" not in json.dumps(out, ensure_ascii=False)


@pytest.mark.parametrize("cell,ok", [
    (b'<c r="XFD2"/>', True), (b'<c/>', True), (b'<c r="XFE2"/>', False), (b'<c r="2A"/>', False),
    (b'<c><v>7</v></c>', False), (b'<c r="XFE2"><v>7</v></c>', False),
])
def test_cell_references_are_checked_on_empty_and_filled_cells(tmp_path, cell, ok):
    p = _patched(tmp_path, b'<row r="2">', b'<row r="2">' + cell)
    if ok:
        assert set(M.read_workbook(p, "current")[0]) == CURRENT
    else:
        with pytest.raises(ValueError, match="column reference"):
            M.read_workbook(p, "current")


def test_a_state_without_the_last_reads_counters_still_keeps_the_saved_waters(tmp_path, books):
    run(tmp_path, current=books[0], old=books[1])
    st = _state(tmp_path)
    for f in st["files"].values():
        f["stats"].pop("filled", None)
        f["stats"].pop("dates_read", None)
    (tmp_path / "state.json").write_text(json.dumps(st))
    seen = []

    def blank(r):
        seen.append(1)
        if len(seen) <= 8:
            r[12] = None
        return r
    bad = build_workbook(tmp_path / "c2.xlsx", "current", rows=rows_of("current", change=blank))
    code, out = run(tmp_path, current=bad, at="2026-12-22T23:00:00Z")
    assert out["ok"] is False and "Receiving Water" in out["error"]
    assert {r["source_record_id"]: r for r in out["records"]}["126363"]["waterbody_text"] == "Wabash River"


def test_two_reports_in_one_minute_are_both_kept_to_the_second(tmp_path):
    rows = [r for r in rows_of("current") if r[0] == "126363"]
    second = copy.deepcopy(rows[0])
    second[3] = str(46293 + (9 * 3600 + 59 * 60 + 3) / 86400)
    p = build_workbook(tmp_path / "a.xlsx", "current", rows=rows + [second])
    kept, _ = M.read_workbook(p, "current")
    r = M.make_record("126363", {"file": "current", "rows": kept["126363"]["rows"]}, {}, AT)
    assert r["reported_at"] == "2026-09-28T09:59:00-04:00"
    assert r["raw"]["later_reported"] == ["2026-09-28T09:59:03-04:00"]
    assert r["raw"]["times_to_the_second"]["reported"] == ["2026-09-28T09:59:01-04:00", "2026-09-28T09:59:03-04:00"]


# ---------------------------------------------------------------- who speaks: the Material Name's own words

def _old_incident(*materials: str, spill_type: str = "Spill", water: str = "Example Creek") -> dict:
    """An old-file incident of invented rows, one row per material."""
    rows = [{"Spill Number": "200901999", "Incident Date Time": "39850.5", "Reported Date Time": "39850.6",
             "County": "Example", "State": "IN", "Material Name": m, "Spill Type": spill_type,
             "Receiving Water": water} for m in materials]
    return M.make_record("200901999", {"file": "old", "rows": rows}, {}, AT)


def test_an_alleged_or_complained_of_material_is_a_complaint_and_a_plain_one_stays_idems_record():
    for material in ("ALLEGED MANURE", "MANURE (ALLEGED)", "swine manure(alleged)", "manure complaint",
                     "COMPLAINT - MANURE RUNOFF"):
        r = _old_incident(material)
        assert r["farm"]["record_kind"] == "complaint", material
        assert r["raw"]["record_kind_basis"] == (f'the spill log\'s Material Name: "{material}", an allegation or a '
                                                 'complaint IDEM logged under the Spill Type "Spill"')
        assert "_record_kind_undecided" not in r["raw"]
        assert ST.farm_complaint(r)                                             # listed with no colour
    kept = _old_incident("HOG MANURE")
    assert kept["farm"]["record_kind"] == "agency_record" and "_record_kind_undecided" not in kept["raw"]
    assert kept["raw"]["record_kind_basis"] == 'the spill log\'s Spill Type: "Spill", IDEM\'s record of a spill'
    # one farm row alleged and one plain: the plain row is IDEM's record of the spill
    mixed = _old_incident("ALLEGED MANURE", "HOG MANURE")
    assert mixed["farm"]["record_kind"] == "agency_record"
    # a denial before the word is no complaint
    assert _old_incident("manure, no complaint")["farm"]["record_kind"] == "agency_record"


def test_a_suspected_material_stays_idems_record_listed_as_undecided():
    for material in ("Suspected hog manure", "POSSIBLE MANURE", "UNKNOWN MAY BE MANURE", "Animal waste?",
                     "Manure (suspected)"):
        r = _old_incident(material)
        assert r["farm"]["record_kind"] == "agency_record" and r["waterbody_text"] == "Example Creek", material
        assert r["raw"]["_record_kind_undecided"] == ("the Material Name gives the material as suspected and the log "
                                                      "does not say who suspects it")
        assert r["raw"]["record_kind_basis"].endswith(f'the Material Name gives the material as suspected: "{material}"')
    # an alleged row beside a suspected one is still no plain record of a spill: undecided, kept
    both = _old_incident("ALLEGED MANURE", "POSSIBLE MANURE")
    assert both["farm"]["record_kind"] == "agency_record" and both["raw"]["_record_kind_undecided"]
    # the log's own complaint entries stay complaints whatever the material says
    other = _old_incident("POSSIBLE MANURE", spill_type="Other")
    assert other["farm"]["record_kind"] == "complaint" and "_record_kind_undecided" not in other["raw"]


def test_the_run_counts_the_kinds_and_lists_the_undecided(good):
    out = good[1]
    kinds = out["meta"]["record_kinds"]
    assert kinds["agency_record"] + kinds["complaint"] == len(out["records"])
    assert kinds["complaint"] == out["meta"]["complaints"]
    assert "200808167" in out["meta"]["record_kind_undecided"]                  # "POSSIBLE HOG MANURE"


@pytest.mark.parametrize("material", ["MANURE NO  COMPLAINT", "Manure, not a complaint", "MANURE - NON-COMPLAINT",
                                      "Manure (not alleged)"])
def test_a_denied_allegation_or_complaint_is_no_complaint(material):
    r = _old_incident(material)
    assert r["farm"]["record_kind"] == "agency_record" and "_record_kind_undecided" not in r["raw"]
    assert _old_incident(material.replace("NO  ", "").replace("not a ", "").replace("NON-", "")
                         .replace("not ", ""))["farm"]["record_kind"] == "complaint"
