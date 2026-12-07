"""Decision 57 (owner, 2026-11-25): public records are shown as the source wrote them. No committed registry or
reference file under data/ carries a removal marker ("[house number removed]", "[name removed]", "[phone removed]",
"[email removed]", "[removed]") left by a build made before then; the one redaction is the private removal list,
applied at export (export/removals.py), never in a committed file.

An exception is listed below only with its reason, by file and exact text, so a new marker anywhere else fails.
data/sources/*.yaml (source definitions, their own tests) is not read here.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCANNED = (".json", ".geojson", ".csv", ".txt", ".md")
# the markers the scrubs wrote, whole or cut at either end by a length limit ("name removed] estimated ...")
MARKER = re.compile(r"\[(?:house number|name|phone|e-?mail|address) removed|"
                    r"(?:house number|name|phone|e-?mail|address) removed\]|\[removed\]", re.I)

# (file, exact text) -> reason
WAITING_FOR_A_REREAD = ("data/waters-nhd.json quotes the receiving-water text of event records saved before "
                        "2026-11-25 (skipped and targets); the next waters-nhd build after those records are read "
                        "again from their source rewrites it")
EXCEPTIONS = {
    ("data/waters-nhd.json",
     "Intially reported as no release to waterways. SSO contained, but pooling in parking lot. Today I contacted the "
     "Manager of the Starbucks who provided the Shopping center's facilities' contact ([name removed] [phone removed]) "
     "who did not answer the phone nor return my c"): WAITING_FOR_A_REREAD,
    ("data/waters-nhd.json", "the city drain at [house number removed] Watson Plaza Dr"): WAITING_FOR_A_REREAD,
    ("data/waters-nhd.json",
     "May be reaching Swan Creek and the Potomac at Fort Washington, PG CO ? Sewer is shared by nearby owner that "
     "connects to main. Has been reported it has been leaking for years.([name removed])"): WAITING_FOR_A_REREAD,
    ("data/waters-nhd.json", "name removed] estimated the final volume"): WAITING_FOR_A_REREAD,
    ("data/waters-nhd.json", "[name removed] estimated the final volume to be 250 gallons."): WAITING_FOR_A_REREAD,
}


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", "data"], check=True,
                         stdout=subprocess.PIPE).stdout.decode().split("\0")
    return sorted(f for f in out if f.endswith(SCANNED) and not f.startswith("data/sources/"))


def strings(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield str(k)
            yield from strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from strings(v)
    elif isinstance(o, str):
        yield o


def marked(path: str, text: str) -> list[str]:
    """The texts of one file that carry a marker: each JSON string (keys too) of a JSON file, each line of another."""
    if not MARKER.search(text):
        return []
    if path.endswith((".json", ".geojson")):
        return [s for s in strings(json.loads(text)) if MARKER.search(s)]
    return [line for line in text.splitlines() if MARKER.search(line)]


def test_no_committed_registry_or_reference_file_carries_a_removal_marker():
    files = tracked_files()
    assert "data/beaches-epa.json" in files and "data/waters-nhd.json" in files and "data/dischargers.json" in files
    found = {}
    for f in files:
        for s in marked(f, (ROOT / f).read_text(encoding="utf-8", errors="replace")):
            if (f, s) not in EXCEPTIONS:
                found.setdefault(f, []).append(s[:160])
    assert not found, f"removal markers in committed files (decision 57): {found}"


def test_every_exception_names_its_reason_and_a_tracked_file():
    files = set(tracked_files())
    for (f, s), why in EXCEPTIONS.items():
        assert f in files and MARKER.search(s) and len(why) > 40, (f, s)


def test_the_marker_pattern_finds_whole_and_cut_markers_and_not_the_sources_own_words():
    for s in ("CSO - [house number removed] S State St", "contact ([name removed] [phone removed])",
              "name removed] estimated the final volume", "write to [email removed]", "[e-mail removed]",
              "reporterName: [removed]", "cut at [house num" "ber removed"):
        assert MARKER.search(s), s
    # Virginia's own text says "(name removed)": a source's words, not a scrub's marker (no build ever wrote it)
    for s in ("05/27/2025 email from the operator (name removed) indicated", "Geometric mean may not exceed 14 FC",
              "the marker was removed in 2026", "Holder of permit IN0020215"):
        assert not MARKER.search(s), s


def test_marked_reads_json_strings_and_keys_and_other_files_by_line():
    doc = json.dumps({"a": ["ok", {"b": "at [house number removed] Main St"}], "[name removed]": 1})
    assert sorted(marked("x.json", doc)) == ["[name removed]", "at [house number removed] Main St"]
    assert marked("x.csv", "id,name\n1,ok\n2,[phone removed]\n") == ["2,[phone removed]"]
    assert marked("x.json", json.dumps({"a": "clean"})) == []
