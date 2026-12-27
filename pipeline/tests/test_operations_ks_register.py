"""The reader of the Kansas Department of Health and Environment's livestock permit notices in the Kansas Register
(operations/ks_sos_register_kdhe_livestock.py), on invented notices in the Register's own forms: the policy library's
JSON, a notice's accessible HTML and its Word file, an archive issue's text, and BLM's section layer. Every name,
permit number, legal description and address is invented (counties' real names, and points inside them); expected
mappings are written out here, never read from the reader's own tables.

Run from pipeline/: python -m pytest tests/test_operations_ks_register.py -q
"""
from __future__ import annotations

import io
import json
import zipfile
from collections import Counter
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from operations import base, ks_sos_register_kdhe_livestock as KS
from operations.schema import check_operation

ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-29T07:41:00Z"
API = "https://rules.ks.gov/api/policy-library-public/collections/29b1a920-facc-44b1-89b2-a5ef675bf1bc"
DOCS = "https://rules.ks.gov/policy-library-documents/"
PLSS = "https://gis.blm.gov/arcgis/rest/services/Cadastral/BLM_Natl_PLSS_CadNSDI/MapServer/2/query"
# values the notices carry that no record may hold: applicants, contacts, owners, mailing addresses and towns
NEVER = ("Example Person", "Example Contact", "Example Owner LLC", "100 Example Road", "PO Box 900", "Exampleton",
         "Sampleville", "66999", "Example Applicant Inc", "Other Person", "200 Sample Lane", "Owner Person",
         "300 Owner Road", "Example Archive Person", "400 Archive Road", "Archivetown")


def uid(n: int) -> str:
    return f"00000000-0000-4000-8000-{n:012d}"


def sha(n: int) -> str:
    return f"{n:064x}"


@pytest.fixture(autouse=True)
def _direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def response(url: str, body: bytes, status: int = 200, headers: dict | None = None) -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, body, True
    r.headers = CaseInsensitiveDict(headers or {"Content-Type": "application/json"})
    return r


# ------------------------------------------------------------------ invented notices

def html_notice(entries: str, other: bool = True) -> bytes:
    """A notice in the Register's accessible HTML: the preamble, a KS-AG notice with the given rows, a KS-Q notice
    (an industrial permit: never read) and the closing paragraph."""
    q = ('<p class="kdhe-water-notice-heading">Public Notice No. KS-Q-26-901</p>'
         '<table class="kdhe-water-notice-table"><tbody><tr><th>Name and Address of Applicant</th>'
         '<th>Receiving Stream</th><th>Type of Discharge</th></tr><tr><td>Example Quarry<br>PO Box 900<br>'
         'Exampleton, KS 66999</td><td>Example Creek</td><td>Process Wastewater</td></tr><tr><td colspan="3">'
         'Kansas Permit No. I-EX01-PO01<br>Federal Permit No. KS0999901</td></tr></tbody></table>') if other else ""
    return ('<html><head><title>Kansas Register</title><style>p { margin: 0 }</style></head><body>'
            '<p class="register-issue">Kansas Register Volume 45 - Issue 51 - December 17, 2026</p>'
            '<p>State of Kansas</p><p>Department of Health and Environment</p>'
            '<p>Notice of Proposed Kansas/Federal Water Pollution Control Permits and Applications</p>'
            '<p class="kdhe-water-notice-heading">Public Notice No. KS-AG-26-901/903</p>'
            '<p class="notice-heading-center">Pending Permits for Confined Feeding Facilities</p>'
            f'{entries}{q}'
            '<p class="kdhe-water-notice-divider">Anyone wishing to comment on or object to the draft documents must '
            'submit their comments in writing. Please refer to Kansas Permit No. A-EXAM-B999 for an example.</p>'
            '</body></html>').encode()


HEADER = ('<tr><th>Name and Address of Applicant</th><th>Legal Description</th><th>Receiving Water</th></tr>')


def row3(applicant: str, legal: str, water: str, permit: str, action: str) -> str:
    return (f'<table class="kdhe-water-notice-table"><tbody>{HEADER}<tr><td>{applicant}</td><td>{legal}</td>'
            f'<td>{water}</td></tr><tr><td colspan="3">{permit}</td></tr><tr><td colspan="3">{action}</td></tr>'
            '</tbody></table>')


ENTRY_DAIRY = row3("Example Dairy<br>Example Person<br>100 Example Road<br>Exampleton, KS 66999",
                   "NW/4 of Section 05<br>T16S, R13E<br>Lyon County", "Marais des Cygnes River Basin",
                   "Kansas Permit No. A-EXLY-M901",
                   "The proposed action is to reissue an existing State permit for an existing facility for 80 head "
                   "(112 animal units) of mature dairy cows, 30 head (15 animal units) of cattle weighing 700 pounds or "
                   "less, and 30 head (30 animal units) of cattle weighing more than 700 pounds for a total of 157 "
                   "animal units. This facility has an approved Waste Management Plan on file with KDHE.")
ENTRY_ONE_NAME = row3("Example Applicant Inc<br>PO Box 900<br>Sampleville, KS 66999",
                      "S/2 of Section 12 &amp; N/2 of Section 13<br>T24S, R30W<br>Finney County",
                      "Upper Arkansas River Basin",
                      "Kansas Permit No. A-EXFI-C902<br>Federal Permit No. KS0999902",
                      "The proposed action is to reissue an existing NPDES permit for an existing facility for 9,999 "
                      "head (9,999 animal units) of cattle weighing more than 700 pounds.")
ENTRY_PERSON_FIRST = row3("Other Person<br>Example Hog Farms, LLC<br>200 Sample Lane<br>Sampleville, KS 66999",
                          "SE/4 of Section 10<br>T24S, R05W<br>Reno County", "Lower Arkansas River Basin",
                          "Kansas Permit No. A&#8211;EXRN-H903",
                          "The proposed action is to modify and reissue the existing State/NPDES permit for 1,200 head "
                          "(480 animal units) of swine weighing more than 55 pounds.")
# the swine application form: the owner of the property beside the applicant, never read
OWNER = ('<table class="kdhe-water-notice-table"><tbody><tr><th>Name and Address<br>of Applicant</th>'
         '<th>Owner of Property Where<br>Facility Will Be Located</th></tr>'
         '<tr><td>Example Sow Site<br>Example Contact<br>100 Example Road<br>Exampleton, KS 66999</td>'
         '<td>Example Owner LLC<br>300 Owner Road<br>Exampleton, KS 66999</td></tr>'
         '<tr><th>Legal Description</th><th>Receiving Water</th></tr>'
         '<tr><td>NE/4 of Section 19<br>T01S, R21W<br>Norton County</td><td>Upper Republican River Basin</td></tr>'
         '<tr><td colspan="3">Kansas Permit No. A-EXNT-S904<br>Federal Permit No. KS-0999904</td></tr>'
         '<tr><td colspan="3">This is notification KDHE has received a complete permit application for the operation '
         'of a swine waste management facility capable of housing 2,400 head (960 animal units) of swine weighing '
         'greater than 55 pounds each.</td></tr></tbody></table>')
# a permit line inside a second entry's paragraph, and a permit line with no cells before it
SECOND = row3("Example Feedyard<br>Example Person<br>100 Example Road<br>Exampleton, KS 66999",
              "NE/4 of Section 01<br>T13S, R01E<br>Dickinson County", "Smoky Hill River Basin",
              "Kansas Permit No. A-EXDK-B905 Kansas Permit No. A-EXDK-B906",
              "This is a renewal permit for an existing facility for 500 head (500 animal units) of cattle.")


def word_notice() -> bytes:
    """A notice as a Word file (word/document.xml): paragraphs and a table split by page furniture."""
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

    def p(*lines):
        runs = "<w:r><w:br/></w:r>".join(f"<w:r><w:t xml:space=\"preserve\">{x}</w:t></w:r>" for x in lines)
        return f"<w:p>{runs}</w:p>"

    def tc(*lines):
        return "<w:tc>" + "".join(p(x) for x in lines) + "</w:tc>"

    def tr(*cells):
        return "<w:tr>" + "".join(cells) + "</w:tr>"
    body = (p("﻿Public Notice No. KS-AG-26-911") + p("Pending Permits for Confined Feeding Facilities")
            + "<w:tbl>" + tr(tc("Name and Address of Applicant"), tc("Legal Description"), tc("Receiving Water"))
            + tr(tc("Example Turkey Barns", "Example Person", "100 Example Road", "Exampleton, KS 66999"),
                 tc("SW/4 of Section 04", "T35S, R11W", "Barber County"), tc("Lower Arkansas River Basin")) + "</w:tbl>"
            + p("Volume 45 - Issue 42 - October 15, 2026") + p("Kansas Register")
            + "<w:tbl>" + tr(tc("Kansas Permit No. A-EXBA-T911"))
            + tr(tc("The proposed action is to issue a new state permit for 30,000 head (540 animal units) of "
                    "turkeys.")) + "</w:tbl>"
            + p("Persons wishing to comment on the draft documents must submit their comments in writing."))
    doc = f'<?xml version="1.0" encoding="UTF-8"?><w:document {W}><w:body>{body}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", doc)
    return buf.getvalue()


ARCHIVE_TEXT = """Kansas Register
Notice Concerning Kansas/Federal Water
Pollution Control Permits and Applications
Public Notice No. KS-AG-20-021/023
Pending Permits for Confined Feeding Facilities
Name and Address
of Applicant
Legal
Description
Receiving
Water
Example Archive Farm
Example Archive Person
400 Archive Road
Archivetown, KS
    66999
NW/4 of Section 19,
T01S, R21W, Norton
County
Upper Republican
River Basin
Kansas Permit No. A-EXNT-B921
Federal Permit No. KS0999921
This is a new permit for a confined feeding beef cattle facility for a
capacity of 990 head (990 animal units) of cattle weighing more than
700 pounds.
(continued)
/H17015 Kansas Secretary of State 2020 Vol. 39, No. 6, February 6, 2020
Notices 169Kansas Register
Name and Address
of Applicant
Legal
Description
Receiving
Water
Example Archive Person
400 Archive Road
Archivetown, KS 66999
SE/4 of Section 05 & NW/4 of Section 08,
T24S, R05W, Reno
County
Lower Arkansas
River Basin
Kansas Permit No. A-EXRN-H922
This permit is being reissued with modifications to change the maxi-
mum permitted capacity of the operation to 2,000 head (800 animal
units) of swine weighing more than 55 pounds.
Name and Address
of Applicant
Legal
Description
Receiving
Water
Kansas Permit No. A-EXRN-H923
Persons wishing to comment on the draft documents and/or permit applications must submit their comments.
Public Notice No.: KS-Q-20-017/020
Name and Address
of Applicant
Receiving Stream Type of Discharge
Exampleton, City of
PO Box 900
Exampleton, KS 66999
Kansas Permit No. M-EX15-OO01
"""


