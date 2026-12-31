"""A6. Induce a carrier for an edit from a failed global anchor."""
from collections import Counter
from dataclasses import replace
from itertools import combinations
from functools import lru_cache
from pathlib import Path
import json,sys

import numpy as np
from panels import write
from adapt import independent,fit,repair,event,segments,replay
from render import apply,anchors,load,frame_hash,recordings,facts
from consensus import D1

AXES=((0,1),(1,0),(1,1),(1,-1),(0,2),(2,0))
FOUR=AXES[:2]
GRAMMAR=[()]+[v for k in (1,2) for v in combinations(AXES,k)]
FIELDS=('top','bottom','left','right','height','width','area')
MODES=('frozen','global','largest','four','generated')


def points(mask):
    return frozenset(tuple(t) for t in np.argwhere(mask).tolist())


@lru_cache(maxsize=8192)
def objects(nodes,relation):
    if not nodes:return ()
    if not relation:return (nodes,)
    todo=set(nodes)
    output=[]
    steps=[(a*k,b*k) for a,b in relation for k in (-1,1)]
    while todo:
        group=[todo.pop()]
        for i,j in group:
            for a,b in steps:
                z=i+a,j+b
                if z in todo:
                    todo.remove(z)
                    group.append(z)
        output.append(frozenset(group))
    return tuple(sorted(output,key=lambda g:(-len(g),min(g))))


def features(group):
    r,c=zip(*group)
    a,b,d,e=min(r),max(r),min(c),max(c)
    return a,b,d,e,b-a+1,e-d+1,len(group)


def common(rows):
    return {j:t[0] for j,t in enumerate(zip(*rows)) if len(set(t))==1}


def matching(values,conditions):
    return [v for v in values if all(v[j]==a for j,a in conditions.items())]


