"""Operators' e-mail notices -> data/build/events/<list's source>.json, one file per notice list (data/mail-lists.json).

Where the records come from (since 2026-11-18)
  This repository's token reaches R2 objects in dirtywaterwatch-data only, so the refresh no longer reads the mail. The
  private site repository's mail-feed job (its .github/workflows/mail-feed.yml, hourly, with the site's own token)
  runs this repository's pipeline/mailfeed/read.py: it reads the site's mail index and the archived messages, checks
  each sender, parses each notice in memory and writes, per notice list, the parsed records and each message's result
  to the bucket dirtywaterwatch-data, inbox/mail/<list's source id>.json (pipeline/inbox.py; the layout is in
  mailfeed/read.py and in the site repository's docs/mail-feed.md). No raw message, subject, address or body reaches
  this repository, its bucket or its log.
  This step, in the hourly refresh, reads each list's file through R2's S3 endpoint, places the Massachusetts records
  with ma_massdep's lookups of this run (ingest/mail/ma_common.apply_place), applies the one-event rules below, holds
  back what only a platform proves, checks for a quiet list, and writes the events file as before the split; for the
  same mail it writes the same records (tests/test_mail_feed_split.py).

An inbox that cannot be used (meta.inbox says which)
  No file, a file that cannot be read, one not in the expected form (any entry or record malformed, or another list's
  file: Astra review 2026-11-18 P2-4), one written more than INBOX_MAX_AGE_H hours ago, one whose read failed in the
  private job, or one holding messages not read yet or whose fetch failed (review P1-1): the list keeps its previous
  records and its health is false with the reason (common.write_events ok=False). A list is never emptied for want of a
  file or by a partial read. The reason saved is this module's sentence or a fixed category, never the file's words
  (review P1-3).

One event, not two
  A Massachusetts notice and MassDEP's portal record of the same overflow (same permit, same outfall number, starts
  within 3 hours) are one event: every e-mail record of that notice chain becomes duplicate_of the portal's shown
  record (the one no later portal record replaces), so the portal's record keeps the map and the e-mail's facts it
  lacks (the cessation time, an estimated volume, the operator's average per overflow) are attached to it by the status
  build (linked_notices). A chain is one overflow at one notice location: the Active notices an outlet sends each time
  it activates again, with no Ceased notice between them and none more than ACTIVE_AGAIN_HOURS after the one before,
  are one chain (link_chains); a portal family may take one chain per location of its outfall number (link_portal).
  A figure the notice calls an average per overflow is carried apart from the volume (ma_common.apply_average_volume).
  Manchester's e-mails repeat the city's page posts (ingest.nh_permittees): each becomes the duplicate of its post.
  This module runs after ma_massdep and nh_permittees (sorted order) and reads their events files of the same run.
  A message proven only by a shared sending platform (raw._trust "platform", Holyoke's Everbridge) may add to another
  source's record of the same discharge and never stands alone: its chain is held back unless linked as a duplicate;
  except on a list whose platform entry sets stands_alone (with at least one mark of the operator), where it does.
  A list whose platform entry names adds_to (Springfield, 2026-12-28: its notices come from the vendor that runs its
  CSO map) only adds: each notice, whatever its sender check proved, joins the record of the same outfall (number and
  suffix) and the same start, to the minute, that the first of those sources holds (link_exact), as that record's
  duplicate; it adds its publication time and its citation, never a start, an end, a volume or a status
  (build.status.linked_notices). A notice no record matches is held and counted, and joins when the record appears.

A list that goes quiet (meta.quiet; the status build lists it as a stale reason)
  Lists that send only when something happens are checked against another source that sees the same operator: a
  portal notice (or Manchester page post) that started after the sign-up, published 6 hours or more ago, with nothing
  from the list since an hour before its start, means the list is not reaching us. A list of regular releases (CT
  DEEP's press list, weekly at least) is quiet after max_quiet_days without a message.

Usage (from pipeline/):  python -m ingest.operator_mail      (DWW_INBOX_DIR=<folder> reads local copies of inbox/)
"""
from __future__ import annotations

import copy
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import inbox
from common import DATA_DIR, EVENTS_DIR, read_json, write_events
from ingest.mail import PARSERS
from ingest.mail.ma_common import apply_average_volume, apply_ceased_time, apply_place
from ingest.mail.message import outfall_number, parse_iso

LISTS_FILE = DATA_DIR / "mail-lists.json"
INBOX_PREFIX = "inbox/mail/"
INBOX_SCHEMA = 1
INBOX_MAX_AGE_H = 3             # an older file keeps the list's previous records (the job runs hourly)
PORTAL_LINK_HOURS = 3           # ma_massdep's own rule for a notice and its verified report
CHAIN_HOURS = 72                # a Ceased notice closes the open notice of its outfall that started at most this long before
QUIET_GRACE_H = 6               # a cross-check notice counts once it was published this long ago
QUIET_LEAD_H = 1                # ... and the list said nothing from an hour before its start


def load_lists(path: Path = LISTS_FILE) -> dict:
    return (read_json(path, {}) or {}).get("lists") or {}


def ma_context(lists: dict) -> dict:
    """ingest.ma_massdep's lookups for the Massachusetts lists: the CSOs layer as its last run cached it (never
    fetched here), the ECHO registry, the waterbody crosswalk and the water names. A missing input leaves that
    lookup empty: the status build still places a record by its water's name."""
    if not any(s.get("outfall_prefix") for s in lists.values()):
        return {}
    from ingest import ma_massdep as M
    ctx = {}
    for key, fn in (("echo", M.load_echo), ("crosswalk", M.load_crosswalk), ("waters", M.load_waters)):
        try:
            ctx[key] = fn()
        except Exception as e:  # noqa: BLE001
            print(f"operator_mail: {key} lookup not loaded ({type(e).__name__})", file=sys.stderr)
    ctx["layer"] = (read_json(M.LAYER_CACHE, {}) or {}).get("outfalls") or {}
    return ctx


