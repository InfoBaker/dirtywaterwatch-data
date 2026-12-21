"""data/farm-reporting-law.json: each live jurisdiction's law on reporting a release of manure or other animal waste,
and its export as `farm_law` per state in coverage.json (export/coverage.py). Run from pipeline/:
python -m pytest tests/test_farm_law.py -q
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import DATA_DIR, event  # noqa: E402
from export import coverage as C  # noqa: E402

LAW_FILE = DATA_DIR / "farm-reporting-law.json"
LAW = json.loads(LAW_FILE.read_text(encoding="utf-8"))
LIVE = json.loads((DATA_DIR / "rules.json").read_text(encoding="utf-8"))["live_states"]
NOW = "2026-12-21T12:00:00Z"

KEYS = {"duty", "duty_cite", "public_notice", "public_notice_text", "published", "published_text", "barrier",
        "barrier_text", "read_by_site", "checked", "sources", "verified", "unverified"}
PUBLIC_NOTICE = {"none_found", "none", "press_release", "downstream_users", "local_officials", "public_alert",
                 "agency_posts", "landowners"}
PUBLISHED = {"dated_rows", "undated_rows", "complaints_only", "enforcement_only", "yearly_totals",
             "totals_and_complaints", "none"}
BARRIER = {"none", "not_posted", "no_duty", "confidential", "refuses_reader", "login", "print_only", "partial",
           "no_dates", "no_bulk_download", "fields_withheld"}
UNVERIFIED_GROUPS = {"duty", "duty_cite", "public_notice", "published", "barrier"}
PROSE = ("duty", "public_notice_text", "published_text", "barrier_text")
# proper names that hold a checked word and make no claim about any water
NAMES = re.compile(r"Clean Water (?:Branch|Act)", re.I)
VERDICT = re.compile(r"\b(?:safe|safely|safety|unsafe|clean|cleaner)\b", re.I)
FIRST_PERSON = re.compile(r"\b(?:we|our|ours|us|i|my|me)\b", re.I)
# contrast frames and filler (the style guide's list of tells)
TELLS = re.compile(r"\b(?:while|however|notably|importantly|rather than)\b|\bnot\b[^.]*\bbut\b", re.I)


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
    date.fromisoformat(e["checked"])
    assert isinstance(e["read_by_site"], list) and all(isinstance(s, str) and s for s in e["read_by_site"])
    assert isinstance(e["sources"], list)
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
        assert e["unverified"] == []
        for k in PROSE + ("duty_cite", "public_notice", "published", "barrier"):
            assert e[k], (st, k)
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
        assert not TELLS.search(masked), (st, k, text)
        assert text.endswith((".", ".\"")), (st, k, text)
    for part in (e["duty_cite"] or "").split("; "):
        if part:
            assert part not in (e["duty"] or ""), (st, part)


BARE_AGENCY = re.compile(r"\bthe (?:department|commission|agency|board)\b", re.I)
AGENCY_NAME = re.compile(r"\b(?:Department|Commission|Agency|Board|Division)\b")


def printed(e):
    return " ".join(e[k] for k in PROSE if e[k])


@pytest.mark.parametrize("st", LIVE)
def test_the_department_the_board_and_the_like_follow_an_agency_named_in_full(st):
    text = printed(LAW[st])
    for m in BARE_AGENCY.finditer(text):
        assert AGENCY_NAME.search(text[:m.start()]), (st, text[max(0, m.start() - 40):m.end() + 40])


def test_the_corrected_facts_stay_corrected():
    assert LAW["VT"]["duty"].startswith("A medium-farm permit holder must report")
    assert LAW["AK"]["duty"] is None and LAW["AK"]["duty_cite"] is None
    assert {"duty", "duty_cite"} <= set(LAW["AK"]["unverified"])
    assert "The data include a waterbody field." in LAW["NY"]["published_text"]
    assert "Each record" not in LAW["NY"]["published_text"]
    assert LAW["KY"]["published_text"] == "A search of the state's animal feeding operation page found no release reports."
    for st in ("MS", "RI"):              # Arkansas prints no duty (see the permit-status test)
        assert "noncompliance that may endanger health or the environment" in LAW[st]["duty"], st
    assert "Florida Department of Environmental Protection" in LAW["FL"]["duty"]
    assert LAW["FL"]["published_text"] == "The department posts a Public Notice of Pollution list."
    assert LAW["AK"]["published_text"].startswith("The Alaska Department of Environmental Conservation posts")


def test_the_facts_corrected_from_the_primary_sources_stay_corrected():
    # District of Columbia: D.C. Code 8-103.08(a)(1) is a general rule naming agricultural wastes; its reach to
    # manure is open, so no duty is printed, and the barrier is a records request, not the absence of a duty.
    dc = LAW["DC"]
    assert dc["duty"] is None and dc["duty_cite"] is None and {"duty", "duty_cite"} <= set(dc["unverified"])
    assert "sets no duty" not in printed(dc)
    assert dc["barrier"] == "not_posted"
    assert "Freedom of Information Act" in dc["barrier_text"]
    # North Carolina posts dated complaint lists beside its yearly counts.
    nc = LAW["NC"]["published_text"]
    assert "only annual counts" not in nc
    assert "yearly counts" in nc and "quarterly lists of complaints" in nc
    # South Dakota: the continuation clause is item 5 of section 1.2.2, in permit SDG-100000.
    sd = LAW["SD"]["duty_cite"]
    assert "§1.6" in sd and "§1.2.2 item 5" in sd and "SDG-100000" in sd and "by §5" not in sd
    # Colorado: Regulation 81's reporting section, the housed-swine section, and the county health department.
    co = LAW["CO"]
    assert "§81.5(3)" in co["duty_cite"] and "§61.13(4)(i)" in co["duty_cite"] and "61.8(5)(d)" not in co["duty_cite"]
    assert co["public_notice"] == "local_officials"
    assert "county health department" in co["public_notice_text"]
    assert "No notice to the public is required." not in printed(co)
    # Nebraska's agency is the Department of Water, Energy, and Environment; the old name is printed nowhere.
    assert "Nebraska Department of Water, Energy, and Environment" in LAW["NE"]["duty"]
    for st, e in LAW.items():
        assert "Department of Environment and Energy" not in printed(e), st
    # West Virginia's spill rule is a general rule whose reach to manure is open: no duty printed.
    assert LAW["WV"]["duty"] is None and "duty" in LAW["WV"]["unverified"]
    # Florida's duty is a permit holder's; Hawaii's general rule reaches manure on the agency's own record.
    assert LAW["FL"]["duty"].startswith("A holder of an individual Florida Department of Environmental Protection")
    assert LAW["HI"]["duty"].startswith("Hawaii's general wastewater rule requires")
    assert any("18-095" in s["title"] for s in LAW["HI"]["sources"])
    # A fact read only in a secondary copy stays out: Puerto Rico's Reglamento 7656, Massachusetts' 313 CMR 11.09.
    assert LAW["PR"]["duty"] is None and "duty_cite" in LAW["PR"]["unverified"]
    assert LAW["MA"]["duty_cite"] is None and "duty_cite" in LAW["MA"]["unverified"]


SOURCE_IDS = {m.group(1) for p in (DATA_DIR / "sources").glob("*.yaml")
              for m in [re.search(r"^id:\s*\"?([^\"\n]+?)\"?\s*$", p.read_text(encoding="utf-8"), re.M)] if m}


def test_iowa_wisconsin_and_missouri_name_the_readers_the_site_runs_and_no_other_entry_names_one():
    assert LAW["IA"]["read_by_site"] == ["ia-dnr-focomp-spills"]
    assert LAW["WI"]["read_by_site"] == ["wi-dnr-brrts-manure-spills", "wi-dnr-open-spills-manure"]
    assert LAW["MO"]["read_by_site"] == ["mo-dnr-merlin-animal-waste"]
    assert {st for st, e in LAW.items() if e["read_by_site"]} == {"IA", "WI", "MO"}


@pytest.mark.parametrize("st", LIVE)
def test_every_source_named_in_read_by_site_exists(st):
    assert "ia-dnr-focomp-spills" in SOURCE_IDS
    for sid in LAW[st]["read_by_site"]:
        assert sid in SOURCE_IDS, (st, sid)


def test_the_agency_check_catches_a_bare_reference():
    text = "The department posts a spill search."
    m = BARE_AGENCY.search(text)
    assert m and not AGENCY_NAME.search(text[:m.start()])


def test_the_verdict_mask_still_catches_a_verdict_beside_a_name():
    text = "The Clean Water Branch says the water is clean."
    assert VERDICT.search(NAMES.sub("NAME", text))


@pytest.mark.parametrize("text", ["Reports go to the state, while copies stay local.", "However, a report follows.",
                                  "Notably, the state posts a list.", "Importantly, the operator reports.",
                                  "The state posts counts rather than records.",
                                  "The rule is not a farm rule but a general one."])
def test_the_wording_check_rejects_contrast_frames_and_filler(text):
    assert TELLS.search(text)


def test_the_loader_skips_notes_and_reads_nothing_from_a_missing_or_broken_file(tmp_path):
    assert C.load_farm_law(tmp_path / "absent.json") == {}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert C.load_farm_law(bad) == {}
    for shape in ("[]", "null", "\"text\"", "3"):
        bad.write_text(shape, encoding="utf-8")
        assert C.load_farm_law(bad) == {}
    bad.write_text(json.dumps({"MA": "text", "IA": [1], "PR": None, "NH": {"duty": "d"}}), encoding="utf-8")
    assert C.load_farm_law(bad) == {"NH": {"duty": "d"}}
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


NOW_DT = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
FEEDS = [{"source_id": "ma-massdep", "registry_ids": ["r-ma"], "expected_cadence_hours": 6}]
REGISTRY = [{"id": "r-ma", "name": "MassDEP sewage notifications", "states": ["MA"], "event_types": ["cso"]}]
WATERS = [{"slug": "test-river-ma", "state": "MA", "events": ["ma-massdep:1"]}]


def _events():
    out = []
    for i, days in ((1, 2), (2, 5)):
        t = NOW_DT - timedelta(days=days)
        e = event(source_id="ma-massdep", source_record_id=str(i), event_type="cso", status="ended",
                  started_at=t.isoformat().replace("+00:00", "Z"), time_precision="minute",
                  reported_at=(t + timedelta(hours=3)).isoformat().replace("+00:00", "Z"),
                  water_slugs=["test-river-ma"] if i == 1 else [])
        e["state"] = "MA"
        out.append(e)
    return out


def _full(path=None):
    return C.coverage(_events(), WATERS, FEEDS, REGISTRY, [], {}, NOW, live=["MA", "IA"], farm_law_path=path)


def test_with_reports_and_waters_the_law_is_the_only_difference(tmp_path):
    without, with_law = _full(tmp_path / "absent.json"), _full(LAW_FILE)
    assert with_law["states"]["MA"]["records_12m"] == 2         # the fixture's reports are counted
    assert with_law["waters"] == without["waters"] and with_law["waters"]
    for st in ("MA", "IA"):
        assert with_law["states"][st]["farm_law"] == LAW[st]
        assert {k: v for k, v in with_law["states"][st].items() if k != "farm_law"} == without["states"][st]


@pytest.mark.parametrize("where", ["root", "pipeline", "elsewhere"])
def test_the_default_file_is_found_from_any_working_directory(where, monkeypatch, tmp_path):
    root = DATA_DIR.parent
    monkeypatch.chdir({"root": root, "pipeline": root / "pipeline", "elsewhere": tmp_path}[where])
    cov = _full()
    assert cov["states"]["MA"]["farm_law"] == LAW["MA"]


def test_a_state_the_file_does_not_hold_has_no_key_and_a_state_with_no_row_gets_none(tmp_path):
    f = tmp_path / "law.json"
    f.write_text(json.dumps({"MA": LAW["MA"], "ZZ": LAW["MA"]}), encoding="utf-8")
    cov = _cov(f, live=("MA", "IA"))
    assert cov["states"]["MA"]["farm_law"] == LAW["MA"]
    assert "farm_law" not in cov["states"]["IA"]
    assert "ZZ" not in cov["states"]


def test_north_carolinas_class_says_both_counts_and_complaints():
    assert LAW["NC"]["published"] == "totals_and_complaints"
    assert "totals_and_complaints" in PUBLISHED
    assert sum(e["published"] == "totals_and_complaints" for e in LAW.values()) == 1


def test_permit_status_is_stated_and_open_where_the_permit_may_have_lapsed():
    ms = LAW["MS"]
    assert ms["duty"].startswith("The posted permit required a holder of the state's general permit")
    assert "A written report was due within five days." in ms["duty"]
    assert "The permit gives Nov. 30, 2026, as its expiration date." in ms["duty"]
    assert ("A search of the permit and the department's permit page found no statement that it continues past that "
            "date.") in ms["duty"]
    assert "duty" in ms["unverified"] and not ms["verified"]
    # Arkansas: the CAFO general permit was not renewed and no farm permit text was read: nothing printed.
    ar = LAW["AR"]
    assert ar["duty"] is None and ar["duty_cite"] is None
    assert {"duty", "duty_cite"} <= set(ar["unverified"])
    assert not any(s["title"] == "Arkansas DEQ water enforcement" for s in ar["sources"])


def test_deadlines_and_qualifiers_from_the_sources_are_kept():
    assert ("The permit holder must report an unauthorized wastewater release exceeding 1,000 gallons, or one that "
            "endangers health or the environment, orally to the State Watch Office within 24 hours.") in LAW["FL"]["duty"]
    assert "within 24 hours after receiving it." in LAW["FL"]["public_notice_text"]
    ga = LAW["GA"]["duty"]
    assert "must immediately report a pollutant discharge to state waters orally" in ga
    assert "within 24 hours of becoming aware of it." in ga
    assert "Georgia Department of Natural Resources Emergency Operations Center" in ga
    assert "Rule .05" not in ga and "391-3-6" not in (LAW["GA"]["duty_cite"] or "")
    hi = LAW["HI"]
    assert "After hours, the immediate report goes to the state hospital operator." in hi["duty"]
    assert "On neighbor islands, the district environmental health program chief must also be notified." in hi["duty"]
    assert "The owner must immediately post warning signs" in hi["public_notice_text"]
    co = LAW["CO"]
    assert "to waters of the state to 1-877-518-5608 within 24 hours of discovery." in co["duty"]
    assert "must notify the county health department immediately of a spill or contamination." in co["public_notice_text"]
    assert "The county health department must receive the written report within 24 hours." in co["public_notice_text"]
    assert LAW["NE"]["barrier_text"].startswith("Documents imaged since April 2011")
    assert "up to the 500 most recent documents" in LAW["NE"]["barrier_text"]
    assert "by telephone or through its public records request portal" in LAW["NE"]["barrier_text"]
    assert LAW["MI"]["barrier_text"] == ("A copy of a report that is not posted online can be requested under the "
                                         "state's Freedom of Information Act. The request must be in writing and "
                                         "describe the records in enough detail for the department to identify and "
                                         "locate them.")
    assert "The Clean Water Branch must then be notified on the next working day." in LAW["HI"]["duty"]
    assert LAW["TN"]["barrier_text"] == ("A copy of a report can be requested from the Tennessee Department of "
                                         "Environment and Conservation through its public records process.")
    assert "viewed by appointment" in LAW["LA"]["barrier_text"]
    assert "The department describes eFile as an incomplete collection." in LAW["AL"]["barrier_text"]
    assert LAW["MT"]["barrier"] == "login" and "requires an account" in LAW["MT"]["barrier_text"]


# a sentence about access names a route the source gives; "only" stands where the source says it
ONLY_ROUTE = re.compile(r"\btakes (?:a|the same) (?:written |public )?(?:request|records)|\bmust (?:search|be found)\b|"
                        r"\bonly\b", re.I)
ONLY_QUOTED = {"KY": "Only residents of Kentucky may request to inspect public records.",
               "WY": "Reports reach the state through an intake system only."}


@pytest.mark.parametrize("st", LIVE)
def test_an_access_sentence_names_a_route_and_never_the_only_one(st):
    text = LAW[st]["barrier_text"] or ""
    if st in ONLY_QUOTED:
        text = text.replace(ONLY_QUOTED[st], "")
    assert not ONLY_ROUTE.search(text), (st, LAW[st]["barrier_text"])


def test_the_access_check_catches_an_exclusive_route():
    for text in ("A copy of a report takes a public records request.", "A reader must search eFile.",
                 "The list opens only after a check."):
        assert ONLY_ROUTE.search(text)


POSTED_ONLY = {
    "CT": "The spill log is open data with no sign-in. The department updates the open data copy about once a month.",
    "ME": "The bulk tables are open to the public with no sign-in.",
    "VA": "The map layer of pollution reports is open to the public with no sign-in.",
    "TX": "The spill dataset is open to the public with no sign-in.",
    "KS": "The map layer is open to the public with no sign-in. The department updates it nightly.",
    "UT": "The database's public portal opens a PDF report for each incident.",
    "AK": "The spill search is open to the public with no sign-in. The department calls its data provisional.",
    "DE": "The list is open to the public with no sign-in. It holds releases reported to the Department of Natural "
          "Resources and Environmental Control.",
}


@pytest.mark.parametrize("st", sorted(POSTED_ONLY))
def test_access_to_posted_data_alone_leaves_the_barrier_open_and_partial(st):
    e = LAW[st]
    assert "barrier" in e["unverified"] and not e["verified"]
    assert e["barrier"] == "partial"
    assert e["barrier_text"] == POSTED_ONLY[st]      # the sentence names the posted data, not every report


@pytest.mark.parametrize("st", LIVE)
def test_an_unverified_barrier_never_carries_the_class_for_no_barrier(st):
    e = LAW[st]
    if "barrier" in e["unverified"]:
        assert e["barrier"] in (None, "partial", "refuses_reader", "login"), (st, e["barrier"])


SENTENCE = re.compile(r"[^.]+\.(?:\")?")


@pytest.mark.parametrize("st", LIVE)
def test_no_sentence_is_repeated_across_two_fields_of_one_entry(st):
    seen = {}
    for k in PROSE:
        for sent in SENTENCE.findall(LAW[st][k] or ""):
            sent = sent.strip()
            assert sent not in seen or seen[sent] == k, (st, sent, seen.get(sent), k)
            seen[sent] = k


def test_the_repeat_check_catches_a_sentence_in_two_fields():
    e = dict(LAW["CO"])
    e["duty"] = (e["duty"] or "") + " The county health department must receive the written report within 24 hours."
    sents = [s.strip() for k in PROSE for s in SENTENCE.findall(e[k] or "")]
    assert len(sents) != len(set(sents))


def test_the_sources_the_readers_and_the_table_recorded_are_listed():
    urls = {st: {s["url"] for s in e["sources"]} for st, e in LAW.items()}
    expect = {
        "CO": ["https://www.coloradosos.gov/CCR/GenerateRulePdf.do?ruleVersionId=12289&fileName=5%20CCR%201002-61",
               "https://www.coloradosos.gov/CCR/GenerateRulePdf.do?ruleVersionId=7215&fileName=5%20CCR%201002-81"],
        "HI": ["https://eha-cloud.doh.hawaii.gov/cwb/api/events", "https://eha-cloud.doh.hawaii.gov/cwb/"],
        "ME": ["https://www.epa.gov/system/files/documents/2026-05/finalme0036986permit-2026.pdf"],
        "VT": ["https://agriculture.vermont.gov/sites/agriculture/files/documents/MFO_GP.2024-2029.executed.pdf"],
        "NY": ["https://extapps.dec.ny.gov/docs/water_pdf/cafopermitgp022001.pdf"],
        "MI": ["https://www.michigan.gov/egle/-/media/Project/Websites/egle/Documents/Programs/WRD/CAFO/"
               "MIG010000-General-Permit-2030.pdf"],
        "MT": ["https://deq.mt.gov/files/Water/WQInfo/Documents/2023%20Public%20Notices/PN-MT-23-04-MTG010000/FINAL/"
               "2023-FPER-MTG010000.pdf"],
    }
    for st, want in expect.items():
        for u in want:
            assert u in urls[st], (st, u)


def _published():
    try:
        out = subprocess.run(["git", "-C", str(DATA_DIR), "show", "origin/main:data/farm-reporting-law.json"],
                             capture_output=True, text=True, check=True).stdout
        return json.loads(out)
    except (subprocess.CalledProcessError, json.JSONDecodeError, OSError):
        return None


def test_checked_moves_only_on_an_entry_whose_content_changed():
    prev = _published()
    if not prev:
        pytest.skip("no published copy of the file to compare with")
    for st, e in LAW.items():
        old = prev.get(st)
        if old is None:
            continue
        same = {k: v for k, v in old.items() if k != "checked"} == {k: v for k, v in e.items() if k != "checked"}
        if same:
            assert e["checked"] == old["checked"], st
        else:
            assert e["checked"] >= old["checked"], st
