"""Standing gaps: the items a reader lists but cannot read, recorded in its feed's meta so that a known gap no longer
fails every hourly run while a new one still does.

A gap is one item a run could not read: a document, a notice, a table row, a report month. The reader describes it
as a dict:
  key          a stable identity of the item (an address without cache-busting parameters, a row's own number)
  url          the address of the item, or of the page that lists it
  cause        a short, stable class of why ('http-404', 'html-not-pdf', 'no-text-layer', 'layout-check', ...);
               compared run to run, so it never holds a time or a changing count
  barrier      the public label of the cause, grouping the items in meta.barriers ('scanned image, no text layer')
  reason       the public sentence for this item (optional; the barrier label is used without it)
  source_side  True when the cause is confirmed at the source by its own markers (an address that answers 404 or 410,
               a scanned image with no text layer, a web page where a PDF is listed, a bot check); False when the
               cause is the reader's (a layout or a wording it does not read)
  recorded     True when a reviewed reference file already records the item with its reason (a catalog entry marked
               not readable): standing from the first run
  label        a short public name of the item (optional)
  unit         'document' (default), 'notice', 'row', 'month' or 'page': what meta.barriers counts

The ledger (meta.gap_ledger, kept in the events file with the pipeline state and never published) holds per key:
url, cause, barrier, source_side, first_seen (the first run that listed the item with this cause), last_seen and
runs (consecutive runs that listed it with this cause). A gap is standing when an earlier run recorded it with the
same cause and either the cause is confirmed at the source or the item has now been listed in at least STANDING_RUNS
consecutive runs. A run exits 0 when every gap is standing and 1 when any gap is new or its cause changed (exit_code).
An item no longer listed leaves the ledger (it was read, or taken off the source). A whole-source failure (no answer,
the index refused, an index that cannot be parsed) is the reader's own exit 1; it writes no new ledger, so the
previous one stays (common.write_events keeps the previous meta on a failed write). A page barrier confirmed at the
source (a bot check answering in place of the page, unit 'page') stands like any other page gap, whether or not that
page is the whole source: Spokane's CSO page exits 0 from its second run while ok stays false (review 2026-12-06).

Every gap, standing or new, is listed in meta.barriers ([{barrier, documents?, items, first_seen, note}]), which the
public feed meta and the source tally show (export.build.PUBLIC_FEED_META, scripts/gen_source_tally.py), so a standing
gap stays visible. Each item carries its address, its reason and the first time it was seen.
"""
from __future__ import annotations

from collections import OrderedDict

STANDING_RUNS = 3
LEDGER = 'gap_ledger'
UNITS = {'document': ('document', 'documents'), 'notice': ('notice', 'notices'), 'row': ('table row', 'table rows'),
         'month': ('report month', 'report months'), 'page': ('page', 'pages')}


class Verdict:
    """The outcome of one run's gaps: ledger (for meta.gap_ledger), gaps (each with its ledger fields and standing),
    new (keys first listed, or listed with a changed cause, in this run), changed (keys whose cause changed),
    unconfirmed (recorded keys not yet standing), exit_code, health_ok."""

    def __init__(self, ledger, gaps, new, changed, unconfirmed):
        self.ledger, self.gaps, self.new, self.changed, self.unconfirmed = ledger, gaps, new, changed, unconfirmed

    @property
    def standing(self):
        return [g['key'] for g in self.gaps if g['standing']]

    @property
    def exit_code(self) -> int:
        """0 when every gap is standing; 1 when any gap is new, changed its cause or is not yet standing."""
        return int(bool(self.new or self.changed or self.unconfirmed))

    @property
    def health_ok(self) -> bool:
        """True when there is no gap, or every gap is standing and confirmed at the source (or recorded in a reviewed
        reference file): the read took everything the source makes readable. A standing gap of the reader's own (a
        wording it does not read) leaves health to the reader's own rule."""
        return all(g['standing'] and (g['source_side'] or g.get('recorded')) for g in self.gaps)

    def summary(self) -> str:
        """'3 standing gaps, 1 new' for the run's output line."""
        parts = []
        if self.standing:
            parts.append(f"{len(self.standing)} standing gap{'s' if len(self.standing) != 1 else ''}")
        if self.new:
            parts.append(f'{len(self.new)} new')
        if self.unconfirmed:
            parts.append(f'{len(self.unconfirmed)} not yet standing')
        return ', '.join(parts) or 'no gaps'

    def problems(self) -> list[str]:
        """The public words for the gaps that fail this run (new, changed, not yet standing), for the events error."""
        out = []
        for g in self.gaps:
            if g['standing']:
                continue
            what = g.get('label') or g['url'] or g['key']
            why = g.get('reason') or g['barrier']
            if g['key'] in self.changed:
                out.append(f'{what}: {why} (a new cause)')
            elif g['key'] in self.new:
                out.append(f'{what}: {why} (new)')
            else:
                out.append(f"{what}: {why} (listed in {g['runs']} consecutive runs)")
        return out