# ---------------------------------------------------------------- linking

def _t(r: dict, *keys) -> datetime | None:
    for k in keys:
        v = parse_iso(r.get(k))
        if v:
            return v
    return None


RESEND_MINUTES = 10             # two notices of one outfall this close in their stated time are one notice sent twice
ACTIVE_AGAIN_HOURS = 12         # a later Active notice of an open chain within this of its latest notice is the same discharge
ACTIVE_AGAIN_BASIS = "a later notice for this outlet, grouped with the earlier one: we received no end notice between them"
CLOSING_BASIS = "a Ceased notice for the outfall's open notice"
RESEND_BASIS = "the same outfall and start as the earlier notice (an update or a re-send)"
CEASED_RESEND_BASIS = "the same cessation as the earlier Ceased notice (a re-send)"
LATER_CEASED_BASIS = ("a later Ceased notice for this outlet, grouped with the earlier one: we received no Active notice "
                      "between them")
CHAIN_START_BASIS = "the time of the first notice we grouped for this outlet, {}"
CEASED_START_BASIS = "the start of the earlier notice {}"


def _own_start(r: dict) -> datetime | None:
    """The time a notice itself states as the start: raw._notice_time when a chain gave the record its first start
    (link_chains), else started_at."""
    return parse_iso((r.get("raw") or {}).get("_notice_time")) or _t(r, "started_at")


def _activity(r: dict) -> datetime | None:
    """The latest moment a record shows the overflow still going: its stated start or, for an update, its receipt."""
    ts = [t for t in (_own_start(r), parse_iso((r.get("raw") or {}).get("_received_at"))) if t]
    return max(ts) if ts else None


def _chain_moment(r: dict) -> datetime | None:
    """The moment a notice shows its discharge going, for the 12-hour rule: its own stated time; for an update ("Active
    for 8 hours", which restates the start) the later of that and its receipt, since an update says the discharge is
    active when it is sent. A plain Active notice received late counts by its stated time (Astra 2026-12-30 P1-1)."""
    s = _own_start(r)
    if r["raw"].get("_notice_state") == "update":
        rec = parse_iso(r["raw"].get("_received_at"))
        return max(x for x in (s, rec) if x) if (s or rec) else None
    return s


def notice_location(r: dict) -> tuple | None:
    """The notice location a chain is kept per: the permit, the outfall number and suffix, the location as the notice
    names it (outfall_id: "CSO 018_1" reads as number 18 with no suffix, the same as "CSO 018", so the name tells them
    apart) and the "Partly Treated" mark (raw.partly_treated). None for a record with no outfall number."""
    raw = r.get("raw") or {}
    if raw.get("_outfall_key") is None:
        return None
    name = re.sub(r"\s+", " ", str(r.get("outfall_id") or "")).strip().upper()
    return (r.get("npdes_permit"), raw.get("_outfall_key"), raw.get("_outfall_suffix") or "", name,
            bool(raw.get("partly_treated")))


def unlink_starts(r: dict) -> None:
    """Undo what link_chains wrote to a record's start (a chain's first start, a Ceased notice's inherited start), so
    linking the full record set it produced again gives the same result."""
    raw = r.get("raw") or {}
    basis = str(raw.get("_started_at_basis") or "")
    if raw.get("_notice_time"):
        r["started_at"] = raw.pop("_notice_time")
        raw.pop("_started_at_basis", None)
    elif basis.startswith(CEASED_START_BASIS.format("")) and raw.get("_notice_state") == "ceased":
        r["started_at"] = None
        raw.pop("_started_at_basis", None)


def rebasis(r: dict, parent: dict | None) -> None:
    """After a record is re-parented (after_portal_end, the platform hold in build_list), its raw._link_basis says
    what it now is to its new parent, in link_chains' words; none when it has no parent (Astra 2027-01-01 P1-1)."""
    raw = r["raw"]
    if parent is None:
        raw.pop("_link_basis", None)
        return
    st, pst = raw.get("_notice_state"), (parent.get("raw") or {}).get("_notice_state")
    if st == "ceased" and pst == "ceased":
        e, pe = _t(r, "ended_at"), _t(parent, "ended_at")
        resend = e is not None and pe is not None and abs((e - pe).total_seconds()) <= RESEND_MINUTES * 60
        raw["_link_basis"] = CEASED_RESEND_BASIS if resend else LATER_CEASED_BASIS
    elif st == "ceased":
        raw["_link_basis"] = CLOSING_BASIS
    else:
        s, ps = _own_start(r), _own_start(parent)
        same = s is not None and ps is not None and abs((s - ps).total_seconds()) <= RESEND_MINUTES * 60
        raw["_link_basis"] = RESEND_BASIS if same else ACTIVE_AGAIN_BASIS


