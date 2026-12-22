"""North Carolina DEQ's own press releases about releases of animal waste from farms, as farm waste release records:
data/build/events/nc-deq-press-releases-animal-waste.json.

Source
  https://www.deq.nc.gov/news/press-releases (registry nc-deq-press-releases-animal-waste): the Department of
  Environmental Quality's list of press releases, ten a page, newest first, each linking its release page
  (/news/press-releases/YYYY/MM/DD/<slug>). The list has no working filter (its search words are ignored and its
  topic filter has three values), so every release is listed together. A release about a farm's animal waste
  reaching water is DEQ's own statement of a release its Division of Water Resources investigated: 10 releases on 7
  events from 2020 to 2025 (2020-07-16 to 2025-02-18; none in 2026 to December 21). It is never the operator's own
  notice: N.C. Gen. Stat. 143-215.10C(h) makes the operator of an animal waste system issue a press release to the
  news media of the county within 48 hours when 1,000 gallons or more reach surface water, and those go to the media,
  not to a list. Most discharges counted in DEQ's yearly animal waste report get no DEQ release.

Reads (the budget)
  Each run reads list pages 0 and 1 (the twenty newest releases) and opens a release page when its title or teaser
  on the list holds one of the fixed words (CANDIDATE: animal waste, hog or swine waste, lagoon, manure, dairy, poultry
  litter, livestock, a permit number AWS, AWC or AWI and digits). Every release saved and not yet read stays scheduled
  until it is read, whether or not the list still shows it: the list's candidates first (newest first), then the
  others oldest first (the known releases, KNOWN_FILE, found by reading the whole list since 2020; earlier runs'
  candidates; the releases of saved events). At most PAGE_BUDGET (5) release pages and REQUEST_BUDGET (7) requests a
  run: every request is paid before it is sent, with a pause of PAUSE_S before it (but the run's first): a list page,
  a release page, each redirect hop (followed here, at most MAX_REDIRECTS) and each further request the shared
  transport sends for a read. A run costs 2 requests, and at most 7. A failed read waits for its retry (1, 2, 4, 8
  hours; once a week after MAX_READ_FAILURES failures) and keeps nothing it has not read. A changed layout is a
  failed read, never a short one: a list page with fewer than PER_PAGE rows or a row without its title link, date or
  teaser field; a release page that is not a press release article, has no title, date field or body, or a body
  shorter than MIN_BODY characters ("Loading"). The saved releases and records stay, and the feed's health is false
  until the page reads again.
  Saved events are never replaced by a partial rebuild: while a release of a saved event has not been read into the
  state (an emptied or lost state), the saved events are written unchanged and counted in meta.saved_events_behind.

What is kept (is_farm_release, fixed words, never a model)
  A release is kept when a clause of its title or text (the shared clause rules, ingest/ia_dnr_focomp_spills.py
  clauses and parts) affirms a release of a farm's animal waste: it names the waste or the operation (AFFIRM_WORD:
  animal waste, hog, swine, dairy, poultry, manure, livestock, an animal operation or feeding operation, a permit AWS,
  AWC or AWI) and a release (RELEASE_WORD: released, spill, discharge, breach, failure, rupture, reached, flowed,
  run-off), names no city's or town's system or sewage (MUNICIPAL: "A city sewage lagoon discharged wastewater"), has
  no denial before the release word (DENIED: "No animal waste spill occurred"), no hedge and no condition
  (HYPOTHETICAL: "If a lagoon overflows, animal waste could reach the creek"); and its title is not a notice of a
  meeting, hearing, comment period, permit or grant (NOTICE_TITLE). A release not kept is remembered with its reason
  and counted in meta.not_kept: "a permit, rule or meeting notice" (2020-12-22, swine biogas permits), "a fish kill
  from low oxygen" (2023-09-08, Neuse River: hypoxia, no animal waste named), "a grant or funding notice", "no farm
  animal-waste release named".

One record per event
  A later release (a notice of violation, a penalty, the lifting of an advisory) joins an earlier event when it names
  the same operation, by individual permit number (AWS, AWC or AWI and digits; a general permit, AWG100000, is shared
  by many farms and names none) or else by the operation's name and county (DC Mills Farm and DC Mills Farms, Inc.,
  Jones County), and is about the same incident (same_incident): both state the same release date, or the later one
  states none and was published within SAME_EVENT_DAYS (180) of the event's first release, or the event states none
  and the later one's date is on or before the first release's publication (the lifting release that gives the day
  the Swift Creek spill was discovered). A farm's spill a year later is a record of its own. The record is the
  event's first release (its address is source_url and its slug the record id); raw.notices lists every release with
  its date, kind (report, violation, penalty, lift), title, address and how it was tied.

Record (event_type farm_release, farm.record_kind agency_record)
  - published_at the first release's publication day (day precision; the list gives no time). reported_at only
    where a release says when the agency was told (NOTIFIED: "DWR was notified on December 21, 2020"; the words in
    raw.reported_words); a release that says it only as a weekday ("notified Friday evening") gives none.
  - started_at only from a clause whose date describes the release's occurrence, onset or discovery (START): the
    event noun (breach, failure, rupture, spill, release, discharge, overflow), its operation if named, then
    "occurred", "happened", "began", "started" or "was discovered", and the date with or without "on" ("The spill began
    early Saturday, Feb. 15", "The spill was discovered on April 30": raw.started_basis is the clause's word, "occurred" for "occurred" or
    "happened", "began" for "began" or "started", "discovered"; raw.started_basis_note says it in a phrase). "was reported
    on" is the report, "was stopped on" no start, and a date that may be another act's ("Inspectors investigated the
    spill on February 17, 2025", "responded to a ... rupture on May 30, 2022") reads none: the words stay quoted. The
    release's own date of the event, written before the event noun, is a start too (START_DATED: "related to a June 12
    animal waste lagoon breach", "a December 21 animal waste lagoon failure"; raw.started_basis "occurred"). A year
    the text gives is used; with none, the publication's year, or the year before when that puts the day in a later
    month than the publication (a January release's "December 21" is the December before it); a weekday that disagrees with the
    date, or a day after the publication, reads none.
    ended_at only from the source's own end (END: "continued until early Sunday, Feb. 16", "<event> ended on").
    Otherwise none; no end is invented.
  - status unknown (ended with a stated end). Current public advice to stay out of or avoid a named water (ADVICE:
    "Residents are advised to avoid contact with the water (fishing and recreational activity) in Swift Creek ...")
    addressed to the public, affirmative and current (never "are not advised to avoid", "had been advised", "would be
    advised if"; "Residents should stay out of Example Creek" counts) makes the record an advisory: status
    advisory_active, advice_text DEQ's own sentences, red from the day the advice
    was published (raw.advice_published; raw._advisory_from when an earlier report or start comes first): DEQ's
    window. "Farmers are advised to avoid overfilling tanks" names no water and opens none; "no longer advised to
    avoid", "advisory lifted" and "has been lifted", anywhere in a release's body, lift (LIFT; never "until the
    advisory is lifted") and never open: the lifting release ends the advice on its day (advisory_lifted,
    ended_at, raw.lifted_by) and the colour ends there. The advice is confirmed while its release is on the list pages
    read (raw._last_seen_in_source); past that it ages out by the status build's rule unless a lifting release is read.
  - Gallons, by the role of each amount in its own clause (quantities_of; a range kept whole, "between 1,000 and
    2,000 gallons", with no volume_gal): farm.quantity_as_written the amount the
    clause says was released ("a spill of an estimated 84,000 gallons"); raw.quantity_reached_as_written an amount
    said only to have reached water ("nearly 30,000 gallons of waste reached a nearby creek"); farm.recovered_as_written
    an amount recovered; raw.capacity_as_written a capacity ("The lagoon holds 2,000,000 gallons"). volume_gal only for
    a released amount in plain digits; estimate_flag estimated when its sentence says so.
  - The operation (farm.facility_as_written), the permit number (raw.permit), the county (raw.county), the waters the
    text names (raw.waters_named) as written. farm.water_reached, waterbody_text and the animal by the shared rules
    (ingest/ia_dnr_focomp_spills.py water_reached and animal_of) on the releases' text; an advisory's water from its
    own sentence when the shared rules name none. fish_kill by the shared fish-kill words (ingest/wi_dnr_spills.py).
  - No point: the releases give none.

Run from pipeline/: python -m ingest.nc_deq_press_releases [--at ISO] [--state PATH] [--out PATH]
    [--list-file N=page.html ...] [--release-file URL=page.html ...] [--known PATH]
  --list-file and --release-file read saved pages instead of the network (tests, replays).
"""
from __future__ import annotations

