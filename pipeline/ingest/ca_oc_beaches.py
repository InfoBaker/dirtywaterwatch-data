"""Orange County ocean health: current notices hourly and annual closure charts daily.

The home page is a current list, not an archive. Annual PDFs supply closure dates,
spill numbers, changing closure extents, cause and source-estimated volumes. Each
area phase has its own record under the shared spill number; its closing and
reopening or reduction dates are beach-action dates, never discharge dates. A chart
revision replaces the same identity. A missing current notice has no inferred end.
No coordinates, receipt or publication times are invented. The home page's posted
on date has Pacific day precision. Source text is retained in raw.

The Mac cannot reach ocbeachinfo.com (2026-11-28). Public page text and 2025/2026
chart text were verified through the web client; the parser deliberately fails on
an unrecognized layout instead of accepting an empty archive. Recheck native PDF
extraction on the runner. --backfill YEAR reads discovered charts from that year;
normal reads request this year and the previous year. Cached charts are checked
at most daily. --file replays saved home HTML and does not fetch charts.

The turn of a year (2027-01-01): the county posts a year's chart some time after
the year begins. A download page that lists last year's chart and none for this
year is a clean check, and every chart it lists in the window is read; a page that
lists neither is an error. While this year's chart is not listed, a PDF link on
the county's host whose file name or label names this year and the word
"closure", and that discover_charts does not take as a chart, is an error too, so
a new chart under another name is not missed. A PDF is told by the path of its
address, so a query or a fragment does not hide it; the folders of the address
(an upload folder names the month of the upload) are not read for the year.
meta.charts_listed keeps the years the page listed. The year comes from clock().

Native home HTML read on the runner 2026-12-10: notices may be listed under an
area link ("Huntington Harbour:" then Coral Cay Beach and others); each listed
notice carries the area in its text. The empty advisory list reads "advisory
warnings". Each section accepts only its own known empty-state wording.

The water a notice names (2026-12-10): raw.area is the place the county names
first, the heading of its list ("Huntington Harbour") or the text before the
first dash ("Seal Beach"). When that place is a harbour or bay, the notice is the
county's for the water it names: raw.advisory_extent "named_water", so the build
colours that water while the county lists the notice and marks it at a point of
the water's record (build/status.py NAMED_RECORD_POINT_SOURCES); the notice gives
no point of its own. A city or beach name ("Seal Beach", "Laguna Beach") is not a
water: those notices keep their placement as before.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

import requests
from pypdf import PdfReader

from common import BUILD_DIR, EVENTS_DIR, HEADERS, error_detail, error_text, event, read_json, write_events, write_json
from ingest.ca_county_beach_common import TZ, day, digest, retain, text

SOURCE_ID = 'ca-ocbeachinfo'
PAGE = 'https://ocbeachinfo.com/'
DOWNLOAD = PAGE + 'download/'
STATE_FILE = BUILD_DIR / 'ca-ocbeachinfo-state.json'
AUTHORITY = 'Orange County Health Care Agency, Ocean Water Protection Program'
HOSTS = ('ocbeachinfo.com', 'www.ocbeachinfo.com')
CHART_NAME = re.compile(r'(?i)Closure[-_ ]Chart[-_ ](\d{4})')


def clock():
    """The time of the read, in UTC: the one place the reader takes the clock."""
    return datetime.now(timezone.utc)


def chart_url(year):
    return PAGE + f'wp-content/uploads/Closure-Chart-{year}-for-OCBeachInfo.pdf'


class PageParser(HTMLParser):
    """Semantic headings, links and lists; no dependency on WordPress styling/classes."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.links = []
        self.href = None
        self.anchor = []
        self.heading = None
        self.heading_text = []
        self.lists = []          # open lists, by the number of the outermost one
        self.list_count = 0

    def handle_starttag(self, tag, attrs):
        if re.fullmatch(r'h[1-6]', tag):
            self.heading = tag
            self.heading_text = []
        if tag in ('ul', 'ol'):
            self.list_count += 1
            self.lists.append(self.list_count)
        if tag == 'a':
            self.href = dict(attrs).get('href', '')
            self.anchor = []
        elif self.href is not None and tag in ('br', 'p', 'div', 'li'):
            self.anchor.append(' ')     # a line break inside a link separates words

    def handle_data(self, data):
        if self.heading:
            self.heading_text.append(data)
        elif self.href is not None:
            self.anchor.append(data)
        else:
            self.parts.append(('text', data))

    def handle_endtag(self, tag):
        if tag == self.heading:
            self.parts.append(('heading', ' '.join(self.heading_text)))
            self.heading = None
        if tag in ('ul', 'ol') and self.lists:
            self.lists.pop()
        if tag == 'a' and self.href is not None:
            # Inline tags inside a link do not separate words ("14<sup>th</sup> Street").
            label = ''.join(self.anchor)
            self.links.append((self.href, label))
            self.parts.append(('link', (self.href, label, self.lists[0] if self.lists else None)))
            self.href = None