def link_chains(records: list[dict]) -> None:
    """Within one list: the notices of one overflow at one notice location (notice_location) form a chain (Active, the
    Active notices sent each time the outlet activates again, its 8-hour updates and re-sends, then Ceased and any
    re-send of the Ceased), each the child of the one before, so the newest is the record shown.

    An Active notice or an update joins the location's open chain (no Ceased notice closed it) when its stated time is
    within RESEND_MINUTES of the newest notice's (a re-send or an update) or within ACTIVE_AGAIN_HOURS, before or
    after, of the chain's latest moment (_chain_moment: the latest stated time, or an update's receipt; a notice
    stating a time more than 12 hours before it, a late-delivered message, starts a chain of its own): Holyoke sends an Active notice with a new "Time of
    discharge" each time an outlet activates again, and one Ceased notice when it stops. Basis for 12 hours: the
    regulation's eight-hour update (314 CMR 16.04) is the longest a continuing discharge goes without a notice by rule;
    over the city's 534 notices to Dec. 30, 2026 (105 runs from a first Active notice to a Ceased notice), the 293 gaps
    between consecutive Active notices inside a run have a median of 40 minutes, a 90th percentile of 180, a 99th of
    485 (the eight-hour update) and a largest of 590; 12 hours is one and a half update intervals. A notice later
    than that starts a new chain, so a lost Ceased notice does not merge two storms. MassDEP's portal holds one Public
    Notification Report per outlet number per storm, its start the first Active notice's time to the minute (Dec. 5
    and Dec. 7, 2026).

    A joined notice whose own time is not the chain's first start takes the first start as started_at; its own time is
    kept in raw._notice_time and raw._started_at_basis names the first notice. A Ceased notice takes the chain's start
    from the earlier notice (the operator's own start). A Ceased notice closes the open chain when its end is no
    earlier than the newest notice's own time and within CHAIN_HOURS of that notice's latest moment; a second Ceased
    notice with the same end (RESEND_MINUTES) joins the closed chain. raw._chain names the chain's first record.

    A later Ceased notice (2027-01-01): a Ceased notice that finds no open chain and is no re-send joins the chain a
    Ceased notice closed last, as the child of that notice (raw._link_basis LATER_CEASED_BASIS), so the newest is the
    record shown and the run's end is the later time, when all four hold:
      1. the earlier Ceased notice (or one that joined it) is the location's previous notice in the order of work (no
         Active notice or update between them);
      2. its end is later than the earlier Ceased notice's end by more than nothing and at most ACTIVE_AGAIN_HOURS;
      3. its end is no earlier than the run's latest moment (_chain_moment: an update counted by its receipt), so it
         never ends activity an update showed (Astra 2027-01-01 P1-2);
      4. its end is within CHAIN_HOURS of the own stated time of the run's newest Active notice or update (the time the
         status windows of the ongoing record count from), so the ongoing record's seven days of red outlast the
         48 hours after that end when the platform hold keeps the run ongoing (Astra P1-3).
    A lone earlier Ceased notice (one that closed no run) has no run: 3 and 4 do not apply. Otherwise the later
    Ceased notice stands alone as before; the later end keeps the post-discharge period longer, never shorter. Measured on the
    city's 540 notices to Jan. 1, 2027: eight times at other locations than CSO 009 (CSO 007 twice, CSO 018B, CSO 018_1
    three times, CSO 021, CSO 021B) a second Ceased notice stated an end 10 to 175 minutes after the Ceased notice that
    closed the run, received later (up to a day), the same figure, no Active notice between; a run's Ceased time follows
    its last Active notice by a median of 245 minutes over 96 runs (the same median over 106 once CSO 009's Ceased
    times are read as ends), so 12 hours (the limit a notice already has for belonging to a run) adds no new number. The order of work is by stated time (an end for a Ceased notice), so of two
    Ceased notices the one stating the earlier end closes the run whichever was received first. A Ceased notice further
    than 12 hours after the earlier one, or with an Active notice or update between, stands alone (or closes the new
    run) as before.
    A Ceased notice proven by the operator's own domain ends the whole run it closes, every Active notice of it
    included (intended, coordinator 2026-12-30: the run is one discharge and that notice is its end); one proven only
    by a shared platform is held by build_list and ends nothing. (Astra mail review 2026-11-17 P1-9.)

    Linking is made afresh each run from the inbox's records (build_list resets the links and the starts it wrote,
    unlink_starts): run on the full record set it produced, link_chains and link_portal give the same result.
    build_list's returned records are not an input (the notices it holds back are not among them)."""
    groups = defaultdict(list)
    for r in records:
        groups[notice_location(r)].append(r)
    for key, rs in groups.items():
        if key is None:
            for r in rs:
                r["raw"]["_chain"] = r["event_id"]
            continue
        rs.sort(key=lambda r: (_own_start(r) or _t(r, "ended_at") or datetime.max.replace(tzinfo=UTC),
                               r["raw"].get("_received_at") or "", r["event_id"]))
        head = None                  # the newest record of the open chain
        closed = None                # the newest record of the chain a Ceased notice closed last
        first = None                 # the open chain's first record
        latest = None                # the open chain's latest moment (_chain_moment)
        prev = None                  # the location's previous notice in the order of work
        run_latest = run_newest = None  # the closed run's latest moment and its newest Active/update's own time
        for r in rs:
            st = r["raw"].get("_notice_state")
            s, e = _own_start(r), _t(r, "ended_at")
            open_ = head is not None and head["status"] == "ongoing"
            hs = _own_start(head) if head else None
            act = _activity(head) if head else None

            def join(parent, why):
                r["parent_event_id"] = parent["event_id"]
                r["raw"]["_chain"] = parent["raw"]["_chain"]
                r["raw"]["_link_basis"] = why
                if not r.get("started_at") and parent.get("started_at"):
                    r["started_at"] = parent["started_at"]
                    r["raw"]["_started_at_basis"] = CEASED_START_BASIS.format(parent["event_id"])
            if st in ("active", "update") and s is not None:
                if open_ and hs and abs((s - hs).total_seconds()) <= RESEND_MINUTES * 60:
                    join(head, RESEND_BASIS)
                elif open_ and latest and abs((s - latest).total_seconds()) <= ACTIVE_AGAIN_HOURS * 3600:
                    join(head, ACTIVE_AGAIN_BASIS)
                else:
                    r["raw"]["_chain"] = r["event_id"]
                    first, latest = r, None
                if first is not r and first.get("started_at") and _t(first, "started_at") != s:
                    r["raw"]["_notice_time"] = r["started_at"]
                    r["started_at"] = first["started_at"]
                    r["raw"]["_started_at_basis"] = CHAIN_START_BASIS.format(first["event_id"])
                a = _chain_moment(r)
                latest = max(x for x in (latest, a) if x) if (latest or a) else None
                head = r
            elif st == "ceased" and e is not None and open_ and hs and hs <= e \
                    and act and e <= act + timedelta(hours=CHAIN_HOURS):
                join(head, CLOSING_BASIS)
                run_latest, run_newest = latest, hs
                head, closed = r, r
            elif st == "ceased" and e is not None and closed is not None and _t(closed, "ended_at") \
                    and abs((e - _t(closed, "ended_at")).total_seconds()) <= RESEND_MINUTES * 60:
                join(closed, CEASED_RESEND_BASIS)
                closed = r
                if head is not None and head["raw"].get("_chain") == r["raw"]["_chain"]:
                    head = r
            elif st == "ceased" and e is not None and closed is not None and prev is closed \
                    and _t(closed, "ended_at") and timedelta(0) < e - _t(closed, "ended_at") \
                    <= timedelta(hours=ACTIVE_AGAIN_HOURS) \
                    and (run_latest is None or e >= run_latest) \
                    and (run_newest is None or e - run_newest <= timedelta(hours=CHAIN_HOURS)):
                join(closed, LATER_CEASED_BASIS)
                closed = r
                if head is not None and head["raw"].get("_chain") == r["raw"]["_chain"]:
                    head = r
            else:
                r["raw"]["_chain"] = r["event_id"]
                head = r if st != "ceased" else None
                if st == "ceased":
                    closed = r
                    run_latest = run_newest = None
                else:
                    first, latest = r, _chain_moment(r)
            prev = r


