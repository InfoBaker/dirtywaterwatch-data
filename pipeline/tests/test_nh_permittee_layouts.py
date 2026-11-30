"""New Hampshire permittee notices (ingest/nh_permittees.py), 2026-11-29 (refresh 46313967645: "no nashua records
parsed (page layout changed?)" and "HTTP 404 at www.exeternh.gov" on every run).

- Exeter moved its page to the town's new site: https://www.exeternh.gov/425/Combined-Sewer-Sanitary-Sewer-Overflows
  (the old address answers the site's "Custom404" page). Fixture nh_exeter_overflows_2026-11-29.html: the page's
  three report sections as read on 2026-11-29, house numbers removed.
- Nashua's "History of CSO Occurrences" PDF (DocumentCenter/View/11049, read 2026-11-29) has a new layout: each
  outfall heads two columns ("CSO 002" twice, its name twice), the year stands on its own line, the dates are written
  out ("April 14, 2026"), an empty cell reads "None", and the tables now start in 2019. Synthetic rows below copy
  that layout (positions as the PDF gives them); the old layout is kept as a regression.
"""
import json
from pathlib import Path

import pytest

from ingest import nh_permittees as NH

FIX = Path(__file__).parent / "fixtures"
EXETER = (FIX / "nh_exeter_overflows_2026-11-29.html").read_text()
T = "2026-11-29T23:59:00Z"


def test_exeter_reads_from_the_towns_new_address():
    assert NH.URLS["exeter"] == "https://www.exeternh.gov/425/Combined-Sewer-Sanitary-Sewer-Overflows"
    recs = NH.exeter(EXETER, T)
    kinds = {}
    for r in recs:
        kinds[r["event_type"]] = kinds.get(r["event_type"], 0) + 1
    assert kinds == {"plant_bypass": 16, "sso": 15, "cso": 14}
    ids = {r["source_record_id"]: r for r in recs}
    cso = ids["exeter:cso:2023-12-12:1"]
    assert cso["volume_gal"] == 14072 and cso["outfall_id"] == "003" and cso["source_url"] == NH.URLS["exeter"]
    newest = ids["exeter:bypass:2026-11-23:1"]
    assert newest["volume_gal"] == 6388 and newest["event_type"] == "plant_bypass"


def item(text, x):
    return {"text": text, "x": x}


def new_layout_rows():
    ids = ["002", "003", "004"]
    names = ["Salmon Brook", "Farmington Road", "Burke Street"]
    xs = [159, 261, 363, 464, 566, 668]
    head = [item(f"CSO {i}", 151 + 102 * k) for n, i in enumerate(ids) for k in (2 * n, 2 * n + 1)]
    name_row = [item(nm, 137 + 102 * k) for n, nm in enumerate(names) for k in (2 * n, 2 * n + 1)]
    labels = [item("Total Flow" if k % 2 == 0 else "Total Duration", 145 + 102 * k - (8 if k % 2 else 0))
              for k in range(6)]
    units = [item("million gallons" if k % 2 == 0 else "minutes", 135 + 102 * k) for k in range(6)]

    def day(label, cells):
        return [item(label, 56)] + [item(c, x) for c, x in zip(cells, xs)]
    return [
        [item("City of Nashua, NH", 882)], [item("History of Combined Sewer Overflow Occurances", 731)],
        head, name_row, [item("2026", 42)], labels, units,
        day("April 14, 2026", ["None", "None", "None", "None", "0.003", "20"]),
        day("August 3, 2026", ["None", "None", "0.208", "190", "1.041", "175"]),
        head, name_row, [item("2025", 42)], labels, units,
        day("August 13, 2025", ["None", "None", "0.059", "55.000", "None", "None"]),
    ]


def test_nashua_new_layout(monkeypatch):
    rows = new_layout_rows()
    monkeypatch.setattr(NH, "text_items", lambda pdf: [object()])
    monkeypatch.setattr(NH, "pdf_rows", lambda items: rows)
    recs = {r["source_record_id"]: r for r in NH.nashua(b"%PDF", T)}
    assert set(recs) == {"nashua:2026-04-14:004", "nashua:2026-08-03:003", "nashua:2026-08-03:004",
                         "nashua:2025-08-13:003"}
    r = recs["nashua:2026-08-03:004"]
    assert r["volume_gal"] == 1_041_000 and r["raw"]["duration_min"] == 175 and r["started_at"].startswith("2026-08-03")
    assert r["outfall_name"] == "Burke Street" and r["raw"]["table_year"] == "2026" and r["parse_error"] is None
    assert recs["nashua:2025-08-13:003"]["raw"]["duration_min"] == 55
    assert recs["nashua:2026-04-14:004"]["volume_gal"] == 3000


def test_nashua_old_layout_still_reads(monkeypatch):
    rows = [
        [item("Date", 40), item("CSO 002", 151), item("CSO 003", 253)],
        [item("Salmon Brook", 151), item("Farmington Road", 253)],
        [item("2024", 42), item("Total Flow", 145), item("Total Duration", 200), item("Total Flow", 247),
         item("Total Duration", 300)],
        [item("8/3/2024", 40), item("0.208", 150), item("190", 205)],
    ]
    monkeypatch.setattr(NH, "text_items", lambda pdf: [object()])
    monkeypatch.setattr(NH, "pdf_rows", lambda items: rows)
    recs = NH.nashua(b"%PDF", T)
    assert [(r["source_record_id"], r["volume_gal"], r["raw"]["duration_min"]) for r in recs] == [
        ("nashua:2024-08-03:002", 208_000, 190)]


def test_nashua_records_the_pdf_no_longer_lists_are_kept():
    old = NH._ev("nashua", "2014-06-01:006", event_type="cso", status="ended", started_at="2014-06-01T00:00:00-04:00",
                 raw={"date": "6/1/2014"})
    kept = NH._ev("nashua", "2026-08-03:004", event_type="cso", status="ended", started_at="2026-08-03T00:00:00-04:00",
                  raw={"date": "8/3/2026"})
    new = NH._ev("nashua", "2026-08-03:004", event_type="cso", status="ended", started_at="2026-08-03T00:00:00-04:00",
                 raw={"date": "August 3, 2026"})
    prev_file = {"ok": True, "records": [old, kept], "meta": {}}
    records, _ = NH.assemble(prev_file, {"nashua": [new]}, {}, T)
    by = {r["source_record_id"]: r for r in records}
    assert set(by) == {"nashua:2014-06-01:006", "nashua:2026-08-03:004"}
    assert by["nashua:2026-08-03:004"]["raw"]["date"] == "August 3, 2026"
    assert by["nashua:2014-06-01:006"]["raw"]["not_in_current_pdf"] == T
