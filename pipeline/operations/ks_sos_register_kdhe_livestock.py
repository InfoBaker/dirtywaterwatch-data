"""The Kansas Department of Health and Environment's notices of state livestock permits in the Kansas Register ->
data/build/operations/ks-sos-register-kdhe-livestock.json.

Source (registry ks-sos-register-kdhe-livestock; public, no sign-in, no token)
  The Kansas Register, the state's weekly legal publication, published by the Secretary of State on rules.ks.gov (a
  policy library with a public JSON interface, API below). Each week the department publishes a "Notice of Proposed
  Kansas/Federal Water Pollution Control Permits and Applications" (before 2021 "Notice Concerning Kansas/Federal Water
  Pollution Control Permits and Applications"), and in it, under "Public Notice No. KS-AG-..." and the heading "Pending
  Permits for Confined Feeding Facilities", one entry for each livestock permit it proposes to issue, reissue, modify
  or terminate, or each application it received: "Name and Address of Applicant", "Legal Description" (a quarter,
  section, township, range and county), "Receiving Water" (a river basin), "Kansas Permit No." (A-XXXX-XNNN), the
  federal permit number where there is one, and a paragraph with the proposed action and the head counts and animal
  units by kind. A notice is a proposal: it says neither that a permit was issued nor that it is in force.

The read (each GET through the shared transport, operations.base.fetch: counted, paused, held to MAX_BYTES)
  1. The collection's sections (COLLECTION_URL): the volumes "Volume NN - YYYY" from 2021 on, and the folder
     "Kansas Register Archive 1982-2020" (ARCHIVE).
  2. Each volume from 2021 on: its issues ("Issue N - Month D, YYYY"); each issue not yet read: its sections, and the
     section "Notices" (each section whose name begins "Notice", and the policies right under the issue); each policy
     whose department field is DEPARTMENT and whose title holds TITLE_WORDS: the policy (its current version's
     documents), then its document: the accessible HTML, or the original Word file (word/document.xml of the zip,
     read with the standard library) where there is no HTML, or else its PDF, read as an archive issue is.
  3. The archive folder: its volumes from 2001 on, and each one's issue policies ("Issue N - Month D, YYYY - Pages
     ..."); each issue dated FIRST_ARCHIVE_ISSUE (July 5, 2001) or later not yet read: the policy, then the whole issue's
     PDF, read with pypdf. Issues before that date are page scans whose only text is OCR (measured 2026-12-25 on issues
     of 1988 to 2001: "Countv", "Osbome County", "Ktr092231"), not the notice as written, and are not read. An issue
     whose PDF is a scan all the same (most pages one large picture) is not read and is counted.
  4. The points (PLSS, below): the sections of the permits new to the read or whose legal description changed.
  A volume, issue or document whose name or shape is not the one known (no "Issue N - date", no document of a
  known type) fails the whole read (malformed), as does an answer that is not JSON.

Where it runs (READ_ON = "mac"; operations.base, "Readers read on the Mac's own runner")
  rules.ks.gov answers GitHub's runner with AWS WAF's CAPTCHA (HTTP 405, "Human Verification"; probe of 2026-12-24)
  and answers the Mac. It is read from the Mac's own runner (since 2026-12-26): the private site
  repository's job on the Mac reads it and delivers the read through R2 (state/ks-sos-register-kdhe-livestock.tar.gz);
  the hourly refresh merges that read and never asks the Register. The shared transport reads rules.ks.gov directly
  only (http_fallback.DIRECT_ONLY_HOSTS): no proxy tier, and a bot check met there ends the read (failure bot_check,
  barrier "bot check at rules.ks.gov"), never solved and never gone round. Every request names the pipeline's own user
  agent (REQUEST_HEADERS: common.HEADERS, "DirtyWaterWatch/0.1 (+https://dirtywaterwatch.org/contact/)").

What a run reads (READS_ON_SAVED; operations.base hands the reader its last good read as ctx.saved)
  The first read takes every issue from 2001 on. The read's file keeps parts_read: the ids of the issues read
  ("issue:<uuid>": an issue section from 2021 on, an archive issue's policy before), and of each archive volume read
  whole ("volume:<uuid>"). A later run, when the saved read is of this VERSION and keeps parts_read, lists the
  collection, the archive folder, every volume from 2021 on and each archive volume not yet read whole, and asks only
  for the issues not in parts_read; the saved read's records are carried over and updated with the new entries.
  A Mac run reads in pieces (operations.base.stopping: the piece's time limit, a publish waiting, a dry run's part
  limit): before each issue it asks whether to stop; once it stops it starts no other issue and lists no other volume,
  counts what it left (ISSUES_LEFT, VOLUMES_LEFT) under the note of its reason (STOPPED), and keeps what it read, so
  the next run goes on from there. A stopped read is a whole read of the parts it names (its count check is of them).
  ISSUES_IN_VOLUMES counts the issues the archive volumes read whole stand for, carried from the saved read, so the
  delivered status counts the issues read so far (status_counts).
  An issue dated within SETTLE_DAYS of the run is read but not kept in parts_read, so the next run reads it again (its
  notices may be added after it is listed); its entries replace themselves, never twice. Any other saved read (none,
  another VERSION, no parts_read) and the read is whole. A run's counts (rows read, the count check) are of the issues
  it read; the notes count the issues read and the permits carried over.

Which entries are read (entries_in_blocks for an HTML or Word document, entries_in_text for an archive PDF's text)
  Only those under a heading "Public Notice No. KS-AG-..." (the department's numbers for confined feeding facilities),
  up to the next "Public Notice No." heading or the closing paragraph on comments. An entry is the three cells
  (applicant, legal description, receiving water), the line "Kansas Permit No. <number>" (and "Federal Permit No.
  <number>" where there is one) and the paragraph after it. The count check: the number of "Kansas Permit No." lines
  under KS-AG headings is the stated count; every one is read or left out, counted by reason (DROPPED); a difference
  fails the read (count_mismatch). Entries of other notices (KS-Q, KS-P ...: industrial and municipal permits) are
  never read.

Record (operations/schema.py), one a Kansas permit number, from its latest notice (by the issue's date, then the
notice number)
  source_key  the Kansas permit number as written (A-XXXX-XNNN, PERMIT_LINE; a dash set in its place read as a hyphen).
  name        where the applicant cell names two or more before its street line (a facility or site and the applicant
              or a contact, in either order: "Example Dairy", "Example Person"), the first of them that reads as a
              facility or site (FACILITY: a word of a farm, feedyard, dairy, site or company, or a site's number "#2");
              no other line is ever read or kept. A cell that names one (the applicant alone), or whose names all read
              as persons, gives the record no name. The street line is the first line after the first that opens with
              a house number, a post office box, a route or a box, names a road, or describes the place (STREET), or
              the town line; the mailing town is never read. An archive entry gives no name: a PDF's text sets a
              cell's lines as the page wraps them ("Example Land & Cattle," then "LLC"), so a name cannot be told
              from its parts or from the applicant's.
  county      the legal description's "<Name> County", as written.
  point       the center of the section the legal description names, from the Bureau of Land Management's national
              PLSS layer (PLSS: "PLSS Section", the first divisions of the Public Land Survey System townships, NAD 83;
              gis.blm.gov, read 2026-12-25), point_basis "section", point_method_as_written None: the point is the
              center of the section's outline as BLM's layer draws it (the area centroid of its largest ring), never
              the quarter the description names and never from the mailing address. A permit carried from the saved
              read keeps its point, or its lack of one, while its legal description is the same. Kansas lies wholly in the Sixth
              Principal Meridian (BLM's meridian code 06), its townships south of the base line. A description that
              names one section, one township and one range is asked by the section's BLM id (section_id); one naming
              more than one section, or none, gets no point (counted). A section with no feature, or with more than
              one, gets no point (counted). The point is kept only inside the county the description names or within
              500 m of its outline (operations.counties, the export's rule for EPA's point), else none (counted).
  point_words the legal description before its county, as written (lines joined by single blanks).
  receiving_water_as_written  the "Receiving Water" cell as written: the department writes the river basin there.
  permits     one entry: the Kansas permit number, kind_as_written the proposed action as the entry writes it (its
              first sentence up to ACTION_END: " for ", a comma, a sentence's end, the words that open a capacity, or a
              number; "The proposed action is to reissue an existing state permit", "This is a new permit"),
              npdes_number_as_written the federal permit number as
              written where the entry gives one. No status (gives_no_status): a notice proposes an action, so no status
              is derived from it, and norm.status is not_stated.
  dates       {"Publish Date": the issue's date as YYYY-MM-DD} (the Register's own label for an issue's date).
  animals     each "<N> head (<M> animal units) of <kind>" of the paragraph, in order: {"label": "head", kind, N} and
              {"label": "animal units", kind, M}, the kind as written and the numbers as written (thousands
              separators dropped, decimals kept: 4958.4). animal_units_as_written: the paragraph's "total of ... <M>
              animal units" where it gives one, else the one kind's units where it names one kind, else none. A
              paragraph that names one kind twice (a capacity before and after a change) gives no animals (counted).
  norm        family from the kinds (KIND_FAMILY by the kind's first word); status not_stated; class none; and the
              permit's term by Kansas's rule (below): term_basis, term_from, term_years, term_end.

The term (ours, from Kansas's rule; the export draws a record only while its term runs: export/operations.py)
  No notice states its permit's term (none of the 2,358 latest notices read on 2026-12-25), so the term Kansas's rule
  set at the notice decides, run from the notice's date with no margin of ours. K.S.A. 65-166a(b): a permit "shall
  expire five years from the date of its issuance" until July 1, 2025, and "10 years" since (L. 2025, ch. 20, sec. 1);
  K.A.R. 28-16-62(d): "a fixed term not to exceed ten years" since Oct. 30, 2026 (five before). A federal (NPDES)
  permit runs five years at most (33 U.S.C. 1342(b)(1)(B)). So: five years, or 10 for a state permit (an entry that
  gives no federal number and names no NPDES or federal permit) noticed from July 1, 2025 (TEN_YEARS_FROM).
  Each entry's action is read into a class (action_class, from its first three sentences: terminate, nmp_update,
  application, modify_reissue, reissue, certification, new, modify, other). A term starts at the latest entry of the
  permit whose class issues or reissues it (STARTS_TERM: new, reissue, modify_reissue, and other, an entry that names
  no action); a modification, a plan update, an application or a certification starts none (K.A.R. 28-16-62(e) and
  (g)(3)(B): a modified permit keeps its term). term_basis "notice": term_from that entry's date, term_years 5 or 10,
  term_end term_from plus those years; "termination": the latest notice proposes to terminate the permit (K.A.R.
  28-16-62(g)(4)), term_end none (term_from and term_years kept from the latest term-starting notice, if any);
  "none": no notice read issues or reissues it. A record carried from the saved read keeps its term unless a newer
  term-starting entry, or a newer latest entry, is read.
  link_ids    ks_notice: the KS-AG notice numbers of the permit's notices, latest first (one, or a list); npdes_permit:
              the federal permit number in the federal form (KS and seven digits) where the latest entry gives one.
              The contract has no place for an earlier notice's date: each notice number carries its year
              (KS-AG-21-055 is of 2021).
  record_url  the notice's own document on rules.ks.gov: its accessible HTML (2021 on), else its PDF copy, and for
              the archive the issue's PDF; all public, no sign-in. The address ends in the document's hash; one whose
              hash opens with ten digits or more reads as a telephone number to the record check, so it is left out
              (counted: 8 records in the read of 2026-12-25).

Fields not read, and why
  The applicant's name, every contact person's name and the owner of the property: never read where the cell names
  the facility or site apart from them, and never read as a name where it does not. The mailing address and town:
  never part of a record. The comment deadline, the waste or nutrient management plan sentence and the rest of the
  paragraph: the record has no field for them.

Contact text: every value the record keeps that reads as a telephone number or an e-mail address is left blank and
counted (operations.base.blank_contact_cells), before the records are made.

The log carries counts only (fixed words): issues read, kept from the saved read and left unread, entries read and
left out by reason, points kept and not, never a name, number or place.
"""
from __future__ import annotations

