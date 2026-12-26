"""MDE's animal feeding operation inspection reports (ingest/md_mde_afo_inspections.py): the inspections whose report
states livestock waste leaving where it is kept, as farm waste records, and the route to MDE's documents.
The rows, the list pages and the reports here are made for the tests in the form MDE serves them (site numbers,
names and addresses invented; no telephone number or e-mail address). The route's rules (the module docstring's
"The report route") are each pinned here: the Referer, the links as read, one request a second, and a challenge, a
sign-in page or a refusal that stops the run with nothing retried.
Run from pipeline/: python -m pytest tests/test_md_mde_afo_inspections.py -q
"""
from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ingest import md_mde_afo_inspections as I  # noqa: E402
from ingest import md_mde_afo_violations as M  # noqa: E402
from test_http_fallback import http  # noqa: E402,F401 - the transport with its proxy tiers configured

AT = "2026-12-26T03:00:00Z"
LATER = "2026-12-26T04:00:00Z"
DOC = "https://mdedataviewer.mde.state.md.us/OpenDataDocuments?ID="


def row(site, day, rid, reason="Complaint", condition="Noncompliance", **extra):
    r = {"site_id": site, "site_name": f"Example Farm {site}", "street_address": "100 Example Road",
         "city_state_zip": "Exampleton,MD,21000", "county": "Cecil", "media_type": "AFO",
         "inspection_type": "Animal Feeding Operations (AFO)", "inspection_date": f"{day}T10:30:00.000",
         "inspection_reason": reason, "site_status": "Active", "site_condition": condition,
         "recommended_actions": "Continue Routine Inspection", "compliance_assist_": "N"}
    if rid is not None:
        r["document"] = {"url": f"{DOC}{rid}"}
    r.update(extra)
    return r


def pdf(lines: list[str]) -> bytes:
    """A one-page PDF whose text pypdf reads as the lines given (Helvetica, one Tj a line)."""
    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    ops = ["BT /F1 11 Tf 50 750 Td 14 TL"] + [f"({esc(x)}) Tj T*" for x in lines] + ["ET"]
    stream = "\n".join(ops).encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> "
            b"/Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"]
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    x = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for o in offs:
        out.write(b"%010d 00000 n \n" % o)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x))
    return out.getvalue()


def docx(paragraphs: list[str]) -> bytes:
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = f'<?xml version="1.0"?><w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


HEADER = ["Maryland Department of Environment", "Land and Materials Administration", "AI ID: 900001",
          "Site Name: Example Farm", "Inspection Date: November 7, 2026", "Inspection Findings:"]
RELEASE = HEADER + ["On November 3, 2026, liquid manure was observed flowing from the storage lagoon into Example",
                    "Creek.", "", "The berm was repaired."]
NONE = HEADER + ["No manure was observed leaving the production area.", "",
                 "The poultry waste storage structure was in good repair."]
TOLD = HEADER + ["The complainant stated that manure was flowing into Example Creek.", "",
                 "Example Creek was running clear at the time of the inspection."]
UNDATED = HEADER + ["Leachate was observed draining from the silage bunker into the drainage ditch.", "",
                    "The operator was asked to clean the bunker area and to repair the curb."]


def list_page(rid, files: list[tuple[str, str]], total=None) -> bytes:
    rows = "".join(
        f'<tr class="gridviewRowStyle"><td align="center">{i}</td><td align="center"><input type="image" '
        f'name="ctl00$MainContent$gvMaster$ctl0{i + 1}$ctl00" title="{fid}_{name}" class="fdoc-pdf" '
        f'onclick="JavaScript: window.open(&#39;DownloadFileHandler.ashx?ID={fid}&#39;); return false;" /></td>'
        f'<td>{fid}_{name}</td></tr>' for i, (fid, name) in enumerate(files, 1))
    n = len(files)
    return (f'<html><head><title>OpenData: - Maryland Department of the Environment</title></head><body>'
            f'<form method="post" action="./OpenDataDocuments?ID={rid}" id="ctl01">'
            f'<h4 id="MainContent_hdTitle">Example Farm</h4><h4 id="MainContent_hdSubTitle" class="center"> '
            f'(Site # 900001)</h4><table class="gridview" id="MainContent_gvMaster"><caption align="Top">List of '
            f'Documents</caption><tr class="gridviewsmallHeader"><th>SNO</th><th>Documents</th><th>File Name</th>'
            f'</tr>{rows}<tr class="griviewFooter"><td colspan="3">Displaying from 1 to {n} of {total or n} records'
            f'</td></tr></table><a id="MainContent_hlRedirect" href="https://opendata.maryland.gov/">Go Back</a>'
            f'</form></body></html>').encode()


REFUSAL = (b'<html><head><title>OpenData: - Maryland Department of the Environment</title></head><body><h2>INVALID '
           b'REQUEST</h2><p>The link you requested is not valid.</p><p>NOTE: Please make sure you click the link '
           b'provided in Open Data. Any url edited link will not be allowed to process the page...</p></body></html>')
FILE_REFUSAL = b"<script>alert('WARNING: Invalid Request'); window.close();</script>"
CHALLENGE = (b'<html><head><title>Just a moment...</title></head><body><div id="cf-chl-widget"></div>'
             b'<script src="/cdn-cgi/challenge-platform/h/b/orchestrate/chl_page/v1"></script></body></html>')
SIGN_IN = (b'<html><body><form action="/Login.aspx"><input type="text" name="u"/><input type="password" name="p"/>'
           b'</form></body></html>')


class Answer:
    def __init__(self, body: bytes, status=200, url=None, headers=None):
        self.status_code, self.url, self._body = status, url, body
        self.headers = headers or {}
        self.is_redirect = False

    @property
    def content(self):
        return self._body

    def iter_content(self, n):
        for i in range(0, len(self._body), n):
            yield self._body[i:i + n]

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return json.loads(self._body)

    def close(self):
        pass


