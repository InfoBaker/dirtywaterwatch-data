"""Two-way tidal-channel stretches, enabled only for explicitly listed river records.

Coordinates come exclusively from NLDI; lengths from a cited NOAA prediction integral.
Upstream navigation uses the shared request counter/reserve and a 30-day disk cache.
"""
from __future__ import annotations
import math
from datetime import UTC, datetime, timedelta
from common import BUILD_DIR, read_json, write_json, now_iso

MODEL = 'tidal_outfall'
NAV_DIR = BUILD_DIR / 'tidal-navigation'


def entry(outfall, rules):
    rule = (rules.get('reach') or {}).get('tidal_outfalls') or {}
    if not rule.get('enabled'):
        return None
    return next((dict(r) for r in rule.get('rivers', []) if outfall.get('water_slug') in r.get('members', [])
                 and isinstance(r.get('each_way_km'),(int,float)) and 0 < r['each_way_km'] <= 40),None)


def read_record(record, rules):
    if record.get('model') == MODEL and record.get('tidal_outfall') != entry(record,rules):
        return dict(record['tidal_outfall_off'])
    return record


def due(record, rules):
    e = entry(record,rules)
    return bool(e and record.get('cut_reason') == 'tidal_at_outfall' and record.get('tidal_outfall') != e
                and record.get('tidal_outfall_checked') != e)


def excursions(rows):
    """Integrate signed cm/s predictions between slack waters, km; omit partial edge cycles.

    Linear interpolation locates a zero between opposite signs. Trapezoidal integration
    includes the two triangles on either side. No assumed sinusoid or invented velocity.
    """
    values=[(datetime.fromisoformat(r['Time']).replace(tzinfo=UTC),float(r['Velocity_Major'])) for r in rows]
    pieces=[]
    for (t,a),(u,b) in zip(values,values[1:]):
        dt=(u-t).total_seconds()
        if dt<=0:raise ValueError('NOAA prediction times must increase')
        if a*b<0:
            z=t+timedelta(seconds=dt*abs(a)/(abs(a)+abs(b)))
            pieces.extend([(t,a,z,0.),(z,0.,u,b)])
        else:pieces.append((t,a,u,b))
    result=[];area=0.;start=None;direction=None
    for t,a,u,b in pieces:
        if a==0:
            start=t;area=0.;direction='flood' if b>0 else 'ebb'
        area+=(abs(a)+abs(b))/2*(u-t).total_seconds()/100000
        if b==0 and start is not None and u>start and area>0:
            result.append({'start':start.isoformat(),'end':u.isoformat(),'direction':direction,'km':area})
            start=None;area=0.
    return result


def upstream(comid, distance):
    from build import reaches as R
    path=NAV_DIR / f'{comid}-UM-{distance}.json'
    cached=read_json(path) or {}
    if cached.get('fetched_at') and R.fresh_rec(cached,datetime.now(UTC)):
        return cached['lines']
    left=R.RATE.get('nav_remaining')
    if R.MODE['walk'] or R.nldi_low() or (left is not None and left < R.NAV_RESERVE):
        raise R.RateLimited('upstream-main deferred to preserve the NLDI request reserve')
    url=f'{R.NLDI}/comid/{comid}/navigation/UM/flowlines?distance={distance}'
    lines=R.lines_of(R.nldi_get(url))
    if not lines:raise ValueError('no upstream-main flowlines')
    write_json(path,{'fetched_at':now_iso(),'url':url,'lines':lines})
    return lines


