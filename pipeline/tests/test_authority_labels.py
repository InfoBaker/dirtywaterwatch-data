"""Our authority labels read as the agency and its product (2026-12-08).

A record's authority is our label for who publishes it and in what; the site prints it first in every citation
("Source: <authority> via <feed name>, record ..."). Two ingesters wrote how they read the source into it:
dc_water_sso "DC Water, Sanitary Sewer dashboard data file" (36 records) and ri_dem_cyano "RIDEM and RIDOH
cyanobacteria advisories (RIDEM advisories layer)" (25). They now read "DC Water (Sanitary Sewer Dashboard)" and
"Rhode Island Department of Environmental Management and Department of Health (cyanobacteria advisories dashboard)";
on 2026-12-09 RIDEM's dropped "dashboard", the medium, with its feed row's name ("... (cyanobacteria advisories)").

The label is in no id: event_id is source_id + source_record_id (common.event), dc_water_sso.row_id hashes the street
names and gallons, ri_dem_cyano's record id is the OBJECTID; no dedupe key or model cache reads it. It is in one cache
key: status.record_hash, the placement cache's, covers the whole record, so a relabel is one miss for each record the
cache holds (those that began more than PLACEMENT_CACHE_DAYS ago), placed again by the rules-only resolver: on the
runner's files of 2026-12-08, 1,012 misses (DC 36, RI 16, New Hampshire 960) and no model call. Both modules keep
records the source no longer lists; those take the current label when the module next runs, so stored history needs no
re-read and no edit of the saved state.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import common  # noqa: E402
from build import status as S  # noqa: E402
from export import csv as CSV  # noqa: E402
from ingest import dc_water_sso as DC  # noqa: E402
from ingest import ri_dem_cyano as RI  # noqa: E402
from tests.test_source_public_names import technical  # noqa: E402

OLD = {DC: "DC Water, Sanitary Sewer dashboard data file",
       RI: "RIDEM and RIDOH cyanobacteria advisories (RIDEM advisories layer)"}
# RIDEM's dropped "dashboard" on 2026-12-09 with its feed row's name (a medium word: tests/test_registry_names_2.py)
NEW = {DC: "DC Water (Sanitary Sewer Dashboard)",
       RI: "Rhode Island Department of Environmental Management and Department of Health (cyanobacteria advisories)"}
ACCESS_WORDS = re.compile(r"\b(?:layers?|PDFs?|data files?|feeds?|APIs?|pages?|tables?|sheets?|views?|downloads?|"
                          r"ArcGIS|REST|CSV)\b", re.I)

# invented rows in DC Water's own file shape (no real premise id or house); their ids were computed by the module
# before the label changed (data main d18121be) and must not move: they are /event/<id>/ addresses
SSO_CSV = ("PremiseNo,Date Reported,SpillVolInGal,Location,Description\r\n"
           "9999991,2025-10-20 09:08:00.0000000,40,12 EXAMPLE AVE NE,Sample overflow\r\n"
           "9999992,2026-01-20 00:44:24.6070000,833333,@SAMPLE PKWY @MARYLAND LINE NW,Sample collapse\r\n"
           "9999993,2024-01-12 09:24:00.0000000,700,7 KENT ST NW,SSO @ 7 Kent St\r\n")
DC_IDS = ["dc-water-sso:2025-10-20T09:08:00-a094b842", "dc-water-sso:2026-01-20T00:44:24.607-12e337ab",
          "dc-water-sso:2024-01-12T09:24:00-b28bba01"]


@pytest.mark.parametrize("mod", [DC, RI], ids=["dc", "ri"])
def test_the_labels_name_the_agency_and_its_product(mod):
    assert mod.AUTHORITY == NEW[mod] != OLD[mod]
    assert technical(mod.AUTHORITY, mod.SOURCE_ID) == [] and ACCESS_WORDS.findall(mod.AUTHORITY) == []
    assert technical(OLD[mod], mod.SOURCE_ID)                     # the old labels failed the registry names' own rule


def feed_name(mod) -> str:
    return CSV.source_labels([], [{"source_id": mod.SOURCE_ID, "registry_ids": [mod.SOURCE_ID]}],
                             list(S.load_registry().values()))[mod.SOURCE_ID]


def words(s: str) -> set[str]:
    return {w.lower().rstrip("s") for w in re.findall(r"[A-Za-z0-9]+", s)} - {"and", "of", "the"}


def test_ri_the_label_says_every_word_of_the_feeds_name():
    """The site drops "via <feed name>" only when the authority says every word of the name (site/src/lib/
    citation-who.ts): RIDEM's label names the advisories as the feed's row does, so its citation is the label alone."""
    assert words(feed_name(RI)) <= words(RI.AUTHORITY), (feed_name(RI), RI.AUTHORITY)


def test_dc_the_aside_is_said_by_the_feeds_name():
    """DC Water's feed name says more than the label ("sanitary sewer overflows"), so the citation keeps "via <feed
    name>" and leaves out the label's aside, which the name repeats: "DC Water via DC Water Sanitary Sewer Dashboard:
    sanitary sewer overflows"."""
    aside = re.search(r"\(([^()]+)\)$", DC.AUTHORITY).group(1)
    assert words(aside) <= words(feed_name(DC)) and not words(feed_name(DC)) <= words(DC.AUTHORITY)


