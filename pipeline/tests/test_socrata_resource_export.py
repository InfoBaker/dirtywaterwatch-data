"""Socrata retired the whole-table export /api/views/<id>/rows.csv?accessType=DOWNLOAD on 2026-12-22 (HTTP 410
"feature_deprecated"). Maryland's two sewer overflow readers (ingest/md_mde_overflows.py, stgj-u72u, and the generic
block md-mde-sewer-overflows-2005-2023, 3rgd-zjxx) built their records from that export; they now read the resource
address (socrata_query.read_export) and write each row in the export's form.

Fixtures (tests/fixtures/socrata_export/): <id>-meta.json, the table's metadata as answered on 2026-12-26, cut to its
id, name, rowsUpdatedAt and columns; <id>-rows.json, real rows of the resource address's answer of 2026-12-26;
<id>-export.csv, the same rows as the last export reads wrote them (3rgd-zjxx: the frozen table's read of
2026-12-07; stgj-u72u: the read of 2026-12-16, rows MDE has not changed since; the ID column, a row number MDE reissues
on each reload, as the table numbers the rows now). The 3rgd-zjxx rows hold the forms that differ: dates, decimals
with a trailing zero ("84658.20"), currency ("750"), a pair of rows sharing a record key, empty cells.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import common  # noqa: E402
from ingest import md_mde_overflows as M  # noqa: E402
from ingest import socrata_query as Q  # noqa: E402
from ingest.echo_pacing import Requests  # noqa: E402
from ingest.generic import csv_json, runner, socrata  # noqa: E402
from tests.test_tx_tceq_complaints_livestock import Answer  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "socrata_export"
AT = "2026-12-26T12:00:00Z"
HIST = "md-mde-sewer-overflows-2005-2023"


def meta_of(ds: str) -> dict:
    return json.loads((FIX / f"{ds}-meta.json").read_text(encoding="utf-8"))


def rows_of(ds: str) -> list[dict]:
    return json.loads((FIX / f"{ds}-rows.json").read_text(encoding="utf-8"))


def export_of(ds: str) -> str:
    return (FIX / f"{ds}-export.csv").read_text(encoding="utf-8")


def export_rows(ds: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(export_of(ds))))


class Gone(Answer):
    """An HTTP error answer as the transport returns it (raise_for_status names the status, with the response)."""

    def __init__(self, status: int, url: str):
        super().__init__(b'{"code": "feature_deprecated", "error": true}', status)
        self.url, self.reason = url, "Gone"

    def raise_for_status(self):
        raise requests.HTTPError(f"{self.status_code} Client Error: Gone for url: {self.url}", response=self)


class Table:
    """The host's answers for one table: metadata, count(*) and pages by $offset in $order; every call kept."""

    def __init__(self, ds: str, rows: list | None = None, count: int | None = None, versions: list | None = None,
                 status: int = 200):
        self.ds, self.meta = ds, meta_of(ds)
        self.rows = rows_of(ds) if rows is None else rows
        self.count = len(self.rows) if count is None else count
        self.versions = list(versions or [])
        self.status, self.calls = status, []

    def get(self, url, **kw):
        params = dict(kw.get("params") or {})
        self.calls.append((url, params))
        if self.status != 200:
            return Gone(self.status, url)
        if url.endswith(f"/api/views/{self.ds}.json"):
            meta = dict(self.meta)
            if self.versions:
                meta["rowsUpdatedAt"] = self.versions.pop(0)
            return Answer(json.dumps(meta).encode())
        assert url.endswith(f"/resource/{self.ds}.json"), url
        if "$select" in params:
            return Answer(json.dumps([{"n": str(self.count)}]).encode())
        off, size = int(params["$offset"]), int(params["$limit"])
        return Answer(json.dumps(self.rows[off:off + size]).encode())


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(Q, "http_get", refuse)
    monkeypatch.setattr(Q.time, "sleep", lambda s: None)


def serve(monkeypatch, table: Table) -> Table:
    monkeypatch.setattr(Q, "http_get", lambda url, **kw: table.get(url, **kw))
    return table


