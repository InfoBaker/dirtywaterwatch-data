"""IEMA's hazardous materials incident reports of livestock waste (ingest/il_iema_hazmat.py), read from a small CSV of
real rows of the weekly file as served (fixtures/il_iema_hazmat/hazmat-sample.csv: every telephone number and e-mail
address replaced by a 555-01xx number and an example.org address). Run from pipeline/:
python -m pytest tests/test_il_iema_hazmat.py -q
"""
from __future__ import annotations

import copy
import csv
import io
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from build import status as S  # noqa: E402
from common import DATA_DIR  # noqa: E402
from ingest import il_iema_hazmat as M  # noqa: E402
from tests.test_status import NOW, H, TEST_RULES, iso, tmp_events, world  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "il_iema_hazmat"
SAMPLE = FIX / "hazmat-sample.csv"
AT = "2026-12-22T01:00:00Z"
LM = "Mon, 21 Dec 2026 09:29:28 GMT"
KEPT = {"H-2026-0994", "H-2026-0984", "H-2022-1036", "H-2003-1713", "20000276", "H-2020-0852", "H-2011-1185",
        "H-2008-1704", "H-2017-0394", "H-2016-1059", "H-2015-0996", "H-2001-0407", "H-2022-0366", "H-2023-0652"}
LEFT = {"processing_or_packing_waste": ["H-2006-0487", "H-2026-0777", "H-2026-1001", "H-2026-1035"],
        "carcasses": ["H-2009-0882"], "material_class_only": ["H 2004 1238", "H-2009-0938", "H-2021-0233"],
        "not_livestock_waste": ["H-2014-1300"]}


def run(tmp_path, *extra, file=SAMPLE, session=None, at=AT):
    args = ["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json")]
    if file:
        args += ["--file", str(file)]
    code = M.main(args + list(extra), session=session)
    return code, json.loads((tmp_path / "out.json").read_text())


@pytest.fixture
def good(tmp_path):
    code, out = run(tmp_path)
    assert code == 0 and out["ok"] is True
    return {r["source_record_id"]: r for r in out["records"]}, out


def served_lines() -> tuple[str, list[tuple[list, str]]]:
    """(the header line, [(parsed row, its served text)]) of the sample, row by row as the file holds them."""
    buf: list[str] = []

    def lines(f):
        for ln in f:
            buf.append(ln)
            yield ln
    with open(SAMPLE, newline="", encoding=M.ENCODING) as f:
        r = csv.reader(lines(f))
        next(r)
        head, out = "".join(buf), []
        buf.clear()
        for row in r:
            out.append((row, "".join(buf)))
            buf.clear()
    return head, out


def write(tmp_path, name, head, texts) -> Path:
    p = tmp_path / name
    p.write_text(head + "".join(texts), encoding=M.ENCODING, newline="")
    return p


def incident_rows(number: str) -> list[list]:
    return [row for row, _ in served_lines()[1] if row and row[0].strip() == number]


# ---------------------------------------------------------------- the sample itself

# a telephone number in any form the rows write one: ten digits with or without separators, and seven with a hyphen
# (an amount such as "500-1000 Gallons" is no number)
PHONE = re.compile(r"(?<![\w-])(?:1-)?(?:\(\d{3}\)\s?\d{3}-?\d{4}|\d{3}[-/ .]\d{3}[- .]\d{4}|\d{10}|"
                   r"\d{3}-\d{4}(?!\s*gal))(?![\w-])", re.I)


@pytest.mark.parametrize("text", ["Phone: 2172223333", "local phone: 222-3333", "(217)2223333", "217/222-3333",
                                  "217 222 3333", "1-800-222-3333"])
def test_the_telephone_guard_finds_every_form(text):
    assert PHONE.findall(text) and not PHONE.findall("500-1000 Gallons")


def test_the_sample_holds_only_dummy_telephone_numbers_and_addresses():
    text = SAMPLE.read_text(encoding=M.ENCODING)
    phones = PHONE.findall(text)
    assert phones and all(re.sub(r"\D", "", p)[-7:-2] == "55501" for p in phones)
    mails = re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)
    assert mails and all(m.endswith("@example.org") for m in mails)


# ---------------------------------------------------------------- reading the file

def test_the_file_is_read_twice_as_a_stream_and_counted():
    kept, stats = M.read_file(SAMPLE)
    head, rows = served_lines()
    assert stats["rows"] == len(rows)
    assert stats["fragment_rows"] == sum(1 for r, _ in rows if not M.record_row(r)) > 0
    assert stats["short_tail_rows"] == sum(1 for r, _ in rows if M.record_row(r) and len(r) != 82) > 0
    assert stats["incidents"] == len({r[0].strip() for r, _ in rows if M.record_row(r)})
    assert stats["before"]["count"] == 1 and list(stats["before"]["by_year"]) == ["1999"]
    assert set(kept) == KEPT | {M.record_id(n) for v in LEFT.values() for n in v}
    # every row of a kept incident is kept: three materials by three agencies
    assert len(kept["H-2022-1036"]["rows"]) == 9 and kept["H 2004 1238".replace(" ", "-")]["number"] == "H 2004 1238"


def test_a_changed_header_or_a_field_past_the_limit_is_refused(tmp_path, monkeypatch):
    head, rows = served_lines()
    p = write(tmp_path, "h.csv", head.replace("Media or medium", "Medium", 1), [t for _, t in rows])
    with pytest.raises(ValueError, match="header"):
        M.read_file(p)
    monkeypatch.setattr(M, "MAX_FIELD", 200)
    with pytest.raises(ValueError, match="cannot parse"):
        M.read_file(SAMPLE)


def test_the_tail_of_a_row_cut_by_an_unescaped_comma_is_kept_as_served():
    rows = incident_rows("H-2026-1001")
    assert rows and all(M.record_row(r) and not M.full_row(r) for r in rows)
    d = M.as_dict(rows[0])
    assert "Narrative" not in d and d["Name "] == "Rantoul Foods" and d["Cause of Release"] == "plugged piping"
    assert M.tail_text(rows[0]).startswith("11-21-26 (JM)")


def test_a_fragment_after_a_selected_row_is_kept_with_it(tmp_path):
    head, rows = served_lines()
    texts = []
    for row, t in rows:
        texts.append(t)
        if row and row[0] == "H-2026-0994" and not any(x.startswith("Manure entered") for x in texts):
            texts.append("Manure entered Mud Creek near the culvert.\r\n")
    p = write(tmp_path, "f.csv", head, texts)
    kept, stats = M.read_file(p)
    rec = M.make_record("H-2026-0994", {**kept["H-2026-0994"], "last_in_file_at": AT}, AT)
    assert rec["raw"]["fragments"] == [["Manure entered Mud Creek near the culvert."]]
    assert rec["farm"]["water_reached"] == "yes" and rec["waterbody_text"] == "Mud Creek"


# ---------------------------------------------------------------- which incidents are farm waste

def test_the_kept_and_the_left_out(good):
    recs, out = good
    assert set(recs) == KEPT and out["count"] == len(KEPT)
    left = out["meta"]["left_out"]
    assert left["incidents"] == LEFT and left["by_reason"] == {k: len(v) for k, v in LEFT.items()}
    assert left["before"]["count"] == 1
    assert all(r["event_type"] == "farm_release" and r["status"] == "unknown" for r in recs.values())
    assert all(r["farm"]["record_kind"] == "agency_record" for r in recs.values())   # no third party in the sample


