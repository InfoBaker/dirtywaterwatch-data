"""Relink NRC after all feeds and existing source linkers; no network reads."""
from common import EVENTS_DIR, read_json, write_json
from ingest.fed_nrc import SOURCE_ID, citations, city, counts, link_records, state


def candidates(events_dir):
    # Read one source at a time. Raw narrative stays in its original events file;
    # this transient index retains its cited NRC identities and matching fields.
    for p in sorted(events_dir.glob('*.json')):
        if p.name == f'{SOURCE_ID}.json':
            continue
        doc = read_json(p,{}) or {}
        for e in doc.get('records',[]):
            if e.get('event_type') not in ('sso','cso','bypass','blended','plant_bypass','unknown'):
                continue
            r = e.get('raw') or {}
            compact = {k:v for k,v in r.items() if isinstance(v,(bool,int,float)) or
                       (isinstance(v,str) and len(v)<150)}
            compact.update(state=state(e),municipality=city(e),_nrc_citations=sorted(citations(r)))
            yield {**e, 'raw':compact}


def run(events_dir=EVENTS_DIR, other_events_dir=None):
    path=events_dir/f'{SOURCE_ID}.json'
    doc=read_json(path,{})
    if not doc: return 0
    others=list(candidates(other_events_dir or events_dir))
    # Reuse the status duplicate resolver, including Ohio's shared outfall aliases.
    from build.status import find_duplicates
    links=find_duplicates(others)
    link_records(doc['records'],others,links)
    doc.setdefault('meta',{})['counts']=counts(doc['records'])
    doc['meta']['link_candidate_records']=len(others)
    write_json(path,doc)  # a relink does not mark a new successful agency read
    return 0


if __name__=='__main__':
    raise SystemExit(run())