def portal_families(portal: list[dict], permit: str) -> list[dict]:
    """MassDEP's records of one permit grouped by overflow: a notice, its Ceased updates and its Verified Data Report
    (linked by parent_event_id in ingest.ma_massdep), each family with its outfall number, its start (the root's own,
    else inherited through the chain, as build.status.resolve_revisions does) and the record it shows (the member no
    later member replaces; the newest published if several)."""
    by_id = {p["event_id"]: p for p in portal if p.get("npdes_permit") == permit}
    replaced = set()
    for p in by_id.values():
        par = p.get("parent_event_id")
        if par in by_id and par != p["event_id"] and (p.get("started_at") or p.get("status", "unknown") != "unknown"):
            replaced.add(par)

    def root(eid, depth=0):
        par = by_id[eid].get("parent_event_id")
        return root(par, depth + 1) if par in by_id and par != eid and depth < 50 else eid
    fams = defaultdict(list)
    for eid in by_id:
        fams[root(eid)].append(by_id[eid])
    out = []
    for rid, members in fams.items():
        start = next((_t(m, "started_at") for m in [by_id[rid]] + members if m.get("started_at")), None)
        num, _ = outfall_number(by_id[rid].get("outfall_id"))
        if start is None or num is None or any(m.get("duplicate_of") for m in members):
            continue
        shown = [m for m in members if m["event_id"] not in replaced] or members
        target = max(shown, key=lambda m: ((_t(m, "published_at") or datetime.min.replace(tzinfo=UTC)), m["event_id"]))
        out.append({"root": rid, "start": start, "num": num, "target": target})
    return out


def link_portal(records: list[dict], portal: list[dict], permit: str | None) -> int:
    """Each e-mail chain to MassDEP's record of the same overflow: same permit and outfall number, starts within
    PORTAL_LINK_HOURS; the closest pairs are taken first. A portal family takes at most one chain per notice location
    of its outfall number (the portal's HOL018 holds one report per storm for the city's CSO 018, CSO 018B and
    CSO 018_1 alike) and a chain joins one family only, so a second overflow at the same location is never folded into
    the first (Astra mail review 2026-11-17 P1-7, P1-8). Every record of a linked chain becomes duplicate_of the
    family's shown record, except notices later than the end that record gives (after_portal_end), which stand as a
    chain of their own (coordinator, 2026-12-30)."""
    if not permit:
        return 0
    fams = portal_families(portal, permit)
    chains = defaultdict(list)
    for r in records:
        chains[r["raw"].get("_chain") or r["event_id"]].append(r)
    pairs = []
    for cid, rs in chains.items():
        root = next((r for r in rs if r["event_id"] == cid), rs[0])
        s = _t(root, "started_at") or next((_t(r, "started_at") for r in rs if r.get("started_at")), None)
        key = root["raw"].get("_outfall_key")
        if s is None or key is None:
            continue
        for f in fams:
            if f["num"] == key:
                gap = abs((f["start"] - s).total_seconds())
                if gap <= PORTAL_LINK_HOURS * 3600:
                    pairs.append((gap, cid, f["root"], f, notice_location(root)))
    pairs.sort(key=lambda x: (x[0], x[1], x[2]))
    used_c, used_f, n = set(), set(), 0
    for gap, cid, frid, f, loc in pairs:
        if cid in used_c or (frid, loc) in used_f:
            continue
        if len(late_notices(chains[cid], f["target"])) == len(chains[cid]):
            continue        # every notice is later than the family's end: no slot is taken, the chain tries its next
            #                 family and the family stays free (Astra 2026-12-30 P2-5)
        used_c.add(cid)
        used_f.add((frid, loc))
        best = f["target"]
        late = after_portal_end(chains[cid], best)
        for r in chains[cid]:
            if r["event_id"] in late:
                continue
            r["duplicate_of"] = best["event_id"]
            r["raw"]["_link_basis"] = "; ".join(x for x in (r["raw"].get("_link_basis"), (
                f"the same overflow as the MassDEP portal record {best.get('source_record_id')}: same permit and "
                f"outfall number, starts {round(gap / 60)} min apart")) if x)
            n += 1
    return n


AFTER_PORTAL_END_BASIS = "a notice for this outlet after the end in MassDEP's record"


def portal_end(target: dict) -> datetime | None:
    """The moment MassDEP's shown record gives for the end of the discharge: its ended_at, else the bound the status
    build uses for an ended portal record with no end time (raw._ended_before with time_precision "bound": the ceased
    report's publication, ingest.ma_massdep.bound_ceased; build.status event windows); None when the record is not
    ended or gives neither."""
    if target.get("status") != "ended":
        return None
    end = _t(target, "ended_at")
    if end is None and target.get("time_precision") == "bound":
        end = parse_iso((target.get("raw") or {}).get("_ended_before"))
    return end


