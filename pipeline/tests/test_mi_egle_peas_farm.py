"""The PEAS hotline's calls about manure and other livestock waste (ingest/mi_egle_peas_farm.py): farm waste complaints
from EGLE's workbook of the calls logged since 1987. fixtures/mi_egle_peas_farm/rows.json holds the "PEAS Data All"
sheet's header and 26 of its rows as the workbook of 2026-09-23 stores them (two staff e-mail addresses replaced by
addresses at example.org); peas.xlsx is the small workbook built from them by build_workbook. Run from pipeline/:
python -m pytest tests/test_mi_egle_peas_farm.py -q
"""
from __future__ import annotations

import copy
import json
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as S  # noqa: E402
from common import DATA_DIR  # noqa: E402
from ingest import mi_egle_peas_farm as M  # noqa: E402
from tests.test_status import NOW, H, TEST_RULES, iso, tmp_events, world  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "mi_egle_peas_farm"
DATA = json.loads((FIX / "rows.json").read_text(encoding="utf-8"))
AT = "2026-12-21T23:00:00Z"
LM = "Wed, 23 Sep 2026 19:45:10 GMT"
SELECTED = {"call_20000811_1124_90d574", "080-03_20030302", "954-04_20041218", "363-06_20060520", "Ambs4662_20120503",
            "20141104-110011_20141104", "20181120-090727_20181120", "23660_20200427", "25907_20210310",
            "26690_20210615", "29006_20240117", "34523_20250821", "36704_20260423", "38012_20260728",
            "38321_20260820", "38632_20260917"}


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


def build_workbook(path: Path, rows=None, header=None, sheets=("Sheet2", "PEAS Data All")) -> Path:
    """An xlsx with the given sheets (shared strings, numbers as numbers), as EGLE's workbook lays them out: a pivot
    sheet first, then the data."""
    header = DATA["header"] if header is None else header
    rows = DATA["rows"] if rows is None else rows
    strings: dict[str, int] = {}
    content = {"Sheet2": [["Count of Incident Number", "District"], ["2025", "65"]], "PEAS Data All": [header] + rows}
    parts = {f"xl/worksheets/sheet{i}.xml": _sheet_xml(content.get(name, [["x"]]), strings)
             for i, name in enumerate(sheets, 1)}
    ns = "http://schemas.openxmlformats.org"
    wb = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="{ns}/spreadsheetml/2006/main" '
          f'xmlns:r="{ns}/officeDocument/2006/relationships"><sheets>' +
          "".join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(sheets, 1)) +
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


def run(tmp_path, *extra, workbook=None, session=None, at=AT):
    args = ["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json")]
    if workbook:
        args += ["--workbook", str(workbook)]
    code = M.main(args + list(extra), session=session)
    return code, json.loads((tmp_path / "out.json").read_text())


@pytest.fixture
def good(tmp_path):
    code, out = run(tmp_path, workbook=FIX / "peas.xlsx")
    assert code == 0 and out["ok"] is True
    return {r["source_record_id"]: r for r in out["records"]}, out


def col(name: str) -> int:
    return DATA["header"].index(name)


def rows_without(*incidents) -> list[list]:
    return [r for r in DATA["rows"] if (r[col("Incident Number")] or "").strip() not in incidents]


# ---------------------------------------------------------------- reading and selection

def test_the_committed_workbook_is_built_from_the_saved_rows(tmp_path):
    built = build_workbook(tmp_path / "w.xlsx")
    a, sa = M.read_workbook(built)
    b, sb = M.read_workbook(FIX / "peas.xlsx")
    assert a == b and sa == sb


def test_the_workbook_is_read_and_its_rows_selected():
    kept, stats = M.read_workbook(FIX / "peas.xlsx")
    assert set(kept) == SELECTED
    assert stats["rows"] == 26 and stats["rows_from"] == 25 and stats["selected"] == 16
    assert stats["sheets"] == ["PEAS Data All", "Sheet2"] and stats["last_report_date"] == "2026-09-17"
    assert stats["left_out"] == {"before": "2000-01-01", "by_year": {"1987": 1}, "count": 1,
                                 "by_class": {"cafo_named": 3, "odor_or_air": 1, "milk": 1, "not_farm": 1}}
    assert stats["filled"]["Material Released"] == 26 and stats["merged_rows"] == 0
    assert kept["23660_20200427"]["_other_materials"] == ["motorfluids"]
    assert kept["25907_20210310"]["Material Released"] == "Liquid Pig Manure"      # the ends trimmed


