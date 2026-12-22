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
from export import build as X  # noqa: E402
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
    assert LAW["KY"]["published_text"].startswith("The Kentucky Energy and Environment Cabinet posts its water "
                                                  "incident investigations")
    assert "noncompliance that may endanger health or the environment" in LAW["RI"]["duty"]
    # Mississippi's permit names "any unanticipated bypass or noncompliance", with no danger qualifier.
    assert "an unanticipated bypass or noncompliance orally" in LAW["MS"]["duty"]
    assert "may endanger" not in LAW["MS"]["duty"]
    assert "Florida Department of Environmental Protection" in LAW["FL"]["duty"]
    assert LAW["FL"]["published_text"] == "The department posts a Public Notice of Pollution list."
    assert LAW["AK"]["published_text"].startswith("The Alaska Department of Environmental Conservation posts")


def test_the_facts_corrected_from_the_primary_sources_stay_corrected():
    # District of Columbia: D.C. Code 8-103.08(a)(1) is a general rule whose definition of pollutant names
    # agricultural wastes: printed as the general rule; the barrier is a records request, not the absence of a duty.
    dc = LAW["DC"]
    assert dc["duty"].startswith("The District's general water pollution law requires")
    assert "agricultural wastes" in dc["duty"] and "8-103.01(5), (15), (19)" in dc["duty_cite"]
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
    # West Virginia's spill rule is a general rule; state law defines sewage as water-carried human or animal wastes.
    assert LAW["WV"]["duty"].startswith("West Virginia's general spill rule requires")
    assert "water-carried human or animal wastes" in LAW["WV"]["duty"] and "§22-11-3" in LAW["WV"]["duty_cite"]
    # Florida's duty is a permit holder's; Hawaii's general rule reaches manure on the agency's own record.
    assert LAW["FL"]["duty"].startswith("A holder of an individual Florida Department of Environmental Protection")
    assert LAW["HI"]["duty"].startswith("Hawaii's general wastewater rule requires")
    assert any("18-095" in s["title"] for s in LAW["HI"]["sources"])
    # A fact read only in a secondary copy stays out: Massachusetts' 313 CMR 11.09 and 314 CMR 3.19, New Jersey's
    # N.J.A.C. 7:14A-6.10. Puerto Rico's Reglamento 7656, now read from the official file, prints.
    assert LAW["PR"]["duty"].startswith("Puerto Rico's rule for animal waste from livestock operations")
    assert "Reglamento 7656" in LAW["PR"]["duty_cite"] and LAW["PR"]["verified"]
    assert LAW["MA"]["duty_cite"] is None and "duty_cite" in LAW["MA"]["unverified"]
    assert "313 CMR" not in printed(LAW["MA"]) and "314 CMR" not in printed(LAW["MA"])


SOURCE_IDS = {m.group(1) for p in (DATA_DIR / "sources").glob("*.yaml")
              for m in [re.search(r"^id:\s*\"?([^\"\n]+?)\"?\s*$", p.read_text(encoding="utf-8"), re.M)] if m}


