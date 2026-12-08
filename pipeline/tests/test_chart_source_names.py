"""Every source a chart names gets a public name, never its id (2026-12-08: the Connecticut state page's chart footer
read "Sources: ...; fed-nrc-incidents; ma-holyoke-everbridge; ..." and its coverage list "fed-nrc-incidents: records
from ...": build/charts.py named a source only from its hand list, SOURCE_LABEL, and fell back to the id; 133 ids in
13,707 chart files of the export of that morning). A source outside the hand list takes the name the site gives it on
its other pages (export/csv.source_labels, the site's sourceLabel); one with no name anywhere is shown as "a public
source", the build warns, and the tests below fail. Synthetic sources, except the repository's own registry and
ingesters. Run from pipeline/: python -m pytest tests -q

With DWW_EXPORT_DIR set to an export's out/ folder, the last test checks that export: every feed in sources.json and
every source id in charts/ resolves to a public name.
"""
from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from build import charts as C
from build import status as S

PIPELINE = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 11, 7, 23, tzinfo=UTC)


def _row(rid: str, name: str, **kw) -> dict:
    return {"id": rid, "name": name, "states": ["GA"], **kw}


# ---------------------------------------------------------------- the rule


def test_a_source_outside_the_hand_list_takes_its_registered_name_as_the_site_shows_it():
    reg = {"zz-incidents": _row("zz-incidents", "Example Guard sewage and wastewater incident reports"),
           # a feed row whose name carries a long aside: the site drops an aside of more than four words
           "zz-layers": _row("zz-layers", "Example DEQ reporting archive (the Bypass and Overflow Reporting Archive layers)")}
    names = C.public_source_names({"zz-incidents": ["zz-incidents"], "zz-layers": ["zz-layers"]}, reg)
    assert names == {"zz-incidents": "Example Guard sewage and wastewater incident reports",
                     "zz-layers": "Example DEQ reporting archive"}
    assert C.source_name("zz-incidents", names) == "Example Guard sewage and wastewater incident reports"


def test_a_feed_is_named_by_its_first_registry_row_as_the_status_build_ties_them():
    """A feed with no yaml of its own: the rows its events file's meta names (registry_ids), in that order, as
    status.registry_rows gives them to the export's sources.json; the site names the feed by the first."""
    reg = {"zz-layer-a": _row("zz-layer-a", "Example County overflow layer"),
           "zz-layer-b": _row("zz-layer-b", "Example County bypass layer")}
    ids = [r["id"] for r in S.registry_rows("zz-feed", {"registry_ids": ["zz-layer-a", "zz-layer-b"]}, reg)]
    assert ids == ["zz-layer-a", "zz-layer-b"]
    assert C.public_source_names({"zz-feed": ids}, reg) == {"zz-feed": "Example County overflow layer"}


def test_the_hand_list_comes_first():
    reg = {"ct-deep": _row("ct-deep", "CT DEEP CSO/SSO Performance Dashboard (QScend)")}
    names = C.public_source_names({"ct-deep": ["ct-deep"]}, reg)
    assert names["ct-deep"] == C.SOURCE_LABEL["ct-deep"]
    assert C.source_name("ct-deep", {}) == C.SOURCE_LABEL["ct-deep"]


def test_with_no_registered_name_the_records_authority_aside_names_the_source():
    events = [{"source_id": "zz-notices", "authority": "Example Utility (Example Utility overflow notices)"}] * 2 + [
        {"source_id": "zz-notices", "authority": "Example Utility"},
        {"source_id": "zz-other", "authority": "Someone Else (Another list)"}]
    names = C.public_source_names({"zz-notices": []}, {}, events)
    assert names == {"zz-notices": "Example Utility overflow notices"}


def test_an_unnamed_source_is_never_its_id():
    names = C.public_source_names({"zz-nameless": []}, {}, [{"source_id": "zz-nameless"}])
    assert names == {"zz-nameless": ""}
    assert C.source_name("zz-nameless", names) == C.UNNAMED_SOURCE == "a public source"
    assert C.source_name("zz-nameless") != "zz-nameless"


@pytest.mark.parametrize("authority", [
    "Example Utility (sub-agent notes)",          # working-note words, cut out of their parentheses first
    "Example Utility (see docs/notes.md)",
    "Example Utility (zz-quiet)",                 # the source id itself as the aside
    "zz-quiet",                                   # the source id as the whole authority
    "Example Utility (other-feed-id)",            # another id-shaped token
    "Example Utility (Owner: Example Person)",    # public_text drops "Owner:" before any later guard could see it
    "Example Utility (Example notes in docs/x.md)",
])
def test_an_authority_aside_with_internal_text_or_an_id_leaves_the_source_unnamed(authority):
    names = C.public_source_names({"zz-quiet": []}, {}, [{"source_id": "zz-quiet", "authority": authority}])
    assert names == {"zz-quiet": ""}
    assert C.source_name("zz-quiet", names) == C.UNNAMED_SOURCE