# the five classes, both directions: the material texts the log holds for each class
@pytest.mark.parametrize("text,want", [
    # 1. farm release
    ("manure", "farm_release"), ("Manuer", "farm_release"), ("Liquid manure", "farm_release"),
    ("Cow manure", "farm_release"), ("Pig manure", "farm_release"), ("Hog manure", "farm_release"),
    ("Horse manure", "farm_release"), ("Chicken manure", "farm_release"), ("Turkey manure", "farm_release"),
    ("Dairy manure", "farm_release"), ("Animal waste/unknown volume", "farm_release"),
    ("livestock waste/        1,000,000 gallons", "farm_release"), ("cattle waste/      unknown", "farm_release"),
    ("Cow waste mixed with chemicals", "farm_release"), ("Barn flushings/unknown", "farm_release"),
    ("Milking parlor waste/unknown volume", "farm_release"), ("Run off from dairy farm", "farm_release"),
    ("Dairy farm waste", "farm_release"), ("Silage leachate", "farm_release"),
    ("Lagoon waste/unknown volume", "farm_release"), ("LAGOON WATER/400,000 GALLONS", "farm_release"),
    ("Sewage from cattle/unknown volume", "farm_release"), ("Farm sewage/6000+ gallons", "farm_release"),
    ("liquid manure/approx 50,000 gallons", "farm_release"), ("Milk and manure", "farm_release"),
    ("Hogs and hog waste", "farm_release"), ("Pig feces/2,000 gallons once a week", "farm_release"),
    ("Horse excrement", "farm_release"), ("Turkey droppings/   Semi truckload", "farm_release"),
    ("Chicken fecal matter; 10 truckloads.", "farm_release"), ("Pig slurry/thousands of gallons", "farm_release"),
    ("Cattle/horse contaminated water/unknown", "farm_release"), ("Toxic and manuere PN&K", "farm_release"),
    ("Manurer", "farm_release"), ("Manure gas, H2S", "farm_release"), ("Dairy cow  CAFO manure", "farm_release"),
    ("Manure being irrigated onto field and blowing", "farm_release"),
    ("MSU cesspool lagoon waste/unknown volume", "farm_release"),
    # the same kinds in the log's other spellings and words
    ("Turkey Maniure", "farm_release"), ("Pig manoure", "farm_release"), ("Cattle feces", "farm_release"),
    ("Cow Poop", "farm_release"), ("Chicken litter", "farm_release"), ("Waste from cows", "farm_release"),
    ("Leachate from silage", "farm_release"), ("alleged milk parlor waste", "farm_release"),
    ("Manure odor/5,000 gallons", "farm_release"), ("Manure spill, dead fish", "farm_release"),
    # 2. a feeding operation named with no material
    ("CAFOS", "cafo_named"), ("CAFO'S", "cafo_named"), ("reporting CAFO", "cafo_named"), ("CAFO report", "cafo_named"),
    ("CAFO sewage", "cafo_named"), ("CAFO/OVER 100 LBS. EMITTING", "cafo_named"),
    # 3. odor or air
    ("Manure odor", "odor_or_air"), ("Odor from hogs", "odor_or_air"), ("Pig odor", "odor_or_air"),
    ("Emission from manure", "odor_or_air"), ("Odor from lagoon", "odor_or_air"), ("Burning manure odor", "odor_or_air"),
    ("burning manure/unknown volume", "odor_or_air"), ("Ammonia release from manure", "odor_or_air"),
    ("Smells like manure/unknown volume", "odor_or_air"), ("Hog smell/4,000 hogs", "odor_or_air"),
    ("Odor and Cow feces", "odor_or_air"), ("Animal waste/unknown volume but strong odor", "odor_or_air"),
    ("CAFO emissions", "odor_or_air"), ("Odors from hog renderings in an open pit", "odor_or_air"),
    # 4. milk
    ("milk", "milk"), ("Raw milk", "milk"), ("milk/6000 gallons", "milk"), ("Diesel and milk", "milk"),
    ("Milk odor/200,000 gallons", "milk"), ("Spoiled milk odors", "milk"),
    # 5. not farm waste
    ("Septage", "not_farm"), ("Human feces", "not_farm"), ("Dog feces", "not_farm"), ("DOG MANURE/UNKNOWN AMOUNT", "not_farm"),
    ("Duck feces/unknown volume", "not_farm"), ("Odor from deer/elk feces", "not_farm"),
    ("Manure/human waste", "not_farm"), ("Human & Horse waste/ Unknown", "not_farm"),
    ("Human and animal waste/unknown volume", "not_farm"), ("Fish feces/clay/seaweed/muck/logs", "not_farm"),
    ("Overspray and drift from manure/biosolids", "not_farm"), ("Digester food/manure", "not_farm"),
    ("Cherry brine & lagoon/unknown volume", "not_farm"), ("Manure and apple pulp", "not_farm"),
    ("Septic or livestock waste", "not_farm"), ("Dead cows", "not_farm"), ("Animal carcasses", "not_farm"),
    ("Concrete slurry", "not_farm"), ("Animal feces", "not_farm"),
    ("Cows in stream", "not_farm"), ("Wastewater from lagoon", "not_farm"), ("Turkey blood", "not_farm"),
    # no farm word: in no class
    ("Diesel fuel", None), ("motorfluids", None), ("Milky substance", None), ("Milk of magnesia", "not_farm"),
    ("Raw sewage smell", None), ("Farm waste", None), ("Farm chemicals", None), ("Septic tank", None), (None, None),
])
def test_the_five_classes_in_both_directions(text, want):
    assert M.material_class(text) == want


@pytest.mark.parametrize("v,want", [("46282", "2026-09-17"), ("37682", "2003-03-02"), ("12/31/2005", "2005-12-31"),
                                    ("unknown", None), ("-", None), ("0.55694444444444446", None), ("", None),
                                    (None, None), ("10", None)])
def test_days(v, want):
    d = M.excel_day(v)
    assert (d.isoformat() if d else None) == want


@pytest.mark.parametrize("v,want", [("0.45277777777777778", (10, 52)), ("2.0833332964684814E-3", (0, 3)),
                                    ("5.0000000002910383E-2", (1, 12)), ("0.5", (12, 0)), ("0.99999", None),
                                    ("0", None), ("906", None), ("1", None), ("UNKNOWN", None), ("late morn", None),
                                    ("5:00pm", (17, 0)), ("12:15 a.m.", (0, 15)), ("17:00", (17, 0)), ("25:00", None),
                                    ("13:00pm", None), (None, None)])
def test_clocks(v, want):
    assert M.excel_clock(v) == want


def test_michigans_clock_and_its_changes():
    from datetime import date
    assert M.local_iso(date(2026, 7, 29), (9, 30)) == ("2026-07-29T09:30:00-04:00", "minute")
    assert M.local_iso(date(2026, 1, 22), None) == ("2026-01-22T00:00:00-05:00", "day")
    assert M.local_iso(date(2026, 3, 8), (2, 30))[0] == "2026-03-08T02:30:00-05:00"     # skipped: standard as typed
    assert M.local_iso(date(2026, 11, 1), (1, 30))[0] == "2026-11-01T01:30:00-04:00"    # repeated: the first
    assert M.local_iso(None, (1, 0)) == (None, None)