class Host:
    """opendata.maryland.gov and MDE's document host, as the shared transport would hand on their answers; every
    request is recorded with its Referer and the getter the reader passed."""

    def __init__(self, rows, docs: dict[str, bytes], updated=1798190094):
        self.rows, self.docs, self.updated, self.calls = rows, docs, updated, []

    def __call__(self, url, *, get=None, source_id=None, headers=None, params=None, **kw):
        self.calls.append({"url": url, "referer": (headers or {}).get("Referer"), "get": get, "params": params})
        if url == I.META_URL:
            cols = [{"fieldName": c} for c in I.NEEDED]
            return Answer(json.dumps({"rowsUpdatedAt": self.updated, "columns": cols}).encode(), url=url)
        if url == I.ROWS_URL:
            if params and params.get("$select") == "count(*)":
                return Answer(json.dumps([{"count": str(len(self.rows))}]).encode(), url=url)
            return Answer(json.dumps(self.rows).encode(), url=url)
        got = self.docs.get(url)
        if got is None:
            raise AssertionError(f"a request the test did not expect: {url}")
        if isinstance(got, Answer):
            got.url = got.url or url
            return got
        return Answer(got, url=url)

    def doc_calls(self):
        return [c for c in self.calls if I.DOC_HOST in c["url"]]


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(I, "http_get", refuse)
    monkeypatch.setattr(I.time, "sleep", lambda s: None)


def file_url(fid):
    return f"https://{I.DOC_HOST}/DownloadFileHandler.ashx?ID={fid}"


def run(tmp_path, monkeypatch, host, at=AT, violations=None, extra=()):
    monkeypatch.setattr(I, "http_get", host)
    out = tmp_path / "out.json"
    vio = tmp_path / "violations.json"
    if violations is not None:
        vio.write_text(json.dumps({"source_id": M.SOURCE_ID, "records": [
            {"source_id": M.SOURCE_ID, "source_record_id": k} for k in violations]}), encoding="utf-8")
    argv = ["--at", at, "--state", str(tmp_path / "state.json"), "--out", str(out), "--operations",
            str(tmp_path / "no-ops.json"), "--violations", str(vio), *extra]
    rc = I.main(argv, session=requests.Session())
    return rc, json.loads(out.read_text())


ROWS = [row("900001", "2026-11-07", "3400001"), row("900002", "2026-11-08", "3400002"),
        row("900003", "2026-11-09", "3400003"), row("900004", "2026-11-10", "3400004"),
        row("900005", "2026-11-11", "3400005"), row("900006", "2026-11-12", None)]
DOCS = {
    f"{DOC}3400001": list_page("3400001", [("5600001", "Example Farm Discharge Investigation.pdf")]),
    file_url("5600001"): pdf(RELEASE),
    f"{DOC}3400002": list_page("3400002", [("5600002", "AFOComplianceEvaluationReport_v2.docx")]),
    file_url("5600002"): pdf(NONE),
    f"{DOC}3400003": list_page("3400003", [("5600003", "Scanned report.pdf"), ("5600013", "photo.jpg")]),
    file_url("5600003"): pdf([]),
    f"{DOC}3400004": list_page("3400004", [("5600004", "Complaint follow up.docx")]),
    file_url("5600004"): docx(TOLD),
    f"{DOC}3400005": list_page("3400005", [("5600005", "Report.pdf")]),
    file_url("5600005"): pdf(UNDATED),
}


@pytest.fixture
def first(tmp_path, monkeypatch):
    host = Host(ROWS, dict(DOCS))
    rc, d = run(tmp_path, monkeypatch, host)
    assert rc == 0 and d["ok"] is True, d.get("error")
    return {r["source_record_id"]: r for r in d["records"]}, d, host


# ---------------------------------------------------------------- selection, both ways

def test_a_report_stating_a_release_is_an_agency_record_with_mdes_words(first):
    recs, d, _ = first
    r = recs["3400001"]
    assert r["event_id"] == "md-mde-afo-inspections-farm:3400001"
    assert r["farm"]["record_kind"] == "agency_record"
    assert r["raw"]["release_words"] == ["On November 3, 2026, liquid manure was observed flowing from the storage "
                                         "lagoon into Example Creek"]
    assert r["raw"]["release_files"] == ["5600001_Example Farm Discharge Investigation.pdf"]
    assert r["raw"]["ai_id"] == "900001" and r["raw"]["report_id"] == "3400001"
    assert r["raw"]["report_url"] == f"{DOC}3400001"
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Example Creek"
    assert r["material"] == "liquid manure"
    assert r["reported_at"] == "2026-11-07T00:00:00-05:00" and r["time_precision"] == "day"
    assert r["raw"]["inspection_date"] == "2026-11-07T10:30:00.000"
    assert r["source_url"] == f"{I.ROWS_URL}?site_id=900001"


def test_a_report_stating_none_is_counted_and_makes_no_record(first):
    recs, d, _ = first
    assert "3400002" not in recs
    assert d["meta"]["left_out"]["a report that states no waste leaving its storage"] == 1


def test_a_word_named_file_that_is_a_pdf_and_a_real_word_file_are_both_read(first):
    _, d, host = first
    assert d["meta"]["reports"]["files_read"] == 5
    assert any(c["url"] == file_url("5600002") for c in host.doc_calls())     # ".docx" by name, a PDF by its bytes
    text = I.report_text(docx(TOLD))
    assert text["form"] == "word" and "The complainant stated" in I.text_of(text)


def test_a_release_in_a_scanned_report_is_counted_as_a_scan_never_guessed(first, tmp_path, monkeypatch):
    recs, d, host = first
    assert "3400003" not in recs
    assert d["meta"]["left_out"]["a report that is a scanned image"] == 1
    assert I.is_scan(I.report_text(pdf([]))) is True
    assert I.is_scan(I.report_text(pdf(UNDATED))) is False
    # a photograph on the list is never downloaded
    assert not any(c["url"] == file_url("5600013") for c in host.doc_calls())


def test_another_persons_account_in_a_report_selects_nothing(first):
    recs, d, _ = first
    assert "3400004" not in recs
    assert d["meta"]["left_out"]["a report that tells another person's account only"] == 1
    own, told = I.own_release(I.text_of(I.report_text(docx(TOLD))))
    assert own == [] and told == ["The complainant stated that manure was flowing into Example Creek"]


def test_an_inspection_with_no_report_link_is_counted(first):
    _, d, _ = first
    assert d["meta"]["left_out"]["an inspection with no report linked"] == 1


# ---------------------------------------------------------------- dates

