"""Holyoke's averages and repeated notices (2026-12-30).

1. The figure on a Holyoke notice is the outlet's three-year average per overflow, by the notice's own sentence: it is
   carried apart (raw.average_volume), never as the discharge's volume (ingest/mail/ma_common.apply_average_volume,
   applied by the refresh in ingest/operator_mail.build_list).
2. An outlet's repeated Active notices with no Ceased notice between them are one discharge (operator_mail.link_chains,
   ACTIVE_AGAIN_HOURS), per notice location.

The notice sequences below are the public notices' own times, states, locations and figures (the city's e-mail
notices of Dec. 5 and Dec. 28 to 30, 2026, and MassDEP's portal record HOL018 of Dec. 5); nothing else of a message is
used."""
from __future__ import annotations

import copy
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from ingest import operator_mail as O
from ingest.mail.ma_common import apply_average_volume

TZ = ZoneInfo("America/New_York")
PERMIT = "MA0101630"
METHOD = ("The estimated volume is calculated by taking the total overflow volume for the last 3 years and dividing "
          "by the total number of overflow event for the last 3 years.")
SPEC = {"kind": "notices", "parser": "holyoke", "source_id": "ma-holyoke-everbridge", "operator": "ma-holyoke",
        "npdes_permit": PERMIT, "outfall_prefix": "HOL", "town": "HOLYOKE",
        "platform": {"domains": ["everbridge.net"], "allow_platform_from": True,
                     "body_marks": [PERMIT, "453003085611624"], "header_marks": [], "stands_alone": True},
        "since": "2026-11-17T01:00:00Z"}
NUM = {"CSO 018": (18, ""), "CSO 018B": (18, "B"), "CSO 018_1": (18, ""), "CSO 020": (20, ""), "CSO 009": (9, ""),
       "CSO 021B": (21, "B")}


def utc(local: str) -> str:
    """'12-28 10:15' (Holyoke's clock, 2026) -> ISO UTC."""
    d = datetime.strptime(f"2026-{local}", "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


_n = [0]


def notice(loc: str, state: str, local: str, gal: int, *, received: str | None = None, partly=False,
           method: str | None = METHOD, trust="platform") -> dict:
    """A record as ma_record makes it from a Holyoke notice (unplaced, as the inbox holds it)."""
    _n[0] += 1
    t = utc(local)
    num, suf = NUM[loc]
    raw = {"_channel": "email", "_list": "holyoke", "_inbound_id": f"m{_n[0]}", "_received_at": received or t,
           "_notice_state": state, "_outfall_key": num, "_outfall_suffix": suf, "location": loc, "_trust": trust}
    if method:
        raw["volume_method"] = method
    if partly:
        raw["partly_treated"] = True
    return {"event_id": f"ma-holyoke-everbridge:m{_n[0]}:1", "source_id": "ma-holyoke-everbridge",
            "npdes_permit": PERMIT, "outfall_id": loc, "event_type": "cso",
            "status": "ongoing" if state in ("active", "update") else "ended",
            "started_at": t if state != "ceased" else None, "ended_at": t if state == "ceased" else None,
            "published_at": received or t, "volume_gal": gal, "volume_text": f"{gal:,}",
            "estimate_flag": "estimated", "duplicate_of": None, "parent_event_id": None, "raw": raw}


def entries(recs: list[dict]) -> list[dict]:
    return [{"_id": r["raw"]["_inbound_id"], "received_at": r["raw"]["_received_at"], "result": "notice",
             "trust": "platform", "note": None, "records": [r]} for r in recs]


NOW = datetime(2026, 12, 30, 18, 0, tzinfo=UTC)


# ---------------------------------------------------------------- 1. the average leaves the volume

def test_the_average_moves_out_of_the_volume_with_its_sentence_and_years():
    r = notice("CSO 020", "active", "12-28 10:15", 190186)
    assert apply_average_volume(r) == "average"
    assert (r["volume_gal"], r["volume_text"], r["estimate_flag"]) == (None, None, "unknown")
    assert r["raw"]["average_volume"] == {"gallons": 190186, "text": "190,186", "years": 3, "method": METHOD}
    assert r["raw"]["volume_method"] == METHOD                  # left as the notice gave it


def test_moving_the_average_is_idempotent():
    r = notice("CSO 009", "active", "12-28 10:15", 5246440, partly=True)
    apply_average_volume(r)
    once = copy.deepcopy(r)
    assert apply_average_volume(r) == "average" and r == once


def test_a_figure_without_the_sentence_stays_a_volume_and_is_counted():
    r = notice("CSO 020", "active", "12-28 10:15", 190186, method=None)
    assert apply_average_volume(r) == "volume"
    assert (r["volume_gal"], r["estimate_flag"]) == (190186, "estimated") and "average_volume" not in r["raw"]
    other = notice("CSO 020", "active", "12-28 11:15", 1000, method="The volume was measured by a flow meter.")
    assert apply_average_volume(other) == "volume" and other["volume_gal"] == 1000
    # another number of years is read as written
    five = notice("CSO 020", "active", "12-28 12:15", 7, method=METHOD.replace("3 years", "5 years"))
    apply_average_volume(five)
    assert five["raw"]["average_volume"]["years"] == 5


def test_build_list_moves_every_average_and_counts_both_kinds():
    recs = [notice("CSO 020", "active", "12-28 10:15", 190186), notice("CSO 020", "active", "12-28 10:55", 190186),
            notice("CSO 021B", "active", "12-28 10:20", 225192, method=None)]
    out, meta = O.build_list("holyoke", SPEC, entries(recs), {}, NOW, None)
    assert meta["average_volumes"] == 2 and meta["volumes_without_average_method"] == 1
    assert sum(r["volume_gal"] or 0 for r in out) == 225192          # only the figure without the sentence
    again, meta2 = O.build_list("holyoke", SPEC, entries(out), {}, NOW, None)
    assert meta2["average_volumes"] == 2 and [r["raw"].get("average_volume") for r in again] == \
        [r["raw"].get("average_volume") for r in out]