@pytest.mark.parametrize("text,want", [
    ("Liquid manure/5,000 gallons", ("5,000 gallons", 5000, "unknown")),
    ("Liquid manure/approx 50,000 gallons", ("approx 50,000 gallons", 50000, "estimated")),
    ("LIQUID MANURE/APPROXIMATELY 15,000 GALS.", ("APPROXIMATELY 15,000 GALS.", 15000, "estimated")),
    ("Liquid manure/      200,000 gallons", ("200,000 gallons", 200000, "unknown")),
    ("Manure/48,000 pounds", ("48,000 pounds", None, None)),
    ("cow manure/3,000-5,000 gallons", None), ("Liquid manure/thousands of gallons", None),
    ("Manure/unknown volume", None), ("Cow manure/50 semi loads", None), ("pig manure/on 80 acres", None),
    ("Liquid manure/3,500 gals. & diesel fuel/25 gals.", None), ("Farm sewage/6000+ gallons", None),
    ("Liquid manure (maximum 2000 gallons)", None), ("Manure/0 gallons", None), ("manure", None),
])
def test_quantities_only_where_the_text_after_the_slash_is_one_number_and_unit(text, want):
    q = M.quantity(text)
    if want is None:
        assert q == {}
    else:
        assert (q["quantity_as_written"], q.get("volume_gal"), q.get("estimate_flag")) == want


@pytest.mark.parametrize("text,want", [
    ("None", None), ("N/A", None), ("NONE", None), ("Unknown", None), ("NO", None), ("Yes", None), ("UNSURE", None),
    ("Possibly", None), ("NOT SURE.", None), ("-", None), ("--", None), ("/", None), ("N.A.", None),
    ("NOT APPLICABLE", None), ("not yet", None), ("none yet", None), ("unknown at this time", None),
    ("see remarks", None), ("Unkown", None), ("", None), (None, None),
    ("Bellamy Creek", "Bellamy Creek"), ("Possibly Huron River", "Possibly Huron River"),
    ("yes - Bear Creek", "yes - Bear Creek"), ("Storm Drain", "Storm Drain"), ("Martin Lake- Potential", "Martin Lake- Potential"),
    ("Unknown Leach Pond", "Unknown Leach Pond"), ("Land", "Land"),
])
def test_a_water_name_as_written_unless_it_names_no_water(text, want):
    assert M.water_name(text) == want


# ---------------------------------------------------------------- the records

def test_every_record_is_a_complaint_with_water_not_stated_and_no_point(good):
    recs, out = good
    assert set(recs) == SELECTED and out["meta"]["complaints"] == 16
    # the count of calls before 2000 under its public phrase; the bookkeeping beside it keeps its keys
    lo = out["meta"]["left_out"]
    assert "count" not in lo and lo["a call taken before 2000"] == sum(lo["by_year"].values())
    for rid, r in recs.items():
        assert r["event_id"] == f"mi-egle-peas-farm:{rid}" and r["event_type"] == "farm_release"
        assert r["status"] == "unknown" and r["ended_at"] is None
        assert r["farm"]["record_kind"] == "complaint" and r["farm"]["water_reached"] == "not stated"
        assert "reached_water" not in r["raw"] and "facility_as_written" not in r["farm"]
        assert r["lat"] is None and r["lon"] is None and r["discharger_id"] is None
        assert r["raw"]["time_zone"] == "America/Detroit" and "Michigan's clock" in r["raw"]["time_note"]
        assert r["raw"]["state"] == "MI" and r["authority"].startswith("Michigan Department of Environment")
        assert r["source_url"] == M.URL and r["raw"]["row"]["Material Released"] == r["material"]


def test_the_call_is_the_report_time_and_the_occurred_time_the_start(good):
    recs, _ = good
    r = recs["38321_20260820"]
    assert r["reported_at"] == "2026-08-20T11:38:00-04:00" and r["started_at"] == "2026-08-20T11:42:00-04:00"
    assert r["raw"]["started_basis"] == "occurred" and r["time_precision"] == "minute"
    r = recs["38632_20260917"]                         # no Occurred Date: no start
    assert r["started_at"] is None and "started_basis" not in r["raw"] and r["reported_at"] == "2026-09-17T10:52:00-04:00"
    assert r["time_precision"] == "minute" and r["parse_error"] is None
    r = recs["20181120-090727_20181120"]               # Time Stamp "906", Occurred Time "5:00pm"
    assert r["reported_at"] == "2018-11-20T00:00:00-05:00" and r["started_at"] == "2018-11-19T17:00:00-05:00"
    assert r["raw"]["row"]["Time Stamp"] == "906"
    r = recs["26690_20210615"]                         # Occurred Time "0": the day only
    assert r["started_at"] == "2021-06-01T00:00:00-04:00" and r["time_precision"] == "day"
    r = recs["Ambs4662_20120503"]                      # Occurred Date "unknown"
    assert r["started_at"] is None and r["reported_at"] == "2012-05-03T09:15:00-04:00"
    assert r["raw"]["incident_number"] == "(Ambs)  4662"
    r = recs["954-04_20041218"]                        # a call three minutes after midnight
    assert r["reported_at"] == "2004-12-18T00:03:00-05:00" and r["started_at"] == "2004-12-17T18:00:00-05:00"
    r = recs["call_20000811_1124_90d574"]                     # no incident number
    assert r["raw"]["incident_number"] is None and r["reported_at"] == "2000-08-11T11:24:00-04:00"