def test_a_date_in_mdes_release_words_is_the_start_and_none_gives_none(first):
    recs, _, _ = first
    r = recs["3400001"]
    assert r["started_at"] == "2026-11-03T00:00:00-05:00"
    assert r["raw"]["started_words"].startswith("On November 3, 2026, liquid manure")
    u = recs["3400005"]
    assert u["started_at"] is None and "started_words" not in u["raw"]
    assert u["reported_at"] == "2026-11-11T00:00:00-05:00"     # the inspection's day, labelled as such
    assert u["raw"]["date_basis"].startswith("inspection_date, the day of the inspection")


def test_a_date_after_the_inspection_never_starts_the_release():
    assert I.release_start(["Manure flowed into the ditch on 12/20/2026."], "2026-11-07") == (None, None)
    assert I.release_start(["Manure flowed into the ditch on Nov. 2, 2026."], "2026-11-07")[0] == "2026-11-02"


# ---------------------------------------------------------------- one record per inspection

def test_an_inspection_the_violations_data_set_holds_is_left_to_that_reader(tmp_path, monkeypatch):
    host = Host(ROWS, dict(DOCS))
    rc, d = run(tmp_path, monkeypatch, host, violations=["900001_20261107"])
    recs = {r["source_record_id"] for r in d["records"]}
    assert "3400001" not in recs and "3400005" in recs
    assert d["meta"]["same_inspection"] == {"3400001": "md-mde-afo-violations-farm:900001_20261107"}
    assert d["meta"]["left_out"]["an inspection shown as a record from MDE's violations list"] == 1


def test_the_violations_set_saved_stands_when_that_file_cannot_be_read(tmp_path, monkeypatch):
    host = Host(ROWS, dict(DOCS))
    run(tmp_path, monkeypatch, host, violations=["900001_20261107"])
    (tmp_path / "violations.json").write_text("not json", encoding="utf-8")
    rc, d = run(tmp_path, monkeypatch, Host(ROWS, {}), at=LATER)
    assert "3400001" not in {r["source_record_id"] for r in d["records"]}


# ---------------------------------------------------------------- the undecided list

def test_the_undecided_list_holds_a_report_out_and_flags_changed_words(tmp_path, monkeypatch):
    monkeypatch.setitem(I.UNDECIDED, "3400005", ("Leachate was observed draining from the silage bunker into the "
                                                 "drainage ditch", "the ditch is inside the production area"))
    host = Host(ROWS, dict(DOCS))
    rc, d = run(tmp_path, monkeypatch, host)
    assert "3400005" not in {r["source_record_id"] for r in d["records"]}
    assert d["meta"]["left_out"]["a report read by hand and held for a closer reading"] == 1
    assert d["meta"]["undecided_changed"] == []
    monkeypatch.setitem(I.UNDECIDED, "3400005", ("Leachate was seen in the ditch.", "words MDE no longer writes"))
    rc, d = run(tmp_path, monkeypatch, Host(ROWS, {}), at=LATER)
    assert "3400005" not in {r["source_record_id"] for r in d["records"]}
    assert d["meta"]["undecided_changed"] == ["3400005"]


# ---------------------------------------------------------------- the route (its four rules)

def test_the_list_carries_the_data_sets_address_and_the_file_the_lists(first):
    _, _, host = first
    calls = host.doc_calls()
    lists = [c for c in calls if "OpenDataDocuments" in c["url"]]
    files = [c for c in calls if "DownloadFileHandler" in c["url"]]
    assert lists and all(c["referer"] == "https://opendata.maryland.gov/d/jtnq-pm89" for c in lists)
    assert {c["url"]: c["referer"] for c in files}[file_url("5600001")] == f"{DOC}3400001"
    # every list address is a row's link as written; every file id is one its list gave
    assert {c["url"] for c in lists} == {r["document"]["url"] for r in ROWS if r.get("document")}
    assert {c["url"] for c in files} == {file_url(f) for f in ("5600001", "5600002", "5600003", "5600004",
                                                               "5600005")}


def test_a_link_in_another_form_is_never_opened_or_edited(tmp_path, monkeypatch):
    rows = [row("900001", "2026-11-07", None, document={"url": f"{DOC}3400001&x=1"}),
            row("900002", "2026-11-08", None, document={"url": "http://mdedataviewer.mde.state.md.us/"
                                                               "OpenDataDocuments?ID=3400002"}),
            row("900003", "2026-11-09", None, document={"url": f"{DOC}034"}),
            row("900004", "2026-11-10", "3400004")]
    host = Host(rows, {f"{DOC}3400004": list_page("3400004", []), })
    rc, d = run(tmp_path, monkeypatch, host)
    assert [c["url"] for c in host.doc_calls()] == [f"{DOC}3400004"]
    assert d["meta"]["left_out"]["an inspection whose report link is in another form"] == 3
    assert I.report_id({"document": {"url": f"{DOC}3400001"}}) == "3400001"
    assert I.report_id({"document": {"url": f"{DOC}3400001/"}}) is None


def test_documents_are_opened_only_for_links_read_from_the_data_set_in_the_same_run(tmp_path, monkeypatch):
    rows = ROWS[:1]
    host = Host(rows, {f"{DOC}3400001": list_page("3400001", [("5600001", "a.pdf")]),
                       file_url("5600001"): Answer(b"", status=503)})
    run(tmp_path, monkeypatch, host)
    # the file failed once; at the next run it is due again only after RETRY_H, and only with the rows read again
    later = "2026-12-27T04:00:00Z"
    host2 = Host(rows, {file_url("5600001"): pdf(RELEASE)})
    rc, d = run(tmp_path, monkeypatch, host2, at=later)
    order = [c["url"] for c in host2.calls]
    assert order.index(I.ROWS_URL) < order.index(file_url("5600001"))
    # a run with documents due whose rows' read fails opens no document
    state = json.loads((tmp_path / "state.json").read_text())
    state["inspections"]["3400001"]["reports"] = {}
    (tmp_path / "state.json").write_text(json.dumps(state))

    def broken(url, **kw):
        if I.DOC_HOST in url:
            raise AssertionError("a document asked for without the rows of this run")
        raise requests.ConnectionError("no connection")
    monkeypatch.setattr(I, "http_get", broken)
    I.main(["--at", "2026-12-28T05:00:00Z", "--state", str(tmp_path / "state.json"), "--out",
            str(tmp_path / "o.json"), "--operations", str(tmp_path / "x"), "--violations", str(tmp_path / "y")],
           session=requests.Session())


