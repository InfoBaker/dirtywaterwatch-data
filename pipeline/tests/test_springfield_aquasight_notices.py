"""Springfield's notices by e-mail through Aquasight's alert service (data/mail-lists.json "springfield", 2026-12-28):
the sender check (the vendor's signature and both of the Commission's marks), the alias, the parser's version 2, and
add-only: a notice joins the map's or MassDEP's record of the same outfall and start to the minute, adds only its
publication time and citation, and is held and counted when no record matches.

Every message here is invented: the layout's labels, made-up names and figures, the marks the list requires."""
from __future__ import annotations

import copy
from datetime import UTC, datetime

from build import status as S
from ingest import ma_springfield_aquasight as MAP
from ingest import operator_mail as O
from ingest.mail import springfield as SP
from ingest.mail.message import parse_mail, verified
from mailfeed import read as R
from tests.mail_feed_world import cf, eml

NOW = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)
VENDOR = "Example Alerts <alerts@aquasight.io>"
MAP_ID = "ma-springfield-aquasight"


def spec() -> dict:
    return copy.deepcopy(O.load_lists()["springfield"])


def body(outfall="CSO012", start="12/24/2026 08:30 AM", end=None, permit=True, site=True) -> str:
    lines = [f"Permittee: Example Water Commission{' NPDES # MA0101613' if permit else ''}",
             f"Location: {outfall}",
             f"Map: {'springfieldalerts.com' if site else 'example.org'}",
             f"Time of discharge: {start}"]
    if end:
        lines.append(f"End of discharge: {end}")
    lines += ["Estimated volume: 1,000,000 Gallons",
              "The discharge has stopped." if end else "The discharge is ongoing.",
              "Affected Waterbodies: Connecticut River",
              "Affected communities: Example Town"]
    return "\n".join(lines) + "\n"


def message(text: str, frm: str = VENDOR, auth: str | None = None) -> bytes:
    return eml(frm, "list@x", "CSO Public Advisory", text, auth=auth if auth is not None else cf("aquasight.io"))


def entry(mid: str, received: str, text: str, list_id: str = "springfield", **kw) -> dict:
    row = {"id": mid, "received_at": received, "list_id": list_id, "raw_key": f"k/{mid}", "size": 1}
    e = R.read_message(message(text, **kw), row, spec(), None)
    return {**e, "_id": mid}


def map_row(rid: str, outfall: str, start: str, end: str | None, dup: str | None = None) -> dict:
    return {"event_id": f"{MAP_ID}:{rid}", "source_id": MAP_ID, "source_record_id": rid, "npdes_permit": "MA0101613",
            "outfall_id": outfall, "started_at": start, "ended_at": end, "status": "ended" if end else "ongoing",
            "duplicate_of": dup, "raw": {}}


def portal(pid: str, outfall: str, start: str) -> dict:
    return {"event_id": f"ma-massdep:{pid}", "source_record_id": pid, "npdes_permit": "MA0101613",
            "outfall_id": outfall, "started_at": start, "published_at": "2026-12-26T09:00:00-05:00",
            "parent_event_id": None, "status": "ongoing", "raw": {}}


def build(entries: list[dict], others: dict) -> tuple[list[dict], dict]:
    return O.build_list("springfield", spec(), entries, others, NOW, None)


# ---------------------------------------------------------------- the sender check

def test_the_vendors_signature_with_both_marks_is_platform_trust():
    mail = parse_mail(message(body()), "a", "2026-12-24T14:00:00Z", "springfield")
    assert verified(mail, spec())[0] == "platform"


def test_a_message_with_one_mark_only_is_refused():
    for text in (body(permit=False), body(site=False)):
        trust, how = verified(parse_mail(message(text), "a", "2026-12-24T14:00:00Z", "springfield"), spec())
        assert trust is None and "mark" in how


def test_another_sender_or_a_failed_signature_is_refused():
    other = parse_mail(message(body(), frm="Someone <someone@example.com>", auth=cf("example.com")), "a",
                       "2026-12-24T14:00:00Z", "springfield")
    assert verified(other, spec())[0] is None
    forged = parse_mail(message(body(), auth="mx.cloudflare.net; dkim=fail header.d=aquasight.io; dmarc=fail "
                                             "header.from=aquasight.io"), "a", "2026-12-24T14:00:00Z", "springfield")
    assert verified(forged, spec())[0] is None


def test_the_list_names_the_vendor_both_marks_adds_to_and_what_its_trust_rests_on():
    p = spec()["platform"]
    assert p["domains"] == ["aquasight.io"] and p["allow_platform_from"] is True
    assert p["body_marks"] == ["MA0101613", "springfieldalerts.com"] and p["header_marks"] == []
    assert p["adds_to"] == [MAP_ID, "ma-massdep"] and not p.get("stands_alone")
    assert "text" in p["trust_note"] and "never makes a record" in p["trust_note"]


def test_the_second_address_is_the_lists_alias_and_a_new_rule_reads_the_old_mail_again():
    lists = O.load_lists()
    assert R.resolve_list(lists, "springfieldalerts") == ("springfield", lists["springfield"])
    assert R.rule_of(lists["springfield"]).startswith("notices:springfield:2:")


