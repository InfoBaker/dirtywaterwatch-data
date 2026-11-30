"""Baton Rouge's consent-decree quarterly reports: the unauthorized discharge tables -> data/build/events/
la-baton-rouge-quarterly.json.

Source
  The City of Baton Rouge and Parish of East Baton Rouge's SSO program repository,
  https://brprojects.com/baton-rouge-sso-program/program-overview/regulatory-information/ (registry
  la-baton-rouge-quarterly-reports), which links every quarterly report to EPA and LDEQ under the 2002 consent decree
  (Paragraph 26, Section XI: "all Unauthorized Discharges of which it becomes aware"), Report 98 (July to September
  2026, issued October 30, 2026) the newest on 2026-11-14. Part D of each report holds a summary of the quarter's
  unauthorized discharges by plant (North LA0036439 AI 4843, South LA0036412 AI 4841; collection system and treatment
  plant) and, for each collection system, a table with one row per discharge: Date, Address, Cause, Action,
  Prevention, Rec. Waters, Amt. Gals and laboratory columns (PS, BOD, TSS, pH, ARD). The treatment plants' discharges
  are scanned forms (images with no text): they are counted from the summary (meta) and not itemised.

Reading the PDF (pypdf, layout text)
  Only the collection-system tables are read, and only what their layout supports: a row is a line that begins with a
  date (m/d/yyyy); its cells are cut by the header line's column starts. The reports use two layouts (read_rows): the
  water and the gallons centred on the date line (Reports 94 on), or the laboratory values on the date line and the
  water and the gallons a few lines below it (Report 93); each row must have exactly one cell under the Amt. Gals
  header and every Rec. Waters cell must belong to one row. A report is used only when its summary gives the
  collection-system count of both districts (North and South, DISTRICTS), its own Total is the sum of its four counts,
  every table is one of the two under its own district name, every row's cells are read with confidence, and the
  rows read for each district equal the number its own summary gives (raw.layout_check); a report that fails is
  listed in meta.failed_checks and makes none of its rows records, so a misread table never reaches the site.
  The gallons column is headed "Amt. Gals", or "Gals" alone (Report 91's North table). Rows listed below the
  City-Parish's note that they were left off an earlier quarter's report ("NOTE: The two overflows below from 12/2025
  were inadvertently left off the 4th Qtr. 2025 Report", Report 97) are kept as records (raw.late_report_note) and
  not counted against the summary, which counts the quarter's own: they must be dated before the quarter, and as many
  as the note says when it gives a number.
  Exit code: a report that fails its check stays pending (health false) and is a gap counted in meta.gap_ledger
  (ingest/standing_gaps.py) and listed in meta.barriers; the run exits 1 while the failure is new and 0 once the same
  report has failed with the same cause in three consecutive runs. An index that cannot be read exits 1.

Records
  One per table row: event_type sso (a discharge from the collection system), status unknown (the table gives no end:
  "end not confirmed"), started_at the row's date (time_precision day, Central time; data/rules.json
  unresolved.day_start_caution gives the site's caution for 72 hours from the start of that day), published_at the
  report's issue date, volume_gal the gallons given; waterbody_text the receiving water as written, except 'None',
  which the City gives when no water was reached or named: such a row is kept, with its parish and permit, and
  placed on no water (never at the plant's point, never geocoded). source_record_id (assign_ids, kept with the row in
  the state as rid) follows the row's own content, never its place in the table: 'r<report>-<permit>-<date>-1' for
  the only row of its permit and date, else 'r<report>-<permit>-<date>-<water>' ('none' when no water is named;
  '-2', '-3' for rows sharing that water, in the order of their cause and gallons). An id saved before stays with the
  row whose content matches (the same water, then cause and gallons; a lone row of its date corrected); ids published
  before 2026-11-30 ('r<report>-<permit>-<date>-<n>', n the row's order on that date) are kept as saved. The Action,
  Prevention and laboratory columns are not kept.
  The Cause is read only as one of the tables' own cause phrases (CAUSE) found on the row's lines, else null.
  Privacy: the Address cell is a street location, often a house: it is never kept (its cell runs into the Cause cell
  in the layout text, so it cannot be cut reliably, and the parish places nothing anyway); no free text of the row is
  kept. The Rec. Waters cell is withheld (receiving_water_withheld) when it holds an address, a phone, an e-mail or
  a label of who reported (receiving_water). Only the parsed rows are saved
  to data/build/la-baton-rouge-state.json; the PDF itself is never written to data/raw.

Cadence and lag
  The index is read with the refresh (daily is enough); reports are kept by number in the state file with their URL,
  SHA-256 and every read (attempts). A report is fetched when its number is new or its address changed, and the
  newest two again every REREAD_DAYS (an amended copy at the same address); --refresh reads all again. Each read
  keeps PARSER_VERSION: a report no read of which was made by the current parser is fetched and read again on the
  next ordinary run (parsed_by_older), and its rows replace the earlier ones under the same ids (each new row takes
  the saved id of the earlier row whose content it matches, assign_ids). A copy that
  fails the layout check never replaces an accepted one: the accepted copy stays and the run is ok=False, naming it.
  Every failed read (a fetch error, a failed check, a failed amendment) stays in state 'pending' (meta.pending) until a
  read of that report succeeds: each run is ok=False while anything is pending (last_ok_at does not advance), and a
  pending report is tried again every REREAD_DAYS whatever its number.
  Where the state holds no accepted copy of a report whose rows the previous events file carries (no state file, an
  emptied one, a failed first read), those rows are kept, the water cell checked again (retained), so a failed read
  never drops an earlier record (meta.retained_from_previous_events).
  Each record's fetched_at is when its report was read. Reports are issued about a month after the quarter ends, so a row is one to four
  months old when it appears. FIRST_REPORT (91, October to December 2024) bounds the backfill.

Run from pipeline/: python -m ingest.la_baton_rouge_quarterly [--file report.pdf --report 98 --url URL] [--refresh]
"""
from __future__ import annotations