def _notice_moment(r: dict) -> datetime | None:
    """A notice's own time: an Active notice's stated start (raw._notice_time or started_at); an update's receipt
    when later (it says the discharge is active when it is sent; coordinator 2026-12-30); a Ceased notice's end."""
    if r["raw"].get("_notice_state") == "ceased":
        return _t(r, "ended_at") or (None if r["raw"].get("_started_at_basis") else _t(r, "started_at"))
    return _chain_moment(r)


def late_notices(chain: list[dict], target: dict) -> list[dict]:
    """The notices of a chain later than the end the portal record gives (portal_end); [] when it gives none. Pure."""
    end = portal_end(target)
    if end is None:
        return []
    return [r for r in chain if (_notice_moment(r) or datetime.min.replace(tzinfo=UTC)) > end]


def after_portal_end(chain: list[dict], target: dict) -> set[str]:
    """The notices of a chain later than the end in MassDEP's record it would join (portal_end): a run can still be
    going when the portal's ceased report is published. They are not made duplicates; they stand as a chain of their
    own: the first has no parent, its own id as raw._chain, its own time as started_at and the basis
    AFTER_PORTAL_END_BASIS; the later ones take its start, as in any chain. Parent links never cross the split
    either way. Returns their ids (empty when the record is ongoing or gives no end and no bound)."""
    late = late_notices(chain, target)
    if not late:
        return set()
    late.sort(key=lambda r: (_notice_moment(r), r["raw"].get("_received_at") or "", r["event_id"]))
    ids = {r["event_id"] for r in late}
    # the notices that join keep no link into the ones kept out (Astra pass 2, P1): a joining notice whose parent is
    # kept out points to its nearest earlier joining notice, else none, so no joining notice replaces a standing one;
    # if the chain's first notice is kept out, the earliest joining notice names the joining part
    by_id = {r["event_id"]: r for r in chain}
    joining = [r for r in chain if r["event_id"] not in ids]
    for r in joining:
        par, seen = r.get("parent_event_id"), set()
        while par in ids and par not in seen:
            seen.add(par)
            par = by_id[par].get("parent_event_id")
        if par != r.get("parent_event_id"):
            rebasis(r, by_id.get(par))
        r["parent_event_id"] = par
    if joining and joining[0]["raw"].get("_chain") in ids:
        root = min(joining, key=lambda r: (_notice_moment(r) or datetime.max.replace(tzinfo=UTC), r["event_id"]))
        for r in joining:
            r["raw"]["_chain"] = root["event_id"]
            if r is root:
                r["parent_event_id"] = None
    first = late[0]
    unlink_starts(first)
    first["parent_event_id"] = None
    first["raw"]["_chain"] = first["event_id"]
    first["raw"]["_link_basis"] = AFTER_PORTAL_END_BASIS
    for r in late[1:]:
        r["raw"]["_chain"] = first["event_id"]
        if r.get("parent_event_id") not in ids:
            r["parent_event_id"] = first["event_id"]
            rebasis(r, first)
        unlink_starts(r)
        if r["raw"].get("_notice_state") == "ceased":
            if not r.get("started_at") and first.get("started_at"):
                r["started_at"] = first["started_at"]
                r["raw"]["_started_at_basis"] = CEASED_START_BASIS.format(r["parent_event_id"])
        elif first.get("started_at") and _t(r, "started_at") != _t(first, "started_at"):
            r["raw"]["_notice_time"] = r["started_at"]
            r["started_at"] = first["started_at"]
            r["raw"]["_started_at_basis"] = CHAIN_START_BASIS.format(first["event_id"])
    return ids


def _minute(t: datetime | None) -> datetime | None:
    return t.astimezone(UTC).replace(second=0, microsecond=0) if t is not None else None


def adds_to(spec: dict) -> list[str]:
    """The sources a list's notices only add to (spec.platform.adds_to), in order; [] for a list whose notices may
    stand as records."""
    v = (spec.get("platform") or {}).get("adds_to")
    return [s for s in v if isinstance(s, str) and s] if isinstance(v, list) else []


def link_exact(records: list[dict], others: dict, spec: dict) -> int:
    """An add-only list's notices to the record of the same discharge: same permit, the same outfall id (number and
    suffix: the notice's CSO015A is the map's SPR015A) and the same start to the minute, in the first source of
    spec.platform.adds_to that holds one (no tolerance: on Dec. 24 and 25, 2026, all 48 notices met their map record at
    the same minute). A source record that is itself another's duplicate (a map row linked to MassDEP's portal) is
    followed to the record shown. For MassDEP's portal the family's root start and shown record are used
    (portal_families). Twins, re-sends and the end notice of one discharge all join the same record. Returns the
    number linked; the others keep duplicate_of None and are held by build_list."""
    permit = spec.get("npdes_permit")
    every = {}
    for sid in adds_to(spec):
        for r in others.get(sid) or []:
            if isinstance(r, dict) and isinstance(r.get("event_id"), str):
                every.setdefault(r["event_id"], r)

    def shown(r):
        seen = set()
        while r.get("duplicate_of") in every and r["event_id"] not in seen and len(seen) < 50:
            seen.add(r["event_id"])
            r = every[r["duplicate_of"]]
        return r
    targets: dict = {}
    for sid in adds_to(spec):
        src = [r for r in others.get(sid) or [] if isinstance(r, dict) and r.get("npdes_permit") == permit]
        if sid == "ma-massdep":
            by_id = {r["event_id"]: r for r in src if isinstance(r.get("event_id"), str)}
            cands = [(by_id[f["root"]].get("outfall_id"), f["start"], f["target"], by_id[f["root"]])
                     for f in portal_families(src, permit) if f["root"] in by_id]
        else:
            cands = [(r.get("outfall_id"), _t(r, "started_at"), shown(r), r) for r in src]
        for oid, start, target, own in cands:
            oid = str(oid or "").strip().upper()
            if oid and start is not None:
                targets.setdefault((oid, _minute(start)), (sid, target, own))
    n = 0
    for r in records:
        r["raw"]["_adds_only"] = True
        key = (str(r.get("outfall_id") or "").strip().upper(), _minute(_t(r, "started_at")))
        hit = targets.get(key) if key[0] and key[1] else None
        if hit is None:
            continue
        sid, target, own = hit
        r["duplicate_of"] = target["event_id"]
        r["raw"]["_link_basis"] = (f"the same outfall and start, to the minute, as the {sid} record "
                                   f"{own.get('source_record_id') or own.get('event_id')}")
        n += 1
    return n


