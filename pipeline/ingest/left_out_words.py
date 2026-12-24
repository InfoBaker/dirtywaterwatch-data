"""The public words of a feed's left-out counts (meta.left_out, meta.listed_without_status).

The Sources page prints each key of those counts as it comes: "1,002 records about <key> ... are counted but not
shown as reports" (the site's feedScopeText). A reader's reason codes ("not_livestock_waste", a bookkeeping "count")
stay codes wherever code and raw records use them (left_out_ids, raw fields, the classifier's tests); what reaches
the meta is the phrase of a LeftOutLabels table, through public_counts.

Every LeftOutLabels table is listed in LeftOutLabels.tables when its module is imported, so one test
(tests/test_left_out_words.py) reads every reader's table: a phrase completes "N records about ...", in plain words,
with no underscore, never the bare word "count" and never empty (label_fault).
"""
from __future__ import annotations

import re
from collections.abc import Mapping


def label_fault(label) -> str | None:
    """Why a left-out label is not public wording, or None."""
    if not isinstance(label, str) or not label.strip():
        return "an empty label"
    if "_" in label:
        return f"an underscore in {label!r}"
    if re.fullmatch(r"\s*counts?\s*", label, re.I):
        return f"the bare word {label!r}"
    if label != label.strip() or "  " in label:
        return f"stray spaces in {label!r}"
    return None


class LeftOutLabels(dict):
    """A reader's reason codes -> the public phrase of each ("not_livestock_waste" -> "no livestock waste named")."""

    tables: list[tuple[str, "LeftOutLabels"]] = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        import sys
        frame = sys._getframe(1)
        LeftOutLabels.tables.append((frame.f_globals.get("__name__", "?"), self))


def _is_count(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def public_counts(counts: Mapping | None, labels: Mapping[str, str]) -> dict | None:
    """The left-out counts with each count's code put in its public phrase. A value that is not a count (a reader's
    bookkeeping beside its counts: "before", "by_year", "by_class") is kept under its own key; the site prints counts
    only. A count whose code has no phrase is a fault of the reader's table: ValueError. The counts are unchanged; two
    codes of one phrase are added together. No counts yet (None) stay None."""
    if counts is None:
        return None
    out: dict = {}
    for k, v in counts.items():
        if not _is_count(v):
            out[k] = v
            continue
        if k not in labels:
            raise ValueError(f"the left-out reason {k!r} has no public phrase")
        out[labels[k]] = out.get(labels[k], 0) + v
    return out
