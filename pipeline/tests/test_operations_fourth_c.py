"""Readers of three small feeding-operation lists: Delaware DNREC's public notices of CAFO general permit applications,
West Virginia DEP's NPDES permits of concentrated animal feeding operations and Maine DEP's MEPDES licences of
concentrated animal feeding operations, on invented pages and rows in each source's own form (fixtures/operations/;
the layer descriptions are cut to their field names, types and aliases). Every name, place, number, telephone number
and e-mail address in them is invented. Expected mappings are written out here, never read from the readers' own
tables.
Run from pipeline/: python -m pytest tests/test_operations_fourth_c.py -q
"""
from __future__ import annotations

import copy
import itertools
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import yaml
from requests.structures import CaseInsensitiveDict

from operations import base, schema
from operations import de_dnrec_cafo_notices as DE, me_dep_cafo as ME, wv_dep_cafo as WV

FIX = Path(__file__).parent / "fixtures" / "operations"
ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "data" / "sources"
AT = "2026-12-22T07:41:00Z"
WV_ROWS = json.loads((FIX / "wv-cafo-rows.json").read_text())
WV_LAYER = json.loads((FIX / "wv-cafo-layer.json").read_text())
ME_ROWS = json.loads((FIX / "me-cafo-rows.json").read_text())
ME_LAYER = json.loads((FIX / "me-cafo-layer.json").read_text())
# invented MEPDES numbers standing for the reader's table of licences
ME_TABLE = ("ME0999901", "ME0999902", "ME0999903", "ME0999904", "ME0999905", "ME0999906")
NOTICE_NEW = "https://dnrec.delaware.gov/public-notices/wr20990002/"
NOTICE_HEARING = "https://dnrec.delaware.gov/public-notices/wr20990001/"
NOTICE_OLD = "https://dnrec.delaware.gov/public-notices/example-general-cafo-permits/"
NOTICE_TEXT = "https://dnrec.delaware.gov/2018/01/30/example-general-cafo-permits/"
PAGES = {DE.TAG: "de-cafo-tag.html", NOTICE_NEW: "de-cafo-notice-new.html",
         NOTICE_HEARING: "de-cafo-notice-hearing.html", NOTICE_OLD: "de-cafo-notice-old.html",
         NOTICE_TEXT: "de-cafo-notice-text.html"}
# every contact value or address the fixtures carry in a cell no reader keeps
NEVER = ("Example Owner", "Example Mail Rd", "Mailtown", "PO Box 900", "555-555-0101", "owner@example.org",
         "555-0102", "example.section@example.org", "Example Farm Rd", "Example Company LLC", "900 Example Road",
         "Example Office", "555-555-0103", "Example comment", "WVX-0000", "Example Section")


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)
    monkeypatch.setattr(ME, "LICENCES", ME_TABLE)


def response(url: str, body: bytes, ctype: str, status: int = 200) -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, body, True
    r.headers = CaseInsensitiveDict({"Content-Type": ctype})
    return r


class Site:
    """Delaware's pages from the fixtures (or replacements), each request recorded."""

    def __init__(self, pages=None):
        self.pages = {u: (FIX / f).read_bytes() for u, f in PAGES.items()}
        self.pages.update(pages or {})
        self.calls = []

    def __call__(self, url, **kw):
        self.calls.append(url)
        if url not in self.pages:
            return response(url, b"not found", "text/html", 404)
        return response(url, self.pages[url], "text/html; charset=UTF-8")


class Layer:
    """An ArcGIS layer answering its description, the count and offset pages from the fixture rows, with only the
    columns asked for."""

    def __init__(self, rows, layer):
        self.layer = layer
        self.oid = next(f["name"] for f in layer["fields"] if f["type"] == "esriFieldTypeOID")
        self.rows = sorted(rows, key=lambda a: a[self.oid])
        self.fields = {f["name"]: f for f in layer["fields"]}
        self.calls, self.count = [], None

    def __call__(self, url, **kw):
        self.calls.append(url)
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if not parts.path.endswith("/query"):
            return response(url, json.dumps(self.layer).encode(), "application/json")
        if q.get("returnCountOnly") == "true":
            n = len(self.rows) if self.count is None else self.count
            return response(url, json.dumps({"count": n}).encode(), "application/json")
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        want = list(self.rows[0]) if q["outFields"] == "*" else q["outFields"].split(",")
        page = [{k: a[k] for k in want} for a in self.rows[off:off + n]]
        return response(url, json.dumps({"fields": [self.fields[k] for k in want],
                                         "features": [{"attributes": a} for a in page]}).encode(), "application/json")


def run(mod, web, state: Path, at=AT) -> dict:
    ctx = base.Context(source_id=mod.SOURCE_ID, read_at=at, meter=base.Meter(), get=web, sleep=lambda s: None)
    return base.run_source(mod, ctx, state)


def saved(state: Path, sid: str) -> dict:
    return json.loads((state / f"{sid}.json").read_text())


def asked(rows, mod, oid):
    return [{k: a[k] for k in (oid, *mod.COLUMNS)} for a in rows]