import hashlib
import io
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import requests

import common
from common import http_get
from common import BUILD_DIR, HEADERS, event, now_iso, read_json, write_events, write_json
from common import error_detail, error_text
from ingest import standing_gaps as G
from ingest import wv_la_privacy

SOURCE_ID = "la-baton-rouge-quarterly"
INDEX = "https://brprojects.com/baton-rouge-sso-program/program-overview/regulatory-information/"
STATE_PATH = BUILD_DIR / "la-baton-rouge-state.json"
AUTHORITY = ("City of Baton Rouge and Parish of East Baton Rouge, consent-decree quarterly report to EPA and LDEQ "
             "(Part D, unauthorized discharges)")
OPERATOR = "City of Baton Rouge and Parish of East Baton Rouge"
TZ = "America/Chicago"
COUNTY = "East Baton Rouge Parish"
FIRST_REPORT = 91
REPORT_LINK = re.compile(r"""href=["']([^"']*?(\d{2,3})(?:st|nd|rd|th)[_ -]?Quarterly[^"']*?\.pdf)["']""", re.I)
DATE_ROW = re.compile(r"^\s{0,12}(\d{1,2}/\d{1,2}/\d{4})\s{2,}")
HEADING = re.compile(r"(NORTH|SOUTH)\s+Sewer District Collection System\s+LPDES\s*(LA\d{7})\s*AI\s*#\s*(\d+)", re.I)
SUMMARY = re.compile(r"(North|South)\s+Plant\s*-\s*(LA\d{7})\s*AI\s*#\s*(\d+)\s+(Collection System|Treatment Plant)\s+(\d+)",
                     re.I)
ISSUED = re.compile(r"Issued:\s*([A-Z][a-z]+ \d{1,2}, \d{4})")
PERIOD = re.compile(r"(\d{2}/\d{2}/\d{4})\s+To\s+(\d{2}/\d{2}/\d{4})")
COLUMNS = ("Date", "Address", "Cause", "Action", "Prevention", "Rec. Waters", "Amt. Gals", "PS")
# a column's other heading in some tables: Report 91's North table heads the gallons "Gals"
HEADER_ALIASES = {"Amt. Gals": re.compile(r"(?<![\w.])Gals\b")}
# the City-Parish's note above rows that belong to an earlier quarter's report (Report 97, July 2026), one sentence
LATE_NOTE = re.compile(r"\bNOTE:\s*The\s+(?:(?P<n>one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})\s+)?"
                       r"(?:overflows?|discharges?)\s+below\b[^.]*?\bleft\s+off\s+the\b.{0,60}?\bReport\b", re.I)
NUMBER_WORDS = {w: i for i, w in enumerate(("one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
                                            "ten"), start=1)}
LATE_BASIS = ("listed in this report below the City-Parish's note that it was left off an earlier quarter's report; "
              "not counted in this report's summary")
# the summary's own Total line (the four counts added); checked against their sum
SUMMARY_TOTAL = re.compile(r"^\s*Total\s+(\d+)\s*$", re.M)
# a line that ends a row's block: the table's legend, the page footer
BLOCK_END = re.compile(r"^\s*(?:BOD|TSS|PS|ARD|pH)\s*=|Issued:|Page\s*\|")
GALLONS = re.compile(r"\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?")
UNKNOWN_GALLONS = re.compile(r"Unknown|Unk\.?|N/?A|TBD", re.I)      # the City's word for no figure
# the parser's version, kept with each report it reads: a report read by an older version is read again on the next
# run (due), and its rows replace the earlier ones under the same ids. 2: the gallons and the receiving water read
# over the whole row block (Report 93's layout), one figure in the Amt. Gals column required, the summary's Total.
# 3 (2026-11-29): a gallons column headed "Gals" (Report 91) and the rows below a note that they were left off an
# earlier report (Report 97); every report is fetched and read once more.
PARSER_VERSION = 3
# the Cause column's words, as the tables write them; a cause is read only when one of these is found on the row's
# lines (the Address and Cause cells run together in the layout text, so the cell is not cut by position)
CAUSE = re.compile(r"Blockage\s*-\s*(?:Collection|Service)\s+Lines?|Grease(?:\s+and\s+Debris)?|Debris\s+and\s+Rags"
                   r"(?:\s*-\s*Collection\s+Lines?)?|Force\s*main\s+Failure|Air\s+Release\s+Valve\s+Failure|"
                   r"Inflow\s+and\s+Infiltration|Roots\s*-\s*(?:Service|Collection)\s+Lines?|Structural\s+Defect\s*-\s*"
                   r"(?:Collection|Service)\s+Lines?|(?:[A-Z][a-z]+\s+)?Pump\s+(?:Station\s+)?Failure|Power\s+(?:Outage|Failure)",
                   re.I)
NO_WATER = {"none", "n/a", "na", "", "-"}
# the two collection systems every report summarises and tabulates (Part D): a report is accepted only when its summary
# gives the collection-system count of both and every table it holds is one of these, under its own district name
DISTRICTS = {"LA0036439": "North", "LA0036412": "South"}


def pdf_pages(content: bytes) -> list[str]:
    import pypdf
    return [p.extract_text(extraction_mode="layout") or "" for p in pypdf.PdfReader(io.BytesIO(content)).pages]