import io
import json
import logging
import re
import zipfile
from collections import Counter
from datetime import date, datetime
from html.parser import HTMLParser
from urllib.parse import urlencode
from xml.etree import ElementTree

from common import HEADERS as PIPELINE_HEADERS
from operations import counties as COUNTIES
from operations.base import (CONTACT_NOTE, STOPPED_NOTE, ReadError, ReadResult, blank_contact_cells, fetch,
                             stopping)
from operations.schema import add_years, family_of, operation, reads_as_contact

SOURCE_ID = "ks-sos-register-kdhe-livestock"
STATE = "KS"
VERSION = 2                             # 2: the permit's term (norm.term_*) and archive issues as parts of their own
READS_ON_SAVED = True
READ_ON = "mac"
# the pipeline's own user agent ("DirtyWaterWatch/0.1 (+https://dirtywaterwatch.org/contact/)"), never a browser's
REQUEST_HEADERS = dict(PIPELINE_HEADERS)
# the first read walks every issue from July 2001 (measured 2026-12-25: about 1,300 requests for 2021 to 2026 and two
# for each of about 1,040 archive issues); a weekly read asks about a dozen
MAX_REQUESTS = 6000

HOST = "rules.ks.gov"
COLLECTION = "29b1a920-facc-44b1-89b2-a5ef675bf1bc"
API = f"https://{HOST}/api/policy-library-public/collections/{COLLECTION}"
COLLECTION_URL = f"{API}/sections"
DOCUMENTS = f"https://{HOST}/policy-library-documents/"
ARCHIVE = "Kansas Register Archive 1982-2020"
NEW_FROM = 2021                         # volumes listed in the collection itself, their notices one document each
ARCHIVE_FROM = 2001                     # the archive volumes listed
FIRST_ARCHIVE_ISSUE = date(2001, 7, 5)  # Volume 20, Issue 27: the first archive issue whose PDF holds the text itself
SETTLE_DAYS = 14
DEPARTMENT = "Kansas Department of Health and Environment"
TITLE_WORDS = "Water Pollution"
HTML_TYPE = "text/html"
WORD_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_TYPE = "application/pdf"
HASH = re.compile(r"[0-9a-f]{64}")
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
VOLUME = re.compile(r"Volume (\d{1,2}) - (\d{4})")
# an issue's name; after its date the archive gives its pages ("- Pages 157-180") or, for a supplement, its subject
# ("- July 2015 Forfeitures", "- Corporations Forfeited July 2012")
ISSUE = re.compile(r"Issue (\d{1,2}[A-Z]?) - ([A-Z][a-z]+)\.? (\d{1,2}), (\d{4})(?: - .{1,80})?")
MONTHS = {m: i for i, m in enumerate(("January", "February", "March", "April", "May", "June", "July", "August",
                                      "September", "October", "November", "December"), 1)}

# BLM's national PLSS layer of sections (its service description, read 2026-12-25: "the sections and other types of
# divisions that divide the PLSS Townships ... North American Datum of 1983"); FRSTDIVID is "<PLSSID>SN<section>",
# PLSSID "KS" + meridian "06" + township (three digits and a fraction digit) + direction + range (the same) + direction
# + a duplicate digit, e.g. KS060160S0130E0SN05 for section 5 of T16S R13E.
PLSS = "https://gis.blm.gov/arcgis/rest/services/Cadastral/BLM_Natl_PLSS_CadNSDI/MapServer/2"
PLSS_CHUNK = 100
PLSS_FIELDS = ("FRSTDIVID",)

NOTICE_HEAD = re.compile(r"Public\s+Notices?\s+No\.?:?\s*(KS-(?:[A-Z]+-){0,2}\d{2}-\d{1,4}(?:\s*/\s*\d{1,4})?)")
AG = re.compile(r"KS-AG-")
# the closing paragraph of a notice: its first words, in every form read (2001 to 2026)
CLOSING = re.compile(r"(?:Persons|Anyone)\s+wishing\s+to\s+comment|All\s+comments\s+regarding|Written\s+comments\s+on",
                     re.I)
DASH = "-\u2010\u2011\u2012\u2013\u2014"     # a hyphen, or a dash the notice sets in its place ("A\u2013SHCY-H002")
# a state livestock permit's number: A, its basin and county letters, a letter or two and its serial ("A-MCLY-M001";
# older ones "A-SHDK-BA67", "A-ARSG-M02"); a blank the page sets after a hyphen ("A- VEMG-H010") is read away
PERMIT_LINE = re.compile(rf"Kansas\s+Permit\s+No\.?:?\s*(A[{DASH}]\s?[A-Z]{{4}}[{DASH}][A-Z]{{1,2}}\d{{2,4}})\b")
# a "Kansas Permit No." line, stated unless its number is another program's (municipal M-, industrial I-, ...): a
# notice whose heading the page split is never counted as a livestock entry
PERMIT_WORDS = re.compile(r"Kansas\s+Permit\s+No(?!\.?:?\s*[B-Z]\s?[-\u2013]\s?[A-Z0-9]{2,4}[-\u2013])", re.I)
FEDERAL = re.compile(r"Federal\s+Permit\s+No\.?:?\s*(KS\s?-?\s?\d{7})\b")
HEADER_CELLS = ("Name and Address of Applicant", "Legal Description", "Receiving Water")
# the form of a swine facility's application (K.A.R. 28-18a): two cells a row, the applicant beside the owner of the
# property (never read), then the legal description beside the receiving water
HEADER_OWNER = ("Name and Address of Applicant", "Owner of Property Where Facility Will Be Located")
HEADER_LEGAL = ("Legal Description", "Receiving Water")
# a street line: a house number, a post office box, a box, a rural route or highway contract, a line naming a road
# ("E. Example Creek Rd. and S. Example Rd."), or a street with a number in its line ("Farm 2: 100 Example Ave."; a
# name's "Dr." or "Lane" alone is no street); or a place described instead of a street ("Northwest corner of the
# intersection of ...", "2 miles north of ...")
STREET = re.compile(r"^(?:\d|P\.?\s*O\.?\s*Box|Box\s|Post\s+Office|Route\s|Rt\.?\s|R\.?\s*R\.?\s|Rural\s+Route|HC\s|H\.?C\.?R|"
                    r"(?:North|South|East|West|NE|NW|SE|SW)\w*\s+corner\b|Intersection\b|Corner\s+of\b|\d+(?:\.\d+)?\s+miles?\b|"
                    r".*\b(?:Rd|Road|Hwy|Highway|Blvd)\b\.?(?:\s|,|$)|"
                    r".*\d.*\b(?:St|Street|Ave|Avenue|Ln|Lane|Dr|Drive|Trl|Trail|Terr|Ter|Pkwy)\b)",
                    re.I)
