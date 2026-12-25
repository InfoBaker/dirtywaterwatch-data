"""EGLE's discharge violations at animal feeding operations and their land application fields, from the MiEnviro map
explorer's exports (ingest/mi_egle_nsite_cafo_compliance.py), as farm waste releases.

fixtures/mi_egle_nsite_cafo_compliance/ holds the 36 answers of one read of 2026-12-24, as served, in the order the
reader asked for them (index.json: each answer's kind, report id and site-type values): the filter list and the filter
counts cut to the site-type entries the reader reads (and the site total of the counts); the 23 sites exports whole;
the violations exports cut to every row of an evaluation that holds a release row, and the first row of each other
type; the permits exports cut to the sites with a release row. They hold no telephone number or e-mail address.
Run from pipeline/: python -m pytest tests/test_mi_egle_nsite_cafo_compliance.py -q
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
import requests
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from export import operation_links as L  # noqa: E402
from ingest import mi_egle_nsite_cafo_compliance as M  # noqa: E402
from ingest import notification_pages as NP  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FIX = Path(__file__).resolve().parent / "fixtures" / "mi_egle_nsite_cafo_compliance"
INDEX = json.loads((FIX / "index.json").read_text(encoding="utf-8"))
FILTER = json.loads((FIX / "filter.json").read_text(encoding="utf-8"))
AT = "2026-12-24T07:00:00Z"
PIGEON = "-8031717268331472829_E-EE97-72-8FF3"       # "spilled manure into the Pigeon River", 12/30/2014
TWICE = "-3944379820177904164_E-66567-2"             # one "Unauthorized Discharge" row served twice
NEYER = "-2772801442413953094_E-66621-2"             # "8/16/2024" beside "8/16/2027", a start typed in error
ZIMBA = "6009009787036287751_E-84439-2"              # "CAFO Recon", category "Inspection - SESC/CSW"
T_AND_T = "-3307126268992349607_E-45556-3"           # "CAFO Recon", category "Inspection - SESC/CSW", "Part 21"
DYNASTY = "6195637352955825313_E-5CA6-1C-6E17"       # a land application violation whose comment states a discharge
LAND_APPLICATION = "6209611990128748503_E-82133-2"   # a CAFO land application site
VIOLATIONS = [x["file"] for x in INDEX if x["report"] == M.REPORT_VIOLATIONS]
# sites of the saved answers whose rows the short-read tests move or take out
STARRS = "-5471174815160293660"      # "Animal Feeding Operation,Standard Resources", 7 rows, 7 records
MCPHEE = "-6907355814544850615"      # "Animal Feeding Operation", 5 rows, 4 records
HAWLEY = "-93886217434773993"        # "Animal Feeding Operation", 5 rows, 5 records
BAKER = "-7896208832754342278"       # "Animal Feeding Operation", 4 rows, no release row
WEAVERLAND = "4386488651319118653"   # "Concentrated Animal Feeding Operation", 63 rows, 8 records
ZIMBA_SITE = "6009009787036287751"   # the same, 44 rows, 12 records
BAD_AXE = "-2381426749149891868"     # the same, 42 rows, 5 records
SITE_COLUMN = {M.REPORT_VIOLATIONS: 2, M.REPORT_PERMITS: 2, M.REPORT_SITES: 11}


# ---------------------------------------------------------------- the host

class Resp:
    def __init__(self, body: bytes, status=200, kind="text/csv", redirect=False):
        self.body, self.status_code, self.is_redirect = body, status, redirect
        self.headers = {"Content-Type": kind}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.body), n):
            yield self.body[i:i + n]

    def close(self):
        pass


def parse(url: str) -> tuple[str, int | None, list[str]]:
    """(kind, report id, site-type values) of a request the reader sends."""
    u = urlsplit(url)
    q = parse_qs(u.query)
    if u.path.endswith("/explorersitefilter"):
        return "filter", None, []
    f = json.loads(q["queryParams"][0])["filter"][0]
    values = [x["attributeValue"] for x in json.loads(unquote(f["filterValuesJson"]))]
    return ("counts" if u.path.endswith("/explorersitefiltercounts") else "export"), f["reportId"], values


class Host:
    """mienviro.michigan.gov's answers from the fixtures, each request recorded; `change` maps a fixture file to a
    function of its text, `fail` a kind ("filter", "counts", 2720, 2716, 2715) to a failure."""

    def __init__(self, monkeypatch, change=None, fail=None):
        self.seen, self.change, self.fail = [], change or {}, fail or {}

        def get(url, **kw):
            assert kw.get("stream") is True and kw.get("allow_redirects") is False and kw.get("request_budget")
            assert kw["headers"]["Referer"] == M.MAP_PAGE
            assert len(url) <= M.URL_MAX
            kind, report, values = parse(url)
            self.seen.append((kind, report, tuple(values)))
            how = self.fail.get(report if kind == "export" else kind)
            if how == "refused":
                raise requests.ConnectionError("Max retries exceeded with url: /nsite/ss/x?key=secret (Caused by x)")
            if how == "500":
                return Resp(b"", status=500)
            if how == "redirect":
                return Resp(b"", status=302, redirect=True)
            if how == "html":
                return Resp(b"<html>not found</html>", status=200, kind="text/html")
            e = next(x for x in INDEX if x["kind"] == kind and x["report"] == report and x["values"] == values)
            text = (FIX / e["file"]).read_text(encoding="utf-8")          # line ends read as \n
            text = self.change.get(e["file"], lambda t: t)(text)
            return Resp(text.encode("utf-8"), kind="text/csv" if kind == "export" else "application/json; charset=utf-8")
        monkeypatch.setattr(M, "http_get", get)


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(M, "http_get", refuse)
    monkeypatch.setattr(M.time, "sleep", lambda s: None)


def live(tmp_path, at=AT, force=False):
    out = tmp_path / "out.json"
    argv = ["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(out)] + (["--force"] if force else [])
    rc = M.main(argv)
    return rc, json.loads(out.read_text())


def by_id(d) -> dict:
    return {r["source_record_id"]: r for r in d["records"]}


@pytest.fixture(scope="module")
def first(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    mp.setattr(M.time, "sleep", lambda s: None)
    h = Host(mp)
    rc, d = live(tmp_path_factory.mktemp("first"))
    mp.undo()
    assert rc == 0 and d["ok"] is True
    return by_id(d), d, h


def lines_without(text: str, *words: str) -> str:
    return "\n".join(l for l in text.split("\n") if not any(w in l for w in words))


def csv_rows(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text, newline="")))


def csv_text(rows: list[list[str]]) -> str:
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows)
    return out.getvalue()


def first_rows(share: float):
    """A change that keeps the header and the first `share` of an export's rows, its sites export untouched."""
    def cut(text):
        rows = csv_rows(text)
        return csv_text(rows[:1] + rows[1:1 + int((len(rows) - 1) * share)])
    return cut


def saved(report, value) -> dict:
    """The saved answer of a report (None: the filter counts) for one value: a sites export is the value's own; a
    violations or permits export and the counts are its group's."""
    kind = "counts" if report is None else "export"
    return next(x for x in INDEX if x["kind"] == kind and x["report"] == report and
                (x["values"] == [value] if report == M.REPORT_SITES else value in x["values"]))


