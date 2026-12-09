"""Every feed has a registry row (2026-12-08).

Seven feeds had none: ct-deep-annual, nh-des-swimming, nh-permittees, ri-dem-cyano, ri-echo-dfr, ri-ridoh-beaches and
vt-advisories (no data/sources/<feed>.yaml, no meta registry_ids, no REGISTRY_ALIASES entry; the export of
2026-12-08 14:00Z listed registry_ids [] for these seven and no other feed). The site, the CSV and the coverage file
then named each from the aside its records' authority field gives most often ("RIDEM advisories layer", "History of
CSO Occurrences PDF", "reported to regulators"), and the rows' declarations and research status never reached them.

Each now has a feed row with registry_ids, the way ct-deep-archive got one (tests/test_ct_archive_registry_link.py): the
feed row comes first, so it gives the feed its public name, link and licence, read as the agency names its product.
The link is a registry change only:
- no record changes: event ids, source ids and each record's source_url (the citation's link) come from the ingester;
- the expected cadence stays the default each feed had (no linked row gives hours), the states stay the same, and no
  Record details declaration changes (every linked row declares none);
- the public name changes: the before and after of each are pinned below (FEEDS);
- the tally counts the linked rows as collected, and coverage lists the sewage feeds under their new names with every
  figure as before.
Burlington's Beach Closure Tracker (research row vt-burlington-beach-status-arcgis), which vt-advisories also reads,
gave "cso" among its event types, a closure reason: its types are now the categories ingest/vt_advisories publishes its
records in (a closure for a combined sewer outflow is a beach closure with its reason kept), and it is linked.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import status as S  # noqa: E402
from common import event  # noqa: E402
from export import build as X  # noqa: E402
from export import coverage as COV  # noqa: E402
from export import csv as CSV  # noqa: E402
from tests.test_source_public_names import technical  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FETCHED = "2026-12-08T12:00:00Z"

# feed -> (the rows it reads, in order after the feed row; its public name; the name the site gave it before, from the
# authority its records carried on 2026-12-08, with that authority; the event types its records have)
FEEDS = {
    "ct-deep-annual": (
        ["ct-deep-srtk-annual-reports"],
        "Connecticut Department of Energy and Environmental Protection Sewage Right-to-Know annual reports",
        "CT DEEP Sewage Right-to-Know annual report 2025",
        "Norwich Public Utilities (CT DEEP Sewage Right-to-Know annual report 2025)", ["cso", "sso", "plant_bypass"]),
    "nh-des-swimming": (
        ["nhdes-healthy-swimming-mapper-beaches", "nhdes-healthy-swimming-mapper-cyanobacteria"],
        "New Hampshire Department of Environmental Services Healthy Swimming Mapper",
        "Healthy Swimming Mapper",
        "NHDES Beach Inspection Program (Healthy Swimming Mapper)", ["beach_advisory", "hab_advisory"]),
    "nh-permittees": (
        ["nh-nashua-cso-history-pdf", "nh-manchester-cso-notification-page", "nh-portsmouth-cso-page",
         "nh-exeter-cso-sso-page"],
        "New Hampshire sewer overflow reports from Nashua, Manchester, Portsmouth and Exeter",
        "History of CSO Occurrences PDF",
        "City of Nashua Wastewater Department (History of CSO Occurrences PDF)", ["cso", "sso", "plant_bypass"]),
    "ri-dem-cyano": (
        ["ri-ridem-cyano-advisories"],
        "Rhode Island Department of Environmental Management and Department of Health cyanobacteria advisories dashboard",
        "RIDEM advisories layer",
        "RIDEM and RIDOH cyanobacteria advisories (RIDEM advisories layer)", ["hab_advisory"]),
    "ri-echo-dfr": (
        ["ri-echo-dfr-sewer-events"],
        "U.S. Environmental Protection Agency ECHO Detailed Facility Reports: Rhode Island sewer overflow and bypass "
        "violations",
        "reported to regulators",
        "EPA ECHO (reported to regulators)", ["sso", "bypass", "cso"]),
    "ri-ridoh-beaches": (
        ["ri-ridoh-beach-closures-sheet", "ri-ridoh-beaches-view"],
        "Rhode Island Department of Health Beach Monitoring Program",
        "Rhode Island Department of Health (RIDOH) Beach Monitoring Program",
        "Rhode Island Department of Health (RIDOH) Beach Monitoring Program", ["beach_closure", "hab_advisory"]),
    "vt-advisories": (
        ["vt-doh-cyanobacteria-tracker-current", "vt-burlington-beach-status-arcgis"],
        "Vermont Department of Health Cyanobacteria Tracker and Burlington Beach Closure Tracker",
        "Cyanobacteria Tracker; volunteer and staff observations",
        "Vermont Department of Health (Cyanobacteria Tracker; volunteer and staff observations)",
        ["hab_advisory", "beach_closure"]),
}
SEWAGE_FEEDS = ["ct-deep-annual", "nh-permittees", "ri-echo-dfr"]
# Words a public name must not use for how a product is read or stored (the brief of 2026-12-08), beyond
# test_source_public_names.TECHNICAL, which lets a few through ("PDF", "feed", "page") that older names still carry.
ACCESS_WORDS = re.compile(r"\b(?:layers?|PDFs?|data files?|feeds?|APIs?|pages?|tables?|sheets?|spreadsheets?|"
                          r"workbooks?|views?|downloads?|datasets?|KML|ArcGIS|REST)\b", re.I)

T = sys.modules.get("gen_source_tally")
if T is None:           # loaded as tests/test_source_tally.py loads it
    _spec = importlib.util.spec_from_file_location("gen_source_tally", ROOT / "scripts" / "gen_source_tally.py")
    T = importlib.util.module_from_spec(_spec)
    sys.modules["gen_source_tally"] = T
    _spec.loader.exec_module(T)


@pytest.fixture(scope="module")
def registry() -> dict:
    return S.load_registry()


def unlinked(registry: dict, feed: str) -> dict:
    """The registry as it was for this feed: no feed row."""
    return {k: v for k, v in registry.items() if k != feed}


def linked_ids(registry: dict, feed: str) -> list[str]:
    return [r["id"] for r in S.registry_rows(feed, {}, registry)]


def meta_registry_ids(module_text: str) -> list[str]:
    """The registry ids a module writes in its events-file meta as literals ("registry_ids": ["a", "b"])."""
    out = []
    for m in re.finditer(r'"registry_ids":\s*\[([^\]]*)\]', module_text):
        out += re.findall(r'"([a-z0-9-]+)"', m.group(1))
    return out


# ---------------------------------------------------------------- every feed has a row

def test_every_feed_an_ingester_names_has_a_registry_row(registry):
    """A module-level SOURCE_ID constant of pipeline/ingest is a feed; each finds a row through status.registry_rows:
    its own yaml, the alias table, or the registry ids its module writes in meta. A feed with none is named on the site
    from its records' authority aside, as the seven above were."""
    missing = {}
    for p in sorted((ROOT / "pipeline" / "ingest").glob("*.py")):
        text = p.read_text()
        for sid in re.findall(r'^[A-Z_]*SOURCE_ID\s*=\s*"([a-z0-9-]+)"', text, re.M):
            if not S.registry_rows(sid, {"registry_ids": meta_registry_ids(text)}, registry):
                missing[sid] = p.name
    assert missing == {}