# ---------------------------------------------------------------- quiet lists

def quiet_check(spec: dict, entries: list[dict], others: dict, now: datetime) -> dict | None:
    q = spec.get("quiet") or {}
    since = parse_iso(spec.get("since"))
    heard = [parse_iso(e.get("received_at")) for e in entries        # only a message the check proved came from
             if e.get("trust") in ("operator", "platform")]             # the list (Astra mail review 2026-11-17 P2-13)
    heard = [t for t in heard if t]
    last = max(heard) if heard else None
    cc = q.get("cross_check")
    if cc and since:
        recs = others.get(cc.get("source_id")) or []
        missed = []
        for r in recs:
            if r.get("duplicate_of"):
                continue
            if cc.get("npdes_permit") and r.get("npdes_permit") != cc["npdes_permit"]:
                continue
            if cc.get("record_prefix") and not str(r.get("source_record_id") or "").startswith(cc["record_prefix"]):
                continue
            if cc.get("raw_kind") and (r.get("raw") or {}).get("kind") != cc["raw_kind"]:
                continue
            s, pub = _t(r, "started_at", "reported_at"), _t(r, "published_at", "reported_at")
            if s is None or pub is None or s < since or pub > now - timedelta(hours=QUIET_GRACE_H):
                continue
            if last is None or last < s - timedelta(hours=QUIET_LEAD_H):
                missed.append(s)
        if missed:
            return {"reason": (f"no message from this list since {last.strftime('%Y-%m-%d %H:%MZ') if last else 'the sign-up'}"
                               f", though {cc['source_id']} has {len(missed)} notice{'s' if len(missed) != 1 else ''} "
                               f"from the operator that started after the sign-up (latest {max(missed).astimezone(UTC):%Y-%m-%d %H:%MZ})"),
                    "missed": len(missed), "last_message_at": last.isoformat() if last else None}
    days = q.get("max_quiet_days")
    if days and since:
        ref = last or since
        if now - ref > timedelta(days=float(days)):
            return {"reason": f"no message from this list in {(now - ref).days} days (expected at least every {days})",
                    "last_message_at": last.isoformat() if last else None}
    return None


# ---------------------------------------------------------------- per list

def list_records(entries: list[dict]) -> list[dict]:
    out = []
    for e in sorted(entries, key=lambda e: (e.get("received_at") or "")):
        if e.get("result") == "notice" or (e.get("result") == "fetch_failed" and e.get("records")):
            out += copy.deepcopy(e.get("records") or [])
    return out