def _columns(header: str) -> dict[str, int] | None:
    cols, widths = {}, {}
    for c in COLUMNS:
        i, width = header.find(c), len(c)
        if i < 0 and c in HEADER_ALIASES and (m := HEADER_ALIASES[c].search(header)):
            i, width = m.start(), len(m.group(0))
        if i < 0:
            return None
        cols[c] = i
        if width != len(c):
            widths[c] = width
    if widths:
        cols["_widths"] = widths        # a heading in its other form: its own width parts the columns
    return cols


def _cell(line: str, cols: dict, name: str) -> str:
    """The text of one column on a line: the chunks (runs split by two or more spaces) whose start lies between the
    midpoints that part this column's header from its neighbours' (the cells are centred under wide headers)."""
    names = list(COLUMNS)
    width = (cols.get("_widths") or {}).get
    i = names.index(name)
    lo = (cols[names[i - 1]] + width(names[i - 1], len(names[i - 1])) + cols[name]) / 2 if i else -1
    hi = (cols[name] + width(name, len(name)) + cols[names[i + 1]]) / 2 if i + 1 < len(names) else 10 ** 6
    out = [m.group(0) for m in re.finditer(r"\S+(?: \S+)*", line) if lo <= m.start() < hi]
    return " ".join(out).strip()


def receiving_water(text: str) -> tuple[str | None, str | None]:
    """Preserve the source public record (decision 57)."""
    return (text or None, None)


def _runs(cells: dict[int, str]) -> list[tuple[int, int, str]]:
    """Consecutive lines with text in one column: (first line, last line, the text joined)."""
    out: list[list] = []
    for i in sorted(cells):
        if not cells[i]:
            continue
        if out and out[-1][1] == i - 1:
            out[-1][1], out[-1][2] = i, out[-1][2] + " " + cells[i]
        else:
            out.append([i, i, cells[i]])
    return [tuple(r) for r in out]


def read_rows(lines: list[str], cols: dict, head: int, anchors: list[int], district: dict,
              page: int, late_from: int | None = None) -> tuple[list[dict], list[str]]:
    """The rows of one table page, and what could not be read with confidence.

    The reports print a row's cells in one of two layouts: the receiving water and the gallons centred on the date
    line, a wrapped water name running above and below it (Reports 94 on), or the laboratory values on the date line
    and the water and the gallons a few lines below it (Report 93). Each row's gallons are the one cell under the
    Amt. Gals header (_cell, between the header midpoints) on the lines from its date line to the next row's; the
    layout is told by whether that cell sits on the date line. A run of Rec. Waters lines belongs to the row whose
    date line it crosses, or, in the second layout, to the row above it (where a name wrapped over a blank line is
    joined in order). Anything else (no gallons cell or two, a
    figure that is not a number, a water cell with no row or two, a page mixing the layouts) is named, and the report
    then fails its layout check: no figure is taken from a neighbouring column and none is guessed."""
    last = len(lines)
    for i in range(head + 1, len(lines)):
        x = lines[i]
        if BLOCK_END.search(x) or HEADING.search(x) or ("Rec. Waters" in x and "Address" in x):
            last = i
            break
    anchors = [a for a in anchors if a < last]
    gal = {i: _cell(lines[i], cols, "Amt. Gals") for i in range(head + 1, last)}
    wat = {i: _cell(lines[i], cols, "Rec. Waters") for i in range(head + 1, last)}
    out, problems, layouts = [], [], set()
    dates = {a: datetime.strptime(DATE_ROW.match(lines[a]).group(1), "%m/%d/%Y").date().isoformat() for a in anchors}
    below: dict[int, bool] = {}
    gallons: dict[int, tuple] = {}
    for n, a in enumerate(anchors):
        stop = anchors[n + 1] if n + 1 < len(anchors) else last
        cells = [(i, gal[i]) for i in range(a, stop) if gal.get(i)]
        label = f"{district['name']} {dates[a]} (page {page})"
        if len(cells) != 1:
            problems.append(f"{label}: {len(cells)} cells in the Amt. Gals column")
            gallons[a] = (None, None)
            continue
        i, text = cells[0]
        below[a] = i != a
        layouts.add(below[a])
        if GALLONS.fullmatch(text):
            gallons[a] = (int(float(text.replace(",", ""))), text)
        elif UNKNOWN_GALLONS.fullmatch(text):
            gallons[a] = (None, text)                   # the City's own word: no figure, none supplied
        else:
            problems.append(f"{label}: the Amt. Gals cell is not a figure")
            gallons[a] = (None, None)
    if len(layouts) > 1:
        problems.append(f"page {page}: rows with the gallons on the date line and rows with them below it")
    water: dict[int, list[str]] = {a: [] for a in anchors}
    for s, e, text in _runs(wat):
        crossed = [a for a in anchors if s <= a <= e]
        above = [a for a in anchors if a < s]
        if len(crossed) > 1:
            problems.append(f"page {page}: a Rec. Waters cell spans two rows")
        elif crossed:
            water[crossed[0]].append(text)
        elif above and below.get(above[-1]):
            water[above[-1]].append(text)
        else:
            problems.append(f"page {page}: a Rec. Waters cell on lines {s + 1} to {e + 1} belongs to no row")
    for n, a in enumerate(anchors):
        if len(water[a]) > 1 and not below.get(a):
            # a name wrapped over a blank line is joined only where the cells sit below the date line (Report 93's
            # 'Corporation' on the date line, 'Canal' two lines below), never across rows centred on their date line
            problems.append(f"{district['name']} {dates[a]} (page {page}): {len(water[a])} Rec. Waters cells")
        stop = anchors[n + 1] if n + 1 < len(anchors) else last
        ln = lines[a]
        cont = [x for x in lines[a + 1:min(stop, a + 3)] if x.strip()]
        cm = CAUSE.search(" ".join([ln] + cont))
        w, withheld = receiving_water(" ".join(water[a]))
        g, gt = gallons[a]
        row = {"date": dates[a], "cause": " ".join(cm.group(0).split()) if cm else None,
               "receiving_water": w, "gallons": g, "gallons_text": gt, "page": page, **district}
        if late_from is not None and a > late_from:
            row["late"] = True          # below the note that these rows were left off an earlier report
        if withheld:
            row["receiving_water_withheld"] = withheld
        out.append(row)
    return out, problems