# ---------------------------------------------------------------- the name map and the value forms

def test_the_name_map_is_the_metadatas_and_every_column_is_kept():
    cols = Q.export_columns(meta_of("3rgd-zjxx"))
    by = {c["field"]: c["name"] for c in cols}
    # the resource address names the durations days, hours and minutes; the export's headers, and so the records'
    # raw rows, are "Duration - Days" (duration_days)
    assert by["days"] == "Duration - Days" and by["hours"] == "Duration - Hours" and by["minutes"] == "Duration - Minutes"
    assert [c["name"] for c in cols] == list(export_rows("3rgd-zjxx")[0])          # the export's headers, in order
    assert {"duration_days", "duration_hours", "duration_minutes"} <= {csv_json.field_name(c["name"]) for c in cols}
    stgj = Q.export_columns(meta_of("stgj-u72u"))
    assert [c["name"] for c in stgj] == list(export_rows("stgj-u72u")[0])
    assert all(M.field_name(c["name"]) == c["field"] for c in stgj)        # the 2023 table's names match its fields
    # the platform's own columns are left out; a column without its name, or two alike, is refused
    extra = {**meta_of("stgj-u72u")}
    extra["columns"] = extra["columns"] + [{"name": "Counties", "fieldName": ":@computed_region_x", "dataTypeName":
                                            "number", "position": 99}]
    assert len(Q.export_columns(extra)) == len(stgj)
    with pytest.raises(Q.QueryError, match="without its field name"):
        Q.export_columns({"columns": [{"fieldName": "a", "dataTypeName": "text"}]})
    with pytest.raises(Q.QueryError, match="lists no columns"):
        Q.export_columns({"columns": []})
    with pytest.raises(Q.QueryError, match="alike"):
        Q.export_columns({"columns": [{"name": "A", "fieldName": "a", "dataTypeName": "text"},
                                      {"name": "A", "fieldName": "b", "dataTypeName": "text"}]})


def test_values_are_written_in_the_exports_forms():
    cols = {c["field"]: c for c in Q.export_columns(meta_of("3rgd-zjxx"))}
    assert Q.export_text(cols["date_discovered"], "2013-04-24T00:00:00.000") == "04/24/2013"
    assert Q.export_text(cols["quantity_in_gallons_estimated"], "84658.20") == "84658.2"
    assert Q.export_text(cols["quantity_in_gallons_estimated"], "250000") == "250000"
    assert Q.export_text(cols["quantity_in_gallons_estimated"], "12.000") == "12"
    assert Q.export_text(cols["latitude"], "-76.6773") == "-76.6773"
    assert Q.export_text(cols["penalty_collected"], "750") == "750.00"
    assert Q.export_text(cols["penalty_collected"], "1234.5") == "1234.50"
    assert Q.export_text(cols["time_discovered"], "1899-12-30T14:00:00.000") == "1899-12-30T14:00:00.000"   # text
    assert Q.export_text(cols["notes"], None) == ""
    for col, bad in (("date_discovered", "04/24/2013"), ("latitude", "1.5E7"), ("latitude", "39,1"),
                     ("notes", 12), ("notes", {"a": 1})):
        with pytest.raises(Q.QueryError):
            Q.export_text(cols[col], bad)


@pytest.mark.parametrize("column, why", [
    ({"dataTypeName": "point"}, "kind 'point'"),
    ({"dataTypeName": "checkbox"}, "kind 'checkbox'"),
    ({"dataTypeName": "calendar_date", "format": {"view": "date_time"}}, "date column"),
    ({"dataTypeName": "calendar_date"}, "date column"),
    ({"dataTypeName": "number", "format": {"precisionStyle": "percentage"}}, "number column"),
    ({"dataTypeName": "number", "format": {"precisionStyle": "standard", "precision": "2"}}, "number column"),
])
def test_a_column_whose_export_form_was_never_measured_is_refused(column, why):
    with pytest.raises(Q.QueryError, match=why):
        Q.export_columns({"columns": [{"name": "X", "fieldName": "x", **column}]})


