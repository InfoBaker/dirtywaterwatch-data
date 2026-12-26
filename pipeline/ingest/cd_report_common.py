"""Shared pieces of the consent-decree report readers (ingest/ms_jxn_sewer_quarterly.py, ingest/ga_dekalb_cd_quarterly.py;
a helper, not a feed).

  pdf_pages(content)        the text pypdf reads from each page; a page it cannot read is "" and counted
  clean(s)                  spaces made plain, words broken over a line joined ("defec- tive" -> "defective")
  local_instant(...)        a wall-clock time in a zone, or None when the clock change skips or repeats it
  earliest_instant(...)     the earliest instant a wall-clock time can be (the clock change itself for a skipped time)
  kept_read_reason(...)     why a new read of a report must not replace the saved one (a page unread, rows lost)
  AreaWaters                the state's water records of a name whose line or box reaches an operator's area
  place_on_area(...)        the record fields that place a report on a water it names inside the operator's area, or
                            list it with its place (raw._placement "listed_only") when we hold no record of it there
  pdf_layout(content)       each page's positioned text runs and drawn cell borders
  table_rows(page)          the rows of a ruled table that begin with a row number and a date, cell by cell

Placement: these reports give a street and a water name, never a point. A name such as "Shoal Creek" or "Sugar
Creek" belongs to several Georgia records, and Jackson's Town Creek has no record while two Mississippi creeks of that
name do. The site's name matcher takes a lone record of a name anywhere in the state when a report has no point, so
the readers settle the water here, within a box around the operator's service area: exactly one record of the name
(or one river's records) reaching the box gives water_slugs (water_match "inferred", the basis kept); none, or
several unrelated ones, lists the report with its place and colours no water. A wrong tie is worse than none.
"""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from common import DATA_DIR, UTC, read_json

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
MONTH_NO = {m.lower(): i + 1 for i, m in enumerate(MONTHS)}
MAX_PAGES = 80          # the reports' tables sit in their first 40 pages; an appendix of photographs is not read


def pdf_pages(content: bytes, limit: int = MAX_PAGES) -> tuple[list[str], int]:
    """(page texts, pages pypdf could not read). A page that fails (a stream past pypdf's token limit: JXN Water's Q3
    2025 photograph page) is "" so the others are still read; the count is kept with the report."""
    import logging
    import pypdf
    log = logging.getLogger("pypdf")
    level = log.level
    log.setLevel(logging.ERROR)         # pypdf's warnings about a page's fonts, for this read only
    try:
        reader = pypdf.PdfReader(io.BytesIO(content))
        out, bad = [], 0
        for i, page in enumerate(reader.pages):
            if i >= limit:
                break
            try:
                out.append(page.extract_text() or "")
            except Exception:   # noqa: BLE001 - one unreadable page never stops the report; it is counted
                out.append("")
                bad += 1
    finally:
        log.setLevel(level)
    return out, bad


def clean(s: str) -> str:
    """Spaces made plain (NFKC), the ligature pypdf reads for "ti" read as letters, and a word broken over two lines
    with a hyphen joined when its second part is lower case ("defec- tive", "Sol- ids", "On- going", "by- pass")."""
    s = unicodedata.normalize("NFKC", s or "").replace("Ɵ", "ti").replace("‐", "-").replace("–", "-")
    s = " ".join(s.split())
    return re.sub(r"(?<=\w)-\s+(?=[a-z])", "", s)


def key(s: str | None) -> str:
    """A comparison key: letters and digits only, upper case."""
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


def local_instant(y: int, mo: int, d: int, h: int, mi: int, tz: ZoneInfo) -> datetime | None:
    """The instant of a wall-clock time in tz, or None when the clock time does not exist (the spring change) or
    happens twice (the autumn change): such a row is dated to the day (the Memphis reader's rule)."""
    try:
        a = datetime(y, mo, d, h, mi, tzinfo=tz, fold=0)
    except ValueError:
        return None
    b = a.replace(fold=1)
    if a.utcoffset() != b.utcoffset():
        return None
    back = a.astimezone(UTC).astimezone(tz)
    return a if (back.hour, back.minute) == (h, mi) else None