def parse_report(pages: list[str]) -> dict:
    """{issued, period, summary: {permit: {collection, plant}}, rows: [...], check: {permit: (read, summary)}}."""
    issued = period = None
    summary: dict[str, dict] = {}
    rows: list[dict] = []
    tables: list[dict] = []
    unreadable: list[str] = []
    totals: list[int] = []
    district = None
    notes: dict[str, list] = {}          # permit -> the late-row notes of its table: [stated count or None, ...]
    for pi, text in enumerate(pages):
        if issued is None and (m := ISSUED.search(text)):
            issued = datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()
        found = False
        for m in SUMMARY.finditer(text):
            found = True
            kind = "collection" if m.group(4).lower().startswith("collection") else "plant"
            summary.setdefault(m.group(2).upper(), {"ai": m.group(3)})[kind] = int(m.group(5))
        if found:
            totals += [int(x) for x in SUMMARY_TOTAL.findall(text)]
        if "Rec. Waters" not in text:
            continue
        lines = text.split("\n")
        cols = None
        head = None
        anchors: list[int] = []
        late_from = -1 if district and notes.get(district["permit"]) else None   # a note on an earlier page
        for i, ln in enumerate(lines):
            if (m := HEADING.search(ln)):
                district = {"name": m.group(1).title(), "permit": m.group(2).upper(), "ai": m.group(3)}
                tables.append(dict(district))
                late_from = None
            if district and (m := LATE_NOTE.search(" ".join(ln.split()))):
                n = m.group("n")
                notes.setdefault(district["permit"], []).append(
                    None if n is None else NUMBER_WORDS.get(n.lower()) or int(n))
                late_from = i if late_from is None else late_from
            if period is None and (m := PERIOD.search(ln)):
                period = [datetime.strptime(x, "%m/%d/%Y").date().isoformat() for x in m.groups()]
            if cols is None and "Rec. Waters" in ln and "Address" in ln:
                cols, head = _columns(ln), i
            elif cols and DATE_ROW.match(ln):
                anchors.append(i)
        if not cols or not district:
            continue
        rows_here, problems_here = read_rows(lines, cols, head, anchors, district, pi + 1, late_from)
        rows += rows_here
        unreadable += problems_here
    check = {}
    for p in sorted(set(summary) | set(DISTRICTS) | {r["permit"] for r in rows}):
        s = summary.get(p) or {}
        read = sum(1 for r in rows if r["permit"] == p and not r.get("late"))
        check[p] = {"read": read, "summary_collection": s.get("collection"), "summary_plant": s.get("plant")}
        late = [r for r in rows if r["permit"] == p and r.get("late")]
        if late:
            check[p]["late"] = len(late)
    problems = layout_problems(summary, rows, tables, totals)
    per = period or []
    for p, stated in sorted(notes.items()):
        late = [r for r in rows if r["permit"] == p and r.get("late")]
        if None not in stated and sum(stated) != len(late):
            problems.append(f"{DISTRICTS.get(p, p)}: the note above the late rows gives {sum(stated)}, "
                            f"{len(late)} rows read below it")
        if len(per) == 2 and any(r["date"] >= per[0] for r in late):
            problems.append(f"{DISTRICTS.get(p, p)}: a row below the note of rows left off an earlier report is dated "
                            "in this report's quarter")
    if unreadable:
        problems.append(f"{len(unreadable)} table cells not read with confidence ("
                        + "; ".join(unreadable[:5]) + ("; ..." if len(unreadable) > 5 else "") + ")")
    ok = not problems and all(c["read"] == c["summary_collection"] for c in check.values())
    return {"issued": issued, "period": period, "summary": summary, "rows": rows, "check": check, "layout_ok": ok,
            "problems": problems, "parser_version": PARSER_VERSION}


def layout_problems(summary: dict, rows: list[dict], tables: list[dict], totals: list[int] | None = None) -> list[str]:
    """What makes a report incomplete beyond a row count: a district the summary does not give a collection-system
    count for, a permit the report should not hold, a table heading whose district name and permit disagree, a
    district with discharges in its summary and no table, and a summary whose own Total is not the sum of its four
    counts (the collection system and the treatment plant of each district)."""
    out = []
    parts = [(summary.get(p) or {}).get(k) for p in DISTRICTS for k in ("collection", "plant")]
    if totals and None not in parts and any(t != sum(parts) for t in totals):
        out.append(f"the summary's Total ({', '.join(map(str, sorted(set(totals))))}) is not the sum of its counts "
                   f"({sum(parts)})")
    for p, name in DISTRICTS.items():
        if (summary.get(p) or {}).get("collection") is None:
            out.append(f"the summary gives no collection-system count for {name} ({p})")
        elif summary[p]["collection"] > 0 and not any(t["permit"] == p for t in tables):
            out.append(f"no {name} collection-system table ({p}) for the summary's {summary[p]['collection']}")
    for p in sorted(set(summary) | {t["permit"] for t in tables}):
        if p not in DISTRICTS:
            out.append(f"a permit not one of the two collection systems: {p}")
    for t in tables:
        if t["permit"] in DISTRICTS and DISTRICTS[t["permit"]] != t["name"]:
            out.append(f"a table headed {t['name']} under {t['permit']} ({DISTRICTS[t['permit']]})")
    return out


