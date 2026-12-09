"""Every source name a reader can see is a public name (2026-12-08).

The site, the CSV and the charts name a feed by the first registered name among its registry rows
(site/src/lib/data.ts sourceLabel; export/csv.source_labels, the pipeline's copy; build/charts.py through it), and
/sources/ lists every registry row by its own name. All of them read the `name` of data/sources/<id>.yaml, so that
field is the one place a source's public name lives. About 170 names carried file names ("SPRTK_Data.xlsx"), layer,
service or dataset ids ("SSOs_ALL_OB_ID MapServer layer 0", "Socrata 8kc5-95uk") or the way the pipeline reads them
("REST", "news RSS", "ArcGIS feature service"). They now read as the agency names its own product; the technical
detail stays in each row's url, access_detail and notes. On 2026-12-09 the rule took in the format and medium words
older names still carried ("PDF", "feed", "KML", "Dataset", "extract", "spreadsheet", "view", "file"; 38 names,
tests/test_registry_name_words.py). The same day's second pass took in the medium a product is shown in: "page",
"web page", "website", a "site" that is a website, "web", "online", "table", "dashboard", "interactive" (92 names,
tests/test_registry_names_2.py): a name says whose and what (the reports, advisories, notices or results), not where
they are shown. "Table" before a number cites a part of a report ("Table 2-7") and stays; so does "Dashboard" where it
is the agency's own title for its product, whole and on that product's own rows and feeds only (ALLOWED_TITLES, by
id). A portal, map, list, viewer or catalog is the product a reader opens and stays a word of a name.

The check runs on what a page can print: the name after public_text (the site's publicText, which drops asides that
hold web addresses or working notes). The site's label also drops asides of more than four words, but a report index
prints the name with them (site/src/lib/event-index.ts), so every word is checked.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from build import status as S  # noqa: E402
from export import csv as CSV  # noqa: E402

# The classes of technical wording a public source name must not carry.
TECHNICAL = [
    ("file name", re.compile(r"\.(?:xlsx|xls|txt|csv|json|geojson|zip|kml|kmz|xml|shp|mdb|accdb|pdf|docx?|pptx?)\b", re.I)),
    ("underscore-joined token", re.compile(r"\b\w*[A-Za-z0-9]_[A-Za-z0-9]\w*\b")),
    # a Socrata dataset id is two four-character groups of lower-case letters and digits ("stgj-u72u"); a year range
    # ("2016-2021") or a word pair ("real-time") is not one
    ("dataset id", re.compile(r"\b(?=[a-z0-9-]*\d)(?=[a-z0-9-]*[a-z])[a-z0-9]{4}-[a-z0-9]{4}\b")),
    ("access-method word", re.compile(
        r"\b(?:API|APIs|RSS|JSON|GeoJSON|XLSX|CSV|XML|FeatureServer|MapServer|ImageServer|ArcGIS|Socrata|WordPress|"
        r"feature services?|map services?|feature layers?|layers?|flat files?|data files?|endpoints?|web services?|"
        r"Google Sheets?|rows?|nodes?|exports?)\b", re.I)),
    ("access-method word", re.compile(r"\bREST\b")),
    # the format or medium we read a product in (2026-12-09: ten names still said "PDF", "feed" or "KML", and others
    # "Dataset", "extract", "spreadsheet", "full download", "view", "HTML", "features server", "EPA's state DMR file");
    # a "fact sheet" is a document's own kind, not a format
    ("access-method word", re.compile(
        r"\b(?:PDFs?|feeds?|KMLs?|KMZ|HTML|files?|data ?sets?|spreadsheets?|workbooks?|(?<!fact )sheets?|extracts?|"
        r"downloads?|views?|servers?|organization services?)\b", re.I)),
    # the medium a product is shown in (2026-12-09, second pass): a page, a website, a table, a dashboard; "site" only
    # where it means a website ("advisory site"), not a place ("6 sites", "by site", "site logs", "Site Visits"); a
    # "Table" before a number is a part of a report, cited ("Table 2-7")
    ("medium word", re.compile(
        r"\b(?:web ?pages?|home ?pages?|pages?|web ?sites?|websites?|web|online|dashboards?|tables?(?!\s+\d)|"
        r"interactive)\b|(?<!\bby )\bsite\b(?!\s+(?:visits?|logs?)\b)", re.I)),
    # an item or layer id ("b571208f08fc4e5a992073275f3b2ba0") or a GUID
    ("item id", re.compile(r"\b[0-9a-f]{32}\b|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)),            # upper case only: "the rest" is a word
    ("web address", re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.(?:gov|com|org|us|net|edu)\b", re.I)),
    # a code name such as a service's method ("getBeaches"): lower case, then a capital
    ("code identifier", re.compile(r"\b[a-z]+[A-Z]\w*\b")),
]

# Words that are part of a product's own name, each with the reason it may stay.
ALLOWED = {
    "Data.gov": "the federal open data catalog's own name (U.S. General Services Administration), as the catalog "
                "and the agencies that publish to it write it",
    "eRule": "EPA's own name for its NPDES Electronic Reporting Rule, under which the sewer overflow and bypass event "
             "reports are filed; EPA's download pages use it",
    "eSMR": "the California State Water Resources Control Board's own name for its electronic self-monitoring reports",
    "eBeaches": "EPA's own name for its beach data submission programme, as its 'Submitting Data to EPA' page writes it",
    "nSITE": "the Michigan Department of Environment, Great Lakes, and Energy's own name for the MiEnviro nSITE beach "
             "explorer",
    "ePermitting": "the South Carolina Department of Environmental Services' own name for the ePermitting system that "
                   "lists wastewater overflows",
}

# An agency's own title that holds a medium word: allowed whole, and only on the registry rows and feeds (by id) that
# name that agency's product, each with its reason and its ids. Review 2026-12-09 (P3): the titles were in ALLOWED and
# taken out of any name holding either phrase, so "City of X Performance Dashboard" would have passed.
ALLOWED_TITLES = {
    "Sanitary Sewer Dashboard": (
        "DC Water's own title for its sanitary sewer overflow product (dcwater.com, 'Sanitary Sewer Dashboard'; review "
        "2026-12-09): its two registry rows and its feed, whose records' authority is 'DC Water (Sanitary Sewer "
        "Dashboard)'",
        frozenset({"dc-water-sso", "dc-dcwater-sso-csv"})),
    "Performance Dashboard": (
        "the Connecticut Department of Energy and Environmental Protection's own title for the product its sewage "
        "overflow reports are published in: its two registry rows, the ct-deep feed and its alias ct-deep-cso "
        "(build/status.py REGISTRY_ALIASES; the records cite 'CT DEEP Performance Dashboard', build/charts.py names it) "
        "and the annual reports' feed, which carries the authority of a dashboard row it reads again "
        "(ingest/ct_deep_annual.py)",
        frozenset({"ct-deep", "ct-deep-cso", "ct-deep-cso-dashboard", "ct-deep-performance-dashboard-zoho",
                   "ct-deep-annual"})),
}


def _whole(word: str) -> re.Pattern:
    """The word or title as a whole: not part of a longer word, a hyphenated word or a plural."""
    return re.compile(rf"(?<![\w-]){re.escape(word)}(?![\w-])")


def technical(name: str | None, rid: str | None = None) -> list[str]:
    """The technical words a source name shows a reader, as (class, text) strings; [] for a public name. rid: the
    registry row or feed the name is of; an agency's own title (ALLOWED_TITLES) passes only on its own ids."""
    shown = CSV.public_text(name or "")
    for word in ALLOWED:
        shown = _whole(word).sub(" ", shown)
    for title, (_why, ids) in ALLOWED_TITLES.items():
        if rid in ids:
            shown = _whole(title).sub(" ", shown)
    return [f"{kind}: {m.group(0)}" for kind, rx in TECHNICAL for m in rx.finditer(shown)]


