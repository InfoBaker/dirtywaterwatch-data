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
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    reader = pypdf.PdfReader(io.BytesIO(content))
    out, bad = [], 0
    for i, page in enumerate(reader.pages):
        if i >= limit:
            break
        try:
            out.append(page.extract_text() or "")
        except Exception:       # noqa: BLE001 - one unreadable page never stops the report; it is counted
            out.append("")
            bad += 1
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
