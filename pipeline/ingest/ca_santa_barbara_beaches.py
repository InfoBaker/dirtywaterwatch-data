"""Santa Barbara County ocean water stations: current status with observation history."""
import json
import re
import sys
from ingest import ca_county_beach_common as C

SOURCE_ID = 'ca-santa-barbara-beach'
URL = 'https://services.arcgis.com/KkJhFbLnXVqahKz2/ArcGIS/rest/services/Ocean_Water_Quality_Points_Public/FeatureServer/0'
AUTHORITY = 'Santa Barbara County Environmental Health Services'
STATUS = {'Open': 'OPEN', 'Closed': 'CLOSED', 'Warning': 'ADVISORY', 'Rain': 'RAIN ADVISORY', 'Open *': 'ADVISORY'}


def stated_reason(notes, name=''):
    """Read affirmative local propositions, not bags of positive/negative words.

    An imperative such as "do not swim" cannot negate a separate reason. Requiring
    the subject and affirmative predicate together also excludes conditional,
    sampling and other-beach statements without a document-wide word blacklist.
    These fragments are evidence only; they never supply a start or reopening.
    """
    place = r'(?:(?:the|this)\s+)?(?:beach|swimming area|water|outfall)'
    if name:
        place = rf'(?:{re.escape(name)}|{place})'
    bacteria = r'bacteri(?:a|al)(?:\s+(?:levels?|counts?|results?))?'
    contaminant = (rf'(?:(?:a|an|the)\s+)?(?:(?:elevated|high|excessive)\s+(?:levels?\s+of\s+)?)?'
                   rf'(?:{bacteria}|(?:raw\s+)?sewage(?:\s+(?:spill|release|overflow|leak|discharge))?'
                   r'|sewer\s+(?:spill|release|overflow|leak|discharge)|(?:harmful\s+)?algal\s+bloom|cyanobacteria)')
    exceedance = rf'{bacteria}\s+(?:(?:have|has)\s+)?(?:exceed(?:s|ed)?|violat(?:e|es|ed))\s+(?:state\s+)?(?:standards|limits)'
    closure = rf'(?:{place}\s+)?(?:(?:is|was|remains|has been)\s+)?(?:closed|under (?:an? )?(?:advisory|warning))'
    date = (r'(?:January|February|March|April|May|June|July|August|September|October|November|December)'
            r'\s+\d{1,2}(?:,?\s+\d{4})?')
    # A local closure explicitly attributed to contamination is already a reason;
    # later warnings/qualifiers must not erase it or add a second, negated cause.
    causal = re.compile(
        rf'(?i)^(?:on\s+{date},?\s+)?(?:{closure}|no swimming)\s+'
        rf'(?:(?:due to|because of)\s+{contaminant}|because\s+{exceedance})\b')
    finding = re.compile(
        rf'(?i)^(?:{exceedance}|(?:elevated|high|excessive)\s+(?:levels?\s+of\s+)?{bacteria}'
        rf'(?:\s+(?:were|are|have been)\s+(?:detected|reported|found))?'
        rf'|sewage\s+(?:reached|entered|contaminated)\s+{place})'
        rf'(?:\s+(?:at|in)\s+{place})?(?:\s+on\s+{date})?[.!?]?$')
    statements = re.split(r'(?<=[.!?])\s+|\n\s*\n', notes)
    reasons = []
    for statement in statements:
        for part in statement.split(';'):
            part = ' '.join(part.split())
            # A conditional premise governs its conjunctions too. A following
            # independent statement can still supply its own affirmative reason.
            if re.match(r'(?i)^(?:if|when|whenever|unless)\b', part):
                continue
            for clause in re.split(r'(?i),?\s+\b(?:but|and)\b\s+', part):
                match = causal.match(clause) or finding.fullmatch(clause)
                if match and not re.search(r'(?i)\b(?:if|when|whenever|unless)\b',
                                           clause[match.end():].split(',')[0]):
                    reasons.append(match[0])
    return ' '.join(reasons)


def parse(document, layer):
    rows = []
    for f in C.arcgis_rows(document):
        a = f['attributes']
        if a.get('Beach_status') not in STATUS or not a.get('Identifier') or not a.get('Beach_Name'):
            raise ValueError('Unrecognized Santa Barbara station status or identity')
        lat, lon = C.point(f)
        notes = a.get('Notes') or ''
        # Source status plus reported bacteria results, not our threshold calculation.
        cause = notes if a['Beach_status'] == 'Rain' else stated_reason(notes, a['Beach_Name'])
        if a['Beach_status'] == 'Warning':
            cause = '; '.join([a['Beach_status'], *(f"{field['alias']}: {a[field['name']]}" for field in layer['fields']
                                if field['name'] in ('entercoccus_result', 'total_coliform_result', 'e_coli_result') and a.get(field['name']) is not None), cause])
        rows.append(dict(station_id=a['Identifier'], name=a['Beach_Name'], status=STATUS[a['Beach_status']],
                         cause=cause or None, lat=lat, lon=lon, attributes=a,
                         updated_at=C.epoch(a.get('StatusDate'), date_only=True), published_at=None, update_precision='day',
                         layer_updated_at=C.epoch(layer.get('editingInfo', {}).get('lastEditDate')),
                         date_basis='StatusDate dates the station status to the day; it does not state when the advisory began.'))
    return rows


def build(rows, fetched, previous):
    return C.observations(SOURCE_ID, rows, 'Santa Barbara', AUTHORITY, URL, fetched, previous)


def fetch():
    layer = json.loads(C.get(URL + '?f=json'))
    return {'layer': layer, 'stations': json.loads(C.get(C.query_url(URL)))}


def normalize(payload, fetched, previous):
    rows = parse(payload['stations'], payload['layer'])
    if len(rows) < previous.get('meta', {}).get('stations', 0):
        raise ValueError('Santa Barbara station inventory shrank; retain previous observation')
    return build(rows, fetched, previous.get('records', [])), {'stations': len(rows), 'snapshot': True}


def main(argv=None):
    return C.run(sys.modules[__name__], argv)


if __name__ == '__main__':
    sys.exit(main())
