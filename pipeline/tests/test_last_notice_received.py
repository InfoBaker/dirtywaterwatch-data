"""An e-mail notice list's last notice (ingest/operator_mail.py meta.last_notice_at, build.status.source_health): the
receipt of the last message read as a notice, never a sign-up message, an unverified or a failed one; absent while the
list has delivered none, so the Sources page prints no line for it."""
from __future__ import annotations

from datetime import UTC, datetime

from build import status as S
from ingest import operator_mail as O

NOW = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)


def meta(entries):
    spec = {"kind": "notices", "source_id": "example-list", "since": "2026-11-01T00:00:00Z"}
    return O.list_meta("example", spec, [{"_id": str(i), **e} for i, e in enumerate(entries)], {}, NOW, [], {})


def test_the_last_notice_is_the_last_message_read_as_a_notice():
    m = meta([{"received_at": "2026-12-24T14:00:00Z", "result": "notice"},
              {"received_at": "2026-12-25T17:40:00Z", "result": "notice"},
              {"received_at": "2026-12-26T09:00:00Z", "result": "account"},
              {"received_at": "2026-12-27T09:00:00Z", "result": "unverified"},
              {"received_at": "2026-12-27T10:00:00Z", "result": "failed"}])
    assert m["last_notice_at"] == "2026-12-25T17:40:00Z"
    assert m["last_message_at"] == "2026-12-27T10:00:00Z"


def test_a_list_that_has_delivered_no_notice_has_none():
    assert meta([{"received_at": "2026-12-26T09:00:00Z", "result": "account"}])["last_notice_at"] is None
    assert meta([])["last_notice_at"] is None


def test_the_feeds_health_carries_it_only_where_there_is_one():
    f = {"ok": True, "last_ok_at": "2026-12-28T11:00:00Z", "records": 0,
         "meta": {"last_notice_at": "2026-12-25T17:40:00Z"}}
    assert S.source_health("example-list", f, {}, NOW)["last_notice_at"] == "2026-12-25T17:40:00Z"
    for m in ({"last_notice_at": None}, {}, None):
        assert "last_notice_at" not in S.source_health("example-list", {**f, "meta": m}, {}, NOW)


def test_the_channel_texts_say_what_arrives_and_name_no_one_who_signed_up():
    import json
    import yaml
    from common import DATA_DIR
    alerts = yaml.safe_load((DATA_DIR / "sources" / "ma-swsc-springfieldalerts.yaml").read_text())
    assert "Aquasight's alert service" in alerts["access_detail"] and "not subscribed" not in alerts["access_detail"]
    rows = json.loads((DATA_DIR / "dischargers.json").read_text())
    (swsc,) = [r for r in rows if r.get("id") == "ma-springfield-wsc"]
    assert "Aquasight's alert service, received since Dec. 24, 2026" in swsc["notification_channel"]
    assert "not subscribed" not in swsc["notification_channel"]
    for sid in ("ma-holyoke-everbridge", "nh-manchester-cso-email"):
        text = yaml.safe_load((DATA_DIR / "sources" / f"{sid}.yaml").read_text())["access_detail"]
        assert "made by" not in text and "@dirtywaterwatch.org" not in text and "Subscribed" not in text, sid
