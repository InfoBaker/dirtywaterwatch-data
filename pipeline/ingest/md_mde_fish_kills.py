"""Fish kills that the Maryland Department of the Environment (MDE) attributes to manure or another livestock waste,
from its yearly fish kill reports, as farm waste releases -> data/build/events/md-mde-fish-kills-farm.json.

Source (registry md-mde-fish-kills-farm; public, no sign-in)
  MDE's fish kill page (INDEX_URL, "Fish Kills in Maryland") links its yearly reports, "Annual Fish Kill Investigation
  Reports" from 2016 to 2025 on 2026-12-23 (file names vary: 2016_FK_ANNUAL_Report.pdf, 2021FishKillReportFINAL.pdf
  ...), and single investigation reports ("July 2026 Potomac River Fish Kill Investigation"), all under REPORTS_PATH; a
  report the page links elsewhere under PROGRAM_PATH is read when its file name or its link's words name a fish kill
  report (REPORT_NAME). Nothing before 2016 is linked, though MDE's database holds every reported kill since 1984 (the
  reports' own words). A yearly report, "<year> Fish Kill Summary", is published early in the next year: the 2025 report
  is dated Feb. 18, 2026, the 2018 report Jan. 25, 2019. Its prose describes the year's largest kills and every
  pollution-caused kill, each with MDE's kill number (#2025079; #218078 in the reports of
  2016 to 2022), the day, the water, the town and county, the number of fish and MDE's account of the cause. Its
  cause table counts the kills under "Agriculture" (2016 0, 2017 0, 2018 1, 2019 0, 2020 1, 2021 to 2024 0, 2025 2).

A run (each request through the shared transport, one at a time, PAUSE_S apart, counted in meta.requests)
  The index is read once in CHECK_H (20) hours, counted from each attempt. Then each report it links (report_links)
  whose year (the first four-digit year of its address or its link's words) is BACKFILL_YEAR (2000) or later, or that
  names no year, is asked by a conditional GET (the ETag and Last-Modified of its last good read sent back): a 304 is
  unchanged; a report never read, or one whose size or Last-Modified changed, is read whole. The first run reads the
  index and every report (12 requests, about 9.7 MB on 2026-12-23); a day's run after it reads the index and asks each
  report once (12 requests, about 90 KB, the reports answering 304); the other hourly runs make none. A run reads until
  every report is checked or RUN_LIMIT_S (25 minutes) has passed since it began; the rest (state index.unread, saved
  before each report is asked, so a run stopped by a signal leaves them too) are checked by the next run, before the
  daily interval is over. The run's request budget is READS_PER_DOCUMENT per report and the index, for the transport's
  further routes. A report's answer is held to MAX_BYTES while it is received; its text is read by pypdf within
  DOC_LIMIT_S, at most MAX_PAGES pages.
  Failures keep what is saved (the saved records stay; meta.errors; the feed's health is false until the next good
  read): an index that cannot be read, holds no report link or fewer than SHORT_SHARE (nine tenths) of the last good
  read's; a report that answers an error, a redirect, another type than a PDF, a body over MAX_BYTES or short of
  its stated length, a file pypdf cannot read, more than MAX_PAGES pages, or (on a re-read) fewer kill entries than
  SHORT_SHARE of its last good read's. A failed report is asked again at the next daily check. A report the index no
  longer links keeps its records (raw.no_longer_listed_since, raw.last_seen_in_source).

Kill entries (fixed code, never a model): entries
  The report's text, page by page, without each page's running header (its date and page number); a word the report
  breaks with a hyphen at a line's end ("ma-" then "nure") is read whole. An entry starts at MDE's kill number
  ("#2025079", "(#218078)", the number as written, "#202316" in the 2023 report included) where "occurred", "began"
  or "started" follows it within a few words ("The largest kill (#216065) began December 18th"), and runs to the
  next entry, a section heading (HEADING) or the end. A report that writes a kill number no entry reads with a
  livestock waste or operation within NEAR characters of it, or a yearly summary with no entry at all, is a failed
  read (check_numbers): its layout changed, and nothing of it is saved. Its parts, as written:
    - the date: "occurred (on|about) <Month> <day>(st|nd|rd|th)", with the year written there when there is one
      ("December 31, 2024"), else the year of the number when it has seven digits (#YYYYNNN), else the report's
      year ("<year> Fish Kill Summary" on its first page); the day only, a qualifier such as "about" kept in
      raw.date_qualifier;
    - the place: "in <water> in <town> (<county>)": the water as MDE writes it ("Basin Run", "private pond" with its
      article "a" dropped, "unnamed tributary of Cattail Branch, a tributary of the Monocacy River"), the town and
      the county as written ("Cecil Co", "Frederick County"); raw.county "<county> County";
    - the fish count: "Approximately 80 fish (four species)" as written (FISH);
    - MDE's account: the entry's whole text.
  The same number in two places of one report (the year's largest kills and the pollution-caused kills) is one kill:
  the accounts are both kept (raw.accounts). A field the saved kill has and a later read's entry lacks (its day,
  water, county ...) keeps the saved value (raw.cells_from_an_earlier_read, with the day of the read it came from).
Selection (cause_class)
  Read sentence by sentence (the shared sentence cutter, ia_dnr_focomp_spills.clauses); a sentence that sets a cause
  aside (SET_ASIDE: ruled out, unremarkable, unlikely, negative, no evidence, not the cause or source, "no manure was
  found": "Nutrient, BOD, pesticide, and chlorine samples all yielded unremarkable results", #2023039) names none.
  A cause sentence attributes the cause (attributed): its words follow a word of cause within four words with no
  word of place between ("died due to a manure spill", "died after a mis-application of manure", "The source of the
  pollution was a dairy farm", "runoff from a hog farm"), or a verb of release, movement or harm follows them
  ("Manure killed 30 fish", "Goat waste washed into the stream", "Cow manure was spread onto nearby fields").
  "Fish died due to low oxygen in a pond on a dairy farm" and "downstream from a dairy farm" attribute nothing.
  Kept (livestock_waste): an account that names manure, animal or livestock waste or the waste of an animal of the
  shared rules' list (cattle and dairy, hogs, poultry, horses, goats, sheep), poultry, turkey, chicken or duck litter, a
  manure or animal lagoon or silage leachate (LIVESTOCK_WASTE), or such an animal's farm, operation, barn or lot or a
  feedlot (LIVESTOCK_OP) as the cause; kept (agriculture) an account whose cause is agricultural (AGRICULTURE) with no
  fertilizer or pesticide named. Left out and counted (meta.left_out): fertilizer_or_pesticide (fertilizer, pesticide,
  herbicide, insecticide, algicide, fungicide; on 2026-12-23: #216058 an herbicide in a golf course pond, #217030 an
  algicide in a cemetery pond, #222031 a likely pesticide discharge, #222015 a pesticide near a pond) and other_cause
  (every other entry). Kept on 2026-12-23: #218078 (2018), #220033 (2020), #2025015 and #2025079 (2025).
  A kept kill that a later read of its report no longer keeps keeps its record, marked raw.cause_not_read_since
  (meta.cause_not_read): a re-read never deletes a record.

Records (event id md-mde-fish-kills-farm:<number as written without "#">; event_type farm_release; status "unknown";
no end; no point)
  - record_kind agency_record: MDE's investigation. fish_kill true. water_reached "yes": the kill is in the water MDE
    names; water_reached_words quotes MDE's sentence that places it ("#2025079 occurred on August 31st in Basin Run
    in Colora (Cecil Co).").
  - started_at: the kill's day, day precision, as Maryland's date (America/New_York); raw.started_basis "fish kill
    observed". reported_at none. MDE's report and its date of publication (the date on its first page) in raw only
    (raw.report, raw.report_published_as_written).
  - waterbody_text: the water as MDE writes it. material and farm.material_as_written: the livestock waste words of
    the account's cause sentences as written ("manure", "Cow manure"; none when it names only an operation);
    farm.cause_as_written those sentences.
    animal by the shared rule (ia_dnr_focomp_spills.animal_of) on the material and the account ("MDE's account").
  - The fish count as written in raw.fish_count_as_written. authority MDE's Fish Kill Investigation Section;
    source_url the report.

Run from pipeline/: python -m ingest.md_mde_fish_kills [--at ISO] [--state PATH] [--out PATH]
    [--index-file page.html] [--report-file URL=report.pdf ...]
  --index-file and --report-file read saved answers instead of the network (tests, replays).
"""
from __future__ import annotations