def test_one_request_a_second(monkeypatch):
    clock = {"t": 100.0}
    slept = []
    monkeypatch.setattr(I.time, "monotonic", lambda: clock["t"])

    def sleep(s):
        slept.append(round(s, 3))
        clock["t"] += s
    monkeypatch.setattr(I.time, "sleep", sleep)
    p = I.Pacer()
    p.wait()
    clock["t"] += 0.25
    p.wait()
    clock["t"] += 3.0
    p.wait()
    assert slept == [0.75]


def test_the_document_host_is_asked_directly_and_never_through_a_proxy_tier():
    from http_fallback import _is_get
    assert _is_get(requests.Session().get) is True
    assert _is_get(I._getter(requests.Session())) is False


@pytest.mark.parametrize("answer,kind", [
    (Answer(CHALLENGE), "challenge"),
    (Answer(b"", status=202), "challenge"),
    (Answer(b"<html>busy</html>", status=200, headers={"cf-mitigated": "challenge"}), "challenge"),
    (Answer(SIGN_IN), "sign-in"),
    (Answer(REFUSAL), "refused"),
    (Answer(b"Forbidden", status=403), "refused"),
    (Answer(b"Not found", status=404), "refused"),
])
def test_a_challenge_a_sign_in_or_a_refusal_stops_the_run_as_a_barrier(tmp_path, monkeypatch, answer, kind):
    docs = dict(DOCS)
    docs[f"{DOC}3400004"] = answer                # the second list asked (newest first: 3400005, then 3400004)
    host = Host(ROWS, docs)
    rc, d = run(tmp_path, monkeypatch, host)
    asked = [c["url"] for c in host.doc_calls()]
    assert asked[-1] == f"{DOC}3400004"           # nothing after it, nothing retried
    assert asked.count(f"{DOC}3400004") == 1
    assert d["ok"] is False and f"MDE's document host: {kind}" in d["error"]
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["barrier"]["kind"] == kind and state["barrier"]["until"] == "2026-12-27T03:00:00Z"
    # the records read before the stop are kept and written
    assert "3400005" in {r["source_record_id"] for r in d["records"]}
    # within the wait, no document is asked for
    host2 = Host(ROWS, {})
    rc, d = run(tmp_path, monkeypatch, host2, at=LATER)
    assert host2.doc_calls() == [] and d["ok"] is False


def test_a_refusal_of_a_file_stops_the_run(tmp_path, monkeypatch):
    docs = dict(DOCS)
    docs[file_url("5600005")] = Answer(FILE_REFUSAL)
    host = Host(ROWS, docs)
    rc, d = run(tmp_path, monkeypatch, host)
    assert [c["url"] for c in host.doc_calls()] == [f"{DOC}3400005", file_url("5600005")]
    assert "MDE's document host: refused" in d["error"]


def test_a_plain_403_through_the_real_transport_is_not_retried_on_a_proxy(http, monkeypatch):
    from unittest.mock import Mock
    from test_http_fallback import response
    sess = requests.Session()
    sess.get = Mock(side_effect=[response(403, b"Forbidden", url=f"{DOC}3400001")])
    monkeypatch.setattr(I, "http_get", __import__("common").http_get)
    with pytest.raises(I.Barrier) as e:
        I.get_doc(f"{DOC}3400001", I.DATASET_PAGE, 10_000, sess, I.Requests(10), I.Pacer(), float("inf"))
    assert e.value.kind == "refused"
    assert sess.get.call_count == 1 and "proxies" not in sess.get.call_args.kwargs
    assert sess.get.call_args.kwargs["headers"]["Referer"] == I.DATASET_PAGE


def test_the_refusal_pages_mde_serves_are_recognised():
    for body in (REFUSAL, FILE_REFUSAL):
        with pytest.raises(I.Barrier) as e:
            I.verdict(200, {}, body, f"{DOC}1")
        assert e.value.kind == "refused"
    I.verdict(200, {}, list_page("1", [("2", "a.pdf")]), f"{DOC}1")     # MDE's list passes
    I.verdict(200, {}, pdf(RELEASE), file_url("2"))


# ---------------------------------------------------------------- the list page

def test_the_list_page_gives_its_files_and_its_count():
    got = I.read_list(list_page("3400001", [("5600001", "a b.pdf"), ("5600002", "c.docx")], total=12))
    assert got["files"] == [{"id": "5600001", "name": "5600001_a b.pdf"}, {"id": "5600002", "name": "5600002_c.docx"}]
    assert (got["shown"], got["total"], got["site"]) == (2, 12, "900001")
    with pytest.raises(I.ReadFailed):
        I.read_list(b"<html><body>Something else</body></html>")


def test_a_run_stops_at_its_time_and_the_next_reads_the_rest(tmp_path, monkeypatch):
    monkeypatch.setattr(I, "DOCS_WALL_S", -1)
    host = Host(ROWS, dict(DOCS))
    rc, d = run(tmp_path, monkeypatch, host)
    assert host.doc_calls() == [] and d["meta"]["reports"]["run"]["stopped"] == "time"
    assert d["meta"]["left_out"]["an inspection whose report is not read yet"] == 5
    monkeypatch.setattr(I, "DOCS_WALL_S", 24 * 60)
    host2 = Host(ROWS, dict(DOCS))
    rc, d = run(tmp_path, monkeypatch, host2, at=LATER)
    assert {"3400001", "3400005"} <= {r["source_record_id"] for r in d["records"]}


def test_left_out_labels_are_public_words():
    from ingest.left_out_words import label_fault
    assert all(label_fault(v) is None for v in I.LEFT_OUT_WORDS.values())


# ---------------------------------------------------------------- the compliance report's checklist (MDE's form)

CHECKLIST = ["Animal Feeding Operations (AFO)- Inspection Checklist", "Inspection Item Status Comments",
             "29. Does the facility prevent direct contact of", "confined animals with the waters of the State",
             "of Maryland?", "No Violations", "Observed",
             "30. Is there any waste being discharged from", "the production area that enter waters of the",
             "State of Maryland?", "{status30}", "31. CHEMICAL HANDLING",
             "37. Any waste / wastewater leaving the", "application site or entering waters of the", "State?",
             "{status37}", "38. Any animal waste being applied within", "100 feet of a sink hole?", "No Violations",
             "Observed"]