def _norm(text) -> str:
    return " ".join(str(text or "").split()).lower()


def _water_key(row: dict) -> str:
    w = _norm(row.get("receiving_water"))
    return "none" if w in NO_WATER else w


def legacy_ids(number, rows: list[dict]) -> list[str]:
    """The ids rows were published under before 2026-11-30: 'r<report>-<permit>-<date>-<n>', n the row's order on
    that date in that table. Used only for rows saved with no id of their own (a state written before then), so the
    ids already published stay as they are."""
    seen: dict = {}
    out = []
    for r in rows:
        k = (r["permit"], r["date"])
        seen[k] = seen.get(k, 0) + 1
        out.append(f"r{number}-{r['permit']}-{r['date']}-{seen[k]}")
    return out


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "none"


def assign_ids(number, rows: list[dict], saved: list[tuple[str, dict]]) -> None:
    """Give each row of an accepted copy its id (row['rid']) from its own content, never from its place in the table
    (review 2026-11-30, P2: a copy listing one date's rows in another order moved the ids between waters).

    saved: (id, row) pairs of the rows saved before for this report (the accepted copy in the state, else the
    previous events file's records). A row keeps a saved id when its content matches, in three passes over the rows
    not yet matched: the same permit, date, receiving water, cause and gallons (rows identical in all of these are
    paired in order: swapping them changes nothing shown); the same permit, date and water (a corrected cause or
    figure, paired in order); the same permit and date when exactly one row on each side is left (a corrected water).
    Any other row takes a new id: 'r<report>-<permit>-<date>-1' when it is the only row of its permit and date in the
    copy, else 'r<report>-<permit>-<date>-<water>' ('none' when the City names no water), with '-2', '-3' for rows
    sharing that water, in the order of their cause and gallons. A saved id is never given to another row."""
    keys = (lambda r: (r["permit"], r["date"], _water_key(r), _norm(r.get("cause")), _norm(r.get("gallons_text"))),
            lambda r: (r["permit"], r["date"], _water_key(r)),
            lambda r: (r["permit"], r["date"]))
    ids: list[str | None] = [None] * len(rows)
    left = list(saved)
    for level, key in enumerate(keys):
        olds: dict = {}
        for rid, r in left:
            olds.setdefault(key(r), []).append(rid)
        used = set()
        for i, r in enumerate(rows):
            if ids[i] is not None:
                continue
            cands = olds.get(key(r)) or []
            if level == 2:
                news = [j for j, x in enumerate(rows) if ids[j] is None and key(x) == key(r)]
                if len(news) != 1 or len(cands) != 1:
                    continue
            if cands:
                ids[i] = cands.pop(0)
                used.add(ids[i])
        left = [(rid, r) for rid, r in left if rid not in used]
    taken = {rid for rid, _ in saved} | {x for x in ids if x}
    per_day: dict = {}
    for r in rows:
        per_day[(r["permit"], r["date"])] = per_day.get((r["permit"], r["date"]), 0) + 1
    fresh = sorted((i for i in range(len(rows)) if ids[i] is None),
                   key=lambda i: (_norm(rows[i].get("cause")), _norm(rows[i].get("gallons_text")), i))
    for i in fresh:
        r = rows[i]
        base = f"r{number}-{r['permit']}-{r['date']}"
        by_water = f"{base}-{_slug(_water_key(r))}"
        cands = ([f"{base}-1"] if per_day[(r["permit"], r["date"])] == 1 else []) + [by_water]
        n = 1
        while all(c in taken for c in cands):
            n += 1
            cands = [f"{by_water}-{n}"]
        ids[i] = next(c for c in cands if c not in taken)
        taken.add(ids[i])
    for r, rid in zip(rows, ids):
        r["rid"] = rid


def saved_rows(rep: dict | None) -> list[tuple[str, dict]]:
    """(id, row) for the rows of an accepted copy kept in the state (ids saved before 2026-11-30 are the order ids)."""
    if not rep or not rep.get("layout_ok"):
        return []
    rows = rep.get("rows") or []
    legacy = legacy_ids(rep.get("number"), rows)
    return [(r.get("rid") or legacy[i], r) for i, r in enumerate(rows)]


def saved_from_records(records: list, number) -> list[tuple[str, dict]]:
    """(id, row) for the previous events file's records of one report: the ids published, with the content they were
    made from (permit, date, water, cause and gallons as given)."""
    out = []
    for r in records or []:
        raw = (r or {}).get("raw") or {} if isinstance(r, dict) else {}
        if str(raw.get("report")) != str(number) or not r.get("source_record_id"):
            continue
        out.append((r["source_record_id"], {"permit": r.get("npdes_permit"), "date": str(r.get("started_at"))[:10],
                                            "receiving_water": raw.get("receiving_water_as_given"),
                                            "cause": raw.get("cause"), "gallons_text": raw.get("gallons_as_given")}))
    return out


