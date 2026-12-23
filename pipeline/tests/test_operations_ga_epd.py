"""The reader of the Georgia Environmental Protection Division's list of facilities covered under its General NPDES
Permit for Animal Feeding Operations (GAG930000), on a PDF package built here: 81 pages, the list on the first page and
the permit's dates on page 18, every run at the position the division's own package draws it (read 2026-12-23). The
rows are invented (fixtures/operations/ga-gag930000-rows.json): every name and permit number in them is invented.
Expected mappings are written out here, never read from the reader's own tables.

Run from pipeline/: python -m pytest tests/test_operations_ga_epd.py -q
"""
from __future__ import annotations

import copy
import json
import logging
import re
from pathlib import Path

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from operations import base, ga_epd_gag930000 as GA, schema
from operations.schema import KEYS, check_operation

FIX = Path(__file__).parent / "fixtures" / "operations"
ROOT = Path(__file__).resolve().parents[2]
AT = "2026-12-23T07:41:00Z"
ROWS = json.loads((FIX / "ga-gag930000-rows.json").read_text())
KIND = "General NPDES Permit for Animal Feeding Operations"


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for k, x in v.items():
            yield k
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


# ------------------------------------------------------------------ a package in the division's layout

def pdf(pages: dict, count: int = 81) -> bytes:
    """A PDF of `count` pages (612 by 792 points) whose pages {index: [(x, y, text), ...]} draw each run at its
    position in Helvetica (WinAnsiEncoding, so an en dash is one byte); the other pages are blank."""
    def esc(t):
        return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [" + " ".join(f"{4 + i} 0 R" for i in range(count)) + f"] /Count {count} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    streams = {}
    for i in range(count):
        if i in pages:
            streams[i] = 4 + count + len(streams)
        objs.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >>"
                    + (f" /Contents {streams[i]} 0 R" if i in pages else "") + " >>")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    for i, no in streams.items():
        content = "".join(f"BT /F1 12 Tf 1 0 0 1 {x} {y} Tm ({esc(t)}) Tj ET\n" for x, y, t in pages[i]).encode("cp1252")
        offsets.append(len(out))
        out += f"{no} 0 obj\n<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream\nendobj\n"
    size = len(offsets) + 1
    xref = len(out)
    out += f"xref\n0 {size}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{off:010d} 00000 n \n".encode() for off in offsets)
    out += f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


# the summary page's fixed runs and the permit's first page as the division's package draws them (x, y, text)
SUMMARY = [(54.0, 42.1, "General NPDES Permit GAG930000 November 2022 "), (54.0, 28.3, "Animal Feeding Operations"),
           (498.8, 28.3, "Page 1"), (253.6, 662.6, "SUMMARY PAGE "), (54.0, 635.0, "Permit Name"),
           (122.3, 635.0, f" {KIND} "), (54.0, 607.4, "NPDES Permit No. "), (162.0, 607.4, "GAG930000   "),
           (54.0, 579.8, "This is a reissuance of the General NPDES Permit for Animal Feeding Operations.  "),
           (54.0, 524.6, "List of Facilities Covered under the Existing General NPDES Permit  "),
           (54.0, 345.2, "Please Note the Following Changes to the Proposed NPDES Permit from The Existing Permit "),
           (54.0, 317.6, "Part II.A.1. ")]
COVER = [(54.0, 720.0, "Permit No. GAG930000 "), (54.0, 706.0, "Issuance Date:     "),
         (54.0, 600.0, "This general permit shall become effective on December 1, 2022. "),
         (54.0, 586.0, "This permit and the authorization to discharge shall expire at midnight November 30, 2027. "),
         (54.0, 560.0, "Environmental Protection Division "), (54.0, 546.0, "11/18/2022")]
TOP, STEP = 497.0, 13.8


def row_runs(rows: list[dict]) -> list:
    """Each row as the package draws it: from x 72.0, one row every 13.8 points down from y 497.0; a name with a dash
    is three runs (the dash in another font in the package), and the second row's number is a run of its own."""
    runs = []
    for i, a in enumerate(rows):
        y, n = round(TOP - i * STEP, 1), a.get("number", i + 1)
        text = f"{n}. {a['name']} ({a['permit']})"
        if " – " in a["name"]:
            head, tail = text.split(" – ", 1)
            if i == 1:
                runs += [(72.0, y, f"{n}."), (90.0, y, head[len(f"{n}."):] + " ")]
            else:
                runs += [(72.0, y, head + " ")]
            runs += [(187.9, y, "–"), (194.0, y, " " + tail)]
        else:
            runs.append((a.get("x", 72.0), y, text))
    return runs


def package(rows=None, summary=None, cover=None, count: int = 81) -> bytes:
    rows = ROWS if rows is None else rows
    return pdf({0: (SUMMARY if summary is None else summary) + row_runs(rows),
                17: COVER if cover is None else cover}, count)


