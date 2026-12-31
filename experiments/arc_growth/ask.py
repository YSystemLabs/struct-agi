"""Synthesize a minimum distinguishing set for already fitted hypotheses. No test labels."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import combinations
from math import comb
from pathlib import Path
import json,sys
import numpy as np
from panels import write
from consensus import D1
from render import recordings,load,anchors,facts,frame_hash
from adapt import fit,independent,repair
from regroup import refine,features,locate,predict
from position import forecast

MODELS=('component','row','box')
PAIRS=list(combinations(range(3),2))


def separation(keys):
    return sum(1<<i for i,(a,b) in enumerate(PAIRS) if keys[a]!=keys[b])


def minimum(votes):
    """Each answer partitions three hypotheses. At most two nonconstant votes are needed."""
    earliest={}
    for pos,val in sorted(votes.items()):earliest.setdefault(val,pos)
    total=0
    for val in earliest:total|=val
    if not total:return [],0,0
    if total in earliest:
        return [earliest[total]],total,sum(v==7 for v in votes.values())/len(votes)
    sets=[sorted([earliest[a],earliest[b]]) for a,b in combinations(earliest,2) if a|b==total]
    n=Counter(votes.values())
    good=sum(n[a]*n[b] for a,b in combinations(n,2) if a|b==7)
    return min(sets),total,good/comb(len(votes),2)


def strategy(train,demo):
    old=fit(train)
    patch=repair(old,independent(train),demo)
    programs,_=refine(train,demo,patch)
    c=patch['code']
    box=features(set().union(*(locate(r,c)[1] for r in train if (c,patch['old']) in r.outcome[2])))[:4]
    def classify(q,pos=None):
        if pos is not None:
            x=q.x.copy()
            x[pos]=c//16
            q=replace(q,x=x,key='',origins=anchors(x),values=facts(x))
        z=predict(old,q,patch,programs,'generated')[0]
        others=[forecast(q,old,patch,box,demo,m)[0] for m in MODELS[1:]]
        return separation([frame_hash(img) for img in [z,*others]])
    return classify,c//16


def design(classify,color,first):
    if classify(first)!=0:raise ValueError('different before intervention')
    votes={tuple(p):classify(first,tuple(p)) for p in np.argwhere(first.x!=color).tolist()}
    chosen,mask,prob=minimum(votes)
    return dict(key=first.key,selection=chosen,discrimination=mask,random_chance=prob,
                n=len(votes),histogram=dict(Counter(votes.values())),
                by_cell=[[votes.get((a,b),-1) for b in range(64)] for a in range(64)])


def transfer(classify,selected,inputs):
    rows=[]
    for q in inputs:
        baseline=classify(q)
        if baseline:raise ValueError('unexpected original disagreement')
        seen=0
        response=[]
        for pos in selected:
            mask=classify(q,pos)
            response.append(mask)
            seen|=mask
        rows.append(dict(key=q.key,votes=response,full=seen==7))
    return rows


def one(item):
    train,demonstration,inputs=item
    classify,color=strategy(train,demonstration)
    info=design(classify,color,inputs[0])
    rows=transfer(classify,info['selection'],inputs[1:])
    return dict(design=info,rows=rows,n=len(rows),full=sum(t['full'] for t in rows))


def run(root,jobs):
    meta=json.loads((D1/'traces.json').read_text())['recordings']
    def keys(tag):return sorted(r['sha256'] for r in meta if tag in r['path'])
    paths=recordings(root)
    train=[r for k in keys('ls20-early') for r in load(paths[k])[1] if r.inp.level==0]
    jobspec={}
    for key in keys('ls20-sweep'):
        clip=[r for r in load(paths[key])[1] if r.inp.level==1]
        if not clip:continue
        inputs=[r.inp for r in clip[1:] if r.inp.key!=clip[0].inp.key]
        jobspec[key]=train,clip[0],inputs
    with ProcessPoolExecutor(max_workers=jobs) as p:
        traces=dict(zip(jobspec,p.map(one,jobspec.values()),strict=True))
    tests=[r for clip in traces.values() for r in clip['rows']]
    # Same recorded input can occur under two different fitted policies. Keep first occurrence.
    unique={}
    prototypes={clip['design']['key'] for clip in traces.values()}
    for row in tests:
        if row['key'] not in prototypes:unique.setdefault(row['key'],row)
    return dict(models=MODELS,pairs=PAIRS,traces=traces,n=len(tests),full=sum(r['full'] for r in tests),
                unique=len(unique),unique_full=sum(r['full'] for r in unique.values()))


if __name__=='__main__':
    data=run(Path(sys.argv[1]),int(sys.argv[3]))
    write(sys.argv[2],data)
    print({k:v for k,v in data.items() if k!='traces'})
    for k,v in data['traces'].items():
        print(k[:6],v['n'],v['full'],{i:x for i,x in v['design'].items() if i not in ('key','by_cell')})