def earliest_instant(y: int, mo: int, d: int, h: int, mi: int, tz: ZoneInfo) -> datetime:
    """The earliest instant whose wall-clock reading in tz is at or after the given time: the time itself when the
    clock shows it once, its first reading when the autumn change repeats it, and the change itself when the spring
    change skips it (2:30 on the spring day: 3:00 daylight time). An end before this is before the start."""
    a = datetime(y, mo, d, h, mi, tzinfo=tz, fold=0).astimezone(UTC)
    b = datetime(y, mo, d, h, mi, tzinfo=tz, fold=1).astimezone(UTC)
    wall = datetime(y, mo, d, h, mi)
    t, last = min(a, b), max(a, b)
    while t < last and t.astimezone(tz).replace(tzinfo=None) < wall:
        t += timedelta(minutes=1)
    return t


def kept_read_reason(prev: dict | None, prev_ids: set, new_ids: set, pages_not_read: int, not_read: int,
                     same_parser: bool) -> str | None:
    """Why a new read of a report must not replace the saved read, or None when it may. A read that left a page
    unread (whatever the parser version), or that counts more rows not read at the same parser version, never
    replaces a saved read when it lacks a row the saved read has: a partial read never erases saved rows."""
    if not prev or prev.get("rows") is None:
        return None
    lost = len(prev_ids - new_ids)
    if not lost:
        return None
    if pages_not_read:
        return (f"the latest read left {pages_not_read} page{'s' if pages_not_read > 1 else ''} unread and lacks "
                f"{lost} row{'s' if lost > 1 else ''} the earlier read has: the earlier read is kept")
    if same_parser and not_read > sum((prev.get("not_read") or {}).values()):
        return (f"the latest read counts more rows not read and lacks {lost} row{'s' if lost > 1 else ''} the "
                "earlier read has: the earlier read is kept")
    return None


# ---------------------------------------------------------------- placement inside the operator's area

