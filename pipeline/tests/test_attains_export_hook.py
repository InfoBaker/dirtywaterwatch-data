"""The export's hook-up of the state assessments (export/build.py, the shared-file patch of the ATTAINS branch):
public_assessments (the cache kept to the tracked waters, checked whole, its free text through the records' redactor,
out/assessments.json), the water page's `assessment` (export/assessments.water_block), assessment_download
(out/csv/assessments.csv) and meta.json's counts, run on a status the status build made: with a valid cache, a malformed
one and none, and never changing a status, colour or reach. The module itself is tested in tests/test_attains.py. Run
from pipeline/: python -m pytest tests -q
"""
from __future__ import annotations

import copy
import csv
import io
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import redact as R  # noqa: E402
from build import status as S  # noqa: E402
from export import assessments as XA  # noqa: E402
from export import build as X  # noqa: E402
from tests.test_status import TEST_RULES, ev, iso, tmp_events, world  # noqa: E402

NOW = datetime(2026, 11, 2, 12, 0, tzinfo=UTC)
AT = NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
MAIL = "pat" + "@" + "example.org"           # made up, for the privacy fixture
NAME = "Zebulon Quillfeather"                # a made-up name on the redactor's blocklist
TRACKED = [{"slug": "test-river-ma", "name": "Test River"}, {"slug": "other-pond-ma", "name": "Other Pond"}]


@pytest.fixture(autouse=True)
def _rules(monkeypatch):
    monkeypatch.setattr(S, "_RULES", TEST_RULES)


_BUILT: list[dict] = []


def status() -> dict:
    """A status from the status build (built once, a copy each time): Test River red from an ongoing overflow, with its
    reason; Other Pond with an overflow that ended weeks ago."""
    if not _BUILT:
        e = ev("r", status="ongoing", started_at=iso(NOW - timedelta(hours=2)))
        old = ev("p", water_slugs=["other-pond-ma"], status="ended", started_at=iso(NOW - timedelta(days=40)),
                 ended_at=iso(NOW - timedelta(days=39)))
        st, _ = S.build(now=NOW, write=False, **world(tmp_events([e, old])))
        assert st["waters"]["test-river-ma"]["status"] == "red" and "other-pond-ma" in st["waters"]
        _BUILT.append(st)
    return copy.deepcopy(_BUILT[0])


def redactor(tmp_path) -> R.Redactor:
    return R.PublicRecords()


def unit(au="MA001", listed=True, sewage=False, **kw) -> dict:
    return {"org_id": "MA_DEP", "org_name": "Massachusetts", "state": "MA", "au_id": au, "au_name": "Test River",
            "cycle": 2024, "cycle_status": "EPA Final Action", "water_type": "RIVER", "size": 3.2, "size_units": "Miles",
            "location": f"Test River from the dam to the mouth; questions to {MAIL}, attention {NAME}",
            "recreation": {"support": "Not Supporting", "uses": ["Primary Contact Recreation"],
                           "monitoring_start": "2021-06-01", "monitoring_end": "2021-09-30",
                           "assessment_date": "2023-01-15"},
            "pathogens": [{"parameter": "ESCHERICHIA COLI (E. COLI)", "status": "Cause" if listed else "Meeting Criteria",
                           "ir_category": "5", "first_listed": 2010}],
            "sewage_sources": [{"name": "COMBINED SEWER OVERFLOWS", "kind": "cso", "confirmed": True,
                                "cause": "ESCHERICHIA COLI (E. COLI)", "cycle": 2024}] if sewage else [],
            "has_tmdl": False, "sources_cycle": 2024 if sewage else None,
            "report_url": f"https://mywaterway.epa.gov/waterbody-report/MA_DEP/{au}/2024",
            "latest_url": f"https://mywaterway.epa.gov/waterbody-report/MA_DEP/{au}",
            "from": "national files", "match": {"method": "geometry+name", "distance_m": 12, "geometry": "line"}, **kw}


def write_cache(tmp_path, waters, built=AT, **extra) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    p = tmp_path / "attains-waters.json"
    p.write_text(json.dumps({"built": built, "source": {"name": "EPA ATTAINS", "files": [], "layers": {},
                                                        "fetched_at": built, "latest_cycles": {"assessments": {}}},
                             "waters": waters, **extra}))
    return p


def run_hook(tmp_path, cache_path, st=None):
    st = st or status()
    out = tmp_path / "out"
    a = X.public_assessments(st, redactor(tmp_path), out_dir=out, path=cache_path, now=AT)
    rows = X.assessment_download(out, a, TRACKED)
    return st, a, out, rows


