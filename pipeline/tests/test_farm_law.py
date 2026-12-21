"""data/farm-reporting-law.json: each live jurisdiction's law on reporting a release of manure or other animal waste,
and its export as `farm_law` per state in coverage.json (export/coverage.py). Run from pipeline/:
python -m pytest tests/test_farm_law.py -q
"""
from __future__ import annotations

import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import DATA_DIR  # noqa: E402
from export import coverage as C  # noqa: E402

LAW_FILE = DATA_DIR / "farm-reporting-law.json"
LAW = json.loads(LAW_FILE.read_text(encoding="utf-8"))
LIVE = json.loads((DATA_DIR / "rules.json").read_text(encoding="utf-8"))["live_states"]
NOW = "2026-12-21T12:00:00Z"

KEYS = {"duty", "duty_cite", "public_notice", "public_notice_text", "published", "published_text", "barrier",
        "barrier_text", "read_by_site", "checked", "sources", "verified", "unverified"}
PUBLIC_NOTICE = {"none_found", "none", "press_release", "downstream_users", "local_officials", "public_alert",
                 "agency_posts", "landowners"}
PUBLISHED = {"dated_rows", "undated_rows", "complaints_only", "enforcement_only", "yearly_totals", "none"}
BARRIER = {"none", "not_posted", "no_duty", "confidential", "refuses_reader", "login", "print_only", "partial",
           "no_dates", "no_bulk_download", "fields_withheld"}
UNVERIFIED_GROUPS = {"duty", "duty_cite", "public_notice", "published", "barrier"}
PROSE = ("duty", "public_notice_text", "published_text", "barrier_text")
# proper names that hold a checked word and make no claim about any water
NAMES = re.compile(r"Clean Water (?:Branch|Act)", re.I)
VERDICT = re.compile(r"\b(?:safe|safely|safety|unsafe|clean|cleaner)\b", re.I)
FIRST_PERSON = re.compile(r"\b(?:we|our|ours|us|i|my|me)\b", re.I)


def test_every_live_jurisdiction_has_one_entry_and_nothing_else():
    assert len(LIVE) == 52
    assert set(LAW) == set(LIVE)
    assert list(LAW) == list(LIVE)          # in live_states order


@pytest.mark.parametrize("st", LIVE)
def test_shape_and_allowed_values(st):
    e = LAW[st]
    assert set(e) == KEYS
    assert e["public_notice"] is None or e["public_notice"] in PUBLIC_NOTICE
    assert e["published"] is None or e["published"] in PUBLISHED
    assert e["barrier"] is None or e["barrier"] in BARRIER
    for k in PROSE + ("duty_cite",):
        assert e[k] is None or (isinstance(e[k], str) and e[k].strip() == e[k] and e[k])
    for enum, text in (("public_notice", "public_notice_text"), ("published", "published_text"),
                       ("barrier", "barrier_text")):
        if e[enum] is None:                  # no class without a fact to rest on
            assert e[text] is None and enum in e["unverified"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["checked"])
    assert e["read_by_site"] == [] or all(isinstance(s, str) and s for s in e["read_by_site"])
    assert isinstance(e["verified"], bool)
    assert isinstance(e["unverified"], list) and set(e["unverified"]) <= UNVERIFIED_GROUPS
    assert len(set(e["unverified"])) == len(e["unverified"])
    for s in e["sources"]:
        assert set(s) == {"title", "url"} and isinstance(s["title"], str) and s["title"]
        assert s["url"] is None or s["url"].startswith("https://")


@pytest.mark.parametrize("st", LIVE)
def test_verified_means_duty_and_cite_present_and_nothing_under_review(st):
    e = LAW[st]
    if e["verified"]:
        assert e["duty"] and e["duty_cite"] and e["unverified"] == []
    else:
        assert e["unverified"] or not e["duty"] or not e["duty_cite"]
    if e["duty"] is None:
        assert "duty" in e["unverified"]
    if e["duty_cite"] is None:
        assert "duty_cite" in e["unverified"]


@pytest.mark.parametrize("st", LIVE)
def test_sentences_carry_no_verdict_no_first_person_and_no_citation(st):
    e = LAW[st]
    for k in PROSE:
        text = e[k]
        if not text:
            continue
        masked = NAMES.sub("NAME", text)
        assert not VERDICT.search(masked), (st, k, text)
        assert not FIRST_PERSON.search(masked), (st, k, text)
        assert text.endswith((".", ".\"")), (st, k, text)
    for part in (e["duty_cite"] or "").split("; "):
        if part:
            assert part not in (e["duty"] or ""), (st, part)


def test_the_verdict_mask_still_catches_a_verdict_beside_a_name():
    text = "The Clean Water Branch says the water is clean."
    assert VERDICT.search(NAMES.sub("NAME", text))


def test_the_loader_skips_notes_and_reads_nothing_from_a_missing_or_broken_file(tmp_path):
    assert C.load_farm_law(tmp_path / "absent.json") == {}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert C.load_farm_law(bad) == {}
    f = tmp_path / "law.json"
    f.write_text(json.dumps({"_about": {"x": 1}, "ma": {"duty": "d"}}), encoding="utf-8")
    assert C.load_farm_law(f) == {"MA": {"duty": "d"}}
    assert C.load_farm_law() == LAW            # the data file by default


def _cov(path, live=("MA", "IA", "PR")):
    return C.coverage([], [], [], [], [], {}, NOW, live=list(live), farm_law_path=path)


def test_coverage_carries_each_states_farm_law_from_the_file():
    cov = _cov(LAW_FILE)
    for st in ("MA", "IA", "PR"):
        assert cov["states"][st]["farm_law"] == LAW[st]


def test_coverage_reads_the_data_file_when_no_path_is_given():
    cov = C.coverage([], [], [], [], [], {}, NOW, live=["IL"])
    assert cov["states"]["IL"]["farm_law"] == LAW["IL"]


def test_a_missing_file_leaves_the_key_out_and_changes_nothing_else(tmp_path):
    without = _cov(tmp_path / "absent.json")
    with_law = _cov(LAW_FILE)
    assert all("farm_law" not in row for row in without["states"].values())
    stripped = {st: {k: v for k, v in row.items() if k != "farm_law"} for st, row in with_law["states"].items()}
    assert stripped == without["states"]
    assert {k: v for k, v in with_law.items() if k != "states"} == {k: v for k, v in without.items() if k != "states"}


def test_a_state_the_file_does_not_hold_has_no_key_and_a_state_with_no_row_gets_none(tmp_path):
    f = tmp_path / "law.json"
    f.write_text(json.dumps({"MA": LAW["MA"], "ZZ": LAW["MA"]}), encoding="utf-8")
    cov = _cov(f, live=("MA", "IA"))
    assert cov["states"]["MA"]["farm_law"] == LAW["MA"]
    assert "farm_law" not in cov["states"]["IA"]
    assert "ZZ" not in cov["states"]
