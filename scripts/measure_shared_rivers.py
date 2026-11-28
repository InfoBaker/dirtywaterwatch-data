"""Offline river-width transects and cross-bank report audit; no network requests.

Run with the pipeline interpreter. Widths come from river-area polygons, intersected
by a normal to the mapped river line at each sample. The containing channel is used,
not the sum of disconnected channels. Inputs remain outside the repository.
"""
from __future__ import annotations
import argparse
import json
import math
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pipeline'))
import numpy as np
import shapely
from shapely.geometry import Point, LineString, shape, box
from shapely.ops import unary_union
from build import status as S


def width_at(line, area, point):
    """Return source-derived centre and width in metres; None if no mapped channel."""
    lon,lat=point
    k=np.array([111320*math.cos(math.radians(lat)),110574])
    origin=np.array([lon,lat])
    project=lambda xy:(xy-origin)*k
    lm=shapely.transform(line,project)
    parts=list(lm.geoms) if hasattr(lm,'geoms') else [lm]
    parts=[x for x in parts if x.geom_type=='LineString' and x.length>0]
    if not parts:return None
    ln=min(parts,key=lambda x:x.distance(Point(0,0)))
    d=ln.project(Point(0,0));p=ln.interpolate(d)
    a,b=ln.interpolate(max(0,d-100)),ln.interpolate(min(ln.length,d+100))
    v=np.array([b.x-a.x,b.y-a.y]);length=np.linalg.norm(v)
    if length==0:return None
    v=np.array([-v[1],v[0]])/length
    am=shapely.transform(area.intersection(box(lon-.3,lat-.2,lon+.3,lat+.2)),project)
    cross=LineString([np.array(p.coords[0])-v*20000,np.array(p.coords[0])+v*20000]).intersection(am)
    chunks=list(cross.geoms) if hasattr(cross,'geoms') else [cross]
    chunk=next((c for c in chunks if c.geom_type=='LineString' and c.distance(p)<1 and c.length<39999),None)
    if chunk is None:return None
    centre=np.array(p.coords[0])/k+origin
    ends=[(np.array(x)/k+origin).tolist() for x in [chunk.coords[0],chunk.coords[-1]]]
    return {'lon':round(float(centre[0]),6),'lat':round(float(centre[1]),6),'width_m':round(chunk.length,1),
            'banks':[[round(x,6) for x in c] for c in ends]}


def profiles(waters, members, areas, spacing_m=1000):
    geoms=[S.water_geometry(s,waters) for s in members]
    geoms=[g for g in geoms if g is not None]
    if not geoms:return []
    line=unary_union(geoms)
    tree = areas if isinstance(areas, shapely.STRtree) else shapely.STRtree([shape(f['geometry']).buffer(0) for f in areas])
    nearby = list(tree.geometries.take(tree.query(line.buffer(.001),predicate='intersects')))
    if not nearby:return []
    area=unary_union(nearby)
    parts=list(line.geoms) if hasattr(line,'geoms') else [line]
    samples={}
    for ln in parts:
        if ln.geom_type!='LineString':continue
        lat=ln.centroid.y;k=np.array([111320*math.cos(math.radians(lat)),110574])
        lm=shapely.transform(ln,lambda xy:xy*k)
        for d in np.arange(0,lm.length+spacing_m,spacing_m):
            p=lm.interpolate(min(d,lm.length));point=(p.x/k[0],p.y/k[1])
            sample=width_at(ln,area,point)
            if sample:samples[(sample['lon'],sample['lat'])]=sample
    return list(samples.values())


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--water-dir',type=Path,required=True)
    ap.add_argument('--areas',type=Path,nargs='+',required=True)
    ap.add_argument('--groups',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True)
    args=ap.parse_args();S.OBL_WATER_DIR=args.water_dir
    waters=S.load_waters();data=json.loads(args.groups.read_text())
    areas=[f for path in args.areas for f in json.loads(path.read_text())['features']]
    areas=shapely.STRtree([shape(f['geometry']).buffer(0) for f in areas])
    for g in data['rivers']:
        g['widths']=profiles(waters,g['members'],areas)
        print(g['id'],len(g['widths']),flush=True)
        args.output.write_text(json.dumps(data,indent=2)+'\n')
    args.output.write_text(json.dumps(data,indent=2)+'\n')

if __name__=='__main__':main()
