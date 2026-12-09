"""Source names without format words, and citations that name a source once (2026-12-09).

1. A day after the source names were given their agencies' names (tests/test_source_public_names.py), 38 registry
   names still said how we read the product: "(PDF)", "feed page", "Google My Maps KML", "EPA's state DMR file",
   "Dataset", "extract", "daily spreadsheet", "full download", "'Recent NY-Alert Notifications' view", "(per beach
   HTML)", "features server". The rule there now names those words; each row reads as the agency names its product
   (RENAMED pins the before and after). The rows a feed reads and the feed's own row keep one name between them.
2. New York's "Recent NY-Alert Notifications" feed (ny-dec-sprtk-web) printed "via DEC Sewage Pollution Right to Know
   page, 'Recent NY-Alert Notifications' view" in every citation.
3. The site cites a record as "<authority> via <feed name>" and leaves the via clause out only when the authority says
   every word of the name (citedWho in the site's src/lib/citation-who.ts, ported below as cited_who). Where the name
   added only a few words, the citation printed the programme twice: "Narragansett Bay Commission CSO Alarm Map via
   Narragansett Bay Commission CSO Alarm Map: live outfall status", "EPA ECHO discharge monitoring reports (the
   operator's own monthly combined sewer overflow figures, filed with Ohio EPA; ...) via EPA ECHO discharge monitoring
   reports: Ohio combined sewer outfalls' monthly figures (EPA's state DMR file)". These feeds' names are now words
   their records' authority says, so a citation reads "Agency (product)" once. CITED pins each feed's citation before
   and after, built from the authority its ingester writes.
   What this proves is the names under the site's rule as of site commit e3ba776c: the port is tested against the
   golden cases of tests/fixtures/citation-who-golden.json (what that rule gave), and every citation CITED pins is one
   of them. A later change to the site's rule is not seen here until the fixture is brought up to it; the site can run
   the same file against its own rule.

Only names change here (and the chart label and note that called the Narragansett Bay Commission's map a "feed"): no
record, event id, dedupe key, record hash or placement key reads a registry row's name. Each renamed row is held to
the row main had before the renaming (tests/fixtures/renamed-rows-at-5d7b3b13.json): every other field, and the text
without its name line.

The same day's second pass (tests/test_registry_names_2.py) renamed two of these rows again (SUPERSEDED: Colorado's
for what its sheet holds, West Virginia's with its subject) and changed three feeds' authority text (Colorado, West
Virginia, Erie's beaches). Their claims here are history, held against the names and authorities they had after this
pass (PASS1_AUTHORITY, RENAMED's after); the second pass pins what they are now.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import charts as C  # noqa: E402
from build import status as S  # noqa: E402
from export import csv as CSV  # noqa: E402
from ingest import (echo_dmr_cso_states, echo_sewer_overflow_events,  # noqa: E402
                    in_echo_cso_monthly, me_healthy_beaches, mo_dnr_concerns, nd_deq_hab_listings, ny_sprtk,
                    oh_avon_lake_cso, oh_fremont_cso, ri_nbc, ri_ridoh_beaches, wv_echo_cso_monthly)
from tests.test_source_public_names import technical  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# ---------------------------------------------------------------- the site's citation rule, in Python
# A port of citedWho in site/src/lib/citation-who.ts (site repository) as of site commit e3ba776c; the data repository
# cannot run the TypeScript, so what these tests prove is that the port gives the golden citations of
# tests/fixtures/citation-who-golden.json, each what the site's rule gave at that commit. (When written, the port was
# also equal to the rule on all 3,663 (authority, feed name) pairs of the export of 2026-12-09 08:57Z, with the names
# before and after this change; a one-off check, not repeated here.) The site can run the same fixture against its
# rule; a change there that alters a golden case needs the fixture and this port changed with it.

GOLDEN_FILE = Path(__file__).resolve().parent / "fixtures" / "citation-who-golden.json"
GOLDEN = json.loads(GOLDEN_FILE.read_text())

IGNORED = {"a", "an", "the", "of"}
INITIALS_SKIP = {"a", "an", "the", "of", "and", "for"}
STATES = {
    "AL": "alabama", "AK": "alaska", "AZ": "arizona", "AR": "arkansas", "CA": "california", "CO": "colorado",
    "CT": "connecticut", "DE": "delaware", "DC": "district of columbia", "FL": "florida", "GA": "georgia",
    "HI": "hawaii", "ID": "idaho", "IL": "illinois", "IN": "indiana", "IA": "iowa", "KS": "kansas", "KY": "kentucky",
    "LA": "louisiana", "ME": "maine", "MD": "maryland", "MA": "massachusetts", "MI": "michigan", "MN": "minnesota",
    "MS": "mississippi", "MO": "missouri", "MT": "montana", "NE": "nebraska", "NV": "nevada", "NH": "new hampshire",
    "NJ": "new jersey", "NM": "new mexico", "NY": "new york", "NC": "north carolina", "ND": "north dakota",
    "OH": "ohio", "OK": "oklahoma", "OR": "oregon", "PA": "pennsylvania", "RI": "rhode island",
    "SC": "south carolina", "SD": "south dakota", "TN": "tennessee", "TX": "texas", "UT": "utah", "VT": "vermont",
    "VA": "virginia", "WA": "washington", "WV": "west virginia", "WI": "wisconsin", "WY": "wyoming",
    "PR": "puerto rico",
}


def _words(s: str) -> list[str]:
    s = re.sub(r"\bU\.S\.", "US", re.sub(r"'s\b", "", s.replace("’", "'")))
    return re.findall(r"[A-Za-z0-9]+", s)


def _stem(w: str) -> str:
    s = w.lower()
    if len(s) > 4 and s.endswith("ies"):
        return s[:-3] + "y"
    if re.search(r"(?:ch|sh|ss|x)es$", s):
        return s[:-2]
    if len(s) > 3 and s.endswith("s") and not re.search(r"(?:ss|us|is)$", s):
        return s[:-1]
    return s


def _acronym(w: str) -> bool:
    return re.fullmatch(r"[A-Z]{2,}", w) is not None


def _initial_runs(ws: list[str]) -> list[tuple[int, int, str]]:
    out = []
    for i, w in enumerate(ws):
        if w.lower() in INITIALS_SKIP or not re.match(r"[A-Za-z]", w):
            continue
        ini, j = "", i
        while j < len(ws) and len(ini) < 9:
            if ws[j].lower() in INITIALS_SKIP:
                j += 1
                continue
            if not re.match(r"[A-Za-z]", ws[j]):
                break
            ini += ws[j][0].upper()
            out.append((i, j, ini))
            j += 1
    return out


def says_every_word(x: str, y: str) -> bool:
    """citation-who.ts saysEveryWord: y says every word of x that carries a name, numbers and years included."""
    xw, yw = _words(x), _words(y)
    ys = {_stem(w) for w in yw}
    ylow = " " + " ".join(w.lower() for w in yw) + " "
    y_runs = {ini for _, _, ini in _initial_runs(yw)}
    need = [i for i, w in enumerate(xw) if w.lower() not in IGNORED]
    ok = set()
    for i in need:
        w = xw[i]
        if _stem(w) in ys or (_acronym(w) and w in STATES and f" {STATES[w]} " in ylow) or (_acronym(w) and w in y_runs):
            ok.add(i)
            continue
        parts = re.findall(r"[A-Z][a-z]+|[A-Z]+(?![a-z])", w)
        if len(parts) > 1 and "".join(parts) == w and all(
                _stem(p) in ys or (_acronym(p) and p in y_runs)
                or (len(p) >= 4 and re.fullmatch(r"[A-Z][a-z]+", p) and any(v.lower().startswith(p.lower()) for v in yw))
                for p in parts):
            ok.add(i)
    for a in (w for w in yw if _acronym(w)):
        for s, e, ini in _initial_runs(xw):
            if ini == a:
                ok.update(range(s, e + 1))
        state = STATES.get(a, "").split()
        for s in range(len(xw) - len(state) + 1 if state else 0):
            if all(xw[s + k].lower() == p for k, p in enumerate(state)):
                ok.update(range(s, s + len(state)))
    return all(i in ok for i in need)


def _asides(who: str) -> list[tuple[int, int, str]]:
    out, depth, open_at, via_at = [], 0, -1, -1
    for i, c in enumerate(who):
        if c == "(":
            if depth == 0:
                open_at = i
            depth += 1
        elif c == ")" and depth > 0:
            depth -= 1
            if depth == 0:
                s = open_at
                while s > 0 and who[s - 1] == " ":
                    s -= 1
                out.append((s, i + 1, who[open_at + 1:i]))
        elif depth == 0 and i > 0 and who[i - 1].isspace() and re.match(r"via\s", who[i:]):
            via_at = i
    if via_at > 0:
        s = via_at
        while s > 0 and who[s - 1].isspace():
            s -= 1
        return [a for a in out if a[1] <= s] + [(s, len(who), who[via_at + 3:].strip())]
    return out


def cited_who(who: str | None, src: str | None) -> str:
    """citation-who.ts citedWho: the authority, with " via <source>" when the source's name says more than the
    authority; then any aside of the authority that the name repeats in full is left out."""
    w, s = (who or "").strip(), (src or "").strip()
    if not w:
        return s or "a public source"
    if not s or s in w or says_every_word(s, w):
        return w
    kept = w
    for start, end, text in reversed(_asides(w)):
        if [x for x in _words(text) if x.lower() not in IGNORED] and says_every_word(text, s):
            kept = kept[:start] + kept[end:]
    kept = re.sub(r"[\s,;:]+$", "", re.sub(r"\s{2,}", " ", re.sub(r"\s+([.,;:])", r"\1", kept))).strip()
    return f"{kept or w} via {s}"


def test_the_golden_cases_are_the_sites_rule_at_one_commit():
    assert GOLDEN["site_commit"] == "e3ba776c" and GOLDEN["rule"].startswith("citedWho(authority, name)")
    keys = [(c["authority"], c["name"]) for c in GOLDEN["cases"]]
    assert len(keys) == len(set(keys)) >= 50
    assert sum(c["case"] == "the site's own test cases" for c in GOLDEN["cases"]) == 12


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=lambda c: f'{c["case"]}: {c["name"][:40]}')
def test_the_port_gives_the_sites_citations(case):
    assert cited_who(case["authority"], case["name"]) == case["cited"]


# ---------------------------------------------------------------- 1 and 2: the names

# id -> (name before, name after, why): "words" a format or medium word the rule now finds; "repeat" a name its
# feed's citation printed twice (item 3)
RENAMED = {
    "ar-deq-sso-access-db": (
        "Arkansas Division of Environmental Quality sanitary sewer overflow database, full download",
        "Arkansas Division of Environmental Quality sanitary sewer overflow database", "words"),
    "co-cdphe-toxic-algae": (
        "Colorado Department of Public Health and Environment toxic algae status sheet: algal-bloom advisories by water",
        "Colorado Department of Public Health and Environment toxic algae status", "words"),
    "ct-deep-performance-dashboard-zoho": (
        "CT DEEP Performance Dashboard - CSO and SSO/bypass reports (QScend QAlert data in Zoho Analytics open views)",
        "Connecticut Department of Energy and Environmental Protection Performance Dashboard: combined sewer overflow, "
        "sanitary sewer overflow and bypass reports", "words"),
    "ct-deep-spill-incidents-socrata": (
        "CT DEEP Emergency Response 'Spill Incidents from July 1, 2022 to Recent for Download' (data.ct.gov ffju-s5c5)",
        "Connecticut Department of Energy and Environmental Protection Emergency Response: Spill Incidents from July "
        "1, 2022 to Recent", "words"),
    "fed-datagov-cso-datasets": (
        "Data.gov catalog: national combined and sanitary sewer overflow datasets",
        "Data.gov catalog: national combined and sanitary sewer overflow data", "words"),
    "fed-echo-sewer-overflow-bypass-all-versions": (
        "ECHO Sewer Overflow and Bypass Event All Versions Dataset",
        "EPA ECHO Sewer Overflow and Bypass Event reports, all versions", "words"),
    "fed-echo-sewer-overflow-bypass-events": (
        "ECHO NPDES Sewer Overflow and Bypass Event Dataset (eRule Phase 2, current versions)",
        "EPA ECHO Sewer Overflow and Bypass Event reports (eRule Phase 2, current versions)", "words"),
    "fed-wqp-organizations-ne-bacteria": (
        "Water Quality Portal organizations submitting E. coli/enterococci in New England since 2024 (legacy "
        "Organization service)",
        "Water Quality Portal organizations submitting E. coli and enterococci results in New England since 2024",
        "words"),
    "ga-epd-sewage-spills-report": (
        "Georgia EPD \"Municipal Sewage Spills Reported to EPD\" daily spreadsheet",
        "Georgia Environmental Protection Division: Municipal Sewage Spills Reported to EPD", "words"),
    "in-epa-cso-inventory": (
        "EPA National CSO Inventory (Indiana extract)",
        "U.S. Environmental Protection Agency National Combined Sewer Overflow Inventory, Indiana outfalls", "words"),
    "mi-epa-cso-inventory": (
        "EPA National CSO Inventory (Michigan extract)",
        "U.S. Environmental Protection Agency National Combined Sewer Overflow Inventory, Michigan outfalls", "words"),
    "oh-epa-cso-inventory": (
        "EPA National CSO Inventory (Ohio extract)",
        "U.S. Environmental Protection Agency National Combined Sewer Overflow Inventory, Ohio outfalls", "words"),
    "iow-npdes-reach-indexed": (
        "EPA reach-indexed NPDES outfalls (Internet of Water / geoconnex features server; NLDI 'npdes' source)",
        "Internet of Water Coalition reach-indexed wastewater permit outfalls, from U.S. Environmental Protection "
        "Agency records", "words"),
    "md-wssc-sso-reports": (
        "WSSC Water Sanitary Sewer Overflow Reports (PDF per event)", "WSSC Water Sanitary Sewer Overflow Reports",
        "words"),
    "me-dep-cso-activity-volumes-filings": (
        "Permittee annual 'CSO Activity and Volumes' spreadsheets filed with DEP (per event, per outfall)",
        "Maine Department of Environmental Protection: permittees' annual CSO Activity and Volumes reports", "words"),
    "me-dmr-shellfish-closure-notices": (
        "Maine DMR Shellfish Closures: legal notices (Conditional Area, Area 500 Emergency, Pollution Abatement, "
        "growing-area PDFs)",
        "Maine Department of Marine Resources Shellfish Closures: legal notices (Conditional Area, Area 500 Emergency, "
        "Pollution Abatement and growing-area closures)", "words"),
    "me-mhb-status-history": (
        "Maine Healthy Beaches beach advisory status history (per beach HTML)",
        "Maine Healthy Beaches beach advisory status history, by beach", "words"),
    "mo-dnr-concern-reports": (
        "Missouri DNR Water Pollution Control concern reports (monthly PDFs)",
        "Missouri Department of Natural Resources Water Pollution Control concern reports", "words"),
    "nd-deq-hab-listings": (
        "ND DEQ harmful algal bloom advisories and warnings listing (PDF)",
        "North Dakota Department of Environmental Quality harmful algal bloom advisories and warnings", "words"),
    "nh-nashua-cso-history-pdf": (
        "Nashua History of CSO Occurrences (PDF)", "City of Nashua Wastewater Department History of CSO Occurrences",
        "words"),
    "ny-dec-sprtk-page-recent-alerts": (
        "DEC Sewage Pollution Right to Know page, 'Recent NY-Alert Notifications' view",
        "New York State Department of Environmental Conservation Sewage Pollution Right to Know: Recent NY-Alert "
        "Notifications", "words"),
    "ny-dec-sprtk-web": (
        "DEC Sewage Pollution Right to Know page, 'Recent NY-Alert Notifications' view",
        "New York State Department of Environmental Conservation Sewage Pollution Right to Know: Recent NY-Alert "
        "Notifications", "words"),
    "oh-avon-lake-cso-notices": (
        "Avon Lake Regional Water CSO notices, Form B (PDF)", "Avon Lake Regional Water CSO notices (Form B)", "words"),
    "oh-fremont-cso-notices": ("Fremont CSO notifications (PDF)", "City of Fremont CSO notifications", "words"),
    "pa-erie-beaches": (
        "Erie County Department of Health beach and HAB advisory map (Google My Maps KML)",
        "Erie County Department of Health beach and harmful algal bloom advisory map", "words"),
    "pa-erie-county-beach-mymaps": (
        "Erie County Department of Health beach and HAB advisory map (Google My Maps KML)",
        "Erie County Department of Health beach and harmful algal bloom advisory map", "words"),
    "ri-ridoh-beach-advisory-feed": (
        "RIDOH Beach Advisories feed page (ridoh-feed-beaches)", "RIDOH Beach Advisories", "words"),
    "ridoh-cyano-sampling-policy": (
        "RIDOH Sampling for Cyano-Bacteria Blooms (policy PDF)",
        "Rhode Island Department of Health policy: Sampling for Cyano-Bacteria Blooms", "words"),
    "tn-tdec-document-viewer-sewerof": (
        "TDEC Document Viewer: Sewer Overflow event report PDFs (copy of record)",
        "Tennessee Department of Environment and Conservation Document Viewer: sewer overflow event reports (copy of "
        "record)", "words"),
    "va-data-virginia-gov": (
        "Virginia Open Data Portal: Department of Environmental Quality datasets",
        "Virginia Open Data Portal: Department of Environmental Quality data", "words"),
    "wa-epa-sobe": (
        "EPA eRule SOBE extract (Washington permits)",
        "U.S. Environmental Protection Agency sewer overflow and bypass event reports, Washington permits", "words"),
    # the state DMR feeds: a format word, and a citation that named the reports twice
    **{rid: (f"EPA ECHO discharge monitoring reports: {state} combined sewer outfalls' monthly figures (EPA's state DMR "
             f"file)", "EPA ECHO discharge monitoring reports: monthly combined sewer overflow figures filed with "
             f"{echo_dmr_cso_states.STATES[st]['agency']}", "words")
       for rid, st, state in [("ga-echo-dmr-cso", "GA", "Georgia"), ("il-echo-dmr-cso", "IL", "Illinois"),
                              ("ks-echo-dmr-cso", "KS", "Kansas"), ("ky-echo-dmr-cso", "KY", "Kentucky"),
                              ("ma-echo-dmr-cso-files", "MA", "Massachusetts"), ("oh-echo-dmr-cso", "OH", "Ohio"),
                              ("tn-echo-dmr-cso", "TN", "Tennessee")]},
    "in-echo-dmr-cso": (
        "EPA ECHO discharge monitoring reports: Indiana combined sewer outfalls' monthly totals (events, hours, million "
        "gallons)",
        "EPA ECHO discharge monitoring reports: monthly combined sewer overflow totals filed with the Indiana "
        "Department of Environmental Management", "repeat"),
    # the subject (flow at combined sewer outlets) is a word its records' authority lacks, so naming it keeps the via
    # clause and prints "EPA ECHO discharge monitoring reports" twice (WV_SUBJECT below); the authority is a
    # record_hash input and stays, so the name says what the authority says, the department spelled out
    "wv-echo-dmr-cso": (
        "EPA ECHO discharge monitoring reports: monthly flow at West Virginia combined sewer outlets",
        "EPA ECHO discharge monitoring reports: monthly reports to the West Virginia Department of Environmental "
        "Protection", "repeat"),
    "ri-nbc-cso-api-pins": (
        "Narragansett Bay Commission CSO Alarm Map: live outfall status", "Narragansett Bay Commission CSO Alarm Map",
        "repeat"),
    "me-mhb-geojson-site": (
        "Maine Healthy Beaches live status by sampling site",
        "Maine Department of Environmental Protection, Maine Healthy Beaches", "repeat"),
    "tx-tceq-sso-opendata": (
        "Texas Commission on Environmental Quality sanitary sewer overflow reports",
        "Texas Commission on Environmental Quality Sanitary Sewer Overflows", "repeat"),
}

# renamed again by the second pass (tests/test_registry_names_2.py pins their names now)
SUPERSEDED = {"co-cdphe-toxic-algae", "wv-echo-dmr-cso"}
# the authorities this pass's citations were built from, where the second pass changed them (their ingesters' constants
# say the new text now); and the feeds whose citations the second pass pins now
PASS1_AUTHORITY = {
    "co-cdphe-toxic-algae": "Colorado Department of Public Health and Environment (toxic algae status sheet)",
    "wv-echo-dmr-cso": "EPA ECHO discharge monitoring reports (the operator's own monthly report to West Virginia DEP; "
                       "published weeks after the month)",
}
CITED_SUPERSEDED = {"co-cdphe-toxic-algae", "wv-echo-dmr-cso", "pa-erie-beaches"}

# the rows of one source, a feed's own row and the research row it reads: one name between them
ONE_NAME = [
    ("ny-dec-sprtk-web", "ny-dec-sprtk-page-recent-alerts"),
    ("pa-erie-beaches", "pa-erie-county-beach-mymaps"),
    ("ga-epd-spills", "ga-epd-sewage-spills-report"),
]


@pytest.fixture(scope="module")
def registry() -> dict:
    return S.load_registry()


def label(registry: dict, feed: str, meta: dict | None = None) -> str:
    """The name the site gives a feed (sourceLabel; export/csv.source_labels)."""
    ids = [r["id"] for r in S.registry_rows(feed, meta or {}, registry)]
    return CSV.source_labels([], [{"source_id": feed, "registry_ids": ids}], list(registry.values())).get(feed, "")


@pytest.mark.parametrize("rid", sorted(RENAMED))
def test_each_row_reads_as_the_agency_names_its_product(registry, rid):
    before, after, why = RENAMED[rid]
    if rid in SUPERSEDED:                                # renamed again: a public name still, not this pass's
        assert registry[rid]["name"] != after and technical(registry[rid]["name"], rid) == []
    else:
        assert registry[rid]["name"] == after
    assert technical(after, rid) == []
    if why == "words":
        assert technical(before, rid), before                 # the rule finds what the old name said


# each renamed row as data main had it before the renaming (5d7b3b13): its name, its other fields, its text's hash
AT_MAIN = json.loads((Path(__file__).resolve().parent / "fixtures" / "renamed-rows-at-5d7b3b13.json").read_text())


def _without_name_line(text: str) -> str:
    assert len(re.findall(r"^name: ", text, re.M)) == 1
    return re.sub(r"^name: .*\n", "", text, count=1, flags=re.M)


def test_the_snapshot_holds_every_renamed_row():
    assert AT_MAIN["commit"] == "5d7b3b13" and set(AT_MAIN["rows"]) == set(RENAMED)


@pytest.mark.parametrize("rid", sorted(RENAMED))
def test_only_the_name_line_of_each_renamed_row_changed(rid):
    """Every field but the name is as main had it, and so is the file's text without its name line (comments and
    order too); the name main had is RENAMED's before."""
    was = AT_MAIN["rows"][rid]
    text = (ROOT / "data" / "sources" / f"{rid}.yaml").read_text()
    row = yaml.safe_load(text)
    assert was["name"] == RENAMED[rid][0] and (row["name"] == RENAMED[rid][1] or rid in SUPERSEDED)
    assert {k: v for k, v in row.items() if k != "name"} == was["fields"]
    assert hashlib.sha256(_without_name_line(text).encode()).hexdigest() == was["text_sha256"]