@pytest.fixture(scope="module")
def registry() -> dict[str, dict]:
    reg = S.load_registry()
    assert len(reg) > 500, "the source registry (data/sources/*.yaml) did not load"
    return reg


# ---------------------------------------------------------------- the rule

@pytest.mark.parametrize("name, kind", [
    ("DEC SPRTK workbook 'SPRTK_Data.xlsx' and older 'Sewage_Discharge_Reports.xlsx' (2013-2020)", "file name"),
    ("State Water Board CIWQS Sanitary Sewer System spill data: Cat1-2-3-Spills.txt (nightly flat file)", "file name"),
    ("ADEM SSO reports, all dates (SSOs_ALL_OB_ID MapServer layer 0)", "underscore-joined token"),
    ("Missouri DNR Harmful Algal Bloom reports map (WQM_HAB_POINTS_PUBLIC)", "underscore-joined token"),
    ("TCEQ Sanitary Sewer Overflows (SSO), Texas Open Data Portal (Socrata 8kc5-95uk)", "dataset id"),
    ("NYC Open Data 'Beach Water Samples' (2xir-kwzz), DOHMH", "dataset id"),
    ("EPA ECHO Effluent Charts REST", "access-method word"),
    ("KDHE stream advisories (news flash RSS feed)", "access-method word"),
    ("NYC DEP Waterbody Advisory System (dashboard JSON API)", "access-method word"),
    ("Utah DEQ Environmental Incidents (DERR spill hotline reports) ArcGIS feature service", "access-method word"),
    ("KDHE Harmful Algal Bloom status map layer (Lake Points Statewide)", "access-method word"),
    ("City of Richmond monthly CSO outfall reports (per-outfall overflow events, XLSX)", "access-method word"),
    ("King County / Seattle CSO overflow status CSV", "access-method word"),
    ("Louisville MSD Overflow Advisory Level banner and notice nodes", "access-method word"),
    ("ND DEQ General Environmental Incidents - Historical (1975-2020), the sewage rows", "access-method word"),
    ("Defiance public CSO export", "access-method word"),
    ("potomacinterceptor.dc.gov (DC Government Hub site for the PI response)", "web address"),
    # the names of 2026-12-08 that the rule let through
    ("Nashua History of CSO Occurrences (PDF)", "access-method word"),
    ("Missouri DNR Water Pollution Control concern reports (monthly PDFs)", "access-method word"),
    ("RIDOH Beach Advisories feed page (ridoh-feed-beaches)", "access-method word"),
    ("Erie County Department of Health beach and HAB advisory map (Google My Maps KML)", "access-method word"),
    ("EPA ECHO discharge monitoring reports: Ohio combined sewer outfalls' monthly figures (EPA's state DMR file)",
     "access-method word"),
    ("ECHO NPDES Sewer Overflow and Bypass Event Dataset (eRule Phase 2, current versions)", "access-method word"),
    ("EPA National CSO Inventory (Indiana extract)", "access-method word"),
    ("Georgia EPD \"Municipal Sewage Spills Reported to EPD\" daily spreadsheet", "access-method word"),
    ("Arkansas Division of Environmental Quality sanitary sewer overflow database, full download", "access-method word"),
    ("DEC Sewage Pollution Right to Know page, 'Recent NY-Alert Notifications' view", "access-method word"),
    ("Maine Healthy Beaches beach advisory status history (per beach HTML)", "access-method word"),
    ("Colorado Department of Public Health and Environment toxic algae status sheet: algal-bloom advisories by water",
     "access-method word"),
    ("EPA reach-indexed NPDES outfalls (Internet of Water / geoconnex features server; NLDI 'npdes' source)",
     "access-method word"),
    ("Water Quality Portal organizations (legacy Organization service)", "access-method word"),
    ("SFPUC San Francisco Beach Water Quality map (combined sewer discharge flags) and getBeaches service",
     "code identifier"),
    # the second pass (2026-12-09): the medium a product is shown in
    ("Boston Water and Sewer Commission CSO notification page", "medium word"),
    ("MDE 'Maryland Reported Sewer Overflow Database' web page", "medium word"),
    ("Washington Ecology Sewage Spills list (RCW 90.48.636 public website)", "medium word"),
    ("Springfield Alerts (SWSC CSO/SSO/blending advisory site)", "medium word"),
    ("District of Columbia Potomac Interceptor response site", "medium word"),
    ("MassDEP CSO outfall web map and 'CSOs and Beach/Boat Access' web map", "medium word"),
    ("State of Maine online map catalog", "medium word"),
    ("City of Somerville CSO discharge table", "medium word"),
    ("JXN Water (City of Jackson), quarterly sewer reports to the court: SSO and bypass tables", "medium word"),
    ("Pennsylvania Department of Health Harmful Algal Bloom Dashboard", "medium word"),
    ("Rhode Island Department of Environmental Management and Department of Health cyanobacteria advisories dashboard",
     "medium word"),
    ("Is It Clean? interactive report, mainstem 2023", "medium word"),
])
def test_the_rule_finds_each_kind_of_technical_name(name, kind):
    assert any(h.startswith(kind + ":") for h in technical(name)), (name, technical(name))


