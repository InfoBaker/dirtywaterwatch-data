"""MPCA's incident records from the Feedlots program or with manure (ingest/mn_mpca_incidents.py): farm waste releases
from MPCA's incident workbook. fixtures/mn_mpca_incidents/rows.json holds the Incidents sheet's header and 21 of its
rows and the whole Metadata sheet as the workbook of 2026-12-18 stores them (dummy telephone number and e-mail address
in the Metadata sheet); incidents.xlsx is the small workbook built from them by build_workbook. Run from pipeline/:
python -m pytest tests/test_mn_mpca_incidents.py -q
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
from ingest import mn_mpca_incidents as M  # noqa: E402
from tests.test_status import NOW, H, TEST_RULES, iso, tmp_events, world  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "mn_mpca_incidents"
DATA = json.loads((FIX / "rows.json").read_text(encoding="utf-8"))
AT = "2026-12-21T23:00:00Z"
LM = "Fri, 18 Dec 2026 18:10:02 GMT"
SELECTED = {"51399", "54387", "199845", "199848", "199853", "200124", "200128", "207508", "208002", "208096", "209943",
            "213718", "215615", "222281", "226276", "259554", "259876"}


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


def build_workbook(path: Path, rows=None, header=None, metadata=None, sheets=("Incidents", "Metadata")) -> Path:
    """An xlsx with the given sheets (shared strings, numbers as numbers), as MPCA's workbook lays them out."""
    header = DATA["header"] if header is None else header
    rows = DATA["rows"] if rows is None else rows
    metadata = DATA["metadata"] if metadata is None else metadata
    strings: dict[str, int] = {}
    content = {"Incidents": [header] + rows, "Metadata": metadata}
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
    code, out = run(tmp_path, workbook=FIX / "incidents.xlsx")
    assert code == 0 and out["ok"] is True
    return {r["source_record_id"]: r for r in out["records"]}, out


# ---------------------------------------------------------------- reading and selection

def test_the_committed_workbook_is_built_from_the_saved_rows(tmp_path):
    built = build_workbook(tmp_path / "w.xlsx")
    a, sa = M.read_workbook(built)
    b, sb = M.read_workbook(FIX / "incidents.xlsx")
    assert a == b and sa == sb


def test_the_workbook_is_read_and_its_rows_selected():
    kept, stats = M.read_workbook(FIX / "incidents.xlsx")
    assert set(kept) == SELECTED
    assert stats["rows"] == 21 and stats["selected"] == 17 and stats["sheets"] == ["Incidents", "Metadata"]
    assert stats["selected_by"] == {"substance": 4, "program and substance": 1, "program": 12}
    assert stats["left_out"] == {"before": "2000-01-01", "by_year": {"1990": 1}, "count": 1,
                                 "feedlots_milk_or_whey": 0, "milk_or_whey_other": 1, "air_release_only": 1}
    assert stats["dataset_date"] == "2026-12-18" and M.POINT_CAUTION in stats["definitions"]["Latitude"]
    assert set(stats["definitions"]) == set(M.NEEDED_COLUMNS) and stats["filled"]["Latitude"] == 7
    assert "206644" not in kept and "207588" not in kept and "14280" not in kept     # diesel, milk, 1990
    assert kept["259876"]["Location"] == "80314 340th st"                               # _x000D_ read as a line break


@pytest.mark.parametrize("program,subs,want", [
    ("Feedlots", None, "program"),
    ("Feedlots", "5 gallons Manure", "program and substance"),
    ("Emergency Response", "50 gallons Diesel Fuel; 5000 gallons Manure", "substance"),
    ("Wastewater", "unknown units Manure", "substance"),
    ("Feedlots", "560 gallons Milk", None),
    ("Feedlots", "13 gallons Whey", None),
    ("Emergency Response", "560 gallons Milk", None),
    ("Emergency Response", "40 gallons Diesel Fuel", None),
    ("Emergency Response", "100 gallons Manurex", None),
])
def test_selection_in_both_directions(program, subs, want):
    assert M.selection({"Program": program, "Substances": subs}) == want


