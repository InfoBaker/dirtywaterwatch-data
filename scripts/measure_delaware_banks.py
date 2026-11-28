"""Supplement southern Delaware widths from saved NOAA land polygons and Census state extents.

Offline only. Requires pyshp, numpy and shapely. --waters is a saved {waters: {slug: row}}
with GeoJSON geometry. Preserve existing transects; supplement only south of their extent.
The NOAA response must contain every OBJECTID in the separately saved ID response.
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import zipfile
import numpy as np
import shapefile
import shapely
from shapely.geometry import LineString, Point, box, mapping, shape
from shapely.ops import unary_union

CENSUS = 'https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_us_state_500k.zip'
NOAA = 'https://encdirect.noaa.gov/arcgis/rest/services/encdirect/enc_harbour/MapServer/233'


def transect(line, banks, point):
    lon, lat = point
    k = np.array([111320*math.cos(math.radians(lat)), 110574])
    origin = np.array(point)
    project = lambda xy: (xy-origin)*k
    ln = shapely.transform(line, project)
    distance = ln.project(Point(0,0))
    centre = ln.interpolate(distance)
    a, b = ln.interpolate(max(0,distance-100)), ln.interpolate(min(ln.length,distance+100))
    v = np.array([b.x-a.x,b.y-a.y])
    if np.linalg.norm(v) == 0:
        return None
    v = np.array([-v[1],v[0]])/np.linalg.norm(v)
    cross = LineString([np.array(centre.coords[0])-v*20000,np.array(centre.coords[0])+v*20000])
    local = banks.intersection(box(lon-.3,lat-.2,lon+.3,lat+.2))
    hits = cross.intersection(shapely.transform(local, project))
    points = list(hits.geoms) if hasattr(hits,'geoms') else [hits]
    offsets = sorted(float(np.dot(np.array(p.coords[0])-np.array(centre.coords[0]), v))
                     for p in points if p.geom_type == 'Point' and not p.is_empty)
    left = [d for d in offsets if d < 0]
    right = [d for d in offsets if d > 0]
    if not left or not right:
        return None  # never invent a bank where the source has none
    ends = [(np.array(centre.coords[0])+v*d)/k+origin for d in [max(left),min(right)]]
    return {'lon':round(lon,6),'lat':round(lat,6),'width_m':round(min(right)-max(left),1),
            'banks':[[round(float(x),6) for x in end] for end in ends],
            'source':NOAA}


def supplement(waters, profile, land_response, ids, states):
    features = land_response['features']
    assert len(features) == len(ids['objectIds'])
    assert {f['properties']['OBJECTID'] for f in features} == set(ids['objectIds'])
    land = unary_union([shape(f['geometry']).buffer(0) for f in features])
    banks = land.boundary
    south = min(s['lat'] for s in profile['samples'])
    samples = {}
    for water in waters.values():
        geom = shape(water['geometry']).intersection(box(-75.65,39.25,-75.2,south))
        parts = list(geom.geoms) if hasattr(geom,'geoms') else [geom]
        for line in parts:
            if line.geom_type != 'LineString' or line.is_empty:
                continue
            k = np.array([111320*math.cos(math.radians(line.centroid.y)),110574])
            lm = shapely.transform(line, lambda xy:xy*k)
            for d in np.arange(0,lm.length+1000,1000):
                p = lm.interpolate(min(d,lm.length))
                point = (p.x/k[0],p.y/k[1])
                if land.covers(Point(point)):
                    continue
                row = transect(line,banks,point)
                if row:
                    samples[(row['lon'],row['lat'])] = row
    profile['samples'].extend(samples.values())
    # Crop source state polygons to the river region, without simplifying or moving source vertices.
    extents = {}
    with zipfile.ZipFile(states) as z:
        stem = 'cb_2023_us_state_500k'
        reader = shapefile.Reader(**{s:io.BytesIO(z.read(stem+'.'+s)) for s in ['shp','shx','dbf']})
        for sr in reader.iterShapeRecords():
            state = sr.record.as_dict()['STUSPS']
            if state in {w['state'] for w in waters.values()}:
                extents[state] = mapping(shape(sr.shape.__geo_interface__).intersection(box(-75.8,39.2,-74.5,42.1)))
    profile['source'] += ' Southern transects use NOAA ENC land boundaries; state extents use Census 2023 boundaries.'
    profile['state_extents'] = extents
    profile['state_extent_source'] = CENSUS
    profile['southern_width_source'] = NOAA
    profile['southern_width_method'] = ('Transects normal to the saved river line at 1 km spacing; the nearest '
        'NOAA land boundary intersection on each side supplies the two banks. Missing intersections add nothing. '
        'The local receiving river geometry must also be near its state extent from Census.')
    profile['source_urls'] = list(dict.fromkeys(profile['source_urls']+[NOAA,CENSUS]))
    profile['input_sha256'] = {'census':hashlib.sha256(states.read_bytes()).hexdigest(),
                              'noaa_land':hashlib.sha256(json.dumps(land_response,sort_keys=True).encode()).hexdigest()}
    return profile


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ['waters','profile','land','ids','states','output']:
        ap.add_argument('--'+name,type=Path,required=True)
    args = ap.parse_args()
    read = lambda p:json.loads(p.read_text())
    data = supplement(read(args.waters)['waters'],read(args.profile),read(args.land),read(args.ids),args.states)
    args.output.write_text(json.dumps(data,separators=(',',':'))+'\n')
    print(len(data['samples']), 'width samples; state extents:', ', '.join(sorted(data['state_extents'])))


if __name__ == '__main__':
    main()