def build_list(lid: str, spec: dict, entries: list[dict], others: dict, now: datetime,
               ctx: dict | None = None) -> tuple[list[dict], dict]:
    """One list's records and meta from its entries (each message's result and records, with its inbound id as _id).
    ctx: ma_massdep's lookups, which place each Massachusetts record (a list with an outfall_prefix) afresh."""
    recs = list_records(entries)
    for r in recs:                  # links are made afresh each run
        r["duplicate_of"] = None
        r["parent_event_id"] = None
        for k in ("_chain", "_link_basis"):
            r["raw"].pop(k, None)
        unlink_starts(r)
    if spec.get("outfall_prefix") and ctx is not None:
        for r in recs:              # placed with this run's lookups (the private read does not place)
            if (r.get("raw") or {}).get("_outfall_key") is not None:
                apply_place(r, spec, ctx)
    # a figure the notice calls an average per overflow is not this discharge's volume (ma_common.apply_average_volume);
    # done here, afresh each run, so no parser VERSION changes and no stored message is read again
    kinds = Counter(apply_average_volume(r) for r in recs)
    stats = {"average_volumes": kinds.get("average", 0), "averages_without_figure": kinds.get("average_no_figure", 0),
             "volumes_without_average_method": kinds.get("volume", 0)}
    # a Ceased notice whose time line gives its time for the Ceased state: that time is the end (apply_ceased_time),
    # before linking, afresh each run in the same way
    ceased = Counter(apply_ceased_time(r) for r in recs)
    stats.update(ceased_times_from_state_line=ceased.get("ceased_time", 0),
                 ceased_activated_other=ceased.get("activated_other", 0))
    if adds_to(spec):
        # an add-only list: no chains (each notice carries its own start and joins its own record), no stand-alone
        # record, whatever the sender check proved; held notices are counted, twins and re-sends once
        for r in recs:
            r["raw"]["_chain"] = r["event_id"]
        stats["linked_exact"] = link_exact(recs, others, spec)
        held = [r for r in recs if not r.get("duplicate_of")]
        recs = [r for r in recs if r.get("duplicate_of")]
        stats["held_no_record"] = len(held)
        stats["held_notices"] = len({(r.get("outfall_id"), r.get("started_at"), r.get("ended_at"),
                                      r["raw"].get("_notice_state")) for r in held})
        return recs, list_meta(lid, spec, entries, others, now, recs, stats)
    if spec.get("parser") == "manchester":
        PARSERS["manchester"].pair(recs)
        stats["linked_to_page"] = PARSERS["manchester"].link_page(recs, others.get("nh-permittees") or [])
    elif spec.get("outfall_prefix"):
        link_chains(recs)
        stats["linked_to_portal"] = link_portal(recs, others.get("ma-massdep") or [], spec.get("npdes_permit"))
    # a message proven only by a shared platform (raw._trust "platform") may add to another source's record of the same
    # discharge, never stand alone: a chain of such records not linked as a duplicate is held back, counted, unpublished
    # A list whose platform binding names the operator's own marks (spec.platform.stands_alone, owner 2026-11-27:
    # Holyoke's Everbridge notices carry its permit and its own Everbridge account; the portal lags days) lets such
    # a record stand alone: a forged notice could only make the map more cautious. Linking to the portal is unchanged.
    alone = bool(((spec.get("platform") or {}).get("stands_alone"))
                 and ((spec.get("platform") or {}).get("body_marks") or (spec.get("platform") or {}).get("header_marks")))
    if alone:
        # ... but a platform-only notice never closes an open one (Astra 2026-11-27 P1): a Ceased notice that joined
        # an earlier notice's chain is held, with any re-send of it, so the earlier notice stays the record shown and
        # stays ongoing until the portal's record of the same overflow (duplicate_of) or an operator-proven notice
        # ends it. A forged notice can then only add red, never clear it. A Ceased notice that closes nothing stands.
        by_id = {r["event_id"]: r for r in recs}
        # A later Ceased notice grouped with a Ceased notice (link_chains, LATER_CEASED_BASIS) whose current parent
        # is itself a Ceased notice closes nothing open: it is not held on its own account, so when that parent
        # stands it replaces it and the later end is shown; when that parent is held it is held with it (below).
        # The parent's state decides, never the basis alone (Astra 2027-01-01 P1-1)
        def later_of_ceased(r):
            par = by_id.get(r.get("parent_event_id"))
            return (par is not None and par["raw"].get("_notice_state") == "ceased"
                    and str(r["raw"].get("_link_basis") or "").startswith(LATER_CEASED_BASIS))
        closing = {r["event_id"] for r in recs
                   if r["raw"].get("_trust") == "platform" and not r.get("duplicate_of")
                   and r["raw"].get("_notice_state") == "ceased" and r.get("parent_event_id") in by_id
                   and not later_of_ceased(r)}
        grew = True
        while grew:                              # re-sends of a held Ceased notice are its children
            more = {r["event_id"] for r in recs if r.get("parent_event_id") in closing and r["event_id"] not in closing
                    and r["raw"].get("_trust") == "platform" and not r.get("duplicate_of")}
            grew, closing = bool(more), closing | more
        held = [r for r in recs if r["event_id"] in closing]
        recs = [r for r in recs if r["event_id"] not in closing]
        # a kept record whose parent was held points to the nearest kept ancestor, so a later operator-proven Ceased
        # notice still replaces the Active one (Astra 2026-11-27 pass 2, P2)
        for r in recs:
            p = r.get("parent_event_id")
            while p in closing:
                p = by_id[p].get("parent_event_id")
            if p != r.get("parent_event_id") and not r.get("duplicate_of"):
                rebasis(r, by_id.get(p))
            r["parent_event_id"] = p
    else:
        held_chains = {r["raw"].get("_chain") or r["event_id"] for r in recs
                       if r["raw"].get("_trust") == "platform" and not r.get("duplicate_of")}
        held = [r for r in recs if (r["raw"].get("_chain") or r["event_id"]) in held_chains]
        recs = [r for r in recs if (r["raw"].get("_chain") or r["event_id"]) not in held_chains]
    stats["held_platform_only"] = len(held)
    return recs, list_meta(lid, spec, entries, others, now, recs, stats)


def list_meta(lid: str, spec: dict, entries: list[dict], others: dict, now: datetime, recs: list[dict],
              stats: dict) -> dict:
    res = Counter(e.get("result") for e in entries)
    received = [e.get("received_at") for e in entries if e.get("received_at")]
    # the last message read as a notice (result "notice": not a sign-up message, a copy, an unverified or a failed
    # one): what the Sources page prints as the list's last notice; None while the list has delivered none
    noticed = [e.get("received_at") for e in entries if e.get("result") == "notice" and e.get("received_at")]
    meta = {
        "channel": "email", "list_id": lid, "signed_up": spec.get("since"),      # the sign-up address is not published
        "messages": len(entries), "results": dict(sorted(res.items())), "records": len(recs), **stats,
        "last_message_at": max(received) if received else None,
        "last_notice_at": max(noticed) if noticed else None,
        "failures": [{"inbound_id": mid, "received_at": e.get("received_at"), "result": e.get("result"),
                      "note": e.get("note")} for mid, e in sorted(((e["_id"], e) for e in entries),
                                                                  key=lambda x: x[1].get("received_at") or "")
                     if e.get("result") in ("failed", "needs_rule", "fetch_failed", "unverified")][-50:],
        "covers_permits": [spec["npdes_permit"]] if spec.get("npdes_permit") else [],
        "statewide": False,
    }
    meta["quiet"] = quiet_check(spec, entries, others, now)
    return meta




def read_events(source_id: str, events_dir: Path = EVENTS_DIR) -> list[dict]:
    return (read_json(events_dir / f"{source_id}.json", {}) or {}).get("records") or []


SAFE_ERROR = re.compile(r"[A-Za-z0-9 ,.()_:'-]{1,200}")
UNSAFE = re.compile(r"[0-9a-f]{32}|@|://|cloudflarestorage", re.I)


def safe_error(text) -> str:
    """The private read's error as saved: its own sentences and categories pass; anything else is withheld."""
    t = str(text or "")
    return t if SAFE_ERROR.fullmatch(t) and not UNSAFE.search(t) else "the mail feed's read failed"