def _name_key(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", (s or "").lower().replace("'", "")).split())


def _points(geom) -> list[tuple[float, float]]:
    out = []

    def walk(c):
        if isinstance(c, (list, tuple)) and len(c) >= 2 and all(isinstance(v, (int, float)) for v in c[:2]):
            out.append((float(c[0]), float(c[1])))
        elif isinstance(c, (list, tuple)):
            for x in c:
                walk(x)
    if isinstance(geom, dict):
        walk(geom.get("coordinates"))
    return out


def reaches_box(w: dict, box: tuple[float, float, float, float]) -> bool:
    """Whether a water record reaches the box (west, south, east, north): a vertex of its line or outline inside it
    when the record carries its geometry, else its bounding box overlapping."""
    x0, y0, x1, y1 = box
    pts = _points(w.get("geometry"))
    if pts:
        return any(x0 <= x <= x1 and y0 <= y <= y1 for x, y in pts)
    b = w.get("bbox")
    if isinstance(b, (list, tuple)) and len(b) == 4:
        return not (b[2] < x0 or b[0] > x1 or b[3] < y0 or b[1] > y1)
    return False


class AreaWaters:
    """The water records of one state (data/waters-<st>.json, waters-nhd.json, waters-extra.json, with the hand
    aliases of data/water-aliases.json) that reach an operator's box, by name."""

    def __init__(self, records: list[dict], box: tuple[float, float, float, float]):
        self.box = box
        self.by_name: dict[str, list[dict]] = {}
        for w in records:
            if not reaches_box(w, box):
                continue
            for n in [w.get("name")] + list(w.get("aliases") or []):
                if isinstance(n, str) and n.strip():
                    lst = self.by_name.setdefault(_name_key(n), [])
                    if w not in lst:
                        lst.append(w)

    @classmethod
    def load(cls, state: str, box: tuple[float, float, float, float], data_dir: Path = DATA_DIR,
             aliases: dict[str, list[str]] | None = None) -> "AreaWaters":
        """The state's records reaching the box. aliases ({slug: [spellings]}): a reader's own spellings of records,
        read inside this box only (never written to data/water-aliases.json, whose aliases the site's name matcher
        indexes statewide)."""
        out, seen = [], set()
        for name in (f"waters-{state.lower()}.json", "waters-nhd.json", "waters-extra.json"):
            d = read_json(data_dir / name, {}) or {}
            for w in (d.get("waters") if isinstance(d, dict) else d) or []:
                if isinstance(w, dict) and w.get("state") == state and w.get("slug") and w["slug"] not in seen:
                    seen.add(w["slug"])
                    out.append({k: w.get(k) for k in ("slug", "name", "aliases", "bbox", "geometry", "gnis_id",
                                                       "covers_part_of", "kind")})
        hand = read_json(data_dir / "water-aliases.json", {}) or {}
        for w in out:
            for src in (hand, aliases or {}):
                extra = src.get(w["slug"]) if isinstance(src, dict) else None
                if isinstance(extra, list):
                    w["aliases"] = list(dict.fromkeys(list(w.get("aliases") or []) + [a for a in extra if isinstance(a, str)]))
        return cls(out, box)

    def match(self, name: str | None) -> tuple[list[str], str]:
        """(slugs, why): the records of that name reaching the box. Several records count as one water only when
        they are one river's parts (one GNIS id, or a record and the remainder that covers part of it)."""
        if not name:
            return [], "no water named"
        cands = self.by_name.get(_name_key(name)) or []
        if not cands:
            return [], "no record of that name in the area"
        if len(cands) > 1:
            gnis = {w.get("gnis_id") for w in cands}
            parts = {w.get("covers_part_of") for w in cands} - {None}
            slugs = {w["slug"] for w in cands}
            if not (len(gnis) == 1 and None not in gnis) and not (parts and parts <= slugs):
                return [], f"{len(cands)} records of that name in the area"
        return [w["slug"] for w in cands], "the record of that name in the area"


def place_on_area(names: list[str], waters: AreaWaters | None, area: str, reached: bool | None) -> dict:
    """The placement fields for a report naming `names` (the first that matches wins: the tributary the report names,
    then its receiving stream). {water_slugs, water_match, raw: {...}}. A report that says it reached no water keeps
    the matched slug (the build lists the water it names and colours none); one that reached a water whose name has no
    record in the area is listed with its place (raw._placement listed_only) and colours no water."""
    names = [n for n in names if n]
    several = False
    for n in names if waters is not None else []:
        slugs, why = waters.match(n)
        if slugs:
            return {"water_slugs": slugs, "water_match": "inferred",
                    "raw": {"_placement": "named_water_only",
                            "_place_basis": f"{n}: we matched the name to our record of that water in {area}"}}
        several = several or why[:1].isdigit()
    out = {"water_slugs": [], "water_match": "none", "raw": {"_placement": "named_water_only"}}
    if names and reached is not False:
        what = ("a name several of our water records there share" if several
                else "and we hold no record of that water there")
        out["raw"] = {"_placement": "listed_only",
                      "_placement_reason": (f"the report names {' and '.join(names)} in {area}, {what}: listed with "
                                            "the place the report gives, colouring no water")}
    return out


def placement_cache(state: dict, names: set[str], load, version: int, now: str, days: int = 7) -> dict[str, dict]:
    """{name: {"slugs": [...], "why": str}} for each name, from the state's cache when it was built by this version
    within `days`; otherwise the water records are loaded (load() -> AreaWaters) and every name matched again. The
    records are large (data/waters-nhd.json), so the hourly run reads them at most weekly or when a new name comes."""
    cache = state.get("placement_cache") or {}
    fresh = cache.get("version") == version and isinstance(cache.get("names"), dict)
    if fresh:
        try:
            age = (datetime.fromisoformat(now.replace("Z", "+00:00"))
                   - datetime.fromisoformat(str(cache.get("built_at")).replace("Z", "+00:00"))).days
        except ValueError:
            age = days
        fresh = age < days and names <= set(cache["names"])
    if not fresh:
        waters = load()
        got = {}
        for n in sorted(names | set((cache.get("names") or {}) if cache.get("version") == version else ())):
            slugs, why = waters.match(n)
            got[n] = {"slugs": slugs, "why": why}
        cache = {"version": version, "built_at": now, "names": got}
        state["placement_cache"] = cache
    return cache["names"]


class CachedWaters:
    """An AreaWaters stand-in over a placement cache (placement_cache), for place_on_area."""

    def __init__(self, names: dict[str, dict]):
        self.names = names

    def match(self, name: str | None) -> tuple[list[str], str]:
        hit = self.names.get(name or "")
        if hit is None:
            return [], "no record of that name in the area"
        return list(hit.get("slugs") or []), hit.get("why") or ""


# ---------------------------------------------------------------- ruled tables read by position

def pdf_layout(content: bytes, limit: int = MAX_PAGES) -> tuple[list[dict | None], int]:
    """(pages, pages not read): per page {"runs": [(x0, x1, y, text, height)], "hrules": [y], "vrules": [(x, y0, y1)]}
    from the positioned text pypdf's layout mode computes (each text-show piece with its start and end x) and the thin
    rectangles and lines the page draws as cell borders. A page that fails is None and counted.

    Plain text joins a table's cells with spaces, so a cell that runs into the next ("GREASE BLOCKED MAIN" then "NANCY
    CREEK") cannot be cut apart; their positions can. The pieces come from pypdf's own layout internals
    (pypdf._text_extraction._layout_mode, the same in 7.1.0 and 7.1.1)."""
    import logging
    import pypdf
    log = logging.getLogger("pypdf")
    level = log.level
    log.setLevel(logging.ERROR)         # pypdf's warnings about a page's fonts, for this read only
    try:
        reader = pypdf.PdfReader(io.BytesIO(content))
        out, bad = [], 0
        for i, page in enumerate(reader.pages):
            if i >= limit:
                break
            try:
                hrules, vrules = _rules(page)
                runs = _runs(_pieces(page), sorted({round(v[0], 1) for v in vrules}))
                out.append({"runs": runs, "hrules": hrules, "vrules": vrules})
            except Exception:   # noqa: BLE001 - one page that fails never stops the report; it is counted
                out.append(None)
                bad += 1
    finally:
        log.setLevel(level)
    return out, bad


def _pieces(page) -> list[tuple]:
    from pypdf.generic import ContentStream
    from pypdf._text_extraction._layout_mode import _fixed_width_page as fw
    from pypdf._text_extraction._layout_mode._text_state_manager import TextStateManager
    contents = page.get("/Contents")
    if contents is None:
        return []
    fonts = page._layout_mode_fonts()
    ops = iter(ContentStream(contents.get_object(), page.pdf, "bytes").operations)
    mgr = TextStateManager()
    tjs = []
    for operands, op in ops:
        if op in (b"BT", b"q"):
            _, t = fw.recurse_to_target_op(ops, mgr, b"ET" if op == b"BT" else b"Q", fonts, False)
            tjs.extend(t)
        elif op == b"Tf":
            fw.set_font_operation(mgr, fonts, operands)
        else:
            mgr.set_state_param(op, operands)
    out = []
    for t in tjs:
        if t.text and not t.rotated:
            out.append((float(t.tx), float(t.displaced_tx), float(t.ty), t.text,
                        abs(float(t.space_tx * t.transform[0])) or 1.0, abs(float(t.font_height)) or 5.0))
    return out


def _runs(pieces: list[tuple], walls: list[float] = ()) -> list[tuple]:
    """Upright pieces on one baseline joined left to right while the gap between them is under 0.6 of a space
    (a word drawn in several pieces) and no vertical rule (walls: a cell border) lies between them; a wider gap or a
    border starts another run (another cell)."""
    lines: list[list] = []
    for p in sorted(pieces, key=lambda p: -p[2]):
        for ln in lines:
            if abs(ln[0] - p[2]) < 0.3 * p[5]:
                ln[1].append(p)
                break
        else:
            lines.append([p[2], [p]])
    runs = []
    for y, ps in lines:
        cur = None
        for x0, x1, _, t, sp, fh in sorted(ps, key=lambda p: p[0]):
            if (cur and -0.5 * sp <= x0 - cur[1] <= 0.6 * sp
                    and not any(min(cur[1], x0) - 0.3 <= w <= max(cur[1], x0) + 0.3 for w in walls)):
                if x0 - cur[1] > 0.25 * sp and not cur[3].endswith(" ") and not t.startswith(" "):
                    t = " " + t
                cur[1], cur[3], cur[4] = max(cur[1], x1), cur[3] + t, max(cur[4], fh)
            else:
                if cur:
                    runs.append(cur)
                cur = [x0, x1, y, t, fh]
        if cur:
            runs.append(cur)
    return [(round(r[0], 2), round(r[1], 2), round(r[2], 2), " ".join(r[3].split()), round(r[4], 2))
            for r in runs if r[3].strip()]


def _rules(page) -> tuple[list[float], list[tuple]]:
    """([y] of thin horizontal rules, [(x, y0, y1)] of thin vertical rules) the page draws (rectangles under 2.5 points
    thick, and straight line segments), in page coordinates for unrotated transforms."""
    from pypdf.generic import ContentStream
    ys, vs = [], []
    contents = page.get("/Contents")
    if contents is None:
        return ys, vs
    cm, stack, cur = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0], [], None
    for a, op in ContentStream(contents.get_object(), page.pdf, "bytes").operations:
        if op == b"q":
            stack.append(list(cm))
        elif op == b"Q":
            cm = stack.pop() if stack else [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
        elif op == b"cm" and len(a) == 6:
            m = [float(v) for v in a]
            cm = [m[0] * cm[0] + m[1] * cm[2], m[0] * cm[1] + m[1] * cm[3], m[2] * cm[0] + m[3] * cm[2],
                  m[2] * cm[1] + m[3] * cm[3], m[4] * cm[0] + m[5] * cm[2] + cm[4], m[4] * cm[1] + m[5] * cm[3] + cm[5]]
        elif abs(cm[1]) > 1e-6 or abs(cm[2]) > 1e-6:
            continue                    # a rotated or skewed drawing: not a cell border of an upright table
        elif op == b"re" and len(a) == 4:
            x, y, w, h = (float(v) for v in a)
            x, y, w, h = x * cm[0] + cm[4], y * cm[3] + cm[5], w * cm[0], h * cm[3]
            if abs(h) < 2.5 and abs(w) > 8:
                ys.append(y + h / 2)
            if abs(w) < 2.5 and abs(h) > 4:
                vs.append((x + w / 2, min(y, y + h), max(y, y + h)))
        elif op == b"m" and len(a) == 2:
            cur = (float(a[0]) * cm[0] + cm[4], float(a[1]) * cm[3] + cm[5])
        elif op == b"l" and len(a) == 2 and cur:
            x, y = float(a[0]) * cm[0] + cm[4], float(a[1]) * cm[3] + cm[5]
            if abs(y - cur[1]) < 0.5 and abs(x - cur[0]) > 8:
                ys.append(y)
            if abs(x - cur[0]) < 0.5 and abs(y - cur[1]) > 4:
                vs.append((x, min(y, cur[1]), max(y, cur[1])))
            cur = (x, y)
    return sorted({round(y, 1) for y in ys}, reverse=True), vs


ROW_NO = re.compile(r"^(\d{1,4})\s*(\*{1,2})?'?$")
CELL_DATE = re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4}$")