def test_cells_and_days():
    assert M.cell_text("80314 340th st_x000D_\n") == "80314 340th st"
    assert M.cell_text("SECTION 3_x000D_\nMN_x000D_\n") == "SECTION 3\nMN"
    assert M.excel_day("46340") == "2026-11-14" and M.excel_day("42375.885416666701") == "2016-01-06"
    assert M.excel_day("12/31/1899") == "1899-12-31" and M.excel_day(None) is None and M.excel_day("x") is None


# ---------------------------------------------------------------- the records

def test_every_record_is_a_farm_release_with_water_not_stated(good):
    recs, out = good
    assert set(recs) == SELECTED and out["meta"]["requests"] == 0
    for r in recs.values():
        assert r["event_type"] == "farm_release" and r["status"] == "unknown" and r["ended_at"] is None
        assert r["farm"]["water_reached"] == "not stated" and "reached_water" not in r["raw"]
        assert r["waterbody_text"] is None and r["reported_at"] is None
        assert r["authority"] == M.AUTHORITY and r["source_url"] == M.URL
        assert r["raw"]["state"] == "MN" and r["raw"]["started_basis"] == "incident"
        assert r["raw"]["row"]["Lead_Investigator"]                                     # staff stay as given


def test_the_incident_date_is_the_start_at_day_precision(good):
    r = good[0]["259876"]
    assert r["started_at"] == "2026-11-14T00:00:00-06:00" and r["time_precision"] == "day"
    assert r["raw"]["incident_date"] == "2026-11-14" and r["raw"]["row"]["Incident_Date"] == "46340"
    assert r["raw"]["row"]["Incident_Status"] == "Closed or Completed"
    assert r["raw"]["county"] == "Watonwan County" and r["raw"]["municipality"] == "Madelia"


def test_complaints_and_agency_records(good):
    recs = good[0]
    assert recs["226276"]["farm"]["record_kind"] == "complaint"                        # "Complaint, Odor"
    assert recs["209943"]["farm"]["record_kind"] == "agency_record"                    # Complaint, Fish Kill, Spill
    assert recs["259876"]["farm"]["record_kind"] == "agency_record"
    assert M.record_kind("Complaint") == "complaint" and M.record_kind("Complaint, Railroad - Trespasser") == \
        "agency_record"
    assert good[1]["meta"]["complaints"] == 1


def test_a_fish_kill_sets_the_flag_and_nothing_else(good):
    recs = good[0]
    for rid in ("199845", "199848", "199853", "209943"):
        assert recs[rid]["farm"]["fish_kill"] is True and recs[rid]["farm"]["water_reached"] == "not stated"
    assert "fish_kill" not in recs["259876"]["farm"]


def test_substances_quantity_operation_and_animal(good):
    recs = good[0]
    r = recs["222281"]
    assert r["material"] == "50 gallons Diesel Fuel; 5000 gallons Manure" == r["farm"]["material_as_written"]
    assert r["farm"]["quantity_as_written"] == "5000 gallons" and r["volume_gal"] == 5000
    assert r["volume_text"] == "5,000 gallons" and r["farm"]["facility_as_written"] == "Herber Transfer - County Road"
    assert "quantity_as_written" not in recs["208096"]["farm"] and recs["208096"]["volume_gal"] is None
    assert recs["208096"]["material"] == "60 1000 gallons Manure"                       # a count of 1000-gallon units
    assert recs["215615"]["farm"]["quantity_as_written"] == "50000 pounds" and recs["215615"]["volume_gal"] is None
    for rid in ("51399", "54387", "259876"):                    # "0 unknown units", "0 gallons", blank
        assert "quantity_as_written" not in recs[rid]["farm"] and recs[rid]["volume_gal"] is None
    assert "material_as_written" not in recs["259876"]["farm"] and recs["259876"]["material"] is None
    t = recs["259554"]["farm"]
    assert t["animal"] == "swine" and t["animal_basis"] == 'the source\'s name: "Taffe Pork, LLC"'
    assert t["facility_as_written"] == "Taffe Pork, LLC"
    assert recs["259876"]["farm"]["animal"] == "not stated" and "animal_basis" not in recs["259876"]["farm"]