import html
import io
import logging
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
from zoneinfo import ZoneInfo

import requests

from common import (BROWSER_HEADERS, BUILD_DIR, EVENTS_DIR, error_text, event, http_get, now_iso, read_json,
                    write_events, write_json)
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests
from ingest.left_out_words import LeftOutLabels, public_counts
from ingest.run_limits import DocumentTimeout, Stopped, hard_deadline, stop_held, stop_on_term

SOURCE_ID = "md-mde-fish-kills-farm"
HOST = "mde.maryland.gov"
INDEX_URL = f"https://{HOST}/programs/water/FishandShellfish/Pages/mdfishkills.aspx"
REPORTS_PATH = "/programs/water/FishandShellfish/Documents/Fish_Kill_Reports/"
PROGRAM_PATH = "/programs/water/FishandShellfish/"
# a fish kill report's name, for a link outside REPORTS_PATH ("2026FishKillReportFINAL.pdf", "2016_FK_ANNUAL_Report",
# "Fish Kill Investigation Report"); a fact sheet ("Karlodinium veneficum and fish kills") is none
REPORT_NAME = re.compile(r"fish[\s_-]*kills?[\s_-]*(?:annual|summary|report|investigation)|\bFK[\s_-]*annual|"
                         r"\d{4}[\s_-]*fish[\s_-]*kill", re.I)
STATE_PATH = BUILD_DIR / f"{SOURCE_ID}-state.json"
AUTHORITY = "Maryland Department of the Environment, Fish Kill Investigation Section"
TZ_NAME = "America/New_York"
TZ = ZoneInfo(TZ_NAME)
CHECK_H = 20                # the index and the reports' conditional GETs once in this many hours
BACKFILL_YEAR = 2000
RUN_LIMIT_S = 25 * 60       # a run checks no further report after this many seconds; the rest wait for the next run
DOC_LIMIT_S = 120           # one report's text, read by pypdf, within this many seconds
MAX_BYTES = 30_000_000      # a report held to this while it is received (0.53 to 2.3 MB on 2026-12-23)
MAX_INDEX_BYTES = 3_000_000  # the index page (86,676 bytes)
MAX_PAGES = 300             # pages read in a report (15 to 23 on 2026-12-23)
SHORT_SHARE = 0.9
NEAR = 300                  # characters around a kill number no entry reads, searched for a livestock waste
PAUSE_S = 1.0
READS_PER_DOCUMENT = 4      # each read and the transport's further routes for it
HEADERS = {**BROWSER_HEADERS, "Accept": "text/html,application/pdf;q=0.9,*/*;q=0.8"}
TIME_NOTE = ("MDE's reports give the day of a kill with no clock time; it is read as Maryland's date "
             "(America/New_York).")
RECORD_NOTE = ("A fish kill the Maryland Department of the Environment investigated and attributed to manure or "
               "another livestock waste, as its yearly fish kill report describes it.")
PUBLISHED_NOTE = ("MDE publishes the report for a year early in the next year: the 2025 report is dated Feb. 18, "
                  "2026.")

MONTHS = {m: i for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"), 1)}
MONTH_ALT = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10,
             "nov": 11, "dec": 12}
_MONTH = r"(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|" \
         r"Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.?"
NUMBER = re.compile(r"\(?#\s?(?P<n>\d{5,7})(?:,\s*#?\d{5,7})*\)?"
                    r"(?=[\s,]*(?:\([^)]{0,60}\)\s*)?(?:[\w,]+\s+){0,3}?(?:occurred|began|started)\b)")
# every kill number written in a report: a number no entry reads is a changed layout (check_numbers)
ANY_NUMBER = re.compile(r"#\s?(\d{5,7})")
OCCURRED = re.compile(rf"(?:occurred|began|started)\s+(?:(?P<q>on|about|around|approximately|near)\s+)?"
                      rf"(?:(?:on|about)\s+)?(?P<m>{_MONTH})\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b"
                      rf"(?:,?\s+(?P<y>(?:19|20)\d\d)\b)?", re.I)
PLACE = re.compile(r"\bin\s+(?P<place>[^()]+?)\s*\((?P<county>[^()]*?\b(?:County|Co|City|Counties)\b\.?[^()]*?)\)",
                   re.I)