# a name line that reads as a facility or site (the operation's own name) rather than a person: one of these words, a
# company's form, or a site's number ("#2")
FACILITY = re.compile(
    r"\b(?:Farms?|Feed\s*yards?|Feed\s*lots?|Feeders?|Feeding|Dairy|Dairies|Cattle|Pork|Ranch(?:es)?|Swine|Hogs?|Pigs?|Sows?|"
    r"Site|Sites|Livestock|Poultry|Eggs?|Turkeys?|Holsteins|Jerseys|Genetics|Pullets|Nursery|Finish(?:er|ers|ing)|"
    r"Barns?|Pens|Yards?|Units?|Washout|Wash|Kennels?|Purebreds|Show\s*pigs?|Starters|Calves|Heifers?|Ventures?|"
    r"Services|Industries|Enterprises|Operations?|Partners(?:hip)?|Associat(?:es|ion)|Brothers|Bros|Sons|Family|"
    r"Company|Co|Corp(?:oration)?|Inc|Incorporated|LLC|L\.L\.C|LLP|LP|L\.P|Ltd|LTD|Trust|AgriBusiness|Agri|Ag|"
    r"Land|Acres|Ridge|Hill|Hills|Creek|Valley|Prairie|Place|Flats|Station|University|College|Commission|Market|"
    r"Auction|Sale|Barn)\b|#\s*\d", re.I)
TOWN_LINE = re.compile(r",?\s*(?:KS|Kansas|[A-Z]{2})\.?\s+\d{5}(?:-\d{4})?\s*$")
ZIP_ALONE = re.compile(r"\d{5}(?:-\d{4})?")     # an archive page sets a town's ZIP code on a line of its own
# where an archive entry's legal description begins: a quarter ("NW/4", "S/2"), "All of", "Part(s) of", a section
LEGAL_START = re.compile(r"(?:^|\s)(?:[NSEW]{1,2}\s?/\s?[24]\b|All\s+of\b|Parts?\s+of\b|Sec(?:tion|\.)\s*\d)", re.I)
# a receiving water the page set on a legal line's end
BASIN_BESIDE = re.compile(r",?\s+((?:[A-Z][a-z]+\s+){1,4}River\s+Basin)$")
COUNTY = re.compile(r"\b([A-Z][A-Za-z]+)\s+County\b")
SECTION = re.compile(r"\bSec(?:tion|\.)?\s*(\d{1,2})\b", re.I)
TOWNSHIP = re.compile(r"\bT(?:ownship)?\.?\s*(\d{1,2})\s*S\b", re.I)
RANGE = re.compile(r"\bR(?:ange)?\.?\s*(\d{1,2})\s*([EW])\b", re.I)
HEAD = r"(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)"
# a kind ends at a comma or semicolon (never one inside a number), a sentence's end or a new sentence (a capitalized
# word: "pounds There will be ..."), "OR", the next count ("10,000 head"), a connector before a number or a capacity
# ("and 30 head", "to a maximum of", "for a total of", "with an associated", "from the previous"), "and two (2) head",
# a verb ("has been withdrawn", "to be permitted") or "by adding"; "up to 70 pounds" stays in the kind; a count
# written in words ("seven (7) head") is not read
ANIMALS = re.compile(HEAD + r"\s+head\s*\(\s*" + HEAD + r"\s+animal\s+units?\s*\)\s+of\s+(.+?)"
                     r"(?=,(?!\d)|;|\.(?:\s|$)|$|\s+(?!Pounds?\b)(?-i:[A-Z][a-z])|\s+(?-i:OR)\b|\s+\d[\d,.]*\s+head\b|"
                     r"(?<!\bup)\s+to\s+(?:a\s+(?:maximum|capacity)\s+of\s+)?\d|\s+(?:and|or|from)\s+\d|"
                     r"\s+(?:and|or|for|with|from|by|to)\s+(?:an?\s+|the\s+)?(?:associated|maximum|total|capacity|"
                     r"facility|previous)\b|\s+and\s+\w+\s+\(\d|\s+(?:has|have|is|are|was|were|will)\s|"
                     r"\s+by\s+adding\b|\s+to\s+be\s)", re.I)
TOTAL_BEFORE = re.compile(r"total\s+of\s+$", re.I)
TOTAL = re.compile(r"total\s+of\s+(?:" + HEAD + r"\s+head\s*\(\s*)?" + HEAD + r"\s+animal\s+units", re.I)
# where the proposed action's words end: " for ", a comma, semicolon or colon before a blank, a sentence's end, the
# words that open the capacity or the change, or the first number; trailing small words are then dropped
ACTION_END = re.compile(r"\s+for\s+|[,;:](?=\s|$)|\.(?:\s|$)|\s+(?:to\s+a\s+(?:maximum|capacity)|with\s+(?:a|the)\s+|"
                        r"from\s+a\s+|consisting\s+of|to\s+change)\b|\s\(?\d")
ACTION_TAIL = re.compile(r"(?:\s+(?:of|to|a|an|the|with|from|at|by|and|in))+$", re.I)
ACTION_MAX = 160
KIND_FAMILY = {"cattle": "cattle", "beef": "cattle", "dairy": "cattle", "mature": "cattle", "cows": "cattle",
               "cow": "cattle", "calves": "cattle", "heifers": "cattle", "steers": "cattle", "bulls": "cattle",
               "veal": "cattle", "swine": "swine", "hogs": "swine", "pigs": "swine", "sows": "swine",
               "nursery": "swine", "chickens": "poultry", "turkeys": "poultry", "poultry": "poultry",
               "broilers": "poultry", "layers": "poultry", "ducks": "poultry", "laying": "poultry",
               "horses": "other", "sheep": "other", "goats": "other", "lambs": "other"}
# page furniture an archive issue's text carries where a column or page breaks inside a notice
FURNITURE = re.compile(r"Kansas\s+Secretary\s+of\s+State\s+\d{4}|^Vol\.\s*\d+,\s*No\.\s*\d+|Kansas\s+Register\s*$|"
                       r"^(?:Notices?|Notice/Requests? for Comments|Hearing|Regulations)\s*\d*\s*Kansas Register|"
                       r"^\d{1,4}\s*Kansas\s+Register|^Kansas\s+Register\s*\d{1,4}$|^Doc\.\s*No\.\s*\d+|^\(continued\)$", re.I)
SCAN_SHARE = 0.5                        # an archive PDF most of whose pages are one large picture is a scan
SCAN_PIXELS = 2_000_000

# notes and left-out reasons (fixed words)
ISSUES_READ = "issues read this run"
ISSUES_KEPT = "issues kept from the saved read"
ISSUES_SCANNED = "archive issues of page scans (not read)"
DOCUMENTS_READ = "notices read this run"
NOTICES_PDF = "notices read from a PDF alone (no name read)"
PERMITS_CARRIED = "permits carried from the saved read"
POINTS_KEPT = "points from BLM's section layer"
POINTS_REUSED = "points kept from the saved read"
NO_SECTION = "legal descriptions naming no single section, township and range"
NO_FEATURE = "sections with no feature in BLM's layer"
SEVERAL_FEATURES = "sections with more than one feature in BLM's layer"
OUTSIDE = "section centers outside the county the notice names"
NO_COUNTY = "entries naming no county"
COUNTY_WORDS = {COUNTIES.OUTSIDE_COUNTY: OUTSIDE, COUNTIES.COUNTY_NOT_FOUND: "county names not found",
                COUNTIES.NO_COUNTY_FILE: "no county outlines", COUNTIES.NO_COUNTY_NAMED: NO_COUNTY,
                COUNTIES.NO_USABLE_OUTLINE: "county outlines not usable"}