def test_an_address_matched_point_is_kept_in_raw_and_not_used(good):
    recs = good[0]
    r = recs["259554"]
    assert r["lat"] is None and r["lon"] is None and r["coord_source"] is None
    assert r["raw"]["source_point"] == {"lat": 45.41204509, "lon": -96.16074295,
                                        "coord_method": "Address Matching House Number"}
    assert "might be the company headquarters" in r["raw"]["_coords_not_used"]
    assert recs["222281"]["lat"] is None and recs["222281"]["raw"]["source_point"]
    d = recs["209943"]                                           # digitized: the incident's point as given
    assert d["lat"] is not None and d["coord_source"] == "source" and "source_point" not in d["raw"]
    assert d["raw"]["coord_method"].startswith("Digitized")
    assert M.POINT_CAUTION in d["raw"]["point_basis"] and M.POINT_DEFINITION in d["raw"]["point_basis"]
    assert recs["213718"]["lat"] is not None and recs["213718"]["raw"]["coord_method"].startswith("GPS")
    assert recs["259876"]["lat"] is None and "point_basis" not in recs["259876"]["raw"]


# ---------------------------------------------------------------- duplicates

def test_linked_incidents_are_the_lowest_ids_duplicates(good):
    recs, out = good
    assert recs["199845"]["duplicate_of"] is None
    for rid in ("199848", "199853"):                              # the three-way link
        assert recs[rid]["duplicate_of"] == "mn-mpca-incidents-farm:199845"
        assert "incident 199845" in recs[rid]["raw"]["duplicate_basis"]
    assert recs["200128"]["duplicate_of"] == "mn-mpca-incidents-farm:200124" and recs["200124"]["duplicate_of"] is None
    assert recs["208002"]["duplicate_of"] is None                 # its link, 208013, is not selected
    assert out["meta"]["duplicates"] == 3 and out["meta"]["groups_by_size"] == {"3": 1, "2": 1}


def test_a_chain_of_links_is_one_group_shown_as_its_lowest_id():
    rows = {"30": {"row": {"Linked_Incidents": "20"}}, "20": {"row": {"Linked_Incidents": "30, 10"}},
            "10": {"row": {"Linked_Incidents": None}}, "40": {"row": {"Linked_Incidents": "99"}}}
    assert M.duplicate_groups(rows) == {"20": "10", "30": "10"}


# ---------------------------------------------------------------- failed, short and re-laid-out reads

def _bad_workbooks(tmp_path):
    rows = DATA["rows"]
    swapped = DATA["header"][:2] + [DATA["header"][3], DATA["header"][2]] + DATA["header"][4:]
    yield "no Metadata sheet", build_workbook(tmp_path / "a.xlsx", sheets=("Incidents",))
    yield "re-laid-out header", build_workbook(tmp_path / "b.xlsx", header=swapped)
    yield "short", build_workbook(tmp_path / "c.xlsx", rows=rows[: len(rows) // 2])
    yield "header only", build_workbook(tmp_path / "d.xlsx", rows=[])
    (tmp_path / "e.xlsx").write_bytes(b"<html>Service unavailable</html>")
    yield "not a workbook", tmp_path / "e.xlsx"
    whole = (FIX / "incidents.xlsx").read_bytes()
    (tmp_path / "f.xlsx").write_bytes(whole[: len(whole) // 2])
    yield "cut short", tmp_path / "f.xlsx"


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
    code, out = run(tmp_path, workbook=FIX / "incidents.xlsx")              # a good read clears the failure
    assert out["ok"] is True and "last_failure" not in json.loads((tmp_path / "state.json").read_text())["workbook"]


def test_a_row_the_workbook_no_longer_holds_keeps_its_record(tmp_path, good):
    rows = [r for r in DATA["rows"] if r[0] != "259876"]
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=rows), at="2027-01-20T12:00:00Z")
    recs = {r["source_record_id"]: r for r in out["records"]}
    assert out["ok"] is True and set(recs) == SELECTED
    assert recs["259876"]["raw"]["_not_in_file_since"] == "2027-01-20T12:00:00Z"
    assert recs["259876"]["raw"]["no_longer_listed_since"] == "2027-01-20"
    assert recs["259876"]["raw"]["last_seen_in_file"] == AT[:10]
    assert "no_longer_listed_since" not in recs["259554"]["raw"]
    assert out["meta"]["not_in_file"] == ["259876"]
    state = json.loads((tmp_path / "state.json").read_text())
    assert "259876" in state["rows"] and state["rows"]["259876"]["row"]["Source_name"] == "Pipe Dream Farms"
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "w.xlsx", rows=rows), at="2027-02-20T12:00:00Z")
    recs = {r["source_record_id"]: r for r in out["records"]}          # a later read keeps the first day it was gone
    assert recs["259876"]["raw"]["no_longer_listed_since"] == "2027-01-20" and set(recs) == SELECTED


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
    """MPCA's file server as the reader sees it: HEAD gives Last-Modified, GET the workbook."""

    def __init__(self, body: bytes, lm=LM, length=None):
        self.body, self.lm, self.length, self.calls, self.fail = body, lm, length, [], None

    def head(self, url, **kw):
        assert url == M.URL and kw["allow_redirects"] is False
        self.calls.append("HEAD")
        if self.fail == "head":
            import requests
            raise requests.ConnectionError("refused")
        return Answer(headers={"Last-Modified": self.lm, "ETag": '"6b2576fa-d7e4f6"',
                               "Content-Length": str(len(self.body))})

    def get(self, url, **kw):
        assert url == M.URL and kw["stream"] is True and kw["allow_redirects"] is False
        self.calls.append("GET")
        self.answer = Answer(headers={"Content-Length": str(self.length or len(self.body))}, body=self.body)
        return self.answer