def _entries_ok(entries, source_id: str) -> bool:
    """Every entry a dict with an id, a receipt time, a result, a note and a trust that are strings (or None where
    they may be), and records that are a list of record dicts of this list's source, each with an event id and raw."""
    if not isinstance(entries, list):
        return False
    for e in entries:
        if not isinstance(e, dict) or not isinstance(e.get("id"), str) or not e["id"] \
                or not isinstance(e.get("result"), str):
            return False
        if any(e.get(k) is not None and not isinstance(e.get(k), str) for k in ("received_at", "note", "trust")):
            return False
        recs = e.get("records")
        if not isinstance(recs, list):
            return False
        for r in recs:
            if not isinstance(r, dict) or not isinstance(r.get("event_id"), str) \
                    or r.get("source_id") != source_id or not isinstance(r.get("raw"), dict):
                return False
    return True


def read_inbox(source_id: str, now: datetime, reader=None, list_id: str | None = None
               ) -> tuple[dict | None, str | None, dict]:
    """(the list's inbox file, None, about) when it can be used; (None, why, about) when it cannot: absent, unreadable,
    not in the expected form, older than INBOX_MAX_AGE_H, a failed read in the private job, or messages not read yet
    or whose fetch failed. about goes to meta.inbox."""
    doc, why = (reader or inbox.get_json)(f"{INBOX_PREFIX}{source_id}.json")
    about = {"key": f"{INBOX_PREFIX}{source_id}.json"}
    if doc is None:
        return None, ("no file from the mail feed" if why == inbox.ABSENT else
                      f"the mail feed's file was {safe_error(why)}"), about
    written = parse_iso(doc.get("written_at")) if isinstance(doc.get("written_at"), str) else None
    about["written_at"] = doc.get("written_at") if written else None
    stats = doc.get("stats")
    about["stats"] = {k: v for k, v in stats.items() if isinstance(k, str) and isinstance(v, int)} \
        if isinstance(stats, dict) else {}
    form = "the mail feed's file is not in the expected form"
    if doc.get("schema") != INBOX_SCHEMA or doc.get("source_id") != source_id \
            or (list_id is not None and doc.get("list_id") != list_id) or not isinstance(doc.get("ok"), bool) \
            or not _entries_ok(doc.get("entries"), source_id):
        return None, form, about
    if written is None:
        return None, "the mail feed's file has no time", about
    age_h = (now - written).total_seconds() / 3600
    about["age_hours"] = round(age_h, 2)
    if age_h > INBOX_MAX_AGE_H:
        return None, (f"the mail feed's file was written {written.astimezone(UTC):%Y-%m-%d %H:%MZ}, more than "
                      f"{INBOX_MAX_AGE_H} hours ago"), about
    if not doc["ok"]:
        return None, safe_error(doc.get("error")), about
    left = Counter(e["result"] for e in doc["entries"] if e["result"] in ("pending", "fetch_failed"))
    if left:
        about["not_read"] = dict(sorted(left.items()))
        parts = [f"{n} message{'s' if n != 1 else ''} {w}" for n, w in (
            (left.get("pending", 0), "not read yet (the reader's limit per run)"),
            (left.get("fetch_failed", 0), "could not be fetched (tried again later)")) if n]
        return None, "; ".join(parts) + "; the list keeps its previous records until they are read", about
    return doc, None, about


def kept_record(r: dict) -> dict:
    """A list's previous record kept when this run cannot use its file: a figure its notice calls an average per
    overflow leaves the volume (apply_average_volume, idempotent) and a Ceased notice's time given for its Ceased state
    is its end (apply_ceased_time, idempotent), as a fresh run would make them."""
    if isinstance(r.get("raw"), dict):
        apply_average_volume(r)
        apply_ceased_time(r)
    return r


def run(lists: dict, events_dir: Path = EVENTS_DIR, now: datetime | None = None, reader=None) -> int:
    """Each notice list's file from the inbox -> its events file. 0 when every list was written from a usable file.
    A list whose file cannot be used, or whose linking fails, keeps its previous records; the other lists go on."""
    now = now or datetime.now(UTC)
    notice_lists = {k: v for k, v in lists.items() if v.get("kind") == "notices" and v.get("source_id")}
    wanted = {"ma-massdep", "nh-permittees"} | {s for v in notice_lists.values() for s in adds_to(v)}
    others = {sid: read_events(sid, events_dir) for sid in sorted(wanted)}
    ctx = ma_context(notice_lists)
    kept = 0
    for lid, spec in sorted(notice_lists.items()):
        sid = spec["source_id"]
        path = events_dir / f"{sid}.json"
        doc, why, about = read_inbox(sid, now, reader, lid)
        if not why:
            try:
                entries = [{**{k: v for k, v in e.items() if k != "id"}, "_id": e["id"],
                            "note": e.get("note") if not UNSAFE.search(str(e.get("note") or "")) else "[withheld]"}
                           for e in doc["entries"]]
                recs, meta = build_list(lid, spec, entries, others, now, ctx)
            except Exception as e:  # noqa: BLE001 - one list's failure never stops the others
                why = f"the mail feed's file could not be linked ({type(e).__name__})"
        if why:
            # the kept records take this run's shape too (an average leaves the volume), health still false
            write_events(sid, [], ok=False, error=why, meta={"inbox": about}, path=path, keep=kept_record)
            print(f"  {lid}: {why}; the list keeps its previous records", file=sys.stderr)
            kept += 1
            continue
        meta["inbox"] = about
        write_events(sid, recs, ok=True, meta=meta, path=path)
        q = " quiet" if meta.get("quiet") else ""
        print(f"  {lid}: {meta['messages']} messages, {meta['records']} records, "
              f"results {json.dumps(meta['results'], sort_keys=True)}{q}", file=sys.stderr)
    print(f"operator_mail: {len(notice_lists)} lists from {inbox.BUCKET}/{INBOX_PREFIX}; "
          f"{kept} kept their previous records", file=sys.stderr)
    return 1 if kept else 0


def main(argv=None) -> int:
    run(load_lists())
    return 0    # a list that could not be read is recorded as its health; the refresh goes on


if __name__ == "__main__":
    sys.exit(main())