# ---------------------------------------------------------------- the read: paged, whole, short, torn

def test_a_whole_table_read_in_pages_equals_the_last_export_read(monkeypatch):
    t = serve(monkeypatch, Table("3rgd-zjxx"))
    counter = Requests(None)
    read = Q.read_export("https://opendata.maryland.gov", "3rgd-zjxx", counter, HIST, 10_000_000, 10 ** 12,
                         page_rows=4)
    assert read["rows"] == export_rows("3rgd-zjxx") and read["count"] == 14
    assert read["header"] == list(export_rows("3rgd-zjxx")[0])
    # the metadata, the count, four pages of four in :id order with no filter, the metadata again
    assert [p for _, p in t.calls] == [{}, {"$select": "count(*) AS n"}] + [
        {"$order": ":id", "$limit": "4", "$offset": str(o)} for o in (0, 4, 8, 12)] + [{}]
    assert t.calls[0][0] == t.calls[-1][0] == "https://opendata.maryland.gov/api/views/3rgd-zjxx.json"
    assert t.calls[1][0] == "https://opendata.maryland.gov/resource/3rgd-zjxx.json" and counter.made == 7
    # whole: one page holds the table
    t2 = serve(monkeypatch, Table("3rgd-zjxx"))
    whole = Q.read_export("https://opendata.maryland.gov/", "3rgd-zjxx", Requests(None), HIST, 10_000_000, 10 ** 12)
    assert whole["rows"] == read["rows"] and len(t2.calls) == 4
    assert t2.calls[2][1] == {"$order": ":id", "$limit": "5000", "$offset": "0"}
    # the CSV written from the rows reads back as the same rows (the copy data/raw keeps, replayable as a file)
    text = Q.export_csv(read["header"], read["rows"])
    assert list(csv.DictReader(io.StringIO(text))) == read["rows"]


def test_a_value_holding_a_line_break_survives_the_saved_csv():
    rows = [{"A": "one\r\ntwo", "B": "three\rfour"}, {"A": 'say "x", y', "B": ""}]
    assert list(csv.DictReader(io.StringIO(Q.export_csv(["A", "B"], rows)))) == rows
    assert M.read_rows(Q.export_csv(["A", "B"], rows)) == [{"a": "one\r\ntwo", "b": "three\rfour"},
                                                           {"a": 'say "x", y', "b": ""}]


@pytest.mark.parametrize("table, why", [
    (lambda: Table("3rgd-zjxx", count=15), "short answer"),                                 # a page short of the count
    (lambda: Table("3rgd-zjxx", rows=rows_of("3rgd-zjxx")[:13], count=14), "short answer"),
    (lambda: Table("3rgd-zjxx", versions=[1677163934, 1798279972]), "reloaded during the read"),
    (lambda: Table("3rgd-zjxx", rows=[{**r, "new_column": "x"} for r in rows_of("3rgd-zjxx")]), "does not list"),
    (lambda: Table("3rgd-zjxx", rows=[{**r, "latitude": 39.1} for r in rows_of("3rgd-zjxx")]), "cannot read"),
    (lambda: Table("3rgd-zjxx", count=300_000), "more than the 200000"),
    (lambda: Table("3rgd-zjxx", status=410), "410"),
])
def test_a_read_that_cannot_be_used_is_refused(monkeypatch, table, why):
    serve(monkeypatch, table())
    with pytest.raises((Q.QueryError, requests.HTTPError), match=why):
        Q.read_export("https://opendata.maryland.gov", "3rgd-zjxx", Requests(None), HIST, 10_000_000, 10 ** 12,
                      page_rows=4, max_rows=200_000)