def checklist(s30, s37):
    return [x.replace("{status30}", s30).replace("{status37}", s37) for x in CHECKLIST]


def test_a_checklist_item_marked_out_of_compliance_is_mdes_finding_with_its_comment():
    text = I.text_of(I.report_text(pdf(HEADER + checklist("Out of Compliance Discharges into the wetland areas",
                                                          "No Violations Observed"))))
    own, told = I.own_release(text)
    assert own == ["Is there any waste being discharged from the production area that enter waters of the State of "
                   "Maryland? Out of Compliance Discharges into the wetland areas"]


def test_a_checklist_answered_no_violations_selects_nothing():
    text = I.text_of(I.report_text(pdf(HEADER + checklist("No Violations Observed", "Not Applicable"))))
    assert I.own_release(text) == ([], [])


def test_the_start_needs_one_date_in_every_release_sentence():
    day = "2026-03-10"
    assert I.release_start(["Liquid manure flowed into the ditch on March 8, 2026."], day)[0] == "2026-03-08"
    # an earlier inspection's leak beside the day's undated runoff dates nothing
    assert I.release_start(["A hose line was leaking liquid manure onto the ground during the September 16, 2025, "
                            "inspection.", "Rainwater flows through the manure and into Basin Run."],
                           day) == (None, None)
    # two dates
    assert I.release_start(["Manure flowed into the ditch on March 1, 2026, and on March 5, 2026."],
                           day) == (None, None)


def test_the_same_inspection_by_the_violation_rows_link_or_by_its_words_within_a_week(tmp_path, monkeypatch):
    words = "Leachate was observed draining from the silage bunker into the drainage ditch"
    vio = {"source_id": M.SOURCE_ID, "records": [
        # the violation rows link report 3400001 (upload_id), dated another day
        {"source_id": M.SOURCE_ID, "source_record_id": "900001_20261101",
         "raw": {"rows": [{"upload_id": {"url": f"{DOC}3400001"}}], "violations": ["Another text."]}},
        # the same words as report 3400005 (inspection 2026-11-11), dated two days before it
        {"source_id": M.SOURCE_ID, "source_record_id": "900005_20261109",
         "raw": {"rows": [{}], "violations": [words + "."]}}]}
    (tmp_path / "violations.json").write_text(json.dumps(vio), encoding="utf-8")
    monkeypatch.setattr(I, "http_get", Host(ROWS, dict(DOCS)))
    I.main(["--at", AT, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json"), "--operations",
            str(tmp_path / "x"), "--violations", str(tmp_path / "violations.json")], session=requests.Session())
    d = json.loads((tmp_path / "out.json").read_text())
    assert d["meta"]["same_inspection"] == {"3400001": "md-mde-afo-violations-farm:900001_20261101",
                                            "3400005": "md-mde-afo-violations-farm:900005_20261109"}
    assert d["records"] == []
    # other words two days away are another inspection; the same release words 22 days away, past VIOLATION_DAYS, tie
    # to no inspection: the inspection keeps its own record, day and water answer
    state = json.loads((tmp_path / "state.json").read_text())
    far = [{"event_id": "e1", "site": "900005", "day": "2026-10-20", "reports": [], "texts": [words]},
           {"event_id": "e2", "site": "900005", "day": "2026-11-10", "reports": [], "texts": ["Feed was spilled on "
                                                                                             "the pad near barn 2."]}]
    assert I.same_inspections(state["inspections"], far) == {}
    assert I.same_inspections(state["inspections"], far[1:]) == {}
    # of two inspections that hold the words, the nearer one is the violation's
    two = dict(state["inspections"])
    two["3400099"] = json.loads(json.dumps(two["3400005"]))
    two["3400099"]["row"]["inspection_date"] = "2026-11-15T10:30:00.000"
    near = [{"event_id": "e3", "site": "900005", "day": "2026-11-13", "reports": [], "texts": [words]}]
    assert I.same_inspections(two, near) == {"3400005": "e3"}


def test_one_report_filed_under_two_inspections_of_a_day_is_one_record(tmp_path, monkeypatch):
    rows = [row("900001", "2026-11-07", "3400001", reason="Complaint"),
            row("900001", "2026-11-07", "3400011", reason="Follow-up (Non-Compliance)"),
            row("900001", "2026-11-20", "3400021", reason="Follow-up")]
    later = HEADER + ["Leachate was observed draining from the silage bunker into the drainage ditch again."]
    docs = {f"{DOC}3400001": list_page("3400001", [("5600001", "Report.pdf")]), file_url("5600001"): pdf(RELEASE),
            f"{DOC}3400011": list_page("3400011", [("5600011", "Report.pdf")]), file_url("5600011"): pdf(RELEASE),
            f"{DOC}3400021": list_page("3400021", [("5600021", "Report.pdf")]), file_url("5600021"): pdf(later)}
    rc, d = run(tmp_path, monkeypatch, Host(rows, docs))
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert set(recs) == {"3400001", "3400021"}          # another day's visit with its own report is its own record
    assert [(x["report_id"], x["report_url"], x["tie"]) for x in recs["3400001"]["raw"]["same_visit"]] == [
        ("3400011", f"{DOC}3400011", "same_file")]
    assert d["meta"]["same_visit"] == {"3400011": {"record": "3400001", "tie": "same_file", "tied_to": "3400001"}}
    assert d["meta"]["left_out"]["an inspection filed with the same report as another record"] == 1


def test_an_inspection_whose_report_is_a_scan_beside_a_photo_report_is_counted_as_a_scan(tmp_path, monkeypatch):
    rows = [row("900001", "2026-11-07", "3400001")]
    docs = {f"{DOC}3400001": list_page("3400001", [("5600001", "Photo report.pdf"), ("5600002", "Inspection signed "
                                                                                                  "copy.pdf")]),
            file_url("5600001"): pdf(HEADER + ["Photo 1: the poultry house from the road, looking north."]),
            file_url("5600002"): pdf([])}
    rc, d = run(tmp_path, monkeypatch, Host(rows, docs))
    assert d["records"] == [] and d["meta"]["left_out"]["a report that is a scanned image"] == 1


