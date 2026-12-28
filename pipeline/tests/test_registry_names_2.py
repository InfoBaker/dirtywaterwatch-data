"""Source names, second pass (2026-12-09): no medium words, and citations that name their source once.

1. The first pass (tests/test_registry_name_words.py) took the format words out of the registry names ("PDF", "feed",
   "KML"). 92 names still said where a product is shown: "page", "web page", "website", an advisory "site", "web map",
   "online", "table", "dashboard", "interactive". Each now says whose and what (the reports, advisories, notices or
   results; RENAMED); the rule is in tests/test_source_public_names.py ("medium word"), with two agencies' own
   "Dashboard" titles allowed (DC Water's Sanitary Sewer Dashboard, CT DEEP's Performance Dashboard). Where a feed's
   citation prints the name, the name is words its records' authority says, so the citation is the authority alone,
   or keeps the via clause it had without printing the agency twice where it did not before (CITED).
2. Colorado's feed was named for its medium, a "status sheet"; it is named for what the sheet holds, the toxic algae
   condition of each water it lists, in its records' authority, its feed row and the research row it reads.
3. West Virginia's name said only "monthly reports to" the department: its records' authority now carries the subject
   (flow at combined sewer outlets; EPA parameter 50050 is flow), and the name with it, cited once.
4. Erie County's beaches ("Erie County Department of Health beach monitoring via Erie County Department of Health beach
   and harmful algal bloom advisory map") and Jackson's reports ("JXN Water, quarterly sewer report ... via JXN Water
   (City of Jackson), quarterly sewer reports to the court: SSO and bypass tables") printed the agency twice: each
   authority now says the feed row's words, and each citation names the source once.

An authority is a record_hash input: each record whose authority changes (21 Colorado, 17 West Virginia, 314 Erie,
1,542 Jackson and 25 RIDEM records on the export of 2026-12-09 08:57Z; RIDEM's label dropped "dashboard" with its
feed row's name, tests/test_authority_labels.py) is placed again once at the next refresh. So is each record of the
fix round's seven readers whose labels still named the medium (55 Pennsylvania Department of Health, 16 San Diego,
20 Idaho, 57 MWRD, 33 Somerville, 3,434 Vermont and no Camden records on that export: 3,615 more; tests/
test_authority_labels.py), their citations pinned in CITED with the rest. A name changes no record.
Every renamed row is held to the row main had at 22ea55bd, its name apart
(tests/fixtures/renamed-rows-at-22ea55bd.json). The citations are the site's rule as of site commit e3ba776c: every
one CITED pins is a golden case of tests/fixtures/citation-who-golden.json, computed by the site's own citedWho.

That evening Vermont's first row was renamed again, for both of the department's products, and its records' asides
stopped naming the department (tests/test_vt_dec_citations.py): its claims here are history, held against the name and
authorities this pass gave them (SUPERSEDED, CITED_SUPERSEDED).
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

from build import status as S  # noqa: E402
from export import csv as CSV  # noqa: E402
from ingest import (ca_sd_tijuana_table, co_cdphe_toxic_algae, id_deq_cyanohab, il_mwrd_lake_reversals,  # noqa: E402
                    ma_somerville_cso, ms_jxn_sewer_quarterly, nj_ccmua, pa_habs_beaches, ri_dem_cyano,
                    wv_echo_cso_monthly)
from tests.test_authority_labels import vt_records  # noqa: E402
from tests.test_registry_name_words import GOLDEN, cited_who, label, says_every_word  # noqa: E402
from tests.test_source_public_names import technical  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# id -> (name after, why): "medium" a medium word the rule now finds in the name main had; "holds" named for what the
# product holds; "one name" the research row its feed reads, named as the feed; "subject" the subject its authority
# now says
RENAMED = {
    "ak-cbj-cso-notices": (
        "City and Borough of Juneau wastewater utility: combined sewer overflow public notices", "medium"),
    "ar-deq-hab-advisories": (
        "Arkansas Division of Environmental Quality harmful algal bloom advisories", "medium"),
    "bwsc-cso-notification": (
        "Boston Water and Sewer Commission CSO notifications", "medium"),
    "chicopee-cso-notices": (
        "City of Chicopee CSO public notifications", "medium"),
    "co-cdphe-toxic-algae": (
        "Colorado Department of Public Health and Environment toxic algae conditions by water", "holds"),
    "co-cdphe-toxic-algae-sheet": (
        "Colorado Department of Public Health and Environment toxic algae conditions by water", "one name"),
    "co-cpw-barr-lake-notices": (
        "Colorado Parks and Wildlife, Barr Lake State Park notices (algae alert, boating closure)", "medium"),
    "crc-isitclean-reports-mainstem2023": (
        "Connecticut River Conservancy Is It Clean? report, main stem 2023", "medium"),
    "ct-deep-agol-org-catalog": (
        "Connecticut Department of Energy and Environmental Protection map catalog", "medium"),
    "ct-deep-beach-monitoring": (
        "CT DEEP Beach Monitoring", "medium"),
    "ct-deep-cso-right-to-know-page": (
        "CT DEEP Combined Sewer Overflows: Right to Know (CSO map, fact sheets, long-term control plans, "
        "emergency contacts)", "medium"),
    "ct-deep-cyanobacteria-page": (
        "CT DEEP Cyanobacteria Blooms", "medium"),
    "ct-dph-swimming-guidelines-030316": (
        "CT DPH/DEEP Guidelines for Monitoring Swimming Water and Closure Protocol (March 2016), CT "
        "DEEP's copy", "medium"),
    "dc-dcwater-css-page": (
        "DC Water Combined Sewer System (CSO information required by permit)", "medium"),
    "dc-dcwater-pi-collapse-hub": (
        "DC Water Potomac Interceptor Collapse updates", "medium"),
    "dc-potomacinterceptor-dc-gov": (
        "District of Columbia Potomac Interceptor response updates", "medium"),
    "dc-reservoir-wq-dashboard": (
        "The Reservoir Center for Water Solutions water quality results: Anacostia, Potomac and Shenandoah "
        "rivers", "medium"),
    "fed-epa-cso-outfall-location-pages": (
        "EPA combined sewer overflow program and 'Where CSO outfalls are located'", "medium"),
    "fl-dep-algal-bloom": (
        "Florida DEP Algal Bloom Site Visits (Algal Bloom Sampling Status)", "medium"),
    "id-deq-cyanohab-risk-table": (
        "Idaho Department of Environmental Quality CyanoHAB Risk Data", "medium"),
    "il-iepa-hab-program": (
        "Illinois EPA Harmful Algal Bloom program and algal bloom reports", "medium"),
    "il-mwrd-lake-michigan-reversals": (
        "Metropolitan Water Reclamation District of Greater Chicago reversals to Lake Michigan", "medium"),
    "ma-chicopee-unauthorized-discharge-page": (
        "City of Chicopee Unauthorized Discharge Notifications", "medium"),
    "ma-massdep-cso-webmaps": (
        "MassDEP CSO outfall map and 'CSOs and Beach/Boat Access' map", "medium"),
    "ma-mwra-cso-notifications": (
        "MWRA CSO discharge notifications", "medium"),
    "ma-somerville-cso-table": (
        "City of Somerville CSO discharges", "medium"),
    "ma-swsc-springfieldalerts": (
        "Springfield Water and Sewer Commission Springfield Alerts (CSO, SSO and blending advisories)", "medium"),
    "md-baltimore-health-sso": (
        "Baltimore City Health Department Sanitary Sewer Overflows", "medium"),
    "md-mde-reported-sewer-overflow-page": (
        "Maryland Department of the Environment Reported Sewer Overflow Database", "medium"),
    "me-arcgis-org-scan": (
        "State of Maine map catalog", "medium"),
    "me-dep-cyano-bloom-reports": (
        "Maine Department of Environmental Protection cyanobacteria bloom reports", "medium"),
    "me-mhb-advisory-factsheet": (
        "Maine Healthy Beaches advisory fact sheet (2024) and resources", "medium"),
    "me-mhb-dep-pages": (
        "Maine DEP beach monitoring (Maine Healthy Beaches)", "medium"),
    "me-mhb-portal": (
        "Maine Healthy Beaches portal (Check Beach Status, the status of each beach)", "medium"),
    "mi-epa-gl-cso-michigan": (
        "EPA: Combined Sewer Overflows in the Great Lakes Basin, Michigan (operator list)", "medium"),
    "ms-jxn-sewer-quarterly": (
        "JXN Water (City of Jackson) quarterly sewer reports to the court", "medium"),
    "ms-jxn-water": (
        "JXN Water (City of Jackson) quarterly sewer reports to the court", "medium"),
    "mwra-cso-reporting": (
        "MWRA CSO discharge reporting", "medium"),
    "nashua-cso-faq": (
        "City of Nashua CSO frequently asked questions", "medium"),
    "nh-exeter-cso-sso-page": (
        "Town of Exeter Combined Sewer and Sanitary Sewer Overflows", "medium"),
    "nh-manchester-cso-notification-page": (
        "City of Manchester CSO Discharge Notification", "medium"),
    "nh-mrwc-water-quality-dashboard": (
        "Merrimack River Watershed Council water quality results: E. coli and enterococci", "medium"),
    "nh-nashua-wastewater-banner": (
        "City of Nashua Wastewater Department CSO banner", "medium"),
    "nh-portsmouth-cso-page": (
        "City of Portsmouth Combined Sewer Overflows (current status and monthly figures)", "medium"),
    "nhdes-advisories-page": (
        "NHDES Advisories", "medium"),
    "nhdes-data-and-mapping-page": (
        "NHDES Data and Mapping (Geodata Portal, OneStop Data Mapper, EMD)", "medium"),
    "nhdes-hab-program-page": (
        "NHDES Cyanobacteria Harmful Algal Blooms", "medium"),
    "nhdes-public-beaches-page": (
        "NHDES Public Beaches (Beach Inspection Program)", "medium"),
    "nj-ccmua-cso-status": (
        "Camden County Municipal Utilities Authority CSO Status (outfall 040A, 32nd Street)", "medium"),
    "nj-hab": (
        "New Jersey Department of Environmental Protection Harmful Algal Bloom Program", "medium"),
    "nj-njdep-hab-dashboard": (
        "New Jersey Department of Environmental Protection Harmful Algal Bloom Program", "medium"),
    "nj-pvsc-website-cso": (
        "Passaic Valley Sewerage Commission: PVSC & NJCSO and the CSO Notification System", "medium"),
    "notification-pages": (
        "Operators' and agencies' public notices of sewage discharges", "medium"),
    "nv-ndep-hab-dashboard": (
        "Nevada Office of State Epidemiology harmful algal bloom reports and weekly HAB email list", "medium"),
    "nv-state-parks-hab": (
        "Nevada Division of State Parks HAB advisories", "medium"),
    "nysdec-cso-page": (
        "NYSDEC Combined Sewer Overflows", "medium"),
    "oh-bowling-green-cso-events": (
        "City of Bowling Green CSO events", "medium"),
    "oh-epa-gl-cso-ohio": (
        "EPA: Combined Sewer Overflows in the Great Lakes Basin, Ohio (operator list and annual reports)", "medium"),
    "ok-nps-chickasaw-bacteria": (
        "National Park Service, Chickasaw National Recreation Area: bathing beach E. coli results", "medium"),
    "pa-crw": (
        "Capital Region Water (Harrisburg) Combined Sewer Overflow Advisory Status and Community "
        "Outreach App", "medium"),
    "pa-crw-cso-advisory-status": (
        "Capital Region Water (Harrisburg) Combined Sewer Overflow Advisory Status and Community "
        "Outreach App", "medium"),
    "pa-crwa-flagging-program": (
        "Charles River Watershed Association Flagging Program (boathouse flags)", "medium"),
    "pa-doh-habs": (
        "Pennsylvania Department of Health harmful algal blooms", "medium"),
    "pa-doh-habs-dashboard": (
        "Pennsylvania Department of Health harmful algal blooms", "medium"),
    "pa-mrwc-water-quality-dashboards": (
        "Merrimack River Watershed Council volunteer bacteria monitoring results (Merrimack main stem)", "medium"),
    "ri-dem-cyano": (
        "Rhode Island Department of Environmental Management and Department of Health cyanobacteria "
        "advisories", "medium"),
    "ri-nbc-cso-alarm-map-page": (
        "Narragansett Bay Commission CSO Alarm Map", "medium"),
    "ri-ridem-cyano-advisories": (
        "Rhode Island Department of Environmental Management and Department of Health cyanobacteria "
        "advisories", "medium"),
    "ri-ridem-cyano-page": (
        "RIDEM Cyanobacteria (Blue-Green Algae): reports and historic advisories", "medium"),
    "ri-ridem-shellfish-closure-page": (
        "RIDEM Pollution-Related Conditional Area and Emergency Shellfish Closures", "medium"),
    "ri-ridoh-beach-pages": (
        "RIDOH Beaches, Beach Monitoring Program and Beach Closure Data", "medium"),
    "ridoh-beach-closure-data": (
        "RIDOH Beach Closure Data", "medium"),
    "ridoh-beaches-page": (
        "RIDOH Beaches and Beach Monitoring Program", "medium"),
    "sc-des-hab": (
        "South Carolina Department of Environmental Services Harmful Algal Bloom Monitoring", "medium"),
    "tn-tdec-hab-advisory-status": (
        "Tennessee Department of Environment and Conservation HAB Advisory Status", "medium"),
    "tx-dshs-shellfish-harvest-status": (
        "Texas DSHS Status of Shellfish Harvesting Areas", "medium"),
    "va-alexrenew-cso-alerts": (
        "AlexRenew CSO email alerts and CSO Tracking", "medium"),
    "va-deq-hab-topic": (
        "Virginia DEQ Harmful Algal Blooms", "medium"),
    "va-deq-prep-search-page": (
        "Virginia DEQ Pollution Data and Reporting (PReP search and report form)", "medium"),
    "va-deq-topic-douglas-ave": (
        "Virginia DEQ: Douglas Avenue Sewer Main Failure (Portsmouth, 2026-08-04)", "medium"),
    "va-deq-topic-s1st-ave": (
        "Virginia DEQ: South First Avenue Sewer Main Failure (Hopewell, 2026-07-14)", "medium"),
    "va-lynchburg-cso-alerts": (
        "City of Lynchburg CSO Alert System (Lynchburg Alerts) and CSO information", "medium"),
    "va-richmond-emnet-cso-map": (
        "City of Richmond public CSO map", "medium"),
    "va-vdh-hab-dashboard": (
        "Virginia Department of Health harmful algal bloom advisories and sample results", "medium"),
    "va-vdh-waterborne-hazards": (
        "VDH Waterborne Hazards Control (beach monitoring, local beaches, 2025 season review)", "medium"),
    "vt-anr-sewage-overflows": (
        "Vermont ANR sewage overflows", "medium"),
    "vt-dec-sewage-overflow-incident-reports": (
        "VT DEC sewer overflow and release Incident Reports (new or pending, reviewed, and wet weather CSO)", "medium"),
    "vt-dec-sewage-overflow-public-alerts": (
        "VT DEC Public Alerts (untreated discharge alerts)", "medium"),
    "vt-doh-recreational-pages": (
        "Vermont Department of Health recreational water, swimming and cyanobacteria guidance", "medium"),
    "vt-doh-swimming-water-safety-page": (
        "Vermont Department of Health Swimming and Water Safety", "medium"),
    "wa-ecology-sewage-spills": (
        "Washington State Department of Ecology sewage spill list (RCW 90.48.636)", "medium"),
    "wv-echo-dmr-cso": (
        "EPA ECHO discharge monitoring reports: monthly flow at combined sewer outlets, filed with the West "
        "Virginia Department of Environmental Protection", "subject"),
}

AT_MAIN = json.loads((Path(__file__).resolve().parent / "fixtures" / "renamed-rows-at-22ea55bd.json").read_text())
# rows renamed again after this pass -> the test that pins their name now
SUPERSEDED = {"vt-dec-sewage-overflow-public-alerts": "tests/test_vt_dec_citations.py"}
# rows whose fields changed on purpose after this pass (the name is still this pass's): the fields changed, and the
# sha256 of every other field but the name as main had them at 22ea55bd (so any other change is still caught); the
# changed field's new text is held by tests/test_last_notice_received.py
EDITED_SINCE = {"ma-swsc-springfieldalerts": (("access_detail",),
                                              "7d56f707f56bd29bcb432eae5a4b097981b5ac1e451cc6328c652e5deab94b43")}


def _without_name_line(text: str) -> str:
    assert len(re.findall(r"^name: ", text, re.M)) == 1
    return re.sub(r"^name: .*\n", "", text, count=1, flags=re.M)


def _fields_sha256(row: dict) -> str:
    return hashlib.sha256(json.dumps({k: v for k, v in row.items() if k != "name"}, sort_keys=True, ensure_ascii=False,
                                     default=str).encode()).hexdigest()


@pytest.fixture(scope="module")
def registry() -> dict:
    return S.load_registry()


# ---------------------------------------------------------------- 1: the names

@pytest.mark.parametrize("rid", sorted(RENAMED))
def test_each_row_says_whose_and_what(registry, rid):
    after, why = RENAMED[rid]
    before = AT_MAIN["rows"][rid]["name"]
    assert (registry[rid]["name"] if rid not in SUPERSEDED else after) == after != before
    assert technical(registry[rid]["name"], rid) == []
    assert technical(after, rid) == []
    assert bool(technical(before, rid)) == (why == "medium"), (before, technical(before, rid))


def test_no_registry_name_carries_a_medium_word(registry):
    shown = {rid: technical(r.get("name"), rid) for rid, r in registry.items()}
    assert {rid: t for rid, t in shown.items() if any(x.startswith("medium word") for x in t)} == {}


def test_the_snapshot_holds_every_renamed_row():
    assert AT_MAIN["commit"] == "22ea55bd" and set(AT_MAIN["rows"]) == set(RENAMED)


@pytest.mark.parametrize("rid", sorted(RENAMED))
def test_only_the_name_line_of_each_renamed_row_changed(rid):
    """Every field but the name is as main had it at 22ea55bd, and so is the file's text without its name line."""
    was = AT_MAIN["rows"][rid]
    text = (ROOT / "data" / "sources" / f"{rid}.yaml").read_text()
    row = yaml.safe_load(text)
    assert row["name"] == RENAMED[rid][0] or rid in SUPERSEDED
    if rid in EDITED_SINCE:
        changed, rest = EDITED_SINCE[rid]
        assert hashlib.sha256(json.dumps({k: v for k, v in row.items() if k != "name" and k not in changed},
                                         sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest() == rest
        return
    assert _fields_sha256(row) == was["fields_sha256"]
    assert hashlib.sha256(_without_name_line(text).encode()).hexdigest() == was["text_sha256"]


def test_the_snapshot_is_mains_where_git_has_the_commit():
    """The fixture is main's rows at 22ea55bd (checked where this clone has that commit; a shallow clone skips)."""
    git = subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", "22ea55bd^{commit}"], capture_output=True)
    if git.returncode != 0:
        pytest.skip("22ea55bd is not in this clone")
    for rid, was in AT_MAIN["rows"].items():
        text = subprocess.run(["git", "-C", str(ROOT), "show", f"22ea55bd:data/sources/{rid}.yaml"],
                              capture_output=True, text=True, check=True).stdout
        row = yaml.safe_load(text)
        assert row["name"] == was["name"] and _fields_sha256(row) == was["fields_sha256"], rid
        assert hashlib.sha256(_without_name_line(text).encode()).hexdigest() == was["text_sha256"], rid


# the rows of one source (a feed's row and the rows it reads, or two rows for one product): one name between them
ONE_NAME = [
    ("co-cdphe-toxic-algae", "co-cdphe-toxic-algae-sheet"),
    ("ms-jxn-sewer-quarterly", "ms-jxn-water"),
    ("nj-hab", "nj-njdep-hab-dashboard"),
    ("pa-doh-habs", "pa-doh-habs-dashboard"),
    ("ri-dem-cyano", "ri-ridem-cyano-advisories"),
    ("pa-crw", "pa-crw-cso-advisory-status"),
    ("ri-nbc-cso-api-pins", "ri-nbc-cso-alarm-map-page"),
    ("fed-beacon-beach-actions", "fed-beacon2-beach-actions-reports"),
    ("wi-dnr-beach-health", "wi-wdnr-beach-health"),
]


@pytest.mark.parametrize("a, b", ONE_NAME)
def test_one_source_keeps_one_name(registry, a, b):
    assert registry[a]["name"] == registry[b]["name"]


def test_the_chart_labels_carry_no_medium_word():
    from build import charts as C
    assert {sid: n for sid, n in C.SOURCE_LABEL.items() if technical(n, sid)} == {}
    assert C.SOURCE_LABEL["ct-deep"] == ("Connecticut Department of Energy and Environmental Protection Performance "
                                         "Dashboard")


# ---------------------------------------------------------------- 2 to 4: the authorities and the citations

SAME = None          # an authority the second pass left as it was
CITED = {
    # the fix round (2026-12-09): authorities that still named the medium (tests/test_authority_labels.py)
    "ca-sd-regional-board-ibwc-spills": (16,
        "San Diego Regional Water Quality Control Board (table of events USIBWC reported)",
        "San Diego Regional Water Quality Control Board (USIBWC Spill Events and Transboundary Flow Events from Mexico)",
        "San Diego Water Board: USIBWC Spill Events and Transboundary Flow Events from Mexico",
        "San Diego Regional Water Quality Control Board (table of events USIBWC reported) via San Diego Water Board: "
        "USIBWC Spill Events and Transboundary Flow Events from Mexico",
        "San Diego Regional Water Quality Control Board (USIBWC Spill Events and Transboundary Flow Events from Mexico)",
    ),
    "id-deq-cyanohab-risk-table": (20,
        "Idaho Department of Health and Welfare and Idaho Department of Environmental Quality (CyanoHAB Risk Data "
        "Table)",
        "Idaho Department of Health and Welfare and Idaho Department of Environmental Quality (CyanoHAB Risk Data)",
        "Idaho DEQ CyanoHAB Risk Data Table",
        "Idaho Department of Health and Welfare and Idaho Department of Environmental Quality (CyanoHAB Risk Data "
        "Table)",
        "Idaho Department of Health and Welfare and Idaho Department of Environmental Quality (CyanoHAB Risk Data)",
    ),
    "ma-somerville-cso-table": (33,
        "City of Somerville, CSO discharge table",
        "City of Somerville (CSO discharges)",
        "City of Somerville CSO discharge table",
        "City of Somerville, CSO discharge table",
        "City of Somerville (CSO discharges)",
    ),
    "nj-ccmua-cso-status": (0,
        "Camden County Municipal Utilities Authority, CSO Status page",
        "Camden County Municipal Utilities Authority (CSO Status, outfall 040A at 32nd Street)",
        "Camden County MUA 'CSO Status' page (outfall 040A, 32nd Street)",
        "Camden County Municipal Utilities Authority, CSO Status page via Camden County MUA 'CSO Status' page "
        "(outfall 040A, 32nd Street)",
        "Camden County Municipal Utilities Authority (CSO Status, outfall 040A at 32nd Street)",
    ),
    "pa-doh-habs": (55,
        "Pennsylvania Department of Health HAB dashboard",
        "Pennsylvania Department of Health (harmful algal blooms)",
        "Pennsylvania Department of Health Harmful Algal Bloom Dashboard",
        "Pennsylvania Department of Health HAB dashboard",
        "Pennsylvania Department of Health (harmful algal blooms)",
    ),
    # the second pass
    "ar-deq-hab-advisories": (53,
        "Arkansas Division of Environmental Quality (harmful algal bloom advisories)",
        SAME,
        "Arkansas DEQ harmful algal bloom advisories (current table and archive)",
        "Arkansas Division of Environmental Quality via Arkansas DEQ harmful algal bloom advisories (current "
        "table and archive)",
        "Arkansas Division of Environmental Quality (harmful algal bloom advisories)",
    ),
    "co-cdphe-toxic-algae": (21,
        "Colorado Department of Public Health and Environment (toxic algae status sheet)",
        "Colorado Department of Public Health and Environment (toxic algae conditions by water)",
        "Colorado Department of Public Health and Environment toxic algae status",
        "Colorado Department of Public Health and Environment (toxic algae status sheet)",
        "Colorado Department of Public Health and Environment (toxic algae conditions by water)",
    ),
    "il-mwrd-lake-michigan-reversals": (57,
        "Metropolitan Water Reclamation District of Greater Chicago (Reversals to Lake Michigan table)",
        "Metropolitan Water Reclamation District of Greater Chicago (Reversals to Lake Michigan)",
        "MWRD Lake Michigan reversals table (1985 to present)",
        "Metropolitan Water Reclamation District of Greater Chicago via MWRD Lake Michigan reversals table (1985 "
        "to present)",
        "Metropolitan Water Reclamation District of Greater Chicago (Reversals to Lake Michigan)",
    ),
    "ms-jxn-sewer-quarterly": (1535,
        "JXN Water, quarterly sewer report to the court under the Stipulated Order on the Sewer System (Appendix "
        "A, SSO tables)",
        "JXN Water (City of Jackson), quarterly sewer report to the court under the Stipulated Order on the Sewer"
        " System (Appendix A, SSO tables)",
        "JXN Water (City of Jackson), quarterly sewer reports to the court: SSO and bypass tables",
        "JXN Water, quarterly sewer report to the court under the Stipulated Order on the Sewer System (Appendix "
        "A, SSO tables) via JXN Water (City of Jackson), quarterly sewer reports to the court: SSO and bypass "
        "tables",
        "JXN Water (City of Jackson), quarterly sewer report to the court under the Stipulated Order on the Sewer"
        " System (Appendix A, SSO tables)",
    ),
    "ms-jxn-sewer-quarterly (bypass)": (7,
        "JXN Water, quarterly sewer report to the court under the Stipulated Order on the Sewer System (Appendix "
        "A, prohibited bypass tables)",
        "JXN Water (City of Jackson), quarterly sewer report to the court under the Stipulated Order on the Sewer"
        " System (Appendix A, prohibited bypass tables)",
        "JXN Water (City of Jackson), quarterly sewer reports to the court: SSO and bypass tables",
        "JXN Water, quarterly sewer report to the court under the Stipulated Order on the Sewer System (Appendix "
        "A, prohibited bypass tables) via JXN Water (City of Jackson), quarterly sewer reports to the court: SSO "
        "and bypass tables",
        "JXN Water (City of Jackson), quarterly sewer report to the court under the Stipulated Order on the Sewer"
        " System (Appendix A, prohibited bypass tables)",
    ),
    "nj-hab": (186,
        "NJDEP Harmful Algal Bloom Program (Division of Water Monitoring, Standards and Pesticide Control)",
        SAME,
        "New Jersey Department of Environmental Protection Harmful Algal Bloom Dashboard",
        "NJDEP Harmful Algal Bloom Program (Division of Water Monitoring, Standards and Pesticide Control) via "
        "New Jersey Department of Environmental Protection Harmful Algal Bloom Dashboard",
        "NJDEP Harmful Algal Bloom Program (Division of Water Monitoring, Standards and Pesticide Control)",
    ),
    "nv-state-parks-hab": (3,
        "Nevada Division of State Parks (HAB advisories)",
        SAME,
        "Nevada State Parks HAB advisory page",
        "Nevada Division of State Parks via Nevada State Parks HAB advisory page",
        "Nevada Division of State Parks (HAB advisories)",
    ),
    "oh-bowling-green-cso-events": (37,
        "City of Bowling Green, CSO events",
        SAME,
        "Bowling Green CSO Events yearly reporting table",
        "City of Bowling Green, CSO events via Bowling Green CSO Events yearly reporting table",
        "City of Bowling Green, CSO events",
    ),
    "pa-erie-beaches": (314,
        "Erie County Department of Health beach monitoring",
        "Erie County Department of Health (beach and harmful algal bloom advisory map)",
        "Erie County Department of Health beach and harmful algal bloom advisory map",
        "Erie County Department of Health beach monitoring via Erie County Department of Health beach and harmful"
        " algal bloom advisory map",
        "Erie County Department of Health (beach and harmful algal bloom advisory map)",
    ),
    "ri-dem-cyano": (25,
        "Rhode Island Department of Environmental Management and Department of Health (cyanobacteria advisories "
        "dashboard)",
        "Rhode Island Department of Environmental Management and Department of Health (cyanobacteria advisories)",
        "Rhode Island Department of Environmental Management and Department of Health cyanobacteria advisories "
        "dashboard",
        "Rhode Island Department of Environmental Management and Department of Health (cyanobacteria advisories "
        "dashboard)",
        "Rhode Island Department of Environmental Management and Department of Health (cyanobacteria advisories)",
    ),
    "ri-ridem-shellfish-closure-page": (11,
        "Rhode Island Department of Environmental Management (DEM), Office of Water Resources shellfish program",
        SAME,
        "RIDEM Pollution-Related Conditional Area and Emergency Shellfish Closures (status table)",
        "Rhode Island Department of Environmental Management (DEM), Office of Water Resources shellfish program "
        "via RIDEM Pollution-Related Conditional Area and Emergency Shellfish Closures (status table)",
        "Rhode Island Department of Environmental Management (DEM), Office of Water Resources shellfish program "
        "via RIDEM Pollution-Related Conditional Area and Emergency Shellfish Closures",
    ),
    "sc-des-hab": (4,
        "South Carolina Department of Environmental Services, Harmful Algal Bloom Monitoring",
        SAME,
        "South Carolina DES Harmful Algal Bloom Monitoring: bloom delineations and the watches and advisories table",
        "South Carolina Department of Environmental Services, Harmful Algal Bloom Monitoring via South Carolina "
        "DES Harmful Algal Bloom Monitoring: bloom delineations and the watches and advisories table",
        "South Carolina Department of Environmental Services, Harmful Algal Bloom Monitoring",
    ),
    "tn-tdec-hab-advisory-status": (33,
        "Tennessee Department of Environment and Conservation (HAB Advisory Status)",
        SAME,
        "Tennessee Department of Environment and Conservation HAB Advisory Status (Tennessee HAB Dashboard)",
        "Tennessee Department of Environment and Conservation via Tennessee Department of Environment and "
        "Conservation HAB Advisory Status (Tennessee HAB Dashboard)",
        "Tennessee Department of Environment and Conservation (HAB Advisory Status)",
    ),
    "tx-dshs-shellfish-harvest-status": (4,
        "Texas Department of State Health Services (DSHS), Seafood and Aquatic Life Group",
        SAME,
        "Texas DSHS Status of Shellfish Harvesting Areas (status table)",
        "Texas Department of State Health Services, Seafood and Aquatic Life Group via Texas DSHS Status of "
        "Shellfish Harvesting Areas (status table)",
        "Texas Department of State Health Services, Seafood and Aquatic Life Group via Texas DSHS Status of "
        "Shellfish Harvesting Areas",
    ),
    "vt-dec": (776,
        "Rutland (incident report on the VT DEC Sewage Overflows page; reviewed by DEC)",
        "Rutland (incident report filed with VT DEC; reviewed by DEC)",
        "VT DEC Public Alerts (untreated discharge alerts) on the Sewage Overflows report page",
        "Rutland (incident report on the VT DEC Sewage Overflows page; reviewed by DEC) via VT DEC Public Alerts "
        "(untreated discharge alerts) on the Sewage Overflows report page",
        "Rutland (incident report filed with VT DEC; reviewed by DEC) via VT DEC Public Alerts (untreated discharge "
        "alerts)",
    ),
    "vt-dec (alert)": (278,
        "Rutland (operator public alert on the VT DEC Sewage Overflows page; not yet reviewed by DEC)",
        "Rutland (operator public alert filed with VT DEC; not yet reviewed by DEC)",
        "VT DEC Public Alerts (untreated discharge alerts) on the Sewage Overflows report page",
        "Rutland (operator public alert on the VT DEC Sewage Overflows page; not yet reviewed by DEC) via VT DEC "
        "Public Alerts (untreated discharge alerts) on the Sewage Overflows report page",
        "Rutland (operator public alert filed with VT DEC; not yet reviewed by DEC) via VT DEC Public Alerts "
        "(untreated discharge alerts)",
    ),
    "wa-ecology-sewage-spills": (92,
        "Washington State Department of Ecology (sewage spill list, RCW 90.48.636)",
        SAME,
        "Washington Ecology Sewage Spills list (RCW 90.48.636 public website)",
        "Washington State Department of Ecology via Washington Ecology Sewage Spills list (RCW 90.48.636 public "
        "website)",
        "Washington State Department of Ecology (sewage spill list, RCW 90.48.636)",
    ),
    "wv-echo-dmr-cso": (17,
        "EPA ECHO discharge monitoring reports (the operator's own monthly report to West Virginia DEP; published"
        " weeks after the month)",
        "EPA ECHO discharge monitoring reports (the operator's own monthly report of flow at combined sewer "
        "outlets, filed with the West Virginia Department of Environmental Protection; published weeks after the "
        "month)",
        "EPA ECHO discharge monitoring reports: monthly reports to the West Virginia Department of Environmental "
        "Protection",
        "EPA ECHO discharge monitoring reports (the operator's own monthly report to West Virginia DEP; published"
        " weeks after the month)",
        "EPA ECHO discharge monitoring reports (the operator's own monthly report of flow at combined sewer "
        "outlets, filed with the West Virginia Department of Environmental Protection; published weeks after the "
        "month)",
    ),
}
# feed -> (its records with that authority on the export of 2026-12-09 08:57Z, the authority before (public_text),
# after (SAME: unchanged), the feed's label before, its citation before, after). One authority per feed, the one most of
# its records carry; Jackson's bypass reports apart. vt-dec and the two shellfish feeds keep the via clause they had,
# their names shorter: the agency the authority names is in the name as it was before (initials or the agency's own
# list), as RIDOH's was left in the first pass.
FIRST_ROW = {"vt-dec": "vt-dec-sewage-overflow-public-alerts"}
# the feeds whose name and authority changed again after this pass (SUPERSEDED): held to this pass's label (RENAMED's
# after) and authority (CITED's), what the ingester writes now pinned by the later test
CITED_SUPERSEDED = {"vt-dec", "vt-dec (alert)"}

# the authorities the ingesters write now (Vermont's, which name each record's facility, are read from its records:
# VT_AUTHORITY)
AUTHORITY = {
    "ca-sd-regional-board-ibwc-spills": ca_sd_tijuana_table.AUTHORITY,
    "id-deq-cyanohab-risk-table": id_deq_cyanohab.AUTHORITY,
    "il-mwrd-lake-michigan-reversals": il_mwrd_lake_reversals.AUTHORITY,
    "ma-somerville-cso-table": ma_somerville_cso.CREDIT,
    "nj-ccmua-cso-status": nj_ccmua.AUTHORITY,
    "pa-doh-habs": pa_habs_beaches.HAB_AUTHORITY,
    "co-cdphe-toxic-algae": co_cdphe_toxic_algae.AUTHORITY,
    "wv-echo-dmr-cso": wv_echo_cso_monthly.AUTHORITY,
    "pa-erie-beaches": pa_habs_beaches.BEACH_AUTHORITY,
    "ms-jxn-sewer-quarterly": ms_jxn_sewer_quarterly.AUTHORITY,
    "ri-dem-cyano": ri_dem_cyano.AUTHORITY,
    "ms-jxn-sewer-quarterly (bypass)": ms_jxn_sewer_quarterly.AUTHORITY.replace("SSO tables",
                                                                                "prohibited bypass tables"),
}


def _feed(key: str) -> str:
    return key.split(" (")[0]


def _vt_authority() -> dict[str, str]:
    """Rutland's reviewed incident report and its operator public alert, as the Vermont reader writes them."""
    recs = vt_records()
    return {key: recs[kind]["authority"].replace("Sample WWTF", "Rutland")
            for key, kind in (("vt-dec", "reviewed"), ("vt-dec (alert)", "alert"))}


def test_the_authorities_the_ingesters_write():
    written = {**AUTHORITY, **{k: v for k, v in _vt_authority().items() if k not in CITED_SUPERSEDED}}
    assert {k: CSV.public_text(v) for k, v in written.items()} == {k: CITED[k][2] for k in written}
    assert {k for k, v in CITED.items() if v[2] is not SAME} == set(written) | CITED_SUPERSEDED
    assert {k: CSV.public_text(v) for k, v in _vt_authority().items()} != {k: CITED[k][2] for k in CITED_SUPERSEDED}


def test_the_label_before_is_the_name_main_had(registry):
    for key, (n, who_b, who_a, label_b, before, after) in CITED.items():
        rid = FIRST_ROW.get(_feed(key), _feed(key))
        name = AT_MAIN["rows"][rid]["name"] if rid in AT_MAIN["rows"] else registry[rid]["name"]
        shown = CSV._ASIDE.sub(lambda m: "" if len(m.group(1).split()) > 4 else m.group(0), CSV.public_text(name))
        assert shown.strip() == label_b, key


@pytest.mark.parametrize("key", sorted(CITED))
def test_each_citation_names_the_source_once(registry, key):
    n, who_b, who_a, label_b, before, after = CITED[key]
    who_a = who_b if who_a is SAME else who_a
    named = RENAMED[FIRST_ROW[_feed(key)]][0] if key in CITED_SUPERSEDED else label(registry, _feed(key))
    assert cited_who(who_b, label_b) == before
    assert cited_who(who_a, named) == after
    if " via " not in after:
        assert after == who_a and says_every_word(named, who_a)       # the authority says the whole name
    else:
        # the via clause it had, the name shorter (an aside of the authority the name says is left out, as before)
        assert after.endswith(f" via {named}") and len(after) < len(before)
    golden = {(c["authority"], c["name"]): c["cited"] for c in GOLDEN["cases"]}
    assert golden.get((who_b, label_b)) == before and golden.get((who_a, named)) == after


def test_west_virginias_name_carries_its_subject_and_is_cited_once(registry):
    named = label(registry, "wv-echo-dmr-cso")
    who = CSV.public_text(wv_echo_cso_monthly.AUTHORITY)
    assert "monthly flow at combined sewer outlets" in named and "flow at combined sewer outlets" in who
    assert wv_echo_cso_monthly.PARAM == "50050" and cited_who(who, named) == who
    # its siblings name their figures the same way: "monthly combined sewer overflow figures filed with ..."
    assert named.startswith("EPA ECHO discharge monitoring reports: monthly ")


def test_colorado_is_named_for_what_its_sheet_holds(registry):
    who = CSV.public_text(co_cdphe_toxic_algae.AUTHORITY)
    assert "sheet" not in who and "sheet" not in registry["co-cdphe-toxic-algae"]["name"]
    assert cited_who(who, label(registry, "co-cdphe-toxic-algae")) == who
    assert co_cdphe_toxic_algae.COLUMNS[1] == "Condition Category"       # the condition of each water it lists


# ---------------------------------------------------------------- 5: the notice channels

# How the site shows a channel (site/src/components/NoticeChannels.astro and pages/discharger/[id].astro, read at site
# main of 2026-12-09): the "Operator or agency" column prints its name (publicText), the "Channel" column the site's
# own label of its kind (CHANNEL_KIND: "Data feed" for every feed-kind channel), and "What we find" its health wording,
# which names it by its noun ("<noun> unchanged since ...", "<noun> not read"; ingest/notification_pages.noun_of). 118
# channels had the noun "Data feed" and 13 a name, noun or link text saying "layer". Each now has a name that says whose
# (the operator, or the agency with its product in one parenthesis, as the register writes agency channels) and a noun
# that says what; EPA's overflow channels in every state share one name. An operator's channel keeps the operator's
# name (it links to the operator's page) and names the product in its noun. No channel makes records from its name
# here: each is read by its feed (feed_ingested) or watched with records off.

def _register() -> list[dict]:
    from ingest import notification_pages as NP
    return NP.load_register()["channels"]


EPA_OVERFLOW = ("U.S. Environmental Protection Agency (ECHO Sewer Overflow and Bypass Event reports)",
                "Sewer Overflow and Bypass Event reports")
CHANNELS = {
    # whose only before
    "ct-deep-performance-dashboard": ("Connecticut DEEP (Performance Dashboard)", "Performance Dashboard"),
    "ga-epd-sewage-spills-report": (
        "Georgia Environmental Protection Division (Municipal Sewage Spills Reported to EPD)",
        "Municipal Sewage Spills Reported to EPD"),
    "ma-massdep-sewage-notification-portal": ("MassDEP (sewage notification portal)", "Sewage notification portal"),
    "ny-dec-sprtk-workbook": ("NYS DEC (Sewage Pollution Right to Know reports)",
                              "Sewage Pollution Right to Know reports"),
    "ri-ridoh-beach-feed": ("Rhode Island Department of Health (Beach Advisories)", "Beach advisories"),
    "va-deq-prep": ("Virginia DEQ (Pollution Response Program reports)", "Pollution Response Program reports"),
    # a layer before
    "ks-kdhe-hab-status": ("Kansas Department of Health and Environment (harmful algal bloom status map)",
                           "Harmful algal bloom status map"),
    "wi-dnr-beach-layer": ("Wisconsin Department of Natural Resources (beach monitoring map)", "Beach monitoring map"),
    "wy-deq-hcb-history-layer": ("Wyoming DEQ (past harmful cyanobacteria bloom advisories map)",
                                 "Past harmful cyanobacteria bloom advisories map"),
    "co-cdphe-toxic-algae-sheet": ("Colorado Department of Public Health and Environment (toxic algae conditions by "
                                   "water)", "Toxic algae conditions by water"),
    # an operator's channel: its name, the product in the noun
    "de-city-of-dover-dnrec-releases": ("City of Dover Public Works (collection system)", "DNREC Recent Releases list"),
    "ms-jackson-jxn-quarterly-reports": ("City of Jackson (sewer system run by JXN Water)",
                                         "JXN Water quarterly sewer reports to the court"),
    "ak-epa-echo-overflow-events": EPA_OVERFLOW,
    "ga-epa-echo-cso-dmr-file": ("U.S. Environmental Protection Agency (discharge monitoring reports)",
                                 "Discharge monitoring reports"),
}


def test_the_channels_pinned_here_say_whose_and_what():
    rows = {r["id"]: r for r in _register()}
    assert {i: (rows[i]["name"], rows[i].get("noun")) for i in CHANNELS} == CHANNELS


def test_no_channel_is_named_a_data_feed_or_a_layer():
    rows = _register()
    assert [r["id"] for r in rows if r.get("noun") == "Data feed"] == []
    layer = re.compile(r"\blayers?\b", re.I)
    assert [r["id"] for r in rows if any(layer.search(r.get(k) or "") for k in ("name", "noun", "link_text"))] == []
    # nor do the scripts that write the register's rows
    scripts = sorted((ROOT / "scripts").glob("add_*_register_rows.py"))
    assert len(scripts) > 30 and [p.name for p in scripts if "Data feed" in p.read_text()] == []


def test_every_epa_overflow_channel_has_one_name():
    rows = [r for r in _register() if r["id"].endswith("-epa-echo-overflow-events")]
    assert len(rows) >= 40
    named = {(r["name"], r.get("noun")) for r in rows if r["id"] != "pr-epa-echo-overflow-events"}
    assert named == {EPA_OVERFLOW}
    pr = next(r for r in rows if r["id"] == "pr-epa-echo-overflow-events")
    assert pr["name"] == EPA_OVERFLOW[0][:-1] + ", Puerto Rico permits)" and pr["noun"] == EPA_OVERFLOW[1]


def test_an_agency_channel_names_its_product_and_an_operators_keeps_its_name():
    """An agency's channel this pass named says what in its name (one parenthesis or a colon); an operator's channel
    is an operator's of data/dischargers.json and its noun says what."""
    dis = {d["id"]: d for d in json.loads((ROOT / "data" / "dischargers.json").read_text())}
    feeds = [r for r in _register() if r.get("unmonitored_reason") == "feed_ingested" and r["channel_kind"] == "feed"
             and r.get("noun") is not None]
    assert len(feeds) > 100
    for r in feeds:
        if r.get("operator_id"):
            assert r["operator_id"] in dis and r["noun"] not in ("Data feed", "Notification page"), r["id"]
        elif r["id"] in CHANNELS or r["id"].endswith("-epa-echo-overflow-events"):
            assert re.search(r"\(.+\)$|: ", r["name"]), r["id"]