def test_with_a_valid_cache_the_water_page_index_download_and_meta_carry_the_redacted_units(tmp_path):
    p = write_cache(tmp_path, {"test-river-ma": {"units": [unit(sewage=True), unit("MA002", listed=False)]},
                               "untracked-ma": {"units": [unit("MA009")]}},
                    audit={"test-river-ma": [{"au_id": "MA003", "au_name": f"Test River {MAIL}"}]})
    st, a, out, rows = run_hook(tmp_path, p)
    block = X.assess_mod.water_block(a, "test-river-ma")
    assert [u["au_id"] for u in block["units"]] == ["MA001", "MA002"] and block["source"]["name"] == "EPA ATTAINS"
    assert block["units"][0]["location"] == unit()["location"]
    assert X.assess_mod.water_block(a, "other-pond-ma") is None and "untracked-ma" not in a["waters"]   # no units
    index = json.loads((out / "assessments.json").read_text())
    assert set(index["waters"]) == {"test-river-ma"} and index["waters"]["test-river-ma"]["pathogen_listed"] == 1
    assert rows == 2
    text = (out / "csv" / "assessments.csv").read_text()
    published = json.dumps(block) + (out / "assessments.json").read_text() + text
    assert MAIL in published and NAME in published and "audit" not in published
    assert next(csv.DictReader(io.StringIO(text)))["location"].endswith(f"{MAIL}, attention {NAME}")
    assert XA.meta(a) == {"built": AT, "waters_with_units": 1, "waters_pathogen_listed": 1, "waters_sewage_named": 1,
                          "waters_capped": 0, "unavailable": None}


MALFORMED = {
    "a null unit": {"units": [None]},
    "units not a list": {"units": {"au_id": "MA001"}},
    "pathogens not a list": {"units": [unit(pathogens="Cause")]},
    "a null pathogen": {"units": [unit(pathogens=[None])]},
    "a pathogen year as text": {"units": [unit(pathogens=[{"status": "Cause", "first_listed": "2010"}])]},
    "match not an object": {"units": [unit(match=[])]},
    "a match distance as text": {"units": [unit(match={"method": "geometry+name", "distance_m": "12"})]},
    "recreation not an object": {"units": [unit(recreation="Not Supporting")]},
    "recreation uses not text": {"units": [unit(recreation={"support": "Not Supporting", "uses": [1]})]},
    "a sewage source not an object": {"units": [unit(sewage_sources=["CSO"])]},
    "a cycle as text": {"units": [unit(cycle="2024")]},
    "a size not finite": {"units": [unit(size=float("inf"))]},
    "a report address elsewhere": {"units": [unit(report_url="javascript:alert(1)")]},
    "no unit id": {"units": [unit(au_id="")]},
}


@pytest.mark.parametrize("bad", list(MALFORMED), ids=list(MALFORMED))
def test_a_malformed_cache_leaves_every_assessment_null_says_why_and_never_raises(tmp_path, capsys, bad):
    p = write_cache(tmp_path, {"test-river-ma": MALFORMED[bad], "other-pond-ma": {"units": [unit("MA005")]}})
    st, a, out, rows = run_hook(tmp_path, p)
    assert X.assess_mod.water_block(a, "test-river-ma") is None and X.assess_mod.water_block(a, "other-pond-ma") is None
    m = XA.meta(a)
    assert m["waters_with_units"] == 0 and m["unavailable"].startswith("the assessment file does not have the expected form")
    assert json.loads((out / "assessments.json").read_text())["waters"] == {}
    assert rows == 0 and not (out / "csv" / "assessments.csv").exists()
    assert "no state assessments on the water pages" in capsys.readouterr().out


@pytest.mark.parametrize("cache", ['{"waters": []}', '["not", "an", "object"]', '{"built": "' + AT + '", "waters": {},'
                                   ' "source": "EPA"}', "{not json", '{"built": "not a time", "waters": {}}'])
def test_a_cache_of_another_shape_or_unreadable_shows_nothing(tmp_path, cache):
    p = tmp_path / "attains-waters.json"
    p.write_text(cache)
    st, a, out, rows = run_hook(tmp_path, p)
    assert a["waters"] == {} and a["unavailable"] and rows == 0


def test_with_no_cache_the_export_runs_and_says_so(tmp_path, capsys):
    st, a, out, rows = run_hook(tmp_path, tmp_path / "none.json")
    assert X.assess_mod.water_block(a, "test-river-ma") is None and rows == 0
    assert XA.meta(a)["unavailable"] == "no assessment file for this export"
    assert json.loads((out / "assessments.json").read_text()) == {"built": None, "source": None, "waters": {}}
    assert "no state assessments on the water pages (no assessment file for this export)" in capsys.readouterr().out