# ------------------------------------------------------------------ an invented Register

class Register:
    """The policy library's answers for an invented Register: the collection, one volume from 2021 with the issues
    given, the archive folder with Volume 39 - 2020 (one issue) and Volume 19 - 2000 (never to be listed), each issue's
    sections and Notices, the policies and their documents, and BLM's section layer."""

    def __init__(self, issues=None, archive_text=ARCHIVE_TEXT, plss=None):
        # issues: [(number, name, [(policy n, department, title, kind, body)])]
        self.issues = issues if issues is not None else [
            (1, "Issue 51 - December 17, 2026", [(11, KS.DEPARTMENT, "Notice of Proposed Kansas/Federal Water "
                                                 "Pollution Control Permits and Applications", "html",
                                                 html_notice(ENTRY_DAIRY + ENTRY_ONE_NAME + ENTRY_PERSON_FIRST
                                                             + OWNER + SECOND)),
                                                (12, "Kansas Department of Administration", "Notice to Bidders",
                                                 "html", b"<p>never read</p>")]),
            (2, "Issue 42 - October 15, 2026", [(21, KS.DEPARTMENT, "Notice of Proposed Kansas/Federal Water Pollution "
                                                "Control Permits and Applications", "word", word_notice())]),
        ]
        self.archive_text = archive_text
        self.plss = plss if plss is not None else {}
        self.calls = []

    def answer(self, url):
        self.calls.append(url)
        if url == f"{API}/sections":
            return {"childSections": [{"name": "Volume 45 - 2026", "uuid": uid(9001)},
                                      {"name": "Volume 39 - 2020", "uuid": uid(9002)},
                                      {"name": KS.ARCHIVE, "uuid": uid(9003)}], "childPolicies": []}
        if url == f"{API}/sections/{uid(9002)}":        # a volume before 2021 in the collection itself: not listed
            raise AssertionError("a collection volume before 2021 was listed")
        if url == f"{API}/sections/{uid(9001)}":
            return {"childSections": [{"name": name, "uuid": uid(100 + n)} for n, name, _ in self.issues],
                    "childPolicies": []}
        for n, name, pols in self.issues:
            if url == f"{API}/sections/{uid(100 + n)}":
                return {"childSections": [{"name": "Notices", "uuid": uid(200 + n)},
                                          {"name": "Regulations", "uuid": uid(300 + n)}], "childPolicies": []}
            if url == f"{API}/sections/{uid(200 + n)}":
                return {"childSections": [], "childPolicies": [
                    {"name": title, "uuid": uid(400 + p), "policyFields": [{"key": "department", "value": dept}]}
                    for p, dept, title, _k, _b in pols]}
            for p, dept, title, kind, body in pols:
                if url == f"{API}/policies/{uid(400 + p)}":
                    ver = {"previewDocument": {"contentType": KS.PDF_TYPE, "contentHashSha256": sha(700 + p)}}
                    if kind == "html":
                        ver["accessibleHtmlDocument"] = {"contentType": KS.HTML_TYPE, "contentHashSha256": sha(p)}
                    else:
                        ver["originalDocument"] = {"contentType": KS.WORD_TYPE, "contentHashSha256": sha(p)}
                    return {"policy": {"name": title, "policyVersions": [ver]}}
                if url in (f"{DOCS}{KS.HTML_TYPE}/{sha(p)}", f"{DOCS}{KS.WORD_TYPE}/{sha(p)}"):
                    return body
        if url == f"{API}/sections/{uid(9003)}":
            return {"childSections": [{"name": "Volume 39 - 2020", "uuid": uid(9100)},
                                      {"name": "Volume 19 - 2000", "uuid": uid(9101)}], "childPolicies": []}
        if url == f"{API}/sections/{uid(9101)}":
            raise AssertionError("an archive volume before 2001 was listed")
        if url == f"{API}/sections/{uid(9100)}":
            return {"childSections": [], "childPolicies": [
                {"name": "Volume 39 Index", "uuid": uid(9200)},
                {"name": "Issue 6 - February 6, 2020 - Pages 157-180", "uuid": uid(9201)}]}
        if url == f"{API}/policies/{uid(9201)}":
            return {"policy": {"name": "Issue 6", "policyVersions": [
                {"originalDocument": {"contentType": KS.PDF_TYPE, "contentHashSha256": sha(9201)}}]}}
        if url == f"{DOCS}{KS.PDF_TYPE}/{sha(9201)}":
            return b"%PDF-invented"
        if url.startswith(PLSS):
            q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
            assert q["outFields"] == "FRSTDIVID" and q["outSR"] == "4326" and q["returnGeometry"] == "true"
            asked = [x.strip("'") for x in q["where"][len("FRSTDIVID IN ("):-1].split(",")]
            feats = []
            for a in asked:
                for ring in self.plss.get(a, []):
                    feats.append({"attributes": {"FRSTDIVID": a}, "geometry": {"rings": [ring]}})
            return {"features": feats}
        raise AssertionError("an address the invented Register does not serve")

    def __call__(self, url, **kw):
        body = self.answer(url)
        return response(url, body if isinstance(body, bytes) else json.dumps(body).encode())


def square(lat, lon, d=0.0072):
    """A section's outline: a square of about a mile around (lat, lon), closed, as BLM's layer draws rings."""
    return [[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d], [lon - d, lat + d], [lon - d, lat - d]]


SECTIONS = {"KS060160S0130E0SN05": [square(38.40, -96.18)],           # Lyon County
            "KS060240S0050W0SN10": [square(37.95, -98.08)],           # Reno County
            "KS060010S0210W0SN19": [square(37.95, -98.08)],           # Norton County's section drawn in Reno: out
            "KS060350S0110W0SN04": [square(37.05, -98.50), square(37.06, -98.51)]}    # two features


@pytest.fixture
def archive_text(monkeypatch):
    def fake(body):
        assert body == b"%PDF-invented"
        return ARCHIVE_TEXT, False
    monkeypatch.setattr(KS, "pdf_text", fake)


def run(get, state: Path, at: str = AT) -> dict:
    c = base.Context(source_id=KS.SOURCE_ID, read_at=at, meter=base.Meter(base.request_cap(KS)), get=get,
                     sleep=lambda s: None)
    return base.run_source(KS, c, state)


def saved(state: Path) -> dict:
    return json.loads((state / f"{KS.SOURCE_ID}.json").read_text())


def by_key(doc: dict) -> dict:
    return {r["source_key"]: r for r in doc["operations"]}


# ------------------------------------------------------------------ the read

def test_the_first_read_makes_one_record_a_permit_from_the_notices(tmp_path, archive_text):
    reg = Register(plss=SECTIONS)
    state = tmp_path / "ops"
    e = run(reg, state)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    doc = saved(state)
    recs = by_key(doc)
    assert sorted(recs) == ["A-EXBA-T911", "A-EXDK-B905", "A-EXFI-C902", "A-EXLY-M901", "A-EXNT-B921",
                            "A-EXNT-S904", "A-EXRN-H903", "A-EXRN-H922"]
    for r in doc["operations"]:
        check_operation(r)
        assert r["status_as_written"] is None and r["norm"]["status"] == "not_stated"
        assert all("status_as_written" not in p for p in r["permits"])
        assert r["address_as_written"] is None and r["town_as_written"] is None
    text = json.dumps(doc)
    for v in NEVER:
        assert v not in text, v
    # entries: the KS-AG rows (9 "Kansas Permit No." lines: 6 in HTML, 1 in Word, 3 in the archive) read or left out;
    # the KS-Q notices' permits and the closing paragraph's number are never stated
    assert doc["stated_count"] == doc["rows_read"] == 10
    assert doc["dropped"] == {KS.EXTRA_PERMIT: 1, KS.NOT_AN_ENTRY: 1}


def test_a_record_keeps_the_entrys_fields_as_written(tmp_path, archive_text):
    state = tmp_path / "ops"
    run(Register(plss=SECTIONS), state)
    r = by_key(saved(state))["A-EXLY-M901"]
    assert r["name_as_written"] == "Example Dairy"
    assert r["county_as_written"] == "Lyon County"
    assert r["point_words"] == "NW/4 of Section 05 T16S, R13E"
    assert r["receiving_water_as_written"] == "Marais des Cygnes River Basin"
    assert r["permits"] == [{"number": "A-EXLY-M901",
                             "kind_as_written": "The proposed action is to reissue an existing State permit"}]
    assert r["dates_as_written"] == {"Publish Date": "2026-12-17"}
    assert r["animals_as_written"] == [
        {"label": "head", "kind": "mature dairy cows", "count": 80},
        {"label": "animal units", "kind": "mature dairy cows", "count": 112},
        {"label": "head", "kind": "cattle weighing 700 pounds or less", "count": 30},
        {"label": "animal units", "kind": "cattle weighing 700 pounds or less", "count": 15},
        {"label": "head", "kind": "cattle weighing more than 700 pounds", "count": 30},
        {"label": "animal units", "kind": "cattle weighing more than 700 pounds", "count": 30}]
    assert r["animal_units_as_written"] == 157
    # a state permit reissued by a notice of Dec. 17, 2026: ten years from the notice (K.S.A. 65-166a(b) since July 1,
    # 2025), with no margin
    assert r["norm"] == {"family": "cattle", "status": "not_stated", "class_as_listed": None, "term_basis": "notice",
                         "term_from": "2026-12-17", "term_years": 10, "term_end": "2036-12-17"}
    assert r["link_ids"] == {"ks_notice": "KS-AG-26-901/903"}
    assert r["record_url"] == f"{DOCS}text/html/{sha(11)}"
    assert (r["lat"], r["lon"], r["point_basis"]) == (38.4, -96.18, "section")