def table_rows(page: dict) -> tuple[list[tuple], list[list[str]], str]:
    """(anchors, rows, how) of a ruled table whose rows begin with a row number and a date: anchors are the number runs
    (top down), rows the cell texts of each row, column by column. A row is the band between the rules drawn just above
    and below its number when every row has its own pair (how "rules"), else the band halfway to the neighbouring rows
    ("midway"); the columns are the spaces between the vertical rules that cross the rows ("+vrules"), else the
    stretches of x no run crosses ("+gutters", where a column empty on the page is lost). A cell's lines are joined top
    down; a line ending in a hyphen joins the next without a space ("15-034-" "S090")."""
    runs = page.get("runs") or []
    anchors = _anchors(runs)
    if not anchors:
        return [], [], ""
    fh = sorted(a[4] for a in anchors)[len(anchors) // 2]
    bands, how = _bands(anchors, page.get("hrules") or [], fh)
    member = {}
    for k, r in enumerate(runs):
        for i, (top, bot) in enumerate(bands):
            if bot < r[2] < top:
                member[k] = i
                break
    cols = _vcols(page.get("vrules") or [], bands) if how == "rules" else None
    by_rules = cols is not None
    if not by_rules:
        cols = []
        for a, b in sorted((runs[k][0], runs[k][1]) for k in member):
            if cols and a <= cols[-1][1] + 0.6:
                cols[-1][1] = max(cols[-1][1], b)
            else:
                cols.append([a, b])
    cells: list[list[list]] = [[[] for _ in cols] for _ in anchors]
    for k, i in member.items():
        r = runs[k]
        for ci, (a, b) in enumerate(cols):
            if (a - 0.5 <= r[0] < b) if by_rules else (r[0] >= a - 0.5 and r[1] <= b + 0.5):
                cells[i][ci].append(r)
                break
    rows = []
    for cs in cells:
        row = []
        for c in cs:
            lines: list[list] = []
            for r in sorted(c, key=lambda r: (-r[2], r[0])):
                if lines and abs(lines[-1][0] - r[2]) < 0.3 * fh:
                    lines[-1][1].append(r[3])
                else:
                    lines.append([r[2], [r[3]]])
            text = ""
            for _, parts in lines:
                t = " ".join(parts)
                text = text + t if text.endswith("-") and t[:1].isalnum() else (text + " " + t).strip()
            row.append(text)
        rows.append(row)
    return anchors, rows, how + ("+vrules" if by_rules else "+gutters")


CELL_DATE_START = re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4}(?![\d/])")