def previous_ledger(previous_meta) -> dict:
    ledger = (previous_meta or {}).get(LEDGER) if isinstance(previous_meta, dict) else None
    return dict(ledger) if isinstance(ledger, dict) else {}


def reconcile(previous_meta, gaps, now: str, *, legacy=None, legacy_seen: str | None = None,
              runs_needed: int = STANDING_RUNS) -> Verdict:
    """Count this run's gaps against the previous run's ledger.

    previous_meta: the meta of the feed's previous events file. gaps: this run's gaps (module docstring); a key given
    twice is one gap (the first). legacy: {key: cause} the previous file listed in the reader's older format, before
    the ledger: such a gap, absent from the ledger, counts the previous run as one run with that cause (a reader's
    first run with the ledger does not fail again on items it already listed). legacy_seen: that previous run's time.
    """
    old = previous_ledger(previous_meta)
    legacy = legacy or {}
    ledger, out, new, changed, unconfirmed = OrderedDict(), [], [], [], []
    for g in gaps:
        key = str(g['key'])
        if key in ledger:
            continue
        gap = {'key': key, 'url': g.get('url'), 'cause': str(g['cause']), 'barrier': g.get('barrier') or g['cause'],
               'source_side': bool(g.get('source_side')), 'unit': g.get('unit') or 'document'}
        for k in ('reason', 'label'):
            if g.get(k):
                gap[k] = g[k]
        if g.get('recorded'):
            gap['recorded'] = True
        prev = old.get(key)
        if prev is None and key in legacy and str(legacy[key]) == gap['cause']:
            prev = {'cause': gap['cause'], 'runs': 1, 'first_seen': legacy_seen or now}
        if prev and str(prev.get('cause')) == gap['cause']:
            runs = int(prev.get('runs') or 1) + 1
            first = prev.get('first_seen') or now
            recorded_before = True
        else:
            runs, first, recorded_before = 1, now, False
            if prev:
                gap['cause_was'] = prev.get('cause')
                changed.append(key)
            new.append(key)
        gap.update(first_seen=first, last_seen=now, runs=runs)
        gap['standing'] = bool(gap.get('recorded') or (recorded_before and (gap['source_side'] or runs >= runs_needed)))
        if gap.get('recorded') and key in new and key not in changed:
            new.remove(key)          # recorded in a reviewed reference file: known before this run
        if not gap['standing'] and recorded_before:
            unconfirmed.append(key)
        ledger[key] = {k: gap[k] for k in ('url', 'cause', 'barrier', 'source_side', 'first_seen', 'last_seen', 'runs')
                       if gap.get(k) is not None}
        out.append(gap)
    return Verdict(dict(ledger), out, new, changed, unconfirmed)


def _note(barrier: str, items: list[dict], unit: str, notes: dict | None) -> str:
    if notes and barrier in notes:
        text = notes[barrier]
        return text(len(items)) if callable(text) else text
    one, many = UNITS.get(unit, UNITS['document'])
    n = len(items)
    return (f"{n} {one if n == 1 else many} listed by this source could not be read ({barrier}). We list each with "
            "its address and when we first saw it.")


def barriers(verdict: Verdict, notes: dict | None = None) -> list[dict]:
    """meta.barriers entries for every gap of the run, grouped by barrier label in the order first given:
    {barrier, documents (document and notice units only), items [{url, label?, reason?, first_seen, standing}], first_seen,
    note}. notes: {barrier: text or callable(count)} to word a barrier's note."""
    groups: OrderedDict[str, list[dict]] = OrderedDict()
    for g in verdict.gaps:
        groups.setdefault(g['barrier'], []).append(g)
    out = []
    for barrier, gs in groups.items():
        unit = gs[0]['unit']
        items = [{k: v for k, v in (('url', g.get('url')), ('label', g.get('label')), ('reason', g.get('reason')),
                                    ('first_seen', g['first_seen']), ('standing', g['standing'])) if v is not None}
                 for g in gs]
        entry = {'barrier': barrier}
        if unit in ('document', 'notice'):        # a notice is a document (one PDF): counted as the tally counts
            entry['documents'] = len(items)
        entry.update(items=items, first_seen=min(g['first_seen'] for g in gs), note=_note(barrier, items, unit, notes))
        out.append(entry)
    return out


def meta_fields(verdict: Verdict, notes: dict | None = None, existing_barriers=None) -> dict:
    """The meta keys a reader adds: gap_ledger, barriers (after the reader's own existing ones), standing_gaps and
    new_gaps (counts)."""
    return {LEDGER: verdict.ledger,
            'barriers': list(existing_barriers or []) + barriers(verdict, notes),
            'standing_gaps': len(verdict.standing), 'new_gaps': len(verdict.new)}