def test_names_come_only_from_a_facility_line_beside_the_applicant(tmp_path, archive_text):
    state = tmp_path / "ops"
    run(Register(plss=SECTIONS), state)
    recs = by_key(saved(state))
    assert recs["A-EXLY-M901"]["name_as_written"] == "Example Dairy"           # facility, then the applicant
    assert recs["A-EXFI-C902"]["name_as_written"] is None                      # the applicant alone
    assert recs["A-EXRN-H903"]["name_as_written"] == "Example Hog Farms, LLC"  # a person, then the operation
    assert recs["A-EXNT-S904"]["name_as_written"] == "Example Sow Site"        # the owner's cell never read
    assert recs["A-EXBA-T911"]["name_as_written"] == "Example Turkey Barns"
    assert recs["A-EXNT-B921"]["name_as_written"] is None                      # an archive entry: no name


@pytest.mark.parametrize("cell, name", [
    (["Example Dairy", "Example Person", "100 Example Road", "Exampleton, KS 66999"], "Example Dairy"),
    (["Example Person", "100 Example Road", "Exampleton, KS 66999"], None),
    (["Example Applicant Inc", "PO Box 900", "Exampleton, KS 66999"], None),
    (["Example Person", "Other Person", "100 Example Road", "Exampleton, KS 66999"], None),   # two persons
    (["Example Person", "Example Farms", "100 Example Road", "Exampleton, KS 66999"], "Example Farms"),
    (["Example Person", "c/o Example Farms", "100 Example Road", "Exampleton, KS 66999"], None),
    (["Example Person", "E. Example Creek Rd. and S. Example Rd.", "Exampleton, KS 66999"], None),
    (["Example Ranch, LLC", "Dr. Example Person", "PO Box 900", "Exampleton, KS 66999"], "Example Ranch, LLC"),
    (["Example Feeders - North Site", "Example Person", "Northwest corner of the intersection of Road 1 and Road 2",
      "Exampleton, KS 66999"], "Example Feeders - North Site"),
    (["Example Person #2", "Example Person", "100 Example Road", "Exampleton, KS 66999"], "Example Person #2"),
    (["Example Dairy", "Example Person", "Highway 36", "Exampleton, KS 66999"], "Example Dairy"),
    (["Example Dairy", "Example Person"], None),                               # no street and no town line
])
def test_a_name_is_read_only_beside_another_name_and_only_as_a_facility(cell, name):
    assert KS.name_of(cell)[0] == name


def test_the_federal_number_links_the_record_and_a_multi_section_description_gets_no_point(tmp_path, archive_text):
    state = tmp_path / "ops"
    e = run(Register(plss=SECTIONS), state)
    recs = by_key(saved(state))
    r = recs["A-EXFI-C902"]
    assert r["link_ids"]["npdes_permit"] == "KS0999902"
    assert r["permits"][0]["npdes_number_as_written"] == "KS0999902"
    assert (r["lat"], r["point_basis"]) == (None, "none")
    assert r["point_words"] == "S/2 of Section 12 & N/2 of Section 13 T24S, R30W"
    o = recs["A-EXNT-S904"]
    assert o["link_ids"]["npdes_permit"] == "KS0999904" and o["permits"][0]["npdes_number_as_written"] == "KS-0999904"
    assert o["permits"][0]["kind_as_written"] == "This is notification KDHE has received a complete permit application"
    notes = e["last_run"]["notes"]
    assert notes[KS.NO_SECTION] == 2                     # A-EXFI-C902 and the archive's A-EXRN-H922
    assert notes[KS.OUTSIDE] == 2                        # Norton's sections drawn in Reno (S904 and B921)
    assert notes[KS.SEVERAL_FEATURES] == 1               # A-EXBA-T911
    assert notes[KS.NO_FEATURE] == 1                     # A-EXDK-B905
    assert notes[KS.POINTS_KEPT] == 2                    # A-EXLY-M901 and A-EXRN-H903
    assert recs["A-EXRN-H903"]["permits"][0]["number"] == "A-EXRN-H903"     # the notice's dash read as a hyphen


def test_the_archive_entries_are_read_from_the_issue_text(tmp_path, archive_text):
    state = tmp_path / "ops"
    run(Register(plss=SECTIONS), state)
    recs = by_key(saved(state))
    a = recs["A-EXNT-B921"]
    assert a["point_words"] == "NW/4 of Section 19, T01S, R21W" and a["county_as_written"] == "Norton County"
    assert a["receiving_water_as_written"] == "Upper Republican River Basin"
    assert a["link_ids"] == {"ks_notice": "KS-AG-20-021/023", "npdes_permit": "KS0999921"}
    assert a["permits"][0]["kind_as_written"] == "This is a new permit"
    assert a["animal_units_as_written"] == 990 and a["dates_as_written"] == {"Publish Date": "2020-02-06"}
    assert a["record_url"] == f"{DOCS}application/pdf/{sha(9201)}"
    b = recs["A-EXRN-H922"]
    assert b["permits"][0]["kind_as_written"] == "This permit is being reissued with modifications"
    assert b["animals_as_written"][0] == {"label": "head", "kind": "swine weighing more than 55 pounds",
                                          "count": 2000}


def test_the_archive_text_furniture_zip_lines_and_other_notices():
    dropped = Counter()
    got, stated = KS.entries_in_text(ARCHIVE_TEXT, {"date": "2020-02-06", "issue": "x", "archive": True}, dropped)
    assert [e["permit"] for e in got] == ["A-EXNT-B921", "A-EXRN-H922"]
    assert stated == 3 and dropped == Counter({KS.NOT_AN_ENTRY: 1})
    assert all(e["name"] is None for e in got)


ARCHIVE_FORMS = """Public Notice No. KS-AG-15-031/033
Pending Permits for Confined Feeding Facilities
Name and Address
of Applicant
Legal
Description
Receiving
Water
Section 8 Farms
400 Archive Road
Archivetown, KS 66999
NE/4 of Section 08,
T05S, R10W,
Jewell County
Solomon River Basin
Kansas Permit No.: A-EXJW-B931 Federal Permit No.: KS0999931
This is a renewal permit for 300 head (300 animal units) of beef cattle that is adding a pond.
Name and Address
of Applicant
Owner of Property Where
Facility Will Be Located
Example Archive Person Example Owner LLC
400 Archive Road 300 Owner Road
Archivetown, KS 66999 Archivetown, KS 66999
SE/4 of Section 17, Solomon River Basin
T05S, R10W,
Jewell County
Kansas Permit No: A-EXJW-S932
This is an application for 1,200 head (480 animal units) of swine.
Name and Address
of Applicant
Legal
Description
Receiving
Water
Example Archive Person
400 Archive Road
SW/4 of Section 30
T26S, R40W
Hamilton County
Cimarron River
Basin
Kansas Permit No. A-EXHM-D933
This is a renewal permit for 100 head (140 animal units) of mature dairy cattle.
Name and Address
of Applicant
Legal
Description
Receiving
Water
Example Archive Person
SW/4 of Section 30
T26S, R40W
Cimarron River
Basin
Kansas Permit No. A-EXHM-D934
Persons wishing to comment on the draft documents must submit their comments.
"""


def test_the_archive_forms_of_2009_to_2018():
    dropped = Counter()
    got, stated = KS.entries_in_text(ARCHIVE_FORMS, {"date": "2015-02-26", "issue": "x", "archive": True}, dropped)
    e = {x["permit"]: x for x in got}
    assert sorted(e) == ["A-EXHM-D933", "A-EXJW-B931", "A-EXJW-S932"] and stated == 4
    assert dropped == Counter({KS.NOT_AN_ENTRY: 1})                # no county: not of the known form
    # "Kansas Permit No.:" and "Federal Permit No.:"; a name holding a legal word stays out of the description
    assert e["A-EXJW-B931"]["federal"] == "KS0999931" and e["A-EXJW-B931"]["words"] == "NE/4 of Section 08, T05S, R10W"
    assert e["A-EXJW-B931"]["animals"][0]["kind"] == "beef cattle"
    # the owner's cell set beside the applicant's, the basin beside the legal description
    assert (e["A-EXJW-S932"]["words"], e["A-EXJW-S932"]["water"]) == ("SE/4 of Section 17 T05S, R10W",
                                                                      "Solomon River Basin")
    # an entry whose town line the page left out
    assert (e["A-EXHM-D933"]["words"], e["A-EXHM-D933"]["county"]) == ("SW/4 of Section 30 T26S, R40W",
                                                                       "Hamilton County")
    for x in got:
        assert x["name"] is None
        assert not any(v in json.dumps(x) for v in ("Example Archive Person", "Example Owner LLC", "400 Archive Road",
                                                    "Archivetown", "Section 8 Farms"))


@pytest.mark.parametrize("line, permit", [
    ("Kansas Permit No. A-EXLY-M901", "A-EXLY-M901"), ("Kansas Permit No.: A-EXLY-M901", "A-EXLY-M901"),
    ("Kansas Permit No: A-EXLY-BA67", "A-EXLY-BA67"), ("Kansas Permit No. A-EXSG-M02", "A-EXSG-M02"),
    ("Kansas Permit No. A- EXMG-H010", "A-EXMG-H010"), ("Kansas Permit No. A\u2013EXRN-H903", "A-EXRN-H903"),
    ("Kansas Permit No. A-EXMS-2048", None), ("Kansas Permit No. EXPT-P004", None),
])
def test_a_permit_number_in_its_forms(line, permit):
    m = KS.PERMIT_LINE.search(line)
    got = KS.entry("KS-AG-20-001", [["Example Person"], ["NW/4 of Section 05 T16S, R13E Lyon County"], ["Example Basin"]],
                   line, "This is a renewal permit.", {"date": "2020-01-01", "issue": "x"})
    assert (got["permit"] if isinstance(got, dict) else None) == permit and (m is not None) == (permit is not None)


@pytest.mark.parametrize("line, stated", [
    ("Kansas Permit No. A-EXLY-M901", 1), ("Kansas Permit No. EXPT-P004", 1), ("Kansas Permit No. M-EX25-OO01", 0),
    ("Kansas Permit No. I-EX67-PO04 Federal Permit No. KS0999994", 0), ("Kansas Permit No.: M-EX37-OO02", 0),
])
def test_another_programs_permit_line_is_never_stated(line, stated):
    assert len(KS.PERMIT_WORDS.findall(line)) == stated


