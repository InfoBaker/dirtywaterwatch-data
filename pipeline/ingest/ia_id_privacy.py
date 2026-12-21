"""Iowa and Idaho text helpers. The readers (ia_dnr_focomp, ia_waterloo_sso, ia_dnr_news, id_deq_cyanohab) keep text
and points as the source gives them: scrub, scrub_sentences and home_place change nothing and are kept for their
callers. A request to remove a record is applied at export (export/removals.py).

The detectors below (ADDRESS_RE with _house, COORD_RE with _round_coord, the person and home patterns) serve only to
keep record ids as they were made before 2026-11-25 (KEY ONLY); no published field passes through them. Two callers use
them: ingest/identity_compat.ia_text, which rebuilds the text those ids were made from, and
ingest/ia_waterloo_sso.id_location, which reads HOME_RE and HOME_OF_RE to give a notice describing a home the empty
location its id was made with.
"""
from __future__ import annotations

import re

from ingest.wv_la_privacy import ADDRESS_RE, HOUSE_NUMBER, names_a_person

WITHHELD = "[withheld: the text may name a person]"
HOME_OF_RE = re.compile(r"(?i)\b(?:home|house|residence|property|farm|yard)\s+of\s+\S")
HOME_RE = re.compile(r"(?i)\b(?:private\s+(?:home|residence|property)|(?:a|the|his|her|their)\s+(?:home|house|residence|"
                     r"yard|basement)|homeowner'?s?|residential\s+(?:home|lot|yard|property)|basement\s+backup)\b")
COORD_RE = re.compile(r"(?<![\d.])(-?\d{1,3}\.\d{4,})(?![\d.])")


# a street name's abbreviation ('Example Dr.', 'Sample St.') is not a title before a name: masked for the person check
STREET_ABBR_RE = re.compile(r"\b([A-Z][a-z]+)\s+(?:Dr|St|Ave|Rd|Blvd|Ct|Ln|Pl|Hwy)\.(?=\s|$|[,;)])")
# "the Department has been contacted regarding a discharge": a contact verb before what it is about, not a name
AGENCY_CONTACTED_RE = re.compile(r"(?i)\b(?:contacted|called)\s+(?=(?:regarding|about|concerning|by\s+the|by\s+city|"
                                 r"after|when|on|at\s+\d)\b)")
BLOCK_RE = re.compile(r"(?i)^\d{1,6}\s*-?\s*(?:blk|block)\b")


def _house(m: re.Match) -> str:
    s = m.group(0)
    if BLOCK_RE.match(s):                   # '200-blk Example Ave': a block, not a house number
        return s
    return re.sub(rf"(?i)^{HOUSE_NUMBER}", "[house number removed]", s)


def _round_coord(m: re.Match) -> str:
    """KEY ONLY (identity_compat.ia_text): a coordinate in text as the id keys wrote it, three decimals."""
    v = float(m.group(1))
    return f"{round(v, 3):.3f}" if abs(v) <= 180 else m.group(1)


def scrub(text: str | None) -> str | None:
    """The text as the source wrote it."""
    return text


def home_place(*texts: str | None) -> bool:
    """Always False: a place described as a home keeps its point and street."""
    return False


def scrub_sentences(text: str | None) -> str | None:
    """The text as the source wrote it."""
    return text