def _anchors(runs: list[tuple]) -> list[tuple]:
    """The row-number runs: a number in the leftmost column whose next cell to the right (its lines on the number's
    baseline or up to one and a half lines off it: a date drawn lower in its cell, or on centred lines) has a line
    that begins with a date ("10/11/2020(10/10 /2020)", "4/4/2019 (spill" "date 3/28/2019)")."""
    by_y: dict[int, list[tuple]] = {}
    for r in runs:
        by_y.setdefault(round(r[2]), []).append(r)
    out = []
    for r in runs:
        if not ROW_NO.match(r[3]):
            continue
        reach = 1.5 * r[4]
        near = [s for k in range(round(r[2] - reach) - 1, round(r[2] + reach) + 2) for s in by_y.get(k, [])]
        right = [s for s in near if abs(s[2] - r[2]) < max(reach, 1.5 * s[4]) and r[1] - 0.5 < s[0] < r[1] + 60
                 and s is not r]
        first = min((s[0] for s in right), default=None)
        # the lines of the next cell (a date cell on two or three centred lines starts each line at its own x)
        if first is not None and any(CELL_DATE_START.match(s[3]) for s in right if s[0] <= first + 15):
            out.append(r)
    if out:
        left = min(a[0] for a in out)
        out = [a for a in out if a[0] <= left + 20]
    return sorted(out, key=lambda a: -a[2])