@pytest.fixture(autouse=True)
def _no_pause(monkeypatch):
    monkeypatch.setattr(M, "PAUSE_S", 0)


def test_a_run_asks_once_a_day_and_downloads_only_a_new_posting(tmp_path):
    srv = Server((FIX / "incidents.xlsx").read_bytes())
    code, out = run(tmp_path, session=srv)                               # no state: HEAD and the workbook
    assert srv.calls == ["HEAD", "GET"] and out["ok"] is True and out["meta"]["requests"] == 2
    assert out["meta"]["bytes"] == len(srv.body) and out["count"] == 17
    st = json.loads((tmp_path / "state.json").read_text())
    assert st["workbook"]["last_modified"] == LM and set(st["rows"]) == SELECTED
    assert all(set(r) <= {"row", "first_seen_at", "last_in_file_at", "left_file_at", "latitude_definition"} for r in st["rows"].values())
    srv.calls.clear()
    code, out = run(tmp_path, session=srv, at="2026-12-22T00:00:00Z")    # an hour on: no request
    assert srv.calls == [] and out["meta"]["requests"] == 0 and out["ok"] is True and out["count"] == 17
    code, out = run(tmp_path, session=srv, at="2026-12-22T20:00:00Z")    # a day on, unchanged: HEAD only
    assert srv.calls == ["HEAD"] and out["meta"]["requests"] == 1
    srv.calls.clear()
    srv.lm = "Mon, 18 Jan 2027 18:10:02 GMT"
    code, out = run(tmp_path, session=srv, at="2026-12-23T20:00:00Z")    # a new posting
    assert srv.calls == ["HEAD", "GET"] and out["meta"]["requests"] == 2
    assert json.loads((tmp_path / "state.json").read_text())["workbook"]["last_modified"] == srv.lm