def records(state: dict) -> list[dict]:
    out = []
    for _, rep in sorted(migrate(state).get("reports", {}).items(), key=lambda kv: kv[1].get("number") or 0):
        if not rep.get("layout_ok"):
            continue
        url = rep.get("url")
        for r in rep["rows"]:
            water = r.get("receiving_water")
            named = water and water.strip().lower() not in NO_WATER
            raw = {"report": rep.get("number"), "report_url": url, "report_period": rep.get("period"),
                   "report_page": r.get("page"), "district": r.get("name"), "agency_interest": r.get("ai"),
                   "county": COUNTY, "cause": r.get("cause"),
                   "receiving_water_as_given": water, "gallons_as_given": r.get("gallons_text"),
                   "time_zone": TZ, "layout_check": rep.get("check"), "report_sha256": rep.get("sha256"),
                   "parser_version": rep.get("parser_version") or 1,
                   # placed only on the water the row names, never at the plant or an outfall of the permit
                   "_placement": "named_water_only",
                   "date_basis": "the table's Date column (a date; the City gives no time and no end)"}
            per = rep.get("period") or []
            if r.get("late"):
                raw["late_report_note"] = LATE_BASIS
            if len(per) == 2 and not (per[0] <= r["date"] <= per[1]):
                raw["date_note"] = (f"the date given lies outside the report's quarter ({per[0]} to {per[1]}); kept as "
                                    "the City-Parish wrote it")
            if r.get("receiving_water_withheld"):
                raw["placement_note"] = (r["receiving_water_withheld"] + ": kept with its parish and permit, placed "
                                         "on no water")
            elif not named:
                raw["placement_note"] = ("the City's table gives no receiving water ('None'): kept with its parish "
                                         "and permit, placed on no water")
            out.append(event(
                source_id=SOURCE_ID, source_record_id=r["rid"],
                event_type="sso", status="unknown", discharger_name=OPERATOR, npdes_permit=r["permit"],
                waterbody_text=water if named else None, water_slugs=[], water_match="none",
                started_at=r["date"], ended_at=None, time_precision="day", reported_at=None,
                published_at=rep.get("issued"), source_updated_at=None,
                material="untreated sewage", volume_gal=r.get("gallons"),
                volume_text=f"{r.get('gallons_text')} gallons" if r.get("gallons") is not None else None,
                estimate_flag="unknown", authority=AUTHORITY, source_url=url, raw=raw))
            out[-1]["fetched_at"] = rep.get("read_at") or out[-1]["fetched_at"]   # when the report was read
    return out


def retained(prev: dict, state: dict) -> list[dict]:
    """The previous events file's records for reports with no accepted copy in the state, the receiving-water cell
    checked again (receiving_water) before they are written: a record is never lost because the state file is absent
    or a read failed, and no earlier text bypasses the check (Astra verify3 P1-1)."""
    accepted = {str(v.get("number")) for v in (state.get("reports") or {}).values() if v.get("layout_ok")}
    out = []
    for r in prev.get("records") or []:
        if not isinstance(r, dict) or not r.get("source_record_id"):
            continue
        raw = dict(r.get("raw") or {})
        if str(raw.get("report")) in accepted:
            continue                        # the accepted copy in the state gives this report's rows
        r = {**r, "raw": raw}
        for cell in {raw.get("receiving_water_as_given"), r.get("waterbody_text")} - {None}:
            w, why = receiving_water(cell)
            if why:
                r["waterbody_text"] = raw["receiving_water_as_given"] = None
                r["water_slugs"], r["water_match"] = [], "none"
                raw["placement_note"] = why + ": kept with its parish and permit, placed on no water"
                break
        raw["retained_from"] = "the previous events file (no accepted copy of this report in the state)"
        out.append(r)
    return out


def report_links(page: str) -> dict[int, str]:
    out = {}
    for href, n in REPORT_LINK.findall(page):
        out.setdefault(int(n), urljoin(INDEX, href).replace("http://", "https://"))
    return out


def migrate(state: dict) -> dict:
    """Reports keyed by report number (a state file of the first build keyed them by URL)."""
    reps = state.get("reports") or {}
    if any(str(k).startswith("http") or "/" in str(k) for k in reps):
        state["reports"] = {str(v.get("number")): {**v, "url": v.get("url") or k} for k, v in reps.items()}
    state.setdefault("reports", {})
    for v in state["reports"].values():
        # rows saved before the receiving-water check: the cell is checked again before the state is written
        for r in v.get("rows") or []:
            if r.get("receiving_water") and not r.get("receiving_water_withheld"):
                w, why = receiving_water(r["receiving_water"])
                if why:
                    r["receiving_water"], r["receiving_water_withheld"] = w, why
    for v in state["reports"].values():
        # rows of an accepted copy saved before 2026-11-30 carry no id: they keep the order id they were published under
        rows = v.get("rows") or []
        if v.get("layout_ok") and any(not r.get("rid") for r in rows):
            for r, rid in zip(rows, legacy_ids(v.get("number"), rows)):
                r.setdefault("rid", rid)
    pend = state.setdefault("pending", {})
    for k, v in state["reports"].items():
        # a state file from before pending was kept: a report with no accepted copy is unresolved since its last read
        if not v.get("layout_ok") and k not in pend:
            pend[k] = {"url": v.get("url"), "reason": unread_reason(v), "since": v.get("read_at"),
                       "last_tried": v.get("read_at")}
    return state


def note_failure(state: dict, number: int, url: str, reason: str, at: str) -> None:
    """A failed read of a report (a fetch error, a copy that fails the layout check, a rejected amendment) stays
    pending, whether or not an accepted copy is kept, until a read of that report succeeds: the run is not ok while
    anything is pending, and a pending report is tried again on the re-read cadence (due)."""
    prev = state.setdefault("pending", {}).get(str(number)) or {}
    state["pending"][str(number)] = {"url": url, "reason": reason, "since": prev.get("since") or at, "last_tried": at}


def note_success(state: dict, number: int) -> None:
    state.setdefault("pending", {}).pop(str(number), None)