# ---------------------------------------------------------------- the parser, version 2

def test_a_start_and_an_end_notice_are_read_with_the_maps_volume_words():
    start = entry("a", "2026-12-24T14:00:00Z", body())
    end = entry("b", "2026-12-25T00:00:00Z", body(end="12/24/2026 05:55 PM"))
    assert start["result"] == end["result"] == "notice" and start["trust"] == "platform"
    (s,), (e,) = start["records"], end["records"]
    assert s["outfall_id"] == "SPR012" and s["started_at"] == "2026-12-24T13:30:00Z" and s["status"] == "ongoing"
    assert e["ended_at"] == "2026-12-24T22:55:00Z" and e["status"] == "ended"
    assert s["raw"]["volume_method"] == SP.VOLUME_METHOD == MAP.VOLUME_METHOD


def test_the_end_notices_own_label_gives_the_end_alone():
    assert SP.labelled("End of discharge: 12/24/2026 05:55 PM\n", SP.L_END) == "12/24/2026 05:55 PM"
    assert SP.VERSION == 2


# ---------------------------------------------------------------- add-only

def twins_resend_and_end() -> list[dict]:
    """A start notice to both addresses, the same notice sent again hours later, and the end notice to both."""
    return [entry("s1", "2026-12-24T14:00:00.100Z", body()),
            entry("s1b", "2026-12-24T14:00:10.200Z", body(), list_id="springfieldalerts"),
            entry("s2", "2026-12-24T22:40:00.000Z", body()),
            entry("e1", "2026-12-25T00:05:00.000Z", body(end="12/24/2026 05:55 PM")),
            entry("e1b", "2026-12-25T00:05:09.000Z", body(end="12/24/2026 05:55 PM"), list_id="springfieldalerts")]


def test_twins_resends_and_the_end_notice_join_the_maps_record_once_each_at_the_earlier_time():
    row = map_row("71855", "SPR012", "2026-12-24T08:30:00-05:00", "2026-12-24T17:55:00-05:00")
    others = {MAP_ID: [row], "ma-massdep": []}
    before = copy.deepcopy(others)
    recs, meta = build(twins_resend_and_end(), others)
    assert len(recs) == 5 and {r["duplicate_of"] for r in recs} == {row["event_id"]}
    assert meta["linked_exact"] == 5 and meta["held_no_record"] == 0 and meta["records"] == 5
    assert others == before                                        # the map's record is not touched
    linked = S.linked_notices([row], {}, [S.added_notice(r) for r in recs])[row["event_id"]]
    assert [(n["notice"], n["published_at"]) for n in linked] == [("start", "2026-12-24T14:00:00.100Z"),
                                                                    ("end", "2026-12-25T00:05:00.000Z")]
    # its publication time and its citation, nothing of its start, end, volume or status
    assert all(set(n) == {"event_id", "source_id", "published_at", "notice"} for n in linked)


def test_an_end_notice_never_ends_a_record_the_map_shows_as_ongoing():
    row = map_row("9", "SPR012", "2026-12-24T08:30:00-05:00", None)
    recs, _ = build([entry("e1", "2026-12-25T00:05:00Z", body(end="12/24/2026 05:55 PM"))], {MAP_ID: [row]})
    assert recs[0]["duplicate_of"] == row["event_id"]
    assert row["status"] == "ongoing" and row["ended_at"] is None
    (n,) = S.linked_notices([row], {}, [S.added_notice(recs[0])])[row["event_id"]]
    assert "ended_at" not in n and "status" not in n and n["notice"] == "end"


def test_a_map_row_linked_to_the_portal_is_followed_to_the_record_shown():
    p = portal("p1", "SPR012", "2026-12-24T08:31:00-05:00")
    row = map_row("1", "SPR012", "2026-12-24T08:30:00-05:00", "2026-12-24T17:55:00-05:00", dup=p["event_id"])
    recs, _ = build([entry("s1", "2026-12-24T14:00:00Z", body())], {MAP_ID: [row], "ma-massdep": [p]})
    assert recs[0]["duplicate_of"] == p["event_id"]
    assert "ma-springfield-aquasight record 1" in recs[0]["raw"]["_link_basis"]


def test_the_portals_record_of_the_same_outfall_and_minute_is_used_when_the_map_has_none():
    p = portal("p1", "SPR012", "2026-12-24T08:30:00-05:00")
    recs, meta = build([entry("s1", "2026-12-24T14:00:00Z", body())], {MAP_ID: [], "ma-massdep": [p]})
    assert recs[0]["duplicate_of"] == p["event_id"] and meta["linked_exact"] == 1