def test_water_names_material_quantity_animal_and_place(good):
    recs, _ = good
    assert recs["38321_20260820"]["waterbody_text"] is None                 # "Unsure"
    assert recs["38632_20260917"]["waterbody_text"] is None                 # "Unknown"
    assert recs["36704_20260423"]["waterbody_text"] == "Storm Drain"
    assert recs["34523_20250821"]["waterbody_text"] == "yes - Bear Creek"
    assert recs["29006_20240117"]["waterbody_text"] == "Possibly Huron River"
    assert recs["080-03_20030302"]["waterbody_text"] == "Toad Creek"
    r = recs["080-03_20030302"]
    assert r["material"] == "Liquid manure/approx 50,000 gallons" and r["volume_gal"] == 50000
    assert r["farm"]["quantity_as_written"] == "approx 50,000 gallons" and r["estimate_flag"] == "estimated"
    r = recs["363-06_20060520"]
    assert r["volume_gal"] == 400000 and r["volume_text"] == "400,000 GALLONS" and r["estimate_flag"] == "unknown"
    r = recs["954-04_20041218"]
    assert r["volume_gal"] is None and "quantity_as_written" not in r["farm"]
    assert r["farm"]["material_as_written"] == "Cow manure/Thousands & thousands of gallons"
    animals = {k: recs[k]["farm"]["animal"] for k in ("20141104-110011_20141104", "25907_20210310",
                                                      "Ambs4662_20120503", "38632_20260917", "38012_20260728")}
    assert animals == {"20141104-110011_20141104": "poultry", "25907_20210310": "swine",
                       "Ambs4662_20120503": "cattle", "38632_20260917": "horses", "38012_20260728": "not stated"}
    # call 38632 of Sep 17, 2026 ("Horse manure ", Saginaw): the live record said "not stated" for horse manure
    assert recs["38632_20260917"]["farm"]["animal_basis"] == 'the material: "Horse manure"'
    assert recs["25907_20210310"]["farm"]["animal_basis"] == 'the material: "Liquid Pig Manure"'
    r = recs["38012_20260728"]
    assert r["raw"]["county"] == "Sanilac County" and r["raw"]["municipality"] == "Sandusky City"
    assert r["raw"]["lead_division"] == "MDARD" and r["raw"]["row"]["Lead Division"] == "MDARD"
    assert recs["23660_20200427"]["raw"]["other_materials"] == ["motorfluids"]
    assert recs["36704_20260423"]["raw"]["related_incidents"] == "NRC#1460503"


def test_a_staff_address_in_the_fixture_is_a_dummy():
    text = (FIX / "rows.json").read_text(encoding="utf-8")
    assert "michigan.gov" not in text and "staff1@example.org" in text


# ---------------------------------------------------------------- failures keep the saved records

def _bad_workbooks(d: Path):
    (d / "not.xlsx").write_bytes(b"<html>Access denied</html>")
    yield "not a workbook", d / "not.xlsx"
    yield "no data sheet", build_workbook(d / "nosheet.xlsx", sheets=("Sheet2",))
    yield "other columns", build_workbook(d / "head.xlsx", header=DATA["header"][:-1] + ["EGLE Staff"])
    yield "no rows", build_workbook(d / "empty.xlsx", rows=[])
    yield "short", build_workbook(d / "short.xlsx", rows=DATA["rows"][:20])
    county = col("Incident County DD")
    blank = [r[:county] + [None] + r[county + 1:] for r in DATA["rows"]]
    yield "a column emptied", build_workbook(d / "blank.xlsx", rows=blank)
    rd = col("Report Date")
    old = [r[:rd] + ["46100"] + r[rd + 1:] if int(r[rd]) > 46100 else r for r in DATA["rows"]]
    yield "an older file", build_workbook(d / "old.xlsx", rows=old)


def test_a_failed_short_or_re_laid_out_workbook_keeps_the_saved_records(tmp_path, good):
    first, _ = good
    (tmp_path / "w").mkdir()
    for why, path in _bad_workbooks(tmp_path / "w"):
        code, out = run(tmp_path, workbook=path)
        assert code == 0, why
        assert out["ok"] is False and out["meta"]["workbook"]["note"] == "failed", why
        assert {r["source_record_id"] for r in out["records"]} == set(first), why
        state = json.loads((tmp_path / "state.json").read_text())
        assert set(state["rows"]) == SELECTED and not any(r.get("left_file_at") for r in state["rows"].values()), why
        assert state["workbook"]["last_failure"]["reason"], why
    code, out = run(tmp_path, workbook=FIX / "peas.xlsx")              # a good read clears the failure
    assert out["ok"] is True and "last_failure" not in json.loads((tmp_path / "state.json").read_text())["workbook"]


def test_a_file_a_few_rows_shorter_is_taken(tmp_path, good):
    rows = rows_without("38012")
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=rows), at="2027-01-20T12:00:00Z")
    assert out["ok"] is True and out["count"] == 16


def test_a_row_the_workbook_no_longer_holds_keeps_its_record(tmp_path, good):
    rows = rows_without("38012")
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=rows), at="2027-01-20T12:00:00Z")
    recs = {r["source_record_id"]: r for r in out["records"]}
    assert out["ok"] is True and set(recs) == SELECTED
    gone = recs["38012_20260728"]["raw"]
    assert gone["_not_in_file_since"] == "2027-01-20T12:00:00Z" and gone["no_longer_listed_since"] == "2027-01-20"
    assert gone["last_seen_in_file"] == AT[:10] and "no_longer_listed_since" not in recs["38632_20260917"]["raw"]
    assert out["meta"]["not_in_file"] == ["38012_20260728"]
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=rows), at="2027-02-20T12:00:00Z")
    recs = {r["source_record_id"]: r for r in out["records"]}          # a later read keeps the first day it was gone
    assert recs["38012_20260728"]["raw"]["no_longer_listed_since"] == "2027-01-20" and set(recs) == SELECTED
    code, out = run(tmp_path, workbook=FIX / "peas.xlsx", at="2027-03-20T12:00:00Z")   # back in the file
    recs = {r["source_record_id"]: r for r in out["records"]}
    assert "no_longer_listed_since" not in recs["38012_20260728"]["raw"] and out["meta"]["not_in_file"] == []