def wv(rows=None):
    rows = asked(WV_ROWS, WV, "objectid") if rows is None else rows
    recs, dropped, notes, withheld = WV.build(copy.deepcopy(rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def me(rows=None):
    rows = asked(ME_ROWS, ME, "OBJECTID") if rows is None else rows
    recs, dropped, notes, withheld = ME.build(copy.deepcopy(rows), AT)
    return {r["source_key"]: r for r in base.check_records(recs)}, dropped, notes, withheld


def notices(pages=None, order=None):
    site = Site(pages)
    urls = order or [NOTICE_NEW, NOTICE_HEARING, NOTICE_OLD, NOTICE_TEXT]
    return [DE.read_notice(u, DE.parse(site.pages[u])) for u in urls]


def de(pages=None, order=None):
    recs, dropped, notes, withheld, rows = DE.build(notices(pages, order), AT)
    return {r["name_as_written"]: r for r in base.check_records(recs)}, dropped, notes, withheld, rows


def strings(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from strings(x)


def page_with(name: str, old: str, new: str) -> bytes:
    text = (FIX / name).read_text()
    assert old in text
    return text.replace(old, new).encode()


# ------------------------------------------------------------------ Delaware

def test_delaware_tag_page_lists_the_english_notices_only():
    urls, pages, skipped, others = DE.notice_links(DE.parse((FIX / "de-cafo-tag.html").read_bytes()))
    assert urls == [NOTICE_NEW, NOTICE_HEARING, NOTICE_OLD, NOTICE_TEXT]
    assert pages == [] and skipped == 2 and others == 2       # the two copies; a menu page and the program page


def test_delaware_tag_page_without_its_heading_fails():
    body = page_with("de-cafo-tag.html", 'Pages Tagged With: "cafo"', "Example heading")
    with pytest.raises(base.ReadError) as e:
        DE.notice_links(DE.parse(body))
    assert e.value.kind == "malformed"


def test_delaware_further_tag_pages_are_followed():
    more = page_with("de-cafo-tag.html", '<h2><a href="https://dnrec.delaware.gov/public-notices/wr20990001/">',
                     f'<h2><a href="{DE.TAG}page/2/">Older</a></h2><h2><a href="https://dnrec.delaware.gov/public-notices/wr20990001/">')
    page2 = page_with("de-cafo-tag.html", "wr20990002/", "wr20990003/")
    site = Site({DE.TAG: more, DE.TAG + "page/2/": page2,
                 "https://dnrec.delaware.gov/public-notices/wr20990003/": (FIX / "de-cafo-notice-hearing.html").read_bytes()})
    ctx = base.Context(source_id=DE.SOURCE_ID, read_at=AT, meter=base.Meter(), get=site, sleep=lambda s: None)
    res = DE.read(ctx, {})
    assert DE.TAG + "page/2/" in site.calls
    assert "https://dnrec.delaware.gov/public-notices/wr20990003/" in site.calls
    assert res.notes["notices read"] == 5


def test_delaware_records_from_the_notices():
    recs, dropped, notes, withheld, rows = de()
    assert rows == 11 and dropped == {} and withheld == []
    assert sorted(recs) == ["Example Earlier Farm", "Example Mixed Farm", "Example Older Farm",
                            "Example Poultry Farm LLC", "Example Second Farm", "Example Text Farm",
                            "Example Two Kinds Farm", "Example Unplaced Farm", "Jane Example"]
    r = recs["Example Poultry Farm LLC"]
    assert r["town_as_written"] == "Exampleville" and r["county_as_written"] is None
    assert r["address_as_written"] is None and r["address_basis"] is None
    assert r["animals_as_written"] == [{"label": "Animal Number", "kind": "Chicken", "count": 306000}]
    assert r["status_as_written"] == "applied for coverage"
    assert r["norm"] == {"family": "poultry", "status": "not_stated", "class_as_listed": None}
    assert r["dates_as_written"] == {"Published": "2099-10-21", "Comments due": "2099-11-20"}
    assert r["link_ids"] == {"dnrec_notice": "WR20990002"}
    assert r["key_basis"] == "farm name and town, case, punctuation and a plural ending folded"
    assert r["lat"] is None and r["point_basis"] == "none" and r["record_url"] is None and r["permits"] == []
    assert recs["Example Second Farm"]["animals_as_written"] == [
        {"label": "Animal Number", "kind": "Chickens", "count": 96000}]          # the cell's blanks trimmed


def test_delaware_notes_count_every_kind_of_notice():
    _recs, _dropped, notes, _withheld, _rows = de()
    assert notes == {
        "notices read": 4, "notices with a farm table": 2, "notices with no farm table": 1,
        "notices that list farms in text, not a table": 1, "farms read from text, not a table": 3,
        "second-kind rows": 2, "farms named in more than one notice": 2,
        "animal codes written in words (the notice defines them)": 4,
        "animal numbers kept as written (not a number)": 1, "animal kinds with no family in the table": 1,
        "operations without a point": 9}


def test_delaware_a_second_kind_row_belongs_to_the_farm_above():
    r = de()[0]["Example Mixed Farm"]
    assert r["animals_as_written"] == [{"label": "Animal Number", "kind": "Chicken", "count": 48000},
                                       {"label": "Animal Number", "kind": "Dairy Cow", "count": 125}]
    assert r["norm"]["family"] == "mixed"
    assert r["town_as_written"] == "Sampletown"                    # "Sampletown, DE" with no ZIP code


def test_delaware_codes_in_words_only_where_the_notice_defines_them():
    recs = de()[0]
    assert recs["Jane Example"]["animals_as_written"] == [
        {"label": "Animal Number", "kind": "Chickens", "count": "about 50,000"}]
    assert recs["Example Earlier Farm"]["animals_as_written"] == [
        {"label": "Animal Number", "kind": "Laying hens", "count": 40000}]
    undefined = page_with("de-cafo-notice-new.html", "125,000 chickens (C), ", "125,000 chickens, ")
    recs, _d, notes, _w, _r = de({NOTICE_NEW: undefined})
    assert recs["Jane Example"]["animals_as_written"][0]["kind"] == "C"
    assert notes["animal codes kept as written (not defined in the notice)"] == 1


def test_delaware_a_person_named_as_the_farm_is_kept_as_the_notice_writes_it():
    r = de()[0]["Jane Example"]
    assert r["name_as_written"] == "Jane Example" and r["town_as_written"] == "Exampleville"


def test_delaware_never_reads_the_owner_cell_or_an_address_or_a_contact_line():
    recs = de()[0]
    text = json.dumps(recs)
    for v in NEVER:
        assert v not in text, v
    for r in recs.values():
        assert r["address_as_written"] is None


def test_delaware_a_placeholder_town_is_no_town():
    r = de()[0]["Example Unplaced Farm"]
    assert r["town_as_written"] is None
    assert r["animals_as_written"] == [{"label": "Animal Number", "kind": "Emu", "count": 12}]
    assert r["norm"]["family"] == "not_stated"


def test_delaware_a_farm_in_two_notices_is_read_from_the_latest():
    r = de()[0]["Example Older Farm"]
    assert r["animals_as_written"] == [{"label": "Animal Number", "kind": "Chickens", "count": 110000}]
    assert r["dates_as_written"]["Published"] == "2099-10-21"
    assert r["link_ids"] == {"dnrec_notice": ["WR20990002", "example-general-cafo-permits"]}


def test_delaware_keys_are_stable_whatever_the_order():
    a = de()[0]
    b = de(order=[NOTICE_TEXT, NOTICE_OLD, NOTICE_HEARING, NOTICE_NEW])[0]
    assert a == b
    assert a["Example Poultry Farm LLC"]["source_key"] == DE.key_of("Example Poultry Farm LLC", "Exampleville")
    assert re.fullmatch(r"f[0-9a-f]{16}", a["Example Poultry Farm LLC"]["source_key"])


def test_delaware_a_farm_spelled_with_a_plural_ending_and_other_case_in_a_later_notice_is_one_operation():
    later = page_with("de-cafo-notice-new.html", "<tr><td>Example Older Farm<br>600 Example Farm Rd",
                      "<tr><td>EXAMPLE OLDER FARMS,<br>600 Example Farm Rd.")
    recs, dropped, _n, withheld, _r = de({NOTICE_NEW: later})
    assert "Example Older Farm" not in recs and dropped == {} and withheld == []
    r = recs["EXAMPLE OLDER FARMS,"]
    assert r["link_ids"] == {"dnrec_notice": ["WR20990002", "example-general-cafo-permits"]}
    assert r["source_key"] == DE.key_of("Example Older Farm", "Exampleville") == DE.key_of("example older farms",
                                                                                          "EXAMPLEVILLE")
    assert DE.fold("Example's Older Farms, LLC") == "example older farm llc" and DE.fold("Ross Farm") == "ross farm"


def test_delaware_a_renamed_farm_is_still_two_records():
    later = page_with("de-cafo-notice-new.html", "<tr><td>Example Older Farm<br>", "<tr><td>Example Older Farm Two<br>")
    recs = de({NOTICE_NEW: later})[0]
    assert {"Example Older Farm", "Example Older Farm Two"} <= set(recs)


def test_delaware_farms_of_one_name_and_town_at_two_street_addresses_are_never_merged():
    # across notices: the later notice gives the same name and town at another street
    later = page_with("de-cafo-notice-new.html", "<tr><td>Example Older Farm<br>600 Example Farm Rd",
                      "<tr><td>Example Older Farm<br>601 Example Farm Rd")
    recs, dropped, _n, withheld, _r = de({NOTICE_NEW: later})
    assert "Example Older Farm" not in recs
    assert dropped == {"rows of one farm name and town at different street addresses": 2}
    assert withheld == [DE.key_of("Example Older Farm", "Exampleville")]
    # in one notice: two rows that agree on every published cell, at two streets
    twice = page_with("de-cafo-notice-new.html", "<td>Chicken</td><td>306,000</td><td>Example Creek</td></tr>",
                      "<td>Chicken</td><td>306,000</td><td>Example Creek</td></tr><tr><td>Example Poultry Farm LLC"
                      "<br>101 Example Farm Rd<br>Exampleville, DE 19999</td><td>Example Owner</td><td>Chicken</td>"
                      "<td>306,000</td><td>Example Creek</td></tr>")
    recs, dropped, _n, withheld, _r = de({NOTICE_NEW: twice})
    assert "Example Poultry Farm LLC" not in recs
    assert dropped == {"rows of one farm name and town at different street addresses": 2}
    assert "101 Example" not in json.dumps(recs)


def test_delaware_a_plural_name_at_a_house_number_with_a_suffix_is_never_merged():
    # the name folds to one farm, but "600S" is another street line from "600": both withheld
    later = page_with("de-cafo-notice-new.html", "<tr><td>Example Older Farm<br>600 Example Farm Rd",
                      "<tr><td>Example Older Farms<br>600S Example Farm Rd")
    recs, dropped, _n, withheld, _r = de({NOTICE_NEW: later})
    assert "Example Older Farm" not in recs and "Example Older Farms" not in recs
    assert dropped == {"rows of one farm name and town at different street addresses": 2}
    assert withheld == [DE.key_of("Example Older Farm", "Exampleville")]
    assert DE.fold_street("600 Example Farms Rd.") == "600 example farms rd" != DE.fold_street("600S Example Farm Rd")


@pytest.mark.parametrize("body", [b"<html><body>Temporarily unavailable</body></html>",
                                  b"<html><head><title>Example error</title></head><body><p>Example</p></body></html>"])
def test_delaware_a_listed_notice_answering_without_its_notice_fails_the_whole_read(tmp_path, body):
    run(DE, Site(), tmp_path)
    with pytest.raises(base.ReadError) as e:
        notices({NOTICE_HEARING: body})
    assert e.value.kind == "malformed"
    entry = run(DE, Site({NOTICE_HEARING: body}), tmp_path, at="2026-12-29T07:41:00Z")
    assert entry["failure"]["kind"] == "malformed" and entry["last_good"]["count"] == 9


def test_delaware_ordinary_pagination_links_outside_a_heading_are_followed():
    more = page_with("de-cafo-tag.html", "</div></body></html>",
                     '<nav class="navigation pagination"><a class="page-numbers" href="/tag/cafo/page/2/">2</a>'
                     '<a class="next page-numbers" href="/tag/cafo/page/2/">Next</a></nav></div></body></html>')
    urls, pages, _s, _o = DE.notice_links(DE.parse(more))
    assert pages == [DE.TAG + "page/2/"] and urls == [NOTICE_NEW, NOTICE_HEARING, NOTICE_OLD, NOTICE_TEXT]
    page2 = page_with("de-cafo-tag.html", "wr20990002/", "wr20990003/")
    site = Site({DE.TAG: more, DE.TAG + "page/2/": page2,
                 "https://dnrec.delaware.gov/public-notices/wr20990003/": (FIX / "de-cafo-notice-hearing.html").read_bytes()})
    ctx = base.Context(source_id=DE.SOURCE_ID, read_at=AT, meter=base.Meter(), get=site, sleep=lambda s: None)
    res = DE.read(ctx, {})
    assert DE.TAG + "page/2/" in site.calls and res.notes["notices read"] == 5


def test_delaware_rows_of_one_farm_in_one_notice_that_disagree_are_withheld():
    twice = page_with("de-cafo-notice-new.html", "<td>Chicken</td><td>306,000</td><td>Example Creek</td></tr>",
                      "<td>Chicken</td><td>306,000</td><td>Example Creek</td></tr><tr><td>Example Poultry Farm LLC"
                      "<br>100 Example Farm Rd<br>Exampleville, DE 19999</td><td>Example Owner</td><td>Chicken</td>"
                      "<td>1,000</td><td>Example Creek</td></tr>")
    recs, dropped, _n, withheld, _r = de({NOTICE_NEW: twice})
    assert "Example Poultry Farm LLC" not in recs and dropped == {"rows of one farm that disagree": 2}
    assert withheld == [DE.key_of("Example Poultry Farm LLC", "Exampleville")]


def test_delaware_a_table_notice_without_its_sentence_stops_the_read():
    body = page_with("de-cafo-notice-new.html", "the following farms have applied for coverage",
                     "the following farms are listed")
    with pytest.raises(base.UnknownWord):
        notices({NOTICE_NEW: body})


def test_delaware_a_recent_notice_of_applications_without_its_table_fails():
    body = page_with("de-cafo-notice-text.html", "2018-01-30T", "2099-01-30T")
    with pytest.raises(base.ReadError) as e:
        notices({NOTICE_TEXT: body})
    assert e.value.kind == "columns"


def test_delaware_a_page_with_only_the_sentence_and_a_structured_date_holds_no_notice_and_fails():
    body = (b'<html><head><script type="application/ld+json">{"@graph":[{"@type":"Article",'
            b'"datePublished":"2018-01-30T14:34:52+00:00"}]}</script></head><body><div id="main_content">'
            b'<p>Example: the following farms have applied for coverage.</p></div></body></html>')
    with pytest.raises(base.ReadError) as e:
        notices({NOTICE_TEXT: body})
    assert e.value.kind == "malformed"


def test_delaware_a_farm_row_of_another_width_fails():
    body = page_with("de-cafo-notice-new.html", "<td>Example Bay</td></tr>\n<tr><td>Example Older",
                     "<td>Example Bay</td><td>extra</td></tr>\n<tr><td>Example Older")
    with pytest.raises(base.ReadError) as e:
        notices({NOTICE_NEW: body})
    assert e.value.kind == "columns"


def test_delaware_a_contact_in_a_kept_cell_is_blanked_and_counted():
    body = page_with("de-cafo-notice-new.html", "Example Second Farm<br>", "Example Second Farm 555-0199<br>")
    recs, _d, notes, _w, _r = de({NOTICE_NEW: body})
    assert notes[base.CONTACT_NOTE] == 1 and "555-0199" not in json.dumps(recs)


def test_delaware_whole_read_through_the_base(tmp_path):
    site = Site()
    entry = run(DE, site, tmp_path)
    assert entry["failure"] is None and entry["last_run"]["outcome"] == "accepted"
    assert entry["last_run"]["rows_read"] == 11 and entry["last_run"]["count"] == 9
    assert entry["last_run"]["requests"] == 5 and len(site.calls) == 5
    assert all("espanol" not in u and "kreyol" not in u and "/water/" not in u for u in site.calls)
    assert entry["last_run"]["notes"][base.PLACEHOLDER_TOWNS] == 1
    assert entry["last_run"]["notes"]["notice copies in other languages (not read)"] == 2
    doc = saved(tmp_path, DE.SOURCE_ID)
    assert doc["count"] == 9 and all(r["lat"] is None for r in doc["operations"])
    assert "Example Owner" not in json.dumps(doc) and "Example Farm Rd" not in json.dumps(doc)
    line = base.log_line(entry)
    assert "Example" not in line and "Exampleville" not in line


def test_delaware_the_request_rejected_page_fails_and_keeps_the_last_good(tmp_path):
    run(DE, Site(), tmp_path)
    rejected = (FIX / "de-cafo-rejected.html").read_bytes()
    entry = run(DE, Site({NOTICE_OLD: rejected}), tmp_path, at="2026-12-29T07:41:00Z")
    assert entry["failure"]["kind"] == "refused" and entry["last_good"]["count"] == 9
    entry = run(DE, Site({DE.TAG: rejected}), tmp_path, at="2026-12-30T07:41:00Z")
    assert entry["failure"]["kind"] == "refused" and entry["last_good"]["read_at"] == AT


def test_delaware_records_refused_without_the_state_box(monkeypatch):
    monkeypatch.delitem(schema.STATE_BOX, "DE")
    recs, *_ = DE.build(notices(), AT)
    with pytest.raises(base.ReadError) as e:
        base.check_records(recs)
    assert "state has no box" in str(e.value)


# ------------------------------------------------------------------ Delaware: a notice that lists its farms in text

TEXT_ID = "2018/01/30/example-general-cafo-permits"
# the second farm's whole block in the text notice, and its Owner/Operator lines (the heading has no colon)
EARLIER_OWNER = ("Owner/Operator Name and Address<br />\nExample Owner<br />\n700 Example Farm Rd<br />\n"
                 "Exampleville, Delaware 19999<br />\n555-555-0101<br />\nowner@example.org</p>")


def text_notice(old: str, new: str) -> dict:
    return DE.read_notice(NOTICE_TEXT, DE.parse(page_with("de-cafo-notice-text.html", old, new)))


def test_delaware_a_notice_in_text_is_read_farm_by_farm():
    n = DE.read_notice(NOTICE_TEXT, DE.parse((FIX / "de-cafo-notice-text.html").read_bytes()))
    assert n["kind"] == "text" and n["id"] == TEXT_ID and n["second"] == 1
    assert n["published"] == "2018-01-30" and n["comments_due"] is None         # the page's own datePublished
    assert [(f["name"], f["town"], f["rows"], f["watershed"]) for f in n["farms"]] == [
        ("Example Text Farm", "Exampleville", [("C", "99,000")], "Example Creek"),
        ("Example Earlier Farm", "Exampleville", [("L", "30,000")], "Example River"),
        ("Example Two Kinds Farm", "Sampletown", [("C", "50,000"), ("Horse", "4")], "Example Bay")]
    r = de()[0]["Example Text Farm"]
    assert r["town_as_written"] == "Exampleville" and r["address_as_written"] is None and r["county_as_written"] is None
    assert r["animals_as_written"] == [{"label": "Animal Number", "kind": "Chickens", "count": 99000}]
    assert r["dates_as_written"] == {"Published": "2018-01-30"}
    assert r["link_ids"] == {"dnrec_notice": TEXT_ID} and r["status_as_written"] == "applied for coverage"
    assert r["norm"] == {"family": "poultry", "status": "not_stated", "class_as_listed": None}
    assert r["lat"] is None and r["point_basis"] == "none" and r["record_url"] is None and r["permits"] == []


def test_delaware_a_farm_in_text_with_two_kinds_keeps_each_kind():
    r = de()[0]["Example Two Kinds Farm"]
    assert r["animals_as_written"] == [{"label": "Animal Number", "kind": "Chickens", "count": 50000},
                                       {"label": "Animal Number", "kind": "Horse", "count": 4}]
    assert r["norm"]["family"] == "mixed" and r["town_as_written"] == "Sampletown"     # ", DE 19999" as in a table


def test_delaware_a_farm_in_text_and_in_a_later_table_is_one_operation_from_the_later_notice():
    r = de()[0]["Example Earlier Farm"]
    assert r["animals_as_written"] == [{"label": "Animal Number", "kind": "Laying hens", "count": 40000}]
    assert r["dates_as_written"] == {"Published": "2098-03-23", "Comments due": "2098-04-22"}
    assert r["link_ids"] == {"dnrec_notice": ["example-general-cafo-permits", TEXT_ID]}


def test_delaware_a_dated_notice_without_a_number_keeps_its_date_in_its_id():
    # the last part of the address alone is the same for the dated post and the page under /public-notices/
    assert DE.notice_id(NOTICE_TEXT, None) == TEXT_ID
    assert DE.notice_id(NOTICE_OLD, None) == "example-general-cafo-permits"
    assert DE.notice_id(NOTICE_NEW, DE.NOTICE_NO.search("DNREC Notice No. WR20990002")) == "WR20990002"


def test_delaware_a_farm_in_text_at_another_street_line_is_never_merged():
    later = page_with("de-cafo-notice-text.html", "Example Earlier Farm<br />\n700 Example Farm Rd<br />",
                      "Example Earlier Farm<br />\n702 Example Farm Road<br />")
    recs, dropped, _n, withheld, _r = de({NOTICE_TEXT: later})
    assert "Example Earlier Farm" not in recs
    assert dropped == {"rows of one farm name and town at different street addresses": 2}
    assert withheld == [DE.key_of("Example Earlier Farm", "Exampleville")]


def test_delaware_a_farm_in_text_at_its_street_with_the_suffix_spelled_out_is_one_operation():
    later = page_with("de-cafo-notice-text.html", "Example Earlier Farm<br />\n700 Example Farm Rd<br />",
                      "Example Earlier Farm<br />\n700 Example Farm Road<br />")
    recs, dropped, _n, withheld, _r = de({NOTICE_TEXT: later})
    assert dropped == {} and withheld == []
    assert recs["Example Earlier Farm"] == de()[0]["Example Earlier Farm"]
    assert recs["Example Earlier Farm"]["link_ids"] == {"dnrec_notice": ["example-general-cafo-permits", TEXT_ID]}
    assert "Road" not in json.dumps(recs) and "700" not in json.dumps(recs)


def test_delaware_street_lines_are_compared_with_suffixes_and_end_directions_in_one_form():
    f = DE.fold_street
    assert f("12 Example Road") == f("12 Example Rd") == f("12 example rd.") == "12 example rd"
    assert f("12 Example Road") != f("14 Example Rd")                          # a house number is never changed
    assert f("12 Roadside Rd") == "12 roadside rd" != f("12 Road Rd")          # a word holding a suffix is not
    assert f("12 Example Highway") == f("12 Example Hwy") and f("1 Example Lane") == f("1 Example Ln")
    for long, short in (("Street", "St"), ("Avenue", "Ave"), ("Drive", "Dr"), ("Boulevard", "Blvd"), ("Court", "Ct"),
                        ("Circle", "Cir"), ("Place", "Pl"), ("Parkway", "Pkwy"), ("Terrace", "Ter"), ("Trail", "Trl")):
        assert f(f"5 Example {long}") == f(f"5 Example {short}") == f"5 example {short.lower()}", long
    assert f("12 Example Way") != f("12 Example Wy")                            # no notice writes "Wy"
    assert f("North Example Road") == f("N Example Rd") and f("12 Example Rd South") == f("12 Example Rd S")
    assert f("West Example Rd East") == "w example rd e"
    assert f("12 North Example Rd") != f("12 N Example Rd")                     # a direction inside the line stays
    assert f("12 Northern Rd") == "12 northern rd" and f("Eastern Shore Rd") == "eastern shore rd"
    assert f("600S Example Farm Rd") == "600s example farm rd" and f("") == "" and f(None) == ""
    # line by line: a direction ends its own line
    assert DE.fold_streets(["12 Example Rd South", "Unit 2"]) == "12 example rd s unit 2"


def test_delaware_the_owner_block_in_text_is_never_read_compared_or_counted():
    base_recs, _d, base_notes, *_ = de()
    for new in ("Owner/Operator Name and Address:<br />\nExample Other Owner<br />\n555-555-0199</p>",
                "Owner/Operator Name and Address:</p>",
                "Owner/Operator Name and Address<br />\nExample Earlier Farm<br />\n701 Example Farm Rd<br />\n"
                "Otherville, Delaware 19997</p>",
                # label words inside its lines: neither read nor counted
                "Owner/Operator Name and Address:<br />\nExample Owner Farm Name and Address: Example<br />\n"
                "Example Owner Animal Type: Horse</p>"):
        recs, dropped, notes, withheld, _r = de({NOTICE_TEXT: page_with("de-cafo-notice-text.html", EARLIER_OWNER,
                                                                        new)})
        assert recs == base_recs and notes == base_notes and dropped == {} and withheld == []
    assert base.CONTACT_NOTE not in base_notes
    text = json.dumps(base_recs)
    for v in NEVER + ("Example Company LLC", "810 Example", "800 Example"):
        assert v not in text, v


@pytest.mark.parametrize("old,new", [
    ("Animal Type: C<br />\nAnimal Number: 99,000", "Animal Number: 99,000"),                     # no Animal Type
    ("Animal Number: 99,000<br />\n", ""),                                                       # no Animal Number
    ("Animal Number: 99,000<br />\nWatershed: Example Creek<br />", "Animal Number: 99,000<br />"),  # no Watershed
    ("800 Example Farm Rd<br />", "Otherville, Delaware 19998<br />"),                           # two towns
    ("Exampleville, Delaware 19999</p>\n<p>Owner/Operator Name and Address:",
     "Exampleville, Delaware 19999<br />\n800 Example Farm Rd</p>\n<p>Owner/Operator Name and Address:"),  # line after
    ("Farm Name and Address:<br />\nExample Text Farm<br />\n800 Example Farm Rd<br />\nExampleville, Delaware "
     "19999</p>", "Farm Name and Address:</p>"),                                                  # no name
    ("Example Text Farm<br />\n800 Example Farm Rd<br />\n", ""),                                # a town as the name
    ("<p>Owner/Operator Name and Address:<br />\nExample Owner<br />\n900 Example Mail Rd<br />\nMailtown, Delaware "
     "19998</p>\n<p>Animal Type: C<br />", "<p>Animal Type: C<br />"),                            # no Owner heading
    ("Animal Type: C<br />\nAnimal Number: 99,000", "Animal Number: 99,000<br />\nAnimal Type: C"),  # out of order
    ("Watershed: Example Creek<br />", "Watershed: Example Creek<br />\nAnimal Type: T"),        # a kind after it
    ("Watershed: Example Creek<br />\n</div>", "Watershed: Example Creek<br />\nExample stray line</div>"),
    ("Watershed: Example Bay<br />", "Watershed: Example Bay<br />\nAnimal Number: 5"),           # after the last
    ("<p>Large CAFO", "<p>Animal Type: C</p>\n<p>Large CAFO"),                                   # before the first
    ("Example Text Farm<br />\n", ""),                                                          # no name
    ("800 Example Farm Rd<br />\n", ""),                                                        # no street
    ("Exampleville, Delaware 19999</p>\n<p>Owner/Operator Name and Address:",
     "</p>\n<p>Owner/Operator Name and Address:"),                                              # no town
    ("Animal Number: 50,000<br />\nAnimal Type: Horse<br />\nAnimal Number: 4",
     "Animal Number: 50,000 Animal Type: Horse Animal Number: 4"),                               # labels joined
    ("Animal Type: C<br />\nAnimal Number: 99,000", "Animal Type: C Animal Number: 99,000<br />\nAnimal Number: 1"),
    ("Watershed: Example Creek<br />", "Watershed: Example Creek animal type T<br />"),          # in the watershed
    ("Watershed: Example Bay<br />", "Watershed: Example Bay<br />\nAnimal Type T<br />\nAnimal Number 5<br />"),
    ("<p>Copies of the Notice", "<p>Watershed Example Bay</p>\n<p>Copies of the Notice"),        # after the last
    ("<p>Large CAFO", "<p>OWNER/OPERATOR NAME AND ADDRESS</p>\n<p>Large CAFO"),                  # before the first
    ("Exampleville, Delaware 19999</p>\n<p>Owner/Operator Name and Address:<br />\nExample Owner<br />\n900",
     "Exampleville Animal Type: Horse, Delaware 19999</p>\n<p>Owner/Operator Name and Address:<br />\n"
     "Example Owner<br />\n900"),                                                               # in the town
])
def test_delaware_a_farm_in_text_of_another_form_fails_the_whole_notice(old, new):
    with pytest.raises(base.ReadError) as e:
        text_notice(old, new)
    assert e.value.kind == "malformed"


@pytest.mark.parametrize("old,new", [
    ("Farm Name and Address:<br />\nExample Text Farm", "Farm Name and Address: Example Text Farm"),  # one line
    ("<p>Copies of the Notice", "<p>Each block opens with the Farm Name and Address of the farm.</p>\n<p>Copies of the "
                                "Notice"),
    ("Farm Name and Address:<br />\nExample Two Kinds Farm", "Farm Name<br />and Address:<br />\nExample Two Kinds "
                                                              "Farm"),
])
def test_delaware_the_farms_read_from_text_must_equal_its_headings(tmp_path, old, new):
    body = page_with("de-cafo-notice-text.html", old, new)
    lines = DE.parse(body).text_lines()
    assert DE.stated_in_text(lines) != sum(1 for s in lines if DE.TEXT_FARM_LINE.fullmatch(s))
    with pytest.raises(base.ReadError) as e:
        DE.read_notice(NOTICE_TEXT, DE.parse(body))
    assert e.value.kind == "count_mismatch"
    run(DE, Site(), tmp_path)
    entry = run(DE, Site({NOTICE_TEXT: body}), tmp_path, at="2026-12-29T07:41:00Z")
    assert entry["failure"]["kind"] == "count_mismatch" and entry["last_good"]["count"] == 9


def test_delaware_a_notice_of_applications_in_text_with_no_farm_fails():
    body = (b'<html><head><script type="application/ld+json">{"@graph":[{"@type":"Article",'
            b'"datePublished":"2018-01-30T14:34:52+00:00"}]}</script></head><body><div id="main_content">'
            b'<p>Published: Jan. 30, 2018</p><p>Example: the following farms have applied for coverage.</p>'
            b'</div></body></html>')
    with pytest.raises(base.ReadError) as e:
        notices({NOTICE_TEXT: body})
    assert e.value.kind == "malformed"


def test_delaware_page_text_lines_end_at_a_break_or_a_block_and_skip_scripts():
    p = DE.parse(b"<html><body><div>One<br />Two</div><p>Three <b>four</b></p><script>Hidden</script>"
                 b"<p>&nbsp;</p>Five</body></html>")
    assert p.text_lines() == ["One", "Two", "Three four", "Five"]


# ------------------------------------------------------------------ West Virginia

def test_west_virginia_status_words_map_as_written_out():
    recs = wv()[0]
    expected = {"WV0999901": ("Renewed", "in_force"),
                "WV0999902": ("Permit Voided for Nonpayment of Fee", "not_in_force"),
                "WV0999903": ("New", "in_force"), "WV0999905": ("Inactive (OWR)", "not_in_force"),
                "WV0999906": (None, "not_stated"), "WV0999907": ("Reinstated", "in_force"),
                "WV0999908": ("Re-Activated after Release", "in_force"), "WV0999909": ("Renewed", "in_force")}
    assert {k: (r["status_as_written"], r["norm"]["status"]) for k, r in recs.items()} == expected
    assert WV.STATUS == {"New": "in_force", "Renewed": "in_force", "Extended": "in_force", "Reinstated": "in_force",
                         "Modified": "in_force", "Re-Activated after Release": "in_force",
                         "Inactive (OWR)": "not_in_force", "Permit Voided for Nonpayment of Fee": "not_in_force"}


def test_west_virginia_an_unknown_status_word_stops_the_read():
    rows = [dict(a, t_c_desc="Example Status") if a["permit_id"] == "WV0999901" else a
            for a in asked(WV_ROWS, WV, "objectid")]
    with pytest.raises(base.UnknownWord):
        wv(rows)


def test_west_virginia_record_fields():
    recs, dropped, notes, withheld = wv()
    r = recs["WV0999901"]
    assert r["name_as_written"] == "Example Poultry Farm" and r["address_as_written"] is None
    assert (r["lat"], r["lon"], r["point_basis"]) == (39.00001, -79.00001, "not_stated")
    assert r["permits"] == [{"number": "WV0999901", "kind_as_written": "CAFO", "type_as_written": "Industrial",
                             "status_as_written": "Renewed",
                             "dates_as_written": {"Issue date": "2099-04-17", "Expire date": "2100-01-03",
                                                  "Start date": "2099-04-17"}}]
    assert r["dates_as_written"] == {"Issue date": "2099-04-17", "Expire date": "2100-01-03",
                                     "Start date": "2099-04-17"}            # end_date "NA" is no date
    assert r["receiving_water_as_written"] == "Example Run" and r["record_url"] is None
    assert r["link_ids"] == {"npdes_permit": "WV0999901"}
    assert r["norm"] == {"family": "not_stated", "status": "in_force", "class_as_listed": "CAFO"}
    assert recs["WV0999906"]["dates_as_written"]["End date"] == "2100-06-01"
    assert recs["WV0999905"]["dates_as_written"]["Issue date"] == "2099-05-01"      # kept as written: 2099-05-01
    assert dropped == {"key outside its pattern": 1, "rows of one permit that disagree": 2}
    assert withheld == ["WV0999904"]
    assert notes == {"rows folded into another row's operation": 1, "dates kept as written (not YYYY/MM/DD)": 2,
                     "operations without a point": 1, "points outside the state's box": 1}


def test_west_virginia_point_outside_the_box_is_kept_and_marked():
    r = wv()[0]["WV0999909"]
    assert r["lat"] == 45.00001 and r["point_outside_box"] is True


def test_west_virginia_never_asks_for_the_responsible_party(tmp_path):
    layer = Layer(WV_ROWS, WV_LAYER)
    entry = run(WV, layer, tmp_path)
    assert entry["failure"] is None and entry["last_run"]["rows_read"] == 12
    assert entry["last_run"]["stated_count"] == 12 and entry["last_run"]["count"] == 8
    pages = [u for u in layer.calls if "resultOffset" in u]
    assert pages and all("resp_name" not in u and "resp_id" not in u and "statusflag" not in u for u in pages)
    text = json.dumps(saved(tmp_path, WV.SOURCE_ID))
    for v in NEVER:
        assert v not in text, v


def test_west_virginia_count_mismatch_fails_and_keeps_the_last_good(tmp_path):
    run(WV, Layer(WV_ROWS, WV_LAYER), tmp_path)
    layer = Layer(WV_ROWS, WV_LAYER)
    layer.count = 13
    entry = run(WV, layer, tmp_path, at="2026-12-29T07:41:00Z")
    assert entry["failure"]["kind"] in ("page_short", "count_mismatch") and entry["last_good"]["count"] == 8


def test_west_virginia_ids_stable_in_another_row_order():
    rows = asked(WV_ROWS, WV, "objectid")
    assert wv(rows)[0] == wv(list(reversed(rows)))[0]


# ------------------------------------------------------------------ Maine

def test_maine_reads_only_the_licences_of_the_table():
    recs, dropped, notes, withheld = me()
    assert sorted(recs) == ["ME0999901", "ME0999902", "ME0999903", "ME0999904", "ME0999905"]
    assert dropped == {"licence not in the table": 1}
    assert notes == {"rows folded into another row's operation": 1,
                     "licences in the table the layer does not hold": 1,
                     "receiving waters left out (No mapped outfall)": 3, "operations without a point": 1}
    assert withheld == []
    assert ME.WHERE.startswith("NEPDES_LICENSE_ID IN (")


def test_maine_where_names_each_licence_of_the_table():
    assert re.fullmatch(r"NEPDES_LICENSE_ID IN \('ME\d{7}'(?:,'ME\d{7}')*\)", ME.WHERE)


def test_maine_status_words_map_as_written_out():
    recs = me()[0]
    assert {k: (r["status_as_written"], r["norm"]["status"]) for k, r in recs.items()} == {
        "ME0999901": ("ACTIVE", "in_force"), "ME0999902": ("ACTIVE", "in_force"),
        "ME0999903": ("RETIRED", "not_in_force"), "ME0999904": ("INACTIVE", "not_in_force"),
        "ME0999905": ("ACTIVE", "in_force")}
    rows = [dict(a, STATUS="EXAMPLE") if a["NEPDES_LICENSE_ID"] == "ME0999901" else a
            for a in asked(ME_ROWS, ME, "OBJECTID")]
    with pytest.raises(base.UnknownWord):
        me(rows)


def test_maine_record_fields():
    recs = me()[0]
    r = recs["ME0999901"]
    assert r["name_as_written"] == "Example Dairy" and r["address_as_written"] is None
    assert (r["town_as_written"], r["county_as_written"]) == ("EXAMPLETOWN", "Example")
    assert (r["lat"], r["lon"], r["point_basis"]) == (44.60001, -69.50001, "not_stated")
    assert r["point_method_as_written"] == "CALCULATED"
    assert r["permits"] == [{"number": "ME0999901", "kind_as_written": "MEPDES ID", "status_as_written": "ACTIVE"},
                            {"number": "W-999901", "kind_as_written": "Maine license ID"}]
    assert r["link_ids"] == {"npdes_permit": "ME0999901", "maine_license": "W-999901"}
    assert r["receiving_water_as_written"] is None and r["record_url"] is None
    assert r["norm"] == {"family": "not_stated", "status": "in_force", "class_as_listed": None}
    assert recs["ME0999902"]["receiving_water_as_written"] == "Example River"
    assert recs["ME0999903"]["receiving_water_as_written"] == "Groundwater"
    assert recs["ME0999903"]["permits"] == [{"number": "ME0999903", "kind_as_written": "MEPDES ID",
                                             "status_as_written": "RETIRED"}]


def test_maine_no_mapped_outfall_with_blanks_around_or_inside_names_no_water_and_is_counted():
    rows = asked(ME_ROWS, ME, "OBJECTID")
    forms = itertools.cycle((" No mapped outfall", "No  mapped outfall ", "  No mapped  outfall  "))
    form_of = {}                                     # one form per licence, so its rows still agree
    for a in rows:
        if a["WATERBODY"] == "No mapped outfall":
            form_of.setdefault(a["NEPDES_LICENSE_ID"], next(forms))
    rows = [dict(a, WATERBODY=form_of[a["NEPDES_LICENSE_ID"]]) if a["WATERBODY"] == "No mapped outfall" else a
            for a in rows]
    assert not any(a["WATERBODY"] == "No mapped outfall" for a in rows)
    recs, _dropped, notes, _withheld = me(rows)
    assert notes["receiving waters left out (No mapped outfall)"] == 3
    assert recs["ME0999901"]["receiving_water_as_written"] is None
    assert not any("mapped outfall" in (r["receiving_water_as_written"] or "") for r in recs.values())
    assert recs["ME0999902"]["receiving_water_as_written"] == "Example River"


def test_maine_a_placeholder_town_and_a_point_that_is_not_a_number():
    recs = me()[0]
    assert recs["ME0999903"]["town_as_written"] is None                       # "N/A"
    r = recs["ME0999904"]
    assert r["lat"] is None and r["point_basis"] == "none" and "point_method_as_written" not in r


def test_maine_rows_of_one_licence_that_disagree_are_withheld():
    rows = asked(ME_ROWS, ME, "OBJECTID")
    rows = [dict(a, CITY="OTHERTOWN") if a["OBJECTID"] == 6 else a for a in rows]
    recs, dropped, _notes, withheld = me(rows)
    assert "ME0999905" not in recs and withheld == ["ME0999905"]
    assert dropped["rows of one licence that disagree"] == 2


def test_maine_never_asks_for_the_company_or_the_address(tmp_path):
    layer = Layer(ME_ROWS, ME_LAYER)
    entry = run(ME, layer, tmp_path)
    assert entry["failure"] is None and entry["last_run"]["rows_read"] == 7 and entry["last_run"]["count"] == 5
    pages = [u for u in layer.calls if "resultOffset" in u]
    assert pages and all("COMPANY_NAME" not in u and "ADDRESS_1" not in u and "COMMENT" not in u for u in pages)
    text = json.dumps(saved(tmp_path, ME.SOURCE_ID))
    for v in NEVER:
        assert v not in text, v


def test_maine_ids_stable_in_another_row_order():
    rows = asked(ME_ROWS, ME, "OBJECTID")
    assert me(rows)[0] == me(list(reversed(rows)))[0]


def test_maine_the_reader_table_holds_the_licences_its_source_file_cites():
    import importlib
    mod = importlib.reload(ME)                     # the module's own table, not the test's stand-in
    text = (SOURCES / "me-dep-cafo.yaml").read_text()
    assert len(mod.LICENCES) == 5
    for n in mod.LICENCES:
        assert re.search(rf"^#   {n}\s+\S", text, re.M), n
        assert n in mod.WHERE


# ------------------------------------------------------------------ all three

MODS = {"de-dnrec-cafo-notices": DE, "wv-dep-cafo": WV, "me-dep-cafo": ME}
AGENCY = {"de-dnrec-cafo-notices": ("DE", "Delaware Department of Natural Resources and Environmental Control"),
          "wv-dep-cafo": ("WV", "West Virginia Department of Environmental Protection"),
          "me-dep-cafo": ("ME", "Maine Department of Environmental Protection")}
MACHINE = re.compile(r"\bMac\b|\brunner\b|\bproxy\b|http_fallback|\bmachine\b|\blaptop\b|"
                     r"developer|\bhelper\b|connection (?:is )?reset", re.IGNORECASE)
PRIVATE = re.compile(r"\breview\b|\baudit\b|\bdecision\b|\bbrief\b|\bsession\b|\bagent\b|\bowner's\b|/Users/|"
                     r"\." + "coord" + r"inator", re.IGNORECASE)
# a home-directory path of any account: "/" "Users" or "home", then a name, then "/"; built from pieces so that this
# file does not match itself. A slash that follows a word, a dot or a hyphen is part of a web address, not a path.
HOME_PATH = re.compile(r"(?<![\w.-])/(?:" + "Us" + "ers" + "|" + "ho" + "me" + r")/[^/\s\"'<>]+/")


@pytest.mark.parametrize("sid", sorted(MODS))
def test_each_source_file_names_its_reader_state_agency_and_status_table(sid):
    reg = yaml.safe_load((SOURCES / f"{sid}.yaml").read_text())
    mod = MODS[sid]
    state, agency = AGENCY[sid]
    assert reg["id"] == mod.SOURCE_ID == sid and reg["states"] == [mod.STATE] == [state]
    assert reg["attribution"] == agency and reg["role"] == "permits" and reg["event_types"] == []
    text = (SOURCES / f"{sid}.yaml").read_text()
    assert "# Status table" in text and "do not record releases" in reg["description"].replace("does not", "do not")
    assert f"pipeline/operations/{mod.__name__.rsplit('.', 1)[1]}.py" in text
    assert "lists_only_current" not in reg and "lists_only_current_basis" not in reg
    assert re.fullmatch(r"[a-z]+(?: [a-z]+)*", reg["listed_as"])


@pytest.mark.parametrize("sid", sorted(MODS))
def test_the_readers_and_source_files_state_the_services_behaviour_only(sid):
    mod = MODS[sid]
    pipeline = Path(__file__).resolve().parents[1]
    for path in (pipeline / "operations" / f"{mod.__name__.rsplit('.', 1)[1]}.py", SOURCES / f"{sid}.yaml"):
        text = path.read_text().replace("machine_readable", "")
        assert not MACHINE.search(text), (path.name, MACHINE.search(text).group(0))
        assert not PRIVATE.search(text), (path.name, PRIVATE.search(text).group(0))


def test_no_tracked_file_holds_a_home_directory_path():
    """Every tracked text file under pipeline, data/sources, the registry and .github, tests included, is searched for a
    path into an account's home directory; none holds one."""
    files = subprocess.run(["git", "ls-files", "-z", "--", "pipeline", "data/sources", "data/operation-sources.json",
                            ".github"], cwd=ROOT, capture_output=True, check=True).stdout.decode().split("\0")
    hits = []
    for rel in filter(None, files):
        path = ROOT / rel
        if path.suffix not in (".py", ".yaml", ".yml", ".json", ".html", ".md", ".txt", ".csv", ".sh", ".toml"):
            continue
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        hits += [(rel, m.group(0)) for m in HOME_PATH.finditer(text)]
    assert hits == []


def test_the_home_directory_pattern_finds_a_path_and_passes_a_web_address():
    home = "/" + "ho" + "me" + "/example/"
    users = "/" + "Us" + "ers" + "/example/"
    for found in (f"cd {users}work", f'"{home}x"', f"{users}", f"'{home}a'"):
        assert HOME_PATH.search(found), found
    for passed in ("https://www.example.gov/m/news" + home + "2004", "/" + "ho" + "me" + "/"):
        assert not HOME_PATH.search(passed), passed


def test_no_record_has_a_record_link_and_none_claims_a_current_only_list():
    for recs in (de()[0], wv()[0], me()[0]):
        assert all(r["record_url"] is None for r in recs.values())


def test_every_value_of_every_record_passes_the_contact_check():
    for recs in (de()[0], wv()[0], me()[0]):
        for r in recs.values():
            schema.check_operation(r)
            assert not any(schema.reads_as_contact(s) for s in strings(r) if s not in (r["read_at"],))


def test_every_fixture_row_is_invented():
    assert all(a["fac_name"].startswith("Example") for a in WV_ROWS)
    assert all(re.fullmatch(r"WV09999\d\d|WV-0000", a["permit_id"]) for a in WV_ROWS)
    assert all(a["SITE_NAME"].startswith("Example") for a in ME_ROWS)
    assert all(re.fullmatch(r"ME09999\d\d", a["NEPDES_LICENSE_ID"]) for a in ME_ROWS)
    for name in ("de-cafo-notice-new.html", "de-cafo-notice-old.html", "de-cafo-notice-text.html"):
        text = (FIX / name).read_text()
        assert re.findall(r"\b\d{3} Example Farm Rd\b", text)
        assert not re.search(r"\b(?:302|207|304)\b", text)       # no real area code
    names = {r["name_as_written"] for r in de()[0].values()}
    assert all("Example" in n for n in names)
