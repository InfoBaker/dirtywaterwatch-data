"""Connecticut's archive feed (ingest/ct_deep_archive.py, events file ct-deep-archive) reads two CT DEEP layers, each
with its own registry row: ct-deep-agol-bypass-reporting-archive and ct-deep-agol-cso-reporting-archive. Until
2026-12-07 the feed named neither (no registry_ids in its meta, no data/sources/ct-deep-archive.yaml, no
REGISTRY_ALIASES entry), so the rows' declarations never applied to its records and the records cited no row.

The feed row data/sources/ct-deep-archive.yaml now names both rows in registry_ids, the way other one-file feeds of
several layers are linked (ga-epd-spills, va-deq-prep, pa-alcosan). A feed's public name, link and licence come from
the first of its rows, so the feed row is that first row: listing the two layer rows alone would have named every CSO
record after the bypass layer. The link is a registry change only:
- every record keeps source_id ct-deep-archive and its event id, its public address /event/<id>/;
- each record cites its own layer: a bypass-<OBJECTID> record the bypass row's URL, a cso-<OBJECTID> record the CSO
  row's (source_url, the citation's link);
- the feed's public name is the one the site and the CSV already gave it from the records' authority field, so no
  citation gains a "via" clause;
- the feed's expected cadence stays the default it had (the rows give no hours).
"""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import status as S  # noqa: E402
from export import build as X  # noqa: E402
from export import coverage as COV  # noqa: E402
from export import csv as CSV  # noqa: E402
from ingest import ct_deep_archive as C  # noqa: E402
from tests.test_coverage import FEEDS, NOW, REGISTRY, RULES, WATERS, iso, rec  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FEED = "ct-deep-archive"
BYPASS, CSO = "ct-deep-agol-bypass-reporting-archive", "ct-deep-agol-cso-reporting-archive"
LABEL = "CT DEEP reporting archive 2016-2021"          # the public name before and after the link
FETCHED = "2026-12-07T12:00:00Z"
# real ids (the export of 2026-11-03 and tests/fixtures/detail_fields): public addresses that must not move
IDS = {"bypass": (35965153, datetime(2020, 5, 5, 18, 15, tzinfo=UTC), "ct-deep-archive:bypass-35965153"),
       "cso": (48469119, datetime(2021, 11, 26, 16, 2, tzinfo=UTC), "ct-deep-archive:cso-48469119")}
ROW_OF = {"bypass": BYPASS, "cso": CSO}

T = sys.modules.get("gen_source_tally")
if T is None:           # loaded as tests/test_source_tally.py loads it
    _spec = importlib.util.spec_from_file_location("gen_source_tally", ROOT / "scripts" / "gen_source_tally.py")
    T = importlib.util.module_from_spec(_spec)
    sys.modules["gen_source_tally"] = T
    _spec.loader.exec_module(T)


@pytest.fixture(scope="module")
def registry() -> dict:
    return S.load_registry()


def ms(t: datetime) -> int:
    return int(t.timestamp() * 1000)


def record(layer: str) -> dict:
    oid, start, _ = IDS[layer]
    key = "START_FLOW_DATETIME" if layer == "cso" else "START_DATETIME"
    return C.normalise(layer, {"attributes": {"OBJECTID": oid, key: ms(start)}}, FETCHED)


def linked_ids(registry: dict) -> list[str]:
    return [r["id"] for r in S.registry_rows(FEED, {}, registry)]


def test_the_feed_row_names_both_layer_rows(registry):
    assert linked_ids(registry) == [FEED, BYPASS, CSO]
    assert FEED not in S.REGISTRY_ALIASES            # one mechanism: the feed row, as for ga-epd-spills
    merged = S.merged_registry(FEED, {}, registry)
    assert merged["states"] == ["CT"] and merged["event_types"] == ["bypass", "cso", "sso"]
    # neither layer row nor the feed row gives hours: the default expected cadence the feed had without a row
    assert "cadence" not in merged
    f = {"ok": True, "last_ok_at": FETCHED, "fetched_at": FETCHED, "records": 2, "meta": {}}
    h = S.source_health(FEED, f, merged, datetime(2026, 12, 7, 13, tzinfo=UTC))
    assert h["expected_cadence_hours"] == S.default_cadence(FEED) == 6.0 and h["cadence_from"] == "default"
    assert h["registry_ids"] == [FEED, BYPASS, CSO]


@pytest.mark.parametrize("layer", ["bypass", "cso"])
def test_each_record_cites_the_row_of_its_own_layer_and_keeps_its_id(registry, layer):
    r = record(layer)
    row, other = registry[ROW_OF[layer]], registry[ROW_OF["cso" if layer == "bypass" else "bypass"]]
    assert row["url"] == C.LAYERS[layer] != other["url"]
    assert r["source_url"] == row["url"]               # the citation's link is the layer's own row
    assert r["source_record_id"] == f"{layer}-{IDS[layer][0]}"
    assert r["source_id"] == FEED                       # unchanged: the feed, never the layer row
    assert r["event_id"] == IDS[layer][2]


