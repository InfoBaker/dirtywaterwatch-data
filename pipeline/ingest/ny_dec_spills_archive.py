"""New York DEC's bulk spill archive: who reported each farm spill, the caller's and DEC's remarks and the point, as one
small extract for ingest/ny_dec_spills_farm.py. Run once a week on GitHub's runner by a workflow of its own
(.github/workflows/ny-spills-archive.yml), never by the hourly refresh, which only restores the extract.

Source (public, no sign-in, no token)
  https://extapps.dec.ny.gov/fs/data/spills.zip, the Department of Environmental Conservation's whole spills database
  as pipe-delimited text, rebuilt each day (HEAD on 2026-12-25: Last-Modified Fri, 25 Dec 2026 11:34:36 GMT,
  289,010,072 bytes, a strong ETag, Accept-Ranges bytes). Members on 2026-12-25:
    allspills.txt   274,747,349 packed, 696,368,251 unpacked: one line a spill (a second line for a second spiller),
                    46 columns, in no order (the whole member is inflated to find any one spill)
    allmats.txt     13,645,267 packed, 90,813,529 unpacked: one line a material of a spill, 23 columns
    allttf.txt      tank tests (not read)
    Spills_datadictionary_ftp.xlsx  DEC's data dictionary (2012; not read: its words are quoted in
                    data/sources/ny-dec-spills-farm.yaml and in the farm reader)
  Both text members are CRLF lines, one record a line (no line break inside a record), Windows-1252 text (a line that
  is valid UTF-8 is read as UTF-8; a byte Windows-1252 leaves undefined becomes U+FFFD).

Requests (direct to DEC's host, one at a time, PAUSE_S apart; at most MAX_REQUESTS a run; none after WALL_S)
  Every request asks for the body as stored (Accept-Encoding: identity), so the bytes counted are the archive's own.
  1. HEAD: Last-Modified, Content-Length and ETag. When the Last-Modified and the length are those of the extract the
     last run wrote (--previous), the run ends with nothing written (exit UNCHANGED): one request a week while DEC's
     file stands still.
  2. One GET of the whole archive to the runner's disk (--work), held to MAX_BYTES while it is received and checked
     against its stated length. A body that breaks off or ends short is asked again from where it stopped (a Range
     request with If-Range on the archive's strong ETag, as ingest/fed_nrc.py fetch_year joins its parts; at most
     MAX_RESUMES times); an answer of 200 to such a request is a newer archive, read again from its start once. An
     archive with no strong ETag is never joined: a broken body then fails the run.
  A refusal, a redirect or a page in place of the archive fails the run; the shared transport's proxy routes are not
  used (a 289 MB file a week through them would spend their byte budgets).

Reading (the zip's central directory; each member read must be stored or deflated and is bounded in its expanded size,
MAX_UNPACKED; a member whose bytes fail its CRC fails the run)
  allmats.txt first: its header must be MATS_HEADER. The farm spill numbers are the spills a line of which holds a
  material the farm reader keeps (ny_dec_spills_farm.material_class, imported, so the same words decide in both places:
  761 spills of 768 lines on 2026-12-25), each with its farm materials as written and their MedSW ("Indicates whether
  surface water is affected media").
  allspills.txt next, streamed line by line, never whole in memory: its header must be SPILLS_HEADER; only the lines of
  the farm spill numbers are read. The member is not CSV: the two remarks are written between double quotes, never
  doubled inside, and other columns can hold a stray double quote (a spiller's address, a facility's name), so a CSV
  reader merges records. A line is split by position: the first 21 columns by the first 20 pipes, the last 15 from the
  right, and between them the caller's remark, eight short coded columns and DEC's remark by a fixed pattern (MIDDLE).
  Kept of a spill, as written: ReportedBy, CallerRemark and DECRemark (between their quotes), SpillDate and RcvdDate,
  Lattitude and Longitude (DEC's spelling). Nothing of the spiller and contact columns is kept. A spill on two or more
  lines (one a spiller: 9 farm spills on 2026-12-25) keeps one entry when its kept columns agree and none when they
  differ (counts.lines_disagree). A farm line that cannot be split so is unreadable (counts.unreadable; none on
  2026-12-25).

Failed runs (exit FAILED; nothing written, so the stored extract stands and the refresh keeps reading it): any request
that fails beyond its resumes; a run past WALL_S; a Last-Modified later than the day after the run's clock (check_stamp,
on the HEAD and on the archive read); an archive over MAX_BYTES or a body other than its stated length; a zip that
cannot be read, lacks a member or holds one too large; a header other than the reader's; unreadable farm
lines over UNREADABLE_SHARE of the farm spills; no farm spill; fewer than SHORT_SHARE of the spills of the last extract
(a short or damaged archive, never a week in which most farm spills were deleted).

Output (--out, written whole at the end, then uploaded once to R2 state/ny-dec-spills-archive.json by the workflow):
  {"schema": 1, "source": URL, "last_modified", "etag", "length" (the GET's own headers), "read_at",
   "members": {name: {"packed", "unpacked"}}, "counts": {...}, "spills": {spill number: {ReportedBy, CallerRemark,
   DECRemark, SpillDate, RcvdDate, Lattitude, Longitude, "materials": [{MaterialName, MedSW}]}}}
  About 0.8 MB for 761 spills on 2026-12-25. The run's lines give counts and fixed words only, never a remark.

Run from pipeline/: python -m ingest.ny_dec_spills_archive --out FILE --work DIR [--previous FILE]
    [--file ZIP [--last-modified HTTP-DATE]]
  --file reads a saved archive in place of the network (tests, replays), with the Last-Modified its HEAD gave; --work
  is where the archive is written, and it is removed at the end.
"""
from __future__ import annotations