def test_a_failed_check_or_download_keeps_the_records_and_waits_a_day(tmp_path):
    srv = Server((FIX / "incidents.xlsx").read_bytes())
    run(tmp_path, session=srv)
    srv.calls.clear()
    srv.fail = "head"
    code, out = run(tmp_path, session=srv, at="2026-12-22T20:00:00Z")
    assert srv.calls == ["HEAD"] and out["ok"] is False and out["count"] == 17 and code == 0
    srv.calls.clear()
    code, out = run(tmp_path, session=srv, at="2026-12-22T21:00:00Z")    # tried again after the interval
    assert srv.calls == [] and out["ok"] is False and out["count"] == 17  # the failure stays in the output
    assert "the check of" in out["error"] and out["meta"]["workbook"]["last_failure"]["at"] == "2026-12-22T20:00:00Z"
    srv.fail = None
    code, out = run(tmp_path, session=srv, at="2026-12-23T17:00:00Z")    # a good check clears it
    assert srv.calls == ["HEAD"] and out["ok"] is True
    srv.calls.clear()
    srv.fail, srv.lm, srv.length = None, "Mon, 18 Jan 2027 18:10:02 GMT", len(srv.body) + 100
    code, out = run(tmp_path, session=srv, at="2026-12-24T14:00:00Z")    # a body short of its stated length
    assert srv.calls == ["HEAD", "GET"] and out["ok"] is False and out["count"] == 17
    st = json.loads((tmp_path / "state.json").read_text())
    assert st["workbook"]["last_modified"] == LM                        # the failed posting is asked again


def test_the_size_limit_and_the_request_budget(tmp_path, monkeypatch):
    srv = Server((FIX / "incidents.xlsx").read_bytes(), length=M.MAX_BYTES + 1)
    code, out = run(tmp_path, session=srv)
    assert code == 1 and out["ok"] is False and srv.answer.read == 0      # refused before the body is read
    monkeypatch.setattr(M, "MAX_BYTES", 1000)
    srv2 = Server((FIX / "incidents.xlsx").read_bytes())
    (tmp_path / "x").mkdir()
    code, out = run(tmp_path / "x", session=srv2)
    assert out["ok"] is False and "limit" in out["error"]
    assert M.MAX_REQUESTS == 2
    c = M.Requests(M.MAX_REQUESTS)
    M.head_workbook(c, srv2)
    M.head_workbook(c, srv2)
    with pytest.raises(ValueError):
        M.head_workbook(c, srv2)
    assert srv2.calls.count("HEAD") == 3                     # the third was never sent: two from the run, two here
    assert not list(tmp_path.glob("**/mn-mpca-*.xlsx"))


def test_a_redirect_is_a_failed_read(tmp_path):
    class Moved(Server):
        def head(self, url, **kw):
            self.calls.append("HEAD")
            return Answer(status=302, headers={"Location": "https://example.org/login"}, redirect=True)
    srv = Moved(b"")
    code, out = run(tmp_path, session=srv)
    assert srv.calls == ["HEAD"] and out["ok"] is False and code == 1


# ---------------------------------------------------------------- the status build

MN_OUTLINE = {"MN": __import__("shapely.geometry", fromlist=["box"]).box(-97.3, 43.4, -89.4, 49.4)}


def _recent(r: dict, rid: str) -> dict:
    """A record of the reader dated two hours before the test clock (a trace is queued only for a recent report)."""
    return {**r, "event_id": f"mn-mpca-incidents-farm:{rid}", "started_at": iso(NOW - 2 * H), "_fixture": False}


REAL_RULES = json.loads((DATA_DIR / "rules.json").read_text(encoding="utf-8"))


def _build(records, monkeypatch):
    rules = copy.deepcopy(TEST_RULES)
    rules["yellow"]["by_event_type"]["farm_release"] = REAL_RULES["yellow"]["by_event_type"]["farm_release"]
    rules["farm"] = REAL_RULES["farm"]
    rules["live_states"] = ["MA", "MN"]          # the test waters' state and the records'
    monkeypatch.setattr(S, "_RULES", rules)
    w = world(tmp_events(records))
    return S.build(now=NOW, write=False, state_outlines=MN_OUTLINE, **w)