@pytest.mark.parametrize("name", [
    "New York State Department of Environmental Conservation Sewage Pollution Right to Know reports",
    "Texas Commission on Environmental Quality sanitary sewer overflow reports",
    "CT DEEP reporting archive 2016-2021",                          # a year range is not a dataset id
    "Buffalo Sewer Authority Real-Time Sewer Overflow Status",      # nor is a word pair
    "National Park Service, Curecanti National Recreation Area: algae news releases",   # "service" alone is a word
    "Data.gov catalog: national combined and sanitary sewer overflow data",             # an allowed product name
    "Maine Healthy Beaches advisory fact sheet (2024) and resources",        # a fact sheet is a kind of document
    "Missouri Department of Natural Resources Water Pollution Control concern reports",
    "EPA eRule Sewer Overflow/Bypass Event reports (Alaska APDES permittees)",          # and another
    "Michigan EGLE MiEnviro Portal",                                # a capitalised brand is not a code name
    "Narragansett Bay Commission CSO Alarm Map: live outfall status",
    # places, a cited part of a report and the agencies' own titles (2026-12-09)
    "District of Columbia Department of Energy and Environment routine E. coli monitoring (6 sites)",
    "Florida Department of Environmental Protection Algal Bloom Sampling: blooms and toxins by site",
    "City of Akron CSO map, site logs and annual history",
    "Florida DEP Algal Bloom Site Visits (Algal Bloom Sampling Status)",
    "DC Water: combined sewer overflow facilities quarterly reports (Table 2-7)",
    "Maine Healthy Beaches portal (Check Beach Status, the status of each beach)",
    # an aside that holds a web address never prints (public_text drops it)
    "Massachusetts Department of Environmental Protection sewage notification portal (eeaonline.eea.state.ma.us/dep/)",
])
def test_the_rule_passes_public_names(name):
    assert technical(name) == []