@pytest.mark.parametrize("material,kind", [
    ("hog manure", "livestock"), ("Manouer", "livestock"), ("LIVESTOCK WASTE", "livestock"),
    ("swine effulent", "livestock"), ("Water and hog fecies", "livestock"), ("3rd Stage Dairy Lagoon", "livestock"),
    ("Runoff from a cattle feedlot with no cattle in the yard", "livestock"), ("pig water", "livestock"),
    ("EFFLUENT FROM HOG FACILITY (LIVESTOCK WASTE)", "livestock"), ("Lot Water/Livestock Waste", "livestock"),
    ("Lagoon Water", "class"), ("lagoon effluent", "class"), ("ANIMAL WASTE", "class"),
    ("Hog Carcasses", "carcass"), ("NA/ BURNED HOGS", "carcass"),
    ("Processed Waste Water from a Hog Harvest Facility that is likely to contain organic material", "processing"),
    ("Untreated tankage from a Hog Butchering facility", "processing"), ("Pig Fat", "processing"),
    ("Corn silage", "other"), ("Turkey Feed", "other"),
    ("pigment", None), ("Diesel Fuel", None), ("PROWL 24D/SENCOR/TOUGHCOWN", None)])
def test_material_lines_in_both_directions(material, kind):
    assert M.line_kind(material) == kind


def _with(number: str, **cols) -> list[list]:
    rows = [list(r) for r in incident_rows(number)]
    for r in rows:
        for k, v in cols.items():
            r[M.COL[k]] = v
    return rows


def test_a_class_material_is_kept_only_with_a_livestock_source():
    assert M.farm_class(incident_rows("H-2021-0233"))["reason"] == "material_class_only"
    by_area = M.farm_class(_with("H-2021-0233", **{"Area Involved": "OTHER/HOG LAGOON"}))
    assert by_area["kept"] and by_area["rule"] == "class with a livestock source"
    assert "Area Involved: OTHER/HOG LAGOON" in by_area["words"]
    said = M.farm_class(_with("H-2021-0233", Narrative="Lagoon water from the hog farm overflowed into a ditch."))
    assert said["kept"] and said["rule"] == "class with a livestock source"
    denied = M.farm_class(_with("H-2021-0233", Narrative="The lagoon of the hog farm did not overflow."))
    assert not denied["kept"]
    # the party's name alone names no source
    assert not M.farm_class(_with("H-2021-0233", **{"Name ": "Wintizer Pork"}))["kept"]


def test_a_processor_is_left_out_unless_the_record_names_a_livestock_operation():
    rantoul = M.farm_class(incident_rows("H-2026-1035"))
    assert rantoul["reason"] == "processing_or_packing_waste" and "party: Rantoul Foods | Rantoul Foods" in rantoul["words"]
    plant = M.farm_class(incident_rows("H-2006-0487"))
    assert plant["reason"] == "processing_or_packing_waste" and any(w.startswith("narrative:") for w in plant["words"])
    farm = M.farm_class(_with("H-2026-1035", Narrative="Manure from the hog farm spilled."))
    assert farm["kept"]
    # a processing word in a clause that says nothing was released excludes nothing
    kept = M.farm_class(_with("H-2023-0652", Narrative="No waste reached the packing plant."))
    assert kept["kept"]


# ---------------------------------------------------------------- the record

def test_one_record_per_incident_with_its_agencies_and_materials(good):
    r = good[0]["H-2022-1036"]
    assert [a["name"] for a in r["raw"]["agencies_notified"]] == [
        "AG-Livestock", "IEMA Region 9, Idot Station One, ISP", "IEPA, NRPT, LEPC, OSFM"]
    assert [m["Name"] for m in r["raw"]["materials"]] == ["Diesel Fuel", "Hog Manure", "Hydraulic Oil"]
    assert r["material"] == "Diesel Fuel; Hog Manure; Hydraulic Oil" and r["farm"]["material_as_written"] == "Hog Manure"
    assert r["farm"]["animal"] == "swine" and r["farm"]["animal_basis"] == 'the material: "Hog Manure"'
    assert len(r["raw"]["other_rows"]) == 8 and "Agency Notified Name" in r["raw"]["other_rows"][-1]
    assert r["source_url"] == "https://public.iema.state.il.us/FOIAHazMatSearch/HazmatDetails.aspx?RptNum=H-2022-1036"
    old = good[0]["H-2003-1713"]
    assert old["raw"]["incident_number"] == "H 2003 1713" and old["source_url"].endswith("RptNum=H%202003%201713")


def test_times_occurred_else_discovered_in_illinois_time(good):
    recs = good[0]
    r = recs["H-2026-0994"]
    assert (r["started_at"], r["reported_at"], r["time_precision"]) == (
        "2026-11-19T11:30:00-06:00", "2026-11-19T12:56:00-06:00", "minute")
    assert r["raw"]["started_basis"] == "occurred" and r["ended_at"] is None and r["raw"]["time_zone"] == "America/Chicago"
    unknown = recs["H-2017-0394"]                  # the occurrence box is marked: the discovery is the start
    assert unknown["raw"]["times_as_written"]["Check if Unknown (Occurrence)"] == "v"
    assert unknown["raw"]["started_basis"] == "discovered" and unknown["started_at"] == "2017-05-15T20:00:00-05:00"
    old = recs["H-2003-1713"]                      # the old system: a date at midnight is the day
    assert old["reported_at"] == "2003-11-20T00:00:00-06:00" and old["raw"]["reported_at_precision"] == "day"
    assert old["raw"]["started_basis"] == "discovered"


@pytest.mark.parametrize("text,ref,want", [
    ("2026-11-19 11:30", None, ("2026-11-19T11:30:00-06:00", "minute")),
    ("2010-05-20 09:00:00", None, ("2010-05-20T09:00:00-05:00", "minute")),
    ("2004-08-30 00:00:00", None, ("2004-08-30T00:00:00-05:00", "day")),
    ("10/17/2005 @ 13:00", None, ("2005-10-17T13:00:00-05:00", "minute")),
    ("08/11/04 @ 13:30", 2004, ("2004-08-11T13:30:00-05:00", "minute")),
    ("05/01/2000 1300", None, ("2000-05-01T13:00:00-05:00", "minute")),
    ("1/24/05 @ 2100", 2005, ("2005-01-24T21:00:00-06:00", "minute")),
    ("11/2//03 @ 1030", 2003, ("2003-11-02T10:30:00-06:00", "minute")),
    ("JULY 14 2003 @ 10:30", None, ("2003-07-14T10:30:00-05:00", "minute")),
    ("09/19/2003 @ Unknown", None, ("2003-09-19T00:00:00-05:00", "day")),
    ("02/21/2003 @ PM", None, ("2003-02-21T00:00:00-06:00", "day")),
    ("12/19/1999START", 2000, ("1999-12-19T00:00:00-06:00", "day")),
    ("05/30/99 @ 10:00", 2000, ("1999-05-30T10:00:00-05:00", "minute")),
    ("Same as Occurred", None, (None, None)), ("Unknown @", None, (None, None)), ("UNK", None, (None, None)),
    ("02/30/2005 @ 10:00", None, (None, None))])
def test_the_date_forms(text, ref, want):
    assert M.parse_time(text, ref) == want