# The county's empty-list statement per section. ADVISORIES has read "advisory warnings" since
# 2026-12-10; any other wording fails until reviewed.
EMPTY_STATES = {'CLOSURES': ('closures',), 'WARNINGS': ('warnings',),
                'ADVISORIES': ('advisories', 'advisory warnings')}
POSTED = re.compile(r'(?i)\(posted on (\d{1,2}/\d{1,2}/\d{4})\)')


def section_notices(links):
    """(url, title, group) per notice. An undated link ending in a colon, followed by a list of links
    (Huntington Harbour: then Coral Cay Beach and others), names the area of each notice in that list;
    it is not a notice itself. Without a list after it, it stays a notice of its own."""
    notices, group = [], None     # group: [url, title, the list it heads or None]
    for href, label, listed in links:
        url, title = urljoin(PAGE, href), text(label)
        if not title or title.lower() in ('more information', 'back to top of page'):
            continue
        if group and listed and group[2] in (None, listed):
            group[2] = listed
            notices.append((url, f'{group[1]} {title}', group[1]))
            continue
        if group and group[2] is None:
            notices.append((group[0], group[1], None))
        group = None
        if not listed and title.endswith(':') and not POSTED.search(title):
            group = [url, title, None]
        else:
            notices.append((url, title, None))
    if group and group[2] is None:
        notices.append((group[0], group[1], None))
    return notices


def parse_current(html):
    parser = PageParser()
    parser.feed(html)
    sections = {}
    active = None
    for kind, content in parser.parts:
        if kind == 'heading':
            label = text(content).upper().strip(': ')
            active = label if label in ('CLOSURES', 'WARNINGS', 'ADVISORIES') else None
            if active:
                sections.setdefault(active, {'text': [], 'links': []})
        elif active:
            sections[active]['links' if kind == 'link' else 'text'].append(content)
    if set(sections) != {'CLOSURES', 'WARNINGS', 'ADVISORIES'}:
        raise ValueError('county beach notice sections are missing')
    rows = []
    for label, section in sections.items():
        prose = text(' '.join(section['text']))
        links = section_notices(section['links'])
        empty = '|'.join(re.escape(words) for words in EMPTY_STATES[label])
        no_notices = re.search(r'(?i)no ocean,? harbor,? or bay water (?:' + empty + r') are currently in effect', prose)
        if not links and not no_notices:
            # A new unlinked notice or a changed structure needs review; never erase the last good list.
            raise ValueError('county beach notice section has no recognized notice or empty-state statement')
        for url, title, group in links:
            if no_notices:
                raise ValueError('county beach section contradicts its notice links')
            m = POSTED.search(title)
            rows.append({'section': label, 'title': title, 'url': url, 'posted_on': m[1] if m else None,
                         'extent': title[:m.start()].strip() if m else title,
                         **({'group': group} if group else {}),
                         # These paragraphs state why the program issues warnings/advisories. A closure's
                         # generic immediate-health-hazard language is not a water-quality reason.
                         'program_reason': prose if label in ('WARNINGS', 'ADVISORIES') else None})
    return rows


# A place the county names first that is a water: a harbour or bay ("Huntington Harbour", "Newport Bay",
# "Dana Point Harbor"). Cities and beaches ("Seal Beach", "Laguna Beach") are not.
NAMED_WATER = re.compile(r'(?i)\b(?:harbou?r|bay)$')


def notice_area(row):
    """The place the county names first: the heading of the list the notice is in, without its colon, else the
    text before the first spaced dash ("Seal Beach – 150 feet upcoast ..."); None when the notice has neither."""
    if row.get('group'):
        return row['group'].rstrip(': ').strip() or None
    m = re.match(r'(.+?)\s+[–—-]\s+', row['extent'] or '')
    return m[1].strip() if m else None