def test_the_platforms_own_fields_in_a_row_are_left_out(monkeypatch):
    rows = [{**r, ":@computed_region_c8ar_jsdj": "5"} for r in rows_of("3rgd-zjxx")]
    serve(monkeypatch, Table("3rgd-zjxx", rows=rows))
    read = Q.read_export("https://opendata.maryland.gov", "3rgd-zjxx", Requests(None), HIST, 10_000_000, 10 ** 12)
    assert read["rows"] == export_rows("3rgd-zjxx")


# ---------------------------------------------------------------- md_mde_overflows.py (stgj-u72u)

@pytest.fixture
def md_dirs(tmp_path, monkeypatch):
    events = tmp_path / "data" / "build" / "events"
    events.mkdir(parents=True)
    for mod in (common, M):
        monkeypatch.setattr(mod, "EVENTS_DIR", events)
    monkeypatch.setattr(common, "RAW_DIR", tmp_path / "data" / "raw")
    monkeypatch.setattr(M, "ROOT", tmp_path)
    monkeypatch.setattr(M, "STATE_FILE", tmp_path / "data" / "build" / "md-mde-overflows-state.json")
    monkeypatch.setattr(M, "BALTIMORE_EVENTS", events / "md-baltimore-sso.json")
    return events


def strip_times(recs: list[dict]) -> list[dict]:
    out = []
    for r in recs:
        r = json.loads(json.dumps(r))
        r.pop("fetched_at", None)
        r["raw"].pop("_first_seen_at", None)
        out.append(r)
    return sorted(out, key=lambda r: r["event_id"])


def test_the_reader_builds_through_the_resource_address_the_records_the_export_built(md_dirs, tmp_path, monkeypatch):
    t = serve(monkeypatch, Table("stgj-u72u"))
    assert M.main([]) == 0
    live = json.loads((md_dirs / "md-mde-overflows.json").read_text())
    assert live["ok"] is True and live["meta"]["rows"] == 10 and len(t.calls) == 4
    assert live["meta"]["resource_url"] == "https://opendata.maryland.gov/resource/stgj-u72u.json"
    assert not any("rows.csv" in u or "accessType" in u for u, _ in t.calls)
    # the same rows as the export wrote them, read as a file by the same reader into a second events folder
    (md_dirs / "md-mde-overflows.json").rename(tmp_path / "live.json")
    meta_file = tmp_path / "meta.json"
    meta_file.write_text(json.dumps(meta_of("stgj-u72u")))
    export_file = tmp_path / "rows.csv"
    export_file.write_text(export_of("stgj-u72u"))
    assert M.main(["--file", str(export_file), "--meta", str(meta_file)]) == 0
    old = json.loads((md_dirs / "md-mde-overflows.json").read_text())
    assert strip_times(live["records"]) == strip_times(old["records"])
    ids = {r["event_id"] for r in live["records"]}
    # the repeated key keeps the ids the export read gave (dataset release 2026-12-20): 150 gallons first, 25 as ~2
    twin = {r["event_id"]: r["volume_gal"] for r in live["records"] if "mdc021661-20241210T1400-398-w-ct" in r["event_id"]}
    assert twin == {"md-mde-overflows:mdc021661-20241210T1400-398-w-ct": 150,
                    "md-mde-overflows:mdc021661-20241210T1400-398-w-ct~2": 25} and len(ids) == 10
    # the saved copy is the export's form and replays as a file to the same records
    saved = tmp_path / json.loads((tmp_path / "data" / "build" / "md-mde-overflows-state.json").read_text())["raw_path"]
    assert saved.read_text().splitlines()[0] == export_of("stgj-u72u").splitlines()[0]
    assert M.read_rows(saved.read_text()) == M.read_rows(export_of("stgj-u72u"))


@pytest.mark.parametrize("table, why", [
    (lambda: Table("stgj-u72u", status=410), "410"),
    (lambda: Table("stgj-u72u", count=11), "short answer"),
    (lambda: Table("stgj-u72u", versions=[1798279972, 1798366372]), "reloaded"),
])
def test_a_failed_or_short_read_keeps_the_saved_records(md_dirs, monkeypatch, table, why):
    serve(monkeypatch, Table("stgj-u72u"))
    assert M.main([]) == 0
    before = json.loads((md_dirs / "md-mde-overflows.json").read_text())
    serve(monkeypatch, table())
    assert M.main([]) == 1
    after = json.loads((md_dirs / "md-mde-overflows.json").read_text())
    assert after["ok"] is False and why in after["error"]
    assert after["records"] == before["records"] and after["last_ok_at"] == before["last_ok_at"]