def test_water_reached_from_the_medium_then_the_narrative(good):
    recs = good[0]
    water = recs["H-2020-0852"]                    # medium Water: yes, the field quoted; the narrative names the water
    assert water["farm"]["water_reached"] == "yes" and water["raw"]["reached_water"] is True
    assert water["farm"]["water_reached_words"].startswith("Media or medium into which the release occurred: Water")
    assert water["waterbody_text"] == "Sugar Creek"
    both = recs["H-2022-1036"]                     # "Ground, Water"
    assert both["farm"]["water_reached"] == "yes" and both["raw"]["medium"] == "Ground, Water"
    ditch = recs["H-2026-0994"]                    # Ground, a mostly dry ditch, Area Involved Waterway: not stated
    assert ditch["farm"]["water_reached"] == "not stated" and "reached_water" not in ditch["raw"]
    assert ditch["raw"]["area_involved"] == "Waterway" and ditch["raw"]["incident_type"] == "Water Involvement"
    no = recs["H-2011-1185"]
    assert no["farm"]["water_reached"] == "no" and no["raw"]["reached_water"] is False
    assert "no water was affected" in no["raw"]["_no_water_reason"]
    assert recs["H-2008-1704"]["farm"]["water_reached"] == "no"     # Public Health Risks: "No, no waterways involved."
    text = recs["H-2016-1059"]                     # no medium: the narrative's entry
    assert text["farm"]["water_reached"] == "yes" and text["waterbody_text"] == "Little Creek"
    drain = recs["H-2001-0407"]
    assert drain["farm"]["water_reached"] == "not stated" and "WENT DOWN TILE" in drain["farm"]["drain_entered_words"]


def test_the_medium_wins_over_a_narrative_denial_and_the_denial_is_kept():
    w = M.water_answer("Ground, Water", ["No waterways were impacted."])
    assert w["answer"] == "yes" and w["words"] == "Media or medium into which the release occurred: Ground, Water"
    assert w["hedged_words"] == "No waterways were impacted"
    w = M.water_answer("Ground", ["No waterways were impacted."])
    assert w["answer"] == "no"
    for blank in ("", "Unknown", "Air"):
        assert M.water_answer(blank, [])["answer"] == "not stated"


def test_an_address_in_the_cause_column_is_not_a_cause(good):
    old = good[0]["H-2003-1713"]
    assert "cause_as_written" not in old["farm"] and "street address" in old["raw"]["cause_note"]
    assert old["farm"]["facility_as_written"] == "JOE DEFAUW"
    assert good[0]["20000276"]["farm"]["cause_as_written"] == "LEVEE LEAKING"


def test_quantities_as_written(good):
    recs = good[0]
    est = recs["H-2011-1185"]
    assert est["farm"]["quantity_as_written"] == "estimated 6,000 gallons"
    assert (est["volume_gal"], est["volume_text"], est["estimate_flag"]) == (6000.0, "6,000 gallons", "estimated")
    bound = recs["H-2026-0994"]
    assert bound["farm"]["quantity_as_written"] == "<200 Gallons" and bound["volume_gal"] is None
    rng = recs["H-2008-1704"]
    assert rng["farm"]["quantity_as_written"] == "3,000 - 3,400 gals." and rng["volume_gal"] is None
    assert "quantity_as_written" not in recs["H-2022-1036"]["farm"]       # "Unknown"


def test_no_point_and_the_place_in_raw(good):
    for r in good[0].values():
        assert r["lat"] is None and r["lon"] is None and r["raw"]["state"] == "IL"
    r = good[0]["H-2026-0994"]
    assert r["raw"]["county"] == "Henry" and r["raw"]["plss"] == {"section": "N/A", "township": "N/A", "range": "N/A"}
    assert r["raw"]["row"]["Facility Manager Phone # "].startswith("555/555-01")


# ---------------------------------------------------------------- saved state

def test_a_second_run_neither_duplicates_nor_loses(tmp_path):
    run(tmp_path)
    code, out = run(tmp_path, at="2026-12-29T01:00:00Z")
    assert out["ok"] and {r["source_record_id"] for r in out["records"]} == KEPT and len(out["records"]) == len(KEPT)
    st = json.loads((tmp_path / "state.json").read_text())
    assert set(st["incidents"]) == KEPT
    assert all(set(r) <= {"number", "rows", "first_seen_at", "last_in_file_at", "left_file_at"}
               for r in st["incidents"].values())


def test_an_incident_gone_from_the_file_keeps_its_record(tmp_path):
    run(tmp_path)
    head, rows = served_lines()
    p = write(tmp_path, "less.csv", head, [t for r, t in rows if not (r and r[0] == "H-2026-0984")])
    code, out = run(tmp_path, file=p, at="2026-12-29T01:00:00Z")
    r = {x["source_record_id"]: x for x in out["records"]}["H-2026-0984"]
    assert r["raw"]["no_longer_listed_since"] == "2026-12-29" and r["raw"]["last_seen_in_file"] == "2026-12-22"
    assert out["meta"]["not_in_file"] == ["H-2026-0984"] and len(out["records"]) == len(KEPT)