def then(change: dict, name: str, fn) -> None:
    """Add fn to a fixture file's change, after any change already set for it."""
    before = change.get(name, lambda t: t)
    change[name] = lambda t: fn(before(t))


def counted(value: str, delta: int):
    def fn(text):
        d = json.loads(text)
        for x in next(a for a in d["queryResults"] if a["id"] == M.TYPE_ATTR)["filterValues"]:
            if x["id"] == value:
                x["count"] += delta
        return json.dumps(d)
    return fn


def retype(change: dict, sid: str, old: str, new: str) -> None:
    """EGLE changes a site's type: its sites, violation and permit rows move to the new value's exports, and the
    service counts it under the new value."""
    for report in (M.REPORT_SITES, M.REPORT_VIOLATIONS, M.REPORT_PERMITS):
        src, dst, col = saved(report, old)["file"], saved(report, new)["file"], SITE_COLUMN[report]
        if src == dst:
            continue
        moved = [r for r in csv_rows((FIX / src).read_text(encoding="utf-8"))[1:] if r[col] == sid]
        then(change, src, lambda t, col=col: csv_text([r for r in csv_rows(t) if r[col] != sid]))
        then(change, dst, lambda t, moved=moved: csv_text(csv_rows(t) + moved))
    then(change, saved(None, old)["file"], counted(old, -1))
    then(change, saved(None, new)["file"], counted(new, 1))


def removed(change: dict, sids: set, value: str) -> None:
    """EGLE takes sites of one value out for good: their sites, violation and permit rows and the service's count."""
    for report in (M.REPORT_SITES, M.REPORT_VIOLATIONS, M.REPORT_PERMITS):
        col = SITE_COLUMN[report]
        then(change, saved(report, value)["file"], lambda t, col=col: csv_text([r for r in csv_rows(t)
                                                                                if r[col] not in sids]))
    then(change, saved(None, value)["file"], counted(value, -len(sids)))


# ---------------------------------------------------------------- which sites: the site-type values

def test_the_farm_values_are_every_site_type_value_with_a_farm_part():
    values = M.farm_values(FILTER)
    assert len(values) == 23 and len(set(values)) == 23
    assert values[:3] == ["Air - Air Facility,Concentrated Animal Feeding Operation", "Animal Feeding Operation",
                          "Animal Feeding Operation,Concentrated Animal Feeding Operation"]
    assert "Concentrated Animal Feeding Operation,Anaerobic Digester" in values          # Z-Star-CAFO's
    assert "Animal Feeding Operation,Waterbody" in values and "CAFO Land Application Site" in values
    every = next(x for x in FILTER["queryResults"] if x["id"] == M.TYPE_ATTR)["filterValues"]
    for v in every:
        parts = [p.strip() for p in v.split(",")]
        assert (v in values) == any(p in M.FARM_TYPES for p in parts), v
    # a part that only holds the words is no farm part
    assert "Biosolids Land Application Site" not in values and "Land Application Site" not in values


@pytest.mark.parametrize("answer, why", [
    ({"queryResults": [{"id": "1E_Site Address County", "filterValues": ["Huron"]}]}, "gives no site types"),
    ({"queryResults": [{"id": M.TYPE_ATTR, "filterValues": ["Animal Feeding Operation"]}]}, "lacks the concentrated"),
    ({"queryResults": [{"id": M.TYPE_ATTR, "filterValues": "Concentrated Animal Feeding Operation"}]}, "no site types"),
    ([], "is not {queryResults}"),
])
def test_a_changed_filter_list_fails_the_read(answer, why):
    with pytest.raises(M.ReadFailed, match=re.escape(why)):
        M.farm_values(answer)


def test_the_values_are_packed_in_order_under_the_address_limit():
    values = M.farm_values(FILTER)
    groups = M.pack(values)
    assert [len(g) for g in groups] == [7, 6, 6, 4]
    assert [v for g in groups for v in g] == values
    for g in groups:
        for rid in (M.REPORT_VIOLATIONS, M.REPORT_SITES, M.REPORT_PERMITS):
            assert len(M.export_url(rid, g)) <= M.URL_MAX
        assert len(M.counts_url(g)) <= M.URL_MAX
    # the measured refusal: 14 values in one address (3,401 characters) answered 404
    assert len(M.export_url(M.REPORT_VIOLATIONS, values[:14])) > 2048
    with pytest.raises(M.ReadFailed, match="too long"):
        M.pack(["Concentrated Animal Feeding Operation," + "x" * 2000])


def test_an_export_address_carries_the_filter_as_the_page_sends_it():
    url = M.export_url(M.REPORT_VIOLATIONS, ["Concentrated Animal Feeding Operation", "Animal Feeding Operation"])
    q = parse_qs(urlsplit(url).query, keep_blank_values=True)
    assert q["responseContentType"] == ["text/csv"] and q["filterString"] == [""]
    f = json.loads(q["queryParams"][0])["filter"][0]
    assert f["reportId"] == 2720 and f["modeId"] == "DEFAULT" and f["isIncludeUnmappable"] is True
    assert (f["latitudeMin"], f["latitudeMax"], f["longitudeMin"], f["longitudeMax"]) == (41.4, 48.7, -91.7, -81.0)
    # filterValuesJson is a text (the JSON list URI-encoded), never a list: a list answers 400
    assert isinstance(f["filterValuesJson"], str) and "%22" in f["filterValuesJson"]
    assert json.loads(unquote(f["filterValuesJson"])) == [
        {"attributeName": "1H_Site Type", "attributeValue": "Concentrated Animal Feeding Operation"},
        {"attributeName": "1H_Site Type", "attributeValue": "Animal Feeding Operation"}]


# ---------------------------------------------------------------- a run

def test_a_read_asks_the_filter_then_each_group_then_each_value(first):
    _, d, h = first
    kinds = [s[:2] for s in h.seen]
    assert len(h.seen) == 36 and d["meta"]["requests"] == 36
    assert kinds[0] == ("filter", None)
    assert kinds[1:13] == [("counts", None), ("export", 2720), ("export", 2715)] * 4
    assert kinds[13:] == [("export", 2716)] * 23
    assert all(len(s[2]) == 1 for s in h.seen[13:])


def test_the_read_counts_every_site_type_and_finds_no_shortfall(first):
    _, d, _ = first
    rc = d["meta"]["read_counts"]
    assert rc["sizes"]["sites"] == 624
    assert rc["listed"] == rc["service_counts"] and rc["shortfall"] == {} and rc["failed_groups"] == []
    assert rc["listed"]["Concentrated Animal Feeding Operation"] == 335
    assert rc["listed"]["Animal Feeding Operation"] == 228
    assert rc["sites_in_violations_not_listed"] == 0


def test_the_records_and_their_years(first):
    recs, d, _ = first
    assert len(recs) == 413 and d["meta"]["agency_records"] == 413
    by = d["meta"]["by_year"]
    assert (by["2004"], by["2021"], by["2022"], by["2023"], by["2024"], by["2025"], by["2026"]) == \
        (8, 25, 21, 34, 25, 22, 15)
    assert "no start" not in by and d["meta"]["no_start"] == []
    # 11 of EGLE's comments name a release by a noun ("Production area runoff to Cedar Creek", "spillage of waste to
    # wetland") or a named county drain ("Discharge of manure to South Medina Drain"): yes by the shared rules; 3 more
    # a county drain ("discharge of milkhouse wastewater to culvert to county drain") or the line to a named one ("out
    # the line to Jones Drain")
    assert d["meta"]["water_reached"] == {"yes": 29, "no": 0, "not stated": 384}
    assert d["meta"]["with_site_point"] == 412 and d["meta"]["with_a_row_selected_by_comment"] == 8