NOT_AN_ENTRY = "entries not of the known form"
LINK_LEFT_OUT = "record links left out (the document's address reads as a telephone number)"
NO_PERMIT = "entries with no Kansas permit number"
EXTRA_PERMIT = "second Kansas permit numbers inside one entry"
ARCHIVE_KEPT = "archive volumes kept from the saved read"
KIND_OTHER = "animal kinds outside the family table"
KIND_TWICE = "entries naming one animal kind twice (animals not read)"
ARCHIVE_NO_NAME = "archive entries (no name read: the page wraps the cells' lines)"
NAMED = "entries naming a facility or site beside the applicant"
STOPPED = STOPPED_NOTE                  # "read stopped before the end ({why})"
ISSUES_LEFT = "issues left for the next run"
VOLUMES_LEFT = "volumes left for the next run (not listed)"
ISSUES_IN_VOLUMES = "archive issues in the volumes read whole"   # of every run so far: carried from the saved read
TERM_NOTICE = "permits with a term from a notice that issues or reissues them"
TERM_TERMINATION = "permits whose latest notice proposes termination"
TERM_NONE = "permits with no notice that issues or reissues them"

# the term (module docstring)
TEN_YEARS_FROM = date(2025, 7, 1)       # K.S.A. 65-166a(b) as amended (L. 2025, ch. 20, sec. 1): 10 years from issuance
STARTS_TERM = ("new", "reissue", "modify_reissue", "other")
SENTENCE_SPLIT = re.compile(r"(?<!\bNo)(?<!\bNos)(?<!\bSec)(?<!\b[A-Z])\.\s+(?=[A-Z(])")


# ------------------------------------------------------------------ dates and names

def issue_date(name) -> date | None:
    """The date of an issue's name ("Issue 51 - December 17, 2026", "Issue 6 - February 11, 2010 - Pages 157-180")."""
    m = ISSUE.fullmatch(name.strip()) if isinstance(name, str) else None
    if not m or m.group(2) not in MONTHS:
        return None
    try:
        return date(int(m.group(4)), MONTHS[m.group(2)], int(m.group(3)))
    except ValueError:
        return None


def line(text: str) -> str:
    return " ".join(text.replace("﻿", "").replace("\xa0", " ").split())


# ------------------------------------------------------------------ documents as blocks

class Blocks(HTMLParser):
    """An HTML notice as blocks: ("p", text) for a paragraph and ("table", rows), each row a list of cells and each
    cell a list of lines (a <br> ends one). Styles, scripts and the head are skipped."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.skip = [], 0
        self.para = None
        self.rows = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head", "title"):
            self.skip += 1
        elif tag == "table":
            self.rows = []
        elif tag == "tr" and self.rows is not None:
            self.rows.append([])
        elif tag in ("td", "th") and self.rows is not None:
            if not self.rows:
                self.rows.append([])
            self.cell = [""]
            self.rows[-1].append(self.cell)
        elif tag == "br":
            if self.cell is not None:
                self.cell.append("")
            elif self.para is not None:
                self.para.append(" ")
        elif tag == "p" and self.cell is None:
            self.para = []
        elif tag == "p" and self.cell is not None and self.cell[-1]:
            self.cell.append("")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head", "title"):
            self.skip = max(0, self.skip - 1)
        elif tag in ("td", "th"):
            if self.cell is not None:
                self.cell[:] = [x for x in (line(v) for v in self.cell) if x]
            self.cell = None
        elif tag == "table" and self.rows is not None:
            self.blocks.append(("table", self.rows))
            self.rows = None
        elif tag == "p" and self.para is not None and self.cell is None:
            t = line("".join(self.para))
            if t:
                self.blocks.append(("p", t))
            self.para = None

    def handle_data(self, data):
        if self.skip:
            return
        if self.cell is not None:
            self.cell[-1] += data
        elif self.para is not None:
            self.para.append(data)


def html_blocks(body: bytes) -> list:
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as e:
        raise ReadError("malformed", "a notice is not UTF-8 text") from e
    p = Blocks()
    p.feed(text)
    p.close()
    return p.blocks


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
WORD_MAX = 20_000_000


def _word_lines(p) -> list[str]:
    out = [""]
    for el in p.iter():
        if el.tag == W + "t":
            out[-1] += el.text or ""
        elif el.tag in (W + "br", W + "cr"):
            out.append("")
        elif el.tag == W + "tab":
            out[-1] += " "
    return [x for x in (line(v) for v in out) if x]


def word_blocks(body: bytes) -> list:
    """A Word notice (word/document.xml of the file) as the same blocks: a paragraph's lines joined by blanks; a
    table's rows of cells, each cell's paragraphs and line breaks its lines. A file that is not such a zip fails the
    read (malformed)."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            info = z.getinfo("word/document.xml")
            if info.file_size > WORD_MAX:
                raise ReadError("too_large", "a notice's Word text is over its size limit")
            root = ElementTree.fromstring(z.read(info))
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, OSError) as e:
        raise ReadError("malformed", "a notice's Word file could not be read") from e
    body_el = root.find(W + "body")
    if body_el is None:
        raise ReadError("malformed", "a notice's Word file has no body")
    blocks = []
    for el in body_el:
        if el.tag == W + "p":
            t = " ".join(_word_lines(el))
            if t:
                blocks.append(("p", t))
        elif el.tag == W + "tbl":
            rows = []
            for tr in el.findall(W + "tr"):
                rows.append([[x for p in tc.findall(W + "p") for x in _word_lines(p)] for tc in tr.findall(W + "tc")])
            blocks.append(("table", rows))
    return blocks


# ------------------------------------------------------------------ entries

def action_of(text: str) -> str | None:
    """The proposed action as the entry writes it: its first sentence up to ACTION_END ("The proposed action is to
    reissue an existing state permit", "This is a new permit"), small words left trailing dropped, at most ACTION_MAX
    characters; None for none."""
    t = line(text)
    if not t:
        return None
    m = ACTION_END.search(t)
    a = ACTION_TAIL.sub("", (t[:m.start()] if m else t).strip())
    return a[:ACTION_MAX].rstrip() or None


def number(v: str):
    """A count as written with its thousands separators dropped: an int, or a float where it has decimals."""
    v = v.replace(",", "")
    return float(v) if "." in v else int(v)


def animals_of(text: str) -> tuple[list, object]:
    """([{label, kind, count}], animal_units_as_written) from the entry's paragraph (module docstring)."""
    t = line(text)
    out, kinds, names = [], [], []
    for m in ANIMALS.finditer(t):
        if TOTAL_BEFORE.search(t, 0, m.start()):
            continue                    # the total ("for a total of 21,652 head (5,884 animal units) of swine")
        kind = re.sub(r"\s+(?:that|which|who)$", "", line(m.group(3)).rstrip("."))
        out.append({"label": "head", "kind": kind, "count": number(m.group(1))})
        out.append({"label": "animal units", "kind": kind, "count": number(m.group(2))})
        kinds.append(number(m.group(2)))
        names.append(kind)
    if len(set(names)) < len(names):    # one kind named twice (a capacity before and after a change): none is read
        return None, None
    total = TOTAL.search(t)
    if total:
        units = number(total.group(2))
    elif len(kinds) == 1:
        units = kinds[0]
    else:
        units = None
    return out, units


def name_of(cell: list[str]) -> tuple[str | None, bool]:
    """(the facility's name, True) when the applicant cell names two or more before its street line and one of them
    reads as a facility or site (FACILITY): the first such line; else (None, False). A cell with one name (the
    applicant alone), or whose names all read as persons, gives no name; no other line is ever returned."""
    lines = [x for x in cell if x]
    street = next((i for i, x in enumerate(lines) if i and (STREET.match(x) or TOWN_LINE.search(x))), None)
    if street is None or street < 2:    # no street line found, or one name before it: no name is read
        return None, False
    for x in lines[:street]:
        if FACILITY.search(x) and not re.match(r"(?:c/o|attn)\b", x, re.I):
            return x, True
    return None, False


def legal_of(text: str) -> tuple[str | None, str | None]:
    """(point_words, county): the legal description before its county, and "<Name> County", as written."""
    t = line(text)
    m = None
    for m in COUNTY.finditer(t):
        pass
    if not m:
        return (t.rstrip(", ") or None), None
    words = t[:m.start()].rstrip(" ,;")
    return words or None, f"{m.group(1)} County"


def section_id(words: str | None) -> str | None:
    """BLM's FRSTDIVID of the one section the words name (module docstring), or None."""
    if not words:
        return None
    secs = {int(s) for s in SECTION.findall(words)}
    towns = {int(s) for s in TOWNSHIP.findall(words)}
    ranges = {(int(r), d.upper()) for r, d in RANGE.findall(words)}
    if len(secs) != 1 or len(towns) != 1 or len(ranges) != 1:
        return None
    (sec,), (town,), ((rng, rdir),) = secs, towns, ranges
    if not (1 <= sec <= 36 and 1 <= town <= 35 and 1 <= rng <= 43):
        return None
    return f"KS06{town:03d}0S{rng:03d}0{rdir}0SN{sec:02d}"


def federal_of(text: str) -> tuple[str | None, str | None]:
    """(as written, federal form) of the entry's "Federal Permit No."."""
    m = FEDERAL.search(text)
    if not m:
        return None, None
    return line(m.group(1)), re.sub(r"[\s-]", "", m.group(1)).upper()