def test_a_notice_with_no_record_is_held_counted_once_and_joins_when_the_record_appears():
    notices = [entry("s1", "2026-12-24T14:00:00Z", body()),
               entry("s1b", "2026-12-24T14:00:10Z", body(), list_id="springfieldalerts")]
    recs, meta = build(copy.deepcopy(notices), {MAP_ID: [], "ma-massdep": []})
    assert recs == [] and meta["held_no_record"] == 2 and meta["held_notices"] == 1 and meta["records"] == 0
    row = map_row("2", "SPR012", "2026-12-24T08:30:00-05:00", None)
    recs, meta = build(copy.deepcopy(notices), {MAP_ID: [row]})
    assert {r["duplicate_of"] for r in recs} == {row["event_id"]} and meta["held_no_record"] == 0


def test_no_tolerance_a_minute_apart_or_another_suffix_is_another_discharge():
    near = map_row("3", "SPR012", "2026-12-24T08:31:00-05:00", None)
    suffix = map_row("4", "SPR015A", "2026-12-24T08:30:00-05:00", None)
    recs, meta = build([entry("s1", "2026-12-24T14:00:00Z", body()),
                        entry("s2", "2026-12-24T14:00:00Z", body(outfall="CSO015"))], {MAP_ID: [near, suffix]})
    assert recs == [] and meta["held_no_record"] == 2


def test_a_notice_the_operators_own_domain_proves_still_only_adds():
    own = entry("o1", "2026-12-24T14:00:00Z", body(), frm="Commission <alerts@waterandsewer.org>",
                auth=cf("waterandsewer.org"))
    assert own["trust"] == "operator"
    recs, meta = build([own], {MAP_ID: []})
    assert recs == [] and meta["held_no_record"] == 1


def test_other_lists_linked_notices_are_unchanged():
    keep = {"event_id": "ma-massdep:p1", "source_id": "ma-massdep"}
    dup = {"event_id": "ma-holyoke-everbridge:h1:1", "source_id": "ma-holyoke-everbridge", "volume_gal": 5,
           "published_at": "2026-01-11T00:05:00Z", "raw": {"_channel": "email", "volume_method": "m"}}
    (n,) = S.linked_notices([keep, dup], {dup["event_id"]: keep["event_id"]})[keep["event_id"]]
    assert n["volume_gal"] == 5 and n["volume_method"] == "m" and "notice" not in n


# ---------------------------------------------------------------- no record of its own

def test_an_add_only_notice_is_no_record_of_its_source_and_no_public_record(tmp_path):
    import json
    from export import build as X
    row = map_row("71855", "SPR012", "2026-12-24T08:30:00-05:00", "2026-12-24T17:55:00-05:00")
    recs, _ = build(twins_resend_and_end()[:2], {MAP_ID: [row]})
    (tmp_path / "ma-swsc-cso-email.json").write_text(json.dumps(
        {"source_id": "ma-swsc-cso-email", "fetched_at": "2026-12-25T18:00:00Z", "ok": True, "records": recs}))
    files, events, _ = S.load_events(tmp_path, False, False)
    assert files["ma-swsc-cso-email"]["records"] == 0 and files["ma-swsc-cso-email"]["added_notices"] == 2
    # never an event: no window, place, rain start, count or chart of any consumer of load_events sees them
    assert events == []
    assert [n["event_id"] for n in S.ADDED_NOTICES] == [r["event_id"] for r in recs]
    assert all(set(n) == {"event_id", "source_id", "published_at", "notice", "duplicate_of"} for n in S.ADDED_NOTICES)
    kept, n = X.adds_only_out(recs + [row])               # and the export's own guard, should one ever reach it
    assert kept == [row] and n == 2


def test_an_added_notice_reaches_the_record_shown_once_at_its_earliest_time():
    p = portal("p1", "SPR012", "2026-12-24T08:31:00-05:00")
    row = map_row("1", "SPR012", "2026-12-24T08:30:00-05:00", "2026-12-24T17:55:00-05:00")
    recs, _ = build(twins_resend_and_end(), {MAP_ID: [row]})
    added = [S.added_notice(r) for r in recs]
    # the status build's own duplicates: the map row is shown as the portal's record
    linked = S.linked_notices([row, p], {row["event_id"]: p["event_id"]}, added)
    assert list(linked) == [p["event_id"]]
    assert [(n["notice"], n["published_at"]) for n in linked[p["event_id"]]] == [
        ("start", "2026-12-24T14:00:00.100Z"), ("end", "2026-12-25T00:05:00.000Z")]
    assert all(set(n) == {"event_id", "source_id", "published_at", "notice"} for n in linked[p["event_id"]])
    assert S.linked_notices([p], {}, added) == {}             # a record no longer there takes nothing


def test_every_message_needs_both_marks_the_operators_own_domain_included():
    own = "Commission <alerts@waterandsewer.org>"
    for text in (body(site=False), body(permit=False), body(permit=False, site=False)):
        mail = parse_mail(message(text, frm=own, auth=cf("waterandsewer.org")), "a", "2026-12-24T14:00:00Z",
                          "springfield")
        assert verified(mail, spec()) == (None, "a mark the list requires of every message is missing")
    mail = parse_mail(message(body(), frm=own, auth=cf("waterandsewer.org")), "a", "2026-12-24T14:00:00Z", "springfield")
    assert verified(mail, spec())[0] == "operator"
    assert spec()["platform"]["marks_every_message"] is True