import html
import json
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin

import requests

from common import BROWSER_HEADERS, BUILD_DIR, DATA_DIR, EVENTS_DIR, RAW_DIR, error_text, event, http_get, now_iso
from common import read_json, stamp, write_events, write_json
from http_fallback import ProxyFetchError
from ingest import ia_dnr_focomp as F
from ingest import ia_dnr_focomp_spills as S
from ingest.echo_pacing import Requests
from ingest.wi_dnr_spills import fish_kill_of

SOURCE_ID = "nc-deq-press-releases-animal-waste"
BASE = "https://www.deq.nc.gov"
LIST_URL = BASE + "/news/press-releases?page={n}"
LIST_PAGES = (0, 1)
KNOWN_FILE = DATA_DIR / "sources" / "nc-deq-press-releases-animal-waste-known.json"
STATE_PATH = BUILD_DIR / "nc-deq-press-releases-animal-waste-state.json"
AUTHORITY = "North Carolina Department of Environmental Quality, Division of Water Resources (press release)"
PAGE_BUDGET = 5             # release pages a run, never more
REQUEST_BUDGET = 7          # every request a run sends to the host: two list pages and five release pages, a
                            # redirect hop or a transport's further request included
MAX_REDIRECTS = 5           # redirect hops a read may follow, each one a request
PAUSE_S = 1.0               # before every request to the host but the run's first
PER_PAGE = 10               # releases on a full list page
MIN_BODY = 200              # characters of text a release's body holds at the least (a placeholder holds fewer)
SAME_EVENT_DAYS = 180       # a later release with no release date of its own joins an event published this close
MAX_READ_FAILURES = 5       # a release page that fails this many times is tried again once a week
SLOW_RETRY_H = 7 * 24
TZ_NAME = "America/New_York"

CANDIDATE = re.compile(r"\banimal\s+waste\b|\b(?:hog|swine)\s+waste\b|\blagoons?\b|\bmanure\b|\bdair(?:y|ies)\b|"
                       r"\bpoultry\s+litter\b|\blivestock\b|\bAW[SCI]\d{4,}\b", re.I)
FARM_WORD = re.compile(r"\banimal\s+waste\b|\bhogs?\b|\bswine\b|\bdair(?:y|ies)\b|\bpoultry\b|\bmanure\b|\blivestock\b|"
                       r"\blagoons?\b|\banimal\s+(?:operations?|feeding)\b|\bAW[SCI]\d{4,}\b", re.I)
RELEASE_WORD = re.compile(r"\breleas(?:e|ed|es|ing)\b|\bspill(?:s|ed)?\b|\bdischarg(?:e|ed|es)\b|\bbreach\b|"
                          r"\bfailure\b|\brupture\b|\breached\b|\bflowed\b|\brun-?off\b", re.I)
NOTICE_TITLE = re.compile(r"\bpublic\s+(?:meeting|hearing|comment|input|feedback)|\bcomment\s+period\b|\bhearings?\b|"
                          r"\bdraft\b|\bgeneral\s+permits?\b|\bpermit\s+(?:modification|request|renewal|application)s?\b|"
                          r"\bstakeholder\b|\breport\s+shows\b|\breminder\b|\brecordatorio\b|\bsesi[oó]n\b|"
                          r"\baudiencias?\b", re.I)
GRANT_TITLE = re.compile(r"\bgrants?\b|\bfunding\b|\bmillion\s+for\b|\$\d", re.I)
LOW_OXYGEN = re.compile(r"\bhypoxi\w*|\bdissolved\s+oxygen\b|\blow\s+oxygen\b", re.I)
FISH_KILL_WORD = re.compile(r"\bfish\s+kills?\b", re.I)

PERMIT = re.compile(r"\b(AW[SCI]\d{4,})\b")
GENERAL_PERMIT = re.compile(r"\b(AWG\d{4,})\b")
OPERATION = re.compile(r"\b(?:at|to|from|as|for|of)\s+(?P<n>(?-i:(?:[A-Z][\w&'’.-]*\s+){0,4}?(?:Farms?|Dairy))"
                       r"(?:\s+of\s+(?-i:[A-Z][\w-]*))?(?:\s+\d+(?:\s*&\s*\d+)?)?(?:,?\s+Inc\.?)?)", re.I)
COUNTY = re.compile(r"\bin\s+((?-i:[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?))\s+County\b")
_NUM_WORDS = r"one|two|three|four|five|six|seven|eight|nine|ten|several"
_NUM = rf"(?:\d[\d,]*(?:\.\d+)?|(?:{_NUM_WORDS}))"
# an amount in gallons as written, a range whole ("between 1,000 and 2,000 gallons", "1,000 to 2,000 gallons")
QUANTITY = re.compile(r"(?:\b(?:an\s+estimated|estimated|approximately|nearly|about|more\s+than|over|up\s+to|between)\s+)?"
                      rf"\b{_NUM}(?:\s*(?:-|to|and)\s*{_NUM})?(?:\s+(?:million|thousand))?\s+(?:liquid\s+)?gallons\b",
                      re.I)