def test_a_second_run_neither_duplicates_nor_loses(tmp_path, good):
    code, out = run(tmp_path, workbook=FIX / "peas.xlsx", at="2026-12-22T23:00:00Z")
    assert out["count"] == 16 and len({r["event_id"] for r in out["records"]}) == 16


def test_a_saved_row_whose_material_is_no_longer_selected_is_withdrawn(tmp_path, good):
    mat = col("Material Released")
    rows = [r[:mat] + ["Milk"] + r[mat + 1:] if r[col("Incident Number")] == "38012" else r for r in DATA["rows"]]
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=rows), at="2027-01-20T12:00:00Z")
    recs = {r["source_record_id"] for r in out["records"]}
    assert out["ok"] is True and recs == SELECTED - {"38012_20260728"}
    assert out["meta"]["withdrawn"] == ["38012_20260728"] and out["meta"]["not_in_file"] == []
    assert "38012_20260728" not in json.loads((tmp_path / "state.json").read_text())["rows"]


def test_a_saved_row_a_rule_now_leaves_out_is_withdrawn_at_once(tmp_path, good):
    state = json.loads((tmp_path / "state.json").read_text())
    state["rows"]["38012_20260728"]["row"]["_materials"] = ["Manure odor"]
    (tmp_path / "state.json").write_text(json.dumps(state))
    srv = Server(b"")
    state["workbook"]["checked_at"] = "2026-12-21T23:00:00Z"
    (tmp_path / "state.json").write_text(json.dumps(state))
    code, out = run(tmp_path, session=srv, at="2026-12-21T23:30:00Z")    # not due: no read, no request
    assert srv.calls == []
    assert out["meta"]["requests"] == 0 and out["meta"]["withdrawn_now"] == 1
    assert "38012_20260728" not in {r["source_record_id"] for r in out["records"]}


def test_two_selected_rows_of_one_call_are_one_record(tmp_path):
    mat, inc = col("Material Released"), col("Incident Number")
    extra = next(r for r in DATA["rows"] if r[inc] == "38012")
    extra = extra[:mat] + ["Liquid manure/5,000 gallons"] + extra[mat + 1:]
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=DATA["rows"] + [extra]))
    r = {x["source_record_id"]: x for x in out["records"]}["38012_20260728"]
    assert out["count"] == 16 and out["meta"]["workbook_counts"]["merged_rows"] == 1
    assert r["material"] == "manure; Liquid manure/5,000 gallons" and r["raw"]["materials"] == ["manure",
                                                                                                "Liquid manure/5,000 gallons"]
    assert "quantity_as_written" not in r["farm"]                       # two materials: no one amount


def test_the_expanded_workbook_and_its_cells_and_rows_are_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "MAX_UNZIPPED", 1000)
    with pytest.raises(ValueError, match="expands to"):
        M.read_workbook(FIX / "peas.xlsx")
    monkeypatch.setattr(M, "MAX_UNZIPPED", 400_000_000)
    monkeypatch.setattr(M, "MAX_ROWS", 10)
    with pytest.raises(ValueError, match="rows"):
        M.read_workbook(FIX / "peas.xlsx")
    monkeypatch.setattr(M, "MAX_ROWS", 1_048_576)
    monkeypatch.setattr(M, "MAX_CELL", 20)
    with pytest.raises(ValueError, match="characters"):
        M.read_workbook(FIX / "peas.xlsx")
    monkeypatch.setattr(M, "MAX_CELL", 32_767)
    monkeypatch.setattr(M, "MAX_STRINGS", 5)
    with pytest.raises(ValueError, match="shared strings"):
        M.read_workbook(FIX / "peas.xlsx")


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
    """www.michigan.gov as the reader sees it: HEAD gives Last-Modified, GET the workbook."""

    def __init__(self, body: bytes, lm=LM, length=None):
        self.body, self.lm, self.length, self.calls, self.fail = body, lm, length, [], None

    def head(self, url, **kw):
        assert url == M.URL and kw["allow_redirects"] is False and "Mozilla" in kw["headers"]["User-Agent"]
        self.calls.append("HEAD")
        if self.fail == "head":
            import requests
            raise requests.ConnectionError("refused")
        return Answer(headers={"Last-Modified": self.lm, "ETag": "747a8851cf504a14b9689b1e245a2c1c",
                               "Content-Length": str(len(self.body))})

    def get(self, url, **kw):
        assert url == M.URL and kw["stream"] is True and kw["allow_redirects"] is False
        self.calls.append("GET")
        self.answer = Answer(headers={"Content-Length": str(self.length or len(self.body))}, body=self.body)
        return self.answer


@pytest.fixture(autouse=True)
def _no_pause_and_no_network(monkeypatch):
    monkeypatch.setattr(M, "PAUSE_S", 0)

    def refuse(*a, **kw):
        raise AssertionError("a test reached for the network")
    monkeypatch.setattr(M.requests, "head", refuse)
    monkeypatch.setattr(M.requests, "get", refuse)


