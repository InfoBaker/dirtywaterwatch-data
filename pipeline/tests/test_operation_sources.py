"""data/operation-sources.json: one row for each state, the District of Columbia and Puerto Rico, saying which public
lists of animal feeding operations were found for it and whether the site reads them; its rows reach coverage.json as
farm_operations (export/coverage.py).
Run from pipeline/: python -m pytest tests/test_operation_sources.py -q
"""
from __future__ import annotations

import importlib
import json
import re
from datetime import date
from pathlib import Path

import pytest

from export import coverage as cov
from operations import base

ROOT = Path(__file__).resolve().parents[2]
DOC = json.loads((ROOT / "data" / "operation-sources.json").read_text(encoding="utf-8"))
ROWS = DOC["jurisdictions"]
JURISDICTIONS = set(cov.STATE_NAMES)
KEYS = ["state", "sources", "status", "barrier", "barrier_text", "status_text", "request", "checked"]
STATUSES = {"read", "list_with_points", "list_without_points", "names_only", "stale", "blocked", "list_none_in_force",
            "epa_only", "none_found"}
CHECKED_AP = "(checked Dec. 22, 2026)."
BARRIERS = set(json.loads((ROOT / "data" / "notice-channels" / "_schema.json").read_text())["schema"]["enums"]["barrier"])


NOT_YET = "Our map does not show it yet."


def none_found_sentence(st):
    name = cov.STATE_NAMES[st]
    name = "the District of Columbia" if st == "DC" else name
    scope = "list" if st in ("DC", "PR") else "statewide list"        # the District and Puerto Rico are not states
    return f"We found no public {scope} of animal feeding operations for {name} (searched Dec. 22, 2026)."


def epa_only_sentence(st):
    return f"EPA's permit file is the only public list of feeding operations we have read for {cov.STATE_NAMES[st]} " \
           "(checked Dec. 22, 2026)."


def sentences(row):
    """The row's status_text in its sentences: one, and for a list with points that no reader reads yet the fixed
    second sentence about the map."""
    text = row["status_text"]
    if row["status"] == "list_with_points":
        assert text.endswith(f"{CHECKED_AP} {NOT_YET}")
        return [text[:-len(NOT_YET) - 1], NOT_YET]
    assert NOT_YET not in text
    return [text]


def test_one_row_for_each_state_the_district_and_puerto_rico_in_order():
    assert len(JURISDICTIONS) == 52
    assert [r["state"] for r in ROWS] == sorted(JURISDICTIONS)
    assert set(DOC) == {"_doc", "jurisdictions"}


@pytest.mark.parametrize("row", ROWS, ids=[r["state"] for r in ROWS])
def test_every_row_has_its_keys_and_values(row):
    assert list(row) == KEYS
    assert row["status"] in STATUSES
    assert isinstance(row["sources"], list) and all(isinstance(s, str) for s in row["sources"])
    assert date.fromisoformat(row["checked"]) <= date(2026, 12, 22)
    assert row["request"] is None or (isinstance(row["request"], str) and row["request"].startswith("docs/requests/"))
    # a barrier with its one plain sentence, said once: in barrier_text, or in status_text for a blocked list
    assert row["barrier"] is None or row["barrier"] in BARRIERS
    if row["barrier"] is None:
        assert row["barrier_text"] is None
    elif row["status"] == "blocked":
        assert row["barrier_text"] is None and "bot check" in row["status_text"]
    else:
        assert row["barrier_text"].endswith(CHECKED_AP)
    assert (row["status"] == "blocked") <= (row["barrier"] is not None)
    # every row but a read one has its sentence; a read list's counts are printed instead
    assert (row["status_text"] is None) == (row["status"] == "read")
    texts = [row["barrier_text"]] + (sentences(row) if row["status_text"] is not None else [])
    for text in texts:
        if text is not None:
            assert text == text.strip() and text.endswith(".") and len(text) < 220
            assert re.sub(r"\b(?:Dec|Sept)\. ", "", text).count(". ") == 0         # one sentence
            assert "2026-12-22" not in text and "CAPTCHA" not in text
    # "none found" is said as a search, never as a fact about the state; a status that found something says it
    if row["status"] == "none_found":
        assert row["status_text"] == none_found_sentence(row["state"])
    elif row["status"] == "epa_only":
        # the one list read for it, said as what was read: never that the state has no list of its own
        assert row["status_text"] == epa_only_sentence(row["state"])
        assert "found no" not in row["status_text"] and "lists the state's" not in row["status_text"]
    elif row["status"] != "read":
        assert sentences(row)[0].endswith(CHECKED_AP)


def test_read_rows_name_the_readers_and_their_registry_files():
    readers = {}
    for name in base.READERS:
        mod = importlib.import_module(f"operations.{name}")
        readers.setdefault(mod.STATE, []).append(mod.SOURCE_ID)
    read = {r["state"]: r["sources"] for r in ROWS if r["status"] == "read"}
    assert read == {st: sorted(ids) for st, ids in readers.items()}
    for r in ROWS:
        assert bool(r["sources"]) == (r["status"] == "read")
        for sid in r["sources"]:
            assert (ROOT / "data" / "sources" / f"{sid}.yaml").exists()