ESTIMATE_WORD = re.compile(r"\bestimat\w*|\bapproximately\b|\bnearly\b|\babout\b", re.I)
MONTH = (r"(?P<mon>Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|"
         r"Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?")
WEEKDAY = r"(?P<wd>Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)"
EVENT_NOUN = r"(?:breach|failure|rupture|spill|release|discharge|overflow)"
DATE = rf"(?:{WEEKDAY},?\s+)?{MONTH}\s+(?P<day>\d{{1,2}})(?:,?\s+(?P<year>\d{{4}}))?\b"
# a clause that says when the release happened or began: the event noun, then "occurred", "happened", "began",
# "started" or "was discovered" (or nothing) and "on" (or "early on", "late on") and the date; "was reported on" is
# the report and "was stopped on" no start
START = re.compile(rf"\b{EVENT_NOUN}\s+(?:(?:from|at|of)\s+[^.;]{{0,60}}?\s+)?(?P<verb>occurred|happened|began|started|was\s+discovered|were\s+discovered)"
                   rf"\s+(?:(?:early|late)\s+)?(?:on\s+)?{DATE}", re.I)
# the release's own date of the event written before its noun: "related to a June 12 animal waste lagoon breach", "the
# June 12 animal waste lagoon breach", "a December 21 animal waste lagoon failure": between the date and the noun only
# words that describe the release itself (EVENT_MODIFIER, at most four), so "The June 12 press release", "a June 12
# report about the lagoon breach" and "a June 12 inspection of the spill" date no release; a sentence that denies or
# plans the event (EVENT_NOT_HAPPENED) dates none
EVENT_MODIFIER = (r"(?:animal|hog|swine|poultry|dairy|cattle|livestock|waste|wastewater|lagoon|manure|liquid|untreated|"
                  r"storage|structural|pipe|recirculation|irrigation|spray|dam|berm|embankment|wall|farm)")
START_DATED = re.compile(rf"\b(?:an?|the)\s+{DATE}\s+(?:{EVENT_MODIFIER}\s+){{0,4}}{EVENT_NOUN}\b", re.I)
EVENT_NOT_HAPPENED = re.compile(r"\b(?:no|not|never|n't|nor|without|plan\w*|propos\w*|schedul\w*|will|would|could|"
                                r"may|might|if|unless|prevent\w*|avoid\w*)\b", re.I)
# the release says when the agency was told, on one whole date: "DWR was notified on December 21, 2020". The subject is
# the agency by the names the releases use (DWR, DEQ, the Division or Department, of Water Resources or of
# Environmental Quality); the date has its year and is a single day ("December 20-21" gives none)
_AGENCY = (r"(?:DWR|DEQ|NCDEQ|(?:the\s+)?(?:N\.?C\.?\s+)?(?:Division|Department)(?:\s+of\s+(?:Water\s+Resources|"
           r"Environmental\s+Quality))?(?:\s+\((?:DWR|DEQ)\))?)")
NOTIFIED = re.compile(rf"(?:^|[.;]\s+|\n|\b(?:and|after|when)\s+)(?P<who>{_AGENCY})\s+(?:was|were)\s+"
                      rf"(?:notified|called|told)\s+(?:on\s+)?{DATE}(?!\s*(?:-|\u2013|to|and|through|until|or)\s*"
                      r"(?:\d|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\b))", re.I)
# the source's own end: "continued until <date>", "<event noun> ended on <date>"
END = re.compile(rf"\b(?:continued\s+until|{EVENT_NOUN}\s+(?:ended|ceased)\s+on)\s+(?:(?:early|late)\s+(?:on\s+)?)?"
                 rf"{DATE}", re.I)
# current public advice to stay out of, avoid or not use a water (the sentence names the water: water_of_advice)
_WATER_USE = r"(?:any\s+)?(?:contact|fishing|swimming|wading|boating|recreation(?:al)?|the\s+water|water\s+contact)"
ADVICE = re.compile(rf"\b(?:advised|urged|asked|warned|encouraged)\s+not\s+to\s+(?:swim|wade|fish|boat|enter|use)\b|"
                    rf"\b(?:advised|urged|asked|warned|encouraged)\s+to\s+(?:avoid\s+{_WATER_USE}\b|stay\s+out\s+of\b|"
                    rf"not\s+(?:swim|wade|fish|boat|enter|use)\b)|\bavoid\s+(?:contact\s+with\s+the\s+water|fishing|"
                    rf"swimming|wading|recreational\s+activit)|\bshould\s+(?:stay\s+out\s+of|avoid\s+{_WATER_USE}\b|"
                    rf"not\s+(?:swim|wade|fish|boat|enter|use)\b)", re.I)
ADVICE_PUBLIC = re.compile(r"\b(?:public|residents|people|swimmers|anglers|boaters|visitors|everyone|anyone|"
                           r"recreational\s+users)\b", re.I)
# advice that is not current: negated, past or conditional ("are not advised to avoid", "had been advised", "would be
# advised if")
ADVICE_NOT_CURRENT = re.compile(r"\b(?:not|never|no\s+longer)\s+(?:be\s+)?(?:advised|urged|asked|warned|encouraged)\b|"
                                r"\bshould\s+not\s+(?:stay|avoid)\b|\bhad\s+(?:been\s+)?(?:advised|urged|asked|warned)\b|"
                                r"\b(?:was|were)\s+(?:advised|urged|asked|warned)\b|\bwould\b|\bcould\b|\bif\b|\bunless\b|"
                                r"\bin\s+(?:the\s+)?(?:case|event)\b", re.I)
LIFT = re.compile(r"\b(?:advisory|advice)\b(?:[^.]{0,60}?)\b(?:is|has\s+been|was|have\s+been)\s+(?:lifted|rescinded)\b|"
                  r"\badvisory\s+(?:lifted|rescinded)\b|\b(?:lift|rescind)(?:s|ed|ing)?\s+(?:an?\s+|the\s+|its\s+)?advisory\b|"
                  r"\bno\s+longer\s+(?:be\s+)?(?:advised|urged|asked)\s+to\s+(?:avoid|stay\s+out)\b", re.I)
# a lift said as a condition still to come ("until the advisory is lifted") lifts nothing
LIFT_TO_COME = re.compile(r"\b(?:until|unless|when|once|before)\b", re.I)
# what a farm-waste clause must not be: a municipal system's, a denied release, a hypothetical one
# a system a city, town or district owns, or sewage: never a farm's ("near the town of Dover" names a place)
MUNICIPAL = re.compile(r"\b(?:city|town|municipal|district|county)(?:'s|\u2019s)?\s+(?:[\w-]+\s+){0,2}?(?:sewage|sewer|"
                       r"wastewater|lagoon|plant|system|lift\s+station)\b|\bsewage\b|\bsewers?\b|"
                       r"\b(?:wastewater\s+)?treatment\s+plant\b", re.I)