def test_dc_ids_do_not_move_and_do_not_read_the_label(monkeypatch):
    rows, bad = DC.parse(SSO_CSV)
    assert bad == 0
    recs = DC.to_records(rows, "2026-12-08T12:00:00Z")
    assert [r["event_id"] for r in recs] == DC_IDS
    assert {r["authority"] for r in recs} == {NEW[DC]}
    monkeypatch.setattr(DC, "AUTHORITY", OLD[DC])
    assert [r["event_id"] for r in DC.to_records(rows, "2026-12-08T12:00:00Z")] == DC_IDS


def test_dc_a_row_kept_from_an_earlier_file_takes_the_current_label():
    rows, _ = DC.parse(SSO_CSV)
    prev = {"records": [{**r, "authority": OLD[DC]} for r in DC.to_records(rows, "2026-11-01T00:00:00Z")]}
    now = DC.to_records(rows[1:], "2026-12-08T12:00:00Z")
    kept = DC.carry_forward(prev, now, "2026-12-08T12:00:00Z")
    assert [r["event_id"] for r in kept] == DC_IDS[:1]
    assert kept[0]["authority"] == NEW[DC] and kept[0]["raw"]["not_listed_since"] == "2026-12-08T12:00:00Z"
    # everything else of the kept record is as saved
    assert {k: v for k, v in kept[0].items() if k not in ("authority", "raw")} == \
        {k: v for k, v in prev["records"][0].items() if k not in ("authority", "raw")}


def feature(oid: int, code: str, posted: int, lifted: int | None = None) -> dict:
    return {"attributes": {"OBJECTID": oid, "WaterbodyN": "Sample Pond", "Town": 30, "F2024_Advis": code,
                           "AdvisoryPo": posted, "AdvisoryL": lifted, "MoreInfo": None},
            "geometry": {"x": -71.5, "y": 41.8}}


def test_ri_ids_do_not_move_and_a_record_gone_from_the_layer_takes_the_current_label(tmp_path, monkeypatch):
    """One advisory still in the layer, one that left it in an earlier file with the old label: both keep their ids
    (ri-dem-cyano:<OBJECTID>), both carry the current label, and the gone one keeps the rest of its saved record."""
    gone = common.event(source_id=RI.SOURCE_ID, source_record_id="40", event_type="hab_advisory",
                        status="advisory_lifted", started_at="2025-07-01T10:00:00-04:00",
                        ended_at="2025-08-01T10:00:00-04:00", time_precision="minute", authority=OLD[RI],
                        source_url=RI.PAGE_URL, raw={"OBJECTID": 40, "WaterbodyN": "Sample Reservoir"})
    (tmp_path / f"{RI.SOURCE_ID}.json").write_text(json.dumps({"source_id": RI.SOURCE_ID, "records": [gone]}))
    feats = [feature(53, "C", 1783000000000)]

    class Answer:
        def __init__(self, js):
            self.js, self.content = js, json.dumps(js).encode()

        def raise_for_status(self):
            return None

        def json(self):
            return self.js

    monkeypatch.setattr(RI, "http_get", lambda url, **kw: Answer(
        {"features": feats} if url.endswith("/query") else {"fields": [], "editingInfo": {}}))
    monkeypatch.setattr(RI, "save_raw", lambda *a, **k: None)
    monkeypatch.setattr(RI, "place", lambda *a, **k: ([], "none", {}))
    for mod in (common, RI):
        monkeypatch.setattr(mod, "EVENTS_DIR", tmp_path)
    assert RI.main() == 0
    out = {r["event_id"]: r for r in json.loads((tmp_path / f"{RI.SOURCE_ID}.json").read_text())["records"]}
    assert sorted(out) == ["ri-dem-cyano:40", "ri-dem-cyano:53"]
    assert {r["authority"] for r in out.values()} == {NEW[RI]}
    kept = out["ri-dem-cyano:40"]
    assert kept["raw"]["gone_from_layer_since"] and kept["status"] == "advisory_lifted"
    assert {k: v for k, v in kept.items() if k not in ("authority", "raw")} == \
        {k: v for k, v in gone.items() if k not in ("authority", "raw")}