def current_records(rows, at):
    records = []
    for row in rows:
        start = day(row['posted_on']) if row['posted_on'] else None
        key = 'current-' + digest(row['section'], row['extent'], start)
        cause = row['program_reason'] or None
        area = notice_area(row)
        named = bool(area and NAMED_WATER.search(area))
        records.append(event(source_id=SOURCE_ID, source_record_id=key,
                             event_type='beach_closure' if row['section'] == 'CLOSURES' else 'beach_advisory',
                             status='advisory_active', outfall_name=row['extent'], waterbody_text=row['extent'],
                             started_at=start, time_precision='day' if start else None, fetched_at=at,
                             authority=AUTHORITY, advice_text=row['title'], source_url=PAGE,
                             raw={'row': row, 'cause': cause, 'state': 'CA', 'county': 'Orange',
                                  'time_zone': 'America/Los_Angeles', '_poll_confirmed': True,
                                  'collection': 'current', '_first_seen_at': at, '_last_seen_in_source': at,
                                  '_identity_basis': 'Our key combines the notice section, affected area and posted date.',
                                  **({'area': area} if area else {}),
                                  # the county names the harbour or bay: its notice is for that water (build/status.py
                                  # names_its_water), shown at the water's record point since the notice gives none
                                  **({'advisory_extent': 'named_water',
                                      'advisory_extent_basis': f'The county lists this notice under {area}, the '
                                                               'water it names. The notice gives no point.'}
                                     if named else {})},
                             parse_error=None if start else 'The notice gives no recognized posting date.'))
    return records


ROW = re.compile(r'(?m)(?:^|\n)\s*(\d+[a-z]?)\s+(\d{2}-\d{3,})\s+(\d{1,2}/\d{1,2}/\d{4})\s+'
                 r'(?:(\d{1,2}/\d{1,2}/\d{4})(?:\s*\(reduced\s+on\))?\s+)?(\d+)\s+([\d.]+)\s+')
# Agency/cause cell starts, as read in the 2024-2026 charts. Unknown agencies remain in the source
# body; no guess is used to populate a receiving water or cause field.
AGENCY = re.compile(r'(?im)^(PPO\s*[–-]|Moulton Niguel Water|Costa Mesa Sanitation|Los Angeles County\s*$|Orange County Parks|Same as above)')
VOLUME = re.compile(r'(?i)(?:Original reported volume\s*)?~?\s*[\d,]+\s+gallons?\s+(?:total spilled|spilled|sewage|recovered|released)')


def chart_records(content, url, at, year):
    title = re.search(r'OCEAN AND BAY WATER CLOSURES\s+(\d{4})', content, re.I)
    if not title or int(title[1]) != year:
        raise ValueError('closure chart year or heading mismatch')
    matches = list(ROW.finditer(content))
    all_spills = re.findall(r'\b\d{2}-\d{3,}\b', content)
    if not matches or [m[2] for m in matches] != all_spills:
        raise ValueError('closure chart rows could not all be parsed')
    groups = defaultdict(list)
    for index, m in enumerate(matches):
        if int(m[2][:2]) != year % 100:
            raise ValueError('closure chart contains a spill from another year')
        body = content[m.end():matches[index + 1].start() if index + 1 < len(matches) else len(content)]
        body = re.split(r'\n\s*\*\s*Amount Spilled', body)[0].strip()
        am = AGENCY.search(body)
        area, rest = (text(body[:am.start()]), body[am.start():]) if am else (None, body)
        vm = VOLUME.search(rest)
        if vm:
            agency, volumes = (text(rest[:vm.start()]) if am else None), text(rest[vm.start():])
        else:
            agency, volumes = (text(rest) if am else None), None
        groups[m[2]].append({'row_number': m[1], 'spill_number': m[2], 'date_closed': m[3], 'date_opened': m[4],
                             'days_closed': m[5], 'beach_mile_days': m[6], 'area': area, 'agency_reason': agency,
                             'amount_spilled': volumes, 'source_text': body,
                             'reduced_on': 'reduced' in m[0].lower()})
    records = []
    for number, phases in groups.items():
        phases.sort(key=lambda p: (day(p['date_closed']), p['row_number']))
        first = phases[0]
        if any(p['date_opened'] and day(p['date_opened']) < day(p['date_closed']) for p in phases):
            raise ValueError('closure chart reopening precedes closure')
        # Do not bridge separated closures that reused a spill number.
        if any(not a['date_opened'] or day(b['date_closed']) != day(a['date_opened']) for a, b in zip(phases, phases[1:])):
            raise ValueError('closure chart phases are not contiguous')
        volume_text = ' '.join(dict.fromkeys(p['amount_spilled'] for p in phases if p['amount_spilled']))
        amounts = {}
        # The final stated amount for each measure wins; never spilled minus recovered.
        for m in re.finditer(r'(?i)([\d,]+(?:\.\d+)?)\s+gallons?\s+(total spilled|spilled|sewage|recovered|released)', volume_text):
            field = {'total spilled': 'spilled', 'sewage': 'spilled'}.get(m[2].lower(), m[2].lower())
            amounts[field] = float(m[1].replace(',', ''))
        if not amounts:
            raise ValueError('closure chart has no recognized source volumes')
        cause = first['agency_reason']
        phase_keys = set()
        for index, phase in enumerate(phases):
            start = day(phase['date_closed'])
            end = day(phase['date_opened']) if phase['date_opened'] else None
            # Keep the already published ID on its original area. Later phases use their
            # source start date. For additional phases on that date, add the source
            # row label so neither retention nor wording revisions lose an area.
            key = 'closure-' + number + (('-phase-' + start[:10]) if index else '')
            if key in phase_keys:
                key += '-row-' + phase['row_number']
            if key in phase_keys:
                raise ValueError('closure chart repeats a phase identity')
            phase_keys.add(key)
            records.append(event(source_id=SOURCE_ID, source_record_id=key,
                             event_type='beach_closure', status='advisory_lifted' if end else 'advisory_active',
                             outfall_name=phase['area'], waterbody_text=phase['area'],
                             started_at=start, ended_at=end, time_precision='day', fetched_at=at,
                             volume_gal=amounts.get('spilled') if index == 0 else None,
                             volume_text=volume_text if index == 0 else None, estimate_flag='estimated',
                             authority=AUTHORITY, source_url=url,
                             advice_text=phase['area'],
                             raw={'phases': phases, 'phase': phase, 'cause': cause, 'reason': 'Sewage spill',
                                  'spill_record_id': 'closure-' + number,
                                  'phase_end_kind': 'reduction' if phase['reduced_on'] else 'reopening' if end else None,
                                  'spill_number': number, 'volume_to_water_gal': amounts.get('released'),
                                  'volume_recovered_gal': amounts.get('recovered'), 'collection': 'chart',
                                  **({'_other_source_record': SOURCE_ID + ':closure-' + number} if index else {}),
                                  'state': 'CA', 'county': 'Orange', 'time_zone': 'America/Los_Angeles',
                                  '_columns_unparsed': phase['area'] is None,
                                  '_time_basis': 'Dates for this closure area from the county chart; an area may end when the closure is reduced.',
                                  '_phase_basis': 'We group contiguous closure areas by the source spill number; each area keeps its own dates.'}))
    return records


