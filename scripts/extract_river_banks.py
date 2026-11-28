"""Extract river-area polygons from existing OSM PBF snapshots for width measurement.

Requires pyosmium and shapely. No downloads. Keeps unnamed river areas too; named-only
water extracts omit many riverbanks. Run one state at a time to limit memory use.
"""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pipeline'))
from common import error_text


def extract(pbf, destination):
    import osmium
    from shapely import wkb
    from shapely.geometry import mapping
    factory=osmium.geom.WKBFactory();features=[]
    processor=(osmium.FileProcessor(str(pbf)).with_locations()
        .with_areas(osmium.filter.TagFilter(('water','river'),('waterway','riverbank')))
        .with_filter(osmium.filter.EntityFilter(osmium.osm.AREA)))
    for item in processor:
        if item.tags.get('water')!='river' and item.tags.get('waterway')!='riverbank':continue
        try:geom=wkb.loads(factory.create_multipolygon(item),hex=True)
        except (RuntimeError,ValueError) as exc:
            print(error_text(exc),file=sys.stderr);continue
        features.append({'type':'Feature','geometry':mapping(geom),'properties':{
            'osm':('w' if item.from_way() else 'r')+str(item.orig_id()),'name':item.tags.get('name'),
            'snapshot':pbf.name,'snapshot_mtime':pbf.stat().st_mtime,
            'source':'https://www.openstreetmap.org/copyright'}})
    destination.write_text(json.dumps({'type':'FeatureCollection','features':features})+'\n')
    print(pbf.name,len(features))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pbf',type=Path);parser.add_argument('output',type=Path)
    args=parser.parse_args();extract(args.pbf,args.output)
