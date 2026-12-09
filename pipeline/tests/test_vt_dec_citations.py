"""Vermont's citations name the report each record is, and the department once (2026-12-09, evening).

Vermont DEC posts two products on one page under 10 V.S.A. § 1295: operators' public alerts (§ 1295(b)) and their
incident reports, pending or reviewed by DEC (§ 1295(c)). One reader (ingest/vt_dec.py, source id vt-dec) reads both,
and its feed stands for two registry rows, the alerts' first (build/status.py REGISTRY_ALIASES). The site names a feed
by its first registry row (sourceLabel) and cites a record as "<authority> via <feed name>" (citedWho), so every
incident report was cited "... via VT DEC Public Alerts (untreated discharge alerts)", and every citation named the
department twice: "Rutland (incident report filed with VT DEC; reviewed by DEC) via VT DEC Public Alerts ...".

The feed's first row now carries a name that covers both products, in the page's own words: "VT DEC Public Alerts and
Incident Reports (combined sewer overflows and untreated discharges)", shown as "VT DEC Public Alerts and Incident
Reports" (an aside over four words is left out of a label). Each record's authority says which of them it is and where
DEC's review stands, without naming the department again: "Rutland (incident report; reviewed by DEC) via VT DEC Public
Alerts and Incident Reports".

Separate source ids for the two products were the other way: they would move every record (event_id is source_id +
source_record_id, the /event/<id>/ address), split one feed's health, coverage and history into two, and need the site
to name a feed per record. This way the source id, every record id, the registry rows the feed stands for (ids and
order: coverage reads their states and types) and the incident row's name stay as they were; one registry name and
three asides change. The authority is a record_hash input, so each of the feed's records is placed again once at the
next refresh (3,434 on the export of 2026-12-09 08:57Z); every one of their citations changes, as the via clause of all
of them named the alerts. A record kept from an earlier read takes the current aside (vt_dec.relabel), from either
earlier form.

The citations are the site's rule as of site commit e3ba776c: each pinned here is a golden case of
tests/fixtures/citation-who-golden.json, computed by the site's own citedWho.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import status as S  # noqa: E402
from export import csv as CSV  # noqa: E402
from ingest import vt_dec as VT  # noqa: E402
from tests.test_authority_labels import T_FIX, VT_FORMER, vt_records  # noqa: E402
from tests.test_registry_name_words import GOLDEN, cited_who, label  # noqa: E402
from tests.test_source_public_names import technical  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
ALERTS, REPORTS = "vt-dec-sewage-overflow-public-alerts", "vt-dec-sewage-overflow-incident-reports"
NAME = "VT DEC Public Alerts and Incident Reports (combined sewer overflows and untreated discharges)"
LABEL = "VT DEC Public Alerts and Incident Reports"
# the names and asides of data main 0fe1d276
NAME_BEFORE = "VT DEC Public Alerts (untreated discharge alerts)"
FILED = {"alert": "Sample WWTF (operator public alert filed with VT DEC; not yet reviewed by DEC)",
         "pending": "Sample WWTF (incident report filed with VT DEC; pending DEC review)",
         "reviewed": "Sample WWTF (incident report filed with VT DEC; reviewed by DEC)"}
NOW = {"alert": "Sample WWTF (operator public alert; not yet reviewed by DEC)",
       "pending": "Sample WWTF (incident report; pending DEC review)",
       "reviewed": "Sample WWTF (incident report; reviewed by DEC)"}
# kind -> (citation before, after), for Rutland's records as the site prints them
CITED = {
    "alert": ("Rutland (operator public alert filed with VT DEC; not yet reviewed by DEC) via VT DEC Public Alerts "
              "(untreated discharge alerts)",
              "Rutland (operator public alert; not yet reviewed by DEC) via VT DEC Public Alerts and Incident Reports"),
    "pending": ("Rutland (incident report filed with VT DEC; pending DEC review) via VT DEC Public Alerts (untreated "
                "discharge alerts)",
                "Rutland (incident report; pending DEC review) via VT DEC Public Alerts and Incident Reports"),
    "reviewed": ("Rutland (incident report filed with VT DEC; reviewed by DEC) via VT DEC Public Alerts (untreated "
                 "discharge alerts)",
                 "Rutland (incident report; reviewed by DEC) via VT DEC Public Alerts and Incident Reports"),
}


@pytest.fixture(scope="module")
def registry() -> dict:
    return S.load_registry()


def _shown(name: str) -> str:
    return CSV._ASIDE.sub(lambda m: "" if len(m.group(1).split()) > 4 else m.group(0), CSV.public_text(name)).strip()


def test_the_feed_is_named_for_both_products(registry):
    assert registry[ALERTS]["name"] == NAME and technical(NAME, ALERTS) == []
    assert label(registry, VT.SOURCE_ID) == _shown(NAME) == LABEL
    # the incident reports' own row keeps its name; the feed stands for the same rows, the alerts' first
    assert registry[REPORTS]["name"] == ("VT DEC sewer overflow and release Incident Reports (new or pending, "
                                         "reviewed, and wet weather CSO)")
    assert S.REGISTRY_ALIASES[VT.SOURCE_ID] == [ALERTS, REPORTS, "vt-anr-sewage-overflows"]
    assert [r["id"] for r in S.registry_rows(VT.SOURCE_ID, {}, registry)] == S.REGISTRY_ALIASES[VT.SOURCE_ID]


def test_only_the_name_line_of_the_alerts_row_changed():
    """Every other line of the row is as main had it at 0fe1d276 (the coverage, cadence, licence and address the site
    shows for the feed come from this row)."""
    text = (ROOT / "data" / "sources" / f"{ALERTS}.yaml").read_text()
    lines = text.splitlines()
    assert [i for i, ln in enumerate(lines) if ln.startswith("name: ")] == [2]
    assert lines[2] == f"name: {json.dumps(NAME)}"
    assert yaml.safe_load(text)["url"] == VT.URL


def test_each_record_says_which_report_it_is_and_where_review_stands():
    got = {k: r["authority"] for k, r in vt_records().items()}
    assert got == {**NOW, "cso": NOW["reviewed"]}
    assert {k: f"Sample WWTF {a}" for k, a in VT.ASIDES.items()} == NOW
    assert all("VT DEC" not in a and technical(a, VT.SOURCE_ID) == [] for a in got.values())


@pytest.mark.parametrize("kind", sorted(CITED))
def test_each_citation_names_its_report_and_the_department_once(kind):
    before, after = CITED[kind]
    who = NOW[kind].replace("Sample WWTF", "Rutland")
    assert cited_who(FILED[kind].replace("Sample WWTF", "Rutland"), NAME_BEFORE) == before
    assert cited_who(who, LABEL) == after == f"{who} via {LABEL}"
    assert before.count("VT DEC") == 2 and after.count("VT DEC") == 1
    assert ("public alert" in after) == (kind == "alert") and ("incident report" in after) == (kind != "alert")
    golden = {(c["authority"], c["name"]): c["cited"] for c in GOLDEN["cases"]}
    assert golden.get((FILED[kind].replace("Sample WWTF", "Rutland"), NAME_BEFORE)) in (before, None)
    assert golden.get((who, LABEL)) == after


def test_a_record_with_no_authority_is_cited_by_the_feeds_name():
    assert cited_who(None, LABEL) == LABEL


def test_a_kept_record_takes_the_current_aside_from_either_earlier_form():
    """The reader keeps every earlier record (merge): one written with the page aside (before 2026-12-09) or the
    "filed with VT DEC" aside (until this change) takes the current one; its id and every other field stay."""
    recs = vt_records()
    prev = []
    for n, (k, old) in enumerate([(k, VT_FORMER[k]) for k in NOW] + [(k, FILED[k]) for k in NOW]):
        r = json.loads(json.dumps(recs[k]))
        r.update(authority=old, event_id=f"vt-dec:{k}-kept:{n}", source_record_id=f"{k}-kept:{n}")
        prev.append(r)
    saved = json.loads(json.dumps(prev))
    out = {r["event_id"]: r for r in VT.merge(prev, [], T_FIX)}
    assert sorted(out) == sorted(r["event_id"] for r in saved)
    for old in saved:
        kind = old["event_id"].split(":")[1].split("-")[0]
        got = out[old["event_id"]]
        assert got["authority"] == NOW[kind]
        assert {k: v for k, v in got.items() if k not in ("authority", "raw")} == \
            {k: v for k, v in old.items() if k not in ("authority", "raw")}


def test_record_ids_do_not_move():
    """event_id is source_id + source_record_id: the reader's source id and record ids are as before."""
    ids = {k: r["event_id"] for k, r in vt_records().items()}
    assert VT.SOURCE_ID == "vt-dec"
    assert ids == {"alert": "vt-dec:alert:99001", "pending": "vt-dec:pending:88001",
                   "reviewed": "vt-dec:incident:77001", "cso": "vt-dec:incident:77001"}