def test_every_undecided_entry_quotes_mdes_words_and_gives_its_reason():
    for rid, (words, why) in I.UNDECIDED.items():
        assert I.LINK.fullmatch(f"{DOC}{rid}") and len(words) >= 40 and why and "\n" not in words


def test_a_bot_check_the_transport_recognises_stops_the_run_as_a_barrier(http, monkeypatch):
    from unittest.mock import Mock
    from test_http_fallback import response
    sess = requests.Session()
    sess.get = Mock(side_effect=[response(403, CHALLENGE, url=f"{DOC}3400001", headers={"cf-mitigated": "challenge"})])
    monkeypatch.setattr(I, "http_get", __import__("common").http_get)
    with pytest.raises(I.Barrier) as e:
        I.get_doc(f"{DOC}3400001", I.DATASET_PAGE, 10_000, sess, I.Requests(10), I.Pacer(), float("inf"))
    assert e.value.kind == "challenge" and sess.get.call_count == 1


# ---------------------------------------------------------------- one visit, one record

CONTINUATION = HEADER + ["Runoff of manure left the corn field and entered a duck pond on the property and",
                         "contaminated said pond, and discharged from an outlet pipe into Example Creek, waters of the",
                         "State."]
NOTICE = ["MARYLAND DEPARTMENT OF THE ENVIRONMENT", "SITE COMPLAINT", "NAME OF VIOLATOR: Example Farm",
          "The person, company, or entity named above has violated Maryland laws, regulations, and/or permits",
          "regarding:", "", "Runoff of manure left the corn field and entered a duck pond on the property and",
          "contaminated said pond, and discharged from an outlet pipe into Example Creek, waters of the State."]


def test_one_file_filed_under_two_days_is_one_record_under_the_earliest_day(tmp_path, monkeypatch):
    rows = [row("900001", "2026-09-01", "3400001"), row("900001", "2026-09-11", "3400002"),
            row("900001", "2026-09-21", "3400003")]
    docs = {f"{DOC}3400001": list_page("3400001", [("5600001", "Continuation report.pdf")]),
            file_url("5600001"): pdf(CONTINUATION),
            # the Sept. 1 report byte for byte, listed twice under a row dated ten days later
            f"{DOC}3400002": list_page("3400002", [("5600002", "Continuation report.pdf"),
                                                   ("5600012", "Continuation report.pdf")]),
            file_url("5600002"): pdf(CONTINUATION), file_url("5600012"): pdf(CONTINUATION),
            # both ways: another day's report of its own is another record
            f"{DOC}3400003": list_page("3400003", [("5600003", "Report.pdf")]), file_url("5600003"): pdf(UNDATED)}
    rc, d = run(tmp_path, monkeypatch, Host(rows, docs))
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert set(recs) == {"3400001", "3400003"}
    assert recs["3400001"]["reported_at"].startswith("2026-09-01")
    assert recs["3400001"]["raw"]["same_visit"][0]["report_id"] == "3400002"
    assert recs["3400001"]["raw"]["same_visit"][0]["report_url"] == f"{DOC}3400002"
    assert d["meta"]["same_visit"]["3400002"]["tie"] == "same_file"


def test_a_file_two_lists_hold_beside_their_own_reports_ties_nothing(tmp_path, monkeypatch):
    sheet = pdf(HEADER + ["Fact sheet: manure storage and the general discharge permit."])
    rows = [row("900001", "2026-09-01", "3400001"), row("900001", "2026-10-01", "3400002")]
    docs = {f"{DOC}3400001": list_page("3400001", [("5600001", "Report.pdf"), ("5600011", "Fact sheet.pdf")]),
            file_url("5600001"): pdf(RELEASE), file_url("5600011"): sheet,
            f"{DOC}3400002": list_page("3400002", [("5600002", "Report.pdf"), ("5600012", "Fact sheet.pdf")]),
            file_url("5600002"): pdf(UNDATED), file_url("5600012"): sheet}
    rc, d = run(tmp_path, monkeypatch, Host(rows, docs))
    assert {r["source_record_id"] for r in d["records"]} == {"3400001", "3400002"}


def test_two_reports_of_one_day_that_share_mdes_words_on_the_waste_are_one_record(tmp_path, monkeypatch):
    shared = ("On August 31, 2026, MDE was contacted regarding a discharge of liquid manure and a fish kill in Example "
              "Creek.")
    rows = [row("900001", "2026-09-01", "3400001"), row("900001", "2026-09-01", "3400002"),
            row("900002", "2026-09-01", "3400003"), row("900002", "2026-09-01", "3400004")]
    docs = {f"{DOC}3400001": list_page("3400001", [("5600001", "Investigation.pdf")]),
            file_url("5600001"): pdf(HEADER + [shared, "", "Liquid manure was observed flowing from the overflow pipe "
                                               "into Example Creek."]),
            f"{DOC}3400002": list_page("3400002", [("5600002", "Continuation report.pdf")]),
            file_url("5600002"): pdf(CONTINUATION + ["", shared]),
            # both ways: two reports of one day at another site with no words in common stay two records
            f"{DOC}3400003": list_page("3400003", [("5600003", "Report.pdf")]), file_url("5600003"): pdf(RELEASE),
            f"{DOC}3400004": list_page("3400004", [("5600004", "Report.pdf")]), file_url("5600004"): pdf(UNDATED)}
    rc, d = run(tmp_path, monkeypatch, Host(rows, docs))
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert set(recs) == {"3400001", "3400003", "3400004"}
    r = recs["3400001"]
    assert [(x["report_id"], x["tie"]) for x in r["raw"]["same_visit"]] == [("3400002", "same_day")]
    # the visit's record reads every report of it: both release sentences, and the water each names
    assert any(w.startswith("Runoff of manure left the corn field") for w in r["raw"]["release_words"])
    assert any(w.startswith("Liquid manure was observed flowing") for w in r["raw"]["release_words"])
    assert d["meta"]["left_out"]["a report or notice of the same visit as another record"] == 1