def branches(downstream, upstream_lines, attrs, start_comid, lon, lat, each_way_km, cap):
    from build import reaches as R
    segments=[];stops=[];incomplete=False
    each=min(each_way_km,cap)  # the cap bounds distance from the outlet along either path
    for direction,lines in [('upstream',upstream_lines),('downstream',downstream)]:
        # NLDI returns both navigation directions starting at the outlet. Hydroseq can
        # reorder complete attribute sets; incomplete sets must retain that native order.
        complete=all((attrs.get(f['comid']) or {}).get('hydroseq') is not None for f in lines)
        ordered=R.ordered(lines,attrs) if complete else list(lines)
        if direction=='upstream' and complete:ordered=list(reversed(ordered))
        start=next((i for i,f in enumerate(ordered) if f['comid']==start_comid),None)
        if start is None:raise ValueError(f'{direction} navigation lacks the starting flowline')
        ordered=ordered[start:]
        km=0.;why='end_of_trace';arm=[]
        for i,f in enumerate(ordered):
            a=attrs.get(f['comid']) or {}
            if (not a or a.get('tidal') is None or R.river_area(a) is None):
                why='attributes unavailable';incomplete=True;break
            ft=a.get('wbarea_ftype')
            if a.get('wbareacomid') and ft in R.LAKE_FTYPES:why='lake_or_reservoir';break
            if (a.get('wbareacomid') and ft in R.ESTUARY_FTYPES) or a.get('fcode')==R.COASTLINE_FCODE:why='estuary';break
            if R.river_area(a) is not True:why='tidal_water';break
            if a.get('tidal')!=1:why='head_of_tide';break
            coords=list(reversed(f['coords'])) if direction=='upstream' else list(f['coords'])
            if i==0:
                # trim_from_point's legacy zero-length fallback would draw behind the outlet.
                from shapely.geometry import LineString, Point
                from shapely.ops import substring
                ln=LineString(coords);part=substring(ln,ln.project(Point(lon,lat)),ln.length)
                if part.geom_type!='LineString':continue
                coords=[list(c) for c in part.coords]
            length=R.seg_km(coords)
            if length<=0:continue
            stop=km+length>=each
            if stop:coords=R.cut_line(coords,each-km);length=each-km
            sg=R.segment(f['comid'],a,coords,km,km+length,tidal_river=True)
            sg['direction']=direction;arm.append(sg);km+=length
            if stop:why='tidal_excursion';break
        segments.extend(arm)
        if arm:stops.append({'direction':direction,'coords':arm[-1]['coords'][-1],
                            'km_from_outfall':round(km,3),'cut_reason':why})
    return {'model':MODEL,'segments':segments,'stops':stops,'each_way_km':each,
            'length_km':round(sum(x['km_from_outfall'] for x in stops),3),
            'cut_reason':'no_trace' if incomplete else 'tidal_excursion',
            **({'error':'tidal river attributes unavailable'} if incomplete else {}),
            'river':(attrs.get(start_comid) or {}).get('gnis_name')}


def trace(outfall, record, downstream, attrs, cap, rule):
    from build import reaches as R
    start=record['start_comid'];a=attrs.get(start) or {}
    # A broad legacy "tidal_at_outfall" also means estuary/coast: only known river channels qualify.
    if (a.get('tidal')!=1 or R.river_area(a) is not True or a.get('fcode')==R.COASTLINE_FCODE
            or outfall.get('lat') is None or outfall.get('lon') is None):
        return record
    # A missing name cannot establish that this channel is outside the named rule.
    # Fail the refresh so the trace driver retains the saved reach and retries.
    if rule.get('name') and not a.get('gnis_name'):
        raise ValueError('tidal river attributes unavailable at the starting flowline')
    if rule.get('name') and a.get('gnis_name') != rule['name']:
        return record
    dist=int(math.ceil(min(rule['each_way_km'],cap)+5))
    up=upstream(start,dist)
    attrs={**attrs,**R.fetch_attrs(sorted({f['comid'] for f in up}))}
    result=branches(downstream,up,attrs,start,outfall['lon'],outfall['lat'],rule['each_way_km'],cap)
    if result['cut_reason'] == 'no_trace':
        # The trace driver records a failed attempt and preserves any complete saved reach.
        raise ValueError(result['error'])
    return {**record,**result,'tidal_outfall':rule,'tidal_outfall_off':dict(record)}


LINE_TEXT = 'Modeled tidal river stretch (estimate, not verified by sampling).'


def stop_label(stop, each):
    reason = {'tidal_excursion': f'our {each:g} km tidal excursion limit',
              'lake_or_reservoir': 'a lake or reservoir', 'estuary': 'an estuary or coastline',
              'tidal_water': 'water outside the tidal river channel', 'head_of_tide': 'the head of tide',
              'attributes unavailable': 'missing river attributes', 'end_of_trace': 'the end of the available river path'}
    return (f"Our modeled tidal stretch {stop['direction']} stops at "
            f"{reason.get(stop['cut_reason'],stop['cut_reason'])}. Contamination can travel beyond this point.")


def public_props(record):
    if record.get('model') != MODEL:
        return {}
    each=record['each_way_km']
    return {'model':MODEL,'each_way_km':each,'line_text':LINE_TEXT,
            'tidal_outfall_rule':record.get('tidal_outfall'),
            'stop_label':f'Our tidal stretch extends up to {each:g} km each way, stopping earlier at river barriers.',
            'stops':[{'coordinates':s['coords'],'km_from_outfall':s['km_from_outfall'],
                      'direction':s['direction'],'cut_reason':s['cut_reason'],
                      'label':stop_label(s,each)} for s in record.get('stops',[])]}


def downstream_view(record):
    """A temporary downstream-only view for the existing unnamed-outlet ordering rule."""
    if record.get('model') != MODEL:
        return record
    segments=[s for s in record['segments'] if s.get('direction')=='downstream']
    stop=next((s for s in record.get('stops',[]) if s['direction']=='downstream'),None)
    if not segments or stop is None:
        return None
    return {**record,'model':None,'segments':segments,
            'cut_reason':'cap_km' if stop['cut_reason']=='tidal_excursion' else stop['cut_reason']}