def test_the_snapshot_is_mains_where_git_has_the_commit():
    """The fixture is main's rows at 5d7b3b13 (checked where this clone has that commit; a shallow clone skips)."""
    git = subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", "5d7b3b13^{commit}"], capture_output=True)
    if git.returncode != 0:
        pytest.skip("5d7b3b13 is not in this clone")
    for rid, was in AT_MAIN["rows"].items():
        text = subprocess.run(["git", "-C", str(ROOT), "show", f"5d7b3b13:data/sources/{rid}.yaml"],
                              capture_output=True, text=True, check=True).stdout
        row = yaml.safe_load(text)
        assert row["name"] == was["name"] and {k: v for k, v in row.items() if k != "name"} == was["fields"], rid
        assert hashlib.sha256(_without_name_line(text).encode()).hexdigest() == was["text_sha256"], rid


@pytest.mark.parametrize("a, b", ONE_NAME)
def test_one_source_keeps_one_name(registry, a, b):
    assert registry[a]["name"] == registry[b]["name"]


def test_new_yorks_alert_list_is_cited_by_its_name(registry):
    """Item 2: the feed's records cite "<facility> (NY DEC Sewage Pollution Right to Know)"; the name says that aside
    in full, so it is left out and the name, the programme's alert list, is printed once."""
    name = label(registry, "ny-dec-sprtk-web")
    assert name == ("New York State Department of Environmental Conservation Sewage Pollution Right to Know: Recent "
                    "NY-Alert Notifications")
    assert not re.search(r"\b(?:page|view)\b", name)
    who = f"Kenmore (V) POSS {ny_sprtk.AUTHORITY_SUFFIX}"
    assert cited_who(CSV.public_text(who), name) == f"Kenmore (V) POSS via {name}"
    assert cited_who(CSV.public_text(who), RENAMED["ny-dec-sprtk-web"][0]) == (
        "Kenmore (V) POSS via DEC Sewage Pollution Right to Know page, 'Recent NY-Alert Notifications' view")


