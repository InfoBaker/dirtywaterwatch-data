"""Deterministic SOAK annual archives, joined to pa_alcosan's existing start-time identities.

2015–2018: effective-date tables with three embedded status symbols, identified by exact
SHA-256 of embedded image streams (visually checked against the source). Unknown symbols or
unpaired table rows fail the document, retaining its previous read. No OCR or model.
2019–2024: notification ID / template / message; 2025: Sent On / template / message.
Neither an annual document's year nor an effective date is a publication date.
"""
from __future__ import annotations

import hashlib
import io
import re
import unicodedata
from datetime import datetime, timedelta
from urllib.parse import urljoin

from pypdf import PdfReader, PdfWriter

from common import error_detail, save_raw

SITE = 'https://www.alcosan.org'
PARSER_VERSION = 2
ICON_STAGES = {
    '315187eca72a25475071d07e670cfb3c48820a369b2ea09bfbc9cc33ea6cc29b': 'effect',
    'ffe8fb80543f242f86eded70005b16d3ecda30db05180617b2542afa573b5f4e': 'ceased',
    '13f5a5ea6ed658f1fc1d1c2a728d5d57831a80d08d9d4b9b8c9dedeb9d652b95': 'dry',
    '60f687eb55fb04deef1c9c23ed0f328fe1d60934e6ea15c9b31a37f4e6e531f6': 'dry',
}
STATUS = {'effect': 'Overflows are in effect; Minimize contact with waterways',
          'ceased': 'Overflows have ceased; Waterways may still be impaired.',
          'dry': 'System is in dry weather operation; No advisories are in effect'}
MONTH = r'(?:January|February|March|April|May|June|July|August|September|October|November|December)'
EFFECTIVE = re.compile(rf'({MONTH}\s+\d{{1,2}}[,.]\s*\d{{4}})\s+(?:\d{{4}})?(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s+(\d{{1,4}}[:.]\s*\d{{2}}\s*[ap]\.?m\.?)', re.I)
MESSAGE_START = re.compile(r'Overflows\s+(?:are\s+in\s+effect|have\s+ceased)|System\s+is\s+in\s+dry\s+weather', re.I)
ROW_START = re.compile(r'(?m)^\s*(?:(\d{12,20})\s*|([A-Z][a-z]{2} \d{2}, 20\d{2} \d{2}:\d{2}:\d{2} E[DS]T)\s*)')


def archive_links(html: str) -> dict[int, str]:
    from ingest.pa_alcosan import _clean
    result = {}
    for href, label in re.findall(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.S | re.I):
        m = re.fullmatch(r'CSO Alert Data (20\d\d)', _clean(re.sub(r'<[^>]*>', ' ', label)))
        if m and int(m[1]) >= 2015 and '/docs/default-source/cso-advisories/' in href and '.pdf' in href:
            result[int(m[1])] = urljoin(SITE, href)
    return result


def _entry(year, url, **fields):
    return {'alert_date': '', 'status': '', 'in': None, 'out': None, 'dry': None,
            'archive_year': year, 'source_url': url, **fields}


def parse_messages(text: str, year: int, url: str) -> list[dict]:
    from ingest.pa_alcosan import _clean, TZ
    text = unicodedata.normalize('NFKC', text)
    text = re.sub(r'(?m)^\s*(?:Notification ID.*Message Body|Sent On.*Message Body|combined_sorted_ALCOSAN_SOAK|\d{1,2})\s*$', '', text)
    starts = list(ROW_START.finditer(text))
    if not starts:
        raise ValueError('annual notification table has no readable rows')
    entries = []
    for i, m in enumerate(starts):
        body = _clean(text[m.end():starts[i+1].start() if i+1 < len(starts) else len(text)])
        if re.search(r'\b(?:This is a )?test\b|Thank you for your interest', body, re.I) and not re.search(r'\bIn:', body):
            continue  # explicit test and seasonal welcome, not an overflow
        message = MESSAGE_START.search(body)
        message_body = body[message.start():] if message else body
        status = re.split(r'\b(?:In|Out|Dry)\s*:', message_body, maxsplit=1)[0].strip()
        fields = {}
        for k, v in re.findall(r'\b(In|Out|Dry)\s*:\s*(.*?)(?=\s*\b(?:In|Out|Dry)\s*:|$)', message_body):
            fields.setdefault(k.lower(), v.strip())
        sent = None
        if m[2]:
            dt = datetime.strptime(m[2][:-4], '%b %d, %Y %H:%M:%S').replace(tzinfo=TZ)
            if dt.tzname() != m[2][-3:]:
                raise ValueError('Sent On time zone conflicts with America/New_York')
            sent = dt.isoformat()
        entries.append(_entry(year, url, status=status, **fields, notification_id=m[1], sent_at=sent,
                              message_body=message_body, archive_row=i+1))
    if not entries:
        raise ValueError('annual notification table has no advisory rows')
    return entries