def test_a_registry_name_shaped_like_an_id_leaves_the_source_unnamed():
    reg = {"zz-a": _row("zz-a", "zz-a-feed"), "zz-b": _row("zz-b", "overflow notices"),
           "zz-c": _row("zz-c", "Example County overflow notices")}
    names = C.public_source_names({"zz-a": ["zz-a"], "zz-b": ["zz-b"], "zz-c": ["zz-c"]}, reg)
    assert names == {"zz-a": "", "zz-b": "", "zz-c": "Example County overflow notices"}


def test_a_registry_name_without_an_id_is_not_dropped_for_the_aside_rule():
    # the working-note check is for the authority aside only; a registry name keeps the site's rule (public_text)
    reg = {"zz-d": _row("zz-d", "Example Open Data portal (data.example.gov)")}
    assert C.public_source_names({"zz-d": ["zz-d"]}, reg) == {"zz-d": "Example Open Data portal"}


def test_a_state_chart_is_named_by_the_state_name():
    """The site prints a chart file's name in every chart's description (ChartSet.astro aria); "TX" was the name of
    45 state files."""
    for code in ("TX", "AL", "OH", "PR", "VT"):
        assert C.entity_name("state", code, None, None) == C.STATE_NAMES[code]
    assert C.entity_name("state", "DC", None, None) == "DC"


# ---------------------------------------------------------------- the build


def _file(d: Path, sid: str, recs: list[dict], meta: dict | None = None) -> None:
    (d / f"{sid}.json").write_text(json.dumps({"source_id": sid, "fetched_at": "2026-11-07T00:00:00Z", "ok": True,
                                                "last_ok_at": "2026-11-07T00:00:00Z", "count": len(recs),
                                                "meta": meta or {}, "records": recs}))


def _rec(sid: str, i: int, total: bool = False) -> dict:
    r = {"event_id": f"{sid}:{i}", "source_id": sid, "source_record_id": str(i), "event_type": "sso",
         "status": "ended", "raw": {"state": "GA"}, "started_at": f"2026-10-{3 + i:02d}T10:00:00Z",
         "ended_at": f"2026-10-{3 + i:02d}T12:00:00Z", "water_slugs": ["example-river-ga"],
         "discharger_id": "ga-example", "volume_gal": 1000}
    if total:
        r.update(event_type="cso", time_precision="month", started_at="2026-09-01", ended_at="2026-09-30")
    return r


def _build(tmp_path: Path, monkeypatch, registry: dict) -> tuple[dict, dict]:
    """(charts index, {(kind, key): chart document}) from build.charts over a scratch world of three feeds: one the
    registry names through its meta's registry_ids, one with monthly totals and a registry row of its own id, one with
    no name anywhere."""
    d = tmp_path / "events"
    d.mkdir()
    _file(d, "zz-feed", [_rec("zz-feed", i) for i in range(2)], {"registry_ids": ["zz-feed-layer"]})
    _file(d, "zz-monthly", [_rec("zz-monthly", 5, total=True)])
    _file(d, "zz-nameless", [_rec("zz-nameless", 7)])
    ids = [f"zz-feed:{i}" for i in range(2)] + ["zz-nameless:7"]
    build_dir, data_dir = tmp_path / "build", tmp_path / "data"
    build_dir.mkdir()
    data_dir.mkdir()
    (build_dir / "status.json").write_text(json.dumps(
        {"placements": {i: {"water_slugs": ["example-river-ga"]} for i in ids},
         "waters": {"example-river-ga": {"events": ids}}, "reaches": {}, "duplicates": {}}))
    (build_dir / "history.json").write_text("{}")
    (data_dir / "dischargers.json").write_text(json.dumps([{"id": "ga-example", "name": "Example Water Works",
                                                            "state": "GA"}]))
    rules = {**S.load_rules(), "live_states": ["GA"]}
    waters = {"example-river-ga": {"slug": "example-river-ga", "name": "Example River", "kind": "river", "state": "GA",
                                   "bbox": [-85.1, 32.0, -84.9, 32.5]}}
    monkeypatch.setattr(S, "_RULES", rules)
    monkeypatch.setattr(S, "_STATES", {"GA"})
    monkeypatch.setattr(C, "load_rules", lambda: rules)
    monkeypatch.setattr(C, "load_waters", lambda: waters)
    monkeypatch.setattr(C, "load_registry", lambda: registry)
    monkeypatch.setattr(C, "BUILD_DIR", build_dir)
    monkeypatch.setattr(C, "DATA_DIR", data_dir)
    monkeypatch.setattr(C, "CHARTS_DIR", tmp_path / "charts")
    real = S.load_events
    monkeypatch.setattr(C, "load_events", lambda include_fixtures=False, live=None: real(d, include_fixtures, live=live))
    index = C.build(now=NOW)
    docs = {(k, key): json.loads((tmp_path / "charts" / v["file"]).read_text())
            for k in ("water", "discharger", "state") for key, v in index[k].items()}
    return index, docs