def locate(ex,c):
    x,y=ex.inp.x,ex.y
    return points(x==c//16),points((x==c//16)&(y==c%16))


def candidates(past,demo):
    """Input consists entirely of observed source masks and actually edited subsets."""
    options=[]
    for relation in GRAMMAR:
        scenes=[]
        targets=[]
        for nodes,changed in [*past,demo]:
            groups=objects(nodes,relation)
            ids=[i for i,g in enumerate(groups) if changed<=g]
            if len(ids)!=1:break
            values=[features(g) for g in groups]
            scenes.append(values)
            targets.append(values[ids[0]])
        else:
            prior=common(targets[:-1])
            if any(len(matching(s,prior))!=1 for s in scenes[:-1]):continue
            cond=common(targets)
            if any(len(matching(s,cond))!=1 for s in scenes):continue
            lost=len(prior)-len(cond)
            options.append(dict(relation=relation,conditions=cond,lost=lost,prior=prior))
    return sorted(options,key=lambda r:(r['lost'],len(r['relation']),r['relation']))


def origin(x,c,rule,corner):
    groups=objects(points(x==c//16),rule['relation'])
    if not groups:return None
    if rule.get('largest'):f=features(groups[0])
    else:
        found=matching([features(g) for g in groups],rule['conditions'])
        if len(found)!=1:return None
        f=found[0]
    return (f[corner//2],f[2+corner%2])


def refine(train,demo,patch):
    if patch is None:return {},[]
    c=patch['code']
    history=[locate(t,c) for t in train if (c,patch['old']) in t.outcome[2]]
    visible=locate(demo,c)
    options=candidates(history,visible)
    selected={'largest':dict(relation=FOUR,largest=True)}
    if options:selected['generated']=options[0]
    four=[p for p in options if p['relation']==FOUR]
    if four:selected['four']=four[0]
    programs={}
    for arm,rule in selected.items():
        corner=patch['anchor']%4 if patch['anchor']>=0 else 0
        p=origin(demo.inp.x,c,rule,corner)
        if p is None:continue
        form=np.array(sorted(visible[1]))-np.array(p)
        programs[arm]=(rule,corner,form.astype(np.int8).tobytes())
    return programs,options


def predict(old,q,patch,programs,arm):
    if arm=='frozen':return replay(old,q)
    if arm not in programs:return replay(old,q,patch)
    outcome,bank=event(old,q)
    c=patch['code']
    key=c,patch['old']
    if key not in outcome[2]:return replay(old,q)
    rule,corner,form=programs[arm]
    anchor=origin(q.x,c,rule,corner)
    origins=dict(q.origins)
    if anchor is not None:origins[-2]=anchor
    bank={**bank,key:[((-2,form),1)]}
    predicted,_=apply(q.x,origins,bank,outcome[2])
    return predicted,outcome[:2]


def summarize(rows):
    result={}
    for m in MODES:
        def hit(t,k):return t['predictions'][k]['frame']
        result[m]=dict(frame=sum(hit(s,m) for s in rows),
                       joint=sum(s['predictions'][m]['joint'] for s in rows),
                       added=sum(hit(s,'generated') and not hit(s,m) for s in rows),
                       lost=sum(hit(s,m) and not hit(s,'generated') for s in rows))
    return dict(n=len(rows),arms=result)


def sequential(track,predictions,model):
    """Direct open-loop rollout. Use ground truth only for stopping and scoring."""
    windows={}
    for start,(idx,ep,ex) in enumerate(track):
        can=0
        for j,(i,e,_) in enumerate(track[start:start+10]):
            if i!=idx+j or e!=ep:break
            can+=1
        lengths=[n for n in (3,5,10) if n<=can]
        if not lengths:continue
        q=ex.inp
        streak=0
        for j in range(max(lengths)):
            _,_,item=track[start+j]
            g,state=model(q)
            if not np.array_equal(g,item.y) or state!=item.outcome[:2]:break
            streak+=1
            if j+1<max(lengths):
                # The only future input supplied is the next recorded action.
                a=track[start+j+1][2].inp.action
                q=replace(q,action=a,x=g,key='',origins=anchors(g),values=facts(g))
        for n in lengths:
            inferred=all(t['predictions']['generated']['joint'] for t in predictions[start:start+n])
            if (streak>=n)!=inferred:raise ValueError('rollout differs from prefix check')
            item=windows.setdefault(str(n),Counter())
            item['n']+=1
            item['hits']+=int(streak>=n)
    return windows


def describe(steps):
    first={}
    for r in steps:first.setdefault(r['key'],r)
    return dict(all=summarize(steps),first=summarize(list(first.values())),
                other=summarize([r for r in steps if r['other']]))


def evaluate(train,clips):
    old=fit(train)
    stable=independent(train)
    public={}
    combined={}
    for k,(rows,episodes) in clips.items():
        demo=rows[0]
        patch=repair(old,stable,demo)
        programs,options=refine(train,demo,patch)
        track=[(i,episodes[i],r) for i,r in enumerate(rows) if r.inp.key!=demo.inp.key]
        results=[]
        for i,ep,t in track:
            q=t.inp
            preds={m:predict(old,q,patch,programs,m) for m in MODES}
            outcome={m:dict(hash=frame_hash(g),frame=bool(np.array_equal(g,t.y)),
                            joint=bool(np.array_equal(g,t.y) and status==t.outcome[:2]),
                            errors=int(np.count_nonzero(g!=t.y))) for m,(g,status) in preds.items()}
            results.append(dict(id=i,episode=ep,other=q.action!=demo.inp.action,key=q.key,action=q.action,
                                target=frame_hash(t.y),predictions=outcome))
        windows=sequential(track,results,lambda q:predict(old,q,patch,programs,'generated'))
        for n,c in windows.items():combined.setdefault(n,Counter()).update(c)
        public[k]=dict(demo=demo.inp.key,programs={m:v[0] for m,v in programs.items()},options=options,
                       steps=results,sequences=windows,**describe(results))
    pooled=[t for row in public.values() for t in row['steps']]
    return dict(traces=public,sequences=combined,**describe(pooled))


def run(root):
    paths=recordings(root)
    logs={k:load(p)[1] for k,p in paths.items()}
    scenes={k:segments(p) for k,p in paths.items()}
    listing=json.loads((D1/'traces.json').read_text())['recordings']
    def group(tag):return sorted(r['sha256'] for r in listing if tag in r['path'])
    def level(keys,l):return [r for k in keys for r in logs[k] if r.inp.level==l]
    def held(keys,l):
        def clip(k):
            pairs=[(r,seg) for r,seg in zip(logs[k],scenes[k],strict=True) if r.inp.level==l]
            return tuple(zip(*pairs))
        return {k:clip(k) for k in keys if level([k],l)}
    early,late=group('ls20-early'),group('ls20-sweep')
    forward=evaluate(level(early,0),held(late,1))
    reverse=evaluate(level(late,1),held(early,0))
    parts={}
    bt=group('bt11-')
    for k in bt:
        for l in range(1,5):
            source=level([t for t in bt if t!=k],l-1)
            test=held([k],l)
            if source and test:parts[k+'-'+str(l)]=evaluate(source,test)
    steps=[s for v in parts.values() for t in v['traces'].values() for s in t['steps']]
    return dict(forward=forward,reverse=reverse,bt=dict(details=parts,**describe(steps)))


if __name__=='__main__':
    data=run(Path(sys.argv[1]))
    write(sys.argv[2],data)
    for name,d in data.items():print(name,d['all'],d.get('sequences',{}))