def test_a_notice_heading_broken_after_its_number_word_ends_the_livestock_notice():
    text = ARCHIVE_TEXT.replace("Public Notice No.: KS-Q-20-017/020", "Public Notice No.\nKS-Q-20-017/020")
    text = text.replace("Persons wishing to comment on the draft documents and/or permit applications must submit their "
                        "comments.\n", "")
    dropped = Counter()
    got, stated = KS.entries_in_text(text, {"date": "2020-02-06", "issue": "x", "archive": True}, dropped)
    assert [e["permit"] for e in got] == ["A-EXNT-B921", "A-EXRN-H922"] and stated == 3


def test_a_second_permit_number_in_an_archive_entry_is_stated_and_left_out():
    text = ARCHIVE_TEXT.replace("Kansas Permit No. A-EXNT-B921", "Kansas Permit No. A-EXNT-B921 and Kansas Permit No. "
                                                                 "A-EXNT-B929")
    dropped = Counter()
    got, stated = KS.entries_in_text(text, {"date": "2020-02-06", "issue": "x", "archive": True}, dropped)
    assert [e["permit"] for e in got] == ["A-EXNT-B921", "A-EXRN-H922"]
    assert stated == 4 and dropped == Counter({KS.NOT_AN_ENTRY: 1, KS.EXTRA_PERMIT: 1})


def test_the_word_notice_is_read_across_a_page_break():
    dropped = Counter()
    got, stated = KS.entries_in_blocks(KS.word_blocks(word_notice()), {"date": "2026-10-15", "issue": "x"}, dropped)
    assert stated == 1 and len(got) == 1 and not dropped
    e = got[0]
    assert (e["permit"], e["name"], e["county"], e["words"]) == ("A-EXBA-T911", "Example Turkey Barns",
                                                                 "Barber County", "SW/4 of Section 04 T35S, R11W")
    assert e["action"] == "The proposed action is to issue a new state permit"
    assert e["animals"] == [{"label": "head", "kind": "turkeys", "count": 30000},
                            {"label": "animal units", "kind": "turkeys", "count": 540}]


@pytest.mark.parametrize("name, day", [
    ("Issue 51 - December 17, 2026", "2026-12-17"),
    ("Issue 6 - February 6, 2020 - Pages 157-180", "2020-02-06"),
    ("Issue 21A - May 21, 1987 - Pages 907-914", "1987-05-21"),
    ("Issue 34 - August 20, 2015 - July 2015 Forfeitures", "2015-08-20"),
    ("Issue 35 - August 30, 2012 - Corporations Forfeited July 2012", "2012-08-30"),
    ("Volume 39 Index", None), ("Special Issue", None), ("Issue 5 - Smarch 3, 2020", None),
    ("Issue 5 - February 30, 2020", None),
])
def test_an_issues_date_is_read_from_its_name(name, day):
    d = KS.issue_date(name)
    assert (d.isoformat() if d else None) == day


@pytest.mark.parametrize("words, want", [
    ("NW/4 of Section 05 T16S, R13E", "KS060160S0130E0SN05"),
    ("NE/4 Sec. 29, T15S R28W", "KS060150S0280W0SN29"),
    ("NE/4 of Section 3, Township 10S, Range 11E", "KS060100S0110E0SN03"),
    ("All of Section 36 T35S, R43W", "KS060350S0430W0SN36"),
    ("SE/4 of Section 05 & NW/4 of Section 08 T24S, R05W", None),
    ("NW/4 of Section 04 T05S, R04W and SW/4 of Section 33 T04S, R04W", None),
    ("Parts of Sections 17 & 19 T22S, R13W", None),
    ("NW/4 of Section 37 T16S, R13E", None),
    ("NW/4 of Section 05 T36S, R13E", None),
    ("NW/4 of Section 05", None),
    (None, None),
])
def test_one_section_township_and_range_make_blms_section_id(words, want):
    assert KS.section_id(words) == want


@pytest.mark.parametrize("text, action", [
    ("The proposed action is to reissue an existing state permit for an existing facility.",
     "The proposed action is to reissue an existing state permit"),
    ("The proposed action is to approve an update to the Nutrient Management Plan (NMP) received for the facility.",
     "The proposed action is to approve an update to the Nutrient Management Plan (NMP) received"),
    ("This is an expansion of an existing facility to a maximum of 300 head of cattle.",
     "This is an expansion of an existing facility"),
    ("This permit is being reissued with modifications to change the capacity to 2,000 head.",
     "This permit is being reissued with modifications"),
    ("This is a renewal permit, with no change.", "This is a renewal permit"),
    ("", None),
])
def test_the_proposed_action_is_the_entrys_own_first_words(text, action):
    assert KS.action_of(text) == action


def test_one_kind_named_twice_reads_no_animals_and_is_counted():
    animals, units = KS.animals_of("an expansion from 700 head (700 animal units) of cattle to 1,500 head (1,500 "
                                   "animal units) of cattle")
    assert animals is None and units is None
    animals, units = KS.animals_of("12,396 head (4,958.4 animal units) of swine weighing more than 55 pounds and 9,256 "
                                   "head (925.6 animal units) of swine weighing 55 pounds or less, for a total of "
                                   "21,652 head (5,884 animal units) of swine.")
    assert units == 5884 and animals[1] == {"label": "animal units", "kind": "swine weighing more than 55 pounds",
                                            "count": 4958.4}
    assert len(animals) == 4                         # the total is the units' figure, never a kind of its own


@pytest.mark.parametrize("text, kinds", [
    ("80 head (112 animal units) of mature dairy cows. There will be no change", ["mature dairy cows"]),
    ("900 head (900 animal units) of cattle weighing more than 700 pounds There will be no change in the operation",
     ["cattle weighing more than 700 pounds"]),
    ("90 head (90 animal units) of cattle weighing more than 700 Pounds.", ["cattle weighing more than 700 Pounds"]),
    ("43,200 head (17,280 animal units) of weaned pigs weighing up to 70 pounds each OR a total maximum capacity",
     ["weaned pigs weighing up to 70 pounds each"]),
    ("1,250 head (500 animal units) of swine weighing greater than 55 pounds and a maximum of 1,600 head (160 animal "
     "units) of swine weighing 55 pounds or less.", ["swine weighing greater than 55 pounds", "swine weighing 55 "
                                                     "pounds or less"]),
    ("500 head (500 animal units) of cattle weighing less than 700 pounds and seven (7) head (14 animal units) of "
     "horses", ["cattle weighing less than 700 pounds"]),           # a count in words is not read
    ("2,480 head (3,472 animal units) of mature dairy cattle with an associated 2,000 head (1,000 animal units) of "
     "dairy calves", ["mature dairy cattle", "dairy calves"]),
    ("100 head (200 animal units) of broiler chickens has been withdrawn at the request", ["broiler chickens"]),
    ("2,480 head (3,472 animal units) of mature dairy cattle to be permitted at this time", ["mature dairy cattle"]),
    ("762 head (304.8 animal units) of swine weighing more than 55 pounds each 1,120 head (112 animal units) of swine",
     ["swine weighing more than 55 pounds each", "swine"]),
])
def test_an_animal_kind_ends_where_the_entrys_words_move_on(text, kinds):
    animals, _units = KS.animals_of(text)
    assert [a["kind"] for a in animals if a["label"] == "head"] == kinds


# ------------------------------------------------------------------ a weekly read on the saved read

def test_a_weekly_read_asks_only_for_new_issues_and_carries_the_rest(tmp_path, archive_text):
    state = tmp_path / "ops"
    reg = Register(plss=SECTIONS)
    run(reg, state, "2026-12-20T07:41:00Z")               # Issue 51 (Dec. 17) is 3 days old: read again next time
    first = saved(state)
    assert f"issue:{uid(102)}" in first["parts_read"] and f"issue:{uid(101)}" not in first["parts_read"]
    assert f"volume:{uid(9100)}" in first["parts_read"]
    # a week later: a new issue with a later notice of A-EXLY-M901, now with a federal number and another kind
    later = html_notice(row3("Example Dairy<br>Example Person<br>100 Example Road<br>Exampleton, KS 66999",
                             "NW/4 of Section 05<br>T16S, R13E<br>Lyon County", "Marais des Cygnes River Basin",
                             "Kansas Permit No. A-EXLY-M901<br>Federal Permit No. KS0999901",
                             "The proposed action is to modify and reissue the existing State/NPDES permit for 90 head "
                             "(126 animal units) of mature dairy cows."), other=False)
    reg2 = Register(plss=SECTIONS)
    reg2.issues = reg.issues + [(3, "Issue 52 - December 24, 2026", [(31, KS.DEPARTMENT, "Notice of Proposed "
                                                                      "Kansas/Federal Water Pollution Control Permits "
                                                                      "and Applications", "html", later)])]
    reg2.issues[0][2][0] = (11, KS.DEPARTMENT, reg.issues[0][2][0][2], "html",
                            html_notice(ENTRY_DAIRY.replace("KS-AG-26-901/903", ""), other=False))
    e = run(reg2, state, "2026-12-27T07:41:00Z")
    assert e["failure"] is None
    asked = reg2.calls
    assert f"{API}/sections/{uid(102)}" not in asked      # read and settled: never asked again
    assert f"{API}/sections/{uid(9100)}" not in asked     # the archive volume read whole: not listed again
    assert f"{API}/sections/{uid(101)}" in asked          # unsettled: read again
    assert f"{API}/sections/{uid(103)}" in asked
    assert not any(u.startswith(PLSS) for u in asked)     # the same section's point is kept from the saved read
    # the collection, the volume, issues 51 and 52 (sections, Notices, the policy, the document each) and the folder
    assert e["last_run"]["requests"] == 1 + 1 + 4 + 4 + 1 == len(asked)
    doc = saved(state)
    r = by_key(doc)["A-EXLY-M901"]
    assert r["link_ids"]["npdes_permit"] == "KS0999901"
    assert r["link_ids"]["ks_notice"] == "KS-AG-26-901/903"       # the same number in both issues: once
    assert r["dates_as_written"] == {"Publish Date": "2026-12-24"}
    assert r["permits"][0]["kind_as_written"] == "The proposed action is to modify and reissue the existing State/NPDES permit"
    assert r["animals_as_written"][0]["count"] == 90 and (r["lat"], r["lon"]) == (38.4, -96.18)
    assert len(doc["operations"]) == len(first["operations"])    # the rest carried over
    assert e["last_run"]["notes"][KS.PERMITS_CARRIED] == len(first["operations"])
    assert e["last_run"]["notes"][KS.ARCHIVE_KEPT] == 1
    assert sorted(by_key(doc)) == sorted(by_key(first))