FISH = re.compile(r"\b(?:(?:Approximately|About|At\s+least|An\s+estimated|Roughly|Over|More\s+than)\s+)?"
                  r"\d[\d,]*\s+(?:[\w-]+\s+){0,3}?fish\b(?:\s*\([^)]*\))?", re.I)
HEADING = re.compile(r"^\s*(?:Pollution[\s-]+Caused\s+Events|Fish\s+Kills?\s+of\s+Special\s+[Ii]nterest|Special\s+"
                     r"Interest|Species\s+Involved(?:\s+in\s+Fish\s+Kills)?|Events\s+by\s+Number\s+of\s+Fish\s+Involved|"
                     r"Table\s+\d+\s*[:.]|Figure\s+\d+\s*[:.]|Magnitude\s+of\s+Events|Causes\s+of\s+Fish\s+Kills|"
                     r"Distribution\s+of\s+Fish\s+Kills|Number\s+of\s+Events|Literature\s+Cited|References)\b")
REPORT_DATE = re.compile(rf"^\s*(?P<m>{_MONTH})\s+(?P<d>\d{{1,2}}),\s+(?P<y>(?:19|20)\d\d)\s*$", re.M)
YEAR_TITLE = re.compile(r"\b((?:19|20)\d\d)\s+Fish\s+Kill\s+Summary\b", re.I)
PAGE_NUMBER = re.compile(r"^\s*\d{1,3}\s*$")
BULLET = re.compile("^[\\s\u2022\uf0b7\uf0a7\u25cf\u25aa*-]+")
# the waste words (the record's material) and the operations named as the source (selection only); the animals of the
# shared rules' list (cattle and dairy, hogs, poultry, horses, goats, sheep) in their common names
_ANIMALS = (r"(?:cows?|cattle|dairy|beef|bulls?|steers?|heifers?|calf|calves|hogs?|swine|pigs?|piglets?|sows?|boars?|"
            r"gilts?|poultry|chickens?|broilers?|hens?|layers?|pullets?|turkeys?|ducks?|geese|horses?|goats?|"
            r"sheep|lambs?|ewes?)")
LIVESTOCK_WASTE = re.compile(rf"\b(?:(?:{_ANIMALS}|liquid|solid)\s+)*manure\b|"
                             rf"\b(?:animal|livestock|{_ANIMALS})\s+wastes?\b|"
                             rf"\b(?:poultry|animal|livestock|{_ANIMALS})\s+litter\b|"
                             rf"\b(?:manure|animal|livestock|{_ANIMALS})\s+lagoons?\b|\bsilage\s+leachate\b", re.I)
LIVESTOCK_OP = re.compile(rf"\b(?:livestock|{_ANIMALS})\s+(?:farms?|operations?|barns?|lots?)\b|\bfeedlots?\b", re.I)
# a cause is attributed when its words follow a word of cause within a few words ("died due to a manure spill", "died
# after a mis-application of manure", "as a result of a manure discharge", "The source of the pollution was a dairy
# farm", "runoff from a hog farm"), with no word of place between ("due to low oxygen in a pond on a dairy farm"), or
# when a verb of release, movement or harm follows them ("Manure killed 30 fish", "Goat waste washed into the
# stream"). "from" after a word of distance or direction ("downstream from a dairy farm") attributes nothing.
_CAUSE_WORD = (r"(?:due\s+to|caused\s+by|(?:as\s+)?a\s+result\s+of|resulting\s+from|after|because\s+of|from|"
               r"source\s+(?:of\s+(?:the\s+)?[\w-]+\s+)?(?:was|is|were|are))")
_PLACE_WORD = r"(?:in|on|near|beside|next|behind|below|above|along|within|inside|outside|across|around|beyond)"
_BETWEEN = rf"(?:(?!{_PLACE_WORD}\b)[\w-]+,?\s+){{0,4}}?"
_ACTION = (r"(?:spill\w*|discharg\w*|ran\s+off|run[\s-]?offs?|runoff|wash\w*|enter\w*|flow\w*|leak\w*|overflow\w*|"
           r"releas\w*|seep\w*|kill\w*|caus\w*|reach\w*|drain\w*|escap\w*|poison\w*|depleted|spread|applied)")
_NOT_DISTANCE = re.compile(r"\b(?:downstream|upstream|away|miles?|feet|foot|yards?|meters?|metres?|north|south|east|"
                           r"west)\s*$", re.I)


def attributed(sentence: str, rx) -> bool:
    """Whether the sentence attributes the cause to what rx names (the comment above)."""
    for m in rx.finditer(sentence):
        before = sentence[:m.start()]
        cw = re.search(rf"\b{_CAUSE_WORD}\s+{_BETWEEN}$", before, re.I)
        if cw and not (cw.group(0).lower().startswith("from") and _NOT_DISTANCE.search(before[:cw.start()])):
            return True
        if re.match(rf"\s+(?:[\w-]+\s+){{0,3}}?{_ACTION}\b", sentence[m.end():], re.I):
            return True
    return False


# a sentence that names a cause only to set it aside ("pesticide ... samples all yielded unremarkable results", "manure
# was ruled out") names no cause
SET_ASIDE = re.compile(r"\bruled\s+out\b|\bunremarkable\b|\bunlikely\b|\bnegative\b|\bno\s+evidence\b|"
                       r"\bnot\s+(?:the\s+)?(?:cause|source|responsible|involved|related)\b|"
                       r"\bno\s+(?:[\w-]+\s+){0,3}(?:was|were)\s+(?:found|observed|detected|seen)\b", re.I)
AGRICULTURE = re.compile(r"\bagricultur\w*", re.I)
FERT_PEST = re.compile(r"\b(?:fertili[sz]\w*|pesticides?|herbicides?|insecticides?|algicides?|fungicides?)\b", re.I)
CAUSE_CLASSES = ("livestock_waste", "agriculture", "fertilizer_or_pesticide", "other_cause")
KEPT = ("livestock_waste", "agriculture")
# the public phrase of each cause class left out (meta.left_out; the classes stay in raw and the stats)
LEFT_OUT_WORDS = LeftOutLabels({
    "fertilizer_or_pesticide": "a fish kill with fertilizer or a pesticide named as the cause",
    "other_cause": "a fish kill with another cause or no cause named",
})
RANK = {"livestock_waste": 0, "agriculture": 1, "fertilizer_or_pesticide": 2, "other_cause": 3}
_LINK = re.compile(r"<a\b[^>]*?\bhref\s*=\s*(?:\"([^\"]*)\"|'([^']*)')[^>]*>(.*?)</a\s*>", re.I | re.S)


