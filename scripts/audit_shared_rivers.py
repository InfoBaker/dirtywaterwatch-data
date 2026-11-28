"""Offline counterfactual cross-bank additions, keeping existing page membership.

The index supplies each report's unchanged origin; status supplies baseline placements
and page event IDs. Each report is counted once per receiving page per calendar year,
separately by source state and precision. Dates missing from the index stay undated.
"""
import argparse
import collections
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'pipeline'))
from build import status as S
from build.shared_rivers import SharedRivers


def audit(index, baseline, groups, waters, outfalls):
    original={s:set(w.get('events') or []) for s,w in baseline['waters'].items()}
    model=SharedRivers(waters,outfalls,groups=[{**g,'enabled':True} for g in groups])
    additions=collections.defaultdict(set);before=collections.defaultdict(set);details=[];unlocated=collections.Counter()
    members=set(model.by_slug)
    for row in index['rows']:
        e=dict(zip(index['fields'],row));eid=e['event_id']
        e['source_id']=eid.split(':')[0]
        pl=baseline.get('placements',{}).get(eid) or {'water_slugs':e.get('water_slugs') or []}
        seeds=set(pl.get('water_slugs') or [])&members
        if not seeds:continue
        year=(e.get('started_at') or e.get('sampled_at') or '')[:4] or 'undated'
        if year!='undated' and not year.isdigit():year='undated'
        for s in seeds:
            before[(s,year)].add(eid)
        out=model.place(e,pl)
        hits=out.get('shared_river') or []
        if not hits:unlocated.update(seeds)
        for hit in hits:
            slug=hit['water_slug']
            if eid in original.get(slug,set()):continue
            key=(hit['group'],slug,e.get('state'),year,e.get('time_precision') or 'unknown')
            additions[key].add(eid)
            details.append({'event_id':eid,'origin_state':e.get('state'),'year':year,'precision':e.get('time_precision'),**hit})
    return {'index_built':index.get('built'),'status_built':baseline.get('built'),
            'groups':[{'id':g['id'],'members':g['members'],'width_samples':len(g.get('widths',[])),
                       'enabled_in_production':g.get('enabled',False)} for g in groups],
            'additions':[{'river':k[0],'page':k[1],'source_state':k[2],'year':k[3],'precision':k[4],'records':len(v)} for k,v in sorted(additions.items(),key=lambda x:str(x[0]))],
            'unmatched_reports':dict(unlocated),'evidence':details}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ['index','status','groups','water-dir','output']:p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args();S.OBL_WATER_DIR=a.water_dir
    result=audit(json.loads(a.index.read_text()),json.loads(a.status.read_text()),json.loads(a.groups.read_text())['rivers'],S.load_waters(),S.load_registry_outfalls())
    a.output.write_text(json.dumps(result,indent=2)+'\n')
    print(len(result['evidence']),'new report-page memberships')

if __name__=='__main__':main()
