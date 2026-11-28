"""SurfSafeSLO public station view: source-coded causes and undated status observations."""
import json
import sys
from ingest import ca_county_beach_common as C

SOURCE_ID = 'ca-slo-beach'
URL = 'https://services6.arcgis.com/M6e56DqzbdJf20YO/ArcGIS/rest/services/SurfSafeSLO_Public_View/FeatureServer/0'
AUTHORITY = 'San Luis Obispo County Public Health Department'
STATUS = {'Beach Open': 'OPEN', 'Beach Health Advisory': 'ADVISORY', 'Rain Advisory': 'RAIN ADVISORY',
          'Beach Closed': 'CLOSED', 'Other Advisory': 'ADVISORY'}


def parse(document, layer):
    domains = {f['name']: {v['code']: v['name'] for v in (f.get('domain') or {}).get('codedValues', [])} for f in layer['fields']}
    rows = []
    for f in C.arcgis_rows(document):
        a = f['attributes']
        if a.get('Status') not in STATUS or not a.get('Station') or not a.get('Station_Na'):
            raise ValueError('Unrecognized SurfSafeSLO station status or identity')
        message = domains.get('AdvisoryMessage', {}).get(a.get('AdvisoryMessage'))
        if not message:
            raise ValueError('Unknown SurfSafeSLO advisory message code')
        lat, lon = C.point(f)
        rows.append(dict(station_id=a['Station'], name=a['Station_Na'], status=STATUS[a['Status']],
                         cause=' '.join(x for x in (message.strip(), a.get('AdvisoryNotes')) if x),
                         attributes=a, status_definition=message, lat=lat, lon=lon, updated_at=None,
                         update_precision='poll', layer_updated_at=C.epoch(layer.get('editingInfo', {}).get('lastEditDate'))))
    return rows


def build(rows, fetched, previous):
    return C.observations(SOURCE_ID, rows, 'San Luis Obispo', AUTHORITY, URL, fetched, previous)


def fetch():
    layer = json.loads(C.get(URL + '?f=json'))
    return {'layer': layer, 'stations': json.loads(C.get(C.query_url(URL)))}


def normalize(payload, fetched, previous):
    rows = parse(payload['stations'], payload['layer'])
    if len(rows) < previous.get('meta', {}).get('stations', 0):
        raise ValueError('SurfSafeSLO station inventory shrank; retain previous observation')
    return build(rows, fetched, previous.get('records', [])), {'stations': len(rows), 'snapshot': True,
            'time_note': 'Station statuses have no source date. Layer editing time is separate from our observation bounds.'}


def main(argv=None):
    return C.run(sys.modules[__name__], argv)


if __name__ == '__main__':
    sys.exit(main())