def test_the_status_build_reads_the_label_for_words_only():
    """record_hash, the placement cache's key for a record, covers the whole record: a new label is a miss, never a new
    id. Nothing else in the status build keys on the authority."""
    rec = common.event(source_id=RI.SOURCE_ID, source_record_id="53", event_type="hab_advisory", authority=OLD[RI])
    assert S.record_hash(rec) != S.record_hash({**rec, "authority": NEW[RI]})
    assert rec["event_id"] == {**rec, "authority": NEW[RI]}["event_id"] == "ri-dem-cyano:53"


# ---------------------------------------------------------------- New Hampshire's permittees (ingest/nh_permittees.py)
# The four permittees' labels named the medium ("History of CSO Occurrences PDF", "CSO Discharge Notification page",
# "CSO page, monthly summary table", "... Overflows page"); they now name each publication as its permittee titles it.

from ingest import nh_permittees as NH  # noqa: E402

NH_OLD = {"nashua": "City of Nashua Wastewater Department (History of CSO Occurrences PDF)",
          "manchester": "City of Manchester EPD (CSO Discharge Notification page)",
          "portsmouth": "City of Portsmouth DPW (CSO page, monthly summary table)",
          "exeter": "Town of Exeter DPW (Combined Sewer & Sanitary Sewer Overflows page)"}
NH_NEW = {"nashua": "City of Nashua Wastewater Department (History of CSO Occurrences)",
          "manchester": "City of Manchester EPD (CSO Discharge Notification)",
          "portsmouth": "City of Portsmouth DPW (Summary of Combined Sewer Overflow Events)",
          "exeter": "Town of Exeter DPW (Combined Sewer & Sanitary Sewer Overflows)"}
T = "2026-12-08T12:00:00Z"


def test_nh_labels_name_each_permittees_publication():
    assert {k: p["authority"] for k, p in NH.PERMITTEES.items()} == NH_NEW
    for label in NH_NEW.values():
        assert technical(label, NH.SOURCE_ID) == [] and ACCESS_WORDS.findall(label) == []
    assert all(ACCESS_WORDS.findall(label) for label in NH_OLD.values())


def test_nh_every_record_kept_or_read_takes_its_permittees_label_and_keeps_its_id():
    """A permittee read today, one whose read failed (all its records kept) and Nashua's rows the PDF no longer lists:
    every record carries its permittee's current label; the ids and the rest of each record are as saved."""
    def rec(key, rid, label):
        return {**NH._ev(key, rid, event_type="cso", status="ended", started_at="2026-08-03T00:00:00-04:00",
                         raw={"row": rid}), "authority": label}
    prev = [rec("nashua", "2014-06-01:006", NH_OLD["nashua"]), rec("portsmouth", "2026-07:010A", NH_OLD["portsmouth"]),
            rec("exeter", "cso:2026-05-01", NH_OLD["exeter"])]
    new = {"nashua": [NH._ev("nashua", "2026-08-03:004", event_type="cso", status="ended",
                             started_at="2026-08-03T00:00:00-04:00", raw={"row": "x"})],
           "exeter": [NH._ev("exeter", "cso:2026-05-01", event_type="cso", status="ended",
                             started_at="2026-05-01T00:00:00-04:00", raw={"row": "y"})]}
    saved = json.loads(json.dumps(prev))
    records, meta = NH.assemble({"ok": True, "records": prev, "meta": {}}, new, {"portsmouth": "HTTP 503"}, T)
    by = {r["event_id"]: r for r in records}
    assert sorted(by) == ["nh-permittees:exeter:cso:2026-05-01", "nh-permittees:nashua:2014-06-01:006",
                          "nh-permittees:nashua:2026-08-03:004", "nh-permittees:portsmouth:2026-07:010A"]
    assert {r["event_id"]: r["authority"] for r in records} == {
        e: NH_NEW[e.split(":")[1]] for e in by}
    for old in saved:
        if old["event_id"] == "nh-permittees:exeter:cso:2026-05-01":
            continue                                   # read again today: the new record replaces it
        got = by[old["event_id"]]
        assert {k: v for k, v in got.items() if k not in ("authority", "raw")} == \
            {k: v for k, v in old.items() if k not in ("authority", "raw")}
    assert meta["partial_failures"]["portsmouth"]["event_id_prefix"] == "nh-permittees:portsmouth:"