def test_the_farm_entries_name_the_readers_the_site_runs_and_no_other_entry_names_one():
    assert LAW["IA"]["read_by_site"] == ["ia-dnr-focomp-spills", "ia-dnr-fish-kills-animal-waste"]
    assert LAW["WI"]["read_by_site"] == ["wi-dnr-brrts-manure-spills", "wi-dnr-open-spills-manure"]
    assert LAW["MO"]["read_by_site"] == ["mo-dnr-merlin-animal-waste"]
    assert LAW["OH"]["read_by_site"] == ["oh-epa-spills-manure"]
    assert LAW["MN"]["read_by_site"] == ["mn-mpca-incidents-farm"]
    assert LAW["MN"]["published"] == "dated_rows"
    assert LAW["NC"]["read_by_site"] == ["nc-deq-press-releases-animal-waste"]
    assert LAW["VA"]["read_by_site"] == ["va-deq-prep-manure"]
    assert LAW["IN"]["read_by_site"] == ["in-idem-spills-farm"]
    assert LAW["IN"]["published"] == "dated_rows"
    assert LAW["MI"]["read_by_site"] == ["mi-egle-peas-farm"]
    assert LAW["MI"]["published"] == "complaints_only"
    assert LAW["IL"]["read_by_site"] == ["il-iema-hazmat-farm"]
    assert {st for st, e in LAW.items() if e["read_by_site"]} == {"IA", "WI", "MO", "OH", "MN", "NC", "VA", "IN", "MI", "IL"}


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
    assert ms["duty"].startswith("The posted permit required a covered operation to report an unanticipated bypass "
                                 "or noncompliance orally to the Mississippi Department of Environmental Quality within "
                                 "24 hours.")
    assert "A written report was due within five days." in ms["duty"]
    assert "The permit gives Nov. 30, 2026, as its expiration date." in ms["duty"]
    assert ("A search of the permit and the department's permit page found no statement that it continues past that "
            "date.") in ms["duty"]
    assert "duty" in ms["unverified"] and not ms["verified"]
    # Arkansas: no farm-specific release duty; the duty printed is the NPDES permit holder's, from the federal
    # standard condition the state adopts (five days, not the enforcement page's 50).
    ar = LAW["AR"]
    assert ("An operation permitted under the state's liquid animal waste rules must prevent point source discharges "
            "from its waste system.") in ar["duty"]
    assert "A search of the state's liquid animal waste rules found no duty to report a release." in ar["duty"]
    assert "forbid any discharge" not in ar["duty"]
    assert ("A National Pollutant Discharge Elimination System permit holder must report noncompliance that may "
            "endanger health or the environment to the Arkansas Division of Environmental Quality orally within 24 "
            "hours.") in ar["duty"]
    assert "A written report follows within five days." in ar["duty"] and "50" not in ar["duty"]
    assert "40 C.F.R. 122.41(l)(6)" in ar["duty_cite"]
    assert not any(s["title"] == "Arkansas DEQ water enforcement" for s in ar["sources"])
    # Mississippi: the draft reissued permit keeps the condition; the old permit's continuation stays open.
    assert "public comment on Oct. 7, 2026." in ms["duty"]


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
    assert "The system's owner must immediately post warning signs" in hi["public_notice_text"]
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
    assert LAW["TN"]["barrier_text"] == ("A copy of a report can be requested from the department through its public "
                                         "records process.")
    assert "viewed by appointment" in LAW["LA"]["barrier_text"]
    assert "The department describes eFile as an incomplete collection." in LAW["AL"]["barrier_text"]
    assert LAW["MT"]["barrier"] == "login" and "requires an account" in LAW["MT"]["barrier_text"]


# a sentence about access names a route the source gives; "only" stands where the source says it
ONLY_ROUTE = re.compile(r"\btakes (?:a|the same) (?:written |public )?(?:request|records)|\bmust (?:search|be found)\b|"
                        r"\bonly\b", re.I)
ONLY_QUOTED: dict[str, str] = {}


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


def test_the_facts_settled_from_the_official_texts_stay_settled():
    # Rhode Island: the rule requires a concentrated animal feeding operation to hold a permit before it discharges.
    ri = LAW["RI"]
    assert "Rhode Island has no permit for concentrated animal feeding operations." not in printed(ri)
    assert ("The rule requires a concentrated animal feeding operation to hold such a permit before it "
            "discharges.") in ri["duty"]
    assert "§1.28(A), (C)" in ri["duty_cite"]
    # North Dakota: "immediately", not 24 hours; the landowner notice is the department's instruction, not a duty.
    nd = LAW["ND"]
    assert "reported immediately." in nd["duty"] and "24 hours" not in nd["duty"]
    assert nd["duty_cite"] == "NDAC 33.1-16-02.1-11(4)"
    assert nd["public_notice"] == "none_found"
    assert "The department's reporting instructions tell the responsible party to notify all affected landowners." \
        in nd["public_notice_text"]
    assert "landowners must be notified" not in printed(nd).lower()
    assert nd["barrier"] == "refuses_reader"
    # Hawaii: the posted field says what is posted, with its scope; the general rule carries the farm qualifier.
    hi = LAW["HI"]
    assert hi["published"] == "dated_rows"
    assert ("Four of its events, from 2018 and 2019, describe animal waste from a dairy reaching gulches on the "
            "island of Hawaii.") in hi["published_text"]
    assert "A search of its events from 2023 to 2026 found none naming livestock waste." in hi["published_text"]
    assert "found none naming a dairy, manure or livestock" not in printed(hi)
    assert "director of health determines" in hi["duty"] and "11-62-7.1(c)" in hi["duty_cite"]
    assert "duty" in hi["unverified"]               # the farm qualifier remains unverified
    # Indiana: the downstream notice keeps both qualifiers of 327 IAC 19-13-4(c)(3).
    notice = LAW["IN"]["public_notice_text"]
    assert notice.startswith("For a release to surface water that causes damage, the operation's owner or operator must "
                             "make and document diligent attempts to notify the nearest affected downstream water user in "
                             "Indiana within 10 miles.")
    assert "outside the facility boundary" in notice
    assert "as soon as possible and within two hours of discovery." in LAW["IN"]["duty"]
    # Kentucky and Tennessee keep the qualifiers and the written reports their rules set.
    ky = LAW["KY"]
    assert "could present an imminent or substantial danger to public health or welfare." in ky["duty"]
    assert "A written confirmation follows within 10 days if the state asks for one." in ky["duty"]
    assert "Only residents" not in printed(ky) and "any resident of the Commonwealth" in ky["barrier_text"]
    tn = LAW["TN"]["duty"]
    assert "could threaten human health or the environment" in tn and "A written report follows within five days." in tn
    # California: the State Board's order was adopted Sept. 15, 2026.
    assert "order of Sept. 15, 2026," in LAW["CA"]["duty"] and "Sept. 16" not in LAW["CA"]["duty"]
    # Nevada: the account requirement belonged to cleanup cases; a report is requested by form.
    # Every new or changed sentence passes the export's wording self-check (an owner is always a named thing's).
    for st in ("HI", "ND", "IN", "NV", "PR"):
        assert X.internal_wording({"farm_law": LAW[st]}) == [], st
    assert LAW["NV"]["barrier"] == "not_posted" and "require an account" not in printed(LAW["NV"])


