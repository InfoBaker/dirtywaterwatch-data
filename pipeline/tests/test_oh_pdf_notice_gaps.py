"""Ohio's PDF CSO notice feeds (oh_cso_pdf_notices.run_feed: Fremont, Avon Lake, Sandusky and others): an unread notice
is a gap counted in the feed's meta (ingest/standing_gaps.py). Fremont's scanned notice (CSO-July21-2026.pdf, no text
layer) failed every hourly run (refresh 46313967645, 2026-11-29: "PARTIAL 9 records; 1 notices not read"); a known
scan is now a standing barrier, rechecked weekly, and a new unread notice still fails the run."""
import json
import re
from datetime import datetime, timedelta

import requests

from ingest import oh_cso_pdf_notices as PN
from ingest import oh_fremont_cso as FR
from test_ingest_oh_notices import FR_INDEX, FR_TEXTS, FR_INDEX_TEXT_ONLY, FR_TEXT_ONLY, NOW

SCAN = next(u for u in FR_TEXTS if u.endswith("CSO-July21-2026.pdf"))
NEW = "https://www.fremontohio.org/wp-content/uploads/2026/09/CSO-9-1-26.pdf"


def at(hours):
    return (datetime.fromisoformat(NOW.replace("Z", "+00:00")) + timedelta(hours=hours)).isoformat().replace("+00:00", "Z")


class Counting(PN.FileGet):
    def __init__(self, *a, fail=None):
        super().__init__(*a)
        self.calls, self.fail = [], fail or {}

    def __call__(self, url):
        self.calls.append(url)
        if url in self.fail:
            raise self.fail[url]
        return super().__call__(url)


def feed(tmp_path, now, index=FR_INDEX, texts=FR_TEXTS, fail=None):
    get = Counting(FR.INDEX_URL, index, texts, fail=fail)
    out = tmp_path / "e.json"
    rc = PN.run_feed(FR.SOURCE_ID, FR.INDEX_URL, FR.LINK, FR.parse, FR.to_records, tmp_path / "s.json", now,
                     get=get, out=out, text_of=PN.file_text)
    return rc, json.loads(out.read_text()), get.calls


def test_a_scanned_notice_fails_once_then_stands_as_a_visible_barrier(tmp_path):
    rc, d, calls = feed(tmp_path, at(0))
    assert rc == 1 and d["ok"] is False and d["count"] == 9 and SCAN in calls
    assert d["meta"]["gap_ledger"][SCAN]["cause"] == "no-text-layer"
    rc, d, calls = feed(tmp_path, at(1))
    assert rc == 0 and d["ok"] is True and d["count"] == 9 and d["error"] is None
    assert SCAN not in calls                     # a confirmed scan is not fetched again within the week
    (b,) = d["meta"]["barriers"]
    assert b["barrier"] == "scanned image, no text layer" and b["documents"] == 1
    assert b["items"] == [{"url": SCAN, "label": "CSO-July21-2026.pdf", "first_seen": at(0), "standing": True,
                           "reason": "The notice is a scanned image with no text layer, so we cannot read its times or "
                                     "volume."}]
    assert "scanned image" in b["note"] and "We list it" in b["note"]
    assert list(d["meta"]["unread"]) == ["www.fremontohio.org/CSO-July21-2026.pdf"]   # still named
    rc, d, calls = feed(tmp_path, at(7 * 24 + 1))
    assert rc == 0 and SCAN in calls             # rechecked weekly


def test_a_scan_listed_by_the_run_before_the_ledger_stands_at_once(tmp_path):
    feed(tmp_path, at(0))
    out = tmp_path / "e.json"
    d = json.loads(out.read_text())
    d["meta"].pop("gap_ledger")                  # an events file written before the ledger
    out.write_text(json.dumps(d))
    rc, d, _ = feed(tmp_path, at(1))
    assert rc == 0 and d["meta"]["gap_ledger"][SCAN]["first_seen"] == at(0)


def test_a_new_unread_notice_beside_a_standing_scan_fails_the_run(tmp_path):
    feed(tmp_path, at(0))
    feed(tmp_path, at(1))
    index = FR_INDEX.replace("</ul>", f'<li><a href="{NEW}">x</a></li></ul>')
    rc, d, _ = feed(tmp_path, at(2), index=index, texts={**FR_TEXTS, NEW: "Agenda for Council"})
    assert rc == 1 and d["ok"] is False and "CSO-9-1-26.pdf" in d["error"]
    assert d["meta"]["gap_ledger"][NEW]["cause"] == "not-the-form" and d["meta"]["new_gaps"] == 1


def test_a_notice_in_a_form_the_reader_does_not_read_stands_after_three_runs_but_health_stays_false(tmp_path):
    index = FR_INDEX_TEXT_ONLY.replace("</ul>", f'<li><a href="{NEW}">x</a></li></ul>')
    texts = {**FR_TEXT_ONLY, NEW: "Agenda for Council"}
    codes = [feed(tmp_path, at(h), index=index, texts=texts)[:2] for h in range(3)]
    assert [rc for rc, _ in codes] == [1, 1, 0]
    d = codes[-1][1]
    assert d["ok"] is False and d["meta"]["gap_ledger"][NEW]["runs"] == 3 and "CSO-9-1-26.pdf" in d["error"]


def test_a_notice_whose_address_answers_404_is_source_side_and_a_connection_failure_is_not(tmp_path):
    index = FR_INDEX_TEXT_ONLY.replace("</ul>", f'<li><a href="{NEW}">x</a></li></ul>')
    rc1, _, _ = feed(tmp_path, at(0), index=index, texts=FR_TEXT_ONLY)          # FileGet: 404 for a missing text
    rc2, d, _ = feed(tmp_path, at(1), index=index, texts=FR_TEXT_ONLY)
    assert (rc1, rc2) == (1, 0) and d["ok"] is True
    assert d["meta"]["gap_ledger"][NEW]["cause"] == "http-404"
    assert d["meta"]["barriers"][0]["barrier"] == "address answers 404 (not found)"
    p = tmp_path / "b"
    p.mkdir()
    err = {NEW: requests.ConnectionError("refused")}
    codes = [feed(p, at(h), index=index, texts=FR_TEXT_ONLY, fail=err)[0] for h in range(2)]
    assert codes == [1, 1]                      # not confirmed at the source: three runs needed


def test_a_scan_whose_recheck_finds_text_is_read(tmp_path):
    feed(tmp_path, at(0))
    text = FR_TEXTS[next(u for u in FR_TEXTS if u.endswith("8-9-26-CSO-Notification.pdf"))]
    rc, d, _ = feed(tmp_path, at(7 * 24 + 1), texts={**FR_TEXTS, SCAN: text.replace("8/9/2026", "7/21/2026")})
    assert rc == 0 and d["ok"] is True and d["meta"]["barriers"] == [] and SCAN not in d["meta"]["gap_ledger"]
    assert any(r["source_url"] == SCAN for r in d["records"])
