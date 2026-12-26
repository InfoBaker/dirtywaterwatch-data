"""The feeding-operation readers' base (operations/base.py): paging and the count check, the change probe, last good
and held reads, failures, bot checks, the state archive and the run's log. No network: a fake getter answers from the
fixtures under fixtures/operations/ (real rows of the three sources).
Run from pipeline/: python -m pytest tests/test_operations_base.py -q
"""
from __future__ import annotations

import io
import json
import re
import tarfile
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from requests.structures import CaseInsensitiveDict

import http_fallback
from operations import base, ca_ciwqs_cafo as CA, ia_dnr_afo as IA, mt_deq_cafo as MT

FIX = Path(__file__).parent / "fixtures" / "operations"
IA_ROWS = json.loads((FIX / "ia-afo-rows.json").read_text())
MT_ROWS = json.loads((FIX / "mt-cafo-rows.json").read_text())
MT_LAYER = json.loads((FIX / "mt-cafo-layer.json").read_text())
IA_FIELDS = json.loads((FIX / "ia-afo-layer.json").read_text())["fields"]


@pytest.fixture(autouse=True)
def _direct(monkeypatch):
    monkeypatch.delenv("WEBSHARE_API", raising=False)
    monkeypatch.delenv("WEBSHARE_SOCKET", raising=False)


def response(url: str, body: bytes, status: int = 200, headers: dict | None = None) -> requests.Response:
    r = requests.Response()
    r.status_code, r.url, r._content, r._content_consumed = status, url, body, True
    r.headers = CaseInsensitiveDict(headers or {"Content-Type": "application/json"})
    return r


class Layer:
    """An ArcGIS layer answering count and offset pages from rows, ordered by order; options cut or repeat."""

    def __init__(self, rows, order="uniqueID", count=None, short_page=None, repeat=False, layer=None, fields=None):
        self.rows = sorted(rows, key=lambda a: a[order])
        self.fields = fields if fields is not None else (layer or {}).get("fields", IA_FIELDS)
        self.order, self.count, self.short_page, self.repeat, self.layer = order, count, short_page, repeat, layer
        self.calls = []

    def __call__(self, url, **kw):
        self.calls.append(url)
        parts = urlsplit(url)
        q = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if not parts.path.endswith("/query"):
            return response(url, json.dumps(self.layer or {}).encode())
        if q.get("returnCountOnly") == "true":
            return response(url, json.dumps({"count": len(self.rows) if self.count is None else self.count}).encode())
        assert q["orderByFields"] == f"{self.order} ASC"
        off, n = int(q["resultOffset"]), int(q["resultRecordCount"])
        page = self.rows[off:off + n]
        if self.short_page is not None and off // n == self.short_page:
            page = page[:-1]
        if self.repeat and off:
            page = self.rows[off - 1:off - 1 + n]
        return response(url, json.dumps({"fields": self.fields, "features": [{"attributes": a} for a in page],
                                         "exceededTransferLimit": off + n < len(self.rows)}).encode())


def ctx(get, sid="ia-dnr-afo") -> base.Context:
    return base.Context(source_id=sid, read_at="2026-12-22T07:41:00Z", meter=base.Meter(), get=get,
                        sleep=lambda s: None)


def run(mod, get, state: Path, at="2026-12-22T07:41:00Z") -> dict:
    c = ctx(get, mod.SOURCE_ID)
    c.read_at = at
    return base.run_source(mod, c, state)


@pytest.fixture
def small_pages(monkeypatch):
    monkeypatch.setattr(IA, "PAGE", 5)


def ia_good(state: Path, rows=IA_ROWS, at="2026-12-22T07:41:00Z") -> dict:
    return run(IA, Layer(rows), state, at)


# ------------------------------------------------------------------ paging and the count check