# ---------------------------------------------------------------- the index

def report_links(page: str) -> list[dict]:
    """[{url, label, year}] of the index's links on HOST that end in .pdf, each once, in the page's order: those under
    REPORTS_PATH, and those elsewhere under PROGRAM_PATH whose file name or words name a fish kill report
    (REPORT_NAME). year: the first four-digit year of the address or, failing that, of the link's words; None when neither
    names one."""
    out, seen = [], set()
    for m in _LINK.finditer(page or ""):
        href = html.unescape(m.group(1) if m.group(1) is not None else m.group(2)).strip()
        url = urljoin(INDEX_URL, href)
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname != HOST or not parts.path.startswith(PROGRAM_PATH) \
                or not parts.path.lower().endswith(".pdf") or parts.query:
            continue
        url = f"https://{HOST}{parts.path}"
        if url in seen:
            continue
        label = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(3)))).replace("\u200b", "").strip()
        if not parts.path.startswith(REPORTS_PATH) and not (REPORT_NAME.search(unquote(parts.path.rsplit("/", 1)[-1]))
                                                            or REPORT_NAME.search(label)):
            continue
        seen.add(url)
        y = re.search(r"(?<!\d)((?:19|20)\d\d)(?!\d)", unquote(parts.path.rsplit("/", 1)[-1])) or \
            re.search(r"(?<!\d)((?:19|20)\d\d)(?!\d)", label)
        out.append({"url": url, "label": label, "year": int(y.group(1)) if y else None})
    return out


def check_index(links: list[dict], state: dict) -> None:
    """ValueError when the index holds no report link or fewer than SHORT_SHARE of the last good read's."""
    if not links:
        raise ValueError("the fish kill page links no report: a changed page, the saved records stay")
    prev = len((state.get("index") or {}).get("links") or [])
    if prev and len(links) < SHORT_SHARE * prev:
        raise ValueError(f"the fish kill page links {len(links)} reports where the last read linked {prev}: a short "
                         "page, the saved records stay")


# ---------------------------------------------------------------- a report's text

def pdf_pages(body: bytes) -> list[str]:
    """The text of each page of a PDF by pypdf (its warnings quieted for the read); ValueError when it is not a PDF
    pypdf can read or has more than MAX_PAGES pages."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
    if not body.startswith(b"%PDF"):
        raise ValueError("the report is not a PDF")
    log = logging.getLogger("pypdf")
    level = log.level
    log.setLevel(logging.ERROR)
    try:
        reader = PdfReader(io.BytesIO(body))
        if len(reader.pages) > MAX_PAGES:
            raise ValueError(f"the report has more than {MAX_PAGES} pages: not read")
        return [p.extract_text() or "" for p in reader.pages]
    except (PdfReadError, KeyError, TypeError, AttributeError, IndexError, RecursionError, OSError) as e:
        raise ValueError("the report cannot be read as a PDF") from e
    finally:
        log.setLevel(level)


def report_facts(pages: list[str]) -> dict:
    """{year, published_as_written, published} of a report's first page: the year of "<year> Fish Kill Summary" and
    the first date written alone on a line."""
    first = pages[0] if pages else ""
    y = YEAR_TITLE.search(first)
    d = REPORT_DATE.search(first)
    out = {"year": int(y.group(1)) if y else None, "published_as_written": None, "published": None}
    if d:
        out["published_as_written"] = f"{d.group('m')} {d.group('d')}, {d.group('y')}"
        out["published"] = _iso_day(int(d.group("y")), d.group("m"), d.group("d"))
    return out


def body_lines(pages: list[str]) -> list[str]:
    """Every page's lines without its running header: the date and the page number written alone on a line at the
    top of the page."""
    out = []
    for p in pages:
        lines = p.splitlines()
        i = 0
        while i < len(lines) and i < 4 and (not lines[i].strip() or REPORT_DATE.fullmatch(lines[i])
                                            or PAGE_NUMBER.fullmatch(lines[i])):
            i += 1
        out.extend(lines[i:])
    return out


def _iso_day(year: int, month: str, day: str) -> str | None:
    m = month.lower().rstrip(".")
    n = MONTHS.get(m) or MONTH_ALT.get(m)
    try:
        return datetime(year, n, int(day)).date().isoformat() if n else None
    except ValueError:
        return None


SOFT = "\u00ad"            # a word the report breaks with a hyphen at a line's end: the two halves joined by this mark


def _join(lines: list[str]) -> str:
    """Lines joined into running text, spaces collapsed; a word broken at a hyphen across two lines ("ma-" then
    "nure") is joined with a soft hyphen (SOFT), which plain() takes out, so the rules read the word whole."""
    parts = [BULLET.sub("", x).strip() for x in lines if x.strip()]
    out = ""
    for x in parts:
        if out and re.search(r"[A-Za-z]-$", out) and re.match(r"[a-z]", x):
            out = out[:-1] + SOFT + x
        else:
            out = f"{out} {x}" if out else x
    return re.sub(r"\s+", " ", out).strip()


def plain(text: str | None) -> str:
    """A text with the line-break hyphens of _join taken out: what the rules read and the record's fields quote."""
    return (text or "").replace(SOFT, "")


def running_text(pages: list[str]) -> str:
    """The report's running text (body_lines, _join), each heading line marked by a NUL so an entry stops there, and
    the line-break hyphens taken out (plain) before any rule reads it."""
    marked = [" \u0000 " if HEADING.match(line) else line for line in body_lines(pages)]
    return plain(_join(marked))


def entry_marks(text: str) -> set[int]:
    """The positions of the "#" of every kill number that starts an entry (NUMBER) in a running text."""
    return {m.start() + m.group(0).index("#") for m in NUMBER.finditer(text)}