def test_the_barriers_recorded_are_the_bot_checks_and_sign_ins_met():
    assert {r["state"]: r["barrier"] for r in ROWS if r["barrier"]} == {
        "AL": "bot_wall", "AR": "bot_wall", "AZ": "bot_wall", "KS": "bot_wall"}


def test_the_four_states_say_what_the_search_found():
    rows = {r["state"]: r for r in ROWS}
    assert (rows["AL"]["status"], rows["AL"]["status_text"]) == (
        "blocked", "Alabama's Department of Environmental Management offers a search of feeding operation "
                   "registrations behind a bot check (checked Dec. 22, 2026).")
    assert (rows["AR"]["status"], rows["AR"]["status_text"], rows["AR"]["barrier_text"]) == (
        "list_none_in_force", "Arkansas' state permit database lists 235 animal waste permits, each voided, not issued "
                              "or transferred (checked Dec. 22, 2026).",
        "The Arkansas Department of Agriculture's page on liquid animal waste permits returned a bot check (checked "
        "Dec. 22, 2026).")
    assert (rows["OR"]["status"], rows["OR"]["status_text"]) == (
        "list_without_points", "The Oregon Department of Agriculture's permit renewal notice list of Sept. 3, 2026, "
                               "gives operations' names, cities, counties, ZIP codes and animal types (checked Dec. 22, "
                               "2026).")
    assert rows["KS"]["barrier_text"] == ("Kansas' livestock waste management pages returned a bot check, and its "
                                          "permit system opened on a sign-in page (checked Dec. 22, 2026).")


def test_each_form_says_what_the_list_gives_and_nothing_a_list_does_not_say():
    rows = {r["state"]: r for r in ROWS}
    for r in ROWS:
        text = r["status_text"] or ""
        low = text.lower()
        for word in ("safe", "clean", "releas", "discharged", "spill", "violat", "illegal", "posts no", "will ",
                     "soon", "about ", "cloudflare", "recaptcha"):
            assert word not in low, (r["state"], word)
        if r["status"] in ("list_without_points", "names_only"):
            assert " give" in text, r["state"]
        if r["state"] in ("DC", "PR"):
            assert "statewide" not in low
    assert rows["VT"]["status_text"].endswith("give names and towns (checked Dec. 22, 2026).")
    assert rows["FL"]["status_text"] == ("The Florida Department of Environmental Protection publishes a map of "
                                         "permitted animal feeding operations (checked Dec. 22, 2026). Our map does "
                                         "not show it yet.")
    assert rows["CT"]["status_text"] == ("EPA's permit file is the only public list of feeding operations we have "
                                         "read for Connecticut (checked Dec. 22, 2026).")
    assert rows["TN"]["status_text"] == ("EPA's permit file is the only public list of feeding operations we have "
                                         "read for Tennessee (checked Dec. 22, 2026).")
    assert rows["DC"]["status_text"] == ("We found no public list of animal feeding operations for the District of "
                                         "Columbia (searched Dec. 22, 2026).")
    assert rows["ID"]["status"] == "stale" and "2015 and 2017" in rows["ID"]["status_text"]


# ------------------------------------------------------------------ coverage.json farm_operations

def test_coverage_carries_each_row_and_counts_only_for_a_live_state(tmp_path):
    rows = cov.load_operation_sources()
    assert set(rows) == JURISDICTIONS
    index = {"IA": {"count_drawn": 3, "count_listed": 5, "count_not_in_force": 1, "box": None,
                    "detail_version": "0123abcd", "sources": [{"source_id": "ia-dnr-afo"}]},
             "CA": {"count_drawn": 9, "count_listed": 9, "count_not_in_force": 0, "box": None,
                    "detail_version": "0123abce", "sources": [{"source_id": "ca-ciwqs-cafo"}]}}
    got = cov.farm_operations(rows, {"operations": {"live_states": ["IA"]}}, index)
    assert set(got) == JURISDICTIONS
    assert got["IA"] == {**rows["IA"], "counts": {"count_drawn": 3, "count_listed": 5, "count_not_in_force": 1},
                         "lists": [{"source_id": "ia-dnr-afo"}]}
    assert got["CA"] == rows["CA"] and got["AL"] == rows["AL"]          # outside live_states: its row only
    assert cov.farm_operations(rows, {"operations": {"live_states": []}}, index)["IA"] == rows["IA"]


def test_coverage_json_states_get_farm_operations_beside_farm_law(tmp_path):
    index = tmp_path / "index.json"
    index.write_text(json.dumps({"MT": {"count_drawn": 2, "count_listed": 3, "count_not_in_force": 1, "box": None,
                                        "sources": []}}))
    out = cov.coverage([], [], [], [], [], {"operations": {"live_states": ["MT"]}}, "2026-12-22T09:00:00Z",
                       live=["MT", "AL"], operations_index_path=index)
    assert out["states"]["MT"]["farm_operations"]["counts"] == {"count_drawn": 2, "count_listed": 3,
                                                                 "count_not_in_force": 1}
    assert out["states"]["AL"]["farm_operations"]["status"] == "blocked"
    assert "counts" not in out["states"]["AL"]["farm_operations"]
    out = cov.coverage([], [], [], [], [], {}, "2026-12-22T09:00:00Z", live=["MT"],
                       operation_sources_path=tmp_path / "absent.json", operations_index_path=index)
    assert "farm_operations" not in out["states"]["MT"]