def test_an_earlier_notice_number_is_kept_latest_first(tmp_path, archive_text):
    state = tmp_path / "ops"
    reg = Register(plss=SECTIONS)
    run(reg, state, "2026-12-20T07:41:00Z")
    newer = html_notice(row3("Example Dairy<br>Example Person<br>100 Example Road<br>Exampleton, KS 66999",
                             "NW/4 of Section 06<br>T16S, R13E<br>Lyon County", "Marais des Cygnes River Basin",
                             "Kansas Permit No. A-EXLY-M901", "The proposed action is to reissue an existing state "
                             "permit for 80 head (112 animal units) of mature dairy cows."), other=False)
    reg2 = Register(plss={**SECTIONS, "KS060160S0130E0SN06": [square(38.40, -96.20)]})
    reg2.issues = reg.issues + [(3, "Issue 52 - December 24, 2026", [(31, KS.DEPARTMENT, "Notice of Proposed "
                                                                      "Kansas/Federal Water Pollution Control "
                                                                      "Permits and Applications", "html",
                                                                      newer.replace(b"KS-AG-26-901/903",
                                                                                    b"KS-AG-26-950"))])]
    run(reg2, state, "2026-12-27T07:41:00Z")
    r = by_key(saved(state))["A-EXLY-M901"]
    assert r["link_ids"]["ks_notice"] == ["KS-AG-26-950", "KS-AG-26-901/903"]
    assert r["point_words"] == "NW/4 of Section 06 T16S, R13E" and (r["lat"], r["lon"]) == (38.4, -96.2)
    assert any(u.startswith(PLSS) for u in reg2.calls)    # another section: asked


def test_a_saved_read_of_another_version_is_read_whole(tmp_path, archive_text, monkeypatch):
    state = tmp_path / "ops"
    run(Register(plss=SECTIONS), state, "2026-12-20T07:41:00Z")
    monkeypatch.setattr(KS, "VERSION", KS.VERSION + 1)
    reg = Register(plss=SECTIONS)
    e = run(reg, state, "2026-12-27T07:41:00Z")
    assert e["failure"] is None
    assert f"{API}/sections/{uid(102)}" in reg.calls and f"{API}/sections/{uid(9100)}" in reg.calls
    assert KS.PERMITS_CARRIED not in e["last_run"]["notes"] or e["last_run"]["notes"][KS.PERMITS_CARRIED] == 0


# ------------------------------------------------------------------ fixed failures

@pytest.fixture
def transport(monkeypatch, tmp_path):
    """The shared transport as on GitHub's runner: a proxy key and two invented proxy tiers (no real address)."""
    import http_fallback as h
    monkeypatch.setenv("WEBSHARE_API", "synthetic-api-value")
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(h.time, "sleep", lambda _: None)
    monkeypatch.setattr(h, "RESIDENTIAL_HOSTS", tmp_path / "no-residential-hosts.json")
    monkeypatch.setattr(h, "RESIDENTIAL_DIR", tmp_path / "proxy-residential")
    h._hosts_cache.clear()
    state = h.ProxyState(limit=300_000_000)
    state.loaded = True
    state.proxies = {"proxy-datacenter": "http://synthetic-user:synthetic-pass@192.0.2.90:18888",
                     "proxy-isp": "http://synthetic-user:synthetic-pass@192.0.2.91:18889"}
    monkeypatch.setattr(h, "_state", state)
    for memory in (h._route, h._barriers, h._withheld, h._pins):
        memory.set({})
    yield h, state
    for memory in (h._route, h._barriers, h._withheld, h._pins):
        memory.set({})


def test_the_runners_aws_waf_captcha_page_fails_the_read_as_a_bot_check_at_the_first_request(tmp_path, transport):
    h, state = transport
    page = (b'<!DOCTYPE html><html><head><title>Human Verification</title></head><body><div id="captcha-container">'
            b'</div></body></html>')
    calls = []

    def waf(url, **kw):
        calls.append(url)
        return response(url, page, 405, {"Content-Type": "text/html", "x-amzn-waf-action": "captcha"})
    waf.http_method = "GET"
    e = run(waf, tmp_path / "ops")
    # one request, no proxy tier asked, the bot check kept as the failure with the host's barrier note
    assert e["failure"]["kind"] == "bot_check" and e["last_run"]["requests"] == 1 and len(calls) == 1
    assert e["failure"]["barrier"] == "bot check at rules.ks.gov" and state.used == 0
    assert "failure bot_check" in base.log_line(e)


@pytest.mark.parametrize("damage, kind", [
    ("issue_name", "malformed"), ("no_document", "malformed"), ("not_json", "not_json"), ("no_archive", "malformed"),
    ("bad_uuid", "malformed"),
])
def test_a_register_of_another_shape_fails_the_whole_read(tmp_path, archive_text, damage, kind):
    reg = Register(plss=SECTIONS)
    orig = reg.answer

    def answer(url):
        d = orig(url)
        if damage == "issue_name" and url == f"{API}/sections/{uid(9001)}":
            d["childSections"][0]["name"] = "Special Issue"
        if damage == "no_document" and url == f"{API}/policies/{uid(411)}":
            d["policy"]["policyVersions"] = [{}]
        if damage == "not_json" and url == f"{API}/sections/{uid(9001)}":
            return b"<html>maintenance</html>"
        if damage == "no_archive" and url == f"{API}/sections":
            d["childSections"] = d["childSections"][:2]
        if damage == "bad_uuid" and url == f"{API}/sections":
            d["childSections"][0]["uuid"] = "../../other"
        return d
    reg.answer = answer
    e = run(reg, tmp_path / "ops")
    assert e["failure"]["kind"] == kind


def test_a_count_that_differs_fails_the_read(tmp_path, archive_text, monkeypatch):
    real = KS.entries_in_blocks

    def short(blocks, meta, dropped):
        got, stated = real(blocks, meta, dropped)
        return got[1:], stated
    monkeypatch.setattr(KS, "entries_in_blocks", short)
    e = run(Register(plss=SECTIONS), tmp_path / "ops")
    assert e["failure"]["kind"] == "count_mismatch"


def test_a_scanned_or_unreadable_pdf_is_handled_by_fixed_words():
    with pytest.raises(base.ReadError) as err:
        KS.pdf_text(b"not a pdf")
    assert err.value.kind == "malformed"
    import pypdf
    w = pypdf.PdfWriter()
    w.add_blank_page(width=612, height=792)
    buf = io.BytesIO()
    w.write(buf)
    assert KS.pdf_text(buf.getvalue()) == ("", False)


def test_pypdfs_own_warnings_never_reach_the_log(caplog, monkeypatch):
    import logging
    import pypdf

    class Noisy:
        def __init__(self, _f):
            logging.getLogger("pypdf").warning("a font dictionary of the document")
            self.pages = []
    monkeypatch.setattr(pypdf, "PdfReader", Noisy)
    with caplog.at_level(logging.WARNING):
        assert KS.pdf_text(b"%PDF-") == ("", False)
    assert "font dictionary" not in caplog.text
    assert logging.getLogger("pypdf").level != logging.CRITICAL + 1       # the level is put back


def test_contact_text_in_a_value_is_blanked_and_counted(tmp_path, archive_text):
    phone = row3("Example Dairy 555-555-0101<br>Example Person<br>100 Example Road<br>Exampleton, KS 66999",
                 "NW/4 of Section 05<br>T16S, R13E<br>Lyon County", "Marais des Cygnes River Basin",
                 "Kansas Permit No. A-EXLY-M901", "This is a renewal permit for 80 head (112 animal units) of cattle.")
    reg = Register(plss=SECTIONS)
    reg.issues = [(1, "Issue 51 - December 17, 2026", [(11, KS.DEPARTMENT, "Notice of Proposed Kansas/Federal Water "
                                                        "Pollution Control Permits and Applications", "html",
                                                        html_notice(phone, other=False))])]
    e = run(reg, tmp_path / "ops")
    assert e["failure"] is None
    r = by_key(saved(tmp_path / "ops"))["A-EXLY-M901"]
    assert r["name_as_written"] is None and e["last_run"]["notes"][base.CONTACT_NOTE] == 1


def test_a_record_link_whose_hash_reads_as_a_telephone_number_is_left_out_and_counted(tmp_path, archive_text):
    reg = Register(plss=SECTIONS)
    orig = reg.answer
    digits = "17746607817fbac57cc7b74777658ca345175f6953c730b81bfab6f606bc86ad"

    def answer(url):
        if url == f"{API}/policies/{uid(411)}":
            d = orig(url)
            d["policy"]["policyVersions"][0]["accessibleHtmlDocument"]["contentHashSha256"] = digits
            return d
        if url == f"{DOCS}text/html/{digits}":
            return orig(f"{DOCS}text/html/{sha(11)}")
        return orig(url)
    reg.answer = answer
    e = run(reg, tmp_path / "ops")
    assert e["failure"] is None and e["last_run"]["notes"][KS.LINK_LEFT_OUT] == 5
    recs = by_key(saved(tmp_path / "ops"))
    assert recs["A-EXLY-M901"]["record_url"] is None
    assert recs["A-EXBA-T911"]["record_url"] == f"{DOCS}application/pdf/{sha(721)}"     # the Word notice's PDF copy


def test_the_log_line_names_counts_only(tmp_path, archive_text):
    e = run(Register(plss=SECTIONS), tmp_path / "ops")
    line = base.log_line(e)
    for v in ("Example", "A-EX", "Lyon", "KS-AG", "Section", "Basin") + NEVER:
        assert v not in line, v
    assert "rows read 10 of 10 stated" in line


# ------------------------------------------------------------------ the source file and the registration