def reconcile_current(records):
    """Retain both citations/IDs, but let an exact chart phase supply the action window.

    Recompute only our own links, including on cached-chart reads. No fuzzy area
    match or posting-date inference: ambiguous or conflicting records stay visible.
    """
    from ingest.ca_county_beach_link import local_day, norm

    def key(r):
        area, start = norm(r.get('outfall_name')), local_day(r.get('started_at'))
        return (r['event_type'], area, start) if area and start else None

    charts = defaultdict(list)
    for r in records:
        raw = r.get('raw') or {}
        # An old aggregate spanning several areas must first be reread as phases.
        if raw.get('collection') == 'chart' and (raw.get('phase') or len(raw.get('phases') or []) == 1):
            if not r.get('duplicate_of') and key(r):
                charts[key(r)].append(r)
    for r in records:
        raw = r.get('raw') or {}
        if raw.get('_chart_reconciled'):
            r['duplicate_of'] = None
            for field in ('_chart_reconciled', '_duplicate_basis', '_other_source_record', 'copy_of'):
                raw.pop(field, None)
        if raw.get('collection') != 'current' or r.get('duplicate_of'):
            continue
        matches = charts.get(key(r), [])
        if len(matches) != 1:
            continue
        target = matches[0]
        if r.get('ended_at') and local_day(r['ended_at']) != local_day(target.get('ended_at')):
            continue
        r['duplicate_of'] = target['event_id']
        raw.update(_chart_reconciled=True, _other_source_record=target['event_id'],
                   _duplicate_basis='The county chart gives the same action, affected area and local issue date.',
                   copy_of={k: target[k] for k in ('event_id', 'source_id', 'source_url')})
    return records


def discover_charts(html):
    parser = PageParser()
    parser.feed(html)
    charts = {}
    for href, label in parser.links:
        url = urljoin(DOWNLOAD, href)
        if urlparse(url).hostname not in HOSTS:
            continue
        m = CHART_NAME.search(url)
        if m and url.lower().endswith('.pdf'):
            charts[int(m[1])] = url
    if not charts:
        raise ValueError('county closure chart links are missing')
    return charts