def _sentences(rest: str) -> list[str]:
    t = re.sub(r"^(?:Kansas\s+)?Permit\s+No\.?:?\s*\S+\s*", "", line(rest))
    return SENTENCE_SPLIT.split(t)[:3]


def _sentence_class(s: str) -> str | None:
    low = s.lower()
    if re.search(r"correction to public notice|re-public notice|being re-?noticed|previous public notice had", low):
        return None                     # a correction or a re-notice sentence names no action of its own
    if "terminat" in low:
        return "terminate"
    if re.search(r"\bcertification\b", low) and not re.search(r"\bpermit\b", low):
        return "certification"
    renew = re.search(r"reissu|renew|re-issu", low)
    if re.search(r"nutrient (?:management|utilization) plan|\bnmp\b|\bnup\b", low) and not renew \
            and not re.search(r"\bnew permit\b|issue a new|modify (?:and reissue|the (?:current|existing) "
                              r"(?:state/)?npdes permit and)", low):
        return "nmp_update"
    if re.search(r"\bapplication\b", low) and not renew and not re.search(r"modif", low):
        return "application"
    if renew:
        return "modify_reissue" if re.search(r"modif|expan|increase|change|amend|\badd", low) else "reissue"
    if re.search(r"\bnew permit\b|issue a new|issue an? (?:state|npdes|state/npdes|federal|kansas) permit|"
                 r"new (?:state|npdes|state/npdes|federal) permit|new facility|proposed facility", low):
        return "new"
    if re.search(r"no change .{0,80}previous permit", low) and not re.search(
            r"modif|expan|amend|transfer|increase|\badd|downsiz|reduc", low):
        return "reissue"
    if re.search(r"this is a (?:proposed )?permit\b|permit is being issued|first-time permit|this permit is for\b", low):
        return "new"
    if re.search(r"modif|expan|amend|change|transfer|increase|\badd|downsiz|update to the|reduc|revised permit", low):
        return "modify"
    return None


def action_class(rest: str) -> str:
    """The class of the entry's proposed action: the first of its first three sentences that names one decides
    (module docstring, "The term"); "other" where none does."""
    for s in _sentences(rest):
        c = _sentence_class(s)
        if c:
            return c
    return "other"


def federal_kind(rest: str, federal: str | None) -> bool:
    """True for a federal (NPDES) permit: the entry gives a federal number or names an NPDES or federal permit."""
    return bool(federal) or bool(re.search(r"npdes|federal", " ".join(_sentences(rest)).lower()))


def term_years(e: dict) -> int:
    """Five years, or 10 for a state permit noticed from TEN_YEARS_FROM (module docstring, "The term")."""
    return 5 if (e["fed_kind"] or e["date"] is None or date.fromisoformat(e["date"]) < TEN_YEARS_FROM) else 10


def entry(notice: str, cells: list, permit_text: str, rest: str, meta: dict) -> dict | str:
    """One entry, or the fixed word it is left out under."""
    if len(cells) != 3 or not cells[0] or not cells[1]:
        return NOT_AN_ENTRY
    m = PERMIT_LINE.search(permit_text)
    if not m:
        return NO_PERMIT
    permit = re.sub(r"\s", "", re.sub(f"[{DASH}]", "-", m.group(1)))
    name, named = name_of(cells[0])
    words, county = legal_of(" ".join(cells[1]))
    fed_written, fed = federal_of(permit_text)
    animals, units = animals_of(rest)
    twice = animals is None
    animals = animals or []
    return {"permit": permit, "notice": re.sub(r"\s+", "", notice), "date": meta["date"], "archive": meta.get("archive", False),
            "issue": meta["issue"], "url": meta.get("url"), "name": name, "named": named, "county": county,
            "words": words, "water": line(" ".join(cells[2])) or None, "federal_written": fed_written,
            "federal": fed, "action": action_of(rest), "animals": animals, "units": units, "twice": twice,
            "cls": action_class(rest), "fed_kind": federal_kind(rest, fed)}


def _cells_text(row) -> str:
    return " ".join(" ".join(c) for c in row)


def _row_words(row) -> tuple:
    return tuple(" ".join(c).strip() for c in row)


def _entries_in_rows(notice: str, rows: list, meta: dict, dropped: Counter) -> tuple[list, int]:
    """(entries, stated) of one KS-AG notice's table rows, across its tables (a page may split a table). An entry is a
    row of three cells and the rows after it up to the next such row; each "Kansas Permit No." line is stated once and
    is either the entry's (its first) or left out (a second one inside the entry, or one with no cells before it)."""
    out, stated, cur = [], 0, None

    def close():
        if cur is None or not cur["stated"]:
            return
        e = entry(notice, cur["cells"], cur["permit"], " ".join(cur["rest"]), meta)
        if isinstance(e, str):
            dropped[e] += 1
        else:
            out.append(e)
        if cur["stated"] > 1:
            dropped[EXTRA_PERMIT] += cur["stated"] - 1

    expect = None                               # after a two-cell header: "owner" or "legal"
    for row in rows:
        row = [c for c in row if c is not None]
        words = _row_words(row)
        if not row or words == HEADER_CELLS:
            continue
        if words == HEADER_OWNER:
            expect = "owner"
            continue
        if words == HEADER_LEGAL:
            expect = "legal"
            continue
        if len(row) == 2 and expect == "owner":
            close()                             # the owner's cell (row[1]) is never read
            cur, expect = {"cells": [row[0], [], []], "permit": "", "rest": [], "stated": 0}, None
            continue
        if len(row) == 2 and expect == "legal" and cur is not None and not cur["cells"][1]:
            cur["cells"][1], cur["cells"][2], expect = row[0], row[1], None
            continue
        expect = None
        text = _cells_text(row)
        k = len(PERMIT_WORDS.findall(text))
        stated += k
        if len(row) == 3:
            close()
            cur = {"cells": row, "permit": "", "rest": [], "stated": k}
            if k:
                cur["permit"] = text
        elif cur is None or len(row) != 1:
            dropped[NOT_AN_ENTRY] += k          # a permit line with no cells before it, or in a row of another form
        else:
            cur["stated"] += k
            if k and not cur["permit"]:
                cur["permit"] = text
            elif cur["permit"]:
                cur["rest"].append(text)
    close()
    return out, stated


def entries_in_blocks(blocks: list, meta: dict, dropped: Counter) -> tuple[list, int]:
    """(entries, stated count) of a notice's blocks (module docstring, Which entries are read)."""
    out, stated, notice, rows = [], 0, None, []

    def flush():
        nonlocal out, stated
        if notice is not None:
            e, s = _entries_in_rows(notice, rows, meta, dropped)
            out += e
            stated += s

    for kind, val in blocks:
        if kind == "p":
            m = NOTICE_HEAD.search(val)
            if m:
                flush()
                notice, rows = (m.group(1) if AG.search(m.group(1)) else None), []
            elif notice is not None and CLOSING.search(val):
                flush()
                notice, rows = None, []
        elif kind == "table" and notice is not None:
            rows.extend(val)
    flush()
    return out, stated


# ------------------------------------------------------------------ the archive's text

HEADER_LINE = re.compile(r"^Name\s+and\s+Ad+ress\b", re.I)
HEADER_WORDS = re.compile(r"^(?:Name\s+and\s+Address|of\s+Applicant|Legal|Description|Receiving|Water|Legal\s+Description|"
                          r"Receiving\s+Water|Legal\s+Receiving|Description\s+Water|Legal\s+Description\s+Receiving\s+Water|"
                          r"Owner\s+of\s+Property\s+Where|Facility\s+Will\s+Be\s+Located)$", re.I)
OWNER_WORDS = re.compile(r"^Owner\s+of\s+Property\b", re.I)


def pdf_text(body: bytes) -> tuple[str | None, bool]:
    """(the PDF's text, True when it is a scan): pypdf's text of every page; a PDF most of whose pages carry one large
    picture is a scan (its text is OCR) and its text is not returned. A file pypdf cannot read fails the read. pypdf's
    own warnings (a font it cannot parse whole) name parts of the document, so they are not logged."""
    log = logging.getLogger("pypdf")
    level = log.level
    log.setLevel(logging.CRITICAL + 1)
    try:
        return _pdf_text(body)
    finally:
        log.setLevel(level)


def _pdf_text(body: bytes) -> tuple[str | None, bool]:
    import pypdf
    try:
        reader = pypdf.PdfReader(io.BytesIO(body))
        pages = list(reader.pages)
        scanned = 0
        for pg in pages:
            xo = (pg.get("/Resources") or {}).get("/XObject") or {}
            xo = xo.get_object() if hasattr(xo, "get_object") else xo
            for k in list(xo.keys()) if hasattr(xo, "keys") else []:
                o = xo[k].get_object()
                if o.get("/Subtype") == "/Image" and int(o.get("/Width", 0)) * int(o.get("/Height", 0)) > SCAN_PIXELS:
                    scanned += 1
                    break
        if pages and scanned >= SCAN_SHARE * len(pages):
            return None, True
        return "\n".join((pg.extract_text() or "") for pg in pages), False
    except ReadError:
        raise
    except Exception as e:      # pypdf's own failures have many classes: the file is not one to read
        raise ReadError("malformed", "an issue's PDF could not be read") from e