def test_the_build_names_every_source_and_warns_about_one_with_no_name(tmp_path, monkeypatch, capsys):
    registry = {"zz-feed-layer": _row("zz-feed-layer", "Example County sewer overflow map"),
                "zz-monthly": _row("zz-monthly", "Example monthly overflow reports (the operator's spreadsheet, one row a month)")}
    index, docs = _build(tmp_path, monkeypatch, registry)
    assert index["unnamed_sources"] == ["zz-nameless"]
    err = capsys.readouterr().err
    assert "WARNING 1 source(s) with no public name" in err and "zz-nameless" in err
    want = {"zz-feed": "Example County sewer overflow map", "zz-monthly": "Example monthly overflow reports",
            "zz-nameless": "a public source"}
    seen = set()
    for doc in docs.values():
        for sid, name in doc["source_names"].items():
            assert name == want[sid] and name != sid
            seen.add(sid)
        for s in doc["sources"]:
            assert s["name"] == want[s["source_id"]]
        for t in doc["charts"].get("reported_totals") or []:
            assert t["source_name"] == want["zz-monthly"]
            assert t["title"] == "Reported monthly totals: Example monthly overflow reports"
    assert seen == set(want)
    assert any(doc["charts"].get("reported_totals") for doc in docs.values())
    assert docs[("state", "GA")]["name"] == "Georgia"
    # once the registry names it, the warning goes and the chart gives the name
    (tmp_path / "again").mkdir()
    registry["zz-nameless"] = _row("zz-nameless", "Example Utility overflow notices")
    index, docs = _build(tmp_path / "again", monkeypatch, registry)
    assert index["unnamed_sources"] == [] and "WARNING" not in capsys.readouterr().err
    assert docs[("water", "example-river-ga")]["source_names"]["zz-nameless"] == "Example Utility overflow notices"


# ---------------------------------------------------------------- every source of the repository and of an export

_ID_CONSTANT = re.compile(r'^[A-Z_]*SOURCE_ID[A-Z_]*\s*=\s*"([a-z][a-z0-9-]+)"', re.M)


def test_every_source_the_ingesters_and_registry_name_has_a_public_name():
    """Every ingester's source id (its SOURCE_ID constant), every id of the hand list and the alias table, and every
    registry row resolve to a public name from the repository alone (an events file's meta can only add rows)."""
    reg = S.load_registry()
    assert reg, "data/sources is empty"
    bad_rows = sorted(k for k, r in reg.items() if "_error" in r or not r.get("name") or r.get("name") == k)
    assert not bad_rows, f"registry rows with no public name: {bad_rows}"
    ids = {m.group(1) for p in (PIPELINE / "ingest").rglob("*.py") for m in _ID_CONSTANT.finditer(p.read_text())}
    assert len(ids) > 100
    sids = ids | set(S.REGISTRY_ALIASES) | set(C.SOURCE_LABEL) | set(reg)
    names = C.public_source_names({sid: [r.get("id") for r in S.registry_rows(sid, {}, reg)] for sid in sids}, reg)
    unnamed = sorted(sid for sid in sids if not names.get(sid) or names[sid] == sid)
    assert not unnamed, f"sources a chart would show as \"{C.UNNAMED_SOURCE}\": {unnamed}"


EXPORT = os.environ.get("DWW_EXPORT_DIR")


@pytest.mark.skipif(not EXPORT, reason="set DWW_EXPORT_DIR to an export's out/ folder to check it")
def test_no_source_of_a_real_export_would_print_as_its_id():
    out = Path(EXPORT)
    src = json.loads((out / "sources.json").read_text())
    reg = {r["id"]: r for r in src.get("registry") or [] if isinstance(r, dict) and r.get("id")}
    feeds = {f["source_id"]: f.get("registry_ids") or [] for f in src.get("feeds") or []}
    in_charts: set[str] = set()
    for p in (out / "charts").glob("*/*.json"):
        doc = json.loads(p.read_text())
        in_charts |= set(doc.get("source_names") or {}) | {s["source_id"] for s in doc.get("sources") or []}
    names = C.public_source_names({**{sid: [sid] for sid in in_charts}, **feeds}, reg)
    unnamed = sorted(sid for sid in names if not names[sid] or names[sid] == sid)
    print(f"export {out}: {len(feeds)} feeds, {len(in_charts)} source ids in charts, {len(unnamed)} unnamed")
    assert in_charts and not unnamed, unnamed