def test_the_hook_changes_no_status_colour_or_reach(tmp_path):
    st = status()
    before = copy.deepcopy(st)
    p = write_cache(tmp_path, {"test-river-ma": {"units": [unit(sewage=True)]},
                               "other-pond-ma": {"units": [unit("MA005", listed=False)]}})
    _, a, out, rows = run_hook(tmp_path, p, st=st)
    assert st == before                                             # statuses, reasons, reaches, placements: as built
    assert st["waters"]["test-river-ma"]["status"] == "red"
    assert st["waters"]["other-pond-ma"]["status"] == before["waters"]["other-pond-ma"]["status"] != "red"
    block = X.assess_mod.water_block(a, "other-pond-ma")
    assert block["summary"]["pathogen_listed"] == 0
    keys = set(block) | {k for u in block["units"] for k in u}
    assert not keys & {"status", "colour", "color", "reach", "reasons", "until", "rule"}
    # with no cache, a malformed one or a valid one, the status is the same
    for cache in (tmp_path / "none.json", write_cache(tmp_path / "m", {"test-river-ma": {"units": [None]}}), p):
        st2 = status()
        X.public_assessments(st2, redactor(tmp_path), out_dir=tmp_path / "out2", path=cache, now=AT)
        assert st2 == before


def test_the_export_lists_the_assessment_files_and_scans_them():
    assert not hasattr(X, "PUBLIC_PAYLOADS")  # removal check traverses every file
    assert "assessments.json" in X.__doc__ and "`assessment` in waters/<slug>.json" in X.__doc__
    assert "assessments.csv" in X.__doc__


# ---------------------------------------------------------------- the farming sources (docs/attains.md)

OLD_GOLDEN = Path(__file__).resolve().parent / "fixtures" / "attains_cache_before_farm_sources.json"


def old_cache_waters() -> dict:
    """Units as a cache written before the farming sources holds them: no farm_sources, source_rows,
    source_rows_cycle or sources_unknown (plain location text, so the stored copy holds no contact detail)."""
    loc = {"location": "Test River from the dam to the mouth"}
    return {"test-river-ma": {"units": [unit("MA003", listed=False, sewage=True, **loc), unit("MA002", listed=False, **loc),
                                        unit(sewage=True, **loc), unit("MA004", **loc)]},
            "other-pond-ma": {"units": [unit("MA005", listed=False, **loc)]}}


def test_a_cache_written_before_the_farming_sources_is_published_byte_for_byte_as_before(tmp_path):
    p = write_cache(tmp_path, old_cache_waters())
    st, a, out, rows = run_hook(tmp_path, p)
    golden = json.loads(OLD_GOLDEN.read_text())          # what the export made of this cache before the change
    for slug in ("test-river-ma", "other-pond-ma"):
        block = json.dumps(X.assess_mod.water_block(a, slug), ensure_ascii=False, separators=(",", ":"))
        assert block == golden["blocks"][slug]
        assert "farm" not in block and "source_rows" not in block and "sources_unknown" not in block
    assert (out / "assessments.json").read_text() == golden["index"]
    assert XA.meta(a) == golden["meta"]
    # the download: the columns before, then the four new ones, empty for such a unit
    text = (out / "csv" / "assessments.csv").read_text()
    head, *body = list(csv.reader(io.StringIO(text)))
    assert head == golden["csv_header"] + ["farm_sources", "farm_kinds", "source_rows", "sources_unknown"]
    assert [r[:len(golden["csv_header"])] for r in body] == golden["csv_rows"]
    assert all(r[-4:] == ["", "", "", ""] for r in body) and rows == 5


FARM = [{"name": "LIVESTOCK (GRAZING OR FEEDING OPERATIONS)", "kind": "livestock", "confirmed": False,
         "cause": "ESCHERICHIA COLI (E. COLI)", "cycle": 2024}]