def test_every_page_is_read_in_object_id_order_and_the_count_check_passes(tmp_path, small_pages):
    web = Layer(IA_ROWS)
    e = run(IA, web, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert len(web.calls) == 1 + 4                    # the count, then 20 rows in pages of 5
    assert e["last_run"]["requests"] == 5 and e["last_run"]["bytes"] > 0
    assert e["last_good"]["rows_read"] == e["last_good"]["stated_count"] == len(IA_ROWS)
    assert all("orderByFields=uniqueID+ASC" in u for u in web.calls[1:])


def test_a_page_cut_short_fails_the_read_and_keeps_the_last_good(tmp_path, small_pages):
    first = ia_good(tmp_path)
    e = run(IA, Layer(IA_ROWS, short_page=1), tmp_path, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "page_short" and e["failure"]["at"] == "2026-12-29T07:41:00Z"
    assert e["last_good"] == first["last_good"] and e["held"] is None
    assert e["last_run"]["outcome"] == "failed"


@pytest.mark.parametrize("stated", [len(IA_ROWS) - 1, len(IA_ROWS) - 3])
def test_a_count_that_differs_from_the_rows_fails_the_read(tmp_path, small_pages, stated):
    e = run(IA, Layer(IA_ROWS, count=stated), tmp_path)
    assert e["failure"]["kind"] == "count_mismatch" and e["last_good"] is None
    assert not (tmp_path / "ia-dnr-afo.json").exists()


def test_a_count_above_the_rows_fails_as_a_short_page(tmp_path, small_pages):
    e = run(IA, Layer(IA_ROWS, count=len(IA_ROWS) + 1), tmp_path)
    assert e["failure"]["kind"] == "page_short"


def test_a_repeated_row_fails_the_read(tmp_path, small_pages):
    e = run(IA, Layer(IA_ROWS, repeat=True), tmp_path)
    assert e["failure"]["kind"] == "count_mismatch"


def test_the_object_id_is_the_layers_oid_field():
    assert base.oid_field(MT_LAYER) == "objectid"
    assert base.oid_field(json.loads((FIX / "ia-afo-layer.json").read_text())) == IA.ORDER == "uniqueID"
    with pytest.raises(base.ReadError):
        base.oid_field({"fields": [{"name": "OBJECTID", "type": "esriFieldTypeInteger"}]})


# ------------------------------------------------------------------ held reads (below 90%) and their acceptance

def ids(state: Path, name="ia-dnr-afo.json") -> list[str]:
    return [r["operation_id"] for r in json.loads((state / name).read_text())["operations"]]


def drop_operations(rows, n):
    """rows without the first n operations (by progid; both rows of a folded pair go together)."""
    keys = sorted({a["progid"] for a in rows if a["PUBLICVIEW"] == 1 and a["OperatType"] != "Livestock Truck Wash"
                   and a["progid"] != "71955"})
    gone = set(keys[:n])
    return [a for a in rows if a["progid"] not in gone], {f"ia-dnr-afo:{k}" for k in gone}


def test_a_read_below_nine_tenths_is_held_beside_the_last_good(tmp_path):
    first = ia_good(tmp_path)
    n0 = first["last_good"]["count"]
    rows, _ = drop_operations(IA_ROWS, 3)                    # 13 of 16 operations: below nine tenths
    e = run(IA, Layer(rows), tmp_path, "2026-12-29T07:41:00Z")
    assert e["last_run"]["outcome"] == "held" and e["failure"] is None
    assert e["held"] == {"read_at": "2026-12-29T07:41:00Z", "count": n0 - 3}
    assert e["last_good"] == first["last_good"] and len(ids(tmp_path)) == n0
    assert len(ids(tmp_path, "ia-dnr-afo.held.json")) == n0 - 3


def test_the_next_read_within_two_percent_of_the_held_count_is_accepted_and_the_departures_logged(tmp_path):
    ia_good(tmp_path)
    rows, gone = drop_operations(IA_ROWS, 3)
    run(IA, Layer(rows), tmp_path, "2026-12-29T07:41:00Z")
    e = run(IA, Layer(rows), tmp_path, "2027-01-05T07:41:00Z")
    assert e["last_run"]["outcome"] == "accepted_after_hold" and e["held"] is None
    assert e["last_good"]["read_at"] == "2027-01-05T07:41:00Z"
    assert e["left"] == [{"date": "2027-01-05", "count": 3, "operation_ids": sorted(gone)}]
    assert not (tmp_path / "ia-dnr-afo.held.json").exists()


def test_any_other_next_read_is_judged_afresh(tmp_path):
    first = ia_good(tmp_path)
    rows, _ = drop_operations(IA_ROWS, 3)
    run(IA, Layer(rows), tmp_path, "2026-12-29T07:41:00Z")
    lower, _ = drop_operations(IA_ROWS, 8)                   # far from the held count, below nine tenths: held anew
    e = run(IA, Layer(lower), tmp_path, "2027-01-05T07:41:00Z")
    assert e["last_run"]["outcome"] == "held" and e["held"]["count"] == first["last_good"]["count"] - 8
    assert e["last_good"] == first["last_good"]
    e = run(IA, Layer(IA_ROWS), tmp_path, "2027-01-12T07:41:00Z")   # back to the full list: accepted, nothing held
    assert e["last_run"]["outcome"] == "accepted" and e["held"] is None
    assert e["last_good"]["count"] == first["last_good"]["count"]


def test_a_read_at_nine_tenths_or_above_is_accepted_at_once():
    assert base.judge({"count": 100}, None, 90) == "accept"
    assert base.judge({"count": 100}, None, 89) == "hold"
    assert base.judge(None, None, 1) == "accept"
    assert base.judge({"count": 100}, {"count": 50}, 51) == "accept"     # within 2% of the held count
    assert base.judge({"count": 100}, {"count": 50}, 52) == "hold"


# ------------------------------------------------------------------ failures keep the last good read

def test_a_failed_request_keeps_the_last_good_and_records_the_failure(tmp_path):
    first = ia_good(tmp_path)
    before = (tmp_path / "ia-dnr-afo.json").read_bytes()

    def down(url, **kw):
        raise requests.ConnectionError("HTTPSConnectionPool(host='programs.iowadnr.gov', port=443): refused "
                                       "url: /x?where=1&token=SECRET")
    e = run(IA, down, tmp_path, "2026-12-29T07:41:00Z")
    # its class names no failure of the network (only its text does): not asked again
    assert e["failure"]["kind"] == "request" and e["failure"]["at"] == "2026-12-29T07:41:00Z"
    assert e["last_run"]["requests"] == 1 and "asked_twice" not in e["last_run"]
    assert "SECRET" not in e["failure"]["text"] and "?" not in e["failure"]["text"]
    assert e["last_good"] == first["last_good"] and (tmp_path / "ia-dnr-afo.json").read_bytes() == before
    index = json.loads((tmp_path / "index.json").read_text())["ia-dnr-afo"]
    assert set(index) >= {"last_good", "held", "failure", "last_run"}
    assert index["last_good"]["read_at"] == "2026-12-22T07:41:00Z"


@pytest.mark.parametrize("status", [403, 404, 429, 400, 501])
def test_an_http_error_is_a_refused_read_and_never_asked_again(tmp_path, status):
    calls = []

    def answer(url, **kw):
        calls.append(url)
        return response(url, b"<html>no</html>", status)
    e = run(IA, answer, tmp_path)
    assert e["failure"]["kind"] == "refused" and e["last_good"] is None
    assert len(calls) == 1 and "asked_twice" not in e["last_run"]


# ------------------------------------------------------------------ one more try after a failure of the network

class Flaky:
    """Answers the first `times` requests with `first` (an exception raised, or a status answered), every later one
    from the layer."""

    def __init__(self, first, layer=None, times=1):
        self.first, self.layer, self.times, self.calls = first, layer or Layer(IA_ROWS), times, []

    def __call__(self, url, **kw):
        self.calls.append(url)
        if len(self.calls) <= self.times:
            if isinstance(self.first, int):
                return response(url, b"<html>busy</html>", self.first)
            raise self.first
        return self.layer(url, **kw)


def chunked_cut():
    return requests.exceptions.ChunkedEncodingError("Connection broken: IncompleteRead(0 bytes read)")


def wrapping(outer, inner):
    """`outer` raised while `inner` was being handled, as the transport raises its own words (its __context__)."""
    try:
        raise inner
    except BaseException:
        try:
            raise outer from None
        except BaseException as e:
            return e


NETWORK_FAILURES = [
    (requests.ConnectTimeout("HTTPSConnectionPool(host='x.example.gov'): Max retries exceeded (connect timeout=20)"),
     "no_connection"),
    (requests.ConnectionError(ConnectionRefusedError(111, "Connection refused")), "no_connection"),
    (requests.ReadTimeout("HTTPSConnectionPool(host='x.example.gov'): Read timed out. (read timeout=180)"), "timeout"),
    (requests.ConnectionError(ConnectionResetError(104, "Connection reset by peer")), "connection_cut"),
    (wrapping(http_fallback.ProxyFetchError("HTTP 200 at x.example.gov; incomplete response"), chunked_cut()),
     "connection_cut"),
    (wrapping(http_fallback.ProxyFetchError("timeout at x.example.gov"), requests.ReadTimeout()), "timeout"),
    (http_fallback.ProxyFetchError("timeout at x.example.gov"), "no_connection"),   # no route connected
    (http_fallback.ProxyFetchError("unreachable at x.example.gov"), "no_connection"),
    (500, "server_error"), (502, "server_error"), (503, "server_error"), (504, "server_error"),
]


@pytest.mark.parametrize("first,kind", NETWORK_FAILURES)
def test_a_failure_of_the_network_is_asked_once_more_after_the_pause(tmp_path, first, kind):
    web, slept = Flaky(first), []
    c = ctx(web, IA.SOURCE_ID)
    c.sleep = slept.append
    e = base.run_source(IA, c, tmp_path)
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert web.calls[0] == web.calls[1] and len(web.calls) == 3          # the count asked twice, then one page
    assert slept.count(base.RETRY_PAUSE_S) == 1 and base.RETRY_PAUSE_S == 20.0
    assert e["last_run"]["requests"] == 3 and e["last_run"]["asked_twice"] == 1
    assert "requests 3, bytes" in base.log_line(e) and base.log_line(e).endswith("requests asked twice 1")


@pytest.mark.parametrize("first,kind", NETWORK_FAILURES)
def test_a_second_failure_is_the_reads_with_its_own_fixed_kind(tmp_path, first, kind):
    web = Flaky(first, times=2)
    e = run(IA, web, tmp_path)
    assert e["failure"]["kind"] == kind and kind in base.FAILURE_KINDS and kind in base.RETRY_KINDS
    assert len(web.calls) == 2 and e["last_run"]["requests"] == 2 and e["last_run"]["asked_twice"] == 1
    assert "x.example.gov" not in e["failure"]["text"] and "Errno" not in e["failure"]["text"]
    assert base.log_line(e).endswith(f"failure {kind}; requests 2, bytes 0, requests asked twice 1")


@pytest.mark.parametrize("first,kind", [
    (requests.exceptions.SSLError("certificate verify failed"), "request"),
    (requests.exceptions.TooManyRedirects("Exceeded 30 redirects."), "request"),
    (http_fallback.RequestBudgetSpent("request budget spent at x.example.gov"), "request"),
    (http_fallback.ProxyFetchError("proxy service unavailable"), "request"),
    (http_fallback.ProxyFetchError("invalid public source URL"), "request"),
    (http_fallback.BotCheck("bot check at x.example.gov"), "bot_check"),
    (ValueError("something inside the transport"), "transport"),
])
def test_other_failures_are_never_asked_again(tmp_path, first, kind):
    web = Flaky(first)
    e = run(IA, web, tmp_path)
    assert e["failure"]["kind"] == kind and len(web.calls) == 1 and "asked_twice" not in e["last_run"]
    assert "something" not in e["failure"]["text"]


def test_an_answer_over_the_size_limit_or_of_bad_content_is_never_asked_again(tmp_path, monkeypatch):
    calls = []

    def html(url, **kw):
        calls.append(url)
        return response(url, b"<html>maintenance</html>")
    assert run(IA, html, tmp_path)["failure"]["kind"] == "not_json" and len(calls) == 1
    monkeypatch.setattr(base, "MAX_BYTES", 10)
    web = Layer(IA_ROWS)
    assert run(IA, web, tmp_path)["failure"]["kind"] == "too_large" and len(web.calls) == 1


class CutBody:
    """A direct answer whose body breaks while it is read (the transport's direct path, without the proxy service)."""

    def __init__(self, url):
        self.status_code, self.url, self.is_redirect = 200, url, False
        self.headers = CaseInsensitiveDict({"Content-Type": "application/json"})
        self.history = []

    def iter_content(self, n):
        yield b'{"cou'
        raise chunked_cut()

    def close(self):
        pass


def test_a_connection_cut_while_the_body_is_read_is_a_network_failure_not_a_readers_fault(tmp_path):
    calls = []

    def get(url, **kw):
        calls.append(url)
        return CutBody(url)
    e = run(IA, get, tmp_path)
    assert e["failure"]["kind"] == "connection_cut" and len(calls) == 2 and e["last_run"]["bytes"] == 0


class CutWith(CutBody):
    """A direct answer whose own stream breaks with the given class (no requests class wraps it)."""

    def __init__(self, url, error):
        super().__init__(url)
        self.error = error

    def iter_content(self, n):
        yield b'{"cou'
        raise self.error()


def _u3():
    from urllib3 import exceptions
    return exceptions


RAW_CUTS = [
    (lambda: _u3().ProtocolError("Example Road", __import__("http.client").client.IncompleteRead(b"")),
     "connection_cut"),
    (lambda: _u3().IncompleteRead(5, 10), "connection_cut"),
    (lambda: _u3().ReadTimeoutError(None, "u", "Example Road"), "timeout"),
    (lambda: __import__("http.client").client.IncompleteRead(b"Example Road"), "connection_cut"),
    (lambda: _u3().DecodeError("Example Road"), "request"),
    (lambda: __import__("http.client").client.HTTPException("Example Road"), "request"),
]


@pytest.mark.parametrize("error,kind", RAW_CUTS)
def test_a_body_cut_with_urllib3s_or_http_clients_own_class_has_a_fixed_kind(tmp_path, error, kind):
    calls = []

    def get(url, **kw):
        calls.append(url)
        return CutWith(url, error)
    e = run(IA, get, tmp_path)
    assert e["failure"]["kind"] == kind and "Example" not in json.dumps(e)
    assert len(calls) == (2 if kind in base.RETRY_KINDS else 1)


@pytest.mark.parametrize("error,kind", RAW_CUTS)
def test_a_request_that_fails_with_urllib3s_or_http_clients_own_class_has_a_fixed_kind(error, kind):
    calls = []

    def get(url, **kw):
        calls.append(url)
        raise error()
    with pytest.raises(base.ReadError) as err:
        base.fetch(ctx(get), "https://x.example.gov/a")
    assert err.value.kind == kind and len(calls) == (2 if kind in base.RETRY_KINDS else 1)


def test_pennsylvanias_trace_leaves_fetch_as_a_timeout_on_both_requests(monkeypatch, tmp_path, capsys):
    """No connection, the data-centre proxy's read timeout, then the retry's same two: a ReadError each time."""
    gen, c, TH = through_the_transport(monkeypatch, tmp_path, requests.ConnectTimeout(), requests.ReadTimeout(),
                                       requests.ConnectTimeout(), requests.ReadTimeout())
    try:
        with pytest.raises(base.ReadError) as err:
            base.fetch(c, TH.URL)
        assert err.value.kind == "timeout" and c.get.call_count == 4 and c.meter.requests == 4
        assert TH.routes(c.get) == ["direct", "18888", "direct", "18888"] and c.asked_twice == {TH.URL}
    finally:
        gen.close()


def test_never_more_than_once_for_one_address_in_a_run():
    calls = []

    def down(url, **kw):
        calls.append(url)
        raise requests.ConnectTimeout("connect timeout")
    c = ctx(down)
    for _ in range(2):
        with pytest.raises(base.ReadError) as err:
            base.fetch(c, "https://x.example.gov/a")
        assert err.value.kind == "no_connection"
    assert calls == ["https://x.example.gov/a"] * 3          # twice the first time, once the second
    with pytest.raises(base.ReadError):
        base.fetch(c, "https://x.example.gov/b")             # another address has its own second request
    assert calls[3:] == ["https://x.example.gov/b"] * 2 and c.asked_twice == {"https://x.example.gov/a",
                                                                              "https://x.example.gov/b"}


def test_the_second_request_counts_against_the_budget():
    calls = []

    def down(url, **kw):
        calls.append(url)
        raise requests.ConnectTimeout("connect timeout")
    slept = []
    c = base.Context(source_id="ia-dnr-afo", read_at="2026-12-22T07:41:00Z", meter=base.Meter(1), get=down,
                     sleep=slept.append)
    with pytest.raises(base.ReadError) as err:
        base.fetch(c, "https://x.example.gov/a")
    # the first failure is the read's, with no pause and nothing counted as asked twice
    assert err.value.kind == "no_connection" and len(calls) == 1 and c.meter.requests == 1
    assert c.asked_twice == set() and base.RETRY_PAUSE_S not in slept


@pytest.mark.parametrize("error,kind", [
    # the class decides, whatever the text says (a host name or message with "timeout", "reset", "refused")
    (requests.ConnectionError(__import__("ssl").SSLCertVerificationError("timeout.example.gov: certificate verify "
                                                                          "failed")), "request"),
    (requests.ConnectionError(ConnectionResetError(104, "opaque")), "connection_cut"),
    (requests.ConnectionError("refused.example.gov: Connection refused, timeout, reset"), "request"),
    (requests.exceptions.SSLError("read timeout at reset.example.gov"), "request"),
    (requests.ReadTimeout("connection refused at refused.example.gov"), "timeout"),
    (requests.ConnectionError(OSError(__import__("errno").EHOSTUNREACH, "timeout")), "no_connection"),
    (requests.ConnectionError(OSError(__import__("errno").EPIPE, "refused")), "connection_cut"),
    (requests.ConnectionError(__import__("socket").gaierror(-2, "reset")), "no_connection"),
    (requests.ConnectionError(__import__("urllib3").exceptions.ProtocolError(
        "timeout", __import__("http.client").client.IncompleteRead(b""))), "connection_cut"),
    (ValueError("timeout"), "request"),
    (wrapping(http_fallback.ProxyFetchError("HTTP 200 at timeout.example.gov; incomplete response"),
              requests.exceptions.SSLError("cut")), "request"),          # a TLS failure while the body was read
    (http_fallback.ProxyFetchError("HTTP 200 at x.example.gov; incomplete response"), "request"),  # nothing to judge
    (wrapping(http_fallback.ProxyFetchError("HTTP 302 at x.example.gov; incomplete response"), chunked_cut()),
     "refused"),                                                         # a redirect, judged by its status
    (http_fallback.ProxyFetchError("reset at x.example.gov is not the transport's form"), "request"),
])
def test_what_is_asked_twice_is_decided_by_what_failed_never_by_its_text(error, kind):
    assert base.network_kind(error) == kind


def through_the_transport(monkeypatch, tmp_path, *answers):
    """fetch through the shared transport with its proxy tiers configured as its own tests configure them."""
    import test_http_fallback as TH
    gen = TH.http.__wrapped__(monkeypatch, tmp_path)
    next(gen)
    c = ctx(TH.getter(*answers))
    return gen, c, TH


def body_fails(TH, status, error, headers=None):
    r = TH.response(status, b"0123456789", headers)
    r.raw.read.side_effect = error
    return r


@pytest.mark.parametrize("status,error,kind", [
    (302, chunked_cut(), "refused"),                          # a redirect the reader did not ask to follow
    (200, requests.exceptions.SSLError("timeout"), "request"),  # a TLS failure while the body was read
])
def test_a_body_that_fails_through_the_proxy_tier_is_judged_by_status_and_class_and_not_asked_again(
        monkeypatch, tmp_path, status, error, kind):
    import test_http_fallback as TH
    gen, c, TH = through_the_transport(monkeypatch, tmp_path, requests.ConnectTimeout(),
                                       body_fails(TH, status, error, {"Location": "/next"} if status == 302 else None))
    try:
        with pytest.raises(base.ReadError) as err:
            base.fetch(c, TH.URL)
        assert err.value.kind == kind and c.get.call_count == 2 and not c.asked_twice
    finally:
        gen.close()


def test_a_body_cut_through_the_proxy_tier_of_an_answer_to_read_is_asked_once_more(monkeypatch, tmp_path):
    import test_http_fallback as TH
    gen, c, TH = through_the_transport(monkeypatch, tmp_path, requests.ConnectTimeout(),
                                       body_fails(TH, 200, chunked_cut()), requests.ConnectTimeout(),
                                       TH.response(body=b'{"count": 1}'))
    try:
        assert base.fetch(c, TH.URL) == b'{"count": 1}'
        assert c.get.call_count == 4 and c.asked_twice == {TH.URL} and c.meter.requests == 4
    finally:
        gen.close()


def test_the_budget_says_spent_only_when_no_request_is_left():
    m = base.Meter(3)
    assert m.spent is False and m.take() and m.spent is False and m.take() and m.take()
    assert m.spent is True and m.take() is False and m.requests == 3


def test_the_transports_second_route_is_tried_for_a_reader(monkeypatch, tmp_path, capsys):
    """With the proxy service configured, a direct read that gets no connection goes through the transport's proxy
    tier before fetch sees any failure; the proxy's request is counted in the reader's budget."""
    import test_http_fallback as TH
    gen = TH.http.__wrapped__(monkeypatch, tmp_path)
    next(gen)
    try:
        body = b'{"count": 1}'
        c = ctx(TH.getter(requests.ConnectTimeout(), TH.response(body=body)))
        assert base.fetch(c, TH.URL) == body
        assert c.get.call_count == 2 and c.meter.requests == 2 and not c.asked_twice
        assert "request budget spent" not in capsys.readouterr().out
    finally:
        gen.close()


def test_an_answer_that_is_not_json_or_carries_an_error_fails(tmp_path):
    assert run(IA, lambda url, **kw: response(url, b"<html>maintenance</html>"), tmp_path)["failure"]["kind"] == "not_json"
    e = run(IA, lambda url, **kw: response(url, b'{"error": {"code": 400, "message": "Invalid query"}}'), tmp_path)
    assert e["failure"]["kind"] == "refused" and "Invalid" not in e["failure"]["text"]


def test_an_answer_over_the_size_limit_is_not_read(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "MAX_BYTES", 10)
    e = run(IA, Layer(IA_ROWS), tmp_path)
    assert e["failure"]["kind"] == "too_large"


def test_a_bot_check_is_recorded_and_never_retried(tmp_path, monkeypatch):
    first = ia_good(tmp_path)
    calls = []

    def bot(url, **kw):
        calls.append(url)
        raise http_fallback.BotCheck("bot check at programs.iowadnr.gov")
    monkeypatch.setattr(base, "http_get", bot)
    e = run(IA, Layer(IA_ROWS), tmp_path, "2026-12-29T07:41:00Z")
    assert len(calls) == 1 and e["last_run"]["requests"] == 1
    assert e["failure"]["kind"] == "bot_check" and "not retried" in e["failure"]["text"]
    assert e["last_good"] == first["last_good"]


def test_a_bot_check_page_through_the_transport_is_recorded_as_one(tmp_path, monkeypatch):
    # with the proxy service configured, the transport recognises a challenge page and raises BotCheck itself
    challenge = (b"<html><head><title>Just a moment...</title></head><body>Checking your browser before accessing "
                 b"the site. <div id='challenge-form'></div></body></html>")
    calls = []

    def gate(url, **kw):
        calls.append(url)
        return response(url, challenge, 403, {"Content-Type": "text/html", "cf-mitigated": "challenge"})

    class State:
        def barrier(self, host, mark=False):
            return False
    monkeypatch.setenv("WEBSHARE_SOCKET", "/nonexistent")
    monkeypatch.setattr(http_fallback, "state", lambda: State())
    e = run(IA, gate, tmp_path)
    assert e["failure"]["kind"] == "bot_check" and len(calls) == 1


def test_an_unknown_status_word_fails_the_read(tmp_path):
    rows = [dict(a, opStatus="Pending") if a["progid"] == "66118" else a for a in IA_ROWS]
    e = run(IA, Layer(rows), tmp_path)
    assert e["failure"]["kind"] == "unknown_word" and e["last_good"] is None


def test_a_record_that_fails_the_check_fails_the_read(tmp_path):
    rows = [dict(a, facName="Call 515-555-0123") if a["progid"] == "66118" else a for a in IA_ROWS]
    e = run(IA, Layer(rows), tmp_path)
    assert e["failure"]["kind"] == "record_check" and "515" not in e["failure"]["text"]


def test_the_request_budget_stops_a_runaway_read(tmp_path, small_pages):
    c = base.Context(source_id=IA.SOURCE_ID, read_at="2026-12-22T07:41:00Z", meter=base.Meter(3),
                     get=Layer(IA_ROWS), sleep=lambda s: None)
    e = base.run_source(IA, c, tmp_path)
    assert e["failure"]["kind"] == "budget" and e["last_run"]["requests"] == 3


# ------------------------------------------------------------------ the change probe

def mt_web(edit_ms=1797908689786):
    return Layer(MT_ROWS, order="objectid", layer={**MT_LAYER, "editingInfo": {"lastEditDate": edit_ms}})


def test_an_unchanged_data_date_means_no_read(tmp_path):
    e = run(MT, mt_web(), tmp_path)
    assert e["last_run"]["outcome"] == "accepted" and e["last_run"]["requests"] == 3
    assert e["last_good"]["source_updated"] == "2026-12-22T03:04:49Z"
    web = mt_web()
    e = run(MT, web, tmp_path, "2026-12-29T07:41:00Z")
    assert e["last_run"]["outcome"] == "unchanged" and len(web.calls) == 1
    assert e["last_good"]["read_at"] == "2026-12-22T07:41:00Z"


def test_a_new_data_date_or_a_new_reader_version_reads_again(tmp_path, monkeypatch):
    run(MT, mt_web(), tmp_path)
    assert run(MT, mt_web(1797908689786 + 1000), tmp_path)["last_run"]["outcome"] == "accepted"
    monkeypatch.setattr(MT, "VERSION", MT.VERSION + 1)
    assert run(MT, mt_web(1797908689786 + 1000), tmp_path)["last_run"]["outcome"] == "accepted"


def ca_web(last_modified="2026-12-16T00:55:21.305199"):
    pkg = json.loads((FIX / "ca-package.json").read_text())
    pkg["result"]["resources"][0]["last_modified"] = last_modified
    csv_url = pkg["result"]["resources"][0]["url"]
    calls = []

    def get(url, **kw):
        calls.append(url)
        if "package_show" in url:
            return response(url, json.dumps(pkg).encode())
        assert url == csv_url and kw.get("allow_redirects") is True
        return response(url, (FIX / "ca-cafo.csv").read_bytes(), headers={"Content-Type": "text/csv"})
    get.calls = calls
    return get


def test_the_csv_address_comes_from_package_show_and_an_unchanged_date_reads_nothing(tmp_path):
    e = run(CA, ca_web(), tmp_path)
    assert e["last_run"]["outcome"] == "accepted" and e["last_run"]["requests"] == 2
    web = ca_web()
    e = run(CA, web, tmp_path, "2026-12-29T07:41:00Z")
    assert e["last_run"]["outcome"] == "unchanged" and len(web.calls) == 1


def test_californias_update_time_is_kept_with_its_zone(tmp_path):
    # CKAN writes last_modified in UTC without a zone; the read keeps it whole, with its zone
    e = run(CA, ca_web(), tmp_path)
    assert e["last_good"]["source_updated"] == "2026-12-16T00:55:21.305199Z"
    doc = json.loads((tmp_path / "ca-ciwqs-cafo.json").read_text())
    assert {r["source_updated"] for r in doc["operations"]} == {"2026-12-16T00:55:21.305199Z"}


def test_californias_time_that_changes_only_in_the_fraction_is_a_change(tmp_path):
    run(CA, ca_web("2026-12-16T00:55:21.305199"), tmp_path)
    web = ca_web("2026-12-16T00:55:21.999999")
    e = run(CA, web, tmp_path, "2026-12-29T07:41:00Z")
    assert e["last_run"]["outcome"] == "accepted" and len(web.calls) == 2
    assert e["last_good"]["source_updated"] == "2026-12-16T00:55:21.999999Z"


def as_stored_before_the_zone(state: Path, value: str) -> None:
    """The state as an earlier reader wrote it: the list time as CKAN gives it, with no zone."""
    doc = json.loads((state / "ca-ciwqs-cafo.json").read_text())
    index = json.loads((state / "index.json").read_text())
    doc["source_updated"] = value
    for r in doc["operations"]:
        r["source_updated"] = value
    index["ca-ciwqs-cafo"]["last_good"]["source_updated"] = value
    (state / "ca-ciwqs-cafo.json").write_text(json.dumps(doc))
    (state / "index.json").write_text(json.dumps(index))


def test_californias_time_stored_without_a_zone_compares_by_its_whole_value(tmp_path):
    run(CA, ca_web(), tmp_path)
    as_stored_before_the_zone(tmp_path, "2026-12-16T00:55:21.305199")
    web = ca_web("2026-12-16T00:55:21.305199")                # the same time: nothing to read
    e = run(CA, web, tmp_path, "2026-12-29T07:41:00Z")
    assert e["last_run"]["outcome"] == "unchanged" and len(web.calls) == 1
    web = ca_web("2026-12-16T00:55:21.999999")                # a new time, by its fraction alone: read whole
    e = run(CA, web, tmp_path, "2026-12-30T07:41:00Z")
    assert e["last_run"]["outcome"] == "accepted" and len(web.calls) == 2
    assert e["last_good"]["source_updated"] == "2026-12-16T00:55:21.999999Z"
    web = ca_web("2026-12-16T00:55:21.999999")                # and the read after that compares the new form
    assert run(CA, web, tmp_path, "2026-12-31T07:41:00Z")["last_run"]["outcome"] == "unchanged"


def test_a_package_without_the_resource_fails(tmp_path):
    e = run(CA, lambda url, **kw: response(url, b'{"success": true, "result": {"resources": []}}'), tmp_path)
    assert e["failure"]["kind"] == "refused"


# ------------------------------------------------------------------ index, log and archive

def test_the_index_carries_every_sources_last_good_held_and_failure_with_times(tmp_path):
    ia_good(tmp_path)
    run(MT, mt_web(), tmp_path)
    run(CA, lambda url, **kw: response(url, b"x", 500), tmp_path)
    index = json.loads((tmp_path / "index.json").read_text())
    assert sorted(index) == ["ca-ciwqs-cafo", "ia-dnr-afo", "mt-deq-cafo"]
    for sid, e in index.items():
        assert {"last_good", "held", "failure", "last_run", "state"} <= set(e)
        assert e["last_run"]["at"] == "2026-12-22T07:41:00Z"
    assert index["ca-ciwqs-cafo"]["failure"]["at"] == "2026-12-22T07:41:00Z" and index["ca-ciwqs-cafo"]["last_good"] is None
    assert index["ia-dnr-afo"]["dropped"] == {"not for public view": 1, "truck wash": 1,
                                            "rows of one facility id that disagree": 2}
    assert index["ia-dnr-afo"]["withheld_keys"] == ["71955"]


def test_the_log_line_names_counts_and_ids_only(tmp_path):
    e = ia_good(tmp_path)
    line = base.log_line(e)
    assert line.startswith("ia-dnr-afo: accepted; rows read 20 of 20 stated (count check passed), operations 16")
    words = {str(a.get(k)) for a in IA_ROWS for k in ("facName", "LocAddress", "CityName", "countyName")}
    assert not [w for w in words if w and w != "None" and w in line]
    assert "keys withheld (rows disagree) 71955;" in line          # a withheld operation is named by its key only
    assert "requests 2, bytes" in line                     # the count and one page of 2,000


LEFT_OUT = "addresses left out (mail only)"


def with_mail_only(rows, *keys):
    rows = json.loads(json.dumps(rows))
    for r in rows:
        if str(r.get("progid")) in keys:
            r["LocAddress"] = "PO Box 12"
    return rows


def test_each_read_counts_the_addresses_it_left_out_by_operation_id(tmp_path):
    e = ia_good(tmp_path, with_mail_only(IA_ROWS, "66118"))
    assert e["last_run"]["notes"][LEFT_OUT] == 1 and e["notes"][LEFT_OUT] == 1
    assert e["last_run"]["addresses_left_out"] == ["ia-dnr-afo:66118"]
    line = base.log_line(e)
    assert f"notes {LEFT_OUT} 1" in line and f"{LEFT_OUT}: ia-dnr-afo:66118;" in line
    assert "PO Box" not in line and "Box 12" not in line              # the operation's id, never the address
    doc = json.loads((tmp_path / "ia-dnr-afo.json").read_text())
    assert doc["notes"][LEFT_OUT] == 1
    assert "PO Box 12" not in json.dumps(doc)


def test_the_count_is_made_once_at_the_read_never_at_validation_or_a_later_read(tmp_path):
    ia_good(tmp_path, with_mail_only(IA_ROWS, "66118"))
    index, docs = base.load_generation(tmp_path)                     # validation applies the rule, counts nothing
    assert docs["ia-dnr-afo.json"]["notes"][LEFT_OUT] == 1 and index["ia-dnr-afo"]["notes"][LEFT_OUT] == 1
    e = ia_good(tmp_path, with_mail_only(IA_ROWS, "66118"), "2026-12-29T07:41:00Z")
    assert e["last_run"]["notes"][LEFT_OUT] == 1 and e["last_run"]["addresses_left_out"] == ["ia-dnr-afo:66118"]


def test_a_read_that_leaves_no_address_out_says_nothing_of_it(tmp_path):
    e = ia_good(tmp_path)
    assert LEFT_OUT not in e["last_run"]["notes"] and "addresses_left_out" not in e["last_run"]
    assert LEFT_OUT not in base.log_line(e)


def test_the_state_archive_restores_only_operations_state_files(tmp_path):
    root = tmp_path / "root"
    state = root / "data/build/operations"
    ia_good(state)
    archive = tmp_path / "ops.tar.gz"
    assert base.pack(archive, root) == 0
    other = tmp_path / "other"
    assert base.restore(archive, other) == 0
    assert sorted(p.name for p in (other / "data/build/operations").iterdir()) == ["ia-dnr-afo.json", "index.json"]
    bad = tmp_path / "bad.tar.gz"
    with tarfile.open(bad, "w:gz") as t:
        for name in ("data/build/operations/index.json", "data/build/status.json"):
            info = tarfile.TarInfo(name)
            info.size = 2
            t.addfile(info, io.BytesIO(b"{}"))
    third = tmp_path / "third"
    assert base.restore(bad, third) == 1 and not third.exists()


def test_the_two_states_pack_and_restore_apart_each_of_its_own_kind(tmp_path):
    root = tmp_path / "root"
    ia_good(root / "data/build/operations")
    # the record readers' state: a generation of its own beside the lists', in the same form
    records = root / "data/build/operation-records"
    syn_records(records)
    assert base.pack(tmp_path / "ops.tar.gz", root) == 0
    assert base.pack(tmp_path / "rec.tar.gz", root, records=True) == 0
    with tarfile.open(tmp_path / "ops.tar.gz") as t:
        assert sorted(t.getnames()) == ["data/build/operations/ia-dnr-afo.json", "data/build/operations/index.json"]
    with tarfile.open(tmp_path / "rec.tar.gz") as t:
        assert sorted(t.getnames()) == ["data/build/operation-records/index.json",
                                        "data/build/operation-records/us-epa-icis-farm-history.json"]
    other = tmp_path / "other"
    assert base.restore(tmp_path / "rec.tar.gz", other, records=True) == 0
    assert not (other / "data/build/operations").exists()
    assert base.restore(tmp_path / "ops.tar.gz", other) == 0
    assert sorted(p.name for p in (other / "data/build/operation-records").iterdir()) == [
        "index.json", "us-epa-icis-farm-history.json"]
    # each archive is refused as the other kind: nothing restored
    third = tmp_path / "third"
    assert base.restore(tmp_path / "rec.tar.gz", third) == 1 and not third.exists()
    assert base.restore(tmp_path / "ops.tar.gz", third, records=True) == 1 and not third.exists()
    # a record reader's read in the lists' state is never packed as the lists' (the form the earlier code reads)
    mixed = tmp_path / "mixed"
    ia_good(mixed / "data/build/operations")
    syn_records(mixed / "data/build/operations")
    assert base.pack(tmp_path / "mixed.tar.gz", mixed) == 1 and not (tmp_path / "mixed.tar.gz").exists()
    ia_good(mixed / "data/build/operation-records")
    assert base.pack(tmp_path / "mixed.tar.gz", mixed, records=True) == 1


def syn_records(state: Path) -> dict:
    """A record reader's accepted read of one invented record, written by run_records into state."""
    from operations import us_epa_icis_farm_history as H

    class One:
        SOURCE_ID, STATE, VERSION, MAX_REQUESTS, RUN_LIMIT_S = H.SOURCE_ID, "US", H.VERSION, 5, None

        @staticmethod
        def probe(ctx):
            return {}

        @staticmethod
        def plan(last, probed, whole):
            return ("example",)

        @staticmethod
        def read(ctx, probed, last, archives):
            rec = {"record_id": f"{H.SOURCE_ID}:inspection-KSG990001-1", "source_id": H.SOURCE_ID, "state": "KS",
                   "number": "KSG990001", "kind": "inspection", "retrieved_at": ctx.read_at}
            return {"records": [rec], "rows_read": 1, "archives": {"example": {"read_at": ctx.read_at}}}
    c = base.Context(source_id=H.SOURCE_ID, read_at="2026-12-22T07:41:00Z", meter=base.Meter(5), sleep=lambda s: None)
    e = base.run_records(One, c, state)
    assert e["failure"] is None
    return e


def test_the_run_command_reads_every_reader_and_exits_one_on_a_failure(tmp_path, capsys):
    lists, records = tmp_path / "operations", tmp_path / "operation-records"
    rc = base.run(None, lists, get=lambda url, **kw: response(url, b"x", 403), sleep=lambda s: None)
    out = capsys.readouterr().out
    # the record readers first, then every list reader but the Kansas Register (read on the Mac's runner only:
    # skipped here with its line)
    assert rc == 1 and out.count("failure refused") == len(base.READERS) - 1 + len(base.RECORD_READERS) == 42
    assert out.count("read on the Mac's runner and delivered through R2 (not read here)") == 1
    read = [line for line in out.splitlines() if "read on the Mac's runner" not in line]
    assert [line.split(":", 1)[0] for line in read[:4]] == [
        "us-epa-icis-farm-history", "ca-swrcb-enforcement-animal-history", "md-mde-afo-inspections",
        "md-mde-afo-enforcement"]
    assert all(": failed; " in line for line in read[:4])
    # the lists' state and the record readers' own state beside it, each holding its own sources only
    assert base.records_dir_beside(lists) == records and base.RECORDS_STATE_DIR == base.STATE_DIR.parent / \
        "operation-records"
    assert set(json.loads((lists / "index.json").read_text())) == {
        m.SOURCE_ID for m in (base.load(n) for n in base.READERS) if base.read_on(m) is None}
    assert set(json.loads((records / "index.json").read_text())) == base.RECORD_SOURCES
    assert base.run("mt-deq-cafo", lists, get=mt_web(), sleep=lambda s: None) == 0


def fake_runs(monkeypatch):
    """run_source and run_records recording the readers started, the state folder and the context each was given."""
    started = []

    def fake(mod, c, state_dir):
        started.append((mod.SOURCE_ID, Path(state_dir), c))
        return {"source_id": mod.SOURCE_ID, "failure": None, "last_run": {"outcome": "unchanged", "requests": 0,
                                                                          "bytes": 0}}
    monkeypatch.setattr(base, "run_source", fake)
    monkeypatch.setattr(base, "run_records", fake)
    monkeypatch.setattr(base, "log_line", lambda e: f"{e['source_id']}: unchanged")
    monkeypatch.setattr(base, "records_log_line", lambda e: f"{e['source_id']}: unchanged")
    return started


def test_no_reader_starts_after_the_jobs_deadline_and_each_is_named_with_fixed_words(tmp_path, monkeypatch, capsys):
    started = fake_runs(monkeypatch)
    order = [m.SOURCE_ID for m in (base.load(n) for n in (*base.RECORD_READERS, *base.READERS))
             if base.read_on(m) is None]          # a reader read on the Mac's runner is skipped with its own line
    clock = iter(range(0, 10_000, 100))             # each reader starts 100 seconds after the one before
    rc = base.run(None, tmp_path / "operations", deadline=1_000, wall=lambda: next(clock))
    lines = [x for x in capsys.readouterr().out.splitlines() if "read on the Mac's runner" not in x]
    assert [s for s, _d, _c in started] == order[:10]
    assert lines[10:] == [f"{sid}: {base.NOT_STARTED}" for sid in order[10:]]
    assert base.NOT_STARTED == "not started: the job's deadline passed"
    assert rc == 1                                   # a reader not started fails the run, as a failed read does
    assert not (tmp_path / "operations").exists()    # nothing written for the readers not started
    # with no deadline every reader starts, and the record readers' state is beside the lists'
    started.clear()
    assert base.run(None, tmp_path / "operations") == 0 and [s for s, _d, _c in started] == order
    assert {d for s, d, _c in started if s in base.RECORD_SOURCES} == {tmp_path / "operation-records"}
    assert {d for s, d, _c in started if s not in base.RECORD_SOURCES} == {tmp_path / "operations"}


def test_a_reader_that_starts_before_the_deadline_asks_no_request_after_it(tmp_path, monkeypatch):
    started = fake_runs(monkeypatch)
    slept = []
    base.run("us-epa-icis-farm-history", tmp_path / "operations", sleep=slept.append, deadline=1_030, wall=lambda: 1_000,
             clock=lambda: 0.0)
    (_sid, _d, c), = started
    c.sleep(1)                                       # a pause that ends before the deadline is taken
    with pytest.raises(base.ReadError) as err:
        c.sleep(31)                                  # one that would end after it is refused: no request follows
    assert err.value.kind == "budget" and slept == [1]


def test_the_run_command_takes_the_jobs_deadline(monkeypatch):
    seen = {}
    monkeypatch.setattr(base, "run", lambda only=None, **kw: seen.update(only=only, **kw) or 0)
    assert base.main(["run", "--source", "ia-dnr-afo", "--deadline", "1767000000"]) == 0
    assert seen["only"] == "ia-dnr-afo" and seen["deadline"] == 1767000000.0 and seen["mac"] is False
    assert base.main(["run", "--deadline", ""]) == 0 and seen["deadline"] is None and seen["only"] is None
    assert base.main(["run"]) == 0 and seen["deadline"] is None


# ------------------------------------------------------------------ the weekly workflow

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "operations.yml"


def workflow() -> dict:
    import yaml
    d = yaml.safe_load(WORKFLOW.read_text())
    d["on"] = d.pop(True, d.get("on"))
    return d


def test_the_workflow_runs_weekly_and_by_hand_with_one_optional_source():
    d = workflow()
    assert d["on"]["schedule"] == [{"cron": "41 7 * * 2"}]
    assert d["on"]["workflow_dispatch"]["inputs"]["source"]["required"] is False
    assert d["concurrency"] == {"group": "operations", "cancel-in-progress": False}
    assert d["permissions"] == {"contents": "read"}


def test_the_read_step_reads_the_source_given_by_hand_or_every_source():
    # one schedule, the weekly one (Pennsylvania's daily read ended when its report was read): the input alone
    steps = workflow()["jobs"]["operations"]["steps"]
    env = [s["env"]["OPS_SOURCE"] for s in steps if "OPS_SOURCE" in (s.get("env") or {})]
    assert env == ["${{ github.event.inputs.source }}"]


def test_the_workflows_source_input_names_every_registered_reader():
    # every reader GitHub's runner reads; a reader read on the Mac's runner (READ_ON) is named nowhere in it
    import importlib
    text = workflow()["on"]["workflow_dispatch"]["inputs"]["source"]["description"]
    for name in (*base.READERS, *base.RECORD_READERS):
        mod = importlib.import_module(f"operations.{name}")
        assert (mod.SOURCE_ID in text) is (base.read_on(mod) is None)
    assert "pa_dep_cafo" in base.READERS and base.mac_source_ids() == {"ks-sos-register-kdhe-livestock"}


def test_the_workflow_writes_only_its_own_r2_object_and_gives_secrets_to_steps():
    d, text = workflow(), WORKFLOW.read_text()
    import re
    assert re.findall(r"r2 object put (\S+)", text) == ["dirtywaterwatch-data/state/operations.tar.gz",
                                                        "dirtywaterwatch-data/state/operation-records.tar.gz"]
    job = d["jobs"]["operations"]
    runs = "\n".join(st.get("run") or "" for st in job["steps"])
    assert "state/build.tar.gz" not in runs and "current/" not in runs
    assert not any("secrets." in str(v) for v in (job.get("env") or {}).values())
    read = next(s for s in job["steps"] if s.get("name") == "Read the lists")
    assert read["env"]["AWS_ACCESS_KEY_ID"] == "" and "CLOUDFLARE_API_TOKEN" not in read["env"]
    assert "set -o pipefail" in read["run"] and "2>&1" in read["run"] and "| python3 -I scripts/log_redact.py" in read["run"]
    assert "operations.base run" in read["run"] and "proxy_run.py" in read["run"]


def test_the_workflow_restores_and_saves_the_lists_and_the_record_readers_state_apart():
    steps = workflow()["jobs"]["operations"]["steps"]
    names = [s.get("name", "") for s in steps]
    rl = names.index("Restore the operations state (R2 state/operations.tar.gz)")
    rr = names.index("Restore the operation records state (R2 state/operation-records.tar.gz)")
    read = names.index("Read the lists")
    sl = names.index("Save the operations state to R2 (state/operations.tar.gz)")
    sr = names.index("Save the operation records state to R2 (state/operation-records.tar.gz)")
    assert rl < rr < read < sl < sr
    restore = steps[rr]["run"]
    assert "state_paths.py fetch state/operation-records.tar.gz operation-records.tar.gz" in restore
    assert "-m operations.base restore --records ../operation-records.tar.gz" in restore
    # absent: the first run, never a failure; there but not fetched or not restorable: nothing read or saved
    assert 'elif [ "$rc" = 3 ]; then\n  echo "no operation records state yet' in restore.replace("    ", "")
    assert restore.count("exit 1") == 2
    save = steps[sr]["run"]
    assert "-m operations.base pack --records ../operation-records.tar.gz" in save
    assert "check-size operation-records.tar.gz" in save
    assert "[ ! -s data/build/operation-records/index.json ]" in save
    assert steps[sr]["if"] == steps[sl]["if"]
    # the lists' steps are as they were: the lists' archive alone, without the flag
    assert "-m operations.base restore ../operations.tar.gz" in steps[rl]["run"]
    assert "-m operations.base pack ../operations.tar.gz" in steps[sl]["run"]


def test_the_workflow_gives_the_run_the_jobs_deadline_fifty_minutes_in():
    d = workflow()
    job = d["jobs"]["operations"]
    first = job["steps"][0]
    assert first["name"].startswith("Job clock") and "OPS_DEADLINE=$(( $(date +%s) + 50 * 60 ))" in first["run"]
    assert '>> "$GITHUB_ENV"' in first["run"] and job["timeout-minutes"] == 60
    read = next(s for s in job["steps"] if s.get("name") == "Read the lists")
    assert 'operations.base run --source "$OPS_SOURCE" --deadline "$OPS_DEADLINE"' in read["run"]


def test_every_run_block_of_the_workflow_parses_as_shell(tmp_path):
    import shutil
    import subprocess
    if not shutil.which("bash"):
        pytest.skip("needs bash")
    for i, st in enumerate(workflow()["jobs"]["operations"]["steps"]):
        if "run" in st:
            f = tmp_path / f"step{i}.sh"
            f.write_text(st["run"])
            assert subprocess.run(["bash", "-n", str(f)], capture_output=True).returncode == 0, st.get("name")



# ------------------------------------------------------------------ state that cannot be read whole

class Synthetic:
    """A reader of n invented operations (keys k0000...), for the state tests."""
    SOURCE_ID, STATE, VERSION = "ia-test-ops", "IA", 1

    def __init__(self, n):
        self.n = n

    def probe(self, ctx):
        return {}

    def read(self, ctx, probed):
        from operations.schema import operation
        recs = [operation(self.SOURCE_ID, f"k{i:04d}", "IA", name_as_written=f"Example Farm {i}", lat=42.0, lon=-93.0,
                          point_basis="site", status_as_written="Active", read_at=ctx.read_at,
                          norm={"family": "swine", "status": "in_force", "class_as_listed": None})
                for i in range(self.n)]
        return base.ReadResult(records=recs, stated_count=self.n, rows_read=self.n)


def syn(n, state, at="2026-12-22T07:41:00Z"):
    c = base.Context(source_id=Synthetic.SOURCE_ID, read_at=at, meter=base.Meter(), sleep=lambda s: None)
    return base.run_source(Synthetic(n), c, state)


def snapshot(state: Path) -> dict:
    return {p.name: p.read_bytes() for p in state.iterdir()} if state.exists() else {}


def test_a_state_file_cut_short_stops_the_source_and_saves_nothing(tmp_path):
    state = tmp_path / "ops"
    assert syn(100, state)["last_good"]["count"] == 100
    f = state / "ia-test-ops.json"
    f.write_bytes(f.read_bytes()[: len(f.read_bytes()) // 2])
    before = snapshot(state)
    e = syn(10, state, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "state_unreadable" and e["saved"] is False
    assert snapshot(state) == before                        # neither accepted nor held: nothing written


@pytest.mark.parametrize("damage", ["index_count", "index_missing_file", "file_without_index", "stray_file",
                                    "operation_bad", "empty_operations", "index_not_json"])
def test_state_that_disagrees_with_its_index_stops_the_source(tmp_path, damage):
    state = tmp_path / "ops"
    syn(20, state)
    index = json.loads((state / "index.json").read_text())
    doc = json.loads((state / "ia-test-ops.json").read_text())
    if damage == "index_count":
        index["ia-test-ops"]["last_good"]["count"] = 21
    elif damage == "index_missing_file":
        (state / "ia-test-ops.json").unlink()
    elif damage == "file_without_index":
        (state / "index.json").unlink()
    elif damage == "stray_file":
        (state / "mt-other-list.json").write_text(json.dumps(doc))
    elif damage == "operation_bad":
        doc["operations"][0]["lat"] = None
    elif damage == "empty_operations":
        doc["operations"], doc["count"] = [], 0
        index["ia-test-ops"]["last_good"]["count"] = 0
    if damage not in ("index_missing_file", "file_without_index", "stray_file", "index_not_json"):
        (state / "ia-test-ops.json").write_text(json.dumps(doc))
        (state / "index.json").write_text(json.dumps(index))
    if damage == "index_not_json":
        (state / "index.json").write_text('{"ia-test-ops": ')
    before = snapshot(state)
    e = syn(20, state, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "state_unreadable" and snapshot(state) == before


def test_no_state_is_only_a_source_the_index_never_held(tmp_path):
    state = tmp_path / "ops"
    assert syn(5, state)["last_run"]["outcome"] == "accepted"          # no directory at all
    e = run(MT, mt_web(), state)                                         # a new source beside it
    assert e["last_run"]["outcome"] == "accepted" and e["saved"] is True


# ------------------------------------------------------------------ a generation written whole or not at all

def test_a_write_that_fails_part_way_leaves_the_old_generation_and_index(tmp_path, monkeypatch):
    state = tmp_path / "ops"
    syn(20, state)
    before = snapshot(state)
    calls = {"n": 0}
    real = base._write

    def flaky(path, obj):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("disk full")
        real(path, obj)
    monkeypatch.setattr(base, "_write", flaky)
    e = syn(19, state, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "state_write" and e["saved"] is False and "disk" not in e["failure"]["text"]
    assert snapshot(state) == before and not (tmp_path / "ops.next").exists()


def test_a_swap_that_fails_puts_the_old_generation_back(tmp_path, monkeypatch):
    state = tmp_path / "ops"
    syn(20, state)
    before = snapshot(state)
    real = base.os.replace

    def refuse(src, dst):
        if str(src).endswith(".next"):
            raise OSError("busy")
        real(src, dst)
    monkeypatch.setattr(base.os, "replace", refuse)
    e = syn(25, state, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "state_write" and snapshot(state) == before


def test_pack_refuses_a_state_that_is_not_a_whole_generation(tmp_path):
    root = tmp_path / "root"
    state = root / "data/build/operations"
    syn(20, state)
    assert base.pack(tmp_path / "a.tar.gz", root) == 0
    (state / "ia-test-ops.json").write_text("{")
    assert base.pack(tmp_path / "b.tar.gz", root) == 1 and not (tmp_path / "b.tar.gz").exists()
    assert base.pack(tmp_path / "c.tar.gz", tmp_path / "nothing") == 1


def make_archive(path: Path, members: dict) -> Path:
    with tarfile.open(path, "w:gz") as t:
        for name, data in members.items():
            info = tarfile.TarInfo(f"data/build/operations/{name}")
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return path


@pytest.mark.parametrize("members", [
    {},                                                                  # an empty archive
    {"index.json": b'{"ia-test-ops": '},                                 # a malformed member
    {"index.json": b"{}", "ia-test-ops.json": b"[]"},                     # a file the index does not hold
    {"index.json": json.dumps({"ia-test-ops": {"source_id": "ia-test-ops", "last_good": {"count": 1, "read_at": "x"},
                                                "held": None}}).encode()},   # an index naming a missing file
])
def test_restore_refuses_an_archive_that_is_not_a_whole_generation(tmp_path, members):
    archive = make_archive(tmp_path / "x.tar.gz", members)
    assert base.restore(archive, tmp_path / "root") == 1
    assert not (tmp_path / "root" / "data/build/operations").exists()


def test_restore_replaces_a_generation_whole(tmp_path):
    src_root, dst_root = tmp_path / "src", tmp_path / "dst"
    syn(20, src_root / "data/build/operations")
    syn(7, dst_root / "data/build/operations")
    assert base.pack(tmp_path / "a.tar.gz", src_root) == 0
    assert base.restore(tmp_path / "a.tar.gz", dst_root) == 0
    assert snapshot(dst_root / "data/build/operations") == snapshot(src_root / "data/build/operations")


# ------------------------------------------------------------------ an answer's text never reaches the failure

def test_a_source_controlled_number_is_checked_and_its_text_never_stored(tmp_path):
    web = Layer(MT_ROWS, order="objectid", layer={**MT_LAYER, "maxRecordCount": "Example Contact at 123 Example Road"})
    e = run(MT, web, tmp_path)
    assert e["failure"]["kind"] == "malformed" and "Example" not in json.dumps(e)
    assert "Example" not in (tmp_path / "index.json").read_text()


def test_an_unexpected_error_is_a_fixed_category(tmp_path):
    class Broken(Synthetic):
        def read(self, ctx, probed):
            raise ValueError("Example Contact, 515-555-0101, 1 Example Road")
    c = base.Context(source_id=Synthetic.SOURCE_ID, read_at="2026-12-22T07:41:00Z", meter=base.Meter())
    e = base.run_source(Broken(1), c, tmp_path)
    line = Broken.read.__code__.co_firstlineno + 1
    assert e["failure"] == {"at": "2026-12-22T07:41:00Z", "kind": "error",
                            "text": "the reader stopped on an unexpected error",
                            "raised": f"ValueError at test_operations_base.py:{line}"}


def _raise_in(name: str, error):
    """A function whose code lies in `name` (a file name only) and raises `error`."""
    scope = {"error": error}
    exec(compile(f"def f():\n    raise error\n", name, "exec"), scope)
    return scope["f"]


def test_the_catch_all_names_the_class_and_the_innermost_place_in_the_pipelines_own_code(tmp_path):
    """The line names the class and the innermost frame under pipeline/ (never a library's frame, never a full path,
    never the message); the saved failure keeps the same words, and the fixed kind is unchanged."""
    import json as json_lib
    ours = str(base.PIPELINE_DIR / "operations" / "example_reader.py")
    library = str(base.PIPELINE_DIR / ".venv" / "lib" / "site-packages" / "example_library.py")
    deep = _raise_in(library, KeyError("Example Contact, 1 Example Road"))
    outer = {}
    exec(compile("def g(deep):\n    x = 'Example Secret'\n    deep()\n", ours, "exec"), outer)

    class Broken(Synthetic):
        def read(self, ctx, probed):
            outer["g"](deep)
    c = base.Context(source_id=Synthetic.SOURCE_ID, read_at="2026-12-22T07:41:00Z", meter=base.Meter())
    e = base.run_source(Broken(1), c, tmp_path)
    assert e["failure"]["kind"] == "error" and e["failure"]["raised"] == "KeyError at example_reader.py:3"
    line = base.log_line(e)
    assert "; failure error (KeyError at example_reader.py:3); " in line
    for text in ("Example", "Secret", "site-packages", "example_library", str(base.PIPELINE_DIR), "x ="):
        assert text not in line and text not in e["failure"]["raised"]
    saved = json_lib.loads((tmp_path / "index.json").read_text())["ia-test-ops"]["failure"]
    assert saved["raised"] == "KeyError at example_reader.py:3" and "Example" not in json_lib.dumps(saved)


def test_a_class_name_that_is_not_a_short_identifier_is_unnamed_and_a_frame_outside_is_never_the_place():
    long = type("E" * 61, (Exception,), {})
    odd = type("Bad-Name", (Exception,), {})
    outside = _raise_in("/elsewhere/example_reader.py", long())
    with pytest.raises(Exception) as err:
        outside()
    # the name too long; the innermost frame is outside pipeline/, so the place is the test's own call
    assert re.fullmatch(r"unnamed at test_operations_base\.py:\d+", base.raised_at(err.value))
    with pytest.raises(Exception) as err:
        _raise_in(str(base.PIPELINE_DIR / "example.py"), odd())()
    assert base.raised_at(err.value) == "unnamed at example.py:2"
    assert base.raised_at(KeyError("x")) == "KeyError"      # never raised: no traceback, the class alone


def test_the_transports_own_fault_names_its_class_and_place_on_the_line(tmp_path):
    web = Flaky(ValueError("something inside the transport at Example Road"))
    e = run(IA, web, tmp_path)
    assert e["failure"]["kind"] == "transport"
    raised = e["failure"]["raised"]
    assert raised.startswith("ValueError at ") and re.fullmatch(r"ValueError at [a-z_]+\.py:\d+", raised)
    assert f"; failure transport ({raised}); " in base.log_line(e) and "Example" not in base.log_line(e)


@pytest.mark.parametrize("first", [requests.ConnectTimeout("Example"), 404,
                                   http_fallback.BotCheck("bot check at x.example.gov")])
def test_a_fixed_failure_keeps_its_line_and_names_nothing_more(tmp_path, first):
    e = run(IA, Flaky(first, times=2), tmp_path)
    assert "raised" not in e["failure"] and re.search(r"; failure [a-z_]+; ", base.log_line(e))


def test_a_saved_raised_value_out_of_form_is_never_printed():
    e = {"source_id": "ia-dnr-afo", "last_good": None, "held": None,
         "failure": {"at": "x", "kind": "error", "raised": "KeyError at /srv/example/pipeline/x.py:3"},
         "last_run": {"outcome": "failed", "requests": 1, "bytes": 0}}
    assert "; failure error; " in base.log_line(e) and "/home" not in base.log_line(e)


def test_a_telephone_number_never_reaches_the_state(tmp_path):
    rows = [dict(a, facName="Example Farm (515)555-0101") if a["progid"] == "66118" else a for a in IA_ROWS]
    e = run(IA, Layer(rows), tmp_path)
    assert e["failure"]["kind"] == "record_check"
    assert "555" not in "".join(p.read_text() for p in tmp_path.iterdir())


def test_the_last_report_step_holds_no_storage_keys():
    job = workflow()["jobs"]["operations"]
    last = job["steps"][-1]
    assert last["env"] == {"AWS_ACCESS_KEY_ID": "", "AWS_SECRET_ACCESS_KEY": ""}
    storage = [st for st in job["steps"] if "wrangler r2" in (st.get("run") or "") or "state_paths.py fetch" in (st.get("run") or "")]
    assert storage and all({"CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"} <= set(st["env"]) for st in storage)


# ------------------------------------------------------------------ last fixes on the state and the archive

def test_an_interrupted_swap_is_recovered_before_any_other_swap(tmp_path, monkeypatch):
    root = tmp_path / "root"
    state = root / "data/build/operations"
    syn(20, state)
    before = snapshot(state)
    base.os.replace(state, state.with_name("operations.old"))          # interrupted just after the first rename
    other = tmp_path / "other"
    syn(5, other / "data/build/operations")
    assert base.pack(tmp_path / "a.tar.gz", other) == 0
    real = base.os.replace

    def refuse(src, dst):
        if str(src).endswith(".next"):
            raise OSError("busy")
        real(src, dst)
    monkeypatch.setattr(base.os, "replace", refuse)
    assert base.restore(tmp_path / "a.tar.gz", root) == 1                # its own swap fails
    monkeypatch.setattr(base.os, "replace", real)
    assert snapshot(state) == before                                   # the old generation survives, whole
    assert syn(5, state, "2026-12-29T07:41:00Z")["last_run"]["outcome"] == "held"


def test_a_whole_new_generation_left_beside_a_missing_state_wins(tmp_path):
    state = tmp_path / "ops"
    syn(20, state)
    syn(21, state, "2026-12-29T07:41:00Z")
    after = snapshot(state)
    base.os.replace(state, state.with_name("ops.next"))
    assert syn(21, state, "2027-01-05T07:41:00Z")["last_run"]["outcome"] == "accepted"
    assert json.loads((state / "index.json").read_text())["ia-test-ops"]["last_good"]["read_at"] == "2027-01-05T07:41:00Z"
    assert after and not state.with_name("ops.next").exists()


def test_a_half_written_generation_beside_a_missing_state_is_refused(tmp_path):
    state = tmp_path / "ops"
    syn(20, state)
    base.os.replace(state, state.with_name("ops.next"))
    (state.with_name("ops.next") / "index.json").write_text("{")
    e = syn(5, state)
    assert e["failure"]["kind"] == "state_unreadable" and not state.exists()


@pytest.mark.parametrize("members", [{"index.json": b"{}"}, {"index.json": json.dumps({"ia-test-ops": {
    "source_id": "ia-test-ops", "state": "IA", "last_good": None, "held": None, "failure": {"kind": "request"},
    "last_run": {"at": "2026-12-22T07:41:00Z", "outcome": "failed"}}}).encode()}])
def test_an_archive_with_no_source_is_refused_and_the_state_kept(tmp_path, members):
    root = tmp_path / "root"
    syn(20, root / "data/build/operations")
    before = snapshot(root / "data/build/operations")
    assert base.restore(make_archive(tmp_path / "x.tar.gz", members), root) == 1
    assert snapshot(root / "data/build/operations") == before


def test_an_archive_cut_short_is_refused(tmp_path):
    src = tmp_path / "src"
    syn(20, src / "data/build/operations")
    assert base.pack(tmp_path / "a.tar.gz", src) == 0
    data = (tmp_path / "a.tar.gz").read_bytes()
    (tmp_path / "cut.tar.gz").write_bytes(data[:-8])
    assert base.restore(tmp_path / "cut.tar.gz", tmp_path / "dst") == 1
    assert not (tmp_path / "dst/data/build/operations").exists()


@pytest.mark.parametrize("damage", ["only_source_id", "rows_read", "source_updated", "stated_count", "extra_key"])
def test_an_incomplete_or_disagreeing_index_entry_is_unreadable_state(tmp_path, damage):
    state = tmp_path / "ops"
    syn(20, state)
    index = json.loads((state / "index.json").read_text())
    e = index["ia-test-ops"]
    if damage == "only_source_id":
        index["ia-test-ops"] = {"source_id": "ia-test-ops"}
    elif damage == "extra_key":
        e["last_good"]["note"] = "x"
    else:
        e["last_good"][damage] = 999 if damage != "source_updated" else "2020-01-01T00:00:00Z"
    (state / "index.json").write_text(json.dumps(index))
    before = snapshot(state)
    out = syn(20, state, "2026-12-29T07:41:00Z")
    assert out["failure"]["kind"] == "state_unreadable" and snapshot(state) == before


def test_a_state_folder_that_cannot_be_read_is_unreadable_state(tmp_path):
    import os
    state = tmp_path / "ops"
    syn(20, state)
    os.chmod(state, 0)
    try:
        e = syn(20, state, "2026-12-29T07:41:00Z")
    finally:
        os.chmod(state, 0o755)
    assert e["failure"]["kind"] == "state_unreadable"


def test_a_column_declared_with_another_type_fails_even_when_null_in_every_row(tmp_path):
    fields = [dict(f, type="esriFieldTypeInteger") if f["name"] == "siccode" else f for f in MT_LAYER["fields"]]
    rows = [dict(a, siccode=None) for a in MT_ROWS]
    e = run(MT, Layer(rows, order="objectid", layer={**MT_LAYER, "editingInfo": {"lastEditDate": 1}}, fields=fields),
            tmp_path)
    assert e["failure"]["kind"] == "columns"
    e = run(IA, Layer(IA_ROWS, fields=[f for f in IA_FIELDS if f["name"] != "Swine"]), tmp_path)
    assert e["failure"]["kind"] == "columns"


def test_after_a_failed_write_the_entry_and_log_report_the_kept_generation(tmp_path, monkeypatch):
    state = tmp_path / "ops"
    syn(20, state)
    real = base._write
    monkeypatch.setattr(base, "_write", lambda path, obj: (_ for _ in ()).throw(OSError("full"))
                        if path.name == "ia-test-ops.json" else real(path, obj))
    e = syn(25, state, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "state_write" and e["last_good"]["count"] == 20
    assert "last good 20 read 2026-12-22T07:41:00Z" in base.log_line(e) and "state not saved" in base.log_line(e)


# ------------------------------------------------------------------ whole reads and change probes are two times

def test_an_unchanged_probe_is_kept_apart_from_the_last_whole_read(tmp_path):
    e = run(MT, mt_web(), tmp_path)
    assert (e["read_at"], e["probed_at"]) == ("2026-12-22T07:41:00Z", None)
    e = run(MT, mt_web(), tmp_path, "2026-12-29T07:41:00Z")
    assert e["last_run"]["outcome"] == "unchanged"
    assert (e["read_at"], e["probed_at"]) == ("2026-12-22T07:41:00Z", "2026-12-29T07:41:00Z")
    index = json.loads((tmp_path / "index.json").read_text())["mt-deq-cafo"]
    assert (index["read_at"], index["probed_at"]) == ("2026-12-22T07:41:00Z", "2026-12-29T07:41:00Z")


@pytest.mark.parametrize("at,outcome", [("2027-01-18T07:41:00Z", "unchanged"),      # 27 days after the whole read
                                        ("2027-01-19T07:41:00Z", "accepted"),       # 28 days: read whole
                                        ("2027-03-01T07:41:00Z", "accepted")])
def test_a_whole_read_is_made_at_least_every_28_days_whatever_the_probe_says(tmp_path, at, outcome):
    run(MT, mt_web(), tmp_path)
    web = mt_web()
    e = run(MT, web, tmp_path, at)
    assert e["last_run"]["outcome"] == outcome
    assert e["read_at"] == (at if outcome == "accepted" else "2026-12-22T07:41:00Z")
    assert len(web.calls) == (1 if outcome == "unchanged" else 3)


def test_every_failure_kind_the_readers_raise_is_in_the_fixed_list():
    import re
    text = "".join(p.read_text() for p in (Path(base.__file__).parent).glob("*.py"))
    raised = set(re.findall(r'(?:ReadError|StateError)\("([a-z_]+)"', text)) | {"unknown_word", "error"}
    assert raised <= set(base.FAILURE_KINDS)
    assert all(re.fullmatch(r"[a-z_]+", k) for k in base.FAILURE_KINDS)


def test_a_last_whole_read_dated_after_the_runs_clock_forces_a_whole_read(tmp_path):
    run(MT, mt_web(), tmp_path, "2027-02-01T07:41:00Z")
    web = mt_web()
    e = run(MT, web, tmp_path, "2026-12-29T07:41:00Z")               # the clock moved back: a negative age
    assert e["last_run"]["outcome"] == "accepted" and len(web.calls) == 3


# ------------------------------------------------------------------ a saved read the record check now refuses

def test_a_saved_iowa_read_holding_an_e_mail_is_set_aside_and_the_other_sources_untouched(tmp_path):
    state = tmp_path / "root/data/build/operations"
    ia_good(state)
    run(MT, mt_web(), state)
    doc = json.loads((state / "ia-dnr-afo.json").read_text())
    doc["operations"][0]["name_as_written"] = "Example Farm owner@example.org"   # kept under an older check
    (state / "ia-dnr-afo.json").write_text(json.dumps(doc))
    mt_before = (state / "mt-deq-cafo.json").read_bytes()
    mt_entry = json.loads((state / "index.json").read_text())["mt-deq-cafo"]
    # pack keeps no refused read; the run that meets it first sets it aside and goes on
    assert base.pack(tmp_path / "a.tar.gz", tmp_path / "root") == 1
    e = run(MT, mt_web(1797908689786 + 1000), state, "2026-12-29T07:41:00Z")
    assert e["failure"] is None and e["set_aside_now"] == {"ia-dnr-afo": 16}
    line = base.log_line(e)
    assert "saved read set aside (record check): ia-dnr-afo 16 operations" in line and "example.org" not in line
    index = json.loads((state / "index.json").read_text())
    assert index["ia-dnr-afo"]["last_good"] is None and index["ia-dnr-afo"]["set_aside"] == {"count": 16}
    assert not (state / "ia-dnr-afo.json").exists()
    assert "example.org" not in "".join(p.read_text() for p in state.iterdir())
    # Iowa is read whole on its next run, as if it had no last good read
    e = ia_good(state, at="2026-12-29T08:41:00Z")
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted" and "set_aside_now" not in e
    index = json.loads((state / "index.json").read_text())
    assert "set_aside" not in index["ia-dnr-afo"] and index["ia-dnr-afo"]["last_good"]["count"] == 16
    assert index["mt-deq-cafo"]["last_good"]["read_at"] == "2026-12-29T07:41:00Z"


def test_a_refused_saved_read_in_an_archive_is_restored_set_aside(tmp_path):
    root = tmp_path / "root"
    state = root / "data/build/operations"
    ia_good(state)
    run(MT, mt_web(), state)
    assert base.pack(tmp_path / "a.tar.gz", root) == 0
    # the archive as an older check kept it: Iowa's first record holds an e-mail address
    raw = io.BytesIO()
    with tarfile.open(tmp_path / "a.tar.gz", "r:gz") as src, tarfile.open(fileobj=raw, mode="w:gz") as dst:
        for m in src.getmembers():
            data = src.extractfile(m).read() if m.isfile() else None
            if m.name.endswith("ia-dnr-afo.json"):
                doc = json.loads(data)
                doc["operations"][0]["name_as_written"] = "Example Farm owner@example.org"
                data = json.dumps(doc).encode()
                m.size = len(data)
            dst.addfile(m, io.BytesIO(data) if data is not None else None)
    (tmp_path / "b.tar.gz").write_bytes(raw.getvalue())
    dst_root = tmp_path / "dst"
    assert base.restore(tmp_path / "b.tar.gz", dst_root) == 0
    got = dst_root / "data/build/operations"
    index = json.loads((got / "index.json").read_text())
    assert index["ia-dnr-afo"]["set_aside"] == {"count": 16} and not (got / "ia-dnr-afo.json").exists()
    assert (got / "mt-deq-cafo.json").read_bytes() == (state / "mt-deq-cafo.json").read_bytes()
    assert "example.org" not in "".join(p.read_text() for p in got.iterdir())


# ------------------------------------------------------------------ a read saved before a rule on addresses was added

@pytest.mark.parametrize("field, value", [("address_as_written", "Address Unknown"), ("address_as_written", "R#2 Box 5"),
                                          ("address_as_written", "P.O. Box 12"), ("town_as_written", "TBD")])
@pytest.mark.parametrize("held", [False, True])
def test_a_read_saved_before_an_address_rule_still_loads_and_keeps_its_ids_and_count(tmp_path, field, value, held):
    state = tmp_path / "root/data/build/operations"
    ia_good(state)
    run(MT, mt_web(), state)
    name = "ia-dnr-afo.json"
    doc = json.loads((state / name).read_text())
    ids = [r["operation_id"] for r in doc["operations"]]
    doc["operations"][0][field] = value                      # as a read kept under the older rules holds it
    if field == "address_as_written":
        doc["operations"][0]["address_basis"] = "location"
    (state / name).write_text(json.dumps(doc))
    if held:                                                 # the same read also waiting as a held one
        index = json.loads((state / "index.json").read_text())
        index["ia-dnr-afo"]["held"] = {"read_at": doc["read_at"], "count": doc["count"]}
        (state / "index.json").write_text(json.dumps(index))
        (state / "ia-dnr-afo.held.json").write_text(json.dumps(doc))
    # the state loads whole: nothing is set aside, another source runs, and the archive packs
    e = run(MT, mt_web(1797908689786 + 1000), state, "2026-12-29T07:41:00Z")
    assert e["failure"] is None and not e.get("set_aside_now")
    assert base.pack(tmp_path / "a.tar.gz", tmp_path / "root") == 0
    index, docs = base._read_generation(state)
    kept = docs[name]
    assert [r["operation_id"] for r in kept["operations"]] == ids and kept["count"] == len(ids)
    first = kept["operations"][0]
    assert first[field] is None and (field != "address_as_written" or first["address_basis"] is None)


# ------------------------------------------------------------------ a read saved before a state's box changed

def test_a_read_saved_before_a_box_change_loads_with_the_mark_set_from_the_present_box(tmp_path):
    state = tmp_path / "root/data/build/operations"
    ia_good(state)
    run(MT, mt_web(), state)
    name = "ia-dnr-afo.json"
    doc = json.loads((state / name).read_text())
    ids = [r["operation_id"] for r in doc["operations"]]
    marked = [r for r in doc["operations"] if r.get("lat") is not None]
    outside, inside = marked[0], marked[1]
    outside["lat"], outside["lon"] = 44.5, -93.0         # north of today's box, saved without the mark
    outside.pop("point_outside_box", None)
    inside["lat"], inside["lon"] = 42.0, -93.0           # inside today's box, saved with the mark
    inside["point_outside_box"] = True
    (state / name).write_text(json.dumps(doc))
    index = json.loads((state / "index.json").read_text())
    index["ia-dnr-afo"]["held"] = {"read_at": doc["read_at"], "count": doc["count"]}
    (state / "index.json").write_text(json.dumps(index))
    (state / "ia-dnr-afo.held.json").write_text(json.dumps(doc))
    e = run(MT, mt_web(1797908689786 + 1000), state, "2026-12-29T07:41:00Z")
    assert e["failure"] is None and not e.get("set_aside_now")
    assert base.pack(tmp_path / "a.tar.gz", tmp_path / "root") == 0
    index, docs = base.load_generation(state)
    assert "set_aside" not in index["ia-dnr-afo"]
    for kept in (docs[name], docs["ia-dnr-afo.held.json"]):
        assert [r["operation_id"] for r in kept["operations"]] == ids and kept["count"] == len(ids)
        got = {r["operation_id"]: r for r in kept["operations"]}
        assert got[outside["operation_id"]]["point_outside_box"] is True
        assert "point_outside_box" not in got[inside["operation_id"]]


# the boxes the first ten states had before the Census cartographic file was used: no edge of today's may lie inside
EARLIER_BOXES = {
    "IA": (-96.69, 40.32, -90.09, 43.55), "CA": (-124.53, 32.48, -114.08, 42.06),
    "MT": (-116.10, 44.31, -103.99, 49.05), "MN": (-97.29, 43.45, -89.44, 49.43),
    "MO": (-95.82, 35.94, -89.05, 40.66), "NE": (-104.11, 39.95, -95.26, 43.06),
    "SC": (-83.41, 31.98, -78.45, 35.27), "IN": (-88.15, 37.72, -84.73, 41.81),
    "MD": (-79.54, 37.84, -75.00, 39.77), "NY": (-79.81, 40.45, -71.81, 45.07),
}


@pytest.mark.parametrize("st", sorted(EARLIER_BOXES))
def test_no_earlier_box_shrinks(st):
    from operations.schema import STATE_BOX
    w, s, e, n = STATE_BOX[st]
    w0, s0, e0, n0 = EARLIER_BOXES[st]
    assert w <= w0 and s <= s0 and e >= e0 and n >= n0


@pytest.mark.parametrize("times, loads", [({"general": "2026-12-20T10:00:00Z"}, True), ({}, False), ([], False),
                                          ({"general": 1}, False), (None, False)])
def test_a_saved_read_may_hold_each_data_sets_time_and_nothing_else_beside_its_keys(tmp_path, times, loads):
    state = tmp_path / "ops"
    syn(20, state)
    p = state / "ia-test-ops.json"
    doc = json.loads(p.read_text())
    doc["source_times"] = times
    p.write_text(json.dumps(doc))
    e = syn(20, state, "2026-12-29T07:41:00Z")
    assert (e["failure"] is None) is loads
    doc.pop("source_times")
    doc["other_key"] = "x"
    assert base.doc_keys_ok(doc) is False


# ------------------------------------------------------------------ run as a module (python -m operations.base)

# The weekly workflow runs `python -m operations.base run`: this file is then the module __main__, while every reader
# imports operations.base. A fresh interpreter, started from pipeline/ as the workflow starts it, runs the module the
# way -m does (runpy, run_name "__main__"), with the state under the test's folder, the transport's getter answering
# no answer in time, and a reader registered for the test in the place of the first one, which asks through the real
# fetch of operations.base.
MAIN_RUN = r'''
import sys, types, runpy, warnings
from pathlib import Path
import common
common.BUILD_DIR = Path(sys.argv[1])
import requests
from operations import base


def no_answer(url, **kw):
    raise requests.ReadTimeout("Example Road")


requests.get = no_answer
base.PAUSE_S = base.RETRY_PAUSE_S = 0
reader = types.ModuleType("operations." + base.READERS[0])
reader.SOURCE_ID, reader.STATE, reader.VERSION = "xx-test-timeout", "XX", 1
reader.probe = lambda ctx: {}
reader.read = lambda ctx, probed: base.fetch(ctx, "https://list.example.test/operations.csv")
sys.modules[reader.__name__] = reader
sys.argv = ["operations.base", "run", "--source", reader.SOURCE_ID]
warnings.simplefilter("ignore", RuntimeWarning)     # operations.base is imported above, before runpy runs the file
runpy.run_module("operations.base", run_name="__main__", alter_sys=True)
'''


def test_run_as_a_module_keeps_the_kind_of_the_readers_read_error(tmp_path):
    import os
    import subprocess
    import sys
    env = {k: v for k, v in os.environ.items()
           if k not in ("WEBSHARE_API", "WEBSHARE_SOCKET", "GITHUB_ACTIONS", "PYTHONPATH")}
    p = subprocess.run([sys.executable, "-B", "-c", MAIN_RUN, str(tmp_path)], cwd=Path(base.__file__).parent.parent,
                       env=env, capture_output=True, text=True, timeout=120)
    lines = [ln for ln in p.stdout.splitlines() if ln.startswith("xx-test-timeout:")]
    assert len(lines) == 1, p.stdout + p.stderr
    assert p.returncode == 1
    assert "failure timeout;" in lines[0] and "failure error" not in lines[0]
    assert lines[0].endswith("requests 2, bytes 0, requests asked twice 1")
    entry = json.loads((tmp_path / "operations" / "index.json").read_text())["xx-test-timeout"]
    assert entry["failure"]["kind"] == "timeout" and "raised" not in entry["failure"]
    assert "Example" not in p.stdout and "Example" not in json.dumps(entry)


# ------------------------------------------------------------------ a read that keeps one session

class _ApexHost(requests.adapters.BaseAdapter):
    """An Oracle APEX host as the transport meets it directly: the page redirects into a session and sets the
    session's cookie; the CSV answers only a request that carries that cookie."""

    def __init__(self):
        super().__init__()
        self.seen = []

    def send(self, request, **kw):
        self.seen.append((request.url, request.headers.get("Cookie")))
        if request.url == "https://apex.example/f?p=1:1":
            return self._answer(request, 302, b"", {"Location": "https://apex.example/f?p=1:1:777",
                                                    "Set-Cookie": "ORA_WWV_APP_1=example; Path=/; Secure"})
        if request.url == "https://apex.example/f?p=1:1:777":
            return self._answer(request, 200, b"<html>the page</html>")
        ok = request.headers.get("Cookie") == "ORA_WWV_APP_1=example"
        return self._answer(request, 200 if ok else 403, b"a,b\n1,2\n" if ok else b"no session")

    @staticmethod
    def _answer(request, status, body, headers=None):
        import http.client
        import types
        import urllib3
        raw = urllib3.response.HTTPResponse(body=io.BytesIO(body), headers=headers or {}, status=status,
                                            preload_content=False)
        msg = http.client.HTTPMessage()
        for k, v in (headers or {}).items():
            msg[k] = v
        raw._original_response = types.SimpleNamespace(msg=msg, isclosed=lambda: False)
        return requests.adapters.HTTPAdapter().build_response(request, raw)

    def close(self):
        pass


def _session_ctx(get=None) -> base.Context:
    return base.Context(source_id="tn-example-list", read_at="2026-12-22T07:41:00Z", meter=base.Meter(), get=get,
                        sleep=lambda s: None)


def test_session_context_gives_one_requests_session_and_keeps_the_reads_meter():
    ctx = _session_ctx()
    s = base.session_context(ctx)
    assert isinstance(getattr(s.get, "__self__", None), requests.Session)
    assert s.meter is ctx.meter and s.asked_twice is ctx.asked_twice and s.sleep is ctx.sleep
    assert (s.source_id, s.read_at) == (ctx.source_id, ctx.read_at) and ctx.get is None
    fake = _session_ctx(get=lambda url, **kw: None)
    assert base.session_context(fake) is fake                  # a test's getter is kept


def test_fetch_hands_the_transport_the_sessions_own_getter(monkeypatch):
    """The transport keys its session handling (a proxied first page's exit and cookies kept for the read's later
    requests, data/residential-proxy-hosts.json "session": true) on a requests.Session's bound get: the default
    getter, requests.get, is a plain function and opens no session there."""
    seen = []

    def http_get(url, get=None, **kw):
        seen.append(get)
        return response(url, b"x", 200)
    monkeypatch.setattr(base, "http_get", http_get)
    s = base.session_context(_session_ctx())
    base.fetch(s, "https://apex.example/f?p=1:1", redirects=True)
    base.fetch(s, "https://apex.example/f?p=1:1:777:CSV")
    assert seen[0].__self__ is seen[1].__self__ and isinstance(seen[0].__self__, requests.Session)
    base.fetch(_session_ctx(), "https://apex.example/f?p=1:1")
    assert seen[2] is requests.get and not hasattr(seen[2], "__self__")


def test_a_direct_read_in_one_session_carries_the_cookie_the_pages_redirect_set():
    host = _ApexHost()
    s = base.session_context(_session_ctx())
    s.get.__self__.mount("https://apex.example/", host)
    assert base.fetch(s, "https://apex.example/f?p=1:1", redirects=True) == b"<html>the page</html>"
    assert base.fetch(s, "https://apex.example/f?p=1:1:777:CSV") == b"a,b\n1,2\n"
    assert host.seen[-1] == ("https://apex.example/f?p=1:1:777:CSV", "ORA_WWV_APP_1=example")
    assert s.meter.requests == 3          # the page, its redirect hop (the transport counts it) and the CSV
    # without the session, the CSV goes without the cookie and is refused
    plain = requests.Session()
    plain.mount("https://apex.example/", host)
    with pytest.raises(base.ReadError) as e:
        base.fetch(_session_ctx(get=plain.get), "https://apex.example/f?p=1:1:777:CSV")
    assert e.value.kind == "refused"


class _Pinned:
    """A reader whose read opens a proxy session at its host (the transport's pin), then succeeds or fails."""
    SOURCE_ID, STATE, VERSION = "tn-example-list", "TN", 1

    def __init__(self, fail=False):
        self.fail = fail

    def probe(self, ctx):
        return {}

    def read(self, ctx, probed):
        http_fallback._set_pin(self.SOURCE_ID, "apex.example", {"tier": "proxy-datacenter", "attempt": 0,
                                                                "jar": requests.cookies.RequestsCookieJar()})
        http_fallback._note_barrier(self.SOURCE_ID, "session cookie at apex.example is never sent through a proxy")
        if self.fail:
            raise base.ReadError("refused", "the source answered HTTP 403")
        from operations.schema import operation
        return base.ReadResult(records=[operation(self.SOURCE_ID, "1", "TN", lat=None, lon=None, point_basis="none",
                                                  read_at=ctx.read_at, norm={"family": "not_stated",
                                                                             "status": "not_stated",
                                                                             "class_as_listed": None})],
                               stated_count=1, rows_read=1)


@pytest.mark.parametrize("fail", [False, True])
def test_run_source_ends_the_reads_proxy_sessions_accepted_or_not(tmp_path, fail):
    e = base.run_source(_Pinned(fail), _session_ctx(), tmp_path)
    assert http_fallback._pin_of("tn-example-list", "apex.example") is None
    assert http_fallback.take_barriers("tn-example-list") == []
    # the barrier note is kept with a failure only
    assert (e["failure"] or {}).get("barrier") == (
        "session cookie at apex.example is never sent through a proxy" if fail else None)


# ------------------------------------------------------------------ a number of the operation's that is not a permit's

def _with_ids(ids):
    from operations import schema
    rec = schema.operation("ia-dnr-afo", "99971", "IA", name_as_written="Example Ids Farm",
                           read_at="2026-12-25T07:41:00Z", point_basis="none",
                           norm={"family": "cattle", "status": "in_force", "class_as_listed": None}, ids_as_written=ids)
    return schema, rec


def test_a_record_carries_an_id_that_is_no_permits_under_the_agencys_label_and_none_where_it_has_none():
    schema, rec = _with_ids([{"label": "Farm ID #", "number": "0042"},
                             {"label": "Program ID", "number": "99-1001", "kind_as_written": "LWC",
                              "status_as_written": "Active"}])
    schema.check_operation(rec)
    assert rec["ids_as_written"][0] == {"label": "Farm ID #", "number": "0042"}
    schema, rec = _with_ids(None)
    assert "ids_as_written" not in rec                        # optional: a record without one carries no key
    schema.check_operation(rec)


@pytest.mark.parametrize("ids,why", [
    ([], "ids_as_written is not a list of ids"),
    ({"label": "Farm ID #", "number": "1"}, "ids_as_written is not a list of ids"),
    ([{"label": "Farm ID #"}], "an ids entry has no label or number"),
    ([{"number": "1"}], "an ids entry has no label or number"),
    ([{"label": "Farm ID #", "number": 42}], "an ids entry has no label or number"),
    ([{"label": "", "number": "1"}], "an ids entry has no label or number"),
    ([{"label": "Farm ID #", "number": "1", "owner": "Example Owner"}], "an ids entry has an unknown key"),
    ([{"label": "Farm ID # ", "number": "1"}], "an ids entry keeps blank text or trailing blanks"),
    ([{"label": "Program ID", "number": "1", "status_as_written": ""}],
     "an ids entry keeps blank text or trailing blanks"),
    ([{"label": "Program ID", "number": "1", "kind_as_written": 3}],
     "an ids entry keeps blank text or trailing blanks"),
])
def test_an_ids_entry_outside_its_form_fails_the_record_check(ids, why):
    schema, rec = _with_ids(ids)
    rec["ids_as_written"] = ids
    with pytest.raises(schema.OperationError, match=f"^{re.escape(why)}$"):
        schema.check_operation(rec)


@pytest.mark.parametrize("key", ["99971\n2", "99971\r2", "99971\r\n2"])
def test_a_source_key_holding_a_line_break_fails_the_record_check(key):
    # the published operation-records files refuse such an identifier (export/operation_records.py OPERATION_ID): the
    # list's own check refuses it first, so a listing never ties a record the export would then refuse
    from operations import schema
    rec = schema.operation("ia-dnr-afo", key, "IA", name_as_written="Example Key Farm", read_at="2026-12-25T07:41:00Z",
                           point_basis="none", norm={"family": "cattle", "status": "in_force", "class_as_listed": None})
    with pytest.raises(schema.OperationError, match="^source_key holds a line break$"):
        schema.check_operation(rec)
    # blanks inside a key are kept, as the published files take them
    rec = schema.operation("ia-dnr-afo", "21661 - 31041", "IA", name_as_written="Example Key Farm",
                           read_at="2026-12-25T07:41:00Z", point_basis="none",
                           norm={"family": "cattle", "status": "in_force", "class_as_listed": None})
    schema.check_operation(rec)
    from export.operation_records import OPERATION_ID
    assert OPERATION_ID.fullmatch(rec["operation_id"]) and not OPERATION_ID.fullmatch(f"ia-dnr-afo:{key}")


def test_an_id_that_reads_as_a_telephone_number_fails_the_check_as_contact_text():
    schema, rec = _with_ids([{"label": "Program ID", "number": "402-555-0101"}])
    with pytest.raises(schema.ContactText):
        schema.check_operation(rec)


# ------------------------------------------------------------------ a reader that reads on its saved read

class OnSaved(Synthetic):
    """A reader of an archive that only grows: it is handed its last good read (READS_ON_SAVED) and names the parts
    its records rest on."""
    SOURCE_ID = "ia-test-saved"
    READS_ON_SAVED = True

    def __init__(self, parts, bad=None):
        super().__init__(len(parts))
        self.parts, self.bad, self.seen = parts, bad, "unset"

    def read(self, ctx, probed):
        self.seen = ctx.saved
        res = super().read(ctx, probed)
        res.parts = self.bad if self.bad is not None else list(self.parts)
        return res


def on_saved(reader, state, at):
    c = base.Context(source_id=reader.SOURCE_ID, read_at=at, meter=base.Meter(), sleep=lambda s: None)
    return base.run_source(reader, c, state)


def test_a_reader_that_reads_on_its_saved_read_is_handed_it_and_its_parts_are_kept(tmp_path):
    state = tmp_path / "ops"
    first = OnSaved(["issue-a", "issue-b"])
    assert on_saved(first, state, "2026-12-22T07:41:00Z")["failure"] is None
    assert first.seen is None                                   # no last good read yet
    _index, docs = base.load_generation(state)
    assert docs["ia-test-saved.json"]["parts_read"] == ["issue-a", "issue-b"]
    second = OnSaved(["issue-a", "issue-b", "issue-c"])
    e = on_saved(second, state, "2026-12-29T07:41:00Z")
    assert e["failure"] is None and e["last_run"]["outcome"] == "accepted"
    assert second.seen["parts_read"] == ["issue-a", "issue-b"] and second.seen["count"] == 2
    assert second.seen["read_at"] == "2026-12-22T07:41:00Z"
    second.seen["operations"].clear()                           # a copy: the saved read itself is untouched
    _index, docs = base.load_generation(state)
    assert docs["ia-test-saved.json"]["parts_read"] == ["issue-a", "issue-b", "issue-c"]
    assert docs["ia-test-saved.json"]["count"] == 3


def test_only_a_reader_that_declares_it_is_handed_its_saved_read(tmp_path):
    state = tmp_path / "ops"

    class Plain(OnSaved):
        READS_ON_SAVED = "yes"                                  # only True declares it

    on_saved(Plain(["p"]), state, "2026-12-22T07:41:00Z")
    again = Plain(["p"])
    assert on_saved(again, state, "2026-12-29T07:41:00Z")["failure"] is None
    assert again.seen is None
    _index, docs = base.load_generation(state)
    assert docs["ia-test-saved.json"]["parts_read"] == ["p"]


@pytest.mark.parametrize("parts, ok", [(["a"], True), ([], True), (["a", "a"], False), ([""], False), ("a", False),
                                       ([1], False), (["x" * 201], False), (["x" * 200], True)])
def test_a_reads_parts_are_distinct_ids_of_bounded_length(tmp_path, parts, ok):
    assert base.parts_ok(parts) is ok
    state = tmp_path / "ops"
    e = on_saved(OnSaved(["a"], bad=parts), state, "2026-12-22T07:41:00Z")
    assert (e["failure"] is None) is ok
    if not ok:
        assert e["failure"]["kind"] == "malformed"
    syn(20, state)
    doc = json.loads((state / "ia-test-ops.json").read_text())
    doc["parts_read"] = parts
    assert base.doc_keys_ok(doc) is ok


def test_a_saved_read_with_malformed_parts_stops_its_source(tmp_path):
    state = tmp_path / "ops"
    on_saved(OnSaved(["a", "b"]), state, "2026-12-22T07:41:00Z")
    p = state / "ia-test-saved.json"
    doc = json.loads(p.read_text())
    doc["parts_read"] = ["a", "a"]
    p.write_text(json.dumps(doc))
    e = on_saved(OnSaved(["a", "b", "c"]), state, "2026-12-29T07:41:00Z")
    assert e["failure"]["kind"] == "state_unreadable" and e["saved"] is False


@pytest.mark.parametrize("cap, used", [(5000, 5000), (1, 1), (20_000, 20_000), (20_001, 30), (0, 30), (-5, 30),
                                       (True, 30), ("400", 30), (None, 30), (4.0, 30)])
def test_a_reader_may_set_its_own_request_cap(monkeypatch, tmp_path, cap, used):
    import types
    seen = {}
    mod = types.SimpleNamespace(SOURCE_ID="ia-test-cap", STATE="IA", VERSION=1, probe=lambda c: {})
    if cap is not None:
        mod.MAX_REQUESTS = cap

    def read(c, probed):
        seen["cap"] = c.meter.cap
        raise base.ReadError("empty", "the read made no records")

    mod.read = read
    assert base.request_cap(mod) == used
    monkeypatch.setattr(base, "READERS", ("ia_test_cap",))
    monkeypatch.setattr(base, "load", lambda name: mod)
    assert base.run(None, tmp_path / "ops", sleep=lambda s: None) == 1
    assert seen["cap"] == used