def test_a_run_asks_once_a_day_and_downloads_only_a_new_posting(tmp_path):
    srv = Server((FIX / "peas.xlsx").read_bytes())
    code, out = run(tmp_path, session=srv)                               # no state: HEAD and the workbook
    assert srv.calls == ["HEAD", "GET"] and out["ok"] is True and out["meta"]["requests"] == 2
    assert out["meta"]["bytes"] == len(srv.body) and out["count"] == 16
    st = json.loads((tmp_path / "state.json").read_text())
    assert st["workbook"]["last_modified"] == LM and set(st["rows"]) == SELECTED
    assert all(set(r) <= {"row", "first_seen_at", "last_in_file_at", "left_file_at"} for r in st["rows"].values())
    srv.calls.clear()
    code, out = run(tmp_path, session=srv, at="2026-12-22T00:00:00Z")    # an hour on: no request
    assert srv.calls == [] and out["meta"]["requests"] == 0 and out["ok"] is True and out["count"] == 16
    code, out = run(tmp_path, session=srv, at="2026-12-22T20:00:00Z")    # a day on, unchanged: HEAD only
    assert srv.calls == ["HEAD"] and out["meta"]["requests"] == 1
    srv.calls.clear()
    srv.lm = "Mon, 18 Jan 2027 18:10:02 GMT"
    code, out = run(tmp_path, session=srv, at="2026-12-23T20:00:00Z")    # a new posting
    assert srv.calls == ["HEAD", "GET"] and out["meta"]["requests"] == 2
    assert json.loads((tmp_path / "state.json").read_text())["workbook"]["last_modified"] == srv.lm


def test_a_failed_check_or_download_keeps_the_records_and_waits_a_day(tmp_path):
    srv = Server((FIX / "peas.xlsx").read_bytes())
    run(tmp_path, session=srv)
    srv.calls.clear()
    srv.fail = "head"
    code, out = run(tmp_path, session=srv, at="2026-12-22T20:00:00Z")
    assert srv.calls == ["HEAD"] and out["ok"] is False and out["count"] == 16 and code == 0
    assert "refused" in out["error"] and "ConnectionError" in out["error"]
    srv.calls.clear()
    code, out = run(tmp_path, session=srv, at="2026-12-22T21:00:00Z")    # tried again after the interval
    assert srv.calls == [] and out["ok"] is False and out["count"] == 16  # the failure stays in the output
    assert "the check of" in out["error"] and out["meta"]["workbook"]["last_failure"]["at"] == "2026-12-22T20:00:00Z"
    srv.fail = None
    code, out = run(tmp_path, session=srv, at="2026-12-23T17:00:00Z")    # a good check clears it
    assert srv.calls == ["HEAD"] and out["ok"] is True
    srv.calls.clear()
    srv.fail, srv.lm, srv.length = None, "Mon, 18 Jan 2027 18:10:02 GMT", len(srv.body) + 100
    code, out = run(tmp_path, session=srv, at="2026-12-24T14:00:00Z")    # a body short of its stated length
    assert srv.calls == ["HEAD", "GET"] and out["ok"] is False and out["count"] == 16
    st = json.loads((tmp_path / "state.json").read_text())
    assert st["workbook"]["last_modified"] == LM                        # the failed posting is asked again


def test_the_size_limit_and_the_request_budget(tmp_path, monkeypatch):
    srv = Server((FIX / "peas.xlsx").read_bytes(), length=M.MAX_BYTES + 1)
    code, out = run(tmp_path, session=srv)
    assert code == 1 and out["ok"] is False and srv.answer.read == 0      # refused before the body is read
    monkeypatch.setattr(M, "MAX_BYTES", 1000)
    srv2 = Server((FIX / "peas.xlsx").read_bytes())
    (tmp_path / "x").mkdir()
    code, out = run(tmp_path / "x", session=srv2)
    assert out["ok"] is False and "limit" in out["error"]
    assert M.MAX_REQUESTS == 2
    c = M.Requests(M.MAX_REQUESTS)
    M.head_workbook(c, srv2)
    M.head_workbook(c, srv2)
    with pytest.raises(ValueError):
        M.head_workbook(c, srv2)
    assert srv2.calls.count("HEAD") == 3                     # the third was never sent: one from the run, two here


def test_a_redirect_or_a_page_in_place_of_the_workbook_is_a_failed_read(tmp_path):
    class Moved(Server):
        def head(self, url, **kw):
            self.calls.append("HEAD")
            return Answer(status=302, headers={"Location": "https://example.org/login"}, redirect=True)
    srv = Moved(b"")
    code, out = run(tmp_path, session=srv)
    assert srv.calls == ["HEAD"] and out["ok"] is False and code == 1
    srv = Server(b"<html>Access denied</html>")
    (tmp_path / "y").mkdir()
    code, out = run(tmp_path / "y", session=srv)
    assert srv.calls == ["HEAD", "GET"] and out["ok"] is False and "xlsx" in out["error"]


# ---------------------------------------------------------------- the status build

MI_OUTLINE = {"MI": __import__("shapely.geometry", fromlist=["box"]).box(-90.5, 41.6, -82.1, 48.4)}
REAL_RULES = json.loads((DATA_DIR / "rules.json").read_text(encoding="utf-8"))


def _build(records, monkeypatch):
    rules = copy.deepcopy(TEST_RULES)
    rules["yellow"]["by_event_type"]["farm_release"] = REAL_RULES["yellow"]["by_event_type"]["farm_release"]
    rules["farm"] = REAL_RULES["farm"]
    rules["live_states"] = ["MA", "MI"]          # the test waters' state and the records'
    monkeypatch.setattr(S, "_RULES", rules)
    w = world(tmp_events(records))
    return S.build(now=NOW, write=False, state_outlines=MI_OUTLINE, **w)


def test_status_a_call_is_listed_as_a_complaint_never_coloured_or_traced(good, monkeypatch):
    recs = good[0]
    evs = [{**recs[k], "reported_at": iso(NOW - 2 * H), "started_at": iso(NOW - 3 * H), "_fixture": False}
           for k in ("38321_20260820", "34523_20250821")]
    st, _ = _build(evs, monkeypatch)
    assert not any(n["event_id"].startswith("mi-egle-peas-farm:") for n in st["needs_reach"])
    for e in evs:
        pl = st["placements"][e["event_id"]]
        assert pl["unconfirmed_complaint"]["label"] == "complaint, not confirmed" and "reach" not in pl
    assert st["counts"]["unconfirmed_complaint"] == 2