def entries(pages: list[str], report_year: int | None) -> list[dict]:
    """The kill entries of a report (module docstring), in its order."""
    text = running_text(pages)
    starts = [m for m in NUMBER.finditer(text)]
    out = []
    for i, m in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        chunk = text[m.start():end]
        cut = chunk.find("\u0000")
        if cut >= 0:
            chunk = chunk[:cut]
        if i + 1 < len(starts):
            # the words that open the next entry's sentence ("The second largest kill,") belong to it
            lead = re.search(r"(?:[.!?]\s+)(?=[^.!?]*$)", chunk)
            if lead and len(chunk) - lead.end() < 60:
                chunk = chunk[:lead.end()]
        chunk = chunk.strip()
        out.append(parse_entry(m.group("n"), chunk, report_year))
    return out


def parse_entry(number: str, account: str, report_year: int | None) -> dict:
    """The parts of one entry (module docstring)."""
    account = plain(account)
    e = {"number": number, "number_as_written": f"#{number}", "account": account, "day": None,
         "date_as_written": None, "date_qualifier": None, "water": None, "town": None, "county_as_written": None,
         "fish_count_as_written": None, "placing_sentence": None, "year_basis": None}
    year = int(number[:4]) if len(number) == 7 and number.startswith(("19", "20")) else report_year
    e["year_basis"] = "the kill number" if len(number) == 7 and year == int(number[:4]) else "the report's year"
    o = OCCURRED.search(account)
    if o and o.group("y"):
        year = int(o.group("y"))           # a year written with the date decides
        e["year_basis"] = "the date as written"
    if o:
        e["date_as_written"] = re.sub(r"^(?:occurred|began|started)\s+", "", o.group(0), flags=re.I).strip()
        if o.group("q") and o.group("q").lower() != "on":
            e["date_qualifier"] = o.group("q").lower()
        if year:
            e["day"] = _iso_day(year, o.group("m"), o.group("d"))
        rest = account[o.end():]
        p = PLACE.search(rest[:400])
        if p and not re.search(r"[.!?]\s", rest[:p.start()]):
            place = re.sub(r"\s+", " ", p.group("place")).strip(" ,")
            town = None
            parts = re.split(r"\s+in\s+", place)
            if len(parts) > 1:
                town, place = parts[-1].strip(" ,"), " in ".join(parts[:-1]).strip(" ,")
            e["water"] = re.sub(r"^(?:an?)\s+", "", place, flags=re.I) or None
            e["town"] = town or None
            e["county_as_written"] = re.sub(r"\s+", " ", p.group("county")).strip()
            sent_end = re.search(r"[.!?](?=\s|$)", rest[p.end():])
            e["placing_sentence"] = account[:o.end() + p.end() + (sent_end.end() if sent_end else 0)].strip()
    f = FISH.search(account)
    if f:
        e["fish_count_as_written"] = re.sub(r"\s+", " ", f.group(0)).strip()
    e["cause_class"] = cause_class(account)
    return e


def _said(account: str, rx) -> list[str]:
    """The account's sentences (the shared sentence cutter) that attribute the cause to what rx names (attributed) and
    hold no word that sets it aside (SET_ASIDE)."""
    return [c for c in S.clauses(plain(account)) if attributed(c, rx) and not SET_ASIDE.search(c)]


def cause_class(account: str) -> str:
    """The class of an account's cause (CAUSE_CLASSES; module docstring)."""
    if _said(account, LIVESTOCK_WASTE) or _said(account, LIVESTOCK_OP):
        return "livestock_waste"
    if _said(account, FERT_PEST):
        return "fertilizer_or_pesticide"
    if _said(account, AGRICULTURE):
        return "agriculture"
    return "other_cause"


def cause_sentences(account: str) -> list[str]:
    """The account's sentences, in its order, that name the livestock waste, the operation or the agricultural cause
    (as _said reads them), as written."""
    return [c for c in S.clauses(plain(account)) if (attributed(c, LIVESTOCK_WASTE) or attributed(c, LIVESTOCK_OP) or
                                                     attributed(c, AGRICULTURE)) and not SET_ASIDE.search(c)]


def county_name(v: str | None) -> str | None:
    """'<name> County' from a county as written ("Cecil Co" -> "Cecil County"); a city stays as written."""
    v = re.sub(r"\s+", " ", v or "").strip()
    if not v:
        return None
    if re.search(r"\bcity\b", v, re.I):
        return v
    return re.sub(r"\s+(?:Co\.?|County)$", "", v, flags=re.I).strip() + " County"


# ---------------------------------------------------------------- the network

class ReadFailed(ValueError):
    """A request or an answer that cannot be used (module docstring)."""


def _take(counter: Requests) -> None:
    if not counter.take():
        raise ReadFailed("the run's request budget is spent")