import json
import re
import sys
import time
import zipfile
import zlib
from pathlib import Path

import requests

from common import BROWSER_HEADERS, error_category, error_detail, now_iso
from ingest import ny_dec_spills_farm as F

URL = F.ARCHIVE_URL
SCHEMA = F.ARCHIVE_SCHEMA
MAX_BYTES = 1_000_000_000       # the archive held to this while it is received (289,010,072 bytes on 2026-12-25)
MAX_UNPACKED = {"allspills.txt": 4_000_000_000, "allmats.txt": 1_000_000_000}   # 696 MB and 91 MB on 2026-12-25
MAX_LINE = 1_000_000            # a line longer than this is unreadable (the longest farm remark: 6,239 characters)
MAX_HEADER = 65_536             # a member's header line read to this (allspills.txt's: 441 bytes)
MAX_RESUMES = 5                 # a broken body asked again from where it stopped, at most this many times
MAX_REQUESTS = 2 + MAX_RESUMES + 1      # the HEAD, the GET, the resumes and one start again on a newer archive
PAUSE_S = 1.0                   # between two requests to DEC's host
TIMEOUT = (30, 120)             # connect, and the longest wait for the next piece of the body
CHUNK = 1 << 20
WALL_S = 150 * 60               # the run stops asking after this many seconds (the workflow's job has 180 minutes)
SHORT_SHARE = 0.9               # an extract with fewer spills than this share of the last is refused
UNREADABLE_SHARE = 0.05         # unreadable farm lines over this share of the farm spills: a changed layout
UNCHANGED, FAILED = 3, 1
# identity: the body's bytes are the archive's own, so the count held to Content-Length and MAX_BYTES is the file's
HEADERS = {**BROWSER_HEADERS, "Accept": "application/zip, */*", "Accept-Encoding": "identity"}
MATS_HEADER = ("SiteID", "SpillNo", "OpUnitID", "OU", "MatID", "MatCode", "MaterialName", "CASNo", "MaterialFamily",
               "Quantity", "Units", "Recovered", "MedSoil", "MedAir", "MedIndAir", "MedGW", "MedSW", "MedDW", "MedSewer",
               "MedImpSurf", "MedSubway", "MedUtility", "Oxygenate")