def test_the_source_file_declares_a_list_beside_epas_file_with_no_status():
    reg = yaml.safe_load((ROOT / "data" / "sources" / f"{KS.SOURCE_ID}.yaml").read_text())
    assert reg["id"] == KS.SOURCE_ID and reg["states"] == ["KS"] and reg["cadence"] == "weekly"
    assert reg["beside_epa"] is True and reg["gives_no_status"] is True and "lists_only_current" not in reg
    assert reg["listed_as"] == "confined feeding facility"
    assert reg["note"] == ("The list holds the state livestock permits the Kansas Department of Health and Environment "
                           "noticed in the Kansas Register since July 5, 2001, each from its latest notice, leaving out "
                           "archive issues that are page scans.")
    assert "K.A.R. 28-18" in reg["legal_basis"] and "K.A.R. 28-18a" in reg["legal_basis"]
    assert reg["attribution"] == "Kansas Department of Health and Environment"
    # the term is ours, counted from the notice; the law counts from issuance (K.S.A. 65-166a(b))
    assert reg["description"].endswith(
        " We show a permit on the map for the term Kansas law sets (five years, or 10 for a state permit noticed since "
        "July 1, 2025), counted by our rule from its latest notice to issue or reissue it.")
    assert "counted from the date of its latest notice" not in reg["description"]
    # the limit of the read, named once: the first issue read and the archive's last year come from the reader itself
    first = KS.FIRST_ARCHIVE_ISSUE
    assert f"{first:%B} {first.day}, {first.year}" == "July 5, 2001" and KS.ARCHIVE.endswith("-2020")
    assert (" We read the Register's issues since July 5, 2001, and leave out the archive issues of 2001 to 2020 that "
            "are page scans. ") in reg["description"]
    assert reg["description"].count("page scan") == 1
    # the note, the one the site prints (export.operations note()), names the limit once, within the note's limit
    assert reg["note"].endswith(", each from its latest notice, leaving out archive issues that are page scans.")
    assert reg["note"].count("page scan") == 1 and len(reg["note"]) <= 220


def test_the_reader_is_registered_with_its_own_request_cap():
    assert "ks_sos_register_kdhe_livestock" in base.READERS
    assert base.READERS.index("ks_sos_register_kdhe_livestock") < base.READERS.index("us_epa_icis_cafo")
    assert base.request_cap(KS) == KS.MAX_REQUESTS == 6000 and KS.READS_ON_SAVED is True
    wf = (ROOT / ".github" / "workflows" / "operations.yml").read_text()
    assert "ks-sos-register-kdhe-livestock" in wf


# ------------------------------------------------------------------ the term (ours, from Kansas's rule)

@pytest.mark.parametrize("text, cls", [
    ("The proposed action is to reissue an existing State permit for an existing facility for 80 head.", "reissue"),
    ("This is a renewal permit for an existing facility for 500 head (500 animal units) of cattle.", "reissue"),
    ("The proposed action is to modify and reissue the existing State/NPDES permit for 1,200 head.", "modify_reissue"),
    ("The proposed action is to issue a new State permit for a proposed facility for 900 head.", "new"),
    ("This is notification KDHE has received a complete permit application for the operation of a facility.",
     "application"),
    ("The proposed action is to approve an update to the Nutrient Management Plan for the facility.", "nmp_update"),
    ("The proposed action is to modify the existing permit to add a new runoff control structure.", "modify"),
    ("The proposed action is to terminate an existing state permit for an existing confined feeding facility. "
     "Livestock at the facility have been removed.", "terminate"),
    ("This is a correction to public notice KS-AG-25-001. The proposed action is to reissue an existing State permit.",
     "reissue"),
    ("The facility consists of an open lot and a lagoon.", "other"),
])
def test_an_entrys_action_is_read_into_a_class_from_its_first_sentences(text, cls):
    assert KS.action_class(text) == cls


@pytest.mark.parametrize("day, federal, text, years", [
    ("2025-06-30", None, "The proposed action is to reissue an existing State permit.", 5),
    ("2025-07-01", None, "The proposed action is to reissue an existing State permit.", 10),
    ("2026-12-17", "KS0999902", "The proposed action is to reissue an existing permit.", 5),
    ("2026-12-17", None, "The proposed action is to reissue the existing State/NPDES permit.", 5),
])
def test_the_term_is_five_years_or_ten_for_a_state_permit_noticed_since_july_1_2025(day, federal, text, years):
    e = {"date": day, "fed_kind": KS.federal_kind(text, federal)}
    assert KS.term_years(e) == years


def test_each_record_carries_its_term_from_the_notices_read(tmp_path, archive_text):
    run(Register(plss=SECTIONS), tmp_path / "ops")
    recs = by_key(saved(tmp_path / "ops"))
    terms = {k: {x: r["norm"][x] for x in ("term_basis", "term_from", "term_years", "term_end")} for k, r in recs.items()}
    # a federal permit reissued Dec. 17, 2026: five years
    assert terms["A-EXFI-C902"] == {"term_basis": "notice", "term_from": "2026-12-17", "term_years": 5,
                                    "term_end": "2031-12-17"}
    # "modify and reissue the existing State/NPDES permit": a federal permit, a new term of five years
    assert terms["A-EXRN-H903"] == {"term_basis": "notice", "term_from": "2026-12-17", "term_years": 5,
                                    "term_end": "2031-12-17"}
    # an application received issues nothing: no term, listed and not drawn
    assert terms["A-EXNT-S904"] == {"term_basis": "none", "term_from": None, "term_years": None, "term_end": None}
    for r in recs.values():
        check_operation(r)


def test_a_saved_term_holds_until_a_newer_notice_reissues_or_proposes_termination(tmp_path, archive_text):
    state = tmp_path / "ops"
    reg = Register(plss=SECTIONS)
    run(reg, state, "2027-01-20T07:41:00Z")                  # every issue settled
    assert by_key(saved(state))["A-EXLY-M901"]["norm"]["term_end"] == "2036-12-17"
    # a later modification starts no term (K.A.R. 28-16-62(g)(3)(B)); then a proposed termination ends it
    for n, day, action, basis, end in (
            (3, "January 7, 2027", "The proposed action is to modify the existing permit to add a pen.", "notice",
             "2036-12-17"),
            (4, "January 14, 2027", "The proposed action is to terminate an existing state permit for an existing "
             "confined feeding facility.", "termination", None)):
        body = html_notice(row3("Example Dairy<br>Example Person<br>100 Example Road<br>Exampleton, KS 66999",
                                "NW/4 of Section 05<br>T16S, R13E<br>Lyon County", "Marais des Cygnes River Basin",
                                "Kansas Permit No. A-EXLY-M901", action), other=False)
        reg = Register(plss=SECTIONS, issues=reg.issues + [(n, f"Issue {n} - {day}", [
            (30 + n, KS.DEPARTMENT, "Notice of Proposed Kansas/Federal Water Pollution Control Permits and "
             "Applications", "html", body)])])
        e = run(reg, state, "2027-02-20T07:41:00Z")
        assert e["failure"] is None
        norm = by_key(saved(state))["A-EXLY-M901"]["norm"]
        assert (norm["term_basis"], norm["term_end"]) == (basis, end)
        assert (norm["term_from"], norm["term_years"]) == ("2026-12-17", 10)   # kept from the term-starting notice
        assert e["last_run"]["notes"][KS.TERM_TERMINATION if basis == "termination" else KS.TERM_NOTICE] >= 1


@pytest.mark.parametrize("norm, ok", [
    ({"term_basis": "notice", "term_from": "2024-02-29", "term_years": 5, "term_end": "2029-02-28"}, True),
    ({"term_basis": "notice", "term_from": "2026-12-17", "term_years": 10, "term_end": "2031-12-17"}, False),
    ({"term_basis": "notice", "term_from": None, "term_years": 5, "term_end": "2031-12-17"}, False),
    ({"term_basis": "notice", "term_from": "2026-12-17", "term_years": 7, "term_end": "2033-12-17"}, False),
    ({"term_basis": "termination", "term_from": "2020-01-02", "term_years": 5, "term_end": None}, True),
    ({"term_basis": "termination", "term_from": None, "term_years": None, "term_end": None}, True),
    ({"term_basis": "termination", "term_from": "2020-01-02", "term_years": None, "term_end": None}, False),
    ({"term_basis": "termination", "term_from": "2020-01-02", "term_years": 5, "term_end": "2025-01-02"}, False),
    ({"term_basis": "none", "term_from": None, "term_years": None, "term_end": None}, True),
    ({"term_basis": "none", "term_from": "2020-01-02", "term_years": None, "term_end": None}, False),
    ({"term_basis": "lapsed", "term_from": None, "term_years": None, "term_end": None}, False),
    ({"term_basis": "notice", "term_from": "2026-12-17", "term_years": True, "term_end": "2027-12-17"}, False),
])
def test_a_records_term_outside_its_form_fails_the_record_check(tmp_path, archive_text, norm, ok):
    from operations.schema import OperationError
    run(Register(plss=SECTIONS), tmp_path / "ops")
    r = by_key(saved(tmp_path / "ops"))["A-EXLY-M901"]
    r["norm"] = {"family": "cattle", "status": "not_stated", "class_as_listed": None, **norm}
    if ok:
        check_operation(r)
    else:
        with pytest.raises(OperationError):
            check_operation(r)
    r["norm"] = {"family": "cattle", "status": "not_stated", "class_as_listed": None, "term_basis": "none"}
    with pytest.raises(OperationError):                         # all four keys or none
        check_operation(r)


# ------------------------------------------------------------------ the Mac's runner: pieces, a dry run's limit

def piece(get, state: Path, at: str = "2027-01-20T07:41:00Z", **kw) -> dict:
    c = base.Context(source_id=KS.SOURCE_ID, read_at=at, meter=base.Meter(base.request_cap(KS)), get=get,
                     sleep=lambda s: None, **kw)
    return base.run_source(KS, c, state)


def test_the_reader_is_read_on_the_macs_runner_only():
    assert KS.READ_ON == "mac" and base.read_on(KS) == "mac"
    assert base.mac_source_ids() == {KS.SOURCE_ID}