def test_status_an_address_point_is_never_traced_a_digitized_one_is_and_a_complaint_never(good, monkeypatch):
    recs = good[0]
    saved = {"row": {**{h: None for h in M.HEADER}, **{k: v for k, v in recs["226276"]["raw"]["row"].items()},
                     "Latitude": "44.06", "Longitude": "-93.23", "Coord_method": "Digitized - MPCA internal map"}}
    complaint_pt = M.make_record("226276", saved, None, {}, AT)
    assert complaint_pt["lat"] == 44.06 and complaint_pt["farm"]["record_kind"] == "complaint"
    addr, dig, plain = (_recent(recs[k], k) for k in ("259554", "209943", "259876"))
    st, _ = _build([addr, dig, plain, _recent(complaint_pt, "226276")], monkeypatch)
    q = {n["event_id"]: n for n in st["needs_reach"]}
    assert set(q) == {dig["event_id"]} and q[dig["event_id"]]["basis"] == S.POINT_TRACE_NEAR
    for e in (addr, plain):
        pl = st["placements"][e["event_id"]]
        assert pl["water_slugs"] == [] and "reach" not in pl and "unconfirmed_complaint" not in pl
    pl = st["placements"]["mn-mpca-incidents-farm:226276"]
    assert pl["unconfirmed_complaint"]["label"] == "complaint, not confirmed" and "reach" not in pl
    assert st["counts"]["unconfirmed_complaint"] == 1


def test_status_a_linked_incident_is_the_records_duplicate(good, monkeypatch):
    recs = good[0]
    group = [_recent(recs[k], k) for k in ("199845", "199848", "199853")]
    for e in group[1:]:
        e["duplicate_of"] = "mn-mpca-incidents-farm:199845"
    st, _ = _build(group, monkeypatch)
    for e in group[1:]:
        assert st["placements"][e["event_id"]]["duplicate_of"] == "mn-mpca-incidents-farm:199845"
    q = {n["event_id"] for n in st["needs_reach"]}
    assert "mn-mpca-incidents-farm:199848" not in q and "mn-mpca-incidents-farm:199853" not in q


# ---------------------------------------------------------------- registry, step list, law

def test_the_source_file_step_list_law_and_register_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    y = (root / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text()
    assert f'id: "{M.SOURCE_ID}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["MN"]' in y
    assert "mn_mpca_incidents (MPCA's incident records" in (root / "Makefile").read_text()
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert law["MN"]["read_by_site"] == [M.SOURCE_ID]
    reg = json.loads((root / "data" / "notice-channels" / "mn.json").read_text())["channels"]
    assert [c["id"] for c in reg if M.SOURCE_ID in (c.get("sources") or [])] == ["mn-mpca-incidents-workbook"]


def test_the_source_file_and_register_state_the_exclusions_as_the_metadata_sheet_does():
    root = Path(__file__).resolve().parents[2]
    y = (root / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text()
    reg = json.loads((root / "data" / "notice-channels" / "mn.json").read_text())["channels"]
    note = next(c["note"] for c in reg if c["id"] == "mn-mpca-incidents-workbook")
    excluded = next(r[1] for r in DATA["metadata"] if r and r[0] == "Excluded data")
    assert "may be classified as not public data" in excluded and "complainant" in excluded
    for text in (y, note):
        assert "may be classified as not public data" in text and "whistleblower" in text and "complainant" in text
        assert "until the case closes" not in text and "fill in late" not in text


# ---------------------------------------------------------------- the workbook's own checks

def _meta_with(name: str, text: str | None) -> list:
    """The Metadata sheet with the definition of `name` replaced (None: its row left out)."""
    out = []
    for r in DATA["metadata"]:
        if r and r[0] == name:
            if text is None:
                continue
            r = [r[0], text] + r[2:]
        out.append(r)
    return out


def test_rows_that_lost_populated_columns_are_a_failed_read(tmp_path, good):
    first, _ = good
    cut = [r[:18] for r in DATA["rows"]]                       # the header kept, the cells after Source_list gone
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "cut.xlsx", rows=cut))
    assert out["ok"] is False and "Source_name" in out["error"]
    recs = {r["source_record_id"]: r for r in out["records"]}
    assert recs["259554"]["farm"]["facility_as_written"] == "Taffe Pork, LLC" and recs["209943"]["lat"] is not None
    st = json.loads((tmp_path / "state.json").read_text())
    assert st["rows"]["209943"]["row"]["Latitude"] and st["workbook"]["last_failure"]
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    code, out = run(fresh, workbook=build_workbook(fresh / "cut.xlsx", rows=cut))   # no earlier read: a column empty
    assert code == 1 and out["ok"] is False and "Latitude" in out["error"]


