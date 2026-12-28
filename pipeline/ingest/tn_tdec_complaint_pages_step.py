"""Tennessee TDEC's complaint pages, read in a step of their own after the generic feeds (not a feed).

The Makefile runs this in INGEST_SNAPSHOTS, after every module and generic feed: the complaint reader's list run
(ingest/tn_tdec_complaints_animal_waste.py) asks no page, and this step asks the pages the source file allows
(pages_per_run), so a challenge on a page comes after TDEC's sewage Events Report has been read on the same host and
never costs it its read. The first challenge switches the pages off for good (the reader's state.pages_off).
Run from pipeline/: python -m ingest.tn_tdec_complaint_pages_step
"""
from __future__ import annotations

import sys

from ingest.tn_tdec_complaints_animal_waste import main


def run(argv=None) -> int:
    return main(["--pages-only", *(argv or [])])


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
