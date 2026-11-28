"""Local cross-bank membership of explicitly grouped boundary-river records.

Widths are measured transects, not a pollutant mixing distance. Missing geometry or
width evidence adds nothing. Runs after cached source placement so changes to the
membership file or geometry take effect without rewriting source records.
"""
from __future__ import annotations
import math
from common import DATA_DIR, read_json


_GROUP_CACHE = (None, [])


def load_groups():
    global _GROUP_CACHE
    path = DATA_DIR / 'shared-rivers.json'
    previous = _GROUP_CACHE[1]
    paths = [path] + [DATA_DIR / g['width_file'] for g in previous if g.get('width_file')]
    token = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) if p.exists() else (str(p),None,None)
                  for p in paths)
    if token == _GROUP_CACHE[0]:
        return previous
    groups = (read_json(path) or {}).get('rivers', [])
    groups = [{**g, 'widths': (read_json(DATA_DIR / g['width_file']) or {}).get('samples', [])}
              if g.get('width_file') else g for g in groups]
    _GROUP_CACHE = (token, groups)
    return groups


def distance_m(a, b):
    lat = math.radians((a[1] + b[1]) / 2)
    return math.hypot((a[0]-b[0])*111320*math.cos(lat), (a[1]-b[1])*110574)


class SharedRivers:
    def __init__(self, waters, outfalls=(), groups=None):
        self.waters = waters
        self.groups = [g for g in (load_groups() if groups is None else groups) if g.get('enabled')]
        self.by_slug = {s:g for g in self.groups for s in g['members'] if s in waters}
        self.rows = {}
        for o in outfalls:
            self.rows.setdefault(o.get('npdes_permit'), []).append(o)
        self.memo = {}

    def facing(self, slug, lon, lat):
        from build import status as S
        from shapely.geometry import Point
        import shapely
        import numpy as np
        group = self.by_slug.get(slug)
        if not group or lon is None or lat is None:
            return []
        key = (slug, lon, lat)
        if key in self.memo:
            return self.memo[key]
        widths = group.get('widths') or []
        near = min(widths, key=lambda x: distance_m((lon,lat),(x['lon'],x['lat'])), default=None)
        if near is None or distance_m((lon,lat),(near['lon'],near['lat'])) > group['width_search_m']:
            self.memo[key] = []
            return []
        width = float(near['width_m'])
        tolerance = float(group.get('geometry_tolerance_m', 0))
        scale = 111320*math.cos(math.radians(lat))
        def project(xy):
            return (xy - np.array([lon,lat])) * np.array([scale,110574])
        p = Point(0,0)
        own = S.water_geometry(slug,self.waters)
        if own is None or shapely.transform(own,project).distance(p) > width + tolerance:
            return []
        out = []
        for target in group['members']:
            if target == slug or target not in self.waters or self.waters[target].get('state') == self.waters[slug].get('state'):
                continue
            geom = S.water_geometry(target,self.waters)
            if geom is None:
                continue
            d = shapely.transform(geom,project).distance(p)
            if d <= width + tolerance:
                out.append({'group':group['id'],'from_water':slug,'water_slug':target,
                            'distance_m':round(d,1),'width_m':width,'tolerance_m':tolerance,
                            'width_source':near.get('source') or group.get('width_source')})
        self.memo[key] = out
        return out

    def place(self, ev, placement):
        from build import status as S
        slugs = placement.get('water_slugs') or []
        if not any(s in self.by_slug for s in slugs) or placement.get('no_receiving_water') or placement.get('no_release'):
            return placement
        points = []
        if ev.get('lon') is not None and ev.get('lat') is not None:
            points.append((ev['lon'],ev['lat'],'report_point',None))
        else:
            ids = {S.oid_key(ev.get('outfall_id'))} if ev.get('outfall_id') else set()
            ids.update(S.oid_key(o.get('outfall')) for o in placement.get('outfalls') or [])
            for o in self.rows.get(ev.get('npdes_permit'), []):
                if (S.oid_key(o.get('outfall')) in ids and o.get('lon') is not None and o.get('lat') is not None
                        and not o.get('coords_problem')):
                    points.append((o['lon'],o['lat'],'outfall_registry',o.get('water_slug')))
        added, evidence = [], []
        for slug in slugs:
            for lon,lat,basis,water in points:
                if water and water != slug:
                    continue
                for hit in self.facing(slug,lon,lat):
                    target = hit['water_slug']
                    if target not in slugs and target not in added:
                        added.append(target)
                        evidence.append({**hit,'point_basis':basis})
        if not added:
            return placement
        return {**placement,'water_slugs':list(slugs)+added,'shared_river':evidence,
                'note':'; '.join(x for x in (placement.get('note'),
                     'Also listed on the facing state’s record of the same river, using the outlet or report point and the river’s measured width.') if x)}

    def reach_waters(self, reach, found):
        out = list(found)
        seeds = set(found) | {reach.get('water_slug')}
        for slug in seeds:
            for sg in reach.get('segments') or []:
                # Sample vertices plus segment midpoints so a long simplified segment cannot skip a bank.
                coords = sg.get('coords') or []
                points = coords + [[(a[0]+b[0])/2,(a[1]+b[1])/2] for a,b in zip(coords,coords[1:])]
                for lon,lat in points:
                    for hit in self.facing(slug,lon,lat):
                        if hit['water_slug'] not in out:
                            out.append(hit['water_slug'])
        return out