# ---------------------------------------------------------------- the generic block (3rgd-zjxx)

def test_the_generic_csv_mode_reads_the_resource_address_under_the_exports_names(monkeypatch):
    _, block = runner.load_source(HIST)
    assert block["format"] == "csv" and "csv" not in socrata.urls(block)
    t = serve(monkeypatch, Table("3rgd-zjxx"))
    monkeypatch.setattr(Q, "EXPORT_PAGE_ROWS", 5)
    got = socrata.fetch(block, runner.session(block))
    assert got.ext == "csv" and got.meta["rowsUpdatedAt"] == 1677163934 and len(t.calls) == 6     # 3 pages of 5
    rows = socrata.parse(block, got.content)
    assert rows == csv_json.read_csv(export_of("3rgd-zjxx"), block)
    assert {"duration_days", "duration_hours", "duration_minutes"} <= set(rows[0]) and "days" not in rows[0]
    assert set(block["safe_fields"]) <= set(rows[0])
    # the records: the same ids and rows as the export's rows give
    extra = {"md_mde_records": [], "md_baltimore_records": []}
    a, _ = runner.build(HIST, block, rows, AT, [], runner.safe_meta(got.meta), dict(extra))
    b, _ = runner.build(HIST, block, csv_json.read_csv(export_of("3rgd-zjxx"), block), AT, [],
                        {"rowsUpdatedAt": 1677163934}, dict(extra))
    assert a == b and len({r["event_id"] for r in a}) == 14