# a release noun the clause then denies or hedges ("An animal waste spill did not occur", "may have occurred")
DENIED_AFTER = re.compile(r"^\W*(?:[\w-]+\s+){0,4}?(?:did\s+not|didn't|does\s+not|has\s+not|have\s+not|had\s+not|"
                          r"was\s+not|were\s+not|never|may\s+(?:not\s+)?have|might\s+(?:not\s+)?have|could\s+(?:not\s+)?have)"
                          r"\s+(?:been\s+)?(?:occur|happen|take\s+place|took\s+place|reach|enter|result|occurred|happened)",
                          re.I)
DENIED = re.compile(r"\b(?:no|not|never|nor|without)\b|n't", re.I)
HYPOTHETICAL = re.compile(r"\b(?:if|unless|should|would|could|in\s+(?:the\s+)?(?:case|event)\s+(?:of|that)|"
                          r"prevent\w*)\b", re.I)
# the words that name a farm's animal waste or operation in a clause that affirms a release (a lagoon alone can be a
# city's)
AFFIRM_WORD = re.compile(r"\banimal\s+waste\b|\bhogs?\b|\bswine\b|\bdair(?:y|ies)\b|\bpoultry\b|\bmanure\b|"
                         r"\blivestock\b|\banimal\s+(?:operations?|feeding)\b|\bAW[SCI]\d{4,}\b", re.I)
# the role of an amount in gallons, read in its own clause: released, reached water, recovered, a capacity
CAPACITY = re.compile(r"\b(?:holds?|holding|capacity|can\s+hold|designed\s+to\s+hold|stores?|storage)\b", re.I)
RECOVERED = re.compile(r"\b(?:recovered|removed|pumped\s+back|returned|recaptured|collected|vacuumed)\b", re.I)
REACHED = re.compile(r"\b(?:reached|entered|flowed\s+into|got\s+into|made\s+it\s+to)\b", re.I)
RELEASED = re.compile(r"\breleas\w*|\bspill\w*|\bdischarg\w*|\bbreach\w*|\boverflow\w*|\bleak\w*", re.I)
VIOLATION = re.compile(r"\bnotice\s+of\s+violation\b", re.I)
PENALTY = re.compile(r"\bpenalt(?:y|ies)\b", re.I)
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z“\"(])|\n+")


# ---------------------------------------------------------------- the pages

def _text(fragment: str) -> str:
    """A fragment's text: tags removed, entities decoded, a line per paragraph, spaces collapsed, rules of hashes
    (the release's closing ######) dropped."""
    t = re.sub(r"(?i)<br\s*/?>|</(?:p|div|li|h\d)>", "\n", fragment)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"[ \t ​]+", " ", t)
    return "\n".join(x.strip() for x in t.split("\n") if x.strip() and not re.fullmatch(r"#+", x.strip()))


def published_of(url: str) -> str | None:
    m = re.search(r"/press-releases/(\d{4})/(\d{2})/(\d{2})/", url)
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None


def parse_list(page: str) -> list[dict]:
    """The rows of a list page: [{url, title, date, teaser}], in the page's order. A changed layout is a failed read,
    never a short one: a page that is not the press release list, that holds fewer than PER_PAGE rows, or a row
    without its title link, its release-date field or its teaser field."""
    if 'view-press-release-list' not in page:
        raise ValueError("the list page is not the press release list")
    rows = []
    for seg in re.split(r'<div class="views-row">', page)[1:]:
        a = re.search(r'views-field-title.*?<a href="(/news/press-releases/[^"]+)"[^>]*>(.*?)</a>', seg, re.S)
        d = re.search(r'views-field-field-release-date.*?content="(\d{4}-\d{2}-\d{2})"', seg, re.S)
        teaser = re.search(r'views-field-body"><div class="field-content">(.*?)</div>', seg, re.S)
        if not a or not d or not teaser:
            raise ValueError("a list row without its title link, release date or teaser field")
        rows.append({"url": urljoin(BASE, html.unescape(a.group(1))), "title": _text(a.group(2)), "date": d.group(1),
                     "teaser": _text(teaser.group(1))})
    if len(rows) < PER_PAGE:
        raise ValueError(f"the list page holds {len(rows)} press releases, fewer than a full page")
    return rows


def parse_release(page: str, url: str) -> dict:
    """A release page's fields: title, publication day (the address's date), the dateline's city and date as written,
    and the body text. A changed layout or a page not yet filled is a failed read: no press release article, no
    title, no release-date field, no body, or a body shorter than MIN_BODY characters ("Loading")."""
    if "node--type-press-release" not in page:
        raise ValueError("the page is not a press release article")
    t = re.search(r'id="page-title"><span[^>]*>(.*?)</span>', page, re.S)
    when = re.search(r'field--name-field-release-date[^>]*>(.*?)</div>', page, re.S)
    i = page.find("field--name-body")
    if not t or not _text(t.group(1)) or not when or i < 0:
        raise ValueError("the release page has no title, release date or body")
    i = page.find(">", i) + 1
    ends = [x for x in (page.find('<h2 class="section-title">Related', i), page.find("</article>", i)) if x > 0]
    if not ends:
        raise ValueError("the release page's body has no end")
    body = _text(page[i:min(ends)])
    city = re.search(r'field--name-field-city-location[^>]*>(.*?)</div>', page, re.S)
    published = published_of(url)
    if len(body) < MIN_BODY or not published:
        raise ValueError("the release page's body is not filled or its address has no date")
    return {"url": url, "title": _text(t.group(1)), "published": published,
            "city": _text(city.group(1)) if city else None, "dateline_date": _text(when.group(1)),
            "text": body}


# ---------------------------------------------------------------- the release's facts

def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE.split(text) if s.strip()]


def clause_parts(text: str) -> list[str]:
    """The text cut by the shared clause rules (ingest/ia_dnr_focomp_spills.py clauses and parts)."""
    return [p for c in S.clauses(text) for p in S.parts(c)]


def lifts(sentence: str) -> bool:
    """A sentence that lifts advice now ("is lifting an advisory", "has been lifted", "no longer advised to avoid"),
    never one that names a lift still to come ("until the advisory is lifted")."""
    m = LIFT.search(sentence)
    return bool(m) and not LIFT_TO_COME.search(sentence[:m.start()])