def _body(r, limit: int) -> bytes:
    try:
        stated = int(r.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        stated = 0
    if stated > limit:
        raise ReadFailed(f"the answer states more than {limit} bytes: not read")
    out, n = [], 0
    for piece in r.iter_content(1 << 16):
        n += len(piece)
        if n > limit:
            raise ReadFailed(f"the answer passed {limit} bytes: not read")
        out.append(piece)
    if stated and n != stated:
        raise ReadFailed(f"the answer ended after {n} of its {stated} bytes")
    return b"".join(out)


def fetch(url: str, counter: Requests, limit: int, get=None, validators: dict | None = None):
    """(status, headers, body) of one GET by the shared transport, counted, PAUSE_S after the last; a 304 has no body.
    A redirect or an error answer fails."""
    time.sleep(PAUSE_S)
    _take(counter)
    headers = dict(HEADERS)
    if validators and validators.get("etag"):
        headers["If-None-Match"] = validators["etag"]
    if validators and validators.get("last_modified"):
        headers["If-Modified-Since"] = validators["last_modified"]
    r = http_get(url, get=get or requests.get, source_id=SOURCE_ID, headers=headers, timeout=(20, 180), stream=True,
                 allow_redirects=False, request_budget=counter)
    try:
        if r.status_code == 304:
            return 304, dict(r.headers), b""
        if r.is_redirect:
            raise ReadFailed("the address answered with a redirect")
        r.raise_for_status()
        return r.status_code, dict(r.headers), _body(r, limit)
    finally:
        r.close()


# ---------------------------------------------------------------- reading the reports into the state

def _validators(h: dict) -> dict:
    low = {str(k).lower(): v for k, v in (h or {}).items()}
    try:
        size = int(low.get("content-length") or 0) or None
    except (TypeError, ValueError):
        size = None
    return {"etag": (low.get("etag") or "").strip() or None,
            "last_modified": (low.get("last-modified") or "").strip() or None, "size": size}


FIELDS = ("day", "date_as_written", "date_qualifier", "water", "town", "county_as_written", "fish_count_as_written",
          "placing_sentence")
# the fields that go together: a saved day is kept with its date as written, its qualifier and its year's basis; a
# saved water with its town, county and placing sentence; the fish count alone
FIELD_GROUPS = (("day", ("day", "date_as_written", "date_qualifier", "year_basis")),
                ("water", ("water", "town", "county_as_written", "placing_sentence")),
                ("fish_count_as_written", ("fish_count_as_written",)))


def check_numbers(pages: list[str], found: list[dict], year: int | None) -> None:
    """ValueError when the report's text writes a kill number that starts no entry where it stands (a number written
    twice counts at each place) and a livestock waste or operation is named within NEAR characters of it (a layout the
    entry rule does not read: "#2025079: August 31, Basin Run ... a manure spill"), or when a yearly summary ("<year>
    Fish Kill Summary") holds no entry at all."""
    text = running_text(pages)
    marks = entry_marks(text)
    for m in ANY_NUMBER.finditer(text):
        if m.start() in marks:
            continue                    # every written number is checked where it stands, a repeated one too
        near = text[max(0, m.start() - NEAR):m.end() + NEAR]
        if LIVESTOCK_WASTE.search(near) or LIVESTOCK_OP.search(near):
            raise ValueError("the report writes a kill number beside a livestock waste in a form the reader does not "
                             "read: a changed layout, the saved records stay")
    if year and not found:
        raise ValueError("the yearly report holds no kill entry the reader can read: a changed layout, the saved "
                         "records stay")


def fold_report(state: dict, link: dict, pages: list[str], v: dict, at: str) -> dict:
    """Merge a report's read into state; ValueError (nothing changed) when check_numbers refuses it or it holds fewer
    kill numbers than SHORT_SHARE of its last good read's. Returns its stats. A kill kept from this report that the
    read no longer keeps keeps its record (cause_not_read_since; meta.cause_not_read), and one the read no longer
    holds keeps its record (gone_at): a re-read never deletes a record. A field the saved kill has and the read's entry
    lacks (its day, water, county ...) keeps the saved value (held_fields, with the day of the read it came from)."""
    docs = state.setdefault("documents", {})
    facts = report_facts(pages)
    found = entries(pages, facts["year"] or link.get("year"))
    check_numbers(pages, found, facts["year"])
    by_number: dict[str, dict] = {}
    for e in found:
        if e["number"] in by_number:
            first = by_number[e["number"]]
            first["accounts"].append(e["account"])
            for k in FIELDS:
                if not first.get(k) and e.get(k):
                    first[k] = e[k]
            if RANK[e["cause_class"]] < RANK[first["cause_class"]]:
                first["cause_class"] = e["cause_class"]     # the cause one of its accounts names
            continue
        by_number[e["number"]] = {**e, "accounts": [e["account"]]}
    prev = ((docs.get(link["url"]) or {}).get("stats") or {}).get("entries")
    if prev and len(by_number) < SHORT_SHARE * prev:
        raise ValueError(f"the report holds {len(by_number)} kill entries where its last read held {prev}: a changed "
                         "report, the saved records stay")
    doc = docs.setdefault(link["url"], {"first_read_at": at})
    classes = {c: 0 for c in CAUSE_CLASSES}
    for e in by_number.values():
        classes[e["cause_class"]] += 1
    left = {c: sorted(f"#{n}" for n, e in by_number.items() if e["cause_class"] == c)
            for c in ("fertilizer_or_pesticide",)}
    kills = state.setdefault("kills", {})
    for n, e in by_number.items():
        k = kills.get(n)
        if e["cause_class"] not in KEPT:
            if k is not None and k.get("report") == link["url"]:
                k.setdefault("cause_not_read_since", at)       # kept as saved, never deleted by a re-read
            continue
        k = kills.setdefault(n, {"first_seen_at": at})
        old = k.get("entry") or {}
        held = dict(k.get("held_fields") or {})
        for lead, group in FIELD_GROUPS:
            # a field the read lacks keeps the saved value, together with the fields that tell where it came from (a
            # saved day keeps its date as written, its qualifier and its year's basis)
            if not e.get(lead) and old.get(lead):
                for f in group:
                    e[f] = old.get(f)
                    held.setdefault(f, (k.get("last_seen_at") or at)[:10])
            elif e.get(lead):
                for f in group:
                    held.pop(f, None)
        k.update(entry=e, report=link["url"], report_label=link.get("label"), report_year=facts["year"],
                 report_published_as_written=facts["published_as_written"], report_published=facts["published"],
                 last_seen_at=at)
        if held:
            k["held_fields"] = held
        else:
            k.pop("held_fields", None)
        k.pop("gone_at", None)
        k.pop("cause_not_read_since", None)
    for n, k in kills.items():
        if k.get("report") == link["url"] and n not in by_number and not k.get("gone_at"):
            k["gone_at"] = at
    stats = {"pages": len(pages), "entries": len(by_number), "by_cause": classes, **left,
             "year": facts["year"], "published": facts["published"]}
    doc.update(read_at=at, etag=v.get("etag"), last_modified=v.get("last_modified"), size=v.get("size"),
               label=link.get("label"), year=link.get("year"), stats=stats)
    doc.pop("last_failure", None)
    return stats


def check_reports(state: dict, links: list[dict], at: str, started: float, counter: Requests, get=None,
                  files: dict | None = None, clock=time.monotonic) -> dict:
    """Ask each linked report in turn (module docstring); returns {checked, read, unchanged, failed, unread}."""
    out = {"checked": [], "read": [], "unchanged": [], "failed": {}, "unread": []}
    # the reports still to check, saved as each one is done: a run stopped at its time limit or by a signal leaves the
    # rest (the one it was reading included) for the next run, which checks them before the daily interval is over
    waiting = state.setdefault("index", {})
    waiting["unread"] = [x["url"] for x in links]
    for link in links:
        if clock() - started >= RUN_LIMIT_S:
            out["unread"].append(link["url"])
            continue
        check_one(state, link, at, started, counter, get, files, clock, out)
        waiting["unread"] = [u for u in waiting["unread"] if u != link["url"]]
    return out


def check_one(state: dict, link: dict, at: str, started: float, counter: Requests, get, files, clock, out) -> None:
    """One report: asked (or read from its saved file), and read into the state when it is new or changed; a failure
    is noted on the report and the saved records stay."""
    url = link["url"]
    docs = state.setdefault("documents", {})
    doc = docs.get(url) or {}
    try:
        if files is not None:
            if url not in files:
                return                  # a saved run reads the reports it is given
            body = Path(files[url]).read_bytes()
            status, v = 200, {"etag": None, "last_modified": None, "size": len(body)}
        else:
            status, h, body = fetch(url, counter, MAX_BYTES, get, doc if doc.get("stats") else None)
            v = _validators(h)
        out["checked"].append(url)
        if doc.get("stats") and (status == 304 or (v.get("size") and v.get("size") == doc.get("size") and
                                                   v.get("last_modified") and
                                                   v.get("last_modified") == doc.get("last_modified"))):
            doc["checked_at"] = at
            doc.pop("last_failure", None)
            out["unchanged"].append(url)
            return
        if status == 304:
            raise ReadFailed("the report answered unchanged with nothing saved")
        left = RUN_LIMIT_S - (clock() - started)
        with hard_deadline(min(DOC_LIMIT_S, max(left, 1)), "the report's text"):
            pages = pdf_pages(body)
        with stop_held():
            fold_report(state, link, pages, {**v, "size": v.get("size") or len(body)}, at)
        docs[url]["checked_at"] = at
        out["read"].append(url)
    except (requests.RequestException, ValueError, OSError, DocumentTimeout) as e:
        docs.setdefault(url, {})["last_failure"] = {"at": at, "reason": error_text(e)}
        out["failed"][url] = error_text(e)


# ---------------------------------------------------------------- the records

def make_record(number: str, k: dict, at: str) -> dict:
    e = k["entry"]
    account = " ".join(dict.fromkeys(e.get("accounts") or [e["account"]]))
    causes = cause_sentences(account)
    words = []
    for m in (m for c in causes for m in LIVESTOCK_WASTE.finditer(c)):
        w = re.sub(r"\s+", " ", m.group(0)).strip()
        if w.lower() not in {x.lower() for x in words}:
            words.append(w)
    words = [w for w in words if not any(o != w and re.search(rf"\b{re.escape(w)}\b", o, re.I) for o in words)]
    material = "; ".join(words) or None
    animal, basis = S.animal_of(material, None, None, [account])
    if basis:
        basis = basis.replace("the incident statement", "MDE's account", 1).replace("a staff note", "MDE's account", 1)
    started = None
    if e.get("day"):
        y, mo, d = (int(x) for x in e["day"].split("-"))
        started = datetime(y, mo, d, tzinfo=TZ).isoformat()
    farm = {"record_kind": "agency_record", "animal": animal, "water_reached": "yes", "fish_kill": True}
    if material:
        farm["material_as_written"] = material
    if basis:
        farm["animal_basis"] = basis
    if e.get("placing_sentence"):
        farm["water_reached_words"] = e["placing_sentence"]
    if causes:
        farm["cause_as_written"] = ". ".join(c.rstrip(".") for c in causes) + "."
    raw = {"kill_number": e["number_as_written"], "state": "MD", "county": county_name(e.get("county_as_written")),
           "county_as_written": e.get("county_as_written"), "town": e.get("town"),
           "date_as_written": e.get("date_as_written"), "year_basis": e.get("year_basis"),
           "fish_count_as_written": e.get("fish_count_as_written"), "account": account,
           "accounts": e.get("accounts") or [e["account"]], "cause_class": e.get("cause_class"),
           "report": {"url": k.get("report"), "label": k.get("report_label"), "year": k.get("report_year")},
           "report_published_as_written": k.get("report_published_as_written"),
           "report_published": k.get("report_published"), "published_note": PUBLISHED_NOTE,
           "record_note": RECORD_NOTE, "time_zone": TZ_NAME, "time_note": TIME_NOTE,
           "water_basis": "the kill is in the water MDE names", "first_seen_at": k.get("first_seen_at"),
           "last_seen_in_source": (k.get("last_seen_at") or "")[:10] or None, "_read_at": k.get("last_seen_at") or at}
    if started:
        raw["started_basis"] = "fish kill observed"
    else:
        raw["start_note"] = "the report's date of the kill could not be read"
    if e.get("date_qualifier"):
        raw["date_qualifier"] = e["date_qualifier"]
    if k.get("cause_not_read_since"):
        # the latest read of its report no longer names the cause the record was kept for: kept as saved
        raw["cause_not_read_since"] = k["cause_not_read_since"][:10]
    if k.get("held_fields"):
        raw["cells_from_an_earlier_read"] = k["held_fields"]
    since = k.get("gone_at") or k.get("report_gone_at")
    if since:
        # a kill its report no longer holds, or a report the page no longer links: the record stays
        raw["no_longer_listed_since"] = since[:10]
    return event(source_id=SOURCE_ID, source_record_id=number, event_type="farm_release", status="unknown",
                 waterbody_text=e.get("water"), lat=None, lon=None, coord_source=None, started_at=started,
                 ended_at=None, time_precision="day" if started else None, reported_at=None, published_at=None,
                 source_updated_at=None, fetched_at=k.get("last_seen_at") or at, material=material, volume_gal=None,
                 volume_text=None, estimate_flag="unknown", authority=AUTHORITY, source_url=k.get("report"), raw=raw,
                 parse_error=None if started else "no date of the kill the reader can read", farm=farm)


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    out = [make_record(n, k, at) for n, k in sorted((state.get("kills") or {}).items())]
    out.sort(key=lambda r: (r["started_at"] or "", r["event_id"]), reverse=True)
    by_year: dict[str, int] = {}
    for r in out:
        y = (r["started_at"] or "")[:4] or "unknown"
        by_year[y] = by_year.get(y, 0) + 1
    return out, {"by_year": dict(sorted(by_year.items()))}


# ---------------------------------------------------------------- the run

def _name(url: str) -> str:
    """A report's file name, for the run's lists in meta (an address there is cut to its host)."""
    return unquote(url.rsplit("/", 1)[-1])


def _hours_since(a: str | None, b: str) -> float:
    if not a:
        return float("inf")
    x = datetime.fromisoformat(a.replace("Z", "+00:00"))
    y = datetime.fromisoformat(b.replace("Z", "+00:00"))
    return (y - x).total_seconds() / 3600


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def _files(argv, flag) -> dict:
    out = {}
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv) and "=" in argv[i + 1]:
            k, v = argv[i + 1].rsplit("=", 1)
            out[k] = v
    return out