def test_a_short_or_re_laid_out_file_keeps_the_saved_records(tmp_path):
    run(tmp_path)
    head, rows = served_lines()
    short = write(tmp_path, "short.csv", head, [t for _, t in rows[: len(rows) // 2]])
    code, out = run(tmp_path, file=short, at="2026-12-29T01:00:00Z")
    assert out["ok"] is False and "short file" in out["error"] and len(out["records"]) == len(KEPT)
    assert not out["meta"]["not_in_file"]
    bad = write(tmp_path, "bad.csv", head.replace("Narrative", "Notes", 1), [t for _, t in rows])
    code, out = run(tmp_path, file=bad, at="2026-12-29T02:00:00Z")
    assert out["ok"] is False and len(out["records"]) == len(KEPT)
    code, out = run(tmp_path, at="2026-12-29T03:00:00Z")
    assert out["ok"] is True and "last_failure" not in json.loads((tmp_path / "state.json").read_text())["file"]


def test_a_saved_incident_the_rule_no_longer_keeps_is_withdrawn(tmp_path):
    run(tmp_path)
    st = json.loads((tmp_path / "state.json").read_text())
    rows = incident_rows("H-2026-1035")
    st["incidents"]["H-2026-1035"] = {"number": "H-2026-1035", "rows": rows, "first_seen_at": AT, "last_in_file_at": AT}
    st["file"]["checked_at"] = AT              # the next run is not due: it builds the records from state
    (tmp_path / "state.json").write_text(json.dumps(st))
    code, out = run(tmp_path, "--no-pages", file=None, at="2026-12-22T02:00:00Z")      # not due: from state
    assert "H-2026-1035" in out["meta"]["withdrawn"] and "H-2026-1035" not in {r["source_record_id"] for r in out["records"]}
    code, out = run(tmp_path, at="2026-12-29T01:00:00Z")
    assert "H-2026-1035" not in json.loads((tmp_path / "state.json").read_text())["incidents"]
    assert "H-2026-1035" in out["meta"]["withdrawn"]


# ---------------------------------------------------------------- the network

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
    """IEMA's server as the reader sees it: HEAD gives Last-Modified, GET the file."""

    def __init__(self, body: bytes, lm=LM, length=None):
        self.body, self.lm, self.length, self.calls, self.fail = body, lm, length, [], None

    def head(self, url, **kw):
        assert url == M.URL and kw["allow_redirects"] is False
        self.calls.append("HEAD")
        if self.fail == "head":
            import requests
            raise requests.ConnectionError("refused")
        return Answer(headers={"Last-Modified": self.lm, "Content-Length": str(len(self.body))})

    def get(self, url, **kw):
        assert url == M.URL and kw["stream"] is True and kw["allow_redirects"] is False
        self.calls.append("GET")
        self.answer = Answer(headers={"Content-Length": str(self.length or len(self.body))}, body=self.body)
        return self.answer


@pytest.fixture(autouse=True)
def _no_pause(monkeypatch):
    monkeypatch.setattr(M, "PAUSE_S", 0)


def test_a_run_asks_once_a_day_and_downloads_only_a_new_posting(tmp_path):
    srv = Server(SAMPLE.read_bytes())
    code, out = run(tmp_path, "--no-pages", file=None, session=srv)
    assert srv.calls == ["HEAD", "GET"] and out["ok"] is True and out["meta"]["requests"] == 2
    assert out["meta"]["bytes"] == len(srv.body) and out["count"] == len(KEPT)
    srv.calls.clear()
    code, out = run(tmp_path, "--no-pages", file=None, session=srv, at="2026-12-22T02:00:00Z")     # an hour on: no request
    assert srv.calls == [] and out["meta"]["requests"] == 0 and out["ok"] is True
    code, out = run(tmp_path, "--no-pages", file=None, session=srv, at="2026-12-22T21:00:00Z")     # a day on, unchanged
    assert srv.calls == ["HEAD"] and out["meta"]["requests"] == 1
    srv.calls.clear()
    srv.lm = "Mon, 28 Dec 2026 09:29:28 GMT"
    code, out = run(tmp_path, "--no-pages", file=None, session=srv, at="2026-12-28T21:00:00Z")     # the weekly posting
    assert srv.calls == ["HEAD", "GET"] and out["ok"] is True
    assert json.loads((tmp_path / "state.json").read_text())["file"]["last_modified"] == "2026-12-28T09:29:28Z"
    assert not list(Path(M.tempfile.gettempdir()).glob("il-iema-*.csv.*"))


def test_a_failed_check_or_download_keeps_the_records_and_waits_a_day(tmp_path):
    srv = Server(SAMPLE.read_bytes())
    run(tmp_path, "--no-pages", file=None, session=srv)
    srv.calls.clear()
    srv.fail = "head"
    code, out = run(tmp_path, "--no-pages", file=None, session=srv, at="2026-12-22T21:00:00Z")
    assert srv.calls == ["HEAD"] and out["ok"] is False and out["count"] == len(KEPT) and code == 0
    srv.calls.clear()
    code, out = run(tmp_path, "--no-pages", file=None, session=srv, at="2026-12-22T22:00:00Z")
    assert srv.calls == [] and out["ok"] is False and "the check of" in out["error"]
    srv.fail, srv.lm, srv.length = None, "Mon, 28 Dec 2026 09:29:28 GMT", len(srv.body) + 100
    code, out = run(tmp_path, "--no-pages", file=None, session=srv, at="2026-12-28T21:00:00Z")    # a body short of its length
    assert srv.calls == ["HEAD", "GET"] and out["ok"] is False and out["count"] == len(KEPT)
    assert json.loads((tmp_path / "state.json").read_text())["file"]["last_modified"] == "2026-12-21T09:29:28Z"


def test_the_size_limit_the_redirect_and_the_request_budget(tmp_path, monkeypatch):
    srv = Server(SAMPLE.read_bytes(), length=M.MAX_BYTES + 1)
    code, out = run(tmp_path, "--no-pages", file=None, session=srv)
    assert code == 1 and out["ok"] is False and srv.answer.read == 0
    monkeypatch.setattr(M, "MAX_BYTES", 1000)
    (tmp_path / "x").mkdir()
    srv2 = Server(SAMPLE.read_bytes())
    code, out = run(tmp_path / "x", "--no-pages", file=None, session=srv2)
    assert out["ok"] is False and "limit" in out["error"]

    class Moved(Server):
        def head(self, url, **kw):
            self.calls.append("HEAD")
            return Answer(status=302, headers={"Location": "https://example.org/login"}, redirect=True)
    (tmp_path / "y").mkdir()
    srv3 = Moved(b"")
    code, out = run(tmp_path / "y", "--no-pages", file=None, session=srv3)
    assert srv3.calls == ["HEAD"] and out["ok"] is False and code == 1
    c = M.Requests(2)
    M.head_file(c, srv2)
    M.head_file(c, srv2)
    with pytest.raises(ValueError):
        M.head_file(c, srv2)


# ---------------------------------------------------------------- the status build

REAL_RULES = json.loads((DATA_DIR / "rules.json").read_text(encoding="utf-8"))
IL_OUTLINE = {"IL": __import__("shapely.geometry", fromlist=["box"]).box(-91.6, 36.9, -87.0, 42.6)}


def _build(records, monkeypatch):
    rules = copy.deepcopy(TEST_RULES)
    rules["yellow"]["by_event_type"]["farm_release"] = REAL_RULES["yellow"]["by_event_type"]["farm_release"]
    rules["farm"] = REAL_RULES["farm"]
    rules["live_states"] = ["MA", "IL"]
    monkeypatch.setattr(S, "_RULES", rules)
    w = world(tmp_events(records))
    return S.build(now=NOW, write=False, state_outlines=IL_OUTLINE, **w)


def test_status_a_no_colours_nothing_and_no_record_is_traced(good, monkeypatch):
    recs = good[0]
    pick = [{**recs[k], "started_at": iso(NOW - 2 * H), "_fixture": False} for k in ("H-2011-1185", "H-2026-0994")]
    st, _ = _build(pick, monkeypatch)
    pl = st["placements"]["il-iema-hazmat-farm:H-2011-1185"]
    assert pl["no_receiving_water"] and pl["water_slugs"] == [] and "reach" not in pl
    assert "il-iema-hazmat-farm:H-2011-1185" in st["no_receiving_water_events"]
    assert not st["needs_reach"]


# ---------------------------------------------------------------- registry, step list, law, register

def test_the_source_file_step_list_law_and_register_name_the_reader():
    root = Path(__file__).resolve().parents[2]
    y = (root / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text()
    assert f'id: "{M.SOURCE_ID}"' in y and 'event_types: ["farm_release"]' in y and 'states: ["IL"]' in y
    assert "il_iema_hazmat (IEMA's hazardous" in (root / "Makefile").read_text()
    law = json.loads((root / "data" / "farm-reporting-law.json").read_text())
    assert law["IL"]["read_by_site"] == [M.SOURCE_ID]
    reg = json.loads((root / "data" / "notice-channels" / "il.json").read_text())["channels"]
    row = [c for c in reg if M.SOURCE_ID in (c.get("sources") or [])]
    assert [c["id"] for c in row] == ["il-iema-hazmat-reports"] and row[0]["feed_source_id"] == M.SOURCE_ID


# ---------------------------------------------------------------- cases added with the checks of each rule

def test_a_row_that_opens_with_an_incident_number_out_of_its_columns_is_no_fragment(tmp_path):
    head, rows = served_lines()
    first = next(r for r, _ in rows if r and r[0] == "H-2026-0994")
    broken = ["H-2026-0999", *first[1:12], "Moved", *first[13:28], "Liquid Hog Manure", *first[29:77],
              "Manure entered Mud Creek.", *first[78:]]
    plain = ["H-2026-0998", "2026-11-20 12:09:18", "Moved", *["x"] * 79]

    def line(r):
        out = io.StringIO()
        csv.writer(out, lineterminator="\r\n").writerow(r)
        return out.getvalue()
    texts = []
    for row, t in rows:
        texts.append(t)
        if row and row[0] == "H-2026-0994" and row is first:
            texts.append(line(plain))
    kept, stats = M.read_file(write(tmp_path, "p.csv", head, texts))
    assert stats["broken_rows"] == 1 and len(kept["H-2026-0994"]["rows"]) == len(incident_rows("H-2026-0994"))
    rec = M.make_record("H-2026-0994", {**kept["H-2026-0994"], "last_in_file_at": AT}, AT)
    assert "fragments" not in rec["raw"] and "x" not in (rec["raw"]["narrative"] or "").split()
    texts.insert(1, line(broken))
    with pytest.raises(ValueError, match="out of place"):
        M.read_file(write(tmp_path, "b.csv", head, texts))


def test_a_re_read_that_empties_a_saved_value_keeps_the_saved_rows(tmp_path):
    run(tmp_path)
    head, rows = served_lines()
    texts = []
    for row, t in rows:
        if row and row[0] == "H-2016-1059" and M.full_row(row):
            r = list(row)
            r[M.COL["Narrative"]] = ""
            out = io.StringIO()
            csv.writer(out, lineterminator="\r\n").writerow(r)
            t = out.getvalue()
        texts.append(t)
    code, out = run(tmp_path, file=write(tmp_path, "cut.csv", head, texts), at="2026-12-29T01:00:00Z")
    r = {x["source_record_id"]: x for x in out["records"]}["H-2016-1059"]
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Little Creek"
    assert out["meta"]["kept_saved_rows"] == ["H-2016-1059"]
    st = json.loads((tmp_path / "state.json").read_text())
    assert st["incidents"]["H-2016-1059"]["kept_saved"]["columns"] == ["Narrative"]


@pytest.mark.parametrize("material,kind", [
    ("No manure released", "other"), ("Diesel fuel; no manure", "other"), ("Poultry litter", "livestock"),
    ("Chicken litter", "livestock"), ("Sheep waste", "livestock"), ("Goat waste", "livestock"),
    ("Suspected liquid hog manure", "livestock")])
def test_negated_and_further_materials(material, kind):
    assert M.line_kind(material) == kind


def test_a_named_operation_or_a_processor_name_alone_decides_nothing():
    near = M.farm_class(_with("H-2026-1035", Narrative="The hog farm is across the road."))
    assert near["reason"] == "processing_or_packing_waste"
    plant = M.farm_class(_with("H-2026-1035", **{"Area Involved": "hog processing plant"}))
    assert plant["reason"] == "processing_or_packing_waste"
    hauler = M.farm_class(_with("H-2026-0984", **{"Caller Represents": "Example Foods", "Name ": "Example Foods",
                                                  "Cause of Release": "A manure hauling truck overturned."}))
    assert hauler["kept"]


@pytest.mark.parametrize("text,want", [
    ("03/09/2001 @ NOON", ("2001-03-09T12:00:00-06:00", "minute")),
    ("03/09/2001 @ NOONE", ("2001-03-09T12:00:00-06:00", "minute")),
    ("11/19/2026 @ 1:30 PM", ("2026-11-19T13:30:00-06:00", "minute")),
    ("11/19/2026 12:15 AM", ("2026-11-19T00:15:00-06:00", "minute")),
    ("11/19/2026 @ 13:30 PM", (None, None))])
def test_noon_and_twelve_hour_clocks(text, want):
    assert M.parse_time(text) == want


def test_a_last_modified_the_reader_cannot_read_is_a_failed_check_and_never_printed(tmp_path, capsys):
    srv = Server(SAMPLE.read_bytes(), lm="HEADER_SENTINEL")
    code, out = run(tmp_path, "--no-pages", file=None, session=srv)
    assert srv.calls == ["HEAD"] and out["ok"] is False
    assert "HEADER_SENTINEL" not in json.dumps(out) and "HEADER_SENTINEL" not in capsys.readouterr().out
    assert "HEADER_SENTINEL" not in (tmp_path / "state.json").read_text()
    assert M.http_date("Mon, 21 Dec 2026 09:29:28 GMT") == "2026-12-21T09:29:28Z"


def _rewrite(tmp_path, name, number, change) -> Path:
    """The sample with the rows of one incident changed by change(index, row) (a row returned as None is dropped)."""
    head, rows = served_lines()
    texts, k = [], 0
    for row, t in rows:
        if row and row[0].strip() == number:
            new = change(k, list(row))
            k += 1
            if new is None:
                continue
            out = io.StringIO()
            csv.writer(out, lineterminator="\r\n").writerow(new)
            t = out.getvalue()
        texts.append(t)
    return write(tmp_path, name, head, texts)


def _set(col, value, only=None):
    def change(k, row):
        if only is None or k == only:
            row[M.COL[col]] = value
        return row
    return change


def test_a_thinner_re_read_is_held_before_the_rule_reads_it(tmp_path):
    # a saved incident kept by its Area Involved: a re-read that clears the area keeps it and never withdraws it; a
    # re-read that changes the area to another value is taken (the rule then leaves the incident out)
    lagoon = _rewrite(tmp_path, "lagoon.csv", "H-2021-0233", _set("Area Involved", "OTHER/HOG LAGOON"))
    code, out = run(tmp_path, file=lagoon)
    assert "H-2021-0233" in {r["source_record_id"] for r in out["records"]}
    code, out = run(tmp_path, at="2026-12-29T01:00:00Z")            # the sample as served: the area is "Acreage"
    assert out["meta"]["withdrawn"] == ["H-2021-0233"] and not out["meta"]["kept_saved_rows"]
    (tmp_path / "b").mkdir()
    run(tmp_path / "b", file=lagoon)
    cleared = _rewrite(tmp_path, "cleared.csv", "H-2021-0233", lambda k, r: (_set("Area Involved", "OTHER/HOG LAGOON")(
        k, r), r.__setitem__(M.COL["Area Involved"], ""), r)[-1])
    code, out = run(tmp_path / "b", file=cleared, at="2026-12-29T01:00:00Z")
    assert "H-2021-0233" in {r["source_record_id"] for r in out["records"]} and not out["meta"]["withdrawn"]
    assert out["meta"]["kept_saved_rows"] == ["H-2021-0233"]


def test_a_value_emptied_in_one_row_is_caught_row_by_row(tmp_path):
    run(tmp_path)
    p = _rewrite(tmp_path, "one.csv", "H-2022-1036",
                 _set("Media or medium into which the release occurred", "", only=0))
    code, out = run(tmp_path, file=p, at="2026-12-29T01:00:00Z")
    r = {x["source_record_id"]: x for x in out["records"]}["H-2022-1036"]
    assert r["farm"]["water_reached"] == "yes" and out["meta"]["kept_saved_rows"] == ["H-2022-1036"]
    (tmp_path / "c").mkdir()
    run(tmp_path / "c")
    p = _rewrite(tmp_path, "city.csv", "H-2026-0994", _set("Incident Location City", ""))
    code, out = run(tmp_path / "c", file=p, at="2026-12-29T01:00:00Z")
    assert {x["source_record_id"]: x for x in out["records"]}["H-2026-0994"]["raw"]["city"] == "Altona"


def test_a_lost_fragment_keeps_the_saved_rows(tmp_path):
    head, rows = served_lines()
    texts = []
    for row, t in rows:
        texts.append(t)
        if row and row[0] == "H-2026-0994" and not any(x.startswith("Manure entered") for x in texts):
            texts.append("Manure entered Mud Creek.\r\n")
    run(tmp_path, file=write(tmp_path, "f.csv", head, texts))
    code, out = run(tmp_path, at="2026-12-29T01:00:00Z")             # the fragment is gone
    r = {x["source_record_id"]: x for x in out["records"]}["H-2026-0994"]
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Mud Creek"
    assert out["meta"]["kept_saved_rows"] == ["H-2026-0994"]


def test_the_override_and_the_exclusion_read_the_waste_and_the_area():
    for text in ("Diesel from the hog farm spilled.", "The hog farm was found across the road."):
        assert M.farm_class(_with("H-2026-1035", Narrative=text))["reason"] == "processing_or_packing_waste"
    assert M.farm_class(_with("H-2026-0994", **{"Area Involved": "hog butchering facility"}))["reason"] == \
        "processing_or_packing_waste"
    for area in ("Railroad", "Railway"):
        assert M.farm_class(_with("H-2026-0984", **{"Area Involved": area, "Caller Represents": "Example Foods"}))["kept"]


@pytest.mark.parametrize("material", ["Lagoon No. 2 hog manure", "No hog manure; chicken litter",
                                      "Runoff from a cattle feedlot with no cattle in the yard"])
def test_a_number_sign_and_a_negation_of_another_part_keep_the_waste(material):
    assert M.line_kind(material) == "livestock"


# ---------------------------------------------------------------- the incident pages (the point)

def _page(num: str) -> str:
    return (FIX / f"detail-{num}.html").read_text()


def test_the_incident_page_gives_its_point_as_written():
    """H-2026-0994: the site said "Location: not given in the report."; IEMA's own page gives Latitude 41.15211 and
    Longutude -90.21056."""
    got = M.detail_point(_page("H-2026-0994"), "H-2026-0994")
    assert got == {"lat": 41.15211, "lon": -90.21056, "as_written": {"Latitude": "41.15211", "Longutude": "-90.21056"}}
    assert M.detail_point(_page("H-2026-0980"), "H-2026-0980")["as_written"] == {"Latitude": "41.07695",
                                                                                 "Longutude": "-89.92553"}
    with pytest.raises(ValueError):
        M.detail_point(_page("H-2026-0994"), "H-2026-0980")                  # not the incident asked for
    zero = _page("H-2026-0994").replace(">41.15211<", ">0<").replace(">-90.21056<", ">0<")
    assert M.detail_point(zero, "H-2026-0994") == {}
    blank = _page("H-2026-0994").replace(">41.15211<", "><")
    assert M.detail_point(blank, "H-2026-0994") == {}
    away = _page("H-2026-0994").replace(">41.15211<", ">47.6<")              # outside Illinois
    assert M.detail_point(away, "H-2026-0994") == {}


class Pages(Server):
    """IEMA's server with its incident pages: H-2026-0994's page as served, every other page with no point."""

    def get(self, url, **kw):
        if url.startswith(M.DETAIL_URL.split("{")[0]):
            assert kw["allow_redirects"] is False
            num = url.rsplit("=", 1)[1].replace("%20", " ")
            self.calls.append(f"PAGE {num}")
            body = _page("H-2026-0994") if num == "H-2026-0994" else (
                _page("H-2026-0994").replace("H-2026-0994", num).replace(">41.15211<", "><")
                .replace(">-90.21056<", "><"))
            return Answer(body=body.encode())
        return super().get(url, **kw)


def test_a_run_reads_the_newest_incident_pages_within_its_budget_and_carries_the_point(tmp_path):
    srv = Pages(SAMPLE.read_bytes())
    code, out = run(tmp_path, file=None, session=srv)
    pages = [c for c in srv.calls if c.startswith("PAGE")]
    assert srv.calls[:2] == ["HEAD", "GET"] and len(pages) == M.DETAIL_BUDGET
    assert out["meta"]["requests"] == 2 + M.DETAIL_BUDGET <= M.MAX_REQUESTS
    assert pages[0] == "PAGE H-2026-0994"                                   # newest report first
    r = {x["source_record_id"]: x for x in out["records"]}["H-2026-0994"]
    assert (r["lat"], r["lon"], r["coord_source"]) == (41.15211, -90.21056, "source")
    assert r["raw"]["point_as_written"] == {"Latitude": "41.15211", "Longutude": "-90.21056"}
    assert "Latitude 41.15211 and Longutude -90.21056" in r["raw"]["point_basis"]
    other = {x["source_record_id"]: x for x in out["records"]}["H-2026-0984"]
    assert other["lat"] is None and "gives none either" in other["raw"]["point_basis"]
    # the next run reads the next pages, never one already read, and the point stays
    srv.calls.clear()
    code, out = run(tmp_path, file=None, session=srv, at="2026-12-22T02:00:00Z")
    again = [c for c in srv.calls if c.startswith("PAGE")]
    assert srv.calls == again and len(again) == min(M.DETAIL_BUDGET, len(KEPT) - M.DETAIL_BUDGET)
    assert not set(again) & set(pages)
    r = {x["source_record_id"]: x for x in out["records"]}["H-2026-0994"]
    assert r["lat"] == 41.15211
    # once every page is read, a run asks for none
    for t in ("2026-12-22T03:00:00Z", "2026-12-22T04:00:00Z", "2026-12-22T05:00:00Z"):
        srv.calls.clear()
        run(tmp_path, file=None, session=srv, at=t)
    assert srv.calls == []


def test_a_page_that_fails_is_tried_again_the_next_day_and_the_feed_stays_well(tmp_path):
    class Down(Pages):
        def get(self, url, **kw):
            if url.startswith(M.DETAIL_URL.split("{")[0]):
                self.calls.append("PAGE")
                return Answer(status=503)
            return super().get(url, **kw)
    srv = Down(SAMPLE.read_bytes())
    code, out = run(tmp_path, file=None, session=srv)
    assert out["ok"] is True and len(out["meta"]["incident_pages"]["not_read"]) == 3
    srv.calls.clear()
    run(tmp_path, file=None, session=srv, at="2026-12-22T02:00:00Z")
    assert srv.calls.count("PAGE") == M.DETAIL_BUDGET          # the next five; the failed ones wait a day
    srv.calls.clear()
    run(tmp_path, file=None, session=srv, at="2026-12-23T02:00:00Z")
    assert "PAGE" in srv.calls


def test_the_incidents_two_dates_keep_their_own_meaning():
    """H-2026-0980: the release occurred Nov 9 (the start); IEMA took the report Nov 16 (reported_at)."""
    t = M.times({"Incident Report Date": "11/16/2026 12:39:20 PM", "Date Time Occurred": "",
                 "Date Time Incident Occurred ": "2026-11-09 11:00", "Check if Unknown (Occurrence)": "",
                 "Date Time Discovered": "2026-11-09 11:00", "Check if Unknown (Discovered)": ""})
    assert t["started_at"] == "2026-11-09T11:00:00-06:00" and t["started_basis"] == "occurred"
    assert t["reported_at"] == "2026-11-16T12:39:00-06:00"


def test_a_page_cut_short_or_re_laid_out_is_a_failed_read_and_a_whole_blank_page_gives_no_point():
    page = _page("H-2026-0994")
    cut = page[:page.index("Latitude")]                                       # truncated before Latitude
    with pytest.raises(ValueError):
        M.detail_point(cut, "H-2026-0994")
    with pytest.raises(ValueError):                                           # no Longutude cell at all
        M.detail_point(re.sub(r"<tr[^>]*>(?:(?!</tr>).)*Longutude(?:(?!</tr>).)*</tr>", "", page), "H-2026-0994")
    with pytest.raises(ValueError):                                           # a value that is not a plain number
        M.detail_point(page.replace(">41.15211<", ">41&deg; 9' N<"), "H-2026-0994")
    wrapped = page.replace(">41.15211<", "><span class=v>41.15211</span><").replace(
        ">-90.21056<", "><span class=v>-90.21056</span><")
    assert M.detail_point(wrapped, "H-2026-0994")["as_written"] == {"Latitude": "41.15211", "Longutude": "-90.21056"}
    blank = page.replace(">41.15211<", "><").replace(">-90.21056<", "><")
    assert M.detail_point(blank, "H-2026-0994") == {}                         # whole, and gives none


def test_a_failed_page_read_keeps_the_record_and_is_read_again(tmp_path):
    class Flaky(Pages):
        cut = True

        def get(self, url, **kw):
            if url.startswith(M.DETAIL_URL.split("{")[0]) and url.endswith("H-2026-0994") and self.cut:
                self.calls.append("PAGE H-2026-0994")
                page = _page("H-2026-0994")
                return Answer(body=page[:page.index("Latitude")].encode())
            return super().get(url, **kw)
    srv = Flaky(SAMPLE.read_bytes())
    code, out = run(tmp_path, file=None, session=srv)
    r = {x["source_record_id"]: x for x in out["records"]}["H-2026-0994"]
    assert r["lat"] is None and out["count"] == len(KEPT)
    st = json.loads((tmp_path / "state.json").read_text())["details"]["H-2026-0994"]
    assert "read_at" not in st and st["failures"] == 1
    srv.cut = False
    srv.calls.clear()
    code, out = run(tmp_path, file=None, session=srv, at="2026-12-22T02:00:00Z")    # an hour on: read again
    assert "PAGE H-2026-0994" in srv.calls
    r = {x["source_record_id"]: x for x in out["records"]}["H-2026-0994"]
    assert (r["lat"], r["lon"]) == (41.15211, -90.21056)


def test_a_coordinate_cell_that_is_neither_blank_nor_a_number_is_a_failed_read():
    page = _page("H-2026-0994")
    for la, lo in (("", "unavailable"), ("unavailable", ""), ("unavailable", "unavailable"), ("41.15211", "n/a")):
        with pytest.raises(ValueError):
            M.detail_point(page.replace(">41.15211<", f">{la}<").replace(">-90.21056<", f">{lo}<"), "H-2026-0994")
    assert M.detail_point(page.replace(">41.15211<", "><").replace(">-90.21056<", "><"), "H-2026-0994") == {}


# ---------------------------------------------------------------- who speaks (kind_of)

def _call(caller="", rep="", party="", cause="", narrative="", number="H-2016-1059") -> dict:
    """The record of a sample incident with invented caller, Caller Represents, responsible party and narrative."""
    rows = _with(number, **{"Caller": caller, "Caller Represents": rep, "Name ": party, "Cause of Release": cause,
                            "Narrative": narrative})
    return M.make_record(number, {"rows": rows, "number": number, "last_in_file_at": AT}, AT)


def test_the_sample_by_who_speaks(good):
    recs = good[0]
    assert recs["H-2016-1059"]["raw"]["record_kind_basis"].startswith(
        "IEMA's record of the responsible party's own report: ")               # Caller Represents is the party
    assert recs["H-2020-0852"]["raw"]["record_kind_basis"].startswith("IEMA's record of an official's report: ")
    assert set(good[1]["meta"]["record_kind_undecided"]) <= set(recs)
    kinds = good[1]["meta"]["record_kinds"]
    assert kinds == {"agency_record": len(recs), "complaint": 0}


def test_an_anonymous_or_unconfirmed_complaint_is_a_complaint_that_reaches_no_water():
    told = _call("Pat Example", "IEPA", "Unknown",
                 "Anonymous complaint stated the company was pumping manure into Example Creek. This has not been "
                 "confirmed.", "Some of the product went into Example Creek.")
    assert told["farm"]["record_kind"] == "complaint" and told["farm"]["water_reached"] == "not stated"
    assert told["waterbody_text"] is None and "water_reached_words" not in told["farm"]
    assert "went into Example Creek" in told["raw"]["_water_words"]
    assert told["raw"]["record_kind_basis"] == ("Complaint. The record gives a third party's account: \"Anonymous "
                                                "complaint stated the company was pumping manure into Example Creek\".")
    assert S.farm_complaint(told)
    # the same official's own call of a release keeps IEMA's record and its water
    own = _call("Pat Example", "IEPA", "Example Dairy", "A valve was left open and manure entered Example Creek.",
                "Some of the product went into Example Creek.")
    assert own["farm"]["record_kind"] == "agency_record" and own["farm"]["water_reached"] == "yes"
    assert own["waterbody_text"] == "Example Creek" and "_record_kind_undecided" not in own["raw"]
    # an anonymous caller is a third party whomever he names as his employer
    anon = _call("Lee Example (Anonymous)", "Example Pork Farm", "Example Pork Farm",
                 "The company is draining the lagoon into a creek.")
    assert anon["farm"]["record_kind"] == "complaint"


def test_a_citizen_caller_is_a_complaint_unless_the_caller_is_the_responsible_party():
    other = _call("Pat Sample", "Private Citizen", "Example Hog Farm", "Lagoon overflow",
                  "Caller stated the farm's lagoon is overflowing into a ditch.")
    assert other["farm"]["record_kind"] == "complaint"
    same = _call("Pat Example", "Citizen", "Pat Example", "Lagoon overflow", "Caller is pumping the ditch out.")
    assert same["farm"]["record_kind"] == "agency_record"
    assert same["raw"]["record_kind_basis"].startswith("IEMA's record of the responsible party's own report: ")
    # a citizen caller is the party only by the whole name; then only the narrative's own words make it his report
    assert _call("Toby Example", "Private citizen", "Tony Example", "Rainwater overfilled the lagoon")[
        "farm"]["record_kind"] == "complaint"
    assert _call("Toby Example", "Private citizen", "Tony Example", "Rainwater overfilled the lagoon",
                 "Caller will be repairing the leak himself tomorrow.")["farm"]["record_kind"] == "agency_record"


def test_a_caller_for_himself_beside_a_third_partys_words():
    neighbour = _call("Pat Example", "himself", "Unknown", "spreading manure on field",
                      "The neighbor's farm land is directly north of the caller's house.")
    assert neighbour["farm"]["record_kind"] == "complaint"
    # the responsible party calling for himself: his neighbours' wells are no third party's account
    own = _call("Pat Example", "Calling on his own behalf", "Pat Example", "Manure ran into a drainage ditch.",
                "Caller advised that his neighbors have taken their wells out of service.")
    assert own["farm"]["record_kind"] == "agency_record" and "_record_kind_undecided" not in own["raw"]
    # a denied complaint is none; who called is then not said: kept, undecided
    quiet = _call("Pat Example", "self", "Unknown", "hose break", "There were no complaints from neighbors.")
    assert quiet["farm"]["record_kind"] == "agency_record" and quiet["raw"]["_record_kind_undecided"]


def test_an_officials_report_of_a_suspected_release_and_a_call_with_no_speaker_stay_undecided():
    suspected = _call("Sgt. Lee Example", "IDNR Conservation Police", "Unknown", "Possible release from a hog farm",
                      "Caller advised that a suspected hog waste release has caused a fish kill in Example Creek.")
    assert suspected["farm"]["record_kind"] == "agency_record"
    assert suspected["raw"]["_record_kind_undecided"] == ("an official's report of a release given as suspected or "
                                                          "possible")
    blank = _call("", "", "", "Lagoon overflow", "IEPA, REG 6")
    assert blank["farm"]["record_kind"] == "agency_record" and blank["raw"]["_record_kind_undecided"]


def test_same_party():
    assert M.same_party("E3X LLC", "E3X") and M.same_party("Sample Spreading", "SampleSpreading")
    assert M.same_party("PAT EXAMPLE/EXAMPLE PORK FARM", "EXAMPLE PORK FARM")
    assert not M.same_party("Pat Example", "Unknown") and not M.same_party("self", "self")
    assert not M.same_party("Example Farms", "Other Farms")


@pytest.mark.parametrize("rep, narrative, kind, undecided", [
    # an official body's caller who passes on a third party's account
    ("IEPA", "Caller received a complaint from a neighbor that the farm is pumping manure into Example Creek.",
     "complaint", False),
    ("Example County Sheriff", "A neighbor called the sheriff to say manure is running into Example Creek.",
     "complaint", False),
    # beside a third party's word that does not speak: kept, undecided
    ("Example County Sheriff", "Owner has hired local farmers or neighbors for the cleanup.", "agency_record", True),
    # the official's own call
    ("Example Fire Department", "Trailer turned over and manure ran into Example Creek.", "agency_record", False),
    ("Example County EMA", "Trailer turned over and manure ran into Example Creek.", "agency_record", False),
    ("Example County Sheriff", "Deputy saw manure in Example Creek. A fish kill has not been confirmed.",
     "agency_record", False),
    ("Example River Water Sanitation Commission", "Manure washed into Example Creek.", "agency_record", False),
    # a livestock commission company is no public body
    ("Example Livestock Commission Co.", "Manure washed into the ditch.", "agency_record", True),
])
def test_an_official_callers_report_reads_third_party_words_first(rep, narrative, kind, undecided):
    r = _call("Lee Sample", rep, "Unknown", "trailer overturned", narrative)
    assert r["farm"]["record_kind"] == kind
    assert bool(r["raw"].get("_record_kind_undecided")) == undecided
    if kind == "complaint":
        assert r["farm"]["water_reached"] == "not stated" and r["waterbody_text"] is None
    if rep.startswith("Example Livestock"):
        assert not r["raw"]["record_kind_basis"].startswith("IEMA's record of an official's report")


@pytest.mark.parametrize("cause, narrative", [
    ("Possible release from a hog farm", "Fish kill in Example Creek."),
    ("Probable release from a hog farm", "Fish kill in Example Creek."),
    ("May be from a hog farm", "Fish kill in Example Creek."),
    ("unknown", "Caller advised that a suspected hog waste release from Example Pork has caused a fish kill in Example "
                "Creek."),
])
def test_an_officials_report_of_a_suspected_source_is_undecided(cause, narrative):
    r = _call("Sgt. Lee Sample", "IDNR Conservation Police", "Example Pork", cause, narrative)
    assert r["farm"]["record_kind"] == "agency_record"
    assert r["raw"]["_record_kind_undecided"] == "an official's report of a release given as suspected or possible"
    plain = _call("Sgt. Lee Sample", "IDNR Conservation Police", "Example Pork", "valve left open",
                  "Fish kill in Example Creek.")
    assert "_record_kind_undecided" not in plain["raw"]


@pytest.mark.parametrize("narrative", ["Caller advised the amount released has not been confirmed.",
                                       "A fish kill has not been confirmed.",
                                       "Caller does not wish to remain anonymous.",
                                       "There have not been any complaints from the nearby residents."])
def test_a_hedge_on_the_amount_or_a_fish_kill_or_a_denial_keeps_the_partys_own_report(narrative):
    r = _call("Lee Sample", "Example Pork", "Example Pork", "hose break", narrative)
    assert r["farm"]["record_kind"] == "agency_record"
    assert r["raw"]["record_kind_basis"].startswith("IEMA's record of the responsible party's own report")
    # the same words about a complaint or a report are a third party's account
    told = _call("Lee Sample", "Example Pork", "Example Pork", "hose break",
                 "The complaint has not been confirmed. Manure ran into Example Creek.")
    assert told["farm"]["record_kind"] == "complaint"


@pytest.mark.parametrize("narrative, kind", [
    ("Caller is contractor.", "agency_record"),
    ("Caller is a contractor working for the neighbor; he saw manure in the creek.", "complaint"),
    ("Caller is the owner of the property next to the hog farm. Manure is running into his pond.", "complaint"),
    ("Runoff from horse manure stored on the caller's parents property.", "agency_record"),
    ("Caller will be repairing the leak himself tomorrow.", "agency_record"),
    ("Caller did not see the spill himself, a man down the road told him manure is in the creek.", "complaint"),
])
def test_a_caller_who_speaks_for_the_party(narrative, kind):
    r = _call("Lee Sample", "", "Unknown", "", narrative)
    assert r["farm"]["record_kind"] == kind
    if kind == "agency_record":
        assert r["raw"]["record_kind_basis"].startswith("IEMA's record of the responsible party's own report")


@pytest.mark.parametrize("rep", ["Neighbor", "Anonymous", "Resident"])
def test_a_caller_represents_value_that_is_a_third_party(rep):
    assert _call("Lee Sample", rep, "Example Pork Farm", "", "Manure is running into the creek.")[
        "farm"]["record_kind"] == "complaint"
    assert _call("Lee Sample", "Example Pork Farm", "Example Pork Farm", "", "Manure is running into the creek.")[
        "farm"]["record_kind"] == "agency_record"


def test_a_caller_for_himself_who_tells_of_others_acts_or_a_later_third_party_word():
    others = _call("Lee Sample", "himself", "Unknown", "emptying onto field",
                   "He stated they are dumping the material on frozen ground.")
    assert others["farm"]["record_kind"] == "complaint"
    later = _call("Lee Sample", "himself", "Unknown", "manure",
                  "There have been no complaints but the neighbor says manure is in the creek.")
    assert later["farm"]["record_kind"] == "complaint"
    denied = _call("Lee Sample", "himself", "Unknown", "manure", "There have been no complaints from the neighbors.")
    assert denied["farm"]["record_kind"] == "agency_record" and denied["raw"]["_record_kind_undecided"]


def test_same_party_place_words_and_a_citizen_by_the_whole_name():
    assert not M.same_party("Spring Lake Homeowners Association", "Spring Lake Pork")
    assert M.same_party("SAMPLE RIDGE PRIMARY AB FARMS", "SAMPLE RIDGE AB FARMS INC.")
    assert not M.same_party("Pat Example", "Example Brothers Farm", whole=True)
    citizen = _call("Pat Example", "Private Citizen", "Example Brothers Farm", "",
                    "Manure is running into the creek from the farm across the road.")
    assert citizen["farm"]["record_kind"] == "complaint"
    # the responsible party's name matched, but the narrative gives another's farm as the source
    other = _call("Lee Sample", "Example Pork", "Example Pork", "", "The neighbor's manure flowed into our creek.")
    assert other["farm"]["record_kind"] == "complaint"


def test_an_anonymous_callers_basis_quotes_the_row_not_the_name():
    r = _call("Lee Sample (Anonymous)", "Example Pork Farm", "Example Pork Farm", "",
              "caller again wishes to remain anonymous. The company is draining the lagoon into a creek.")
    assert r["farm"]["record_kind"] == "complaint"
    assert r["raw"]["record_kind_basis"] == ('Complaint. The record gives a third party\'s account: "caller again '
                                             'wishes to remain anonymous".')
    assert "Lee Sample" not in r["raw"]["record_kind_basis"] and r["raw"]["caller"] == "Lee Sample (Anonymous)"


def test_a_third_party_who_was_told_does_not_speak():
    # the caller's citizen value decides the basis; the homeowners who were advised are no speaker
    told = _call("Pat Sample", "Private Citizen", "To be determined", "manure",
                 "Caller is reporting a possible release of hog manure to a residential lake. This has happened before "
                 "and the homeowners were advised to make a report if it happened again.")
    assert told["farm"]["record_kind"] == "complaint"
    assert "homeowners were advised" not in told["raw"]["record_kind_basis"]
    # a homeowner who reports speaks
    said = _call("Pat Sample", "", "Unknown", "manure", "The homeowner reported manure running into the lake.")
    assert said["farm"]["record_kind"] == "complaint"
    assert "homeowner reported" in said["raw"]["record_kind_basis"]