def status_rows(reader) -> list[dict]:
    """Match the effective-time text rows to the printed symbols in vertical order per page."""
    rows = []
    for page_no, page in enumerate(reader.pages, 1):
        icons = []
        def operand(op, args, cm, tm):
            if op != b'Do':
                return
            obj = page['/Resources']['/XObject'][args[0]].get_object()
            digest = hashlib.sha256(obj.get_data()).hexdigest()
            if digest not in ICON_STAGES:
                raise ValueError(f'unknown status symbol on page {page_no}')
            icons.append((cm[5], digest))
        text = page.extract_text(visitor_operand_before=operand)
        matches = list(EFFECTIVE.finditer(text))
        if len(matches) != len(icons) or not matches:
            raise ValueError(f'effective-time rows/status symbols do not pair on page {page_no}')
        for n, (m, (_, digest)) in enumerate(zip(matches, sorted(icons, reverse=True)), 1):
            rows.append({'stage': ICON_STAGES[digest], 'effective': f'{m[1]} - {m[2]}',
                         'page': page_no, 'row': n, 'symbol_sha256': digest})
    return rows


def status_entries(rows: list[dict], year: int, url: str) -> list[dict]:
    from ingest.pa_alcosan import _clean
    entries, start, end = [], None, None
    for row in rows:
        d, clock = row['effective'].split(' - ', 1)
        d = datetime.strptime(_clean(d).replace('.', ','), '%B %d, %Y')
        value = f'{d:%m/%d/%Y} - {_clean(clock)}'
        stage = row['stage']
        if stage == 'effect':
            start, end = value, None
        elif stage == 'ceased':
            end = value
        elif stage == 'dry' and start is None:
            continue  # season-opening dry status, no preceding advisory
        entries.append(_entry(year, url, status=STATUS[stage], **{'in': start, 'out': end,
                        'dry': value if stage == 'dry' else None}, effective_row=row))
        if stage == 'dry':
            start, end = None, None
    return entries


def parse_pdf(content: bytes, year: int, url: str) -> list[dict]:
    reader = PdfReader(io.BytesIO(content))
    if year <= 2018:
        return status_entries(status_rows(reader), year, url)
    writer = PdfWriter(clone_from=reader)
    pages = []
    for page in writer.pages:
        if page.rotation:
            page.transfer_rotation_to_content()
        pages.append(page.extract_text(extraction_mode='layout', layout_mode_space_vertically=False))
    return parse_messages('\n'.join(pages), year, url)


def entry_identity(entry: dict) -> tuple:
    """Source evidence, independent of row/page position, URL or our fetch timestamp.

    Include the stated values as well as the notice ID: a partly extracted notice
    with an intact ID must not erase previously readable times or wording.
    """
    return tuple(entry.get(k) for k in ('archive_year', 'notification_id', 'sent_at',
                                      'status', 'in', 'out', 'dry'))


def _covers(candidate: tuple, cached: tuple) -> bool:
    """A restored notice covers a degraded variant without requiring its blanks.

    Require the same year and source notice (notification ID or Sent On), and
    every nonempty cached value in a single newly read notice. Conflicting values
    and entries without a source identifier still need an exact match. This also
    recovers caches already containing degraded variants from earlier reads.
    """
    return (candidate[:3] == cached[:3] and any(cached[1:3])
            and all(old in (None, '') or new == old
                    for new, old in zip(candidate[3:], cached[3:])))


def fetch_archives(sess, state: dict, links: dict[int, str], now: str, refresh=False) -> list[str]:
    """Replace only a read covering all cached evidence; retain missing entries on a partial read."""
    store = state.setdefault('archives', {})
    errors = []
    for year, url in sorted(links.items()):
        old = store.get(str(year), {})
        if (not refresh and not old.get('partial') and old.get('url') == url and old.get('parser_version') == PARSER_VERSION
                and old.get('checked_at') and datetime.fromisoformat(now.replace('Z','+00:00')) -
                datetime.fromisoformat(old['checked_at'].replace('Z','+00:00')) < timedelta(days=30)):
            continue
        try:
            response = sess.get(url, timeout=60)
            response.raise_for_status()
            content = response.content
            digest = hashlib.sha256(content).hexdigest()
            entries = parse_pdf(content, year, url)
            if not entries:
                raise ValueError('annual archive has no advisory entries')
            if digest != old.get('last_attempt_sha256', old.get('sha256')):
                save_raw('pa-alcosan', content, f'archive-{year}.pdf')
            seen = {entry_identity(e) for e in entries}
            missing = [e for e in old.get('entries', [])
                       if entry_identity(e) not in seen
                       and not any(_covers(candidate, entry_identity(e)) for candidate in seen)]
            if missing:
                # Keep old evidence and its real fetch time; also retain newly read
                # evidence. Neither a valid PDF nor a nonempty parse proves a full year.
                retained = {entry_identity(e): dict(e, fetched_at=e.get('fetched_at') or old['checked_at'])
                            for e in old['entries']}
                for e in entries:
                    retained.setdefault(entry_identity(e), dict(e, fetched_at=now))
                store[str(year)] = {**old, 'entries': list(retained.values()), 'partial': True,
                                    'last_attempt_at': now, 'last_attempt_sha256': digest}
                raise ValueError(f'partial annual archive: {len(missing)} cached entries missing or changed; retained')
            store[str(year)] = {'url': url, 'sha256': digest, 'parser_version': PARSER_VERSION,
                                'checked_at': now, 'entries': entries, 'partial': False}
        except Exception as exc:
            errors.append(f'archive {year}: {error_detail(exc)}')
    return errors