def kind_of(title: str, text: str) -> str:
    if lifts(title) or any(lifts(x) for x in sentences(text)):
        return "lift"
    if VIOLATION.search(title):
        return "violation"
    if PENALTY.search(title):
        return "penalty"
    return "report"


def affirmed_release(part: str) -> bool:
    """A clause that affirms a release of a farm's animal waste: it names the farm's waste (AFFIRM_WORD) and a release
    (RELEASE_WORD) and no system a city, town or district owns (MUNICIPAL: "A city sewage lagoon"; "near the town of
    Dover" is a place); the release itself is neither denied (DENIED before it: "No animal waste spill occurred";
    DENIED_AFTER it: "An animal waste spill did not occur") nor hedged or conditional before it (the shared HEDGE,
    HYPOTHETICAL: "if a lagoon overflows"). What the clause says after an asserted release ("could have been
    prevented") does not withdraw it."""
    farm, rel = AFFIRM_WORD.search(part), RELEASE_WORD.search(part)
    if not farm or not rel or MUNICIPAL.search(part):
        return False
    before, after = part[:rel.start()], part[rel.end():]
    return not (DENIED.search(before) or S.HEDGE.search(before) or HYPOTHETICAL.search(before)
                or DENIED_AFTER.search(after))


def is_farm_release(title: str, text: str) -> tuple[bool, str | None]:
    """(kept, reason not kept) by the fixed words of the module docstring."""
    if NOTICE_TITLE.search(title):
        return False, "a permit, rule or meeting notice"
    if GRANT_TITLE.search(title) and not RELEASE_WORD.search(title):
        return False, "a grant or funding notice"
    if any(affirmed_release(p) for p in clause_parts(f"{title}.\n{text}")):
        return True, None
    if not FARM_WORD.search(f"{title}\n{text}") and FISH_KILL_WORD.search(f"{title}\n{text}") \
            and LOW_OXYGEN.search(text):
        return False, "a fish kill from low oxygen"
    return False, "no farm animal-waste release named"


def _day(year: int, mon: str, day: str) -> date | None:
    months = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    try:
        return date(year, months.index(mon[:3].lower()) + 1, int(day))
    except ValueError:
        return None


def day_of(m: re.Match, published: str) -> str | None:
    """The day a DATE match names: its own year when it gives one, else the publication's year; never when a weekday
    it gives disagrees with the date, or the day is after the publication."""
    pub = date.fromisoformat(published)
    d = _day(int(m.group("year")) if m.group("year") else pub.year, m.group("mon"), m.group("day"))
    if d is not None and d > pub and not m.group("year") and d.month > pub.month:
        d = _day(pub.year - 1, m.group("mon"), m.group("day"))     # a January release's "December 21"
    if d is None or d > pub or (m.group("wd") and d.strftime("%A") != m.group("wd")):
        return None
    return d.isoformat()


def started_word(start_words: str) -> str:
    """The start clause's word as the other farm readers write it: "discovered", "began" or "occurred"."""
    m = START.search(start_words or "")
    if m is None:
        return "occurred"                  # START_DATED: the release's own date of the event
    verb = m.group("verb").lower()
    if "discovered" in verb:
        return "discovered"
    return "began" if verb in ("began", "started") else "occurred"


def dates_of(text: str, published: str) -> dict:
    """{started, start_words, started_basis, ended, end_words} from the clauses START and END (module docstring);
    absent when no clause says it."""
    out: dict = {}
    for m in START.finditer(text):
        d = day_of(m, published)
        if d:
            discovered = "discovered" in (m.group("verb") or "").lower()
            out.update(started=d, start_words=m.group(0),
                       started_basis=("the day the release says the release was discovered" if discovered
                                      else "the day the release says the release happened or began"))
            break
    if not out.get("started"):
        for m in START_DATED.finditer(text):
            d = day_of(m, published)
            # the whole sentence: a denial or a plan before or after the date ("The June 12 lagoon breach did not
            # occur") dates no release
            tail = re.split(r"[.;](?:\s+|$)", text[m.end():])[0]
            said = re.split(r"[.;]\s+", text[:m.start()])[-1] + m.group(0) + tail
            if d and not EVENT_NOT_HAPPENED.search(said):
                out.update(started=d, start_words=m.group(0),
                           started_basis="the day the release gives as the date of the release")
                break
    for m in NOTIFIED.finditer(text):
        d = day_of(m, published) if m.group("year") else None
        if d:
            out.update(notified=d, notified_words=text[m.start("who"):m.end()])
            break
    for m in END.finditer(text):
        d = day_of(m, published)
        if d and (not out.get("started") or d >= out["started"]):
            out.update(ended=d, end_words=m.group(0))
            break
    return out


def water_of_advice(sentence: str) -> str | None:
    """The named water a sentence of advice names, by the shared water-name rule."""
    m = S.NAMED_CASE.search(sentence)
    return m.group(0).strip() if m else None


def advice_of(text: str) -> str | None:
    """Affirmative, current public advice to stay out of, avoid or not use a named water: the sentences that say it,
    as written. None from a sentence that is negated, past or conditional (ADVICE_NOT_CURRENT: "are not advised to
    avoid", "had been advised", "would be advised if"), that lifts advice, that is addressed to no member of the
    public (ADVICE_PUBLIC: "Farmers are advised to avoid overfilling tanks") or that names no water."""
    said = [s for s in sentences(text) if ADVICE.search(s) and ADVICE_PUBLIC.search(s)
            and not ADVICE_NOT_CURRENT.search(s) and not LIFT.search(s) and water_of_advice(s)]
    return " ".join(said) or None


def quantities_of(text: str) -> dict:
    """The amounts in gallons by their role in their own clause: released, reached (water), recovered, capacity; each
    list as written, a range whole. An amount's clause is what stands between it and the comma, semicolon or amount
    before it (its lead: "a spill of", "The lagoon holds", "released") and what follows it up to the next amount (its
    predicate: "of animal waste released", "reached Example Creek"). The lead decides first: "a spill of an estimated
    84,000 gallons of waste reached" is the release; "Of 1,000 gallons of animal waste released from Example Farm,
    400 gallons reached Example Creek" gives a release of 1,000 gallons and 400 gallons that reached water. An amount
    with no role is kept under other."""
    out: dict = {"released": [], "reached": [], "recovered": [], "capacity": [], "other": []}
    for sent in sentences(text):
        ms = list(QUANTITY.finditer(sent))
        for k, m in enumerate(ms):
            lead = re.split(r"[,;]", sent[ms[k - 1].end() if k else 0:m.start()])[-1]
            pred = re.split(r"[,;]", sent[m.end():ms[k + 1].start() if k + 1 < len(ms) else len(sent)])[0]
            words = m.group(0)
            if CAPACITY.search(lead):
                out["capacity"].append(words)
            elif RECOVERED.search(lead):
                out["recovered"].append(words)
            elif RELEASED.search(lead):
                out["released"].append(words)
            elif CAPACITY.search(pred[:40]):
                out["capacity"].append(words)
            elif RECOVERED.search(pred[:40]):
                out["recovered"].append(words)
            elif RELEASED.search(pred[:60]):
                out["released"].append(words)
            elif REACHED.search(pred[:60]):
                out["reached"].append(words)
            else:
                out["other"].append(words)
    return out