def test_a_read_in_pieces_goes_on_from_its_saved_parts_to_the_whole_read(tmp_path, archive_text):
    whole = tmp_path / "whole"
    run(Register(plss=SECTIONS), whole, "2027-01-20T07:41:00Z")
    state = tmp_path / "ops"
    # piece 1: one issue, then the limit: the other issue is left and the archive folder is not listed
    reg = Register(plss=SECTIONS)
    e = piece(reg, state, parts_limit=1)
    assert e["failure"] is None
    notes = e["last_run"]["notes"]
    assert notes[KS.ISSUES_READ] == 1 and notes[KS.ISSUES_LEFT] == 1 and notes[KS.VOLUMES_LEFT] == 1
    assert notes[KS.STOPPED.format(why=base.STOP_PARTS)] == 1
    assert f"{API}/sections/{uid(9003)}" not in reg.calls and f"{API}/sections/{uid(102)}" not in reg.calls
    assert base.delivered_status(KS.SOURCE_ID, state)["complete"] is False
    # piece 2 reads the other issue; piece 3 the archive
    for _ in range(2):
        e = piece(Register(plss=SECTIONS), state, parts_limit=1)
        assert e["failure"] is None
    reg = Register(plss=SECTIONS)
    e = piece(reg, state)                                       # nothing left: no issue asked for
    assert e["failure"] is None and KS.ISSUES_READ not in e["last_run"]["notes"]
    assert not any(u.startswith(f"{API}/sections/{uid(10)}") for u in reg.calls)
    status = base.delivered_status(KS.SOURCE_ID, state)
    assert status["complete"] is True and status["failure"] is None
    got, want = by_key(saved(state)), by_key(saved(whole))
    assert sorted(got) == sorted(want)
    for k in want:
        assert {x: v for x, v in got[k].items() if x != "read_at"} == {x: v for x, v in want[k].items() if x != "read_at"}
    assert sorted(saved(state)["parts_read"]) == sorted(saved(whole)["parts_read"])


def test_a_stop_file_or_the_time_limit_ends_the_read_before_its_next_issue(tmp_path, archive_text):
    state = tmp_path / "ops"
    reg = Register(plss=SECTIONS)
    run(reg, state, "2027-01-20T07:41:00Z")                  # every issue settled
    before = saved(state)
    flag = tmp_path / "publish-waiting"
    flag.write_text("")
    reg = Register(plss=SECTIONS, issues=reg.issues + [(3, "Issue 1 - January 7, 2027", [
        (31, KS.DEPARTMENT, "Notice of Proposed Kansas/Federal Water Pollution Control Permits and Applications",
         "html", html_notice(ENTRY_DAIRY, other=False))])])
    e = piece(reg, state, at="2027-01-27T07:41:00Z", stop_file=flag)
    # a stopped piece is held beside a whole last good read, which stays the read delivered
    assert e["failure"] is None and e["last_run"]["outcome"] == "held"
    held = json.loads((state / f"{KS.SOURCE_ID}.held.json").read_text())
    assert sorted(held["parts_read"]) == sorted(before["parts_read"])
    notes = e["last_run"]["notes"]
    assert notes[KS.STOPPED.format(why=base.STOP_ASKED)] == 1
    # asked to stop before its first issue: the collection alone, then neither the volume nor the archive folder
    assert notes[KS.VOLUMES_LEFT] == 2 and KS.ISSUES_READ not in notes
    assert reg.calls == [f"{API}/sections"]
    assert saved(state)["count"] == before["count"]
    assert sorted(saved(state)["parts_read"]) == sorted(before["parts_read"])     # what was read stays read
    # a part limit of none (a dry run's limit, here 0) stops before the first issue too
    e = piece(reg, state, at="2027-01-27T07:41:00Z", parts_limit=0)
    assert e["last_run"]["notes"][KS.STOPPED.format(why=base.STOP_PARTS)] == 1
    assert base.delivered_status(KS.SOURCE_ID, state)["complete"] is False
    c = base.Context(source_id=KS.SOURCE_ID, read_at=AT, meter=base.Meter(1), deadline=100.0)
    assert base.stopping(c, 0, clock=lambda: 99.0) is None
    assert base.stopping(c, 0, clock=lambda: 100.0) == base.STOP_TIME
    assert base.stopping(base.Context(source_id=KS.SOURCE_ID, read_at=AT, meter=base.Meter(1), parts_limit=3), 3) \
        == base.STOP_PARTS


# ------------------------------------------------------------------ the Mac run, the delivery and the hourly merge

def test_the_weekly_run_on_githubs_runner_skips_the_register_and_refuses_it_by_name(tmp_path, capsys):
    def never(url, **kw):
        raise AssertionError("rules.ks.gov was asked")
    assert base.run(KS.SOURCE_ID, tmp_path / "ops", get=never, sleep=lambda s: None) == 2
    assert base.MAC_ONLY_LINE.format(sid=KS.SOURCE_ID) in capsys.readouterr().out
    # a Mac run names one source read on the Mac's runner, and no other
    assert base.run("mt-deq-cafo", tmp_path / "ops", get=never, sleep=lambda s: None, mac=True) == 2
    assert base.run(None, tmp_path / "ops", get=never, sleep=lambda s: None, mac=True) == 2


def test_a_mac_run_reads_the_register_in_a_piece_with_its_time_limit(tmp_path, archive_text):
    state = tmp_path / "ops"
    run(Register(plss=SECTIONS), state, "2027-01-20T07:41:00Z")
    reg = Register(plss=SECTIONS)
    # the piece started long ago by its clock: its deadline has passed by the time the reader asks
    rc = base.run(KS.SOURCE_ID, state, get=reg, sleep=lambda s: None, mac=True, minutes=0.5,
                  clock=lambda: -10_000.0)
    assert rc == 0
    # the deadline (30 s after the start) passed before the first volume: the collection was listed, nothing else,
    # and the saved read stands
    assert reg.calls == [f"{API}/sections"]
    assert base.delivered_status(KS.SOURCE_ID, state)["complete"] is False


def delivered(tmp_path: Path, at: str, name: str = "delivered") -> Path:
    """A delivered archive as the Mac's job packs it: a generation holding the Register's read alone."""
    root = tmp_path / name
    run(Register(plss=SECTIONS), root / "data/build/operations", at)
    out = tmp_path / f"{name}.tar.gz"
    assert base.pack(out, root) == 0
    return out


def other_state(state: Path) -> None:
    """The hourly state before the merge: another source's read, as the weekly job's archive restores it."""
    from operations.schema import operation
    rec = operation("ia-dnr-afo", "99901", "IA", name_as_written="Example Hollow Farm", read_at=AT, point_basis="none",
                    norm={"family": "cattle", "status": "in_force", "class_as_listed": None})
    doc = {"source_id": "ia-dnr-afo", "read_at": AT, "count": 1, "stated_count": 1, "rows_read": 1,
           "source_updated": None, "version": 1, "dropped": {}, "notes": {}, "operations": [rec]}
    index = {"ia-dnr-afo": {"source_id": "ia-dnr-afo", "state": "IA",
                            "last_good": {k: doc[k] for k in base.SUMMARY_KEYS}, "held": None, "failure": None,
                            "last_run": {"at": AT, "outcome": "accepted"}}}
    base.commit_generation(state, index, {"ia-dnr-afo.json": doc})


def test_the_hourly_merge_with_nothing_delivered_says_not_read_yet_and_fails_nothing(tmp_path, capsys, archive_text):
    from datetime import UTC, datetime
    state = tmp_path / "ops"
    other_state(state)
    assert base.merge_delivered(None, KS.SOURCE_ID, state, now=datetime(2027, 1, 2, tzinfo=UTC)) == 0
    assert capsys.readouterr().out.strip() == f"{KS.SOURCE_ID}: not read yet (no read delivered from the Mac's runner)"
    index, docs = base.load_generation(state)
    assert set(index) == {"ia-dnr-afo"} and set(docs) == {"ia-dnr-afo.json"}      # the other source untouched
    # an earlier delivered read in the state is taken out when R2 holds none
    assert base.merge_delivered(delivered(tmp_path, "2026-12-29T07:41:00Z"), KS.SOURCE_ID, state) == 0
    assert base.merge_delivered(tmp_path / "absent.tar.gz", KS.SOURCE_ID, state) == 0
    assert set(base.load_generation(state)[0]) == {"ia-dnr-afo"}


@pytest.mark.parametrize("now, stale", [((2027, 1, 2), False), ((2027, 1, 7, 8), True)])
def test_the_hourly_merge_states_the_delivered_reads_own_time_and_stale_past_its_cadence(tmp_path, capsys, archive_text,
                                                                                          now, stale):
    from datetime import UTC, datetime
    state = tmp_path / "ops"
    other_state(state)
    src = delivered(tmp_path, "2026-12-29T07:41:00Z")
    capsys.readouterr()
    assert base.merge_delivered(src, KS.SOURCE_ID, state, now=datetime(*now, tzinfo=UTC)) == 0
    line = capsys.readouterr().out.strip()
    assert line.startswith(f"{KS.SOURCE_ID}: delivered read of 2026-12-29T07:41:00Z (8 operations)")
    assert ("stale: older than its weekly cadence (8 days)" in line) is stale
    index, docs = base.load_generation(state)
    assert set(index) == {"ia-dnr-afo", KS.SOURCE_ID}
    assert index[KS.SOURCE_ID]["last_good"]["read_at"] == "2026-12-29T07:41:00Z"       # the read's own time
    assert docs[f"{KS.SOURCE_ID}.json"]["count"] == 8


def test_a_delivered_archive_of_another_source_or_unreadable_changes_nothing(tmp_path, archive_text, capsys):
    state = tmp_path / "ops"
    other_state(state)
    before = base.load_generation(state)
    root = tmp_path / "foreign"
    other_state(root / "data/build/operations")
    assert base.pack(tmp_path / "foreign.tar.gz", root) == 0
    assert base.merge_delivered(tmp_path / "foreign.tar.gz", KS.SOURCE_ID, state) == 1
    bad = tmp_path / "cut.tar.gz"
    bad.write_bytes(delivered(tmp_path, "2026-12-29T07:41:00Z").read_bytes()[:200])
    assert base.merge_delivered(bad, KS.SOURCE_ID, state) == 1
    assert base.load_generation(state) == before
    assert base.merge_delivered(None, "ia-dnr-afo", state) == 2      # only a source read on the Mac's runner