def test_a_site_complaint_notice_ties_to_the_report_it_repeats(tmp_path, monkeypatch):
    rows = [row("900001", "2026-09-01", "3400001"), row("900001", "2026-09-11", "3400002"),
            row("900002", "2026-09-11", "3400003")]
    other = [x.replace("corn field", "hay field") for x in NOTICE]
    docs = {f"{DOC}3400001": list_page("3400001", [("5600001", "Continuation report.pdf")]),
            file_url("5600001"): pdf(CONTINUATION),
            f"{DOC}3400002": list_page("3400002", [("5600002", "Site Complaint SC-O-1.pdf")]),
            file_url("5600002"): pdf(NOTICE),
            # both ways: a notice whose words no report of its site holds is a record of its own
            f"{DOC}3400003": list_page("3400003", [("5600003", "Site Complaint SC-O-2.pdf")]),
            file_url("5600003"): pdf(other)}
    rc, d = run(tmp_path, monkeypatch, Host(rows, docs))
    recs = {r["source_record_id"]: r for r in d["records"]}
    assert set(recs) == {"3400001", "3400003"}
    assert [(x["report_id"], x["report_url"], x["tie"], x["tied_to"]) for x in recs["3400001"]["raw"]["same_visit"]] \
        == [("3400002", f"{DOC}3400002", "site_complaint", "3400001")]
    # a notice filed beside a later visit's own report leaves that visit a record of its own
    rows2 = rows[:1] + [row("900001", "2026-09-21", "3400004")]
    docs2 = {f"{DOC}3400004": list_page("3400004", [("5600004", "Report.pdf"), ("5600014", "Site Complaint.pdf")]),
             file_url("5600004"): pdf(UNDATED), file_url("5600014"): pdf(NOTICE)}
    (tmp_path / "second").mkdir()
    rc, d = run(tmp_path / "second", monkeypatch, Host(rows2, {**docs, **docs2}))
    assert {r["source_record_id"] for r in d["records"]} == {"3400001", "3400004"}


# ---------------------------------------------------------------- a violation's words at any distance

def test_a_violation_with_no_inspection_near_leaves_the_inspections_their_own_records(tmp_path, monkeypatch):
    monkeypatch.setattr(I, "http_get", Host(ROWS, dict(DOCS)))
    I.main(["--at", AT, "--state", str(tmp_path / "state.json"), "--out", str(tmp_path / "out.json"), "--operations",
            str(tmp_path / "x"), "--violations", str(tmp_path / "none.json")], session=requests.Session())
    state = json.loads((tmp_path / "state.json").read_text())
    words = "Leachate was observed draining from the silage bunker into the drainage ditch"
    # eight months on, with no inspection near: the inspection keeps its own record, day and water answer
    far = [{"event_id": "e1", "site": "900005", "day": "2027-07-15", "reports": [], "texts": [words + "."]}]
    assert I.same_inspections(state["inspections"], far) == {}
    # both ways: an inspection within the days, holding the words, is the violation's
    two = dict(state["inspections"])
    two["3400099"] = json.loads(json.dumps(two["3400005"]))
    two["3400099"]["row"]["inspection_date"] = "2027-07-10T10:30:00.000"
    assert I.same_inspections(two, far) == {"3400099": "e1"}
    plain = [{"event_id": "e2", "site": "900005", "day": "2027-07-12", "reports": [],
              "texts": ["The poultry waste storage structure was in good repair."]}]
    assert I.same_inspections(two, plain) == {}


# ---------------------------------------------------------------- who speaks, and the water in MDE's own sentence

def test_mdes_own_sentence_states_the_water_and_another_persons_account_does_not():
    said = ("Runoff of manure left the corn field and entered a duck pond on the property and contaminated said pond, "
            "and discharged from an outlet pipe into Basin Run, waters of the State")
    own, told = I.own_release(said + ".")
    assert own == [said] and told == []
    w = I.water_answer(own, said + ".")
    assert w["answer"] == "yes" and w["waterbody_text"] == "Basin Run" and w["words"] == said
    # both ways: an account MDE gives to someone else is relayed
    told_text = "The complainant said manure was flowing into Basin Run."
    assert I.own_release(told_text) == ([], ["The complainant said manure was flowing into Basin Run"])
    w = I.water_answer(["The complainant said manure was flowing into Basin Run"], told_text)
    assert w["answer"] == "not stated"


@pytest.mark.parametrize("sentence,mdes", [
    ("Manure, believed to have been mixed with rainwater, has flowed out of the pipe and into the storm water ditch.",
     True),
    ("Evidence indicates manure flowed from the barn into Example Creek.", True),
    ("The neighbor believed manure flowed from the barn into Example Creek.", False),
    ("Mr. Example stated that manure flowed from the barn into Example Creek.", False),
    ("According to the caller, manure flowed from the barn into Example Creek.", False),
])
def test_only_an_account_mde_attributes_to_someone_else_is_relayed(sentence, mdes):
    own, told = I.own_release(sentence)
    assert bool(own) is mdes and bool(told) is not mdes


def test_the_water_words_say_each_sentence_once():
    s1 = ("Leachate from the waste stored onsite flows to a drainage ditch which flows to an un-named tributary of "
          "Long Green Creek")
    s2 = "Leachate was also observed sheet flowing across the driveway where it enters another drainage ditch"
    text = ". ".join([s1, s2, s1, s2, s1]) + "."
    w = I.water_answer([s1, s2], text)
    assert w["answer"] == "yes"
    assert w["words"].count("un-named tributary of Long Green Creek") == 1
    assert I.once("A b c. D e f. A b c") == "A b c. D e f"


# ---------------------------------------------------------------- the lists read by hand

def test_a_finding_listed_to_have_been_corrected_and_then_found_corrected_is_held():
    words, why = I.UNDECIDED["3366630"]
    assert "The following were to have been corrected" in why and "implemented all corrective actions" in why
    text = I.text_of(I.report_text(pdf(HEADER + [
        "The following were to have been corrected:", "", "4. Some of the lower boards are warped or bent out, which",
        "has caused litter to escape and fall to the ground, which can cause a discharge.", "",
        "The follow up inspection revealed the facility has implemented all corrective actions satisfactorily."])))
    assert I.own_release(text)[0]      # the fixed rules select it: the hold is by report id, read by hand
    assert I.M._norm(words) in I.M._norm(text)