@pytest.mark.parametrize("feed", sorted(FEEDS))
def test_the_feed_row_comes_first_and_names_the_rows_it_reads(registry, feed):
    rows, name, *_ = FEEDS[feed]
    assert linked_ids(unlinked(registry, feed), feed) == []          # the gap this closes
    assert linked_ids(registry, feed) == [feed, *rows]
    assert feed not in S.REGISTRY_ALIASES                            # one mechanism: the feed row
    assert registry[feed]["name"] == name
    text = (ROOT / "data" / "sources" / f"{feed}.yaml").read_text()
    # tests/test_source_checklist_status reads registry_ids from this line: one JSON list
    assert json.loads(re.search(r"^registry_ids: (\[.*\])$", text, re.M).group(1)) == rows


@pytest.mark.parametrize("feed", sorted(FEEDS))
def test_each_name_reads_as_the_agency_names_its_product(registry, feed):
    name = registry[feed]["name"]
    assert technical(name) == []
    assert ACCESS_WORDS.findall(CSV.public_text(name)) == []
    assert feed not in name and "(" not in name          # no id, and no aside the site's label would cut


@pytest.mark.parametrize("feed", sorted(FEEDS))
def test_cadence_states_types_and_declarations_are_as_before(registry, feed):
    before, after = S.merged_registry(feed, {}, unlinked(registry, feed)), S.merged_registry(feed, {}, registry)
    # no linked row gives hours: the default expected cadence the feed had without a row
    assert "cadence" not in after and S.cadence_hours(registry[feed]["cadence"]) is None
    f = {"ok": True, "last_ok_at": FETCHED, "fetched_at": FETCHED, "records": 1, "meta": {}}
    now = datetime(2026, 12, 8, 13, tzinfo=UTC)
    h0, h1 = S.source_health(feed, f, before, now), S.source_health(feed, f, after, now)
    assert h0["expected_cadence_hours"] == h1["expected_cadence_hours"] == S.default_cadence(feed)
    assert h1["cadence_from"] == "default" and h1["registry_ids"] == linked_ids(registry, feed)
    # the same states and the same discharge flag, given records of the types the ingester writes
    recs = [{"event_type": t} for t in FEEDS[feed][4]]
    p0 = S.source_profile(feed, before, recs, False)
    p1 = S.source_profile(feed, after, recs, False)
    assert p0 == p1
    # no Record details declaration: the union over the rows is empty, as with no row
    no = {"reporter_contact": [], "customer_identifier": [], "description": []}
    assert X.feed_raw_fields(feed, {"registry_ids": []}, unlinked(registry, feed)) == no
    assert X.feed_raw_fields(feed, {"registry_ids": linked_ids(registry, feed)}, registry) == no