def _join(lines: list[str]) -> str:
    """Lines of an archive issue as one text: a line ending in a letter and a hyphen before a line opening with a small
    letter is joined without the hyphen (the typesetter's), any other with a blank."""
    out = ""
    for x in lines:
        if out.endswith("-") and len(out) > 1 and out[-2].isalpha() and x[:1].islower():
            out = out[:-1] + x
        else:
            out = f"{out} {x}" if out else x
    return out


def _text_entry(notice: str, head: list[str], permit_text: str, rest: list[str], meta: dict,
                owner: bool = False) -> dict | str:
    """An archive entry from its lines: the applicant's lines (and, in the form with the owner of the property beside
    the applicant, the owner's) end where the legal description begins (LEGAL_START, the first line after the last town
    line, or after the first line where the page gives none, that opens a quarter, "All of", "Part of" or names a
    section); the legal description ends at the line holding
    "County"; the receiving water is the rest. The applicant's and the owner's lines are never read. A legal line the
    page set beside the receiving water ("SE/4 of Section 17, Example River Basin") gives the basin to the receiving
    water. An entry without one of the three parts is not of the known form."""
    # the legal description begins after the last town line (the applicant's, or the owner's after it), so a name or
    # street that holds a legal word ("Section Eight Farms") is never read as one
    towns = [i for i, x in enumerate(head) if TOWN_LINE.search(x) or (i and ZIP_ALONE.fullmatch(x))]
    start = next((i for i, x in enumerate(head) if i and i > max(towns, default=-1) and LEGAL_START.search(x)), None)
    if start is None:
        return NOT_AN_ENTRY
    after = head[start:]
    end = next((i for i, x in enumerate(after) if COUNTY.search(x) or re.fullmatch(r"County,?", x)), None)
    if end is None:
        return NOT_AN_ENTRY
    legal, water = list(after[:end + 1]), list(after[end + 1:])
    for i, x in enumerate(legal):
        m = BASIN_BESIDE.search(x)
        if m and not water:
            legal[i], water = x[:m.start()].rstrip(" ,"), [m.group(1)]
    if not water:
        return NOT_AN_ENTRY
    cells = [head[:start], legal, water]
    if rest and FEDERAL.match(rest[0]):         # the federal number set on the line below the Kansas one
        permit_text, rest = f"{permit_text} {rest[0]}", rest[1:]
    e = entry(notice, cells, permit_text, _join(rest), meta)
    if isinstance(e, dict):
        e["name"], e["named"] = None, False     # a page's text wraps a cell's lines: no name is read (docstring)
    return e


def entries_in_text(text: str, meta: dict, dropped: Counter) -> tuple[list, int]:
    """(entries, stated count) of an archive issue's text: each KS-AG notice from its heading to the next notice
    heading or its closing paragraph; page furniture lines dropped; each entry from a "Name and Address" header line to
    the next."""
    lines = [x for x in (line(v) for v in text.splitlines()) if x]
    # a heading the page broke after "No." ("Public Notice No." / "KS-Q-13-001/004") is joined to its number
    for i in range(len(lines) - 1):
        if re.fullmatch(r"Public\s+Notices?\s+No\.?:?", lines[i]):
            lines[i], lines[i + 1] = f"{lines[i]} {lines[i + 1]}", ""
    lines = [x for x in lines if x]
    out, stated, notice, block = [], 0, None, []

    def flush():
        nonlocal out, stated
        if notice is None:
            return
        body = [x for x in block if not FURNITURE.search(x)]
        stated += sum(len(PERMIT_WORDS.findall(x)) for x in body)
        starts = [i for i, x in enumerate(body) if HEADER_LINE.match(x)]
        for k, i in enumerate(starts):
            seg = body[i:starts[k + 1] if k + 1 < len(starts) else len(body)]
            owner = any(OWNER_WORDS.match(x) for x in seg[:6])
            seg = [x for x in seg if not HEADER_WORDS.match(x) and not HEADER_LINE.match(x)]
            p = next((j for j, x in enumerate(seg) if PERMIT_WORDS.search(x)), None)
            if p is None:
                continue
            # a second "Kansas Permit No." on the entry's permit line or in its paragraph: stated, and left out
            extra = len(PERMIT_WORDS.findall(seg[p])) - 1 + sum(len(PERMIT_WORDS.findall(x)) for x in seg[p + 1:])
            e = _text_entry(notice, seg[:p], seg[p], seg[p + 1:], meta, owner)
            if isinstance(e, str):
                dropped[e] += 1
            else:
                out.append(e)
            dropped[EXTRA_PERMIT] += extra
        first = starts[0] if starts else len(body)
        dropped[NOT_AN_ENTRY] += sum(len(PERMIT_WORDS.findall(x)) for x in body[:first])

    for x in lines:
        m = NOTICE_HEAD.search(x)
        if m:
            flush()
            notice, block = (m.group(1) if AG.search(m.group(1)) else None), []
            continue
        if notice is not None and CLOSING.search(x):
            flush()
            notice, block = None, []
            continue
        if notice is not None:
            block.append(x)
    flush()
    return out, stated


# ------------------------------------------------------------------ the API

def api(ctx, path: str) -> dict:
    body = fetch(ctx, f"{API}/{path}")
    try:
        d = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise ReadError("not_json", "the Register did not answer JSON") from e
    if not isinstance(d, dict):
        raise ReadError("not_json", "the Register's answer is not an object")
    return d


def _items(d: dict, key: str) -> list[dict]:
    v = d.get(key)
    if not isinstance(v, list) or not all(isinstance(x, dict) and isinstance(x.get("name"), str)
                                          and isinstance(x.get("uuid"), str) and UUID.fullmatch(x["uuid"]) for x in v):
        raise ReadError("malformed", "a section of the Register lists items of another form")
    return v


def _field(item: dict, key: str) -> str | None:
    for f in item.get("policyFields") or []:
        if isinstance(f, dict) and f.get("key") == key and isinstance(f.get("value"), str):
            return f["value"]
    return None


def document_of(policy: dict, kinds) -> dict | None:
    """The policy's current version's document of the first of `kinds` it has ({contentType, contentHashSha256})."""
    pol = policy.get("policy")
    if not isinstance(pol, dict):
        raise ReadError("malformed", "a policy of the Register has no body")
    versions = pol.get("policyVersions")
    ver = versions[0] if isinstance(versions, list) and versions and isinstance(versions[0], dict) else {}
    docs = [d for d in (ver.get("accessibleHtmlDocument"), ver.get("originalDocument"), ver.get("previewDocument"),
                        pol.get("originalDocument")) if isinstance(d, dict)]
    for kind in kinds:
        for d in docs:
            if d.get("contentType") == kind and isinstance(d.get("contentHashSha256"), str) \
                    and HASH.fullmatch(d["contentHashSha256"]):
                return d
    return None


def doc_url(d: dict) -> str:
    return f"{DOCUMENTS}{d['contentType']}/{d['contentHashSha256']}"


# ------------------------------------------------------------------ the points

def ring_center(ring) -> tuple[float, float] | None:
    """(lat, lon) of a ring's area centroid (planar, in degrees: a section is a mile across); None for no area."""
    a = cx = cy = 0.0
    pts = [p for p in ring if isinstance(p, list) and len(p) >= 2]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        c = x0 * y1 - x1 * y0
        a += c
        cx += (x0 + x1) * c
        cy += (y0 + y1) * c
    if abs(a) < 1e-12:
        return None
    return round(cy / (3 * a), 6), round(cx / (3 * a), 6)


def ring_area(ring) -> float:
    pts = [p for p in ring if isinstance(p, list) and len(p) >= 2]
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))) / 2


def section_points(ctx, ids) -> dict:
    """{FRSTDIVID: (lat, lon), or the fixed word it has no point under} for the ids, PLSS_CHUNK ids a request."""
    got, out = {}, {}
    ids = sorted(set(ids))
    for i in range(0, len(ids), PLSS_CHUNK):
        chunk = ids[i:i + PLSS_CHUNK]
        q = {"where": "FRSTDIVID IN (" + ",".join(f"'{x}'" for x in chunk) + ")", "outFields": ",".join(PLSS_FIELDS),
             "returnGeometry": "true", "outSR": "4326", "f": "json"}
        body = fetch(ctx, f"{PLSS}/query?" + urlencode(q))
        try:
            d = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            raise ReadError("not_json", "BLM's section layer did not answer JSON") from e
        if not isinstance(d, dict) or "error" in d or not isinstance(d.get("features"), list) \
                or d.get("exceededTransferLimit"):
            raise ReadError("refused", "BLM's section layer answered an error or a page cut short")
        for f in d["features"]:
            a = f.get("attributes") if isinstance(f, dict) else None
            g = f.get("geometry") if isinstance(f, dict) else None
            if not isinstance(a, dict) or a.get("FRSTDIVID") not in chunk or set(a) - set(PLSS_FIELDS):
                raise ReadError("malformed", "BLM's section layer answered a feature not asked for")
            rings = g.get("rings") if isinstance(g, dict) else None
            if not isinstance(rings, list) or not rings:
                raise ReadError("malformed", "a section of BLM's layer has no outline")
            got.setdefault(a["FRSTDIVID"], []).append(max(rings, key=ring_area))
    for x in ids:
        rings = got.get(x, [])
        if not rings:
            out[x] = NO_FEATURE
        elif len(rings) > 1:
            out[x] = SEVERAL_FEATURES
        else:
            c = ring_center(rings[0])
            out[x] = c if c else NO_FEATURE
    return out