def test_the_metadata_sheet_is_read_each_time(tmp_path, good):
    empty = build_workbook(tmp_path / "e.xlsx", metadata=[["About this dataset"]])
    code, out = run(tmp_path, workbook=empty)
    assert out["ok"] is False and "Metadata" in out["error"]
    gone = build_workbook(tmp_path / "g.xlsx", metadata=_meta_with("Latitude", None))
    code, out = run(tmp_path, workbook=gone)
    assert out["ok"] is False and "Latitude" in out["error"]
    new = "Point now means reporting office."
    changed = build_workbook(tmp_path / "c.xlsx", metadata=_meta_with("Latitude", new))
    code, out = run(tmp_path, workbook=changed, at="2027-01-20T12:00:00Z")
    assert out["ok"] is True and out["meta"]["metadata_changed"] == ["Latitude"]
    d = {r["source_record_id"]: r for r in out["records"]}["209943"]
    assert new in d["raw"]["point_basis"] and "headquarters" not in d["raw"]["point_basis"]
    a = {r["source_record_id"]: r for r in out["records"]}["259554"]
    assert new in a["raw"]["_coords_not_used"] and "headquarters" not in a["raw"]["_coords_not_used"]


def test_the_expanded_workbook_is_bounded(tmp_path, monkeypatch):
    big = [list(r) for r in DATA["rows"]]
    big[-1][5] = "x" * 2_000_000                                # a two-million-character Location
    with pytest.raises(ValueError, match="cell"):
        M.read_workbook(build_workbook(tmp_path / "big.xlsx", rows=big))
    for name, value, words in (("MAX_UNZIPPED", 10_000, "expands"), ("MAX_STRINGS", 50, "strings"),
                               ("MAX_ROWS", 10, "rows")):
        with monkeypatch.context() as m:
            m.setattr(M, name, value)
            with pytest.raises(ValueError, match=words):
                M.read_workbook(FIX / "incidents.xlsx")
    M.read_workbook(FIX / "incidents.xlsx")                     # within every limit


@pytest.mark.parametrize("subs,want", [
    ("1 gallon Manure", {"quantity_as_written": "1 gallon", "volume_gal": 1.0, "volume_text": "1 gallon"}),
    ("1,500 gallons Manure", {"quantity_as_written": "1,500 gallons", "volume_gal": 1500.0,
                              "volume_text": "1,500 gallons"}),
    ("0.001 gallons Manure", {"quantity_as_written": "0.001 gallons", "volume_gal": 0.001,
                              "volume_text": "0.001 gallons"}),
    ("2.50 gallons Manure", {"quantity_as_written": "2.50 gallons", "volume_gal": 2.5, "volume_text": "2.50 gallons"}),
    ("1 ton Manure", {"quantity_as_written": "1 ton"}),
    ("60 1000 gallons Manure", {}),
    ("1,50 gallons Manure", {}),
    ("0 gallons Manure", {}),
])
def test_quantities_as_written(subs, want):
    assert M.quantity(subs) == want


def test_an_air_release_is_left_out_and_counted(good):
    recs, out = good
    assert "213100" not in recs and out["meta"]["left_out"]["an air incident"] == 1
    lo = out["meta"]["left_out"]
    assert "count" not in lo and lo["an incident dated before 2000"] == sum(lo["by_year"].values())
    assert {"milk or whey in the feedlot program", "milk or whey outside the feedlot program"} <= set(lo)
    assert M.air_release_only("Air Release - Unspecified, Complaint") and M.air_release_only("Air Release - Malfunction")
    assert not M.air_release_only("Air Release - Unspecified, Spill or Release")
    assert not M.air_release_only("Complaint, Odor") and not M.air_release_only("Spill or Release")