def test_the_farming_sources_go_through_the_export_with_their_counts(tmp_path):
    farm = unit("MA010", farm_sources=[{**FARM[0], "name": f"{FARM[0]['name']} ({MAIL})"}], source_rows=2,
                source_rows_cycle=2024, sources_unknown=False, sources_cycle=2024)
    sewage = unit(sewage=True, farm_sources=[], source_rows=1, source_rows_cycle=2024, sources_unknown=False)
    unknown = unit("MA011", farm_sources=[], source_rows=3, source_rows_cycle=2024, sources_unknown=True)
    none = unit("MA012", listed=False, farm_sources=[], source_rows=0, source_rows_cycle=None, sources_unknown=False)
    p = write_cache(tmp_path, {"test-river-ma": {"units": [none, unknown, farm, sewage]}})
    st, a, out, rows = run_hook(tmp_path, p)
    block = X.assess_mod.water_block(a, "test-river-ma")
    # a pathogen listing first, then a sewage source named, then a farming source named, then distance
    assert [u["au_id"] for u in block["units"]] == ["MA001", "MA010", "MA011", "MA012"]
    f = block["units"][1]
    assert f["farm_sources"] == [{"name": f"LIVESTOCK (GRAZING OR FEEDING OPERATIONS) ({MAIL})",   # the state's words
                                  "kind": "livestock", "confirmed": False, "cause": "ESCHERICHIA COLI (E. COLI)",
                                  "cycle": 2024}]
    assert f["sewage_sources"] == [] and block["units"][0]["farm_sources"] == []
    assert block["units"][0]["sewage_sources"] == [{"name": "COMBINED SEWER OVERFLOWS", "kind": "cso", "confirmed": True,
                                                    "cause": "ESCHERICHIA COLI (E. COLI)", "cycle": 2024}]
    assert (f["source_rows"], f["source_rows_cycle"], f["sources_unknown"]) == (2, 2024, False)
    assert block["units"][2]["sources_unknown"] is True and block["units"][3]["source_rows"] == 0
    assert block["summary"] == {"units": 4, "pathogen_listed": 3, "sewage_named": 1, "farm_named": 1,
                                "latest_cycle": 2024, "states": ["MA"], "units_total": 4, "pathogen_listed_total": 3,
                                "sewage_named_total": 1, "farm_named_total": 1}
    index = json.loads((out / "assessments.json").read_text())
    assert index["waters"]["test-river-ma"]["farm_named_total"] == 1
    got = {r["au_id"]: r for r in csv.DictReader(io.StringIO((out / "csv" / "assessments.csv").read_text()))}
    assert (got["MA010"]["farm_sources"], got["MA010"]["farm_kinds"], got["MA010"]["source_rows"],
            got["MA010"]["sources_unknown"]) == (f"LIVESTOCK (GRAZING OR FEEDING OPERATIONS) ({MAIL})", "livestock",
                                                 "2", "false")
    assert (got["MA011"]["source_rows"], got["MA011"]["sources_unknown"]) == ("3", "true")
    assert (got["MA012"]["source_rows"], got["MA012"]["sources_unknown"]) == ("0", "false")


BAD_FARM = {
    "farm_sources not a list": {"units": [unit(farm_sources="AGRICULTURE")]},
    "a farming source not an object": {"units": [unit(farm_sources=["AGRICULTURE"])]},
    "a farming source cycle as text": {"units": [unit(farm_sources=[{**FARM[0], "cycle": "2024"}])]},
    "a farming source confirmed as text": {"units": [unit(farm_sources=[{**FARM[0], "confirmed": "N"}])]},
    "source_rows as text": {"units": [unit(source_rows="2")]},
    "source_rows negative": {"units": [unit(source_rows=-1)]},
    "source_rows true": {"units": [unit(source_rows=True)]},
    "source_rows a fraction": {"units": [unit(source_rows=1.5)]},
    "source_rows_cycle as text": {"units": [unit(source_rows_cycle="2024")]},
    "sources_unknown as text": {"units": [unit(sources_unknown="Y")]},
    # a key that is present has its type: null is not a list, a count or true or false
    "farm_sources null": {"units": [unit(farm_sources=None)]},
    "source_rows null": {"units": [unit(source_rows=None)]},
    "sources_unknown null": {"units": [unit(sources_unknown=None)]},
    "source_rows_cycle a fraction": {"units": [unit(source_rows_cycle=2024.5)]},
}


def test_a_null_source_rows_cycle_is_valid_and_a_missing_key_keeps_the_cache_valid(tmp_path):
    ok = unit("MA010", farm_sources=[], source_rows=0, source_rows_cycle=None, sources_unknown=False)
    p = write_cache(tmp_path, {"test-river-ma": {"units": [ok, unit("MA011")]}})
    st, a, out, rows = run_hook(tmp_path, p)
    assert a["unavailable"] is None and rows == 2
    for key in ("farm_sources", "source_rows", "source_rows_cycle", "sources_unknown"):
        assert XA.unit_problem({k: v for k, v in ok.items() if k != key}) is None, key


@pytest.mark.parametrize("bad", list(BAD_FARM), ids=list(BAD_FARM))
def test_a_farming_field_of_another_type_leaves_every_assessment_null(tmp_path, bad):
    p = write_cache(tmp_path, {"test-river-ma": BAD_FARM[bad], "other-pond-ma": {"units": [unit("MA005")]}})
    st, a, out, rows = run_hook(tmp_path, p)
    assert a["waters"] == {} and a["unavailable"].startswith("the assessment file does not have the expected form")
    assert rows == 0