SPILLS_HEADER = ("SpillNo", "SiteID", "ProgType", "ProgFacName", "DERFacID", "Address1", "Address2", "Locality", "County",
                 "ZIPCode", "SWISCode", "DECRegion", "LeadDEC", "ReferredTo", "SpillDate", "RcvdDate", "CID",
                 "ContributingFactor", "Waterbody", "Source", "ReportedBy", "CallerRemark", "CACDate", "MeetsStd",
                 "InspDate", "Penalty", "USTTrust", "Class", "CloseDate", "RemedPhase", "DECRemark", "CreateDate",
                 "UpdateDate", "SpillerName", "SpillerCompany", "spillerAddress", "SpillerCity", "SpillerState",
                 "SpillerZIP", "SpillerCountry", "ContactName", "contactPhone", "ContactExt", "AfterHours", "Lattitude",
                 "Longitude")
HEAD_N = SPILLS_HEADER.index("CallerRemark")                        # 21 columns before the caller's remark
TAIL_N = len(SPILLS_HEADER) - SPILLS_HEADER.index("DECRemark") - 1  # 15 columns after DEC's remark
MIDDLE_NAMES = SPILLS_HEADER[HEAD_N:len(SPILLS_HEADER) - TAIL_N]
_PLAIN = r'[^|"]*'
MIDDLE = re.compile(r'"(?P<CallerRemark>.*?)"' + "".join(rf"\|(?P<{n}>{_PLAIN})" for n in MIDDLE_NAMES[1:-1]) +
                    r'\|"(?P<DECRemark>.*)"', re.S)
KEPT = F.ARCHIVE_KEPT
WHEN_RE = re.compile(r"(?:\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:\.\d+)?)?")
SPILL_RE = re.compile(r"\d{7}")
NUMBER_RE = re.compile(r"\s*(?:-?\d+(?:\.\d+)?)?\s*")


class ArchiveError(ValueError):
    """A run that writes nothing; the message is a fixed word of this module, never an answer's text."""


class Clock:
    """The run's clock: monotonic seconds since the run began (a test replaces now)."""

    def __init__(self):
        self.t0 = time.monotonic()

    def now(self) -> float:
        return time.monotonic() - self.t0


class Budget:
    """Requests of the run, at most MAX_REQUESTS, none after WALL_S, PAUSE_S apart."""

    def __init__(self, clock: Clock):
        self.clock, self.made = clock, 0

    def take(self) -> None:
        if self.clock.now() > WALL_S:
            raise ArchiveError(f"the run passed its limit of {WALL_S // 60} minutes: nothing written")
        if self.made >= MAX_REQUESTS:
            raise ArchiveError("the run's request budget is spent: nothing written")
        if self.made:
            time.sleep(PAUSE_S)
        self.made += 1


# ---------------------------------------------------------------- the network

def head(budget: Budget, head_fn=None) -> dict:
    """{last_modified, length, etag} of the archive as DEC's host states them (HEAD)."""
    budget.take()
    try:
        r = (head_fn or requests.head)(URL, headers=HEADERS, timeout=TIMEOUT, allow_redirects=False)
    except requests.RequestException as e:
        raise ArchiveError(f"DEC's host did not answer the HEAD request ({error_category(e)})") from None
    try:
        return stamp_of(r)
    finally:
        r.close()


def stamp_of(r) -> dict:
    """The answer's Last-Modified, length and ETag; ArchiveError for a redirect, an error or a page."""
    if r.is_redirect:
        raise ArchiveError("DEC's host answered with a redirect: not read")
    if r.status_code != 200:
        raise ArchiveError(f"DEC's host answered HTTP {int(r.status_code)}: not read")
    ctype = str(r.headers.get("Content-Type") or "").lower()
    if "html" in ctype or "json" in ctype:
        raise ArchiveError("DEC's host answered a page in place of the archive (a bot check or a moved file): not read")
    try:
        length = int(r.headers.get("Content-Length") or "")
    except ValueError:
        raise ArchiveError("DEC's host stated no length for the archive: not read") from None
    if length > MAX_BYTES:
        raise ArchiveError(f"the archive states more than {MAX_BYTES} bytes: not read")
    return {"last_modified": r.headers.get("Last-Modified"), "length": length, "etag": r.headers.get("ETag")}


def _span(r) -> tuple[int, int, int] | None:
    m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", str(r.headers.get("Content-Range") or "").strip())
    return tuple(int(g) for g in m.groups()) if m else None