def test_the_generic_block_keeps_its_records_when_the_read_is_short(tmp_path, monkeypatch):
    src = tmp_path / "sources"
    src.mkdir()
    text = (runner.SOURCES_DIR / f"{HIST}.yaml").read_text()
    (src / f"{HIST}.yaml").write_text(text.replace("  min_rows: 27000", "  min_rows: 5"))
    events = tmp_path / "events"
    events.mkdir()
    newer, _ = M.build(M.read_rows(export_of("stgj-u72u")), meta_of("stgj-u72u"), AT, [], [], M.load_dischargers()[0])
    (events / "md-mde-overflows.json").write_text(json.dumps({"ok": True, "records": newer}))
    monkeypatch.setattr(runner, "EVENTS_DIR", events)
    monkeypatch.setattr(runner, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(common, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    out = tmp_path / "out.json"
    serve(monkeypatch, Table("3rgd-zjxx"))
    assert runner.run(HIST, out=str(out), sources_dir=src) == 0
    first = json.loads(out.read_text())
    assert first["ok"] is True and len(first["records"]) == 14 and first["meta"]["table_version"] == "1677163934"
    for bad, why in ((Table("3rgd-zjxx", count=20), "short answer"), (Table("3rgd-zjxx", status=410), "410")):
        serve(monkeypatch, bad)
        doc = json.loads(out.read_text())
        doc["ok"] = False                       # the last run failed: the table is read again, not kept unchanged
        out.write_text(json.dumps(doc))
        assert runner.run(HIST, out=str(out), sources_dir=src) == 1
        after = json.loads(out.read_text())
        assert after["ok"] is False and why in after["error"] and after["records"] == first["records"]


# ---------------------------------------------------------------- the review's four: times, precision, columns, count

def test_a_date_is_read_only_at_midnight_and_another_time_is_refused():
    cols = {c["field"]: c for c in Q.export_columns(meta_of("3rgd-zjxx"))}
    assert Q.export_text(cols["date_discovered"], "2013-04-24T00:00:00.000") == "04/24/2013"
    assert Q.export_text(cols["date_discovered"], "2013-04-24T00:00:00") == "04/24/2013"
    for bad in ("2013-04-24T14:00:00.000", "2013-04-24T00:00:01", "2013-04-24T00:00:00.001"):
        with pytest.raises(Q.QueryError, match="date of a form"):
            Q.export_text(cols["date_discovered"], bad)


def test_a_currency_column_of_precision_zero_has_no_places():
    col = {"field": "fee", "name": "FEE", "kind": "number", "format": {"precisionStyle": "currency", "precision": "0"}}
    assert Q.export_text(col, "750") == "750" and Q.export_text(col, "749.6") == "750"
    col0 = {**col, "format": {"precisionStyle": "currency", "precision": 0}}  # the integer form: 0 places, not 2
    assert Q.export_text(col0, "750") == "750"
    col2 = {**col, "format": {"precisionStyle": "currency"}}                    # no precision: two places, as before
    assert Q.export_text(col2, "750") == "750.00"


def test_a_table_without_a_column_the_reader_reads_is_not_read(monkeypatch):
    serve(monkeypatch, Table("3rgd-zjxx"))
    with pytest.raises(Q.QueryError, match="no longer has the column spill_volume_gallons"):
        Q.read_export("https://opendata.maryland.gov", "3rgd-zjxx", Requests(None), HIST, 10_000_000, 10 ** 12,
                      required=("overflow_type", "spill_volume_gallons"))
    # both ways: every column today's readers read is in today's tables
    block = socrata_block_of(HIST)
    serve(monkeypatch, Table("3rgd-zjxx"))
    Q.read_export("https://opendata.maryland.gov", "3rgd-zjxx", Requests(None), HIST, 10_000_000, 10 ** 12,
                  required=tuple(block["safe_fields"]))
    have = {Q.header_key(c["name"]) for c in Q.export_columns(meta_of("stgj-u72u"))}
    assert set(M.CSV_FIELDS) <= have


def socrata_block_of(source_id: str) -> dict:
    import yaml
    doc = yaml.safe_load((Path(__file__).resolve().parents[2] / "data" / "sources" / f"{source_id}.yaml").read_text())
    blocks = doc["fetch"] if isinstance(doc["fetch"], list) else [doc["fetch"]]
    return next(b for b in blocks if b.get("dataset") == "3rgd-zjxx")


class Recount(Table):
    """A table whose metadata gives no rowsUpdatedAt and whose count answers each time from a list."""

    def __init__(self, counts: list[int], **kw):
        super().__init__("3rgd-zjxx", **kw)
        self.meta = {k: v for k, v in self.meta.items() if k != "rowsUpdatedAt"}
        self.counts = list(counts)

    def get(self, url, **kw):
        params = dict(kw.get("params") or {})
        if url.endswith("/resource/3rgd-zjxx.json") and "$select" in params:
            self.calls.append((url, params))
            return Answer(json.dumps([{"n": str(self.counts.pop(0))}]).encode())
        return super().get(url, **kw)


def test_with_no_rowsupdatedat_the_rows_are_counted_again_after_the_last_page(monkeypatch):
    t = serve(monkeypatch, Recount([14, 14]))
    read = Q.read_export("https://opendata.maryland.gov", "3rgd-zjxx", Requests(None), HIST, 10_000_000, 10 ** 12)
    assert read["count"] == 14 and sum(1 for _, p in t.calls if "$select" in p) == 2
    serve(monkeypatch, Recount([14, 15]))
    with pytest.raises(Q.QueryError, match="row count moved during the read"):
        Q.read_export("https://opendata.maryland.gov", "3rgd-zjxx", Requests(None), HIST, 10_000_000, 10 ** 12)
    # with rowsUpdatedAt, as today, no second count is asked
    t3 = serve(monkeypatch, Table("3rgd-zjxx"))
    Q.read_export("https://opendata.maryland.gov", "3rgd-zjxx", Requests(None), HIST, 10_000_000, 10 ** 12)
    assert sum(1 for _, p in t3.calls if "$select" in p) == 1