GENERAL_RULES = {"WV": "West Virginia's general spill rule requires",
                 "DC": "The District's general water pollution law requires",
                 "NV": "Nevada's general release rule requires",
                 "LA": "Louisiana's general rule requires",
                 "NH": "New Hampshire's general spill rule requires"}


@pytest.mark.parametrize("st", sorted(GENERAL_RULES))
def test_a_general_rule_that_reaches_animal_waste_prints_as_the_general_rule(st):
    e = LAW[st]
    assert e["duty"].startswith(GENERAL_RULES[st]) and e["duty_cite"]
    reach = {"WV": "water-carried human or animal wastes", "DC": "agricultural wastes",
             "NV": "agricultural waste discharged into water", "LA": "any substance that would tend to degrade",
             "NH": "biological"}[st]
    assert reach in e["duty"]


def test_the_rules_that_do_not_reach_manure_stay_out():
    la, nv = LAW["LA"], LAW["NV"]
    assert "reportable quantity" not in la["duty"] and "3917" not in la["duty_cite"]
    assert "unless a permit or another department rule provides otherwise." in la["duty"]
    assert la["public_notice"] is None and "public_notice" in la["unverified"]
    assert "Normal fertilizer application and releases within a permit's limits are exempt." in nv["duty"]
    # New Hampshire's reach rests on general words: printed; the reach to manure remains unverified.
    assert "duty" in LAW["NH"]["unverified"]
    # New Jersey's only duty is read in a secondary copy: nothing printed.
    nj = LAW["NJ"]
    assert nj["duty"] is None and nj["duty_cite"] is None and {"duty", "duty_cite"} <= set(nj["unverified"])
    assert "7:14A" not in printed(nj) and "1-877-927-6337" not in printed(nj)
    # Alaska: no duty; the posted field says what the agency's data show.
    ak = LAW["AK"]
    assert ak["duty"] is None and ak["published"] == "none"
    assert "A search of its substance list found no entry for manure." in ak["published_text"]
    assert "A search of its spill records from 2023 to 2026 found no entry naming manure." in ak["published_text"]


