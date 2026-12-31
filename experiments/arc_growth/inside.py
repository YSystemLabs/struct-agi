"""The extra location is an exploratory follow-up to stress.py."""
from pathlib import Path
import json,sys
from dataclasses import replace
import numpy as np
from panels import write
from consensus import D1
from render import recordings,load,anchors,facts,frame_hash
from adapt import fit,independent,repair
from regroup import refine,features,locate,predict
from position import forecast
from stress import METHODS


def run(root):
    manifest=json.loads((D1/'traces.json').read_text())['recordings']
    def keys(tag):return sorted(r['sha256'] for r in manifest if tag in r['path'])
    paths=recordings(root)
    train=[r for k in keys('ls20-early') for r in load(paths[k])[1] if r.inp.level==0]
    old=fit(train)
    stable=independent(train)
    rows=[]
    for k in keys('ls20-sweep'):
        seq=[r for r in load(paths[k])[1] if r.inp.level==1]
        if not seq:continue
        demo=seq[0]
        patch=repair(old,stable,demo)
        programs,_=refine(train,demo,patch)
        c=patch['code']
        color=c//16
        box=features(set().union(*(locate(t,c)[1] for t in train if (c,patch['old']) in t.outcome[2])))[:4]
        a,b,i,j=box
        def solve(q,arm):
            if arm in ('row','box'):return forecast(q,old,patch,box,demo,arm)[0]
            return predict(old,q,patch,programs,arm)[0]
        for idx,t in enumerate(seq[1:],1):
            q=t.inp
            if q.key==demo.inp.key or q.x[a,i]==color:continue
            x=q.x.copy()
            x[a,i]=color
            alt=replace(q,x=x,values=facts(x),origins=anchors(x),key='')
            guesses={m:(solve(q,m),solve(alt,m)) for m in METHODS}
            y=t.y.copy()
            y[a,i]=color
            values={m:dict(base=bool(np.array_equal(z,t.y)),hit=bool(np.array_equal(g,y)),
                           hash=frame_hash(g),clean=frame_hash(z)) for m,(z,g) in guesses.items()}
            rows.append(dict(trace=k,index=idx,key=q.key,overwrite=bool(q.x[a,i]!=t.y[a,i]),
                             target=frame_hash(y),predictions=values))
    scores={m:{k:sum(t['predictions'][m][k] for t in rows) for k in ('base','hit')} for m in METHODS}
    return dict(n=len(rows),overwrites=sum(t['overwrite'] for t in rows),report=scores,rows=rows)


if __name__=='__main__':
    data=run(Path(sys.argv[1]))
    write(sys.argv[2],data)
    print(data['n'],data['overwrites'],data['report'])