def test_a_release_read_by_hand_is_a_record_and_changed_words_are_flagged(tmp_path, monkeypatch):
    words = "Evidence indicates a continual discharge from Example Farm into Example Creek"
    lines = HEADER + [words + ", which is exacerbated by precipitation.", "",
                      "The former farm pond collects rainwater and silage leachate."]
    rows = [row("900001", "2026-11-07", "3400001")]
    docs = {f"{DOC}3400001": list_page("3400001", [("5600001", "Investigation.pdf")]), file_url("5600001"): pdf(lines)}
    rc, d = run(tmp_path, monkeypatch, Host(rows, docs))
    assert d["records"] == []                                   # the fixed rules alone: no waste in the sentence
    monkeypatch.setitem(I.FOUND_BY_HAND, "3400001", {"words": words, "why": "the pond holds silage leachate",
                                                     "material": "silage leachate"})
    rc, d = run(tmp_path, monkeypatch, Host(rows, {}), at=LATER)
    r = d["records"][0]
    assert r["raw"]["release_words"][0] == words and r["raw"]["release_read_by_hand"] is True
    assert r["raw"]["release_read_by_hand_note"] == I.BY_HAND_NOTE
    assert r["farm"]["water_reached"] == "yes" and r["waterbody_text"] == "Example Creek"     # by the fixed rules
    assert r["material"] == "silage leachate"
    assert "3400001" in d["meta"]["by_hand"] and d["meta"]["by_hand_changed"] == []
    monkeypatch.setitem(I.FOUND_BY_HAND, "3400001", {"words": "Words the report no longer writes about the creek",
                                                     "why": "x", "material": None})
    rc, d = run(tmp_path, monkeypatch, Host(rows, {}), at="2026-12-26T05:00:00Z")
    assert d["records"] == [] and d["meta"]["by_hand_changed"] == ["3400001"]


def test_every_entry_read_by_hand_quotes_mdes_words_and_gives_its_reason():
    for rid, e in I.FOUND_BY_HAND.items():
        parts = [e["words"]] if isinstance(e["words"], str) else list(e["words"])
        assert I.LINK.fullmatch(f"{DOC}{rid}") and len(" ".join(parts)) >= 40 and e["why"]
        assert len(parts) in (1, 2) and all(p and "\n" not in p for p in parts)
        assert set(e) == {"words", "why", "material"}


def test_a_hand_list_sentence_kept_as_two_parts_is_quoted_whole_from_the_report():
    # the parts around an operation's name: the record quotes MDE's sentence as the report writes it
    words = ["Evidence indicates a continual discharge from", "into Example Creek, which is exacerbated by precipitation"]
    text = ("Summary of the visit.\nEvidence indicates a continual discharge from\nExample Farm into Example Creek, "
            "which is exacerbated by\nprecipitation. The pond collects silage leachate.")
    assert I.hand_sentence(words, text) == ("Evidence indicates a continual discharge from Example Farm into Example "
                                            "Creek, which is exacerbated by precipitation")
    # both ways: parts in two sentences, or a report that no longer writes them, give nothing
    assert I.hand_sentence(words, "Evidence indicates a continual discharge from the barn. Later, into Example Creek, "
                                  "which is exacerbated by precipitation.") is None
    assert I.hand_sentence(words, "The report says something else.") is None
    assert I.hand_sentence("Leachate entered Example Creek", "x. Leachate entered Example Creek. y") == \
        "Leachate entered Example Creek"


# ---------------------------------------------------------------- the rows without a link, each read

def test_the_rows_without_a_link_are_those_of_the_last_good_read():
    state = {}
    r1 = row("900001", "2026-11-07", None, county="Cecil")
    I.fold(state, [r1, row("900002", "2026-11-08", "3400002")], AT)
    r2 = dict(r1, county="Harford")                          # MDE changed the row
    I.fold(state, [r2, row("900002", "2026-11-08", "3400002")], LATER)
    assert len(state["unlinked"]) == 1
    _, counts = I.records(state, LATER)
    assert counts["left_out"]["no_report_link"] == 1


# ---------------------------------------------------------------- the size cap with the proxy service configured

class _Raw:
    """A body that counts the bytes read from it."""

    def __init__(self, n: int):
        self.left, self.read_bytes = n, 0

    def read(self, n=-1, **kw):
        k = self.left if n is None or n < 0 else min(n, self.left)
        self.left -= k
        self.read_bytes += k
        return (b"%PDF-1.4 " + b"x" * k)[:k]

    def close(self):
        pass


def _big(n):
    r = requests.Response()
    r.status_code, r.url, r.raw = 200, file_url("5600001"), _Raw(n)
    return r


def test_a_document_read_with_the_proxy_service_configured_is_held_to_its_cap_and_its_time(http, monkeypatch):
    from unittest.mock import Mock
    monkeypatch.setattr(I, "http_get", __import__("common").http_get)
    sess = requests.Session()
    big = _big(5_000_000)
    sess.get = Mock(return_value=big)
    with pytest.raises(I.ReadFailed):
        I.get_doc(file_url("5600001"), f"{DOC}3400001", 1_000_000, sess, I.Requests(10), I.Pacer(), float("inf"))
    assert big.raw.read_bytes <= 1_000_000 + (1 << 16)       # never the whole body
    assert sess.get.call_count == 1 and "proxies" not in sess.get.call_args.kwargs
    # an answer still arriving after the run's time and its grace is dropped after its first part
    monkeypatch.setattr(I, "DOC_GRACE_S", -1)
    late = _big(5_000_000)
    sess.get = Mock(return_value=late)
    with pytest.raises(I.OutOfTime):
        I.get_doc(file_url("5600001"), f"{DOC}3400001", 60_000_000, sess, I.Requests(10), I.Pacer(),
                  I.time.monotonic() + 0.5)
    assert late.raw.read_bytes <= 1 << 16
    # both ways: an answer within the cap is read whole
    monkeypatch.setattr(I, "DOC_GRACE_S", 120)
    small = _big(200_000)
    sess.get = Mock(return_value=small)
    body = I.get_doc(file_url("5600001"), f"{DOC}3400001", 1_000_000, sess, I.Requests(10), I.Pacer(), float("inf"))
    assert len(body) == 200_000 and body.startswith(b"%PDF")