# ------------------------------------------------------------------ records

def latest_first(entries: list) -> list:
    return sorted(entries, key=lambda e: (e["date"] or "", notice_key(e["notice"])), reverse=True)


def family_word(kind) -> str | None:
    return KIND_FAMILY.get((kind or "").split(" ")[0].lower()) if isinstance(kind, str) else None


def term_norm(term, terminated: bool) -> dict:
    """norm's term keys (module docstring, "The term") from the latest term-starting entry (date, notice key, years)
    or None, and whether the latest notice proposes termination."""
    start, years = (term[0], term[2]) if term else (None, None)
    if terminated:
        return {"term_basis": "termination", "term_from": start, "term_years": years, "term_end": None}
    if term is None:
        return {"term_basis": "none", "term_from": None, "term_years": None, "term_end": None}
    return {"term_basis": "notice", "term_from": start, "term_years": years,
            "term_end": add_years(date.fromisoformat(start), years).isoformat()}


def record(e: dict, notices: list, point, read_at: str, term=None, terminated: bool = False) -> dict:
    animals = e["animals"]
    fam = family_of({family_word(a["kind"]) for a in animals})
    permit = {"number": e["permit"], "kind_as_written": e["action"]}
    if e["federal_written"]:
        permit["npdes_number_as_written"] = e["federal_written"]
    permit = {k: v for k, v in permit.items() if v is not None}
    links = {"ks_notice": notices if len(notices) > 1 else notices[0]}
    if e["federal"]:
        links["npdes_permit"] = e["federal"]
    lat, lon = point if isinstance(point, tuple) else (None, None)
    return operation(SOURCE_ID, e["permit"], STATE, name_as_written=e["name"], county_as_written=e["county"],
                     lat=lat, lon=lon, point_basis="section" if lat is not None else "none", point_words=e["words"],
                     animals_as_written=animals, animal_units_as_written=e["units"], permits=[permit],
                     dates_as_written={"Publish Date": e["date"]}, receiving_water_as_written=e["water"],
                     record_url=e["url"], link_ids=links, read_at=read_at,
                     norm={"family": fam, "status": "not_stated", "class_as_listed": None,
                           **term_norm(term, terminated)})


def term_of_record(r: dict) -> tuple[object, bool]:
    """(the latest term-starting entry as (date, notice key, years), or None; whether the latest notice proposes
    termination) of a saved record. A saved term has no notice number: its key sorts before any notice's."""
    n = r.get("norm") or {}
    term = (n["term_from"], (-1, -1), n["term_years"]) if n.get("term_from") and n.get("term_years") else None
    return term, n.get("term_basis") == "termination"


def entry_of_record(r: dict) -> tuple[dict, list, object]:
    """(the latest entry, its notice numbers latest first, its point or None) of a saved record."""
    notices = r["link_ids"].get("ks_notice")
    notices = [notices] if isinstance(notices, str) else list(notices or [])
    p = (r["permits"] or [{}])[0]
    e = {"permit": r["source_key"], "notice": notices[0] if notices else "", "date": r["dates_as_written"].get("Publish Date"),
         "issue": None, "url": r["record_url"], "name": r["name_as_written"], "named": r["name_as_written"] is not None,
         "county": r["county_as_written"], "words": r["point_words"], "water": r["receiving_water_as_written"],
         "federal_written": p.get("npdes_number_as_written"), "federal": r["link_ids"].get("npdes_permit"),
         "action": p.get("kind_as_written"), "animals": r["animals_as_written"], "units": r["animal_units_as_written"]}
    point = (r["lat"], r["lon"]) if r["lat"] is not None else None
    return e, notices, point


def usable(saved) -> bool:
    return (isinstance(saved, dict) and saved.get("version") == VERSION and isinstance(saved.get("parts_read"), list)
            and isinstance(saved.get("operations"), list))


CONTACT_FIELDS = ("name", "county", "words", "water", "action")


def build(ctx, new: list, saved_records: list, notes: Counter, dropped: Counter) -> list:
    """The records: each permit from its latest entry (new or saved), its notices' numbers latest first; points kept
    from the saved read for the same section words and county, else asked of BLM's layer for the sections not known."""
    by = {}
    for r in saved_records:
        e, notices, point = entry_of_record(r)
        term, terminated = term_of_record(r)
        # a carried record keeps its point, or its lack of one, while its section words stay the same: BLM's layer
        # is asked only for a new permit's section or a changed one
        by[e["permit"]] = {"entry": e, "notices": notices, "point": point, "saved": True, "keep": True,
                           "term": term, "terminated": terminated}
    known = {(v["entry"]["words"], v["entry"]["county"]): v["point"] for v in by.values() if v["point"]}
    carried = len(by)
    for e in latest_first(new):
        cur = by.get(e["permit"])
        starts = (e["date"], notice_key(e["notice"]), term_years(e)) if e["cls"] in STARTS_TERM and e["date"] else None
        if cur is None:
            by[e["permit"]] = {"entry": e, "notices": [e["notice"]], "point": None, "saved": False, "keep": False,
                               "term": starts, "terminated": e["cls"] == "terminate"}
            continue
        if e["notice"] not in cur["notices"]:
            cur["notices"].append(e["notice"])
        if starts and (cur["term"] is None or starts[:2] > cur["term"][:2]):
            cur["term"] = starts                            # the latest notice that issues or reissues the permit
        old = cur["entry"]
        if (e["date"] or "", notice_key(e["notice"])) >= (old["date"] or "", notice_key(old["notice"])):
            if (e["words"], e["county"]) != (old["words"], old["county"]):
                cur["point"], cur["keep"] = None, False     # another section: asked
            cur["entry"], cur["saved"] = e, False
            cur["terminated"] = e["cls"] == "terminate"     # the latest notice decides a proposed termination
    for v in by.values():
        v["notices"] = sorted(set(v["notices"]), key=notice_key, reverse=True)
    notes[PERMITS_CARRIED] += carried
    # contact text in any value kept is blanked before a record is made (counted): the entry's texts, each animal
    # kind; a record link (a document's address is its content's hash: "/text/html/17746607817f...") that reads as a
    # telephone number is left out, counted on its own
    rows = [{k: v["entry"][k] for k in CONTACT_FIELDS} for v in by.values()]
    clean, blanked = blank_contact_cells(rows, CONTACT_FIELDS)
    for v, c in zip(by.values(), clean):
        v["entry"].update(c)
        for a in v["entry"]["animals"]:
            if reads_as_contact(a.get("kind")):
                a["kind"] = None
                blanked += 1
        if reads_as_contact(v["entry"]["url"]):
            v["entry"]["url"] = None
            notes[LINK_LEFT_OUT] += 1
    if blanked:
        notes[CONTACT_NOTE] += blanked
    # points
    ask = {}
    for v in by.values():
        e = v["entry"]
        if v["keep"]:
            notes[POINTS_REUSED] += v["point"] is not None
            continue
        if (e["words"], e["county"]) in known:
            v["point"] = known[(e["words"], e["county"])]
            notes[POINTS_REUSED] += 1
            continue
        sid = section_id(e["words"])
        if sid is None:
            notes[NO_SECTION] += 1
            continue
        ask.setdefault(sid, []).append(v)
    if ask:
        found = section_points(ctx, ask)
        cache = {}
        for sid, vs in ask.items():
            p = found[sid]
            for v in vs:
                if not isinstance(p, tuple):
                    notes[p] += 1
                    continue
                miss = COUNTIES.county_miss(STATE, v["entry"]["county"], p[0], p[1], cache)
                if miss:
                    notes[COUNTY_WORDS.get(miss, OUTSIDE)] += 1
                    continue
                v["point"] = p
                notes[POINTS_KEPT] += 1
    for v in by.values():
        notes[TERM_TERMINATION if v["terminated"] else TERM_NOTICE if v["term"] else TERM_NONE] += 1
    return [record(v["entry"], v["notices"], v["point"], ctx.read_at, v["term"], v["terminated"]) for v in by.values()]


def notice_key(n: str) -> tuple:
    m = re.search(r"-(\d{2})-(\d{1,4})", n or "")
    return (int(m.group(1)), int(m.group(2))) if m else (-1, -1)


# ------------------------------------------------------------------ the read

def probe(ctx) -> dict:
    return {}