def _bands(anchors: list[tuple], hrules: list[float], fh: float) -> tuple[list[tuple], str]:
    ays = [a[2] for a in anchors]
    out = []
    for i, y in enumerate(ays):
        above = [h for h in hrules if h > y + 0.2 * fh]
        below = [h for h in hrules if h < y - 0.2 * fh]
        if not above or not below:
            break
        top, bot = min(above), max(below)
        if (i > 0 and top > ays[i - 1]) or (i + 1 < len(ays) and bot < ays[i + 1]):
            break
        out.append((top, bot))
    else:
        return out, "rules"
    out = []
    for i, y in enumerate(ays):
        up = (ays[i - 1] - y) / 2 if i > 0 else None
        dn = (y - ays[i + 1]) / 2 if i + 1 < len(ays) else None
        up = up if up is not None else (dn if dn is not None else 3 * fh)
        out.append((y + up, y - (dn if dn is not None else up)))
    return out, "midway"


def _vcols(vrules: list[tuple], bands: list[tuple]) -> list[list[float]] | None:
    """Columns between the vertical rules crossing the rows' bands (a border drawn in pieces, cell by cell, counts by
    the length its pieces cover; rules under 2.5 points apart are one border); None when fewer than nine borders cross
    more than half the rows' height."""
    top, bot = bands[0][0], bands[-1][1]
    cover: dict[float, float] = {}
    for x, y0, y1 in vrules:
        if y1 > bot and y0 < top:
            k = round(x * 2) / 2
            cover[k] = cover.get(k, 0.0) + min(y1, top) - max(y0, bot)
    xs = sorted(x for x, c in cover.items() if c > 0.5 * (top - bot))
    edges: list[list[float]] = []
    for x in xs:
        if edges and x - edges[-1][-1] < 2.5:
            edges[-1].append(x)
        else:
            edges.append([x])
    mids = [sum(e) / len(e) for e in edges]
    if len(mids) < 9:
        return None
    return [[a, b] for a, b in zip(mids, mids[1:])]