# every absence sentence added or changed on 2026-12-21, as a search with its scope
SCOPED_ABSENCE = {
    "MA": ["A search of the state's rules found no statewide duty to report a manure release.",
           "A search of the site names on the list found none naming manure."],
    "ME": ["A search of the tables' material and narrative fields found no report naming manure from 2023 to 2026.",
           "A search of the tables' material codes found none for manure."],
    "NH": ["A search of the map layer's fields found none identifying the material released."],
    "RI": ["A search of 41 of its summaries from 2023 to 2026 found no case involving manure or livestock."],
    "DC": ["A search of the cited law found no written-report requirement."],
    "NV": ["A search of the cited rules found no written-report requirement."],
    "AR": ["A search of the state's liquid animal waste rules found no duty to report a release."],
    "AZ": ["A search of the cited rules found no farm-specific reporting deadline.",
           "A search of the spill page found no citation for that reporting requirement.",
           "A search of the department's databases found no later list of releases."],
    "AK": ["A search of its substance list found no entry for manure.",
           "A search of its spill records from 2023 to 2026 found no entry naming manure."],
    "HI": ["A search of its events from 2023 to 2026 found none naming livestock waste.",
           "A search of the Clean Water Branch's list found no written reports submitted by wastewater systems."],
    "KY": ["A search of the incident records' fields found none identifying the material released."],
    "LA": ["A search of the descriptions of its incident documents found none naming a manure release to water."],
}
UNSCOPED = ("The law sets no written report.", "The rule sets no written report.", "They set no duty",
            "The page cites no rule", "The tables carry no material code", "Its map layer of these sites has no",
            "Its list of substances has no", "does not include the written reports", "Its records carry no field",
            "sets no duty to report an animal waste release", "Arizona sets no farm-specific reporting deadline")


@pytest.mark.parametrize("st", sorted(SCOPED_ABSENCE))
def test_an_absence_says_what_was_searched(st):
    text = printed(LAW[st])
    for sentence in SCOPED_ABSENCE[st]:
        assert sentence in text, (st, sentence)
    for old in UNSCOPED:
        assert old not in text, (st, old)


def test_unsettled_posting_and_access_fields_stay_unprinted_and_unverified():
    wy, tn = LAW["WY"], LAW["TN"]
    for f in ("published", "barrier"):
        assert wy[f] is None and wy[f + "_text"] is None and f in wy["unverified"]
    assert tn["published"] is None and tn["published_text"] is None and "published" in tn["unverified"]
    me = LAW["ME"]
    assert "barrier" in me["unverified"] and not me["verified"] and me["barrier"] == "partial"
    assert "A copy of a report can be requested from the department under the state's Freedom of Access Act." \
        in me["barrier_text"]
    assert me["published_text"].startswith("The Maine Department of Environmental Protection posts its HOSS")
    idaho = LAW["ID"]
    assert "duty_cite" in idaho["unverified"] and not idaho["verified"]
    assert "the mayor" in LAW["DC"]["duty"] and "Mayor" not in LAW["DC"]["duty"]


def test_the_settled_deadlines_thresholds_and_qualifiers_are_printed():
    assert "immediately, as soon as practical but within one hour," in LAW["NH"]["duty"]
    la = LAW["LA"]["duty"]
    assert "immediately and no later than one hour after learning of it." in la
    assert "is due within seven calendar days after the time allowed for the call" in la
    assert "could reasonably be expected to endanger the public" in la
    nv = LAW["NV"]["duty"]
    assert "as soon as practicable after any amount of a hazardous substance is released to surface water." in nv
    assert "more than 25 gallons or 200 pounds of a hazardous substance to land is reported by the first working day." \
        in nv
    assert "agricultural waste discharged into water" in nv
    pr = LAW["PR"]["duty"]
    assert "take corrective action to stop a spill as soon as they learn of it." in pr
    assert "the same day or on the next working day." in pr
    assert "go to the board as soon as possible." in pr
    assert "is reported by the next working day." in pr
    assert "must also file an annual report by Feb. 15" in LAW["TN"]["duty"]


def test_each_settled_authority_and_page_is_listed():
    urls = {st: {s["url"] for s in e["sources"]} for st, e in LAW.items()}
    for st, u in (("AZ", "https://www.ecfr.gov/current/title-40/chapter-I/subchapter-D/part-122/subpart-C/section-122.41"),
                  ("TN", "https://www.law.cornell.edu/regulations/tennessee/Tenn-Comp-R-Regs-0400-40-05-.07"),
                  ("TN", "https://www.law.cornell.edu/regulations/tennessee/Tenn-Comp-R-Regs-0400-40-05-.14"),
                  ("ND", "https://deq.nd.gov/WQ/4_Spill_Investigations/Reports.aspx"),
                  ("WV", "https://tagis.dep.wv.gov/arcgis/rest/services"),
                  ("NV", "https://ndep.nv.gov/environmental-cleanup/site-cleanup-program/site-cleanup-database"),
                  ("VA", "https://law.lis.virginia.gov/admincode/title9/agency25/chapter192/section70/"),
                  ("ID", "https://www.deq.idaho.gov/permits/water-quality-permits-certifications/general-permitting/")):
        assert u in urls[st], (st, u)