# ---------------------------------------------------------------- 3: one name per citation

def _dmr(st: str) -> str:
    return echo_dmr_cso_states.AUTHORITY.format(agency=echo_dmr_cso_states.STATES[st]["agency"])


# Texas is read by the generic runner: its records' authority is a constant of the row's fetch block
TX_AUTHORITY = yaml.safe_load((ROOT / "data" / "sources" / "tx-tceq-sso-opendata.yaml").read_text())[
    "fetch"]["record"]["authority"]["const"]

# feed -> (meta its ingester writes, the authority its records carry, the citation before, after)
CITED = {
    "ri-nbc": ({}, ri_nbc.AUTHORITY,
               "Narragansett Bay Commission CSO Alarm Map via Narragansett Bay Commission CSO Alarm Map: live outfall "
               "status", "Narragansett Bay Commission CSO Alarm Map"),
    "me-healthy-beaches": ({}, me_healthy_beaches.AUTHORITY + "; posted by Ogunquit",
                           "Maine Healthy Beaches (Maine DEP); posted by Ogunquit via Maine Healthy Beaches live status "
                           "by sampling site", "Maine Healthy Beaches (Maine DEP); posted by Ogunquit"),
    "tx-tceq-sso-opendata": ({}, TX_AUTHORITY,
                             "Texas Commission on Environmental Quality (Sanitary Sewer Overflows open data) via Texas "
                             "Commission on Environmental Quality sanitary sewer overflow reports",
                             "Texas Commission on Environmental Quality (Sanitary Sewer Overflows open data)"),
    **{feed: ({}, _dmr(st), f"{_dmr(st)} via EPA ECHO discharge monitoring reports: {state} combined sewer outfalls' "
                            f"monthly figures (EPA's state DMR file)", _dmr(st))
       for feed, st, state in [("ga-echo-dmr-cso", "GA", "Georgia"), ("il-echo-dmr-cso", "IL", "Illinois"),
                               ("ks-echo-dmr-cso", "KS", "Kansas"), ("ky-echo-dmr-cso", "KY", "Kentucky"),
                               ("ma-echo-dmr-cso-files", "MA", "Massachusetts"), ("oh-echo-dmr-cso", "OH", "Ohio"),
                               ("tn-echo-dmr-cso", "TN", "Tennessee")]},
    "in-echo-dmr-cso": ({}, in_echo_cso_monthly.AUTHORITY,
                        f"{in_echo_cso_monthly.AUTHORITY} via EPA ECHO discharge monitoring reports: Indiana combined "
                        "sewer outfalls' monthly totals (events, hours, million gallons)", in_echo_cso_monthly.AUTHORITY),
    "wv-echo-dmr-cso": ({}, PASS1_AUTHORITY["wv-echo-dmr-cso"],
                        f"{PASS1_AUTHORITY['wv-echo-dmr-cso']} via EPA ECHO discharge monitoring reports: monthly flow "
                        "at West Virginia combined sewer outlets", PASS1_AUTHORITY["wv-echo-dmr-cso"]),
    # renamed for a format word; the new name is one the authority says in full
    "echo-sewer-overflow": ({"registry_ids": ["fed-echo-sewer-overflow-bypass-events"]},
                            echo_sewer_overflow_events.AUTHORITY,
                            f"{echo_sewer_overflow_events.AUTHORITY} via ECHO NPDES Sewer Overflow and Bypass Event "
                            "Dataset", echo_sewer_overflow_events.AUTHORITY),
    "co-cdphe-toxic-algae": ({}, PASS1_AUTHORITY["co-cdphe-toxic-algae"],
                             "Colorado Department of Public Health and Environment via Colorado Department of Public "
                             "Health and Environment toxic algae status sheet: algal-bloom advisories by water",
                             PASS1_AUTHORITY["co-cdphe-toxic-algae"]),
    "mo-dnr-concern-reports": ({}, mo_dnr_concerns.AUTHORITY + " (the Department's finding)",
                               mo_dnr_concerns.AUTHORITY + " (the Department's finding) via Missouri DNR Water "
                               "Pollution Control concern reports (monthly PDFs)",
                               mo_dnr_concerns.AUTHORITY + " (the Department's finding)"),
    "nd-deq-hab-listings": ({}, nd_deq_hab_listings.AUTHORITY,
                            "North Dakota Department of Environmental Quality via ND DEQ harmful algal bloom advisories "
                            "and warnings listing (PDF)", nd_deq_hab_listings.AUTHORITY),
    "oh-avon-lake-cso-notices": ({}, oh_avon_lake_cso.CREDIT,
                                 "Avon Lake Regional Water, CSO notice via Avon Lake Regional Water CSO notices, Form B "
                                 "(PDF)", oh_avon_lake_cso.CREDIT),
    "oh-fremont-cso-notices": ({}, oh_fremont_cso.CREDIT,
                               "City of Fremont, CSO notification via Fremont CSO notifications (PDF)",
                               oh_fremont_cso.CREDIT),
    # a name with words the authority lacks keeps its via clause; the authority's "(RIDOH)", said by the name, goes
    "ri-ridoh-beach-advisory-feed": ({}, ri_ridoh_beaches.AUTHORITY,
                                     "Rhode Island Department of Health Beach Monitoring Program via RIDOH Beach "
                                     "Advisories feed page (ridoh-feed-beaches)",
                                     "Rhode Island Department of Health Beach Monitoring Program via RIDOH Beach "
                                     "Advisories"),
    # the map's name adds the advisories and the map; the repeat of the department was there before
    "pa-erie-beaches": ({}, "Erie County Department of Health beach monitoring",
                        "Erie County Department of Health beach monitoring via Erie County Department of Health beach "
                        "and HAB advisory map (Google My Maps KML)",
                        "Erie County Department of Health beach monitoring via Erie County Department of Health beach "
                        "and harmful algal bloom advisory map"),
}
# feed -> the registry row that gave it its name (its first row)
FIRST_ROW = {"ri-nbc": "ri-nbc-cso-api-pins", "me-healthy-beaches": "me-mhb-geojson-site",
             "echo-sewer-overflow": "fed-echo-sewer-overflow-bypass-events"}