def test_the_status_build_keeps_every_id_and_source_id(tmp_path, registry):
    """load_events reads the events file as before: the registry plays no part in a record's id or source_id."""
    recs = [record("bypass"), record("cso")]
    (tmp_path / f"{FEED}.json").write_text(json.dumps(
        {"source_id": FEED, "ok": True, "fetched_at": FETCHED, "last_ok_at": FETCHED, "meta": {}, "count": 2,
         "records": recs}))
    files, events, problems = S.load_events(tmp_path)
    assert problems == [] and list(files) == [FEED]
    assert sorted((e["event_id"], e["source_id"]) for e in events) == sorted((IDS[k][2], FEED) for k in IDS)


def test_the_layer_rows_declarations_now_reach_the_feed(registry):
    """export/build.feed_raw_fields: before the link the feed had no row, so no declaration; now the union of the two
    layer rows' (whatever they declare: decision 63's review of these fields is a separate change)."""
    unlinked = {k: v for k, v in registry.items() if k != FEED}
    assert X.feed_raw_fields(FEED, {"registry_ids": []}, unlinked) == {
        "reporter_contact": [], "customer_identifier": [], "description": []}
    got = X.feed_raw_fields(FEED, {"registry_ids": linked_ids(registry)}, registry)
    for kind in ("reporter_contact", "customer_identifier", "description"):
        want = set()
        for rid in (FEED, BYPASS, CSO):
            want |= set((registry[rid].get("raw_fields") or {}).get(kind) or [])
        assert got[kind] == sorted(want)
    assert registry[FEED]["raw_fields"] == {"reporter_contact": [], "customer_identifier": [], "description": []}


def test_the_public_name_is_the_one_the_site_gave_before(registry):
    """export/csv.source_labels mirrors the site's sourceLabel: the first registered name with asides of more than four
    words removed, else the aside its records' authority field names most often."""
    events = [record("bypass"), record("cso")]
    before = CSV.source_labels(events, [{"source_id": FEED, "registry_ids": []}],
                               [r for k, r in registry.items() if k != FEED])
    rows = [registry[i] for i in linked_ids(registry)]
    after = CSV.source_labels(events, [{"source_id": FEED, "registry_ids": linked_ids(registry)}], rows)
    assert before[FEED] == after[FEED] == LABEL
    # the site's citation adds " via <label>" only when the authority does not already hold it: it does, as before
    assert all(e["authority"].endswith(f"({LABEL})") for e in events)


def test_the_tally_names_the_feed_and_counts_its_rows_as_collected(registry):
    feed = {"source_id": FEED, "registry_ids": linked_ids(registry), "count": 6942, "expected_cadence_hours": 6.0,
            "last_ok_at": FETCHED, "ok": True}
    assert {BYPASS, CSO} <= T.collected_ids([feed], registry)
    line = T.feed_line_fields(feed, None, registry)
    assert line["name"] == registry[FEED]["name"] and line["name"].startswith(LABEL)
    assert line["gives"] == "events: sso, bypass, cso"
    unlinked = {k: v for k, v in registry.items() if k != FEED}
    old = {**feed, "registry_ids": []}
    assert not {BYPASS, CSO} & T.collected_ids([old], unlinked)
    assert T.feed_line_fields(old, None, unlinked)["name"] == f"{FEED} (no registry row)"


def test_coverage_lists_the_archive_under_connecticut_and_changes_no_figure(registry, monkeypatch):
    """The archive's rows give event types, so it is one of Connecticut's sewage feeds: listed in the state's feeds
    with no report in the last 12 months (its reports end in November 2021). Every figure and the grade are as before."""
    monkeypatch.setattr(S, "_STATES", {"MA", "NJ", "ME", "PA", "VA", "CT"})
    old = rec(FEED, "bypass-35965153", "CT", "2020-05-05T14:15:00-04:00", "minute", event_type="sso")
    events = [old, rec("ma-massdep", "1", "MA", iso(NOW), "minute")]
    unlinked = FEEDS + [{"source_id": FEED, "registry_ids": [], "expected_cadence_hours": 6.0}]
    linked = FEEDS + [{"source_id": FEED, "registry_ids": linked_ids(registry), "expected_cadence_hours": 6.0}]
    rows = REGISTRY + [registry[i] for i in linked_ids(registry)]
    before = COV.coverage(events, WATERS, unlinked, REGISTRY, [], RULES, iso(NOW))["states"]["CT"]
    after = COV.coverage(events, WATERS, linked, rows, [], RULES, iso(NOW))["states"]["CT"]
    assert [f["source_id"] for f in before["feeds"]] == ["ct-quiet"]
    assert [f["source_id"] for f in after["feeds"]] == [FEED, "ct-quiet"]
    arch = after["feeds"][0]
    assert arch["name"] == LABEL and arch["records_12m"] == 0 and arch["latest"] is None
    assert {k: v for k, v in after.items() if k != "feeds"} == {k: v for k, v in before.items() if k != "feeds"}