def test_every_allowed_word_has_its_reason_and_is_in_use(registry):
    assert ALLOWED and all(isinstance(why, str) and len(why) > 20 for why in ALLOWED.values())
    names = [CSV.public_text(r.get("name") or "") for r in registry.values()]
    assert [w for w in ALLOWED if not any(w in n for n in names)] == []


# ---------------------------------------------------------------- an agency's own title, on its own rows only
# Review 2026-12-09 (P3): the two "Dashboard" titles were removed from any name that held either phrase, so "City of X
# Performance Dashboard" would have passed. Each title now passes only whole and only on the rows and feeds of its
# agency's product (ALLOWED_TITLES: the registry row ids and feed ids that cite it).

@pytest.mark.parametrize("name, rid", [
    ("DC Water Sanitary Sewer Dashboard: sanitary sewer overflows", "dc-water-sso"),
    ("DC Water Sanitary Sewer Dashboard: sanitary sewer overflows", "dc-dcwater-sso-csv"),
    ("DC Water (Sanitary Sewer Dashboard)", "dc-water-sso"),                        # its records' authority
    ("CT DEEP CSO/SSO Performance Dashboard (QScend)", "ct-deep-cso-dashboard"),
    ("Connecticut Department of Energy and Environmental Protection Performance Dashboard", "ct-deep"),  # chart label
    ("Norwich Public Utilities (CT DEEP Performance Dashboard)", "ct-deep"),        # a record's authority
])
def test_an_agencys_own_title_passes_on_its_own_rows(name, rid):
    assert technical(name, rid) == []