def main(argv=None, get=None, clock=time.monotonic) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    started = clock()
    stop_on_term()
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    index_file = _arg(argv, "--index-file")
    files = _files(argv, "--report-file") if index_file else None
    try:
        state = read_json(state_path, {}) or {}
    except ValueError:
        state = {}
    idx = state.setdefault("index", {})
    counter, errors, note, run = Requests(READS_PER_DOCUMENT), [], "not due", None
    stopped = False
    try:
        left = [x for x in idx.get("links") or [] if x["url"] in set(idx.get("unread") or [])]
        if left and not index_file and _hours_since(idx.get("checked_at"), at) < CHECK_H:
            # the reports a run before this one left unchecked (its time limit, a stop): checked now
            counter.limit = READS_PER_DOCUMENT * len(left)
            run = check_reports(state, left, at, started, counter, get, None, clock)
            for url, why in run["failed"].items():
                errors.append(f"report {url.rsplit('/', 1)[-1]}: {why}")
            if run["unread"]:
                errors.append(f"{len(run['unread'])} reports wait for the next run (the run's time limit)")
            note = f"continued: {len(run['read'])} read, {len(run['unchanged'])} unchanged"
        elif index_file or _hours_since(idx.get("checked_at"), at) >= CHECK_H:
            idx["checked_at"] = at          # the attempt: a check that fails is tried again after the interval
            if index_file:
                page = Path(index_file).read_text(encoding="utf-8")
            else:
                _status, _h, body = fetch(INDEX_URL, counter, MAX_INDEX_BYTES, get)
                page = body.decode("utf-8", errors="replace")
            links = report_links(page)
            check_index(links, state)
            for x in idx.get("links") or []:
                if x["url"] not in {y["url"] for y in links}:
                    k = (state.get("documents") or {}).get(x["url"])
                    if k is not None and not k.get("gone_at"):
                        k["gone_at"] = at
            for y in links:
                (state.get("documents") or {}).get(y["url"], {}).pop("gone_at", None)
            idx.update(links=links, read_at=at)
            idx.pop("last_failure", None)
            wanted = [x for x in links if x["year"] is None or x["year"] >= BACKFILL_YEAR]
            counter.limit = READS_PER_DOCUMENT * (1 + len(wanted))
            run = check_reports(state, wanted, at, started, counter, get, files, clock)
            for url, why in run["failed"].items():
                errors.append(f"report {url.rsplit('/', 1)[-1]}: {why}")
            if run["unread"]:
                errors.append(f"{len(run['unread'])} reports wait for the next run (the run's time limit)")
            note = f"read: {len(links)} reports linked, {len(run['read'])} read, {len(run['unchanged'])} unchanged"
    except Stopped:
        stopped = True
        note = "stopped"
        errors.append("the run was stopped before every report was checked")
    except (requests.RequestException, ValueError, OSError) as e:
        note = "failed"
        errors.append(f"index: {error_text(e)}")
        idx["last_failure"] = {"at": at, "reason": error_text(e)}
    lf = idx.get("last_failure")
    if note == "not due" and lf:
        errors.append(f"index: the check of {lf.get('at')} failed ({lf.get('reason')}); the next check is due "
                      f"{CHECK_H} hours after it")
    failed_docs = {u: d["last_failure"] for u, d in (state.get("documents") or {}).items() if d.get("last_failure")}
    if note == "not due" and failed_docs:
        errors.append(f"{len(failed_docs)} reports failed at the last check; they are asked again at the next one")
    for u, d in (state.get("documents") or {}).items():
        if d.get("gone_at"):
            for k in (state.get("kills") or {}).values():
                if k.get("report") == u:
                    k.setdefault("report_gone_at", d["gone_at"])
        else:
            for k in (state.get("kills") or {}).values():
                if k.get("report") == u:
                    k.pop("report_gone_at", None)
    with stop_held():
        write_json(state_path, state)
    recs, counts = records(state, at)
    docs = state.get("documents") or {}
    left = {c: sum(((d.get("stats") or {}).get("by_cause") or {}).get(c, 0) for d in docs.values())
            for c in ("fertilizer_or_pesticide", "other_cause")}
    meta = {"registry_ids": [SOURCE_ID], "url": INDEX_URL, "requests": counter.made, "request_budget": counter.limit,
            "index": {"note": note, **{k: v for k, v in idx.items() if k != "links"},
                      "reports_linked": len(idx.get("links") or [])},
            "reports": {u: {k: d.get(k) for k in ("label", "year", "read_at", "checked_at", "size", "last_modified",
                                                    "stats", "last_failure", "gone_at") if d.get(k) is not None}
                        for u, d in sorted(docs.items())},
            "run": {k: ({_name(u): w for u, w in v.items()} if isinstance(v, dict) else [_name(u) for u in v])
                    for k, v in run.items()} if run else None,
            "records": len(recs), "by_year": counts["by_year"], "left_out": public_counts(left, LEFT_OUT_WORDS),
            "left_out_fertilizer_or_pesticide": sorted({n for d in docs.values()
                                                        for n in (d.get("stats") or {}).get("fertilizer_or_pesticide")
                                                        or []}),
            "cause_not_read": sorted(f"#{n}" for n, k in (state.get("kills") or {}).items()
                                     if k.get("cause_not_read_since")),
            "published_note": PUBLISHED_NOTE, "errors": errors[:5],
            "cadence": f"the index once in {CHECK_H} hours (1 request) and each report by a conditional GET (1 request "
                       "each); a report is read again only when its size or date changes"}
    with stop_held():
        if not state.get("kills") and not docs:
            write_events(SOURCE_ID, [], ok=False, error="; ".join(errors) or "no report read yet", meta=meta, path=out)
        elif errors:
            write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(errors[:5]), meta=meta, path=out)
        else:
            write_events(SOURCE_ID, recs, meta=meta, path=out)
    print(f"{SOURCE_ID}: index {note}; {len(recs)} records; {counter.made} requests")
    return 1 if stopped or not (state.get("kills") or docs) else 0


if __name__ == "__main__":
    sys.exit(main())