def download(dest: Path, budget: Budget, get=None) -> dict:
    """The whole archive into dest (module docstring, Requests); returns its stamp, from the answer that began it."""
    get = get or requests.get
    have, stamp, resumes, restarted = 0, None, 0, False
    with open(dest, "wb") as f:
        while True:
            headers = dict(HEADERS)
            if have:
                strong = (stamp or {}).get("etag")
                if not strong or not str(strong).startswith('"'):
                    raise ArchiveError("the archive's body broke off and it has no strong ETag to join a part to: "
                                       "not read")
                headers.update({"Range": f"bytes={have}-", "If-Range": strong})
            budget.take()
            try:
                r = get(URL, headers=headers, timeout=TIMEOUT, stream=True, allow_redirects=False)
            except requests.RequestException as e:
                if not stamp:
                    raise ArchiveError(f"DEC's host did not answer the GET request ({error_category(e)})") from None
                resumes += 1
                if resumes > MAX_RESUMES:
                    raise ArchiveError(f"the archive's body broke off {resumes} times: not read") from None
                continue
            try:
                if have and r.status_code == 200:
                    if restarted:
                        raise ArchiveError("the archive changed twice while it was read: not read")
                    restarted = True
                    f.seek(0)
                    f.truncate()
                    have, stamp = 0, stamp_of(r)            # a newer archive: read from its start
                elif have:
                    span = _span(r)
                    if r.status_code != 206 or not span or span[0] != have or span[2] != stamp["length"]:
                        raise ArchiveError("DEC's host answered another part of the archive than the one asked for: "
                                           "not read")
                else:
                    stamp = stamp_of(r)
                try:
                    for piece in r.iter_content(CHUNK):
                        if budget.clock.now() > WALL_S:
                            raise ArchiveError(f"the run passed its limit of {WALL_S // 60} minutes: nothing written")
                        have += len(piece)
                        if have > stamp["length"] or have > MAX_BYTES:
                            raise ArchiveError("the archive is longer than its stated length: not read")
                        f.write(piece)
                except requests.RequestException:
                    pass                                    # broken off: asked again from here, below
            finally:
                r.close()
            if have == stamp["length"]:
                return stamp
            resumes += 1
            if resumes > MAX_RESUMES:
                raise ArchiveError(f"the archive's body broke off {resumes} times: not read")


# ---------------------------------------------------------------- the archive

def text(line: bytes) -> str:
    """A line as text (module docstring): UTF-8 when it is valid UTF-8, else Windows-1252; its CRLF taken off."""
    line = line.rstrip(b"\r\n")
    try:
        return line.decode("utf-8")
    except UnicodeDecodeError:
        return line.decode("cp1252", errors="replace")


def member(z: zipfile.ZipFile, name: str) -> zipfile.ZipInfo:
    try:
        info = z.getinfo(name)
    except KeyError:
        raise ArchiveError(f"the archive holds no {name}: a changed archive, not read") from None
    if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ArchiveError(f"{name} is packed in a way the reader does not read: not read")
    if info.file_size > MAX_UNPACKED[name]:
        raise ArchiveError(f"{name} states more than {MAX_UNPACKED[name]} bytes unpacked: not read")
    return info


def lines(z: zipfile.ZipFile, info: zipfile.ZipInfo, header: tuple[str, ...]):
    """(line, whole) of the member's lines after its header (which must be `header`), as bytes, each read held to
    MAX_LINE: a longer line is given once, cut, with whole False, and the rest of it is passed over."""
    with z.open(info) as fh:
        got = tuple(text(fh.readline(MAX_HEADER)).split("|"))
        if got != header:
            raise ArchiveError(f"{info.filename} has other columns than the reader's: a changed archive, not read")
        while True:
            line = fh.readline(MAX_LINE + 1)
            if not line:
                return
            if len(line) > MAX_LINE and not line.endswith(b"\n"):
                cut = line
                while line and not line.endswith(b"\n"):
                    line = fh.readline(MAX_LINE + 1)
                yield cut, False
                continue
            yield line, True