# ---------------------------------------------------------------- registry, step list, law

def test_the_source_file_step_list_law_and_register_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    y = (root / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text()
    assert f'id: "{M.SOURCE_ID}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["MI"]' in y
    assert "as a complaint" in y and "some months old" in y and M.URL in y
    assert "mi_egle_peas_farm (the PEAS hotline's call log" in (root / "Makefile").read_text()
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    # the hotline reader first, beside the state's other farm readers (EGLE's discharge violations at feeding operations)
    assert law["MI"]["read_by_site"][0] == M.SOURCE_ID and law["MI"]["published"] == "complaints_only"
    reg = json.loads((root / "data" / "notice-channels" / "mi.json").read_text())["channels"]
    rows = [c for c in reg if M.SOURCE_ID in (c.get("sources") or [])]
    assert [c["id"] for c in rows] == ["mi-egle-peas-hotline-log"] and rows[0]["feed_source_id"] == M.SOURCE_ID
    assert "farm waste complaint" in rows[0]["note"]


# ---------------------------------------------------------------- cells that cannot be read, single cells lost

def _raw_workbook(path: Path, cells_xml: str, strings=("x",)) -> Path:
    """A workbook whose data sheet is the header row and one row of the cells given as XML."""
    ns = "http://schemas.openxmlformats.org"
    head = "".join(f'<c r="{_ref(j, 1)}" t="inlineStr"><is><t>{escape(h)}</t></is></c>'
                   for j, h in enumerate(DATA["header"]))
    sheet = (f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{ns}/spreadsheetml/2006/main"><sheetData>'
             f'<row r="1">{head}</row><row r="2">{cells_xml}</row></sheetData></worksheet>')
    wb = (f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{ns}/spreadsheetml/2006/main" '
          f'xmlns:r="{ns}/officeDocument/2006/relationships"><sheets><sheet name="PEAS Data All" sheetId="1" '
          'r:id="rId1"/></sheets></workbook>')
    rels = (f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{ns}/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{ns}/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>')
    sst = (f'<?xml version="1.0" encoding="UTF-8"?><sst xmlns="{ns}/spreadsheetml/2006/main">' +
           "".join(f"<si><t>{escape(s)}</t></si>" for s in strings) + "</sst>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", rels)
        z.writestr("xl/sharedStrings.xml", sst)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return path


@pytest.mark.parametrize("cells", [
    '<c r="A2" t="s"><v>PRIVATE_SENTINEL</v></c>',          # a shared-string index that is no number
    '<c r="A2" t="s"><v>99</v></c>',                        # an index past the strings
    '<c r="ZZZZZZZZ2"><v>1</v></c>',                        # a column past Excel's last (XFD)
    '<c r="2A"><v>1</v></c>',                               # a reference with no column letters
    '<c><v>1</v></c>',                                      # no reference at all
])
def test_a_cell_that_cannot_be_read_fails_the_read_in_the_readers_own_words(tmp_path, cells, good):
    path = _raw_workbook(tmp_path / "bad.xlsx", cells)
    with pytest.raises(ValueError) as e:
        M.read_workbook(path)
    assert "PRIVATE_SENTINEL" not in str(e.value) and "not read" in str(e.value)
    code, out = run(tmp_path, workbook=path)
    assert out["ok"] is False and "PRIVATE_SENTINEL" not in json.dumps(out) and out["count"] == 16


def test_a_saved_call_whose_material_cell_is_now_empty_keeps_its_record(tmp_path, good):
    mat = col("Material Released")
    rows = [r[:mat] + [None] + r[mat + 1:] if r[col("Incident Number")] == "38012" else r for r in DATA["rows"]]
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=rows), at="2027-01-20T12:00:00Z")
    recs = {r["source_record_id"]: r for r in out["records"]}
    assert out["ok"] is True and set(recs) == SELECTED and out["meta"]["withdrawn"] == []
    assert recs["38012_20260728"]["material"] == "manure"


def test_a_cell_emptied_in_a_later_read_keeps_the_saved_value_and_says_so(tmp_path, good):
    w = col("Name of Water Body Involved")
    rows = [r[:w] + [None] + r[w + 1:] if r[col("Incident Number")] == "080-03" else r for r in DATA["rows"]]
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=rows), at="2027-01-20T12:00:00Z")
    r = {x["source_record_id"]: x for x in out["records"]}["080-03_20030302"]
    assert r["waterbody_text"] == "Toad Creek"
    assert r["raw"]["cells_from_an_earlier_read"] == {"Name of Water Body Involved": "2026-12-21"}


def test_two_calls_with_no_incident_number_in_one_minute_are_two_records(tmp_path):
    inc, addr = col("Incident Number"), col("INCIDENT LOCATION STR ADDRESS")
    one = next(r for r in DATA["rows"] if r[inc] is None and r[col("Material Released")].startswith("Cow manure/50"))
    two = one[:addr] + ["100 Example Road"] + one[addr + 1:]
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=DATA["rows"] + [two]))
    calls = [r for r in out["records"] if r["source_record_id"].startswith("call_20000811_1124_")]
    assert len(calls) == 2 and {r["raw"]["address"] for r in calls} == {"Hoogstraat Rd.", "100 Example Road"}


@pytest.mark.parametrize("text,want", [
    ("Dairy-farm runoff", "farm_release"), ("Runoff from a dairy farm", "farm_release"),
    ("Dog and horse manure", "not_farm"), ("human/cow waste", "not_farm"),
    ("Cherry-brine lagoon water", "not_farm"), ("cherry brine lagoon water", "not_farm"),
])
def test_hyphens_and_joined_animals_in_the_class_rules(text, want):
    assert M.material_class(text) == want


