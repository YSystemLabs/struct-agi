"""A5. Factor a prior rewrite, change one conflicting clause, keep other clauses."""
from collections import Counter,defaultdict
from pathlib import Path
import sys,json
from fractions import Fraction

import numpy as np
from panels import write,digest
from render import (load,templates,compile_models,execute,apply,frame_hash,recordings)
from consensus import D1

ARMS=('frozen','pooled','one','same','absolute','shared')


def independent(rows):
    bank=templates(rows)
    totals=Counter(t.inp.action for t in rows)
    table=defaultdict(Counter)
    for r in rows:
        for clause in r.outcome[2]:
            table[clause][r.inp.action]+=1
    rank={}
    for key,hits in table.items():
        least=min(Fraction(hits[a],n) for a,n in totals.items())
        if least:
            (i,_),support=bank[key][0]
            rank[key]=(least,sum(hits.values()),i,support)
    return rank


def fit(rows):
    groups=defaultdict(list)
    for v in rows:groups[v.inp.action].append(v)
    return {a:compile_models(g) for a,g in groups.items()},compile_models(rows)


def event(models,q):
    by_action,default=models
    trees,_,_,decode,bank,_=by_action.get(q.action,default)
    return decode[execute(trees['reach'],q.values)],bank


def repair(old,stable,demo):
    label,_=event(old,demo.inp)
    after=dict(demo.outcome[2])
    conflicts=[(c,n) for c,n in label[2] if c in after and after[c]!=n and (c,n) in stable]
    if not conflicts:return None
    key=max(conflicts,key=lambda x:stable[x][:2])
    c,n=key
    least,count,origin,support=stable[key]
    forms=demo.templates[c,after[c]]
    if origin not in forms:return None
    return dict(code=c,old=n,new=after[c],anchor=origin,support=support,count=count,
                minimum=float(least),action=demo.inp.action,relative=forms[origin],fixed=forms[-1])


def replay(models,q,delta=None,absolute=False):
    outcome,bank=event(models,q)
    if delta is not None:
        old=(delta['code'],delta['old'])
        new=(delta['code'],delta['new'])
        if old in outcome[2]:
            form=(-1,delta['fixed']) if absolute else (delta['anchor'],delta['relative'])
            bank={**bank,new:[(form,1)]}
            outcome=(*outcome[:2],tuple(new if x==old else x for x in outcome[2]))
    result,_=apply(q.x,q.origins,bank,outcome[2])
    return result,outcome[:2]


def segments(path):
    seg=-1
    result=[]
    for line in path.read_text().splitlines():
        if json.loads(line)['data']['action_input']['id']=='RESET':seg+=1
        else:result.append(seg)
    return result


def evaluate(train,track):
    old=fit(train)
    stable=independent(train)
    public={}
    for key,(rows,episodes) in track.items():
        demo=rows[0]
        patch=repair(old,stable,demo)
        trained={'one':fit([demo]),'pooled':fit(train+[demo])}
        notes=[]
        for i,row in enumerate(rows[1:],start=1):
            q=row.inp
            if q.key==demo.inp.key:continue
            predictions={}
            for arm in ARMS:
                use=arm in ('shared','absolute') or (arm=='same' and q.action==demo.inp.action)
                predictions[arm]=replay(trained.get(arm,old),q,patch if use else None,arm=='absolute')
            # No target value reaches the policy, repair routine, or model.
            out={a:dict(hash=frame_hash(g),frame=bool(np.array_equal(g,row.y)),
                        joint=bool(np.array_equal(g,row.y) and status==row.outcome[:2]),
                        errors=int(np.count_nonzero(g!=row.y))) for a,(g,status) in predictions.items()}
            notes.append(dict(id=i,key=q.key,episode=episodes[i],other=q.action!=demo.inp.action,
                              action=q.action,target=frame_hash(row.y),predictions=out))
        record=None if patch is None else {k:v for k,v in patch.items() if not isinstance(v,bytes)}
        public[key]=dict(demo=demo.inp.key,action=demo.inp.action,repair=record,rows=notes,
                         skipped=len(rows)-1-len(notes),report=stats(notes))
    pooled=[r for t in public.values() for r in t['rows']]
    distinct={}
    for t in pooled:distinct.setdefault(t['key'],t)
    novel=[t for t in pooled if t['key'] not in {s['demo'] for s in public.values()}]
    return dict(traces=public,all=stats(pooled),other=stats([t for t in pooled if t['other']]),
                first=stats(list(distinct.values())),no_demo_overlap=stats(novel),
                sequences=sequences(public))


def stats(rows):
    def hit(r,k):return r['predictions'][k]['frame']
    return dict(n=len(rows),arms={a:dict(frame=sum(hit(r,a) for r in rows),
                joint=sum(r['predictions'][a]['joint'] for r in rows),
                added=sum(hit(r,'shared') and not hit(r,a) for r in rows),
                lost=sum(hit(r,a) and not hit(r,'shared') for r in rows)) for a in ARMS})


def sequences(public):
    # Exact until the first error. Up to that point every predicted image is bitwise the
    # recorded input to the next call. Frozen stateless policies only. No recovery credit.
    summary={}
    for n in (3,5,10):
        spans=[]
        for row in public.values():
            values=row['rows']
            for i in range(len(values)-n+1):
                block=values[i:i+n]
                x,y=block[0],block[-1]
                if x['episode']==y['episode'] and x['id']+n-1==y['id']:spans.append(block)
        summary[str(n)]=dict(n=len(spans),hits={a:sum(all(t['predictions'][a]['joint'] for t in seq)
                                                     for seq in spans) for a in ARMS})
    return summary


def run(root):
    paths=recordings(root)
    logs={k:load(p)[1] for k,p in paths.items()}
    ids={k:segments(p) for k,p in paths.items()}
    manifest=json.loads((D1/'traces.json').read_text())['recordings']
    def group(tag):
        return sorted(r['sha256'] for r in manifest if tag in r['path'])
    def level(keys,l):
        return [r for k in keys for r in logs[k] if r.inp.level==l]
    def held(keys,l):
        def clip(k):
            items=[(t,j) for t,j in zip(logs[k],ids[k],strict=True) if t.inp.level==l]
            return tuple(zip(*items))
        return {k:clip(k) for k in keys if level([k],l)}
    early,late=group('ls20-early'),group('ls20-sweep')
    forward=evaluate(level(early,0),held(late,1))
    reverse=evaluate(level(late,1),held(early,0))
    parts={}
    other=group('bt11-')
    for k in other:
        for l in range(1,5):
            source=level([t for t in other if t!=k],l-1)
            track=held([k],l)
            if source and track:parts[k+'-'+str(l)]=evaluate(source,track)
    all_bt=[r for v in parts.values() for t in v['traces'].values() for r in t['rows']]
    return dict(forward=forward,reverse=reverse,bt=dict(details=parts,all=stats(all_bt)))


if __name__=='__main__':
    data=run(Path(sys.argv[1]))
    write(sys.argv[2],data)
    for group,r in data.items():
        print(group,r['all'],r.get('sequences',{}))