def farm_spills(z: zipfile.ZipFile) -> tuple[dict[str, list[dict]], dict]:
    """{spill number: its farm materials [{MaterialName, MedSW}]} of allmats.txt, and its counts."""
    out: dict[str, list[dict]] = {}
    n = bad = 0
    for line, whole in lines(z, member(z, "allmats.txt"), MATS_HEADER):
        n += 1
        cols = text(line).split("|") if whole else []
        if len(cols) != len(MATS_HEADER):
            bad += 1
            continue
        a = dict(zip(MATS_HEADER, cols))
        if F.material_class(a["MaterialName"]) != "farm":
            continue
        num = a["SpillNo"].strip()
        if not SPILL_RE.fullmatch(num):
            bad += 1
            continue
        out.setdefault(num, []).append({"MaterialName": a["MaterialName"], "MedSW": a["MedSW"]})
    return out, {"allmats_lines": n, "allmats_unreadable": bad}


def parse_line(s: str) -> dict | None:
    """The kept columns of one allspills line (module docstring, Reading), or None for a line that cannot be split."""
    head_cols = s.split("|", HEAD_N)
    if len(head_cols) != HEAD_N + 1:
        return None
    rest = head_cols[HEAD_N].rsplit("|", TAIL_N)
    if len(rest) != TAIL_N + 1:
        return None
    m = MIDDLE.fullmatch(rest[0])
    if not m:
        return None
    row = {**dict(zip(SPILLS_HEADER[:HEAD_N], head_cols[:HEAD_N])), **m.groupdict(),
           **dict(zip(SPILLS_HEADER[len(SPILLS_HEADER) - TAIL_N:], rest[1:]))}
    rb = row["ReportedBy"]
    if not rb.strip() or '"' in rb or not WHEN_RE.fullmatch(row["SpillDate"]) or not WHEN_RE.fullmatch(row["RcvdDate"]):
        return None
    if not NUMBER_RE.fullmatch(row["Lattitude"]) or not NUMBER_RE.fullmatch(row["Longitude"]):
        return None
    return {k: row[k] for k in KEPT}


def spills_of(z: zipfile.ZipFile, farm: dict[str, list[dict]]) -> tuple[dict[str, dict], dict]:
    """{spill number: its kept columns and farm materials} of allspills.txt for the farm spills, and the counts."""
    want = {n.encode("ascii") for n in farm}
    found: dict[str, list[dict]] = {}
    n, unreadable = 0, set()
    for line, whole in lines(z, member(z, "allspills.txt"), SPILLS_HEADER):
        n += 1
        key = line.split(b"|", 1)[0].strip()
        if key not in want:
            continue
        num = key.decode("ascii")
        row = parse_line(text(line)) if whole else None
        if row is None:
            unreadable.add(num)
            continue
        found.setdefault(num, []).append(row)
    out, disagree = {}, []
    for num, rows in sorted(found.items()):
        if num in unreadable:
            continue
        if any(r != rows[0] for r in rows[1:]):
            disagree.append(num)
            continue
        out[num] = {**rows[0], "materials": farm[num]}
    reported = {}
    for e in out.values():
        reported[e["ReportedBy"]] = reported.get(e["ReportedBy"], 0) + 1
    return out, {"allspills_lines": n, "unreadable": sorted(unreadable), "lines_disagree": disagree,
                 "two_or_more_lines": sum(1 for v in found.values() if len(v) > 1),
                 "not_in_allspills": sorted(set(farm) - set(found) - unreadable),
                 "reported_by": dict(sorted(reported.items()))}


def check_stamp(stamp: dict, at: str) -> None:
    """ArchiveError when the archive's Last-Modified is later than the day after the run's clock (the farm reader
    refuses such an extract: ny_dec_spills_farm.lm_ahead)."""
    if stamp.get("last_modified") and F.lm_ahead(stamp["last_modified"], at):
        raise ArchiveError("the archive's Last-Modified is later than the day after this run's clock: not read")