def test_a_run_between_reads_asks_nothing_and_rebuilds_the_same_records(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    rc, d1 = live(tmp_path)
    assert len(h.seen) == 36
    rc, d2 = live(tmp_path, "2026-12-25T06:00:00Z")          # 23 hours later: not due
    assert len(h.seen) == 36 and d2["meta"]["requests"] == 0 and d2["meta"]["read"]["note"] == "not due"
    assert [r["event_id"] for r in d2["records"]] == [r["event_id"] for r in d1["records"]]
    rc, d3 = live(tmp_path, "2026-12-25T07:00:00Z")          # 24 hours later: due, the same answers
    assert len(h.seen) == 72 and d3["ok"] is True
    a = {r["event_id"]: r for r in d1["records"]}
    later = {"_read_at": None, "last_seen_in_source": None}          # the read's own time and day
    for r in d3["records"]:
        assert r["raw"]["first_seen_at"] == AT and {**r, "fetched_at": None, "raw": {**r["raw"], **later}} == \
            {**a[r["event_id"]], "fetched_at": None, "raw": {**a[r["event_id"]]["raw"], **later}}


# ---------------------------------------------------------------- selection, both ways

def test_the_records_hold_the_discharge_types_and_the_rows_their_comments_select(first):
    recs, d, _ = first
    for r in recs.values():
        for v in r["raw"]["violations"]:
            assert v["_selected_by"] == ("type" if v["Type"] in M.DISCHARGE_TYPES else "comment")
    by_comment = sorted({(r["source_record_id"], v["Type"]) for r in recs.values() for v in r["raw"]["violations"]
                         if v["_selected_by"] == "comment"})
    assert d["meta"]["read_counts"]["rows_selected_by_comment"] == 11
    assert {k for k, _ in by_comment} == {
        "-1689619737790564171_E-31485-4", "7607302355181087199_E-YVW7-WR2-ARM", DYNASTY,
        "-4691579102734062342_E-B11D-C7-54F8", "8715940115581576049_E-ACC1-B7-C2D6",
        "-4430188353482222196_E-4D8C-8D-DCF6", "-476171096348245811_E-BAAD-26-15EA",
        "-4430188353482222196_E-1935-DD-311F"}
    left = d["meta"]["read_counts"]["types"]
    for t in ("DMR value exceeds Limit value (Permit)", "Violation of Water Quality Standards (Inspection)",
              "Storm Water Exposure (Inspection)"):
        assert left[t] >= 1 and all(t not in r["raw"]["types"] for r in recs.values())


@pytest.mark.parametrize("text, kept", [
    # brought in, 2026-12-24
    ("Land application to frozen ground that led to a discharge into an unnamed stream and Lake Huron.", True),
    ("Land application of manure went into underground tile and flowed to drain. E. Coli measured > 10, 000", True),
    ("failure to meet freeboard in waste storage and spillage of waste to wetland due to sloppy waste managment.", True),
    ("Leachate overflow from Compost pad into clean storm system", True),
    ("Tanker spill in roadside ditch on 8/12/13. No clean-up had occured by 9/9/13. BW", True),
    ("WSS Exceeds Emergency Volume, has overflowed Part I.Section B.1.d(1)(2)", True),
    ("Discharge of contaminated stormwater to infiltration pit", True),
    ("Runoff from the solid manure stacked here was not being collected and was discharging to the ground.", True),
    ("Manure leaked from the lagoon.", True),
    ("The pit overtopped.", True),
    ("Whey was released to the field.", True),
    ("Manure ran off the property.", True),
    # left out, 2026-12-24
    ("Failed to collect and contain production area waste: Manure spillage, silage, separated manure solids.", False),
    ("Per CNMP aerial and topo maps, manure had been applied to a non-flowing intermittent waterway. No discharge was "
     "observed.", False),
    ("Prohibitions - Large CAFO waste application shall be delayed if rainfall is exceeding one-half inch, or less if "
     "a lesser rainfall event is capable of producing an unauthorized discharge, is forecasted within 24 hours.", False),
    ("Part I.c.1. Reporting of Overflows and Discharges from CAFO Waste Storage Structures and Land Application", False),
    ("The renewal application is required under Part 31 (NREPA) National Pollutant Discharge Elimination System "
     "(NPDES) Permit No., MIG010079.", False),
    ("There are two WSSs that have not been verified to meet 313 Standards (overflow ditch near calf hutches).", False),
    ("Lagoon #2 has steep slopes that may not meet 313 standards.", False),
    ("New sand bedding is piled on the grass. The runoff from this bedding was turbid.", False),
    ("Manure did not flow into the ditch.", False),
    ("A potential discharge to the creek.", False),
    ("Part I.A.3. Prohibited Discharges", False),
    ("The farm has no discharge permit.", False),
    # brought in: the month is no hedge; a duty not done; a negation that governs another word
    ("On May 3, 2019 manure discharged to the creek.", True),
    ("In May the lagoon overflowed.", True),
    ("Facility failed to report the discharge of manure to Bear Creek.", True),
    ("The farm did not report the overflow.", True),
    ("The farm failed to prevent manure from flowing into the ditch.", True),
    ("The manure plan was not followed and manure ran off into the creek.", True),
    ("Manure from a field with no setback ran off into the creek.", True),
    ("Without a cover, leachate flowed into the drain.", True),
    ("No cover was on the pit, so manure overflowed.", True),
    # brought in: flows of water or waste into a drain or a ditch, and "entered"
    ("When asked where manure handling equipment was being cleaned and maintained, the operator stated it was done in "
     "the repair shop where rinse water goes down a drain and eventually to a storm ditch.", True),
    ("Wash water from the parlor runs into the ditch.", True),
    ("Manure entered the tile line.", True),
    ("Runoff entered the creek.", True),
    # left out: a near miss, a facility type, a release from an order or a permit
    ("Lagoon was within 2 inches of overflowing.", False),
    ("WSS close to overflowing at the time of inspection.", False),
    ("The pit was nearly overtopped.", False),
    ("The facility is designed as a zero discharge facility.", False),
    ("The farm was released from the consent order.", False),
    ("The farm was released from permit coverage.", False),
    # left out: "report", "prevent" and "plan" governing the release word
    ("Install a berm to prevent a discharge to the ditch.", False),
    ("Report any discharge of manure to the department.", False),
    ("The farm has a plan for overflows.", False),
    ("Overflow prevention measures are in place.", False),
    # left out: a negation governing the release word, the modal "may"
    ("No manure was discharged to the creek.", False),
    ("There was no indication that manure was discharged.", False),
    ("Inspector found no evidence that manure was discharged to the ditch.", False),
    ("Manure was not observed to be discharging.", False),
    ("The pit has never overflowed.", False),
    ("Manure wasn't discharged.", False),
    ("None of the manure was discharged.", False),
    ("Facility took immediate steps to not allow leachate to enter the drain.", False),
    ("Lagoon #2 may overflow in May.", False),
    # left out: a layout, not a flow; a place that is no water, drain or ditch
    ("The inspector went to the drain.", False),
    ("The tile line runs to the ditch.", False),
    ("Oil was entering the WSF.", False),
    ("The farm entered into a consent order.", False),
])
def test_the_comment_rule_both_ways(text, kept):
    assert bool(M.comment_release(text)) is kept, text


@pytest.mark.parametrize("row, construction", [
    ({"Category": "Inspection - SESC/CSW", "Source Evaluation Type": "Stormwater Construction Inspection"}, True),
    ({"Category": "Inspection - CAFO", "Source Evaluation Type": "Stormwater Construction Recon"}, True),
    ({"Category": "Inspection - SW Construction", "Source Evaluation Type": "Stormwater Construction Recon"}, True),
    ({"Category": "Inspection - SESC/CSW", "Source Evaluation Type": "CAFO Recon"}, False),             # Zimba Farms
    ({"Category": "Inspection - SESC/CSW", "Source Evaluation Type": "CAFO Inspection"}, False),
    ({"Category": "Inspection - SW Construction", "Source Evaluation Type": "Converted Data"}, False),
    ({"Category": "Inspection - CAFO", "Source Evaluation Type": "CAFO Stormwater Construction Recon"}, False),
])
def test_only_a_construction_evaluation_leaves_a_row_out(row, construction):
    assert M.is_construction(row) is construction


def test_construction_rows_on_a_cafo_evaluation_are_records_and_the_others_counted(first):
    recs, d, _ = first
    assert d["meta"]["read_counts"]["left_out"] == {M.CONSTRUCTION_LEFT: 3}
    z, t = recs[ZIMBA], recs[T_AND_T]
    assert z["raw"]["evaluation_types"] == ["CAFO Recon"] and z["raw"]["categories"] == ["Inspection - SESC/CSW"]
    assert z["started_at"] == "2023-11-08T00:00:00-05:00" and z["raw"]["site_name"] == "Zimba Farms"
    assert t["raw"]["site_name"] == "T and T Dairy-CAFO" and t["raw"]["comments"] == ["Part 21"]
    assert not any("Stormwater Construction" in " ".join(r["raw"]["evaluation_types"]) for r in recs.values())


def test_a_land_application_site_is_read(first):
    recs, d, _ = first
    r = recs[LAND_APPLICATION]
    assert r["raw"]["site_type"] == "CAFO Land Application Site" and r["raw"]["site_name"] == "PEAS-2023-08-07-27705"
    assert d["meta"]["by_site_type"]["CAFO Land Application Site"] == 2


def test_a_discharge_before_2000_is_left_out_and_counted(tmp_path, monkeypatch):
    name = next(f for f in VIOLATIONS if "E-EE97-72-8FF3" in (FIX / f).read_text(encoding="utf-8"))
    Host(monkeypatch, change={name: lambda t: t.replace("12/30/2014 12:00:00 AM,Manure hauling",
                                                        "12/30/1994 12:00:00 AM,Manure hauling")})
    rc, d = live(tmp_path)
    assert PIGEON not in by_id(d)
    assert d["meta"]["read_counts"]["left_out"]["began before 2000-01-01"] == 1


# ---------------------------------------------------------------- the record

def test_one_record_per_evaluation_with_each_distinct_row(first):
    recs, _, _ = first
    r = recs[TWICE]
    assert r["raw"]["types"] == ["Unauthorized Discharge"] and len(r["raw"]["violations"]) == 1
    assert r["raw"]["repeated_rows"] == 1 and r["raw"]["violations"][0]["_copies"] == 2
    assert r["raw"]["evaluation_number"] == "E-66567-2"
    assert r["raw"]["same_evaluation_other_types"] == {
        "CNMP (CAFO)": 1, "Facility Inspection, Operation and Maintenance (Permit Language)": 1,
        "Land Application of Waste (CAFO)": 1, "Waste Storage Structures (CAFO)": 5}
    # an evaluation whose discharge rows began on several days is one record, dated by the earliest
    multi = [x for x in recs.values() if x["raw"].get("start_days")]
    assert len(multi) == 10
    w = recs["-7135945677259420956_E-33085-4"]
    assert w["raw"]["start_days"] == ["2026-09-02", "2026-09-03"] and w["started_at"] == "2026-09-02T00:00:00-04:00"
    assert sum(1 for x in recs.values() if {"Unauthorized Discharge", "Unpermitted Discharge (Inspection)"}
               <= set(x["raw"]["types"])) == 5


def test_the_record_kind_and_its_basis_quote_the_type_the_evaluation_and_a_comment(first):
    recs, _, _ = first
    r = recs[PIGEON]
    assert r["event_type"] == "farm_release" and r["status"] == "unknown" and r["ended_at"] is None
    assert r["farm"]["record_kind"] == "agency_record"
    assert r["raw"]["record_kind_basis"] == ('the department\'s violation record: "Unpermitted Discharge (Inspection)" '
                                             '(evaluation E-EE97-72-8FF3, "Converted Data")')
    assert r["raw"]["record_note"] == M.RECORD_NOTE
    assert r["raw"]["statuses"] == ["Inactive - Resolved"]          # EGLE's status: data only, never an end
    assert r["source_url"] == "https://mienviro.michigan.gov/nsite/default/map/results/detail/-8031717268331472829/detail"
    assert recs[DYNASTY]["raw"]["record_kind_basis"] == (
        'the department\'s violation record: "Land Application of Waste (CAFO)" (evaluation E-5CA6-1C-6E17, '
        '"Converted Data"); the department\'s comment on "Land Application of Waste (CAFO)": "Land application to '
        'frozen ground that led to a discharge into an unnamed stream and Lake Huron"')
    assert recs[DYNASTY]["raw"]["selected_by_comment"][0]["type"] == "Land Application of Waste (CAFO)"


def test_the_start_is_michigans_day_and_nothing_else_is_a_time(first):
    recs, _, _ = first
    r = recs[PIGEON]
    assert r["started_at"] == "2014-12-30T00:00:00-05:00" and r["time_precision"] == "day"
    assert r["reported_at"] is None and r["published_at"] is None and r["ended_at"] is None
    assert r["raw"]["start_as_written"] == "12/30/2014 12:00:00 AM"
    assert r["raw"]["started_basis"] == M.STARTED_BASIS and r["raw"]["time_zone"] == "America/Detroit"
    assert recs[TWICE]["started_at"] == "2024-07-24T00:00:00-04:00"


def test_a_placeholder_start_dates_nothing(first):
    recs, _, _ = first
    r = recs[NEYER]
    assert r["started_at"] == "2024-08-16T00:00:00-04:00"
    assert r["raw"]["start_not_used"] == [{"value": "8/16/2027 12:00:00 AM", "reason": "after the day it was read"}]


@pytest.mark.parametrize("value, first_read, day, why", [
    ("4/29/2014 12:00:00 AM", AT, "2014-04-29", None),
    ("12/24/2026 12:00:00 AM", "2026-12-24T07:00:00Z", "2026-12-24", None),
    # 01:00 UTC on Dec. 25 is still Dec. 24 in Michigan: the 25th is after the day it was read
    ("12/25/2026 12:00:00 AM", "2026-12-25T01:00:00Z", None, "after the day it was read"),
    ("12/22/2106 12:00:00 AM", AT, None, "after the day it was read"),
    ("1/1/1900 12:00:00 AM", AT, None, "before 1990"),
    ("2/30/2020 12:00:00 AM", AT, None, "unreadable"),
    ("", AT, None, "empty"),
])
def test_the_start_rule(value, first_read, day, why):
    assert M.start_of(value, first_read) == (day, why)


def test_a_placeholder_stays_one_after_its_day_has_come(tmp_path, monkeypatch):
    name = next(f for f in VIOLATIONS if "E-EE97-72-8FF3" in (FIX / f).read_text(encoding="utf-8"))
    future = {name: lambda t: t.replace("12/30/2014 12:00:00 AM,Manure hauling", "12/30/2027 12:00:00 AM,Manure hauling")}
    Host(monkeypatch, change=future)
    rc, d = live(tmp_path)
    r = by_id(d)[PIGEON]
    assert r["started_at"] is None and r["raw"]["start_not_used"][0]["reason"] == "after the day it was read"
    Host(monkeypatch, change=future)
    rc, d = live(tmp_path, "2028-01-05T12:00:00Z")           # the placeholder's day has passed
    r = by_id(d)[PIGEON]
    assert d["ok"] is True and r["started_at"] is None
    assert r["raw"]["start_not_used"] == [{"value": "12/30/2027 12:00:00 AM", "reason": "after the day it was read"}]
    rc, d = live(tmp_path, "2028-01-06T12:00:00Z")           # and between reads, rebuilt from the state
    assert by_id(d)[NEYER]["started_at"] == "2024-08-16T00:00:00-04:00"
    assert by_id(d)[PIGEON]["started_at"] is None


def test_a_corrected_start_day_makes_no_second_record(tmp_path, monkeypatch):
    Host(monkeypatch)
    rc, d1 = live(tmp_path)
    fixed = {f: (lambda t: t.replace("8/16/2027 12:00:00 AM", "8/16/2024 12:00:00 AM")) for f in VIOLATIONS}
    Host(monkeypatch, change=fixed)
    rc, d2 = live(tmp_path, "2026-12-25T08:00:00Z")
    assert d2["ok"] is True and set(by_id(d2)) == set(by_id(d1))
    r = by_id(d2)[NEYER]
    assert "start_not_used" not in r["raw"] and "violations_no_longer_listed" not in r["raw"]
    row = next(v for v in r["raw"]["violations"] if v["Citation Comments"] == "Part I.A.1")
    assert row[M.START] == "8/16/2024 12:00:00 AM" and row["_start_first_listed"] == "8/16/2027 12:00:00 AM"
    assert row["_first_seen_at"] == AT


def test_a_row_with_no_evaluation_number_keeps_its_record_when_its_start_day_is_corrected(tmp_path, monkeypatch):
    name = next(f for f in VIOLATIONS if "E-EE97-72-8FF3" in (FIX / f).read_text(encoding="utf-8"))
    noeval = lambda t: t.replace("WRD - NPDES,E-EE97-72-8FF3,", "WRD - NPDES,,")        # noqa: E731
    Host(monkeypatch, change={name: noeval})
    rc, d1 = live(tmp_path)
    keys = [k for k in by_id(d1) if k.startswith("-8031717268331472829_noeval-")]
    assert d1["ok"] is True and len(keys) == 1 and PIGEON not in by_id(d1)
    Host(monkeypatch, change={name: lambda t: noeval(t).replace("12/30/2014 12:00:00 AM,Manure hauling",
                                                                "12/31/2014 12:00:00 AM,Manure hauling")})
    rc, d2 = live(tmp_path, "2026-12-25T08:00:00Z")
    r = by_id(d2)[keys[0]]
    assert set(by_id(d2)) == set(by_id(d1)) and r["started_at"] == "2014-12-31T00:00:00-05:00"
    assert r["raw"]["evaluation_number"] is None and "violations_no_longer_listed" not in r["raw"]
    assert r["raw"]["violations"][0]["_start_first_listed"] == "12/30/2014 12:00:00 AM"


def test_a_status_change_updates_the_row_and_never_unlists_it(tmp_path, monkeypatch):
    Host(monkeypatch)
    rc, d1 = live(tmp_path)
    flip = {f: (lambda t: t.replace("Active – Compliance Action Taken", "Inactive - Resolved")) for f in VIOLATIONS}
    Host(monkeypatch, change=flip)
    rc, d2 = live(tmp_path, "2026-12-25T08:00:00Z")
    recs = by_id(d2)
    assert d2["ok"] is True and set(recs) == set(by_id(d1))
    assert not any(r["raw"].get("violations_no_longer_listed") for r in recs.values())
    r = recs[TWICE]
    assert r["raw"]["statuses"] == ["Inactive - Resolved"]
    v = r["raw"]["violations"][0]
    assert v["_first_seen_at"] == AT and v["_status_history"] == [
        {"status": "Active – Compliance Action Taken", "seen": "2026-12-24"},
        {"status": "Inactive - Resolved", "seen": "2026-12-25"}]


def test_the_site_point_stays_in_the_data_and_the_record_has_none(first):
    recs, _, _ = first
    for r in recs.values():
        assert r["lat"] is None and r["lon"] is None and r["coord_source"] is None
    r = recs[PIGEON]
    assert r["raw"]["site_point"]["site_id"] == "-8031717268331472829"
    assert r["raw"]["site_point_note"] == M.SITE_POINT_NOTE
    assert r["raw"]["county"] == "Huron" and r["raw"]["state"] == "MI"
    assert sum(1 for x in recs.values() if not x["raw"].get("site_point")) == 1


@pytest.mark.parametrize("lat, lon, kept", [
    ("43.7871450000", "-83.2498550000", True),
    ("0", "0", False),
    ("41.0", "-84.0", False),        # Ohio
    ("44.5", "-92.0", False),        # Minnesota
    ("", "", False),
    ("x", "-84.0", False),
])
def test_a_site_point_is_inside_michigan(lat, lon, kept):
    assert (M.site_point({"Latitude": lat, "Longitude": lon}) is not None) is kept


def test_the_ties_carry_the_npdes_permit_numbers_as_written(first):
    recs, _, _ = first
    for x in recs.values():
        assert set(x["raw"]["permit_numbers"]) == {p["number"] for p in x["raw"]["permits"]
                                                   if p["program"] == "WRD - NPDES" and p["number"]}
    assert recs[PIGEON]["raw"]["permit_numbers"]
    assert sum(1 for x in recs.values() if x["raw"]["permit_numbers"]) == 301
    d = yaml.safe_load((ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text(encoding="utf-8"))
    tie = L.declaration(d, d["id"])
    assert tie["fields"] == ["raw.permit_numbers"] and tie["list_key"] == "npdes_permit" and \
        tie["never"] == {"MIG010000"}


def test_the_animal_and_the_facility_are_the_site_names_as_written(first):
    recs, _, _ = first
    r = recs[PIGEON]
    assert r["farm"]["facility_as_written"] == r["raw"]["site_name"]
    dairy = next(x for x in recs.values() if "Dairy" in (x["raw"]["site_name"] or "") and not x["raw"]["comments"])
    assert dairy["farm"]["animal"] == "cattle" and dairy["farm"]["animal_basis"].startswith("the site's name: ")
    assert "material_as_written" not in r["farm"] and r["material"] is None


# ---------------------------------------------------------------- water reached

def test_a_comment_that_names_the_water_entered_is_yes(first):
    recs, _, _ = first
    r = recs[PIGEON]
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Pigeon River"
    assert r["farm"]["water_reached_words"] == "Manure hauling tractor crashed and spilled manure into the Pigeon River"
    assert r["raw"]["reached_water"] is True


def test_a_permit_part_or_the_type_alone_is_not_stated(first):
    recs, _, _ = first
    r = recs[TWICE]
    assert r["raw"]["comments"] == ["Part I.A.3"]
    assert r["farm"]["water_reached"] == "not stated" and r["waterbody_text"] is None and "reached_water" not in r["raw"]
    # a groundwater discharge under the same types: never a no, and a yes only where the department's own comment in
    # the same evaluation names surface waters ("Unpermitted discharge to surface waters" beside "... to GW")
    gw = [x for x in recs.values() if "WRD - Groundwater" in x["raw"]["program_areas"]]
    surface = {x["source_record_id"] for x in gw if any("surface waters" in c.lower() for c in x["raw"]["comments"])}
    assert len(gw) == 8 and surface == {"6009009787036287751_E-28246-2"}
    assert {x["farm"]["water_reached"] for x in gw if x["source_record_id"] not in surface} == {"not stated"}
    assert {x["farm"]["water_reached"] for x in gw if x["source_record_id"] in surface} == {"yes"}


@pytest.mark.parametrize("text, answer", [
    ("Manure hauling tractor crashed and spilled manure into the Pigeon River.", "yes"),
    ("Waste flowed to wetland.", "yes"),
    ("Part I.A.3", "not stated"),
    ("Unauthorized discharge to the ground in violation of Part 22.", "not stated"),
    ("Manure may have reached Bear Creek.", "not stated"),
    ("No manure reached Bear Creek.", "no"),
])
def test_the_shared_clause_rules_decide_on_the_comments(text, answer):
    assert M.water_answer([text])["answer"] == answer


# ---------------------------------------------------------------- failed, short and changed reads

def test_a_failed_request_keeps_the_saved_records_and_says_so(tmp_path, monkeypatch):
    Host(monkeypatch)
    live(tmp_path)
    for kind, how, words in (("counts", "refused", "ConnectionError"), (2720, "500", "HTTP 500"),
                             (2716, "redirect", "redirect"), (2715, "html", "text/html")):
        Host(monkeypatch, fail={kind: how})
        rc, d = live(tmp_path, force=True)
        assert rc == 0 and d["ok"] is False and len(d["records"]) == 413, kind
        assert words in d["error"] and "secret" not in d["error"] and "key=" not in d["error"]


def test_a_changed_header_or_a_ragged_row_fails_the_read(tmp_path, monkeypatch):
    Host(monkeypatch)
    live(tmp_path)
    v = VIOLATIONS[1]
    s = next(x["file"] for x in INDEX if x["report"] == M.REPORT_SITES)
    for change, words in (({v: lambda t: t.replace("Citation Comments", "Comments", 1)}, "columns changed"),
                          ({s: lambda t: t + 'A,1,2,3,4,5,6,7,8,9,10,11,12,13\n'}, "differs from its header"),
                          ({v: lambda t: t + ',,,,,,,,,,\n'}, "no site id")):
        Host(monkeypatch, change=change)
        rc, d = live(tmp_path, force=True)
        assert d["ok"] is False and words in d["error"] and len(d["records"]) == 413


def test_one_groups_empty_export_fails_that_group_only(tmp_path, monkeypatch):
    Host(monkeypatch)
    rc, d1 = live(tmp_path)
    group = next(x for x in INDEX if x["file"] == VIOLATIONS[3])["values"]
    header = lambda t: t.split("\n", 1)[0] + "\n"                    # noqa: E731
    h = Host(monkeypatch, change={VIOLATIONS[3]: header})          # 79 of the read's 1,161 rows
    rc, d2 = live(tmp_path, "2026-12-25T08:00:00Z")
    assert rc == 0 and d2["ok"] is False and len(d2["records"]) == 413 and len(h.seen) == 36
    assert "their saved records stay" in d2["error"] and d2["meta"]["read"]["note"].startswith("read in part: 1 of 4")
    assert d2["meta"]["read_counts"]["failed_groups"] == [{"values": group, "rows": 0, "last_rows": 79}]
    a, b = by_id(d1), by_id(d2)
    in_group = [k for k, r in a.items() if set(r["raw"]["site_types"]) & set(group)]
    assert in_group and not d2["meta"]["not_listed"]
    for k in in_group:                     # the failed group's records stay exactly as they were
        assert b[k]["raw"] == a[k]["raw"] and "no_longer_listed_since" not in b[k]["raw"]
    other = next(k for k in b if k not in in_group)
    assert b[other]["raw"]["last_seen_in_source"] == "2026-12-25"          # the other groups are folded
    # the failure is tried again RETRY_H after it; a good read clears it
    rc, d3 = live(tmp_path, "2026-12-25T10:00:00Z")
    assert d3["meta"]["requests"] == 0 and d3["ok"] is False
    Host(monkeypatch)
    rc, d4 = live(tmp_path, "2026-12-25T11:30:00Z")
    assert d4["ok"] is True and d4["meta"]["requests"] == 36 and len(d4["records"]) == 413
    assert d4["meta"]["read"]["short_answers"] == [] and "accepted_short" not in d4["meta"]["read"]


def test_an_empty_export_of_a_tenth_of_the_rows_fails_the_whole_read(tmp_path, monkeypatch):
    Host(monkeypatch)
    rc, d1 = live(tmp_path)
    Host(monkeypatch, change={VIOLATIONS[0]: lambda t: t.split("\n", 1)[0] + "\n"})      # 118 of 1,161 rows
    rc, d2 = live(tmp_path, "2026-12-25T08:00:00Z")
    assert d2["ok"] is False and d2["meta"]["read"]["note"] == "failed"
    assert "the read holds 1043 violation rows where the last good read held 1161: a short read" in d2["error"]
    assert [r["raw"] for r in d2["records"]] == [r["raw"] for r in d1["records"]]


def test_a_short_group_export_fails_that_group_until_its_answer_is_whole(tmp_path, monkeypatch):
    Host(monkeypatch)
    rc, d1 = live(tmp_path)
    group = next(x for x in INDEX if x["file"] == VIOLATIONS[0])["values"]
    eighty = {VIOLATIONS[0]: first_rows(0.8)}                 # 94 of the group's 118 rows; the sites exports whole
    Host(monkeypatch, change=eighty)
    rc, d2 = live(tmp_path, "2026-12-25T08:00:00Z")
    assert d2["ok"] is False and len(d2["records"]) == 413 and d2["meta"]["read"]["note"].startswith("read in part")
    assert d2["meta"]["read_counts"]["failed_groups"] == [{"values": group, "rows": 94, "last_rows": 118}]
    a, b = by_id(d1), by_id(d2)
    in_group = [k for k, r in a.items() if set(r["raw"]["site_types"]) & set(group)]
    assert in_group and not d2["meta"]["not_listed"]
    for k in in_group:
        assert b[k]["raw"] == a[k]["raw"]
    assert [p["what"] for p in d2["meta"]["read"]["short_answers"]] == ["group"]
    # the same answer an hour later is no repeat yet
    Host(monkeypatch, change=eighty)
    rc, d3 = live(tmp_path, "2026-12-25T09:00:00Z", force=True)
    assert d3["ok"] is False and d3["meta"]["read_counts"]["failed_groups"][0]["rows"] == 94
    assert d3["meta"]["read"]["short_answers"][0]["first_at"] == "2026-12-25T08:00:00Z"
    # a different short answer three hours on is no repeat: the group fails again, against the same expectation
    Host(monkeypatch, change={VIOLATIONS[0]: first_rows(0.7)})
    rc, d4 = live(tmp_path, "2026-12-25T12:00:00Z")
    assert d4["ok"] is False and d4["meta"]["read_counts"]["failed_groups"] == [
        {"values": group, "rows": 82, "last_rows": 118}]
    assert d4["meta"]["read"]["short_answers"][0]["first_at"] == "2026-12-25T12:00:00Z"
    assert not by_id(d4)[in_group[0]]["raw"].get("no_longer_listed_since") and not d4["meta"]["not_listed"]
    # the whole export: read, nothing taken from a short answer
    Host(monkeypatch)
    rc, d5 = live(tmp_path, "2026-12-25T15:00:00Z")
    assert d5["ok"] is True and d5["meta"]["read_counts"]["failed_groups"] == [] and len(d5["records"]) == 413
    assert d5["meta"]["read"]["short_answers"] == [] and "accepted_short" not in d5["meta"]["read"]
    assert not d5["meta"]["not_listed"]


def test_a_site_whose_type_changes_carries_its_rows_to_its_new_group(tmp_path, monkeypatch):
    Host(monkeypatch)
    rc, d1 = live(tmp_path)
    afo_sr = "Animal Feeding Operation,Standard Resources"
    cafo_sr = "Concentrated Animal Feeding Operation,Standard Resources"
    change: dict = {}
    retype(change, STARRS, afo_sr, cafo_sr)                                 # group 0 to group 3
    retype(change, HAWLEY, "Animal Feeding Operation", M.CAFO_TYPE)         # group 0 to group 1
    # the two held 12 of group 0's 118 rows: counted by value, group 0 fell under nine tenths at every read
    Host(monkeypatch, change=change)
    rc, d2 = live(tmp_path, "2026-12-25T08:00:00Z")
    assert d2["ok"] is True and d2["meta"]["read_counts"]["failed_groups"] == [] and not d2["meta"]["not_listed"]
    assert d2["meta"]["read_counts"]["shortfall"] == {} and d2["meta"]["read"]["short_answers"] == []
    a, b = by_id(d1), by_id(d2)
    assert set(b) == set(a)
    for sid, new in ((STARRS, cafo_sr), (HAWLEY, M.CAFO_TYPE)):
        mine = [k for k in b if k.startswith(sid + "_")]
        assert len(mine) == len([k for k in a if k.startswith(sid + "_")]) > 0
        for k in mine:                     # one record each, its rows as they were, under the new type
            assert b[k]["raw"]["site_type"] == new and b[k]["raw"]["violations"] == a[k]["raw"]["violations"]
            assert "violations_no_longer_listed" not in b[k]["raw"] and "no_longer_listed_since" not in b[k]["raw"]
    # a new discharge row at an AFO site is a record at the next read
    template = next(r for r in csv_rows((FIX / VIOLATIONS[0]).read_text(encoding="utf-8")) if r[2] == BAKER)
    new_row = template[:4] + ["Unauthorized Discharge", "Active", "12/20/2026 12:00:00 AM",
                              "Manure ran off into the roadside ditch.", "WRD - NPDES", "E-99999-1", "AFO Recon"]
    then(change, VIOLATIONS[0], lambda t: csv_text(csv_rows(t) + [new_row]))
    Host(monkeypatch, change=change)
    rc, d3 = live(tmp_path, "2026-12-26T08:00:00Z")
    c = by_id(d3)
    assert d3["ok"] is True and set(c) == set(a) | {f"{BAKER}_E-99999-1"}
    r = c[f"{BAKER}_E-99999-1"]
    assert r["started_at"] == "2026-12-20T00:00:00-05:00" and r["raw"]["site_type"] == "Animal Feeding Operation"


def test_sites_removed_for_good_are_taken_on_the_second_unchanged_short_read(tmp_path, monkeypatch):
    Host(monkeypatch)
    rc, d1 = live(tmp_path)
    gone = {WEAVERLAND, ZIMBA_SITE, BAD_AXE}                     # 149 of the read's 1,161 rows, 25 records
    change: dict = {}
    removed(change, gone, M.CAFO_TYPE)
    Host(monkeypatch, change=change)
    rc, d2 = live(tmp_path, "2026-12-25T08:00:00Z")
    assert d2["ok"] is False and "the read holds 1012 violation rows where the last good read held 1161" in d2["error"]
    assert [r["raw"] for r in d2["records"]] == [r["raw"] for r in d1["records"]] and not d2["meta"]["not_listed"]
    pending = d2["meta"]["read"]["short_answers"]
    assert [(p["what"], p["first_at"], p["rows"], p["last_rows"]) for p in pending] == [
        ("read", "2026-12-25T08:00:00Z", 1012, 1161)]
    # the retry three hours on gets the same answer: the source's own change, taken
    Host(monkeypatch, change=change)
    rc, d3 = live(tmp_path, "2026-12-25T11:00:00Z")
    assert d3["ok"] is True and len(d3["records"]) == 413 and d3["meta"]["read"]["note"].endswith(
        "1 short answer(s) taken on their repeat")
    acc = d3["meta"]["read"]["accepted_short"]
    assert len(acc) == 1 and acc[0]["what"] == "the whole read" and acc[0]["first_short_at"] == "2026-12-25T08:00:00Z"
    assert (acc[0]["rows"], acc[0]["last_rows"]) == (1012, 1161) and "the same rows by id" in acc[0]["why"]
    assert d3["meta"]["read_counts"]["accepted_short"] == acc and d3["meta"]["read"]["short_answers"] == []
    mine = sorted(k for k in by_id(d3) if k.split("_")[0] in gone)
    assert len(mine) == 25 and sorted(d3["meta"]["not_listed"]) == mine
    for k in mine:                         # kept, marked
        raw = by_id(d3)[k]["raw"]
        assert raw["no_longer_listed_since"] == "2026-12-25" and raw["site_no_longer_listed_since"] == "2026-12-25"
    # the next day's read expects the sites that are left
    Host(monkeypatch, change=change)
    rc, d4 = live(tmp_path, "2026-12-26T11:00:00Z")
    assert d4["ok"] is True and d4["meta"]["read_counts"]["accepted_short"] == []
    assert d4["meta"]["read"]["note"] == "read: 1012 violation rows at 621 sites"


def test_a_groups_lasting_drop_is_taken_on_its_repeat(tmp_path, monkeypatch):
    Host(monkeypatch)
    rc, d1 = live(tmp_path)
    group = next(x for x in INDEX if x["file"] == VIOLATIONS[0])["values"]
    gone = {STARRS, MCPHEE, HAWLEY}            # their violations taken out, the sites still listed: 101 of 118 rows
    change = {VIOLATIONS[0]: lambda t: csv_text([r for r in csv_rows(t) if r[2] not in gone])}
    Host(monkeypatch, change=change)
    rc, d2 = live(tmp_path, "2026-12-25T08:00:00Z")
    assert d2["ok"] is False and d2["meta"]["read_counts"]["failed_groups"] == [
        {"values": group, "rows": 101, "last_rows": 118}]
    assert not d2["meta"]["not_listed"]
    Host(monkeypatch, change=change)
    rc, d3 = live(tmp_path, "2026-12-25T11:00:00Z")
    acc = d3["meta"]["read"]["accepted_short"]
    assert d3["ok"] is True and d3["meta"]["read_counts"]["failed_groups"] == []
    assert len(acc) == 1 and acc[0]["what"].startswith("the violations of 7 site types (") and \
        (acc[0]["rows"], acc[0]["last_rows"], acc[0]["first_short_at"]) == (101, 118, "2026-12-25T08:00:00Z")
    mine = sorted(k for k in by_id(d3) if k.split("_")[0] in gone)
    assert len(mine) == 16 and sorted(d3["meta"]["not_listed"]) == mine and len(d3["records"]) == 413
    for k in mine:
        raw = by_id(d3)[k]["raw"]
        assert raw["no_longer_listed_since"] == "2026-12-25" and "site_no_longer_listed_since" not in raw
    Host(monkeypatch, change=change)
    rc, d4 = live(tmp_path, "2026-12-26T11:00:00Z")
    assert d4["ok"] is True and d4["meta"]["read_counts"]["failed_groups"] == []
    assert d4["meta"]["read_counts"]["accepted_short"] == []


def test_a_short_read_is_refused_and_a_slightly_shorter_one_taken(tmp_path, monkeypatch):
    Host(monkeypatch)
    live(tmp_path)
    big = max((x for x in INDEX if x["report"] == M.REPORT_SITES), key=lambda x: (FIX / x["file"]).stat().st_size)
    lines = lambda t, keep: "\n".join(t.split("\n")[:keep]) + "\n"          # noqa: E731 (served with \n)
    Host(monkeypatch, change={big["file"]: lambda t: lines(t, 100)})              # 335 sites to 99: a short read
    rc, d = live(tmp_path, force=True)
    assert d["ok"] is False and "a short read" in d["error"] and len(d["records"]) == 413
    Host(monkeypatch, change={big["file"]: lambda t: lines(t, 320)})              # a few sites fewer: taken
    rc, d = live(tmp_path, force=True)
    assert d["ok"] is True and d["meta"]["read_counts"]["shortfall"][big["values"][0]]["listed"] == 319
    assert not any(r["raw"].get("site_no_longer_listed_since") for r in d["records"])     # a shortfall unlists none


def test_a_row_gone_from_the_source_keeps_its_record_marked(tmp_path, monkeypatch):
    Host(monkeypatch)
    live(tmp_path)
    name = next(f for f in VIOLATIONS if "E-EE97-72-8FF3" in (FIX / f).read_text(encoding="utf-8"))
    Host(monkeypatch, change={name: lambda t: lines_without(t, "E-EE97-72-8FF3")})
    rc, d = live(tmp_path, "2026-12-25T08:00:00Z")
    r = by_id(d)[PIGEON]
    assert d["ok"] is True and len(d["records"]) == 413
    assert r["raw"]["no_longer_listed_since"] == "2026-12-25" and r["farm"]["water_reached"] == "yes"
    assert PIGEON in d["meta"]["not_listed"]
    Host(monkeypatch)
    rc, d = live(tmp_path, "2026-12-26T08:00:00Z")
    r = by_id(d)[PIGEON]
    assert "no_longer_listed_since" not in r["raw"] and r["raw"]["first_seen_at"] == AT


def test_an_answer_over_the_size_limit_is_refused(tmp_path, monkeypatch):
    Host(monkeypatch)
    monkeypatch.setattr(M, "MAX_BYTES", 1000)
    rc, d = live(tmp_path)
    assert rc == 1 and d["ok"] is False and "passed 1000 bytes" in d["error"]


def test_a_failed_read_is_tried_again_after_the_retry_hours(tmp_path, monkeypatch):
    h = Host(monkeypatch, fail={"filter": "500"})
    rc, d = live(tmp_path)
    assert rc == 1 and d["ok"] is False and len(h.seen) == 1
    rc, d = live(tmp_path, "2026-12-24T09:00:00Z")          # two hours later: not yet
    assert len(h.seen) == 1
    h2 = Host(monkeypatch)
    rc, d = live(tmp_path, "2026-12-24T10:30:00Z")          # three and a half hours later: tried again, read
    assert len(h2.seen) == 36 and d["ok"] is True and len(d["records"]) == 413


def test_the_run_limit_stops_asking(tmp_path, monkeypatch):
    h = Host(monkeypatch)
    clock = {"t": 0.0}
    monkeypatch.setattr(M.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(M.time, "sleep", lambda s: clock.__setitem__("t", clock["t"] + 60))
    rc, d = live(tmp_path)
    # a request starts while the clock after its pause is under the limit: 25 of them (0 to 1,440 s), then none
    assert d["ok"] is False and "time limit" in d["error"] and len(h.seen) == 25


def test_the_constants_the_rules_fix():
    assert M.RUN_LIMIT_S == 25 * 60 and M.PAUSE_S == 1.0 and M.SHORT_SHARE == 0.9
    assert M.FROM_DAY == "2000-01-01" and M.FIRST_YEAR == 1990 and M.TZ_NAME == "America/Detroit"
    mk = (ROOT / "Makefile").read_text(encoding="utf-8")
    cap = re.search(r"^export FEED_CAP_ingest_mi_egle_nsite_cafo_compliance \?= (\d+)$", mk, re.M)
    assert cap and int(cap.group(1)) > M.RUN_LIMIT_S


# ---------------------------------------------------------------- the registry, the step list, the law, the register

def test_the_source_file_step_list_law_and_register_name_the_reader():
    y = yaml.safe_load((ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text(encoding="utf-8"))
    assert y["id"] == M.SOURCE_ID and y["event_types"] == ["farm_release"] and y["states"] == ["MI"]
    assert y["name"] == "Michigan EGLE discharge violations at animal feeding operations"
    assert "mi_egle_nsite_cafo_compliance (EGLE's discharge" in (ROOT / "Makefile").read_text(encoding="utf-8")
    law = json.loads((ROOT / "data" / "farm-reporting-law.json").read_text(encoding="utf-8"))
    assert law["MI"]["read_by_site"] == ["mi-egle-peas-farm", M.SOURCE_ID]
    reg = json.loads((ROOT / "data" / "notice-channels" / "mi.json").read_text(encoding="utf-8"))
    row = [c for c in reg["channels"] if M.SOURCE_ID in (c.get("sources") or [])]
    assert [c["id"] for c in row] == [M.SOURCE_ID] and row[0]["feed_source_id"] == M.SOURCE_ID
    assert row[0]["method"] == "csv" and "csv" in NP.ENUMS["method"] and NP.EXT["csv"] == "csv"


def test_our_sentences_hold_no_verdict_word_and_no_working_words():
    y = yaml.safe_load((ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml").read_text(encoding="utf-8"))
    for text in (y["name"], y["access_detail"], M.RECORD_NOTE, M.TIME_NOTE, M.SITE_POINT_NOTE, M.AUTHORITY):
        assert not re.search(r"\b(?:safe|clean|green)\b", text, re.I), text
    for path in (ROOT / "data" / "sources" / f"{M.SOURCE_ID}.yaml", Path(M.__file__)):
        t = path.read_text(encoding="utf-8")
        assert not re.search(r"\bthis\s+Mac\b|\bthe\s+research\b", t), path
