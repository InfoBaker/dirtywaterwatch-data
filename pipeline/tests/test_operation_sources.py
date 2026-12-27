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


NOT_SHOWN = "Our map does not show it."
EPA = "us-epa-icis-cafo"
# the jurisdictions EPA's permit file holds at least one feeding operation permit for (its registry file's states)
EPA_STATES = set(__import__("yaml").safe_load((ROOT / "data" / "sources" / f"{EPA}.yaml").read_text())["states"])


def none_found_sentence(st):
    name = cov.STATE_NAMES[st]
    name = "the District of Columbia" if st == "DC" else name
    scope = "list" if st in ("DC", "PR") else "statewide list"        # the District and Puerto Rico are not states
    return f"We found no public {scope} of animal feeding operations for {name} (searched Dec. 22, 2026)."


def epa_only_sentence(st, day="Dec. 22, 2026"):
    return f"EPA's permit file is the only public list of feeding operations we have read for {cov.STATE_NAMES[st]} " \
           f"(checked {day})."


# the rows that joined EPA's file with its unpermitted facility records (Hawaii, Louisiana and New Jersey by the farm
# permit set too), checked on Dec. 22, 2026 (the search of their own pages)
EPA_JOINED = {"HI", "LA", "ND", "NJ"}
JOINED_DAY = "Dec. 22, 2026"