def facts_of(rel: dict) -> dict:
    """What one release says, by fixed patterns: its kind, the operation, permits, county, amounts, dates, advice
    and the waters it names, as written."""
    title, text = rel["title"], rel["text"]
    both = f"{title}\n{text}"
    op = OPERATION.search(title) or OPERATION.search(text)
    county = COUNTY.search(title) or COUNTY.search(text)
    kind = kind_of(title, text)
    named = list(dict.fromkeys(m.group(0).strip() for x in sentences(text) for m in S.NAMED_CASE.finditer(x)))
    return {"kind": kind, "operation": op.group("n").strip() if op else None,
            "permits": list(dict.fromkeys(PERMIT.findall(both))),
            "general_permits": list(dict.fromkeys(GENERAL_PERMIT.findall(both))),
            "county": f"{county.group(1)} County" if county else None,
            "quantities": quantities_of(text), **dates_of(text, rel["published"]),
            "advice": advice_of(text) if kind != "lift" else None, "waters_named": named}


def op_key(name: str | None) -> str | None:
    """An operation's name for the tie: lower case, the company forms and plural "Farms" folded ("DC Mills Farms,
    Inc." and "DC Mills Farm" are one)."""
    if not name:
        return None
    k = re.sub(r"[^a-z0-9& ]", " ", name.lower())
    k = re.sub(r"\b(?:inc|llc|co|corp)\b", " ", k)
    k = re.sub(r"\bfarms\b", "farm", k)
    return " ".join(k.split()) or None


def ties(a: dict, b: dict) -> str | None:
    """How two releases name one operation: the same individual permit number, else the same operation name in the
    same county; with neither, None. A general permit's number is shared by many farms and names none."""
    fa, fb = a["facts"], b["facts"]
    same = sorted(set(fa["permits"]) & set(fb["permits"]))
    if same:
        return f"the permit number {same[0]}"
    ka, kb = op_key(fa["operation"]), op_key(fb["operation"])
    if ka and kb and ka == kb and fa["county"] and fa["county"] == fb["county"]:
        return f"the operation's name ({fb['operation']}) and county ({fb['county']})"
    return None


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def same_incident(g: list[dict], rel: dict) -> bool:
    """A later release is about the event's incident when both state the same release date, or the later one states
    none of its own and was published within SAME_EVENT_DAYS of the event's first release, or the event's releases
    state none and the later one's date falls on or before the first release's publication, whatever the days between
    the publications (a lifting release that gives the day the spill was discovered)."""
    mine = rel["facts"].get("started")
    theirs = {x["facts"].get("started") for x in g} - {None}
    first = g[0]["published"]
    if mine and mine in theirs:
        return True
    if not mine:
        return _days(first, rel["published"]) <= SAME_EVENT_DAYS
    return not theirs and mine <= first


def groups_of(kept: list[dict]) -> list[list[dict]]:
    """The kept releases in events, each in publication order (the first is the record's release); a later release
    joins an event when it names the same operation (ties) and is about the same incident (same_incident), and carries
    how it was tied (rel["tied_by"]). A farm's spill a year later is an event of its own."""
    out: list[list[dict]] = []
    for rel in sorted(kept, key=lambda r: (r["published"], r["url"])):
        for g in out:
            how = next((t for t in (ties(x, rel) for x in g) if t), None)
            if how and same_incident(g, rel):
                g.append(dict(rel, tied_by=how))
                break
        else:
            out.append([rel])
    return out


def _first(g: list[dict], key: str):
    for r in g:
        v = r["facts"].get(key)
        if v:
            return v, r
    return None, None


def _volume(words: str | None) -> float | None:
    """A plain figure in digits; none for words ("three million") or a figure with a range."""
    if not words or re.search(r"\b(?:million|thousand|between)\b|\d\s*(?:-|to|and)\s*\d", words, re.I):
        return None
    m = re.search(r"\d[\d,]*(?:\.\d+)?", words)
    return float(m.group(0).replace(",", "")) if m else None