def ga(rows=None):
    got = GA.table_rows(package(rows))
    recs, dropped, notes, withheld = GA.build(copy.deepcopy(got), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def response(url: str, body: bytes, status: int = 200, ctype: str = "application/pdf") -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, body, True
    r.headers = CaseInsensitiveDict({"Content-Type": ctype})
    return r


class Host:
    def __init__(self, body: bytes, status: int = 200):
        self.body, self.status, self.calls = body, status, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        return response(url, self.body if self.status == 200 else b"", self.status)


def run(web, state: Path, at=AT) -> dict:
    ctx = base.Context(source_id=GA.SOURCE_ID, read_at=at, meter=base.Meter(), get=web, sleep=lambda s: None)
    return base.run_source(GA, ctx, state)


# ------------------------------------------------------------------ the layout and the rows

def test_the_layout_is_the_packages_own():
    assert GA.URL == ("https://epd.georgia.gov/document/document/"
                      "gag930000-general-npdes-permit-animal-feeding-operations-2022/download")
    assert GA.DOCUMENT["pages"] == 81 and GA.DOCUMENT["summary"] == 0 and GA.DOCUMENT["permit"] == 17
    assert GA.DOCUMENT["heading"] == ("List of Facilities Covered under the Existing General NPDES Permit", 524.6, 54.0)
    assert GA.KIND == KIND and GA.MASTER == "GAG930000" and GA.DOCUMENT["rows"] == 10 == len(ROWS)
    assert (GA.SOURCE_ID, GA.STATE, GA.VERSION) == ("ga-epd-gag930000", "GA", 1)


def test_every_row_is_read_as_written_in_its_order():
    rows = GA.table_rows(package())
    assert [a["number"] for a in rows] == list(range(1, 11))
    # a name drawn in three runs (the dash in another font) is read whole, its blanks as written
    assert rows[0] == {"number": 1, "name": "Example Hollow Dairy – Example Hollow Barn 2", "permit": "GAG939901"}
    assert rows[1] == {"number": 2, "name": "Example Ridge Dairy – Barn 1", "permit": "GAG939902"}
    assert [a["permit"] for a in rows] == [a["permit"] for a in ROWS]
    assert [a["name"] for a in rows] == [a["name"] for a in ROWS]


def test_every_record_passes_the_shared_check_and_one_is_written_out():
    recs, dropped, notes, withheld = ga()
    assert len(recs) == 10 and dropped == {} and withheld == []
    assert notes == {"cells left blank: they read as a telephone number or e-mail address": 1,
                     "operations without a point": 10, "operations with a federal permit number": 10}
    for r in recs.values():
        check_operation(r)
        assert list(r) == [k for k in KEYS if k in r]
        assert (r["lat"], r["lon"], r["point_basis"]) == (None, None, "none")
        assert (r["status_as_written"], r["dates_as_written"], r["record_url"]) == (None, {}, None)
        assert r["address_as_written"] is None and r["town_as_written"] is None and r["county_as_written"] is None
        assert r["animals_as_written"] == [] and r["type_as_written"] is None
        assert r["norm"] == {"family": "not_stated", "status": "not_stated", "class_as_listed": None}
        assert r["link_ids"] == {"npdes_permit": r["source_key"], "master_general_permit": "GAG930000"}
        assert r["permits"] == [{"number": r["source_key"], "kind_as_written": KIND}]
        assert re.fullmatch(r"GAG93\d{4}", r["source_key"]) and "key_basis" not in r
    r = recs["GAG939961"]
    assert r["operation_id"] == "ga-epd-gag930000:GAG939961" and r["state"] == "GA"
    assert r["name_as_written"] == "Example Creek Dairy, LLC"


def test_contact_text_in_a_name_is_blanked_and_counted():
    recs = ga()[0]
    assert recs["GAG939964"]["name_as_written"] is None
    for r in recs.values():
        assert not any(schema.reads_as_contact(s) for s in strings(r))


def test_records_are_stable_across_row_order():
    rows = GA.table_rows(package())
    assert GA.build(copy.deepcopy(rows), AT) == GA.build(list(reversed(copy.deepcopy(rows))), AT)


@pytest.mark.parametrize("change", ["heading", "next", "permit_name", "master", "header", "pages", "not_pdf",
                                    "effective", "expiry", "signed", "edge", "gap", "twice", "prefix", "form",
                                    "empty", "last_row", "extra_row"])
def test_a_package_not_in_the_form_the_reader_knows_fails_the_read(change):
    rows, summary, cover, count = copy.deepcopy(ROWS), list(SUMMARY), list(COVER), 81

    def swap(runs, old, new):
        return [(x, y, new if t.strip() == old else t) for x, y, t in runs]
    if change == "heading":
        summary = swap(summary, "List of Facilities Covered under the Existing General NPDES Permit", "List of Farms")
    elif change == "next":
        summary = [r for r in summary if not r[2].startswith("Please Note")]
    elif change == "permit_name":
        summary = swap(summary, KIND, "General LAS Permit for Animal Feeding Operations")
    elif change == "master":
        summary = swap(summary, "GAG930000", "GAG940000")
    elif change == "header":
        summary = swap(summary, "General NPDES Permit GAG930000 November 2022", "General NPDES Permit GAG930000 2027")
    elif change == "pages":
        count = 82
    elif change == "effective":
        cover = swap(cover, "This general permit shall become effective on December 1, 2022.",
                     "This general permit shall become effective on December 1, 2027.")
    elif change == "expiry":
        cover = [r for r in cover if "expire" not in r[2]]
    elif change == "signed":
        cover = swap(cover, "11/18/2022", "11/18/2027")
    elif change == "edge":
        rows[2]["x"] = 90.0
    elif change == "gap":
        rows[3]["number"] = 5
    elif change == "twice":
        rows[4]["permit"] = rows[3]["permit"]
    elif change == "prefix":
        rows[4]["permit"] = "GAG949901"
    elif change == "form":
        rows[4]["permit"] = "GAG93990"
    elif change == "empty":
        rows = []
    elif change == "last_row":
        rows = rows[:-1]                    # numbered 1 to 9: the numbering alone would pass it
    elif change == "extra_row":
        rows.append({"name": "Example Added Dairy", "permit": "GAG939969"})
    body = b"<html>Just a moment...</html>" if change == "not_pdf" else package(rows, summary, cover, count)
    with pytest.raises(base.ReadError) as e:
        GA.table_rows(body)
    assert e.value.kind in ("malformed", "columns", "count_mismatch", "empty")


def test_pypdfs_own_warnings_are_not_logged_and_its_level_is_restored(caplog):
    log = logging.getLogger("pypdf")
    before = log.level
    seen = []

    def warn(page):
        logging.getLogger("pypdf").warning("a warning naming part of a document")
        seen.append(page)
        return []
    with caplog.at_level(logging.WARNING):
        GA._quiet(warn, 0)
    assert seen == [0] and not [r for r in caplog.records if r.name == "pypdf"]
    assert log.level == before


# ------------------------------------------------------------------ a whole run

def test_a_whole_run_is_one_request_and_counts_the_lists_own_numbers(tmp_path):
    web = Host(package())
    e = run(web, tmp_path)
    assert web.calls == [GA.URL]
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert (e["last_run"]["rows_read"], e["last_run"]["stated_count"], e["last_run"]["count"]) == (10, 10, 10)
    assert e["last_run"]["requests"] == 1
    doc = json.loads((tmp_path / "ga-epd-gag930000.json").read_text())
    assert doc["version"] == 1 and doc["source_updated"] is None
    line = base.log_line(e)
    assert "Example" not in line and "GAG9399" not in line


def test_a_package_that_is_gone_keeps_nothing(tmp_path):
    e = run(Host(b"", 404), tmp_path)
    assert e["failure"]["kind"] == "refused" and e["last_good"] is None


# ------------------------------------------------------------------ registered, and its registry file

def registry() -> dict:
    return yaml.safe_load((ROOT / "data" / "sources" / "ga-epd-gag930000.yaml").read_text())


def test_the_reader_is_registered_before_epas_and_named_in_the_workflow():
    assert "ga_epd_gag930000" in base.READERS
    assert base.READERS.index("ga_epd_gag930000") < base.READERS.index("us_epa_icis_cafo")
    text = (ROOT / ".github" / "workflows" / "operations.yml").read_text()
    assert "ga-epd-gag930000" in text


def test_the_registry_file():
    reg = registry()
    assert reg["id"] == GA.SOURCE_ID and reg["states"] == ["GA"] and reg["url"] == GA.URL
    assert reg["name"] == ("Georgia EPD General NPDES Permit for Animal Feeding Operations (GAG930000): list of "
                           "covered facilities")
    assert reg["attribution"] == "Georgia Environmental Protection Division"
    assert reg["listed_as"] == "facility" and reg["gives_no_status"] is True
    assert reg["gives_no_status_basis"]["list"]["url"] == GA.URL
    assert reg["gives_no_status_basis"]["list"]["heading"] == GA.DOCUMENT["heading"][0]
    assert "lists_only_current" not in reg and "points_from_epa" not in reg
    assert reg["data_date"] == "2022-11-18"                   # the director's signature date on the permit
    # shown beside EPA's permit file, without the facilities EPA's file lists too; what the list is, and its date
    assert reg["beside_epa"] is True
    assert reg["note"] == ("The list names the facilities covered under the general permit when the division "
                           "reissued it in November 2022.")
    assert reg["description"].endswith("It does not record releases.")
    assert reg["checked"] == "2026-12-23" and reg["enabled"] is True and reg["role"] == "permits"
    assert reg["kind"] == "pdf" and reg["level"] == "state"


def test_the_fixture_holds_invented_names_and_numbers_only():
    for a in ROWS:
        assert re.search(r"Example|Sample", a["name"]) and a["permit"].startswith("GAG9399")