# ---------------------------------------------------------------- every reader's authority (2026-12-09, fix round)
# The second name pass took the medium words out of the registry names (tests/test_source_public_names.py, "medium
# word": page, website, table, dashboard ...). An authority prints first in every citation of its records, so a medium
# word left there still reached the reader: its review found Pennsylvania's "HAB dashboard" (P2), and a scan of every
# reader found six more: San Diego's "(table of events USIBWC reported)", Idaho's "(CyanoHAB Risk Data Table)", MWRD's
# "(Reversals to Lake Michigan table)", Somerville's "CSO discharge table", Camden's "CSO Status page" and Vermont's
# "on the VT DEC Sewage Overflows page". Each now names what was published, in its feed's name's words where the feed
# names the product (tests/test_registry_names_2.py CITED pins each citation). Two kinds stay: a table named as a part of
# a filed report, a pinpoint as "Table 2-7" is (PINPOINTS), and an agency's own Dashboard title on its own feeds
# (tests/test_source_public_names.py ALLOWED_TITLES).

import ast  # noqa: E402

from ingest import ca_sd_tijuana_table as SD  # noqa: E402
from ingest import ms_jxn_sewer_quarterly as MS  # noqa: E402
from ingest import pa_habs_beaches as PA  # noqa: E402
from ingest import tn_memphis_cd_quarterly as TN  # noqa: E402
from ingest import vt_dec as VT  # noqa: E402

INGEST = Path(__file__).resolve().parents[1] / "ingest"
ROOT = Path(__file__).resolve().parents[2]
# (module, the string it writes) -> why the table it names stays: a part of the filed report, cited
PINPOINTS = {
    ("ms_jxn_sewer_quarterly", MS.AUTHORITY): "Appendix A's SSO tables of the quarterly report to the court",
    ("ms_jxn_sewer_quarterly", "SSO tables"): "the same, for the SSO records",
    ("ms_jxn_sewer_quarterly", "prohibited bypass tables"): "Appendix A's prohibited bypass tables, for the bypasses",
    ("tn_memphis_cd_quarterly", TN.AUTHORITY): "the SSO events table of the consent-decree quarterly report, Section "
                                               "VIII.24 (the report: 'The table included in this report provides ...')",
}