def extract(path: Path, stamp: dict, previous: dict | None, at: str) -> dict:
    """The extract of a saved archive (module docstring, Reading and Output); ArchiveError when it is not whole."""
    check_stamp(stamp, at)
    try:
        with zipfile.ZipFile(path) as z:
            farm, mats = farm_spills(z)
            if not farm:
                raise ArchiveError("allmats.txt names no farm spill: not the archive the reader knows, not read")
            spills, counts = spills_of(z, farm)
            members = {i.filename: {"packed": i.compress_size, "unpacked": i.file_size} for i in z.infolist()}
    except (zipfile.BadZipFile, zlib.error, EOFError):
        raise ArchiveError("the archive cannot be read as a zip (damaged or cut short): not read") from None
    if len(counts["unreadable"]) > UNREADABLE_SHARE * len(farm):
        raise ArchiveError(f"{len(counts['unreadable'])} farm spills' lines cannot be split: a changed layout, not read")
    if not spills:
        raise ArchiveError("no farm spill could be read: not read")
    last = len((previous or {}).get("spills") or {})
    if len(spills) < SHORT_SHARE * last:
        raise ArchiveError(f"the archive gives {len(spills)} farm spills where the last extract held {last}: a short "
                           "archive, not written")
    return {"schema": SCHEMA, "source": URL, **stamp, "read_at": at, "members": members,
            "counts": {**mats, **counts, "farm_spills": len(farm), "spills": len(spills)}, "spills": spills}


def previous_of(path: str | None) -> dict | None:
    """The last extract (--previous), or None when there is none or it cannot be read."""
    if not path or not Path(path).is_file():
        return None
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("schema") == SCHEMA else None


def same_archive(a: dict | None, stamp: dict) -> bool:
    """Whether the HEAD's Last-Modified and length are those of the last extract."""
    return bool(a) and bool(stamp.get("last_modified")) and a.get("last_modified") == stamp["last_modified"] \
        and a.get("length") == stamp["length"]


# ---------------------------------------------------------------- the run

def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else default


def write_whole(path: Path, d: dict) -> int:
    """Write the extract at once (a temporary file, then replaced); its size in bytes."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    body = json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    tmp.write_bytes(body)
    tmp.replace(path)
    return len(body)


def main(argv=None, get=None, head_fn=None, clock: Clock | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    out = _arg(argv, "--out")
    work = _arg(argv, "--work")
    saved = _arg(argv, "--file")
    if not out or (not work and not saved):
        print("ny-dec-spills-archive: --out and --work (or --file) are needed", flush=True)
        return FAILED
    at = now_iso()
    previous = previous_of(_arg(argv, "--previous"))
    budget = Budget(clock or Clock())
    zpath = Path(saved) if saved else Path(work) / "spills.zip"
    t0 = budget.clock.now()
    try:
        if saved:
            stamp = {"last_modified": _arg(argv, "--last-modified"), "length": zpath.stat().st_size, "etag": None}
        else:
            stamp = head(budget, head_fn)
            check_stamp(stamp, at)
            if same_archive(previous, stamp):
                print(f"ny-dec-spills-archive: unchanged since the last extract (Last-Modified {stamp['last_modified']},"
                      f" {stamp['length']} bytes); 1 request, nothing written", flush=True)
                return UNCHANGED
            zpath.parent.mkdir(parents=True, exist_ok=True)
            stamp = download(zpath, budget, get)
        took = budget.clock.now() - t0
        d = extract(zpath, stamp, previous, at)
        size = write_whole(Path(out), d)
    except ArchiveError as e:
        print(f"ny-dec-spills-archive: failed: {error_detail(e)}; {budget.made} requests, nothing written", flush=True)
        return FAILED
    except OSError as e:
        print(f"ny-dec-spills-archive: failed: the archive could not be kept or read on disk ({type(e).__name__}); "
              f"{budget.made} requests, nothing written", flush=True)
        return FAILED
    finally:
        if not saved:
            zpath.unlink(missing_ok=True)
    c = d["counts"]
    print(f"ny-dec-spills-archive: Last-Modified {d['last_modified']}, {d['length']} bytes in {took:.0f} s, "
          f"{budget.made} requests; allmats {c['allmats_lines']} lines, allspills {c['allspills_lines']} lines; "
          f"{c['farm_spills']} farm spills, {c['spills']} kept, {len(c['unreadable'])} unreadable, "
          f"{len(c['lines_disagree'])} whose lines disagree; reported by {c['reported_by']}; "
          f"extract {size} bytes", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
