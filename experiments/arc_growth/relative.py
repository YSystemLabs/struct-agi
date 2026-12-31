"""A10. Transfer a distinguishing input modification using a learned carrier or the canvas."""
from collections import Counter
from pathlib import Path
import sys,json

from panels import read,write
from consensus import D1
from render import load,recordings
from adapt import independent,fit,repair
from ask import strategy
from regroup import refine,origin


def corners(q,code,rule):
    h,w=q.x.shape
    return [(0,0),(0,w-1),(h-1,0),(h-1,w-1)]+[origin(q.x,code,rule,j) for j in range(4)]


def encode(pos,refs,choices):
    valid=[j for j in choices if refs[j] is not None]
    if not valid:return None
    y,x=pos
    k=min(valid,key=lambda t:(abs(y-refs[t][0])+abs(x-refs[t][1]),t))
    a,b=refs[k]
    return k,y-a,x-b


def recover(pos,rule,refs):
    if rule is None or refs[rule[0]] is None:return tuple(pos)
    k,i,j=rule
    a,b=refs[k]
    return a+i,b+j


def summarize(rows):
    return dict(n=len(rows),**{m:sum(r[m]==7 for r in rows) for m in ('fixed','carrier','nearest')})


def run(root,design):
    meta=json.loads((D1/'traces.json').read_text())['recordings']
    def keys(tag):return sorted(r['sha256'] for r in meta if tag in r['path'])
    paths=recordings(root)
    train=[r for k in keys('ls20-early') for r in load(paths[k])[1] if r.inp.level==0]
    old=fit(train)
    prior=independent(train)
    traces={}
    for k,prototype in design['traces'].items():
        seq=[r for r in load(paths[k])[1] if r.inp.level==1]
        demo=seq[0]
        first,*queries=[r.inp for r in seq[1:] if r.inp.key!=demo.inp.key]
        classify,_=strategy(train,demo)
        patch=repair(old,prior,demo)
        rule=refine(train,demo,patch)[0]['generated'][0]
        code=patch['code']
        assert prototype['design']['key']==first.key
        points=prototype['design']['selection']
        base=corners(first,code,rule)
        policies={m:[encode(pos,base,choices) for pos in points] for m,choices in
                  [('fixed',range(4)),('carrier',range(4,8)),('nearest',range(8))]}
        rows=[]
        for q in queries:
            refs=corners(q,code,rule)
            cache={}
            item=dict(key=q.key)
            for m,params in policies.items():
                mask=0
                for pos,pattern in zip(points,params):
                    loc=recover(pos,pattern,refs)
                    if not (0<=loc[0]<q.x.shape[0] and 0<=loc[1]<q.x.shape[1]):continue
                    if loc not in cache:cache[loc]=classify(q,loc)
                    mask|=cache[loc]
                item[m]=mask
            rows.append(item)
        for r,p in zip(rows,prototype['rows'],strict=True):
            assert r['key']==p['key'] and (r['fixed']==7)==p['full']
        traces[k]=dict(anchors=policies,rows=rows,report=summarize(rows))
    pooled=[r for v in traces.values() for r in v['rows']]
    seen={t['design']['key'] for t in design['traces'].values()}
    unique={}
    for t in pooled:
        if t['key'] not in seen:unique.setdefault(t['key'],t)
    return dict(traces=traces,pooled=summarize(pooled),unique=summarize(list(unique.values())))


if __name__=='__main__':
    data=run(Path(sys.argv[1]),read(sys.argv[2]))
    write(sys.argv[3],data)
    print(data['pooled'],data['unique'])
