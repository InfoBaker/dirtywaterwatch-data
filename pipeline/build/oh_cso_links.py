"""Conservative links for Ohio city dated reports and EPA/state copies.

Monthly DMRs are aggregate context, never copies of a dated discharge. A state spill
without a permit/outfall cannot be identified from city and day alone. Multiple events
at one outfall on a day require matching clock starts or remain unlinked.
"""
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

SOURCES = {'oh-operator-sso-reports', 'oh-neorsd-cso-notification-map', 'oh-lakewood-cso-map',
           'oh-akron-cso-notifications', 'oh-toledo-cso',
           'oh-euclid-cso-notification', 'oh-defiance-cso', 'oh-sandusky-cso-notices',
           'oh-lima-cso-activity', 'oh-middletown-overflow-notifications'}
PERMITS = {'OH0043991', 'OH0026018', 'OH0024643', 'OH0024660', 'OH0023833', 'OH0027740',
           'OH0031062', 'OH0024899', 'OH0027332', 'OH0026069', 'OH0026522'}
ZONE = ZoneInfo('America/New_York')
ALIAS_URL = ('https://www.neorsd.org/I_Library.php?SOURCE=library/RY2025%20CSO%20Notification%20Rule%20'
             'Annual%20Notice_FINAL.pdf&a=download_file&LIBRARY_RECORD_ID=8180')
ALIAS_BASIS = ('NEORSD 2025 annual notice, section 2: CSO 001 is Easterly plant outfall 002 '
               '(3PF00001 / OH0024643); CSO 002 is Westerly plant outfall 002 (3PE00001 / OH0024660).')


def managed(e):
    return e.get('source_id') in SOURCES or e.get('npdes_permit') in PERMITS


def place(e):
    p, o = e.get('npdes_permit'), e.get('outfall_id')
    if not p or not o:
        return None
    o = str(o).removeprefix('CSO-').zfill(3)
    return {('OH0024643','002'):('OH0043991','001'),
            ('OH0024660','002'):('OH0043991','002')}.get((p,o), (p,o))


def date(e):
    t = e.get('started_at')
    if not t:
        return None
    try:
        dt = datetime.fromisoformat(t.replace('Z','+00:00'))
        return (dt.astimezone(ZONE) if dt.tzinfo else dt).date().isoformat()
    except (ValueError, TypeError):
        return None


def instant(e):
    if e.get('time_precision') not in ('minute','hour','second'):
        return None
    try:
        t = datetime.fromisoformat(e['started_at'].replace('Z','+00:00'))
        return t.timestamp() if t.tzinfo else None
    except (KeyError, ValueError, TypeError):
        return None


def same_water(a,b):
    if ((a.get('raw') or {}).get('reached_water') is False) != ((b.get('raw') or {}).get('reached_water') is False):
        return False
    x,y=a.get('waterbody_text'),b.get('waterbody_text')
    def named(v):
        v=v.strip().casefold()
        return {'little cuyahoga':'little cuyahoga river',
                'east side maumee river':'maumee river',
                'west side maumee river':'maumee river',
                'west-side maumee river':'maumee river',
                'east-side maumee river':'maumee river',
                'ohio canal':'ohio and erie canal'}.get(v,v)
    return not x or not y or named(x)==named(y)


def find_duplicates(events):
    groups, months = defaultdict(list), defaultdict(list)
    operator_permits = {e.get('npdes_permit') for e in events
                        if e.get('source_id') in SOURCES and e.get('npdes_permit')}
    for e in events:
        if e.get('_fixture') or e.get('duplicate_of') or not (managed(e) or e.get('npdes_permit') in operator_permits) or e.get('event_type') not in {'cso','sso','bypass','blended','plant_bypass'}:
            continue
        p, d = place(e), date(e)
        if p is None or d is None:
            continue
        if e.get('time_precision')=='month':
            months[(p,d[:7])].append(e)
        elif e.get('time_precision')!='year':
            groups[(p,d)].append(e)
    duplicates={}
    for (p,d), group in groups.items():
        city=[e for e in group if e.get('source_id') in SOURCES]
        other=[e for e in group if e.get('source_id') not in SOURCES
               and ('echo' in str(e.get('source_id')) or str(e.get('source_id')).startswith('oh-'))]
        for c in city:
            c.setdefault('raw',{}).pop('related_monthly_records',None)
            c['raw'].pop('related_poll_records',None)
            if c.get('source_id') == 'oh-operator-sso-reports':
                polls = [e for e in other if e.get('source_id') == 'oh-msdgc-cso-activity-map'
                         and e.get('time_precision') == 'poll' and same_water(e,c)]
                if polls:
                    c['raw']['related_poll_records'] = [
                        {'event_id':e['event_id'], 'source_url':e.get('source_url'),
                         'basis':'Same permit, outfall and local day; a polling observation is not enough to establish the same overflow episode.'}
                        for e in polls]
            if months[(p,d[:7])]:
                c['raw']['related_monthly_records']=[{'event_id':m['event_id'],
                    'source_url':m.get('source_url'), 'basis':'Same permit, outfall and month; monthly aggregate, not an individual event.'}
                    for m in months[(p,d[:7])]]
        candidates={}
        for e in other:
            matches=[c for c in city if same_water(e,c) and instant(e) is not None and instant(e)==instant(c)]
            if not matches and e.get('source_id') == 'oh-msdgc-cso-activity-map' and e.get('time_precision') == 'poll':
                # A poll is an observation, not a source clock start. Only an
                # explicitly bounded report can establish that it is a copy.
                for c in city:
                    if c.get('source_id') != 'oh-operator-sso-reports' or not c.get('ended_at') or instant(c) is None or not same_water(e,c):
                        continue
                    try:
                        poll = datetime.fromisoformat(e['started_at'].replace('Z','+00:00'))
                        end = datetime.fromisoformat(c['ended_at'].replace('Z','+00:00'))
                        if poll.tzinfo and end.tzinfo and instant(c) <= poll.timestamp() <= end.timestamp():
                            matches.append(c)
                    except (ValueError, TypeError):
                        continue
            if not matches and len(city)==1:
                c=city[0]
                if e.get('time_precision') != 'poll' and same_water(e,c) and (e.get('time_precision')=='day' or c.get('time_precision')=='day'):
                    matches=[c]
            if len(matches)==1:
                candidates[e['event_id']]=(e,matches[0])
        # Each reporting source can contribute at most one copy of an event.
        counts=defaultdict(int)
        for e,c in candidates.values():counts[(e['source_id'],c['event_id'])]+=1
        for e,c in candidates.values():
            if counts[(e['source_id'],c['event_id'])]!=1:
                continue
            duplicates[e['event_id']]=c['event_id']
            raw=e.setdefault('raw',{})
            raw['duplicate_basis']='Same permit and outfall, with an exact start or a unique report on the local day.'
            if e.get('npdes_permit')!=c.get('npdes_permit'):
                raw['duplicate_basis']+=' '+ALIAS_BASIS
                raw['duplicate_basis_url']=ALIAS_URL
    return duplicates