@pytest.mark.parametrize("name, rid", [
    ("DC Water Sanitary Sewer Dashboard: sanitary sewer overflows", None),           # no row named
    ("City of Example Sanitary Sewer Dashboard: overflows", "ma-example-sso"),       # another agency's row
    ("Example County Performance Dashboard: overflow reports", "ct-deep-archive"),   # a CT DEEP row, not the product's
    ("CT DEEP CSO/SSO Performance Dashboards", "ct-deep-cso-dashboard"),             # not the title whole
    ("DC Water Sanitary Sewer Dashboard-style map", "dc-water-sso"),
    ("DC Water Sanitary Sewer Dashboard and overflow dashboard", "dc-water-sso"),    # a dashboard beside the title
])
def test_a_title_passes_only_whole_and_on_its_own_rows(name, rid):
    assert [h for h in technical(name, rid) if h.startswith("medium word:")], (name, rid)


def test_every_allowed_title_has_its_reason_and_its_rows(registry):
    assert set(ALLOWED_TITLES) == {"Sanitary Sewer Dashboard", "Performance Dashboard"}
    assert not set(ALLOWED_TITLES) & set(ALLOWED)                   # no title is allowed everywhere
    for title, (why, ids) in ALLOWED_TITLES.items():
        assert isinstance(why, str) and len(why) > 20 and ids, title
        # each id is a registry row or a feed the registry names
        assert [i for i in ids if i not in registry and not S.registry_rows(i, {}, registry)] == [], title
        # and the title is in use, whole, in the name of a row of its own
        assert any(technical(registry[i]["name"], i) == [] and title in registry[i]["name"]
                   for i in ids if i in registry), title


# ---------------------------------------------------------------- the registry and the feeds

def test_every_registry_name_is_a_public_name(registry):
    """/sources/ lists every row by its name; a feed takes the name of its first row."""
    bad = {}
    for rid, row in sorted(registry.items()):
        name = row.get("name")
        if technical(name, rid):
            bad[rid] = (name, technical(name, rid))
    assert not bad, f"{len(bad)} source name(s) a reader would see carry technical words: {bad}"


def test_every_row_has_a_name_that_is_not_its_id(registry):
    bad = [rid for rid, row in registry.items()
           if not isinstance(row.get("name"), str) or not row["name"].strip() or row["name"].strip() == rid]
    assert not bad


def test_every_feed_label_is_a_public_name(registry):
    """The label the site, the CSV and the charts give each feed the registry names (its own feed row, the rows it
    lists, the alias table), by the same rule they use."""
    feeds = [{"source_id": sid, "registry_ids": [r.get("id") for r in S.registry_rows(sid, {}, registry)]}
             for sid in sorted(set(registry) | set(S.REGISTRY_ALIASES))]
    feeds = [f for f in feeds if f["registry_ids"]]
    labels = CSV.source_labels([], feeds, list(registry.values()))
    bad = {sid: (lab, technical(lab, sid)) for sid, lab in labels.items()
           if technical(lab, sid)}
    assert not bad
    assert all(labels.get(f["source_id"]) for f in feeds)


def test_the_connecticut_archive_keeps_the_name_its_records_cite(registry):
    """A citation reads "<authority> via <feed name>" unless the authority already holds the name. The Connecticut
    archive's records cite "CT DEEP reporting archive 2016-2021", so the feed keeps that name and gains no "via"."""
    assert CSV.source_labels([], [{"source_id": "ct-deep-archive", "registry_ids": ["ct-deep-archive"]}],
                             list(registry.values()))["ct-deep-archive"] == "CT DEEP reporting archive 2016-2021"