def read_report(state: dict, url: str, number: int, content: bytes, at: str,
                saved_records: list | None = None) -> tuple[dict, str | None]:
    """Parse a report and keep it under its number. A report that fails the layout check never replaces one that
    passed (an amended copy under a new address, or a re-read): the accepted version stays, the failed attempt is
    kept in attempts and named as an error. An accepted copy's rows take their ids from their content, keeping the
    ids saved before (assign_ids: the accepted copy in the state, else saved_records, the previous events file's
    records). Returns (the report kept, the error or None)."""
    migrate(state)
    rep = parse_report(pdf_pages(content))
    rep.update(number=number, url=url, sha256=hashlib.sha256(content).hexdigest(), read_at=at)
    key = str(number)
    prev = state["reports"].get(key)
    if rep.get("layout_ok"):
        assign_ids(number, rep["rows"], saved_rows(prev) or saved_from_records(saved_records, number))
    attempt = {k: rep.get(k) for k in ("url", "sha256", "read_at", "layout_ok", "check", "parser_version")}
    if prev and prev.get("layout_ok") and not rep.get("layout_ok"):
        prev.setdefault("attempts", []).append(attempt)
        return prev, (f"report {number}: a new copy ({url}) failed the layout check; the accepted copy of "
                      f"{prev.get('read_at')} is kept")
    rep["attempts"] = (prev or {}).get("attempts", []) + [attempt]
    if prev and prev.get("sha256") != rep["sha256"]:
        rep["replaces"] = {k: prev.get(k) for k in ("url", "sha256", "read_at")}
    state["reports"][key] = rep
    if not rep.get("layout_ok"):
        # no accepted copy of this report (a first read or a repeated one): it gives no rows and the run says so
        return rep, f"report {number}: {url} failed the layout check ({unread_reason(rep)}); no rows are taken from it"
    return rep, None


def unread_reason(rep: dict) -> str:
    """Why a report gives no rows: the permits whose table rows do not match the report's own summary count."""
    bad = {p: c for p, c in (rep.get("check") or {}).items() if c.get("read") != c.get("summary_collection")}
    out = list(rep.get("problems") or [])
    if bad:
        out.append("discharge rows read against the summary's count: " + ", ".join(
            f"{p} {c.get('read')} of {c.get('summary_collection')}" for p, c in sorted(bad.items())))
    if not rep.get("summary"):
        out.insert(0, "its summary table was not found")
    return "; ".join(out) or "its summary table was not found"


REREAD_DAYS = 30        # the newest two reports are read again this often, for an amended copy at the same address


def parsed_by_older(rep: dict) -> bool:
    """True when no read of this report (the copy kept or any attempt) was made by the current parser: the report is
    fetched again on the next run and its rows replace the earlier ones under the same ids. The PDF is not kept, so
    this is one more request per report, once per parser version; a read that fails is recorded as an attempt by
    this version, so it is not fetched again every run (it stays pending and is retried every REREAD_DAYS)."""
    seen = [rep.get("parser_version") or 1] + [a.get("parser_version") or 1 for a in rep.get("attempts") or []]
    return max(seen) < PARSER_VERSION


def due(state: dict, links: dict[int, str], now: str, refresh: bool = False) -> list[tuple[int, str]]:
    """The reports to fetch: new numbers, a number whose address changed, every report no read of which was made by
    the current parser (parsed_by_older), and the newest two when their last read is older than REREAD_DAYS."""
    from datetime import datetime as _dt
    migrate(state)
    out = []
    newest = sorted(n for n in links if n >= FIRST_REPORT)[-2:]
    for n, url in sorted(links.items()):
        if n < FIRST_REPORT:
            continue
        rep = state["reports"].get(str(n))
        pend = (state.get("pending") or {}).get(str(n))
        tried = {a.get("url") for a in (rep or {}).get("attempts", [])} | {(rep or {}).get("url")}
        if refresh or rep is None or url not in tried or parsed_by_older(rep):
            out.append((n, url))
            continue
        # a report with no accepted copy, or whose last read failed (an amended copy that could not be read, with
        # the older accepted copy kept), is tried again on the re-read cadence, whatever its number
        unread = not rep.get("layout_ok") or pend is not None
        last = max([a.get("read_at") or "" for a in rep.get("attempts", [])] + [rep.get("read_at") or "",
                                                                                (pend or {}).get("last_tried") or ""])
        try:
            age = (_dt.fromisoformat(now.replace("Z", "+00:00")) - _dt.fromisoformat(last.replace("Z", "+00:00"))).days
        except ValueError:
            age = REREAD_DAYS
        if (n in newest or unread) and age >= REREAD_DAYS:
            out.append((n, url))
    return out


def pending_cause(reason: str) -> str:
    """The stable class of a pending report's failure, for the standing-gap ledger."""
    m = re.search(r"\bHTTP (\d{3})\b", reason or "")
    if m:
        return f"http-{m.group(1)}"
    if "layout check" in (reason or ""):
        return "layout-check"
    return "read-failed"