def record_of(g: list[dict], at: str, seen: dict) -> dict:
    """The farm_release record of one event's releases (module docstring)."""
    first = g[0]
    texts = [r["text"] for r in g]
    w = S.water_reached([], texts)
    op, _ = _first(g, "operation")
    county, _ = _first(g, "county")
    permits = list(dict.fromkeys(p for r in g for p in r["facts"]["permits"]))
    animal, basis = S.animal_of(None, None, op, [r["title"] for r in g] + texts)
    qty_rel = next((r for r in g if r["facts"]["quantities"]["released"]), None)
    qty = qty_rel["facts"]["quantities"]["released"][0] if qty_rel else None
    roles = {k: list(dict.fromkeys(q for r in g for q in r["facts"]["quantities"][k]))
             for k in ("released", "reached", "recovered", "capacity", "other")}
    started, start_rel = _first(g, "started")
    notified, notified_rel = _first(g, "notified")
    ended, end_rel = _first(g, "ended")
    advice, advice_rel = _first(g, "advice")
    lift = next((r for r in g if r["facts"]["kind"] == "lift" and advice_rel is not None
                 and r["published"] >= advice_rel["published"]), None)
    kill = fish_kill_of(texts)
    waterbody = w.get("waterbody_text")
    if not waterbody and advice:
        waterbody = water_of_advice(advice)
    farm = {"record_kind": "agency_record", "animal": animal, "water_reached": w["answer"]}
    m = re.search(r"\b(?:untreated\s+)?(?:animal|hog|swine)\s+waste\b", " ".join(texts), re.I)
    if m:
        farm["material_as_written"] = m.group(0)
    if basis:
        farm["animal_basis"] = basis
    if w.get("words"):
        farm["water_reached_words"] = w["words"]
    if qty:
        farm["quantity_as_written"] = qty
    if roles["recovered"]:
        farm["recovered_as_written"] = "; ".join(roles["recovered"])
    if op:
        farm["facility_as_written"] = op
    if kill is not None:
        farm["fish_kill"] = kill
    notices = [{"date": r["published"], "kind": r["facts"]["kind"], "title": r["title"], "url": r["url"],
                **({"tied_by": r["tied_by"]} if r.get("tied_by") else {})} for r in g]
    raw = {"state": "NC", "county": county, "permit": permits[0] if permits else None, "permits": permits,
           "general_permits": list(dict.fromkeys(p for r in g for p in r["facts"]["general_permits"])),
           "quantities_as_written": list(dict.fromkeys(q for v in roles.values() for q in v)),
           "waters_named": list(dict.fromkeys(x for r in g for x in r["facts"]["waters_named"])),
           "notices": notices, "release_texts": {r["url"]: r["text"] for r in g},
           "dateline": {"city": first.get("city"), "date": first.get("dateline_date")},
           "time_zone": TZ_NAME,
           "date_basis": ("published_at is the day DEQ published its first release about the event (the list gives "
                          "no time); reported_at, started_at and ended_at only where a release states the day"),
           "record_basis": ("DEQ's own press release about a release its Division of Water Resources investigated; not "
                            "the operator's press release under N.C. Gen. Stat. 143-215.10C(h)")}
    for k, name in (("reached", "quantity_reached_as_written"), ("capacity", "capacity_as_written")):
        if roles[k]:
            raw[name] = "; ".join(roles[k])
    if start_rel:
        raw["start_words"] = start_rel["facts"]["start_words"]
        raw["started_basis"] = started_word(start_rel["facts"]["start_words"])
        raw["started_basis_note"] = start_rel["facts"]["started_basis"]
    if end_rel:
        raw["end_words"] = end_rel["facts"]["end_words"]
    if notified_rel:
        raw["reported_words"] = notified_rel["facts"]["notified_words"]
    if w["answer"] == "no":
        raw["_no_water_reason"] = f'the release says: "{w["words"]}"'
    if w.get("hedged_words"):
        raw["_water_words"] = w["hedged_words"]
    status, end, precision_end = ("ended" if ended else "unknown"), ended, "day" if ended else None
    if advice:
        status = "advisory_active"
        raw["advice_release"] = advice_rel["url"]
        raw["advice_published"] = advice_rel["published"]
        raw["advice_basis"] = (f"DEQ's release of {advice_rel['published']} advises the public to avoid the water; "
                               "in effect from that day until DEQ lifts it")
        # the advice runs from its own release's day to DEQ's lifting, never from an earlier report or start
        raw["_publication_anchored_advisory"] = True
        if (started or first["published"]) < advice_rel["published"]:
            raw["_advisory_from"] = advice_rel["published"]
            raw["_before_advisory"] = {"status": "ended" if ended else "unknown", "ended_at": ended}
        if lift:
            status, end, precision_end = "advisory_lifted", lift["published"], "day"
            raw["lifted_by"] = {"title": lift["title"], "url": lift["url"], "date": lift["published"]}
        else:
            last = seen.get(advice_rel["url"])
            if last:
                raw["_last_seen_in_source"] = last
                raw["confirmed_by"] = (f"DEQ's press release list read at {last} still holds the advisory's release and "
                                       "no release lifting it")
    if precision_end:
        raw["ended_at_precision"] = precision_end
    said = next((x for x in sentences(qty_rel["text"]) if qty in x), qty) if qty_rel else None
    estimate = "estimated" if said and ESTIMATE_WORD.search(said) else "unknown"
    return event(source_id=SOURCE_ID, source_record_id=re.sub(r"^.*?/press-releases/", "", first["url"]).replace("/", "-"),
                 event_type="farm_release", status=status, waterbody_text=waterbody, started_at=started,
                 ended_at=end, time_precision="day", reported_at=notified, published_at=first["published"],
                 source_updated_at=g[-1]["published"] if len(g) > 1 else None, fetched_at=at,
                 material=farm.get("material_as_written"), volume_gal=_volume(qty), volume_text=qty,
                 estimate_flag=estimate, authority=AUTHORITY, advice_text=advice, source_url=first["url"], raw=raw,
                 farm=farm)


def records(state: dict, at: str) -> tuple[list[dict], dict]:
    """The records from every release read and kept; the not-kept count by reason."""
    rels = state.get("releases") or {}
    kept = [dict(r["fields"], facts=facts_of(r["fields"])) for r in rels.values() if r.get("kept")]
    not_kept: dict[str, int] = {}
    for r in rels.values():
        if r.get("read_at") and not r.get("kept"):
            not_kept[r["reason"]] = not_kept.get(r["reason"], 0) + 1
    seen = state.get("seen_on_list") or {}
    recs = [record_of(g, at, seen) for g in groups_of(kept)]
    return sorted(recs, key=lambda r: (r["published_at"], r["event_id"]), reverse=True), not_kept


def unread_saved(saved: list[dict], state: dict) -> list[str]:
    """The release addresses of saved events that the state has not read: while any remains, the saved events stand
    (a lost or emptied state is rebuilt beside them, never in their place)."""
    rels = state.get("releases") or {}
    urls = [n.get("url") for e in saved for n in ((e.get("raw") or {}).get("notices") or [])
            if isinstance(n, dict) and n.get("url")]
    return [u for u in dict.fromkeys(urls) if not (rels.get(u) or {}).get("read_at")]


# ---------------------------------------------------------------- the queue and the run

def known_urls(path: Path | None = None) -> list[str]:
    doc = read_json(path or KNOWN_FILE, {}) or {}
    return [r["url"] for r in doc.get("releases") or []]


def _hours(a: str | None, b: str) -> float:
    if not a:
        return 1e9
    return (datetime.fromisoformat(b.replace("Z", "+00:00"))
            - datetime.fromisoformat(a.replace("Z", "+00:00"))).total_seconds() / 3600


def due(r: dict, at: str) -> bool:
    """A release not yet read is due unless an earlier failure waits for its retry: F.retry_wait_h after each failure
    (1, 2, 4, 8 hours), once a week after MAX_READ_FAILURES."""
    if r.get("read_at"):
        return False
    n = r.get("failures", 0)
    if not n:
        return True
    wait = SLOW_RETRY_H if n >= MAX_READ_FAILURES else F.retry_wait_h(n)
    return _hours(r.get("failed_at"), at) >= wait - 0.25


def to_read(state: dict, rows: list[dict], known: list[str], at: str, budget: int) -> list[str]:
    """The release pages to read this run, at most budget: every saved release not yet read stays scheduled until it
    is read, whether or not the list still shows it; first the list's candidates (newest first), then every other
    saved one, oldest first (the known releases, the candidates of earlier runs, the releases of saved events)."""
    rels = state.setdefault("releases", {})
    cands = [r["url"] for r in rows if CANDIDATE.search(f"{r['title']} {r['teaser']}")]
    for u in cands + known:
        rels.setdefault(u, {"url": u, "failures": 0})
    rest = sorted((u for u in rels if u not in cands), key=lambda u: (published_of(u) or "", u))
    return [u for u in list(dict.fromkeys(cands + rest)) if due(rels[u], at)][:budget]


