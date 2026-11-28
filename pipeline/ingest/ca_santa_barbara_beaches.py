"""Santa Barbara County ocean water stations: current status with observation history."""
import json
import re
import sys
from ingest import ca_county_beach_common as C

SOURCE_ID = 'ca-santa-barbara-beach'
URL = 'https://services.arcgis.com/KkJhFbLnXVqahKz2/ArcGIS/rest/services/Ocean_Water_Quality_Points_Public/FeatureServer/0'
AUTHORITY = 'Santa Barbara County Environmental Health Services'
STATUS = {'Open': 'OPEN', 'Closed': 'CLOSED', 'Warning': 'ADVISORY', 'Rain': 'RAIN ADVISORY', 'Open *': 'ADVISORY'}


def stated_reason(notes):
    """Keep affirmative contamination statements separate from sampling context."""
    statements = re.split(r'(?<=[.!?])\s+|\n\s*\n', notes)
    reasons = []
    for statement in statements:
        if re.search(r'(?i)\b(?:no|not|without|never)\b', statement):
            continue
        if re.search(r'(?i)\b(?:sewage|sewer)\s+(?:spill|release|overflow|leak|discharge)\b|'
                     r'\b(?:elevated|high|excessive)\s+(?:levels?\s+of\s+)?bacteri\w*\b|'
                     r'\bbacteri\w*\b[^.!?]*\b(?:exceed\w*|violat\w*)\b|'
                     r'\b(?:clos\w*|advisory|warning)\b[^.!?]*\b(?:due to|because of)\s+(?:sewage|bacteri\w*)\b', statement):
            reasons.append(statement.strip())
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
        cause = notes if a['Beach_status'] == 'Rain' else stated_reason(notes)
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