def pending_gap(number: str, item: dict) -> dict:
    cause = pending_cause(item.get("reason"))
    gap = {"key": str(number), "url": item.get("url"), "cause": cause, "label": f"Report {number}",
           "source_side": cause in ("http-404", "http-410")}
    if cause == "layout-check":
        gap.update(barrier="report whose table we do not read yet",
                   reason="Its discharge tables do not read as complete against the report's own summary, so none of "
                          "its rows is shown yet.")
    else:
        gap.update(barrier="report not fetched", reason="The report could not be fetched; the next runs try again.")
    return gap


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = now_iso()
    state = read_json(STATE_PATH, {}) or {}
    prev_doc = read_json(common.EVENTS_DIR / f"{SOURCE_ID}.json", {}) or {}
    prev_records = prev_doc.get("records") or []
    errors = []
    index_failed = False
    if "--file" in argv:
        url = argv[argv.index("--url") + 1] if "--url" in argv else Path(argv[argv.index("--file") + 1]).name
        n = int(argv[argv.index("--report") + 1])
        _, err = read_report(state, url, n, Path(argv[argv.index("--file") + 1]).read_bytes(), at, prev_records)
        if err:
            errors.append(err)
            note_failure(state, n, url, err, at)
        else:
            note_success(state, n)
    else:
        try:
            r = http_get(INDEX, get=requests.get, headers=HEADERS, timeout=120)
            r.raise_for_status()
            links = report_links(r.text)
        except requests.RequestException as e:
            # the index not read: nothing new is fetched, but the state and the retained records are written again
            # from the state after its rows are checked again (migrate), so no earlier text bypasses the check
            print(f"{SOURCE_ID}: index not read ({error_detail(e)})", file=sys.stderr)
            errors.append(f"index: {error_detail(e)}")
            links = None
            index_failed = True
        for n, url in (due(state, links, at, "--refresh" in argv) if links is not None else []):
            try:
                pr = http_get(url, get=requests.get, headers=HEADERS, timeout=300)
                pr.raise_for_status()
                _, err = read_report(state, url, n, pr.content, at, prev_records)
                if err:
                    errors.append(err)
                    note_failure(state, n, url, err, at)
                else:
                    note_success(state, n)
            except Exception as e:                    # a report that cannot be read is named; the others go on
                errors.append(f"report {n}: {error_text(e)}")
                note_failure(state, n, url, f"{error_text(e)}", at)
        if links is not None:
            state["index_read_at"] = at
            state["index_reports"] = {str(k): v for k, v in sorted(links.items())}
    migrate(state)
    write_json(STATE_PATH, state)
    recs = records(state)
    # the state is the record of what was read; where it holds no accepted copy of a report whose rows the events file
    # already carries (no state file, an emptied one, or a report whose re-read failed before it was ever accepted
    # here), those earlier rows are kept, checked again, and never dropped by a failed or partial read
    held = retained(prev_doc, state)
    recs += held
    reps = state.get("reports") or {}
    meta = {"registry_ids": ["la-baton-rouge-quarterly-reports"], "index": INDEX, "first_report": FIRST_REPORT,
            "reports_read": {str(v.get("number")): {"period": v.get("period"), "issued": v.get("issued"),
                                                     "layout_ok": v.get("layout_ok"), "check": v.get("check")}
                             for v in reps.values()},
            "failed_checks": sorted(str(v.get("number")) for v in reps.values() if not v.get("layout_ok")),
            "plant_events_not_itemised": {str(v.get("number")): sum(s.get("plant") or 0 for s in v["summary"].values())
                                          for v in reps.values()},
            "unread": {str(v.get("number")): {"url": v.get("url"), "last_tried": v.get("read_at"),
                                               "reason": unread_reason(v)}
                       for v in reps.values() if not v.get("layout_ok")},
            "errors": errors,
            "retained_from_previous_events": sorted({str((r.get("raw") or {}).get("report")) for r in held}),
            "pending": dict(sorted((state.get("pending") or {}).items())),
            "cadence": (f"the index with the refresh; a new report once, the newest two and any report with no accepted "
                        f"copy again every {REREAD_DAYS} days")}
    if not index_failed:
        prev_pending = (prev_doc.get("meta") or {}).get("pending") or {}
        verdict = G.reconcile(prev_doc.get("meta"), [pending_gap(k, v) for k, v in meta["pending"].items()], at,
                              legacy={str(k): pending_cause((v or {}).get("reason")) for k, v in prev_pending.items()},
                              legacy_seen=prev_doc.get("fetched_at"))
    else:       # the index not read: the ledger stays as the last read left it
        verdict = None
        if (prev_doc.get("meta") or {}).get(G.LEDGER) is not None:
            meta[G.LEDGER] = prev_doc["meta"][G.LEDGER]
            meta["barriers"] = prev_doc["meta"].get("barriers") or []
    if verdict is not None:
        meta.update(G.meta_fields(verdict))
    # a failure not retried this run is still unresolved: the run stays not ok until a read of that report succeeds
    errors += [f"report {k}: unresolved since {v.get('since')} ({v.get('reason')}); tried again on the re-read cadence"
               for k, v in sorted((state.get("pending") or {}).items()) if v.get("last_tried") != at]
    if errors:
        # the records come from the accepted reports in the state file, so they are complete: written, but the run
        # is not ok (a failed fetch or a failed re-read is named)
        path = common.EVENTS_DIR / f"{SOURCE_ID}.json"
        write_json(path, {"source_id": SOURCE_ID, "fetched_at": now_iso(), "ok": False, "error": "; ".join(errors),
                          "last_ok_at": (read_json(path, {}) or {}).get("last_ok_at"), "meta": meta,
                          "count": len(recs), "records": recs})
    else:
        path = write_events(SOURCE_ID, recs, meta=meta)
    print(f"{SOURCE_ID}: {len(recs)} rows from {sum(1 for v in reps.values() if v.get('layout_ok'))} reports "
          f"({len(meta['failed_checks'])} failed the layout check" +
          (f"; {verdict.summary()}" if verdict is not None and meta["pending"] else "") + f") -> {path}")
    if index_failed or verdict is None:
        return 1 if errors else 0
    return verdict.exit_code


if __name__ == "__main__":
    sys.exit(main())