def get_page(url: str, counter: Requests, first: bool = False) -> str:
    """One page by the shared transport with a browser user agent. Every request is paid from the run's budget
    before it is sent, with the pause before it (but the run's first): the read itself, each redirect hop followed
    here, and each further request the transport sends for it (a proxy tier)."""
    for hop in range(MAX_REDIRECTS + 1):
        if not (first and hop == 0):
            time.sleep(PAUSE_S)
        if not counter.take():
            raise ValueError("the run's request budget is spent")
        r = http_get(url, get=requests.get, source_id=SOURCE_ID, headers=BROWSER_HEADERS, timeout=(20, 90),
                     request_budget=counter, allow_redirects=False)
        if not r.is_redirect:
            r.raise_for_status()
            return r.text
        url = urljoin(url, r.headers["location"])
    raise ValueError(f"more than {MAX_REDIRECTS} redirects")


def run(state: dict, list_pages: dict, fetch, at: str, known: list[str], budget: int = PAGE_BUDGET) -> dict:
    """One run on the list pages given ({n: html or None when the read failed}) and a fetch(url) -> html for release
    pages. Updates state in place and returns the run's counts and errors."""
    errors, rows, list_ok = [], [], 0
    for n, page in sorted(list_pages.items()):
        try:
            if page is None:
                raise ValueError("the page was not read")
            got = parse_list(page)
            rows += got
            list_ok += 1
        except ValueError as e:
            errors.append(f"list page {n}: {error_text(e)}")
    seen = state.setdefault("seen_on_list", {})
    for r in rows:
        seen[r["url"]] = at
    state.setdefault("list", {})["read_at" if list_ok == len(list_pages) else "failed_at"] = at
    todo = to_read(state, rows, known, at, budget)
    read = failed = 0
    for u in todo:
        r = state["releases"][u]
        try:
            fields = parse_release(fetch(u), u)
            kept, reason = is_farm_release(fields["title"], fields["text"])
            r.update(fields=fields, read_at=at, kept=kept, reason=reason, failures=0)
            r.pop("failed_at", None)
            read += 1
        except (requests.RequestException, ProxyFetchError, ValueError, OSError) as e:
            r["failures"] = r.get("failures", 0) + 1
            r["failed_at"] = at
            failed += 1
            errors.append(f"release {published_of(u) or u}: {error_text(e)}")
    for u, r in sorted(state["releases"].items()):
        if not r.get("read_at") and r.get("failures") and u not in todo:
            errors.append(f"release {published_of(u) or u}: an earlier read failed and it has not been read again yet")
    pending = sum(1 for r in state["releases"].values() if not r.get("read_at"))
    return {"listed": len(rows), "list_pages_read": list_ok, "pages_read": read, "pages_failed": failed,
            "pending": pending,
            "candidates_on_list": sum(1 for r in rows if CANDIDATE.search(f"{r['title']} {r['teaser']}")),
            "errors": errors}


def _arg(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv else default


def _pairs(argv, flag) -> dict[str, str]:
    out = {}
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv) and "=" in argv[i + 1]:
            k, v = argv[i + 1].split("=", 1)
            out[k] = Path(v).read_text(encoding="utf-8")
    return out


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    at = _arg(argv, "--at") or now_iso()
    state_path = Path(_arg(argv, "--state") or STATE_PATH)
    out_path = Path(_arg(argv, "--out") or EVENTS_DIR / f"{SOURCE_ID}.json")
    known = known_urls(Path(_arg(argv, "--known")) if _arg(argv, "--known") else None)
    list_files, release_files = _pairs(argv, "--list-file"), _pairs(argv, "--release-file")
    offline = bool(list_files or release_files)
    state = read_json(state_path, {}) or {}
    saved = (read_json(out_path, {}) or {}).get("records") or []
    # the releases of saved events stay scheduled until the state has read them again (unread_saved)
    known = known + [u for u in unread_saved(saved, state) if u not in known]
    counter = Requests(REQUEST_BUDGET)
    pages: dict[int, str | None] = {}
    for n in LIST_PAGES:
        if offline:
            pages[n] = list_files.get(str(n))
            continue
        try:
            pages[n] = get_page(LIST_URL.format(n=n), counter, first=not counter.made)
        except (requests.RequestException, ProxyFetchError, ValueError):
            pages[n] = None

    def fetch(url: str) -> str:
        if offline:
            if url not in release_files:
                raise ValueError("no saved page for this release")
            return release_files[url]
        return get_page(url, counter)

    stats = run(state, pages, fetch, at, known)
    read_now = {u: r["fields"] for u, r in (state.get("releases") or {}).items() if r.get("read_at") == at}
    if read_now and not offline:
        d = RAW_DIR / SOURCE_ID
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{stamp()}.json").write_text(json.dumps({"fetched_at": at, "releases": read_now}, indent=1))
    write_json(state_path, state)
    recs, not_kept = records(state, at)
    behind = unread_saved(saved, state)
    if behind:
        # the state does not yet hold every saved event's releases: the saved events stand unchanged until it does
        recs = saved
        stats["errors"].append(f"{len(behind)} releases of saved events not yet read again: the saved events are kept")
    rels = state.get("releases") or {}
    meta = {"registry_ids": [SOURCE_ID], "url": LIST_URL.format(n=0), **{k: v for k, v in stats.items() if k != "errors"},
            "requests": counter.made, "request_budget": REQUEST_BUDGET, "page_budget": PAGE_BUDGET,
            "saved_events_behind": len(behind),
            "releases_read": sum(1 for r in rels.values() if r.get("read_at")),
            "releases_kept": sum(1 for r in rels.values() if r.get("kept")),
            "known_unread": sum(1 for u in known if not (rels.get(u) or {}).get("read_at")),
            "not_kept": not_kept, "errors": stats["errors"][:20],
            "cadence": (f"list pages 0 and 1 each run; up to {PAGE_BUDGET} release pages a run, at most "
                        f"{REQUEST_BUDGET} requests")}
    if stats["list_pages_read"] == 0 and stats["pages_read"] == 0:
        write_events(SOURCE_ID, [], ok=False, error="; ".join(stats["errors"][:5]), meta=meta, path=out_path)
        print(f"{SOURCE_ID}: FAILED {stats['errors'][:3]}", file=sys.stderr)
        return 1
    if stats["errors"]:
        path = write_events(SOURCE_ID, recs, ok=False, partial=True, error="; ".join(stats["errors"][:5]), meta=meta,
                            path=out_path)
    else:
        path = write_events(SOURCE_ID, recs, meta=meta, path=out_path)
    print(f"{SOURCE_ID}: {stats['listed']} listed, {stats['pages_read']} release pages read, {len(recs)} records "
          f"({counter.made} requests) -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