def _settled(d: date, read_at: str) -> bool:
    today = datetime.strptime(read_at[:10], "%Y-%m-%d").date()
    return (today - d).days > SETTLE_DAYS


def read_new_issue(ctx, iss: dict, d: date, dropped: Counter, notes: Counter) -> tuple[list, int]:
    """The entries of one issue from 2021 on: its KDHE water-permit notices."""
    sec = api(ctx, f"sections/{iss['uuid']}")
    policies = list(_items(sec, "childPolicies")) if sec.get("childPolicies") else []
    for s in _items(sec, "childSections") if sec.get("childSections") else []:
        if s["name"].strip().lower().startswith("notice"):
            n = api(ctx, f"sections/{s['uuid']}")
            policies += _items(n, "childPolicies") if n.get("childPolicies") else []
    out, stated = [], 0
    for p in policies:
        if _field(p, "department") != DEPARTMENT or TITLE_WORDS not in p["name"]:
            continue
        pol = api(ctx, f"policies/{p['uuid']}")
        doc = document_of(pol, (HTML_TYPE, WORD_TYPE, PDF_TYPE))
        if doc is None:
            raise ReadError("malformed", "a notice of the Register has no document of a known type")
        body = fetch(ctx, doc_url(doc))
        link = doc if doc["contentType"] in (HTML_TYPE, PDF_TYPE) else document_of(pol, (PDF_TYPE,))
        meta = {"date": d.isoformat(), "issue": iss["uuid"], "url": doc_url(link) if link else None}
        if doc["contentType"] == PDF_TYPE:      # a notice with a PDF alone: read as an archive issue's text is
            text, scanned = pdf_text(body)
            if scanned:
                raise ReadError("malformed", "a notice of the Register is a page scan")
            meta["archive"] = True
            e, s = entries_in_text(text, meta, dropped)
            notes[NOTICES_PDF] += 1
        else:
            e, s = entries_in_blocks(html_blocks(body) if doc["contentType"] == HTML_TYPE else word_blocks(body),
                                     meta, dropped)
        out += e
        stated += s
        notes[DOCUMENTS_READ] += 1
    return out, stated


def read_archive_issue(ctx, pol_item: dict, d: date, dropped: Counter, notes: Counter) -> tuple[list, int]:
    pol = api(ctx, f"policies/{pol_item['uuid']}")
    doc = document_of(pol, (PDF_TYPE,))
    if doc is None:
        raise ReadError("malformed", "an archive issue has no PDF")
    text, scanned = pdf_text(fetch(ctx, doc_url(doc)))
    if scanned:
        notes[ISSUES_SCANNED] += 1
        return [], 0
    meta = {"date": d.isoformat(), "issue": pol_item["uuid"], "url": doc_url(doc), "archive": True}
    return entries_in_text(text, meta, dropped)


def volume_issues(vol: dict) -> set[str]:
    """The part ids ("issue:<uuid>") of an archive volume's issue policies as listed."""
    return {f"issue:{p['uuid']}" for p in _items(vol, "childPolicies")}


def status_counts(doc: dict) -> dict:
    """The delivered status's counts of a read (operations.base delivered_status): issues_read, its parts_read's issues
    with each archive volume read whole counted by its issues (ISSUES_IN_VOLUMES); issues_left and volumes_unlisted,
    what the run left for the next (ISSUES_LEFT, VOLUMES_LEFT)."""
    notes = doc.get("notes") if isinstance(doc.get("notes"), dict) else {}
    parts = doc.get("parts_read") if isinstance(doc.get("parts_read"), list) else []

    def n(key):
        v = notes.get(key)
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0
    return {"issues_read": sum(1 for x in parts if isinstance(x, str) and x.startswith("issue:")) + n(ISSUES_IN_VOLUMES),
            "issues_left": n(ISSUES_LEFT), "volumes_unlisted": n(VOLUMES_LEFT)}


def read(ctx, probed: dict) -> ReadResult:
    saved = ctx.saved if usable(ctx.saved) else None
    done = set(saved["parts_read"]) if saved else set()
    kept_in = (saved.get("notes") or {}).get(ISSUES_IN_VOLUMES, 0) if saved else 0
    in_volumes = kept_in if isinstance(kept_in, int) and not isinstance(kept_in, bool) and kept_in >= 0 else 0
    parts, new, stated = [], [], 0
    dropped, notes = Counter(), Counter()
    halt = {"why": None, "read": 0}
    collapsed = set()                           # issue parts that an archive volume read whole now stands for

    def stop_now() -> bool:
        """Before an issue: whether this run starts no further issue (operations.base.stopping), once and for all."""
        if halt["why"] is None:
            halt["why"] = stopping(ctx, halt["read"])
        return halt["why"] is not None

    col = api(ctx, "sections")
    volumes = _items(col, "childSections")
    archive = [v for v in volumes if v["name"].strip() == ARCHIVE]
    if len(archive) != 1:
        raise ReadError("malformed", "the Register's collection does not list its archive once")
    for v in volumes:
        m = VOLUME.fullmatch(v["name"].strip())
        if v is archive[0]:
            continue
        if not m:
            raise ReadError("malformed", "the Register's collection lists a volume of another name")
        if int(m.group(2)) < NEW_FROM:
            continue
        if stop_now():
            notes[VOLUMES_LEFT] += 1            # not listed: its issues are read by a later run
            continue
        vol = api(ctx, f"sections/{v['uuid']}")
        for iss in _items(vol, "childSections"):
            d = issue_date(iss["name"])
            if d is None:
                raise ReadError("malformed", "a volume lists an issue of another name")
            pid = f"issue:{iss['uuid']}"
            if pid in done:
                parts.append(pid)
                notes[ISSUES_KEPT] += 1
                continue
            if stop_now():
                notes[ISSUES_LEFT] += 1
                continue
            e, s = read_new_issue(ctx, iss, d, dropped, notes)
            new += e
            stated += s
            notes[ISSUES_READ] += 1
            halt["read"] += 1
            if _settled(d, ctx.read_at):
                parts.append(pid)
    folder = None if stop_now() else api(ctx, f"sections/{archive[0]['uuid']}")
    if folder is None:
        notes[VOLUMES_LEFT] += 1                # the archive folder itself, not listed this run
    for v in _items(folder, "childSections") if folder is not None else []:
        m = VOLUME.fullmatch(v["name"].strip())
        if not m:
            raise ReadError("malformed", "the Register's archive lists a volume of another name")
        if int(m.group(2)) < ARCHIVE_FROM:
            continue
        vid = f"volume:{v['uuid']}"
        if vid in done:                         # the archive is closed: a volume read whole is not listed again
            parts.append(vid)
            notes[ARCHIVE_KEPT] += 1
            continue
        if stop_now():
            notes[VOLUMES_LEFT] += 1
            continue
        vol = api(ctx, f"sections/{v['uuid']}")
        whole = True
        for p in _items(vol, "childPolicies"):
            if not p["name"].strip().startswith("Issue"):
                continue                        # the volume's index
            d = issue_date(p["name"])
            if d is None:
                raise ReadError("malformed", "an archive volume lists an issue of another name")
            if d < FIRST_ARCHIVE_ISSUE:
                continue
            pid = f"issue:{p['uuid']}"
            if pid in done:                     # read by an earlier piece of this volume
                parts.append(pid)
                notes[ISSUES_KEPT] += 1
                continue
            if stop_now():
                notes[ISSUES_LEFT] += 1
                whole = False
                continue
            e, s = read_archive_issue(ctx, p, d, dropped, notes)
            new += e
            stated += s
            notes[ISSUES_READ] += 1
            halt["read"] += 1
            parts.append(pid)
        if whole:                               # every issue read: the volume stands for them
            listed = volume_issues(vol)
            in_volumes += sum(1 for x in parts if x in listed)
            collapsed |= listed
            parts = [x for x in parts if x not in listed]
            parts.append(vid)
    if halt["why"]:
        notes[STOPPED.format(why=halt["why"])] += 1
    notes[ISSUES_IN_VOLUMES] = in_volumes
    # the saved read's parts this run did not list (a stopped run lists no further volume) stay read
    seen = set(parts)
    parts += [x for x in sorted(done) if x not in seen and x not in collapsed]
    rows = len(new) + sum(dropped.values())
    if rows != stated:
        raise ReadError("count_mismatch", f"{rows} entries read or left out where the notices state {stated}")
    for e in new:
        if e["archive"]:
            notes[ARCHIVE_NO_NAME] += 1
        if e["named"]:
            notes[NAMED] += 1
        notes[KIND_OTHER] += sum(1 for a in e["animals"] if a["label"] == "head" and family_word(a["kind"]) is None)
        notes[KIND_TWICE] += e.pop("twice", False)
    records = build(ctx, new, saved["operations"] if saved else [], notes, dropped)
    return ReadResult(records=records, stated_count=stated, rows_read=rows,
                      dropped={k: v for k, v in sorted(dropped.items()) if v},
                      notes={k: int(v) for k, v in sorted(notes.items()) if v}, parts=parts)