def old_label(feed: str, which: int = 0) -> str:
    """The site's label from the name the feed's first row had (which=1: the name this pass gave it): asides of more
    than four words cut."""
    name = CSV.public_text(RENAMED[FIRST_ROW.get(feed, feed)][which])
    return CSV._ASIDE.sub(lambda m: "" if len(m.group(1).split()) > 4 else m.group(0), name).strip()


def test_texas_authority_is_the_one_its_records_carry():
    assert TX_AUTHORITY == "Texas Commission on Environmental Quality (Sanitary Sewer Overflows open data)"


@pytest.mark.parametrize("feed", sorted(CITED))
def test_each_citation_names_the_source_once(registry, feed):
    meta, who, before, after = CITED[feed]
    who = CSV.public_text(who)
    # a feed the second pass changed is held to the name this pass gave it (tests/test_registry_names_2.py: now)
    named = old_label(feed, 1) if feed in CITED_SUPERSEDED else label(registry, feed, meta)
    assert cited_who(who, old_label(feed)) == before
    assert cited_who(who, named) == after
    if " via " not in after:
        assert says_every_word(named, who)                          # the authority says the whole name
    # each pinned citation is a golden case: what the site's rule gave for it, and what the site can run again
    golden = {(c["authority"], c["name"]): c["cited"] for c in GOLDEN["cases"]}
    assert golden.get((who, old_label(feed))) == before
    assert golden.get((who, named)) == after


