"""San Mateo's dated beach/creek postings and county-published map points."""
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urljoin
from ingest import ca_county_beach_common as C

SOURCE_ID = 'ca-san-mateo-beach'
URL = 'https://smchealth.org/8-27-beach-and-creek-updates/'
PROGRAM = 'https://smchealth.org/division/divisions/environmental-health-services/permits-business-services/water-protection-and-land-use/beach-creek-monitoring-program/'
POINTS = 'https://www.google.com/maps/d/kml?mid=1Y0U-5M0-ej_PnH8i1mJYFaXBlok-8fE&forcekml=1'
AUTHORITY = 'San Mateo County Environmental Health Services'
CAUSE = 'Warning signs are posted when bacterial standards have exceeded state swimming standards but there is no confirmed source of contamination.'


def identity(name):
    name = re.sub(r'\s*\(.*?\)', '', name).strip().upper()
    name = {'AQUATIC PARK': 'PARKSIDE AQUATIC PARK', 'GAZOS CREEK BEACH': 'GAZOS CREEK BEACH ACCESS'}.get(name, name)
    return re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')


class PostingList(HTMLParser):
    """HTML permits an li to end at the next li or its enclosing ul."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.items = []
        self.current = None
        self.unparsed = []

    def finish_item(self):
        if self.current is not None:
            self.items.append(' '.join(' '.join(self.current).split()))
            self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == 'li':
            self.finish_item()
            self.current = []

    def handle_endtag(self, tag):
        if tag in ('li', 'ul'):
            self.finish_item()

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)
        elif data.strip():
            self.unparsed.append(data)


def parse(body):
    content = re.search(r'(?is)<div class="entry-content">(.*?)</div>', body)
    if not content:
        raise ValueError('Missing San Mateo bulletin content')
    body = content[1]
    dated = re.search(r'San Mateo County Beach and Creek Postings for (\w+ \d{1,2}, \d{4}), based off samples collected (\w+ \d{1,2}, \d{4})', C.text(body))
    if not dated:
        raise ValueError('Missing San Mateo bulletin and sampling dates')
    def stamp(value):
        return datetime.strptime(value, '%B %d, %Y').replace(tzinfo=C.TZ).isoformat()
    rows = []
    groups = re.findall(r'(?is)<p>\s*<strong>([^<]*)</strong>\s*</p>\s*(<ul>.*?</ul>|<p>\s*None\.?\s*</p>)', body)
    expected = {'BEACH (PACIFIC-SIDE) POSTINGS:', 'CREEK POSTINGS:', 'BEACH (BAYSIDE) POSTINGS:'}
    found = set()
    for header, listing in groups:
        header = C.text(header)
        if header not in expected:
            continue
        found.add(header)
        if listing.lower().startswith('<p>'):
            continue  # Explicit None, matched by the section grammar above.
        parser = PostingList()
        parser.feed(listing)
        parser.close()
        if parser.unparsed or any(not name for name in parser.items):
            raise ValueError('Unparsed San Mateo posting list')
        for name in parser.items:
            if name.lower().rstrip('.') in ('none', 'no postings'):
                continue
            rows.append(dict(station_id=identity(name), name=name, status='ADVISORY', cause=CAUSE,
                             section=header, cause_source_url=PROGRAM, update_precision='day'))
    if found != expected:
        raise ValueError('Incomplete or changed San Mateo posting sections')
    return rows, stamp(dated[1]), stamp(dated[2])


def stations(body):
    ns = {'k': 'http://www.opengis.net/kml/2.2'}
    points = {}
    for pm in ET.fromstring(body).findall('.//k:Placemark', ns):
        name = pm.findtext('k:name', namespaces=ns)
        coords = pm.findtext('.//k:Point/k:coordinates', namespaces=ns)
        if not name or not coords:
            continue
        lon, lat = map(float, coords.strip().split(',')[:2])
        C.point({'geometry': {'x': lon, 'y': lat}})
        key = identity(name)
        if key in points:
            raise ValueError('Duplicate San Mateo map identity')
        points[key] = dict(name=name, lat=lat, lon=lon)
    if not points:
        raise ValueError('Missing San Mateo county map points')
    return points


def build(rows, published, sampled, points, fetched, previous, url=URL):
    located = []
    for row in rows:
        p = points.get(row['station_id'], {})
        located.append({**row, 'lat': p.get('lat'), 'lon': p.get('lon'), 'sampled_at': sampled,
                        'updated_at': published, 'coordinate_source_url': POINTS, 'coordinate_station': p})
    return C.observations(SOURCE_ID, located, 'San Mateo', AUTHORITY, url, fetched, previous, published)


def fetch():
    program = C.get(PROGRAM)
    links = re.findall(r'(?is)<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', program)
    urls = list(dict.fromkeys(urljoin(PROGRAM, href) for href, title in links if 'Beach and Creek Updates' in C.text(title)))
    if len(urls) != 1 or not urls[0].startswith('https://smchealth.org/'):
        raise ValueError('Ambiguous current San Mateo beach bulletin')
    return {'html': C.get(urls[0]), 'url': urls[0], 'points': C.get(POINTS)}


def normalize(payload, fetched, previous):
    rows, published, sampled = parse(payload['html'])
    return build(rows, published, sampled, stations(payload['points']), fetched, previous.get('records', []), payload.get('url', URL)), {
        'postings': len(rows), 'snapshot': True, 'source_updated_at': published, 'sampled_at': sampled}


def main(argv=None):
    return C.run(sys.modules[__name__], argv)


if __name__ == '__main__':
    sys.exit(main())