def other_closure_pdfs(html, year, charts):
    """While the year's chart is not among charts (discover_charts), the PDF links on the county's host whose file
    name or label names the year and the word "closure" and that discover_charts does not take as a chart (the
    year's chart posted under another name). A PDF is told by the path of the parsed address; the file name is the
    path's last part."""
    if year in charts:
        return []
    parser = PageParser()
    parser.feed(html)
    found = []
    for href, label in parser.links:
        url = urljoin(DOWNLOAD, href)
        parts = urlparse(url)
        if parts.hostname not in HOSTS or not unquote(parts.path).lower().endswith('.pdf'):
            continue
        if CHART_NAME.search(url) and url.lower().endswith('.pdf'):
            continue                            # discover_charts takes it as a chart
        words = f"{unquote(parts.path.rsplit('/', 1)[-1])} {label}"
        if re.search(rf'(?<!\d){year}(?!\d)', words) and re.search(r'(?i)(?<![a-z])closures?(?![a-z])', words):
            found.append(url)
    return found


def pdf_text(data):
    # Preserve cell line order. Strict row/column/count checks reject unsupported PDF layouts.
    return '\n'.join(page.extract_text() or '' for page in PdfReader(io.BytesIO(data)).pages)


def get(session, url):
    response = session.get(url, timeout=(15, 60))
    response.raise_for_status()
    return response


def main(argv=None):
    from build.redact import redact_events
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--file', help='replay saved home HTML, no chart requests')
    ap.add_argument('--chart-file', action='append', default=[], help='YEAR=path to extracted chart text')
    ap.add_argument('--backfill', type=int)
    ap.add_argument('--out')
    ap.add_argument('--state')
    args = ap.parse_args(argv)
    out = Path(args.out) if args.out else EVENTS_DIR / f'{SOURCE_ID}.json'
    state_path = Path(args.state) if args.state else STATE_FILE
    previous = (read_json(out, {}) or {}).get('records', [])
    state = read_json(state_path, {}) or {}
    at = clock().replace(microsecond=0).isoformat().replace('+00:00', 'Z')
    session = requests.Session()
    session.headers.update(HEADERS)
    errors, new, charts_read, charts_listed = [], [], [], []
    try:
        html = Path(args.file).read_text() if args.file else get(session, PAGE).text
        new = current_records(parse_current(html), at)
    except Exception as exc:
        write_events(SOURCE_ID, [], ok=False, error=error_text(exc), path=out)
        print(f'{SOURCE_ID}: FAILED {error_detail(exc)}', file=sys.stderr)
        return 1
    if args.file:
        for value in args.chart_file:
            year, filename = value.split('=', 1)
            try:
                new.extend(chart_records(Path(filename).read_text(), chart_url(int(year)), at, int(year)))
                charts_read.append(int(year))
            except Exception as exc:
                errors.append(error_text(exc))
    else:
        last = datetime.fromisoformat(state['charts_checked_at'].replace('Z', '+00:00')) if state.get('charts_checked_at') else None
        if args.backfill is not None or last is None or clock() - last >= timedelta(days=1):
            try:
                download = get(session, DOWNLOAD).text
                charts = discover_charts(download)
                charts_listed = sorted(charts)
                year = clock().astimezone(TZ).year
                if other_closure_pdfs(download, year, charts):
                    errors.append(error_text(ValueError('county download page links a closure PDF for this year '
                                                        'that is not in the chart form')))
                since = args.backfill if args.backfill is not None else year - 1
                # early in a year the county lists last year's chart and none yet for this year: a clean check
                selected = {y: url for y, url in charts.items() if since <= y <= year}
                if not selected:
                    raise ValueError('county closure charts for this year and last are unavailable')
                for y, url in sorted(selected.items()):
                    try:
                        new.extend(chart_records(pdf_text(get(session, url).content), url, at, y))
                        charts_read.append(y)
                    except Exception as exc:
                        errors.append(error_text(exc))
                if not errors:
                    state['charts_checked_at'] = at
                    write_json(state_path, state)
            except Exception as exc:
                errors.append(error_text(exc))
    records = reconcile_current(retain(new, previous, at, scope={'current'}))
    records = redact_events(records)
    write_events(SOURCE_ID, records, ok=not errors, partial=bool(errors), error='; '.join(errors) or None, path=out,
                 meta={'registry_ids': [SOURCE_ID], 'page': PAGE, 'charts_read': charts_read,
                       'charts_listed': charts_listed,
                       'time_basis': 'County posting, closure and reopening dates, Pacific day precision.',
                       'caveat': 'Current notices are retained when they leave the list; disappearance gives no reopening date.'})
    print(f'{SOURCE_ID}: {len(new)} rows read; {len(records)} retained records; {len(errors)} chart errors')
    return int(bool(errors))


if __name__ == '__main__':
    sys.exit(main())