# West Virginia: names with its subject, flow at combined sewer outlets, as the other state DMR names carry theirs
WV_SUBJECT = [
    "EPA ECHO discharge monitoring reports: monthly combined sewer overflow figures filed with the West Virginia "
    "Department of Environmental Protection",
    "EPA ECHO discharge monitoring reports: monthly flow at combined sewer outlets, filed with the West Virginia "
    "Department of Environmental Protection",
]


@pytest.mark.parametrize("name", WV_SUBJECT)
def test_west_virginias_subject_would_name_the_reports_twice(registry, name):
    """Its records' authority as this pass found it ("... monthly report to West Virginia DEP; ...") lacked the
    subject's words, so a name with them kept the via clause and printed "EPA ECHO discharge monitoring reports" twice;
    this pass's name said what that authority said. The second pass gave the authority the subject, and the name with
    it (tests/test_registry_names_2.py)."""
    who = CSV.public_text(PASS1_AUTHORITY["wv-echo-dmr-cso"])
    cited = cited_who(who, name)
    assert cited == f"{who} via {name}" and cited.count("EPA ECHO discharge monitoring reports") == 2
    assert {"authority": who, "name": name, "cited": cited} in [
        {k: c[k] for k in ("authority", "name", "cited")} for c in GOLDEN["cases"]]
    assert cited_who(who, RENAMED["wv-echo-dmr-cso"][1]) == who
    assert wv_echo_cso_monthly.AUTHORITY != PASS1_AUTHORITY["wv-echo-dmr-cso"]


def test_the_charts_name_the_alarm_map_as_the_site_does(registry):
    assert C.SOURCE_LABEL["ri-nbc"] == label(registry, "ri-nbc") == "Narragansett Bay Commission CSO Alarm Map"
    assert "feed" not in C.SOURCE_NOTES["ri-nbc"]["events"]
    assert {sid: n for sid, n in C.SOURCE_LABEL.items() if technical(n, sid)} == {}