@pytest.mark.parametrize("feed", sorted(FEEDS))
def test_records_keep_their_ids_and_links(tmp_path, feed):
    """load_events reads the events file as before: the registry plays no part in an id, a source id or a link."""
    rec = event(source_id=feed, source_record_id="1", event_type=FEEDS[feed][4][0], status="ended",
                authority=FEEDS[feed][3], source_url="https://example.org/notice")
    (tmp_path / f"{feed}.json").write_text(json.dumps(
        {"source_id": feed, "ok": True, "fetched_at": FETCHED, "last_ok_at": FETCHED, "meta": {}, "count": 1,
         "records": [rec]}))
    files, events, problems = S.load_events(tmp_path)
    assert problems == [] and list(files) == [feed]
    assert [(e["event_id"], e["source_id"], e["source_url"]) for e in events] == [
        (f"{feed}:1", feed, "https://example.org/notice")]


@pytest.mark.parametrize("feed", sorted(FEEDS))
def test_the_public_name_before_and_after(registry, feed):
    """export/csv.source_labels mirrors the site's sourceLabel: the first registered name, else the aside the records'
    authority gives most often. These are the strings the site, the CSV, the coverage file and the charts' fallback
    print for the feed."""
    _, name, before, authority, _ = FEEDS[feed]
    events = [{"source_id": feed, "authority": authority}]
    old = CSV.source_labels(events, [{"source_id": feed, "registry_ids": []}], list(unlinked(registry, feed).values()))
    rows = [registry[i] for i in linked_ids(registry, feed)]
    new = CSV.source_labels(events, [{"source_id": feed, "registry_ids": linked_ids(registry, feed)}], rows)
    assert (old[feed], new[feed]) == (before, name)


@pytest.mark.parametrize("feed", sorted(FEEDS))
def test_the_tally_names_the_feed_and_counts_its_rows_as_collected(registry, feed):
    rows = FEEDS[feed][0]
    health = {"source_id": feed, "registry_ids": linked_ids(registry, feed), "count": 10, "last_ok_at": FETCHED,
              "ok": True, "expected_cadence_hours": S.default_cadence(feed)}
    assert set(rows) <= T.collected_ids([health], registry)
    assert T.feed_line_fields(health, None, registry)["name"] == registry[feed]["name"]
    old = {**health, "registry_ids": []}
    assert T.feed_line_fields(old, None, unlinked(registry, feed))["name"] == f"{feed} (no registry row)"