def test_a_second_selected_row_of_a_call_gives_its_water_and_is_kept_whole(tmp_path):
    mat, inc, w = col("Material Released"), col("Incident Number"), col("Name of Water Body Involved")
    extra = next(r for r in DATA["rows"] if r[inc] == "38012")
    extra = extra[:mat] + ["Liquid manure"] + extra[mat + 1:]
    extra = extra[:w] + ["Example Creek"] + extra[w + 1:]
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=DATA["rows"] + [extra]))
    r = {x["source_record_id"]: x for x in out["records"]}["38012_20260728"]
    assert r["waterbody_text"] == "Example Creek"
    assert r["raw"]["other_rows"][0]["Name of Water Body Involved"] == "Example Creek"


def test_an_identical_repeated_row_keeps_the_quantity(tmp_path):
    inc = col("Incident Number")
    again = next(r for r in DATA["rows"] if r[inc] == "080-03")
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=DATA["rows"] + [list(again)]))
    r = {x["source_record_id"]: x for x in out["records"]}["080-03_20030302"]
    assert r["farm"]["quantity_as_written"] == "approx 50,000 gallons" and r["volume_gal"] == 50000
    assert r["material"] == "Liquid manure/approx 50,000 gallons"


def test_the_precision_is_the_coarser_of_the_two_times_and_each_is_in_raw(good):
    r = good[0]["20181120-090727_20181120"]
    assert r["time_precision"] == "day"
    assert r["raw"]["reported_precision"] == "day" and r["raw"]["started_precision"] == "minute"
    r = good[0]["38321_20260820"]
    assert r["time_precision"] == "minute" and r["raw"]["reported_precision"] == "minute"


@pytest.mark.parametrize("text,want", [("Manure/100 liters", "100 liters"), ("Manure/10 kg", "10 kg"),
                                       ("Manure/5 cubic feet", "5 cubic feet"), ("Manure/20 litres", "20 litres")])
def test_other_units_give_a_quantity_as_written_and_no_gallons(text, want):
    q = M.quantity(text)
    assert q["quantity_as_written"] == want and "volume_gal" not in q


@pytest.mark.parametrize("text,want", [
    ("Truck hit a deer and spilled manure", "farm_release"), ("Dog in the yard, manure in the ditch", "farm_release"),
    ("dog/horse/cow manure", "not_farm"), ("Dog, horse and cow manure", "not_farm"), ("deer/elk feces", "not_farm"),
])
def test_only_an_animal_joined_by_name_to_a_dog_or_a_person_leaves_a_row_out(text, want):
    assert M.material_class(text) == want


def test_column_xfd_is_read_and_xfe_is_not(tmp_path):
    ok = _raw_workbook(tmp_path / "xfd.xlsx", '<c r="XFD2" t="inlineStr"><is><t>x</t></is></c>')
    M.read_workbook(ok)
    bad = _raw_workbook(tmp_path / "xfe.xlsx", '<c r="XFE2" t="inlineStr"><is><t>x</t></is></c>')
    with pytest.raises(ValueError, match="no readable reference"):
        M.read_workbook(bad)


def _two_rows_of_38012(tmp_path, second_material="Cow manure/100 gallons", second_water="Example Creek"):
    mat, inc, w = col("Material Released"), col("Incident Number"), col("Name of Water Body Involved")
    base = next(r for r in DATA["rows"] if r[inc] == "38012")
    second = base[:mat] + [second_material] + base[mat + 1:]
    second = second[:w] + [second_water] + second[w + 1:]
    return base, second


def test_emptied_cells_of_every_row_of_a_call_keep_their_saved_values(tmp_path):
    mat, w = col("Material Released"), col("Name of Water Body Involved")
    base, second = _two_rows_of_38012(tmp_path)
    run(tmp_path, workbook=build_workbook(tmp_path / "a.xlsx", rows=DATA["rows"] + [second]))
    first_empty = base[:mat] + [None] + base[mat + 1:]
    second_empty = second[:w] + [None] + second[w + 1:]
    rows = [first_empty if r is not None and r[col("Incident Number")] == "38012" else r for r in DATA["rows"]]
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "b.xlsx", rows=rows + [second_empty]),
                    at="2027-01-20T12:00:00Z")
    r = {x["source_record_id"]: x for x in out["records"]}["38012_20260728"]
    assert r["material"] == "manure; Cow manure/100 gallons" and r["volume_gal"] is None
    assert r["waterbody_text"] == "Example Creek"
    assert r["raw"]["other_rows"][0]["Name of Water Body Involved"] == "Example Creek"
    assert r["raw"]["cells_from_an_earlier_read"] == {"Material Released": "2026-12-21",
                                                      "other_rows[0].Name of Water Body Involved": "2026-12-21"}


def test_a_row_repeated_after_a_second_row_is_kept_once(tmp_path):
    base, second = _two_rows_of_38012(tmp_path)
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=DATA["rows"] + [second, list(second)]))
    r = {x["source_record_id"]: x for x in out["records"]}["38012_20260728"]
    assert len(r["raw"]["other_rows"]) == 1 and out["meta"]["workbook_counts"]["repeated_rows"] == 1


def test_a_call_with_no_incident_number_whose_address_is_emptied_keeps_its_record(tmp_path, good):
    addr, inc = col("INCIDENT LOCATION STR ADDRESS"), col("Incident Number")
    rows = [r[:addr] + [None] + r[addr + 1:] if r[inc] is None and r[col("Material Released")].startswith("Cow manure/50")
            else r for r in DATA["rows"]]
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=rows), at="2027-01-20T12:00:00Z")
    recs = {x["source_record_id"]: x for x in out["records"]}
    assert set(recs) == SELECTED and out["meta"]["not_in_file"] == []
    r = recs["call_20000811_1124_90d574"]
    assert r["raw"]["address"] == "Hoogstraat Rd."
    assert r["raw"]["cells_from_an_earlier_read"] == {"INCIDENT LOCATION STR ADDRESS": "2026-12-21"}