def authority_strings(path: Path) -> tuple[str | None, list[tuple[int, str]]]:
    """(the module's SOURCE_ID, each string it can write into a record's authority, with its line): the value of an
    authority= keyword, of an "authority" dict entry or item, of a constant named *AUTH*, and of the names those use
    (two levels). It reads the source, so a reader that writes no record today is read too."""
    tree = ast.parse(path.read_text())
    consts: dict[str, list[ast.AST]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    consts.setdefault(t.id, []).append(node.value)
    sid = next((v.value for v in consts.get("SOURCE_ID", []) if isinstance(v, ast.Constant)), None)

    def strings(node: ast.AST, depth: int = 0):
        for n in ast.walk(node):
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                yield n.lineno, n.value
            elif isinstance(n, ast.Name) and depth < 2:
                for v in consts.get(n.id, []):
                    yield from strings(v, depth + 1)

    roots: list[ast.AST] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and "AUTH" in t.id.upper():
                    roots.append(node.value)
                elif isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value == "authority":
                    roots.append(node.value)
        elif isinstance(node, ast.keyword) and node.arg and "authority" in node.arg:
            roots.append(node.value)
        elif isinstance(node, ast.Dict):
            roots += [v for k, v in zip(node.keys, node.values)
                      if isinstance(k, ast.Constant) and isinstance(k.value, str) and "authority" in k.value]
    return sid, sorted({x for r in roots for x in strings(r)})


def _medium(text: str, sid: str | None) -> list[str]:
    return [h for h in technical(text, sid) if h.startswith("medium word:")]


def test_no_reader_writes_a_medium_word_into_an_authority():
    found = {}
    for p in sorted(INGEST.rglob("*.py")):
        sid, strings = authority_strings(p)
        for line, s in strings:
            if _medium(s, sid) and (p.stem, s) not in PINPOINTS:
                found[f"{p.relative_to(INGEST)}:{line}"] = (s, _medium(s, sid))
    assert found == {}


def test_the_scan_reads_what_the_readers_write():
    """Not an empty scan: it finds the labels of this file's readers, and each pinpoint is still written (an exemption
    that names nothing any more is taken out)."""
    got = {p.stem: {s for _, s in authority_strings(p)[1]} for p in INGEST.rglob("*.py")}
    assert {DC.AUTHORITY} <= got["dc_water_sso"] and {RI.AUTHORITY} <= got["ri_dem_cyano"]
    assert {PA.HAB_AUTHORITY, PA.BEACH_AUTHORITY} <= got["pa_habs_beaches"] and SD.AUTHORITY in got["ca_sd_tijuana_table"]
    assert set(VT.ASIDES.values()) <= got["vt_dec"]
    assert [k for k in PINPOINTS if k[1] not in got[k[0]]] == []
    assert all(_medium(s, None) for _, s in PINPOINTS)                  # each one needs its exemption


def test_no_source_row_maps_a_medium_word_into_an_authority():
    """The generic readers take a record's authority from its source row's field map (fetch.record.authority)."""
    import yaml
    found = {}
    for p in sorted((ROOT / "data" / "sources").glob("*.yaml")):
        spec = ((yaml.safe_load(p.read_text()) or {}).get("fetch") or {}).get("record") or {}
        a = spec.get("authority") if isinstance(spec, dict) else None
        text = a.get("const") if isinstance(a, dict) else None
        if isinstance(text, str) and _medium(text, p.stem):
            found[p.stem] = text
    assert found == {}


T_FIX = "2026-12-09T18:00:00Z"
VT_ALERT = {"Facility Name": "Sample WWTF", "Town": "Rutland", "Location Description": "CSO 003, Sample Street",
            "Receiving Waters": "Otter Creek", "ID": "99001", "Date/Time Submission Entered": "7/1/2026 9:15:00 AM"}
VT_REPORT = {"View": "View [nForm.aspx?id=1]", "Wastewater Treatment Facility": "Sample WWTF", "Submission Number": "88001",
             "Start Date": "07/01/2026", "End Date": "07/01/2026", "Start/End Times": "8:00 am to 9:30 am",
             "Start Time": "8:00 am", "End Time": "9:30 am", "Estimated Volume (gallons)": "1,000",
             "Location": "CSO 003", "Waterbody": "Otter Creek", "Nature of Incident": "Combined sewer overflow",
             "Municipality": "Rutland", "ID": "77001"}
VT_FORMER = {"alert": "Sample WWTF (operator public alert on the VT DEC Sewage Overflows page; not yet reviewed by DEC)",
             "pending": "Sample WWTF (incident report on the VT DEC Sewage Overflows page; pending DEC review)",
             "reviewed": "Sample WWTF (incident report on the VT DEC Sewage Overflows page; reviewed by DEC)"}
# the evening of 2026-12-09 the feed's name came to say whose the reports are and both products, and the asides no
# longer name the department ("filed with VT DEC" that day): tests/test_vt_dec_citations.py
VT_NOW = {"alert": "Sample WWTF (operator public alert; not yet reviewed by DEC)",
          "pending": "Sample WWTF (incident report; pending DEC review)",
          "reviewed": "Sample WWTF (incident report; reviewed by DEC)"}


def vt_records() -> dict[str, dict]:
    n = VT.Normaliser(T_FIX)
    return {"alert": n.alert(dict(VT_ALERT)), "pending": n.incident(dict(VT_REPORT), "pending"),
            "reviewed": n.incident(dict(VT_REPORT), "reviewed"), "cso": n.incident(dict(VT_REPORT), "cso")}


def test_vt_each_record_says_which_report_it_is():
    """10 V.S.A. § 1295: the operator files a public alert and an incident report with DEC, which posts them; the feed's
    name says whose they are (tests/test_vt_dec_citations.py)."""
    got = {k: r["authority"] for k, r in vt_records().items()}
    assert got == {**VT_NOW, "cso": VT_NOW["reviewed"]}
    assert [a for a in got.values() if technical(a, VT.SOURCE_ID)] == []
    assert all(_medium(a, VT.SOURCE_ID) for a in VT_FORMER.values())


def test_vt_a_record_kept_from_an_earlier_file_takes_the_current_label():
    """The reader reads the last 30 days and keeps every earlier record (merge): those keep their ids and everything
    else, and take the current label once, so the 3,434 records of the export of 2026-12-09 08:57Z need no re-read."""
    recs = vt_records()
    prev = [{**recs[k], "authority": VT_FORMER[k]} for k in ("alert", "pending", "reviewed")]
    prev.append({**recs["cso"], "event_id": "vt-dec:incident:77002", "source_record_id": "incident:77002",
                 "authority": VT_FORMER["reviewed"]})
    prev[1] = {**prev[1], "event_id": "vt-dec:pending:88009", "source_record_id": "pending:88009",
               "raw": {**prev[1]["raw"], "Submission Number": "88009", "Start Date": "06/01/2026"},
               "started_at": "2026-06-01T08:00:00-04:00", "discharger_name": "Other WWTF",
               "authority": VT_FORMER["pending"].replace("Sample", "Other")}
    saved = json.loads(json.dumps(prev))
    out = {r["event_id"]: r for r in VT.merge(prev, [], T_FIX)}
    assert sorted(out) == sorted(r["event_id"] for r in saved)
    assert {e: r["authority"] for e, r in out.items()} == {
        r["event_id"]: r["authority"].replace(" on the VT DEC Sewage Overflows page", "") for r in saved}
    for old in saved:
        assert {k: v for k, v in out[old["event_id"]].items() if k not in ("authority", "raw")} == \
            {k: v for k, v in old.items() if k not in ("authority", "raw")}


def test_vt_a_label_it_does_not_know_is_left_as_written():
    rec = {**vt_records()["reviewed"], "authority": "Sample WWTF (a note of its own)"}
    assert VT.merge([rec], [], T_FIX)[0]["authority"] == "Sample WWTF (a note of its own)"


def test_sd_a_row_gone_from_the_table_keeps_its_record_with_the_current_label():
    """The San Diego reader keeps a record whose row left the table (raw._missing_from_table_since); it takes the
    current label, and nothing else of it changes."""
    old = common.event(source_id=SD.SOURCE_ID, source_record_id="2024-06-17-goat-canyon-abc123", event_type="sso",
                       status="ended", started_at="2024-06-17", ended_at="2024-09-16", time_precision="day",
                       authority="San Diego Regional Water Quality Control Board (table of events USIBWC reported)",
                       source_url=SD.PAGE_URL, raw={"named_water": "Goat Canyon"})
    saved = json.loads(json.dumps(old))
    recs, stats = SD.build([], T_FIX, [old], {})
    assert stats["kept_missing_from_table"] == 1 and len(recs) == 1
    assert recs[0]["authority"] == SD.AUTHORITY == ("San Diego Regional Water Quality Control Board (USIBWC Spill "
                                                    "Events and Transboundary Flow Events from Mexico)")
    assert recs[0]["raw"]["_missing_from_table_since"] == T_FIX
    assert {k: v for k, v in recs[0].items() if k not in ("authority", "raw")} == \
        {k: v for k, v in saved.items() if k not in ("authority", "raw")}


def test_pa_a_hab_record_carries_the_departments_label():
    """Pennsylvania's records are built again from the season's samples at each read: none is kept with an old label."""
    def s(day, level):
        return {"Waterbody": "Sample Lake", "newdateobs": f"{day}:10:00:00", "Response_Level": level,
                "Latitude": 41.0, "Longitude": -77.0}
    eps, _ = PA.hab_episodes([s("02JUN2026", "Advisory (Yellow)"), s("09JUN2026", "No HAB issue detected")])
    rec = PA.hab_record(eps[0])
    assert rec["authority"] == PA.HAB_AUTHORITY == "Pennsylvania Department of Health (harmful algal blooms)"
    assert technical(rec["authority"], PA.HAB_ID) == []
