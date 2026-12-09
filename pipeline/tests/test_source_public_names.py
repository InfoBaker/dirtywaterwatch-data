"""Every source name a reader can see is a public name (2026-12-08).

The site, the CSV and the charts name a feed by the first registered name among its registry rows
(site/src/lib/data.ts sourceLabel; export/csv.source_labels, the pipeline's copy; build/charts.py through it), and
/sources/ lists every registry row by its own name. All of them read the `name` of data/sources/<id>.yaml, so that
field is the one place a source's public name lives. About 170 names carried file names ("SPRTK_Data.xlsx"), layer,
service or dataset ids ("SSOs_ALL_OB_ID MapServer layer 0", "Socrata 8kc5-95uk") or the way the pipeline reads them
("REST", "news RSS", "ArcGIS feature service"). They now read as the agency names its own product; the technical
detail stays in each row's url, access_detail and notes. On 2026-12-09 the rule took in the format and medium words
older names still carried ("PDF", "feed", "KML", "Dataset", "extract", "spreadsheet", "view", "file"; 38 names,
tests/test_registry_name_words.py). A page, table, portal, map or dashboard is the publication a reader opens and
stays a word of a name.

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

def technical(name: str | None) -> list[str]:
    """The technical words a source name shows a reader, as (class, text) strings; [] for a public name."""
    shown = CSV.public_text(name or "")
    for word in ALLOWED:
        shown = shown.replace(word, " ")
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
    "Maine Healthy Beaches advisory fact sheet (2024) and resources page",   # a fact sheet is a kind of document
    "Missouri Department of Natural Resources Water Pollution Control concern reports",
    "EPA eRule Sewer Overflow/Bypass Event reports (Alaska APDES permittees)",          # and another
    "Michigan EGLE MiEnviro Portal",                                # a capitalised brand is not a code name
    "Narragansett Bay Commission CSO Alarm Map: live outfall status",
    # an aside that holds a web address never prints (public_text drops it)
    "Massachusetts Department of Environmental Protection sewage notification portal (eeaonline.eea.state.ma.us/dep/)",
])
def test_the_rule_passes_public_names(name):
    assert technical(name) == []


def test_every_allowed_word_has_its_reason_and_is_in_use(registry):
    assert ALLOWED and all(isinstance(why, str) and len(why) > 20 for why in ALLOWED.values())
    names = [CSV.public_text(r.get("name") or "") for r in registry.values()]
    assert [w for w in ALLOWED if not any(w in n for n in names)] == []


# ---------------------------------------------------------------- the registry and the feeds

def test_every_registry_name_is_a_public_name(registry):
    """/sources/ lists every row by its name; a feed takes the name of its first row."""
    bad = {}
    for rid, row in sorted(registry.items()):
        name = row.get("name")
        if technical(name):
            bad[rid] = (name, technical(name))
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
    bad = {sid: (lab, technical(lab)) for sid, lab in labels.items()
           if technical(lab)}
    assert not bad
    assert all(labels.get(f["source_id"]) for f in feeds)


def test_the_connecticut_archive_keeps_the_name_its_records_cite(registry):
    """A citation reads "<authority> via <feed name>" unless the authority already holds the name. The Connecticut
    archive's records cite "CT DEEP reporting archive 2016-2021", so the feed keeps that name and gains no "via"."""
    assert CSV.source_labels([], [{"source_id": "ct-deep-archive", "registry_ids": ["ct-deep-archive"]}],
                             list(registry.values()))["ct-deep-archive"] == "CT DEEP reporting archive 2016-2021"