AP_MONTHS = ("Jan.", "Feb.", "March", "April", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec.")


def row_day(row):
    """The AP day of a row's check date, as its sentences print it ("Dec. 22, 2026")."""
    d = date.fromisoformat(row["checked"])
    return f"{AP_MONTHS[d.month - 1]} {d.day}, {d.year}"


def epa_after_a_list(st):
    """The older end of an epa_only sentence, after what the state publishes that is not read yet: kept by the rows in
    OLDER_EPA_ONLY_FORM only."""
    return f"; we read EPA's permit file for {cov.STATE_NAMES[st]} (checked Dec. 22, 2026)."


# epa_only rows whose sentence keeps the older form (what the state publishes, then "we read EPA's permit file"); each
# is pinned word for word below and changes with the state's own list
OLDER_EPA_ONLY_FORM = set()      # Georgia and Pennsylvania left the set: their rows are read


def sentences(row):
    """The row's status_text in its sentences: one, and for a list with points that no reader reads yet the fixed
    second sentence about the map."""
    text = row["status_text"]
    if row["status"] == "list_with_points":
        assert text.endswith(f"{CHECKED_AP} {NOT_SHOWN}")
        return [text[:-len(NOT_SHOWN) - 1], NOT_SHOWN]
    assert NOT_SHOWN not in text
    return [text]


def test_one_row_for_each_state_the_district_and_puerto_rico_in_order():
    assert len(JURISDICTIONS) == 52
    assert [r["state"] for r in ROWS] == sorted(JURISDICTIONS)
    assert set(DOC) == {"_doc", "jurisdictions"}


def test_the_doc_says_where_a_barrier_sentence_is_printed_and_what_may_sit_beside_epas_file():
    doc = DOC["_doc"]
    assert "barrier_text, one public sentence, printed after the lists' lines for every status" in doc
    assert "barrier_text after EPA's list" not in doc
    assert "EPA's own copy of a state's records" in doc


@pytest.mark.parametrize("row", ROWS, ids=[r["state"] for r in ROWS])
def test_every_row_has_its_keys_and_values(row):
    assert list(row) == KEYS
    assert row["status"] in STATUSES
    assert isinstance(row["sources"], list) and all(isinstance(s, str) for s in row["sources"])
    assert date.fromisoformat(row["checked"]) <= date(2026, 12, 25)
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
        # the site prints the sentence under EPA's list, which the page already names and counts: where the state
        # publishes a list not read yet, what it is, with the date, and EPA's file is not named again; otherwise that
        # EPA's file is the one list read. Never that the state has no list of its own.
        if row["state"] not in OLDER_EPA_ONLY_FORM:
            assert row["status_text"] == epa_only_sentence(row["state"], row_day(row)) or (
                row["status_text"].endswith(f" {CHECKED_AP}") and "EPA" not in row["status_text"]
                and cov.STATE_NAMES[row["state"]] in row["status_text"]
                and len(row["status_text"]) > len(CHECKED_AP) + 40), row["state"]
        assert "found no" not in row["status_text"] and "lists the state's" not in row["status_text"]
    elif row["status"] != "read":
        assert sentences(row)[0].endswith(CHECKED_AP)


# registered readers whose state's row does not name them yet: read each week and exported nowhere until the row
# changes over to them, once their runner has read it (none since Kansas' row named the department's notices in the
# Kansas Register, read on the Mac's runner, beside EPA's permit file)
READ_NOT_SHOWN = {}
# of those, the lists that are to replace EPA's file in their state's row (the others are to be named beside it)
CHANGE_OVER = set()


def test_read_rows_name_the_readers_and_their_registry_files():
    readers = {}
    for name in base.READERS:
        mod = importlib.import_module(f"operations.{name}")
        if mod.STATE != "US":                                       # EPA's national file: below
            readers.setdefault(mod.STATE, []).append(mod.SOURCE_ID)
    read = {r["state"]: sorted(s for s in r["sources"] if s != EPA) for r in ROWS if r["status"] == "read"}
    # a state's readers less the ones its row does not name yet (READ_NOT_SHOWN): a state may have both
    waiting = {s for ids in READ_NOT_SHOWN.values() for s in ids}
    shown = {st: sorted(s for s in ids if s not in waiting) for st, ids in readers.items()}
    assert read == {st: ids for st, ids in shown.items() if ids}
    assert all(set(ids) <= set(readers.get(st, ())) and not set(ids) & set(read.get(st, ()))
               for st, ids in READ_NOT_SHOWN.items())
    for r in ROWS:
        assert bool(r["sources"]) == (r["status"] == "read" or r["sources"] == [EPA])
        for sid in r["sources"]:
            assert (ROOT / "data" / "sources" / f"{sid}.yaml").exists()


def beside_epa(sid: str) -> bool:
    """The source's registry file says beside_epa: true: its list is shown beside EPA's permit file, without the
    records EPA's file lists too (export/operations.py, "A list beside EPA's permit file")."""
    reg = __import__("yaml").safe_load((ROOT / "data" / "sources" / f"{sid}.yaml").read_text())
    return isinstance(reg, dict) and reg.get("beside_epa") is True


def names_both_wrongly(row, declared=beside_epa) -> bool:
    """True when the row names EPA's national file and a source of the state's own that does not declare beside_epa:
    the export would show an operation the two lists share twice."""
    own = [s for s in row["sources"] if s != EPA]
    return bool(own) and EPA in row["sources"] and not all(declared(s) for s in own)


def test_a_row_names_its_states_own_sources_or_epas_file_never_both():
    """The export carries a state's records from the sources its row names and only those, so no row names both a
    source of the state's own and EPA's national file, but for a list whose registry file declares beside_epa (the
    export leaves out of it every record EPA's file lists too); "read" exactly when the row names a source of its
    own, "epa_only" exactly when it names only EPA's."""
    for r in ROWS:
        own = [s for s in r["sources"] if s != EPA]
        assert not names_both_wrongly(r), r["state"]
        assert (r["status"] == "read") == bool(own), r["state"]
        assert (r["status"] == "epa_only") == (r["sources"] == [EPA]), r["state"]


def test_a_list_named_beside_epas_file_without_the_declaration_fails_the_registry_check():
    """The rule binds every list without the declaration: Pennsylvania's report (no beside_epa in its file) named
    beside EPA's file is refused; the same row with the declaration, or a row of one kind of source, is not."""
    assert not beside_epa("pa-dep-cafo")
    assert names_both_wrongly({"state": "PA", "sources": [EPA, "pa-dep-cafo"]})
    assert names_both_wrongly({"state": "PA", "sources": ["pa-dep-cafo", EPA]})
    assert not names_both_wrongly({"state": "PA", "sources": [EPA, "pa-dep-cafo"]}, declared=lambda s: True)
    assert names_both_wrongly({"state": "XX", "sources": [EPA, "xx-a", "xx-b"]}, declared=lambda s: s == "xx-a")
    assert not names_both_wrongly({"state": "PA", "sources": [EPA]})
    assert not names_both_wrongly({"state": "PA", "sources": ["pa-dep-cafo"]})
    # only the value true declares it
    for value in ("true", 1, "yes", None):
        assert names_both_wrongly({"state": "PA", "sources": [EPA, "pa-dep-cafo"]},
                                  declared=lambda s, v=value: {"beside_epa": v}.get("beside_epa") is True)


def test_epas_file_is_named_exactly_where_no_list_of_the_states_own_is_read_and_it_holds_a_permit():
    """A state whose row names a list of its own names EPA's file only beside a list that declares beside_epa (the
    export shows an operation on both once, as EPA's record): Georgia's, Nevada's, Connecticut's, Idaho's, Utah's,
    Alabama's and Kansas';
    every other jurisdiction the file holds a permit for names it, and an epa_only row always does."""
    named = {r["state"] for r in ROWS if EPA in r["sources"]}
    own = {r["state"] for r in ROWS if r["status"] == "read"}
    beside = {r["state"] for r in ROWS if EPA in r["sources"] and r["status"] == "read"}
    assert beside == {"AL", "CT", "GA", "ID", "KS", "NV", "UT"}
    assert named == (EPA_STATES - own) | beside
    assert named & own == beside
    assert {r["state"] for r in ROWS if r["status"] == "epa_only"} <= named
    for r in ROWS:
        if EPA in r["sources"]:
            assert r["sources"] == [EPA] or (r["sources"][0] == EPA and all(beside_epa(s) for s in r["sources"][1:])), \
                r["state"]
    assert named == {"AL", "CO", "CT", "GA", "HI", "ID", "KS", "LA", "ND", "NJ", "NV", "NH", "OK", "SD", "UT", "VA",
                     "WY"}
    rows = {r["state"]: r for r in ROWS}
    assert (rows["PA"]["status"], rows["PA"]["status_text"], rows["PA"]["sources"], rows["PA"]["barrier"],
            rows["PA"]["barrier_text"], rows["PA"]["checked"]) == ("read", None, ["pa-dep-cafo"], None, None,
                                                                   "2026-12-23")


def test_the_barriers_recorded_are_the_bot_checks_and_sign_ins_met():
    assert {r["state"]: r["barrier"] for r in ROWS if r["barrier"]} == {
        "AL": "bot_wall", "AZ": "bot_wall", "KS": "bot_wall", "VA": "bot_wall", "PR": "not_verified"}


def test_the_four_states_say_what_the_search_found():
    rows = {r["state"]: r for r in ROWS}
    # Alabama's list is read from EPA's registry copy; the department's own barrier stays recorded, as its own
    assert (rows["AL"]["status"], rows["AL"]["status_text"], rows["AL"]["barrier_text"]) == (
        "read", None, "Alabama's Department of Environmental Management offers its feeding operation registrations "
                      "behind a bot check, and its map server refused connections (checked Dec. 22, 2026).")
    assert (rows["AR"]["status"], rows["AR"]["status_text"], rows["AR"]["barrier_text"]) == (
        "list_none_in_force", "Arkansas' state permit database lists liquid animal waste permits for 1,109 farms, "
                              "almost all voided, transferred, not issued or withdrawn (checked Dec. 22, 2026).", None)
    assert (rows["OR"]["status"], rows["OR"]["status_text"], rows["OR"]["sources"]) == ("read", None, ["or-oda-cafo"])
    assert (rows["WI"]["status"], rows["WI"]["status_text"], rows["WI"]["sources"]) == ("read", None, ["wi-dnr-cafo"])
    # Kansas' list is read from the department's notices in the Kansas Register; the department's own barrier stays
    # recorded, as its own
    assert (rows["KS"]["status"], rows["KS"]["status_text"], rows["KS"]["barrier_text"], rows["KS"]["checked"]) == (
        "read", None, "The Kansas Department of Health and Environment's livestock waste management pages returned a "
                      "bot check, and its permit system opened on a sign-in page (checked Dec. 22, 2026).",
        "2026-12-25")
    assert rows["KS"]["sources"] == [EPA, "ks-sos-register-kdhe-livestock"]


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
    for st in ("FL", "MI", "MO", "NC", "NM", "OH", "TX", "WA", "MS", "KY", "IL", "DE", "WV", "ME", "AZ",
               "VT", "TN", "NV", "CT", "ID", "UT", "AL"):                                        # counts instead
        assert rows[st]["status"] == "read" and rows[st]["status_text"] is None, st
    assert (rows["TN"]["sources"], rows["TN"]["barrier"], rows["TN"]["barrier_text"], rows["TN"]["checked"]) == (
        ["tn-tdec-cafo"], None, None, "2026-12-23")
    assert rows["DC"]["status_text"] == ("We found no public list of animal feeding operations for the District of "
                                         "Columbia (searched Dec. 22, 2026).")


def test_the_rows_searched_again_on_dec_22_say_what_was_found():
    rows = {r["state"]: r for r in ROWS}
    want = {
        "CO": ("epa_only", epa_only_sentence("CO")),
        "MA": ("none_found", "We found no public statewide list of animal feeding operations for Massachusetts "
               "(searched Dec. 22, 2026)."),
        "SD": ("epa_only", "South Dakota's Department of Agriculture and Natural Resources posts a map that counts 441 "
               "feeding operation permits without naming them (checked Dec. 22, 2026)."),
        "VA": ("epa_only", "Virginia's Department of Environmental Quality posts a spreadsheet of individual discharge "
               "permits that lists eight for feeding operations (checked Dec. 22, 2026)."),
    }
    for st, (status, text) in want.items():
        assert (rows[st]["status"], rows[st]["status_text"]) == (status, text), st
    # Arizona's layer is read; the bot check met on the department's own page stays recorded
    assert (rows["AZ"]["status"], rows["AZ"]["sources"], rows["AZ"]["status_text"]) == ("read", ["az-deq-afo"], None)
    assert rows["AZ"]["barrier_text"] == ("The Arizona Department of Environmental Quality's page on concentrated "
                                          "animal feeding operations returned a bot check (checked Dec. 22, 2026).")
    assert rows["VA"]["barrier_text"] == ("The Department of Environmental Quality's permit spreadsheet refused our "
                                          "automated requests (checked Dec. 22, 2026).")
    assert rows["PR"]["barrier_text"] == ("A Puerto Rico Planning Board map service with agricultural layers answered "
                                          "that it was not started, and its server's certificate failed a check "
                                          "(checked Dec. 22, 2026).")
    for st in ("AK", "RI", "DC", "PR"):
        assert rows[st]["status"] == "none_found" and rows[st]["status_text"] == none_found_sentence(st), st


def test_the_four_rows_that_joined_epas_file_say_it_is_the_one_list_read():
    """Hawaii, Louisiana, New Jersey and North Dakota show EPA's file (North Dakota and Louisiana by its unpermitted
    facility records): each row is epa_only with the one sentence, checked Dec. 22, 2026, and no barrier (the search
    met none on a list of the state's own); EPA's registry file names each among its states."""
    rows = {r["state"]: r for r in ROWS}
    for st in EPA_JOINED:
        assert rows[st] == {"state": st, "sources": [EPA], "status": "epa_only", "barrier": None, "barrier_text": None,
                            "status_text": epa_only_sentence(st, JOINED_DAY), "request": None,
                            "checked": "2026-12-22"}, st
        assert st in EPA_STATES
    assert rows["ND"]["status_text"] == ("EPA's permit file is the only public list of feeding operations we have read "
                                         "for North Dakota (checked Dec. 22, 2026).")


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
    assert out["states"]["AL"]["farm_operations"]["status"] == "read"
    assert "counts" not in out["states"]["AL"]["farm_operations"]
    out = cov.coverage([], [], [], [], [], {}, "2026-12-22T09:00:00Z", live=["MT"],
                       operation_sources_path=tmp_path / "absent.json", operations_index_path=index)
    assert "farm_operations" not in out["states"]["MT"]


def test_the_state_whose_own_list_is_not_shown_says_what_it_gives():
    """Oklahoma: EPA's permit file is the list shown; the sentence says what was found of the state's own list on the
    dated check, and that alone (the site prints it under EPA's list). (Oregon's, Wisconsin's, Pennsylvania's and
    Tennessee's rows name their own lists since those were read on the weekly run; Nevada's, Connecticut's, Idaho's
    and Utah's name theirs beside EPA's file.)"""
    rows = {r["state"]: r for r in ROWS}
    want = {
        "OK": "The Oklahoma Department of Agriculture, Food and Forestry posts a list of discharge-permitted feeding "
              "operations with permit numbers, names and counties (checked Dec. 22, 2026).",
    }
    for st, text in want.items():
        assert (rows[st]["status"], rows[st]["sources"], rows[st]["status_text"]) == ("epa_only", [EPA], text), st
        assert text.endswith(epa_after_a_list(st)) == (st in OLDER_EPA_ONLY_FORM), st


def test_an_epa_only_sentence_says_once_that_epas_file_is_read():
    """The site prints an epa_only row's sentences under EPA's list, which already says EPA lists the state's
    operations: a sentence on what the state posts says that alone, with its date; the rows with no list of the
    state's own keep the one sentence that EPA's file is the only list read; barrier_text is its own sentence."""
    rows = {r["state"]: r for r in ROWS}
    own_list = {"OK", "SD", "VA"}
    for st in own_list:
        text = rows[st]["status_text"]
        assert rows[st]["status"] == "epa_only" and text.endswith(f" {CHECKED_AP}"), st
        assert "EPA" not in text and "we read" not in text and text.count(CHECKED_AP) == 1, st
    for st in ("CO", "NH", "WY"):
        assert (rows[st]["status"], rows[st]["status_text"]) == ("epa_only", epa_only_sentence(st)), st
    for st in EPA_JOINED:
        assert (rows[st]["status"], rows[st]["status_text"]) == ("epa_only", epa_only_sentence(st, JOINED_DAY)), st
    epa_only = {r["state"] for r in ROWS if r["status"] == "epa_only"}
    assert epa_only == own_list | OLDER_EPA_ONLY_FORM | {"CO", "NH", "WY"} | EPA_JOINED
    # "we read EPA's permit file" is said by no other row, and never in a barrier sentence
    assert {r["state"] for r in ROWS if "we read EPA" in (r["status_text"] or "")} == OLDER_EPA_ONLY_FORM
    assert not [r["state"] for r in ROWS if "EPA" in (r["barrier_text"] or "")]


def test_every_row_that_names_epas_file_is_epa_only_and_the_counts_by_status():
    """A row whose only list read is EPA's permit file says so in its status (a row that names it beside a list of the
    state's own is read); the rows by status, pinned."""
    assert {r["state"] for r in ROWS if r["sources"] == [EPA]} == {r["state"] for r in ROWS if r["status"] == "epa_only"}
    counts = {}
    for r in ROWS:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    assert counts == {"read": 36, "epa_only": 10, "none_found": 5, "list_none_in_force": 1}


def test_georgias_row_names_epas_file_and_the_divisions_list_beside_it():
    """Georgia: EPA's permit file first (the export lists its line first), then the division's list of facilities
    covered under its 2022 general permit and GEOS's applications for coverage under its general permits, each
    declaring beside_epa; read, with no sentence of its own (the site prints the counts)."""
    rows = {r["state"]: r for r in ROWS}
    ga = rows["GA"]
    assert ga["sources"] == [EPA, "ga-epd-gag930000", "ga-epd-geos-cafo"] and ga["status"] == "read"
    assert ga["checked"] == "2026-12-25" and ga["status_text"] is None
    assert (ga["barrier"], ga["barrier_text"], ga["request"]) == (None, None, None)
    assert beside_epa("ga-epd-gag930000") and beside_epa("ga-epd-geos-cafo")


def test_only_the_lists_named_beside_epas_file_declare_beside_epa():
    """The declaration is true or absent, and a source file declares it exactly when a row names its list beside EPA's
    file, or when its reader is read and not shown yet (READ_NOT_SHOWN) while its state's row names EPA's file alone,
    no list, or EPA's file with lists beside it, unless its list is to replace EPA's file in that row (CHANGE_OVER: it
    declares nothing)."""
    import yaml
    declared = set()
    for path in sorted((ROOT / "data" / "sources").glob("*.yaml")):
        reg = yaml.safe_load(path.read_text())
        if isinstance(reg, dict) and "beside_epa" in reg:
            assert reg["beside_epa"] is True, path.stem
            declared.add(reg["id"])
    named = {s for r in ROWS if EPA in r["sources"] for s in r["sources"] if s != EPA}
    waiting = {s for ids in READ_NOT_SHOWN.values() for s in ids}
    rows = {r["state"]: r for r in ROWS}
    # the row names EPA's file alone, no list, or EPA's file first with lists that declare beside_epa (Georgia's)
    assert all(rows[st]["sources"] in ([EPA], []) or (rows[st]["sources"][0] == EPA and all(
        beside_epa(s) for s in rows[st]["sources"][1:])) for st in READ_NOT_SHOWN)
    assert CHANGE_OVER <= waiting
    assert named == {"ga-epd-gag930000", "ga-epd-geos-cafo", "nv-ndep-bwpc-cafo", "ct-doag-milk-producers",
                     "id-isda-feedlots", "id-isda-dairies", "ut-ugrc-updes-cafo", "us-epa-frs-al-cafo",
                     "ks-sos-register-kdhe-livestock"}
    assert waiting - CHANGE_OVER == set()
    assert declared == named | (waiting - CHANGE_OVER)


def test_the_rows_that_name_a_states_list_beside_epas_file():
    """Nevada, Connecticut, Idaho and Utah: EPA's permit file first (the export lists its line first), then the
    state's lists, each declaring beside_epa; each row is read, with no sentence of its own (the site prints the
    counts), as Georgia's is."""
    rows = {r["state"]: r for r in ROWS}
    want = {"NV": [EPA, "nv-ndep-bwpc-cafo"], "CT": [EPA, "ct-doag-milk-producers"],
            "ID": [EPA, "id-isda-feedlots", "id-isda-dairies"], "UT": [EPA, "ut-ugrc-updes-cafo"]}
    for st, sources in want.items():
        r = rows[st]
        assert (r["sources"], r["status"], r["status_text"], r["checked"]) == (sources, "read", None, "2026-12-23"), st
        assert (r["barrier"], r["barrier_text"], r["request"]) == (None, None, None), st
        assert all(beside_epa(s) for s in sources[1:]), st
        assert (rows["GA"]["status"], rows["GA"]["status_text"]) == (r["status"], r["status_text"]), st


def test_alabamas_row_names_epas_file_and_epas_registry_copy_of_the_states_registrations():
    """Alabama: EPA's permit file first (it holds no Alabama operation today; the export lists its line first), then EPA's
    Facility Registry Service copy of the Department of Environmental Management's registrations, which declares
    beside_epa; read, with the department's own barrier kept as its barrier sentence."""
    al = {r["state"]: r for r in ROWS}["AL"]
    assert al == {"state": "AL", "sources": [EPA, "us-epa-frs-al-cafo"], "status": "read", "barrier": "bot_wall",
                  "barrier_text": "Alabama's Department of Environmental Management offers its feeding operation "
                                  "registrations behind a bot check, and its map server refused connections (checked "
                                  "Dec. 22, 2026).",
                  "status_text": None, "request": None, "checked": "2026-12-24"}
    assert beside_epa("us-epa-frs-al-cafo") and "AL" not in EPA_STATES