def export_ks(tmp_path, state: Path, now):
    from export import operations as OPS
    rows = {"KS": {"state": "KS", "sources": [KS.SOURCE_ID]}}
    registry = {KS.SOURCE_ID: yaml.safe_load((ROOT / "data/sources" / f"{KS.SOURCE_ID}.yaml").read_text())}
    out = tmp_path / "out"
    OPS.export(out, state_dir=state, rules={"operations": {"live_states": ["KS"]}}, registry=registry, now=now,
               operation_rows=rows)
    return json.loads((out / "operations" / "ks.json").read_text())


def test_the_export_lists_a_register_not_read_yet_with_no_failure(tmp_path, monkeypatch):
    from datetime import UTC, datetime
    from export import operations as OPS
    monkeypatch.setattr(OPS, "BUILD_DIR", tmp_path / "build")
    state = tmp_path / "ops"
    other_state(state)
    payload = export_ks(tmp_path, state, datetime(2027, 1, 2, tzinfo=UTC))
    src = payload["sources"][0]
    assert payload["operations"] == []
    assert (src["read_at"], src["failure"], src["mapped_reason"]) == (None, None, "not_available")


def test_the_export_draws_a_register_record_only_while_its_term_runs(tmp_path, archive_text, monkeypatch):
    from datetime import UTC, date, datetime
    from export import operations as OPS
    from export.operation_counts import is_drawn
    monkeypatch.setattr(OPS, "BUILD_DIR", tmp_path / "build")
    monkeypatch.setattr(OPS.COUNTIES, "county_miss", lambda *a, **k: None, raising=False)
    state = tmp_path / "ops"
    run(Register(plss=SECTIONS), state, "2027-01-20T07:41:00Z")
    payload = export_ks(tmp_path, state, datetime(2027, 1, 21, 12, tzinfo=UTC))
    ops = {o["source_key"]: o for o in payload["operations"]}
    dairy = ops["A-EXLY-M901"]                                 # reissued Dec. 17, 2026: ten years, to Dec. 17, 2036
    assert dairy["drawn"] is True and "outside_term" not in dairy
    assert payload["sources"][0]["read_at"] == "2027-01-20T07:41:00Z"
    # the term runs from the notice's date to term_end, no margin: drawn the day before, not on term_end
    for day, running in ((date(2036, 12, 16), True), (date(2036, 12, 17), False)):
        o = json.loads(json.dumps(dairy))
        OPS.mark_term(o, day)
        assert ("outside_term" not in o) is running and is_drawn(o, no_status_sources={KS.SOURCE_ID}) is running
    for basis in ("termination", "none"):
        o = json.loads(json.dumps(dairy))
        o["norm"].update(term_basis=basis, term_end=None)
        OPS.mark_term(o, date(2027, 1, 21))
        assert o["outside_term"] is True and not is_drawn(o, no_status_sources={KS.SOURCE_ID})
    # an application (no term) is listed and never drawn, with its last notice date
    app = ops["A-EXNT-S904"]
    assert app["outside_term"] is True and app["drawn"] is False and app["dates_as_written"]["Publish Date"]
    # a record of another list carries no term and no mark
    assert is_drawn({"source_id": "x", "norm": {"status": "in_force"}, "lat": 39.0, "lon": -98.0})
    assert not is_drawn({"source_id": "x", "norm": {"status": "in_force"}, "lat": 39.0, "lon": -98.0,
                         "outside_term": True})


# ------------------------------------------------------------------ the headers, the delivered status and held pieces

class Recording(Register):
    """The invented Register, keeping each request's headers."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.headers = []

    def __call__(self, url, **kw):
        self.headers.append((url, dict(kw.get("headers") or {})))
        return super().__call__(url, **kw)


def test_the_reader_sends_the_pipelines_own_user_agent_to_the_register(tmp_path, archive_text):
    import common
    reg = Recording(plss=SECTIONS)
    e = run(reg, tmp_path / "ops")
    assert e["failure"] is None
    asked = [(u, h) for u, h in reg.headers if urlsplit(u).hostname == "rules.ks.gov"]
    assert asked and all(h.get("User-Agent") == common.HEADERS["User-Agent"] for _u, h in asked)
    assert common.HEADERS["User-Agent"].startswith("DirtyWaterWatch/")
    assert not any("Mozilla" in v for _u, h in reg.headers for v in h.values())
    # through base.run too, as the Mac's job starts it
    reg = Recording(plss=SECTIONS)
    assert base.run(KS.SOURCE_ID, tmp_path / "ops2", get=reg, sleep=lambda s: None, mac=True, minutes=30) == 0
    assert reg.headers and all(h.get("User-Agent") == common.HEADERS["User-Agent"] for _u, h in reg.headers)


def down(url, **kw):
    raise requests.ConnectionError("no route")


def test_a_stopped_piece_then_a_failed_piece_stays_not_complete(tmp_path, archive_text):
    state = tmp_path / "ops"
    e = piece(Register(plss=SECTIONS), state, at="2027-01-20T07:41:00Z", parts_limit=1)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    e = piece(down, state, at="2027-01-20T08:11:00Z")
    kind = e["failure"]["kind"]
    assert kind in base.FAILURE_KINDS and e["last_good"]["read_at"] == "2027-01-20T07:41:00Z"
    status = base.delivered_status(KS.SOURCE_ID, state)
    assert status["complete"] is False and status["failure"] == kind
    assert status["read_at"] == "2027-01-20T07:41:00Z" and status["stopped"] == "part_limit"


def test_after_a_version_change_a_stopped_piece_is_held_and_the_next_pieces_build_on_it(tmp_path, archive_text,
                                                                                         monkeypatch):
    state = tmp_path / "ops"
    whole = run(Register(plss=SECTIONS), state, "2027-01-20T07:41:00Z")
    count, version = saved(state)["count"], KS.VERSION
    assert whole["failure"] is None and count == 8
    monkeypatch.setattr(KS, "VERSION", version + 1)
    # piece A: one issue of the new version; the whole read of the old version stays the last good read
    e = piece(Register(plss=SECTIONS), state, at="2027-01-21T07:41:00Z", parts_limit=1)
    assert e["last_run"]["outcome"] == "held" and e["held"]["count"] < count
    assert saved(state)["version"] == version and saved(state)["count"] == count
    status = base.delivered_status(KS.SOURCE_ID, state)
    assert status["complete"] is False and status["stopped"] == "part_limit"
    # piece B: handed the held read, it asks for the next issue only, never the first again
    reg = Register(plss=SECTIONS)
    e = piece(reg, state, at="2027-01-21T08:11:00Z", parts_limit=1)
    assert e["last_run"]["outcome"] == "held"
    assert f"{API}/sections/{uid(101)}" not in reg.calls and f"{API}/sections/{uid(102)}" in reg.calls
    assert saved(state)["version"] == version and saved(state)["count"] == count
    # piece C ends unstopped: the held read, now whole, is accepted
    e = piece(Register(plss=SECTIONS), state, at="2027-01-21T08:41:00Z")
    assert e["last_run"]["outcome"] == "accepted_after_hold" and e["held"] is None
    assert saved(state)["version"] == version + 1 and saved(state)["count"] == count
    assert base.delivered_status(KS.SOURCE_ID, state)["complete"] is True
    fresh = tmp_path / "fresh"
    run(Register(plss=SECTIONS), fresh, "2027-01-21T08:41:00Z")
    got, want = by_key(saved(state)), by_key(saved(fresh))
    assert sorted(got) == sorted(want)
    assert sorted(saved(state)["parts_read"]) == sorted(saved(fresh)["parts_read"])


STATUS_ORDER = ["pieces", "issues_read", "issues_left", "volumes_unlisted", "stopped", "source_id", "read_at",
                "complete", "failure"]


def test_the_delivered_status_names_the_pieces_issues_and_stop_first(tmp_path, archive_text, capsys, monkeypatch):
    state = tmp_path / "ops"
    e = piece(Register(plss=SECTIONS), state, parts_limit=1, mac=True)
    s = base.delivered_status(KS.SOURCE_ID, state)
    assert list(s) == STATUS_ORDER
    assert {k: s[k] for k in STATUS_ORDER[:5]} == {"pieces": 1, "issues_read": 1, "issues_left": 1,
                                                    "volumes_unlisted": 1, "stopped": "part_limit"}
    for _ in range(3):
        piece(Register(plss=SECTIONS), state, mac=True)
    s = base.delivered_status(KS.SOURCE_ID, state)
    # two issues from 2021 on and the archive volume's one issue, which the volume read whole stands for
    assert {k: s[k] for k in STATUS_ORDER[:5]} == {"pieces": 4, "issues_read": 3, "issues_left": 0,
                                                    "volumes_unlisted": 0, "stopped": None}
    assert s["complete"] is True and s["failure"] is None
    # the command prints the fields in that order (no sorting)
    monkeypatch.setattr(base, "STATE_DIR", state)
    assert base.main(["delivered-status", "--source", KS.SOURCE_ID]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert list(printed) == STATUS_ORDER
    # a run that is not a Mac run raises no piece
    run(Register(plss=SECTIONS), state)
    assert base.delivered_status(KS.SOURCE_ID, state)["pieces"] == 4


def test_the_export_counts_the_registers_listings_outside_the_term(tmp_path, archive_text, monkeypatch):
    from datetime import UTC, datetime
    from export import operations as OPS
    monkeypatch.setattr(OPS, "BUILD_DIR", tmp_path / "build")
    monkeypatch.setattr(OPS.COUNTIES, "county_miss", lambda *a, **k: None, raising=False)
    state = tmp_path / "ops"
    run(Register(plss=SECTIONS), state, "2027-01-20T07:41:00Z")
    payload = export_ks(tmp_path, state, datetime(2027, 1, 21, 12, tzinfo=UTC))
    outside = sum(1 for o in payload["operations"] if o.get("outside_term") is True)
    assert outside > 0 and payload["sources"][0]["count_outside_term"] == outside
    index = json.loads((tmp_path / "out" / "operations" / "index.json").read_text())
    assert index["KS"]["sources"][0]["count_outside_term"] == outside
    # ten years on, every term of the read has run
    payload = export_ks(tmp_path, state, datetime(2037, 1, 21, 12, tzinfo=UTC))
    assert payload["sources"][0]["count_outside_term"] == len(payload["operations"])
    # a list whose records carry no term carries no count
    assert OPS.outside_term_count([{"source_id": "x", "norm": {"status": "in_force"}}], "x") is None
    assert OPS.outside_term_count([], KS.SOURCE_ID) is None