@pytest.mark.parametrize("feed", SEWAGE_FEEDS)
def test_coverage_names_the_sewage_feeds_and_changes_no_figure(registry, feed, monkeypatch):
    """The three sewage feeds are listed under their state as before, now under their public name; every figure, the
    grade and its sentence are the same (the federal flag included: the levels come from the rows, as in
    export/build)."""
    state = registry[feed]["states"][0]
    monkeypatch.setattr(S, "_STATES", {state})
    now = datetime(2026, 12, 8, 12, tzinfo=UTC)
    iso = lambda t: t.isoformat().replace("+00:00", "Z")   # noqa: E731
    other = f"{state.lower()}-other"
    evs = []
    for i, (sid, days) in enumerate([(feed, 3), (feed, 40), (other, 2)]):
        e = event(source_id=sid, source_record_id=str(i), event_type="cso", status="ended", time_precision="day",
                  started_at=iso(now - timedelta(days=days)), authority=FEEDS[feed][3] if sid == feed else "Other")
        e["state"] = state
        evs.append(e)
    other_row = {"id": f"r-{other}", "name": "Another public source", "states": [state], "event_types": ["cso"],
                 "level": "state"}

    def cov(reg: dict, ids: list[str]) -> dict:
        feeds = [{"source_id": feed, "registry_ids": ids, "expected_cadence_hours": S.default_cadence(feed)},
                 {"source_id": other, "registry_ids": [other_row["id"]], "expected_cadence_hours": 24}]
        rows = [reg[i] for i in ids] + [other_row]
        levels = {f["source_id"]: sorted({str(({**reg, other_row["id"]: other_row}.get(r) or {}).get("level") or "")
                                          for r in f["registry_ids"]} - {""}) for f in feeds}
        return COV.coverage(evs, [], feeds, rows, [], {"red": {"by_state": {}}}, iso(now), source_levels=levels)["states"][state]

    before, after = cov(unlinked(registry, feed), []), cov(registry, linked_ids(registry, feed))
    assert [f["source_id"] for f in before["feeds"]] == [f["source_id"] for f in after["feeds"]] == [feed, other]
    assert (before["feeds"][0]["name"], after["feeds"][0]["name"]) == (FEEDS[feed][2], FEEDS[feed][1])
    strip = lambda s: {k: v for k, v in s.items() if k != "feeds"}   # noqa: E731
    assert strip(before) == strip(after)
    assert [{k: v for k, v in f.items() if k != "name"} for f in before["feeds"]] == \
        [{k: v for k, v in f.items() if k != "name"} for f in after["feeds"]]


def test_burlingtons_tracker_gives_the_types_its_records_are_published_in(registry, monkeypatch):
    """vt-advisories reads Burlington's Beach Closure Tracker too. Its row gave "cso" (a closure reason) among its types,
    which would have listed a feed of beach closures and algae alerts among Vermont's sewage feeds. The row now gives the
    types ingest/vt_advisories.btv_records writes: a closure for a combined sewer outflow is a beach closure, its reason
    kept in raw and in material; no sewage category is dropped, since the layer gives no overflow record."""
    from ingest import vt_advisories as V
    monkeypatch.setattr(V, "match_waters", lambda *a, **k: (["lake-champlain-vt"], []))
    feats = [{"attributes": {"LocationId": i, "ResultId": i, "ResultDateTime": "07/01/2026 10:00 AM",
                             "CyanobacteriaDescription": status, "StatusReason": reason}, "geometry": {"x": -73.2, "y": 44.5}}
             for i, (status, reason) in enumerate([("Closed", "Combined Sewer Outflow"), ("Closed", "E. coli"),
                                                   ("Alert", "Cyanobacteria"), ("Alert", "E. coli"), ("Open", "Safe")])]
    recs = V.btv_records(feats, FETCHED)
    cso = recs[0]
    assert cso["event_type"] == "beach_closure" and cso["raw"]["StatusReason"] == "Combined Sewer Outflow"
    assert cso["material"] == "sewage (combined sewer overflow)"
    row = registry["vt-burlington-beach-status-arcgis"]
    assert set(row["event_types"]) == {r["event_type"] for r in recs} == {"beach_closure", "hab_advisory", "beach_advisory"}
    assert "vt-burlington-beach-status-arcgis" in linked_ids(registry, "vt-advisories")
    types = set(S.merged_registry("vt-advisories", {}, registry).get("event_types") or [])
    assert not types & COV.SEWAGE


@pytest.mark.parametrize("feed", sorted(FEEDS))
def test_charts_name_the_feed_as_the_site_does_and_credit_every_agency(registry, feed):
    """build/charts.py named these seven by hand (SOURCE_LABEL) while they had no row; ri-dem-cyano's credited RIDEM
    alone. They now take the feed row's name, as the site does, and that name credits every agency the row's attribution
    names (the parts between ";" and "with the"; "City of" and "Town of" are designators)."""
    from build import charts as C
    assert feed not in C.SOURCE_LABEL
    name = C.public_source_names({feed: linked_ids(registry, feed)}, registry)[feed]
    assert name == FEEDS[feed][1] == C.source_name(feed, {feed: name})
    said = {w.lower().rstrip("s") for w in re.findall(r"[A-Za-z0-9]+", name.replace("U.S.", "US"))}
    designators = {"city", "citie", "town", "of", "the", "and", "data", "reported", "by", "permittee"}
    for agency in re.split(r";| with the ", re.sub(r"\([^()]*\)", " ", registry[feed]["attribution"])):
        words = {w.lower().rstrip("s") for w in re.findall(r"[A-Za-z0-9]+", agency.replace("U.S.", "US"))} - designators
        assert words and words <= said, (feed, agency, name)
