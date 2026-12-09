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