def test_saved_rows_measure_the_columns_when_no_earlier_measure_was_kept(tmp_path, good):
    st = json.loads((tmp_path / "state.json").read_text())
    st["workbook"]["stats"].pop("filled")                       # state saved before the measure was kept
    (tmp_path / "state.json").write_text(json.dumps(st))
    rows = [list(r) for r in DATA["rows"]]
    keep = next(i for i, r in enumerate(rows) if len(r) > 18 and r[18])
    for i, r in enumerate(rows):
        if i != keep and len(r) > 18:
            r[18] = None                                        # one Source_name left in the file
    code, out = run(tmp_path, workbook=build_workbook(tmp_path / "one.xlsx", rows=rows), at="2027-01-20T12:00:00Z")
    assert out["ok"] is False and "Source_name" in out["error"]
    st = json.loads((tmp_path / "state.json").read_text())
    assert st["rows"]["259554"]["row"]["Source_name"] == "Taffe Pork, LLC"


def test_the_row_limit_counts_every_physical_row_of_both_sheets(tmp_path, monkeypatch):
    blank = build_workbook(tmp_path / "blank.xlsx", rows=[list(r) for r in DATA["rows"]] + [[]] * 10)
    monkeypatch.setattr(M, "MAX_ROWS", 25)                      # 22 rows with cells, 32 in all
    with pytest.raises(ValueError, match="rows"):
        M.read_workbook(blank)
    monkeypatch.setattr(M, "MAX_ROWS", 30)                      # the Incidents sheet fits, the Metadata sheet does not
    assert len(DATA["metadata"]) > 30
    with pytest.raises(ValueError, match="rows"):
        M.read_workbook(FIX / "incidents.xlsx")


def test_a_saved_row_a_rule_now_leaves_out_is_withdrawn_never_marked_gone(tmp_path, good):
    st = json.loads((tmp_path / "state.json").read_text())
    air = next(r for r in DATA["rows"] if r[0] == "213100")
    row = {h: M.cell_text(air[i]) if i < len(air) else None for i, h in enumerate(M.HEADER)}
    st["rows"]["213100"] = {"first_seen_at": AT, "row": {**row, "_selected_by": "program"}, "last_in_file_at": AT}
    (tmp_path / "state.json").write_text(json.dumps(st))       # saved before the air-release rule
    recs, counts = M.records(st, AT)
    assert "mn-mpca-incidents-farm:213100" not in {r["event_id"] for r in recs}
    assert counts["withdrawn"] == {"air_release_only": 1}
    code, out = run(tmp_path, workbook=FIX / "incidents.xlsx", at="2027-01-20T12:00:00Z")
    ids = {r["source_record_id"] for r in out["records"]}
    assert out["ok"] is True and "213100" not in ids and "213100" not in out["meta"]["not_in_file"]
    assert out["meta"]["withdrawn"] == {"air_release_only": 1}
    st = json.loads((tmp_path / "state.json").read_text())
    assert "213100" not in st["rows"] and st["workbook"]["stats"]["withdrawn"] == {"air_release_only": ["213100"]}


def test_a_row_gone_from_the_file_keeps_the_definition_it_was_read_with(tmp_path, good):
    new = "Point at reporting office."
    rows = [r for r in DATA["rows"] if r[0] != "209943"]
    wb = build_workbook(tmp_path / "jan.xlsx", rows=rows, metadata=_meta_with("Latitude", new))
    code, out = run(tmp_path, workbook=wb, at="2027-01-20T12:00:00Z")
    recs = {r["source_record_id"]: r for r in out["records"]}
    assert out["ok"] is True and recs["209943"]["raw"]["no_longer_listed_since"] == "2027-01-20"
    assert "headquarters" in recs["209943"]["raw"]["point_basis"] and new not in recs["209943"]["raw"]["point_basis"]
    assert new in recs["213718"]["raw"]["point_basis"]


def test_mpcas_own_case_status_is_kept_as_written_and_never_sets_the_status(good):
    """The live page said "Status in the record: Not stated by the source" for 259876 while MPCA's row gives
    Incident_Status "Closed or Completed". The word is kept letter for letter in the farm block; the release's status
    stays what the rules make it."""
    from common import check_farm
    r = good[0]["259876"]
    assert r["farm"]["case_status_as_written"] == "Closed or Completed" and r["status"] == "unknown"
    check_farm(r["farm"], r["event_type"])
    for x in good[0].values():
        said = x["raw"]["row"].get("Incident_Status")
        assert x["farm"].get("case_status_as_written") == (said if said and said.strip() else None)
        assert x["status"] == "unknown"
