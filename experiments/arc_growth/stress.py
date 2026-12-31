"""A8. Artificial invariance probes. No counterfactual game outcome is available."""
from dataclasses import replace
from pathlib import Path
import sys,json
import numpy as np
from panels import write,digest
from consensus import D1
from render import load,recordings,frame_hash,anchors,facts
from adapt import fit,independent,repair
from regroup import refine,predict,features,locate
from position import forecast

METHODS=('generated','largest','row','box')


def summarize(rows):
    report={}
    for case in ('left','near','far'):
        records=[r[case] for r in rows if case in r]
        stats={}
        for m in METHODS:
            vals=[s[m] for s in records]
            stats[m]=dict(hit=sum(v['hit'] for v in vals),preserved=sum(v['stable'] for v in vals),
                          gained=sum(v['hit'] and not v['base'] for v in vals),
                          lost=sum(not v['hit'] and v['base'] for v in vals),
                          differs=sum(s[m]['hash']!=s['generated']['hash'] for s in records))
        report[case]=dict(n=len(records),overwrites=sum(s['overwrite'] for s in records),arms=stats)
    return report


def run(root):
    manifest=json.loads((D1/'traces.json').read_text())['recordings']
    def keys(tag):return sorted(r['sha256'] for r in manifest if tag in r['path'])
    paths=recordings(root)
    train=[v for k in keys('ls20-early') for v in load(paths[k])[1] if v.inp.level==0]
    old=fit(train)
    stable=independent(train)
    output={}
    for k in keys('ls20-sweep'):
        seq=[v for v in load(paths[k])[1] if v.inp.level==1]
        if not seq:continue
        demo=seq[0]
        patch=repair(old,stable,demo)
        programs,_=refine(train,demo,patch)
        code=patch['code']
        color=code//16
        box=features(set().union(*(locate(t,code)[1] for t in train if (code,patch['old']) in t.outcome[2])))[:4]
        a,b,i,j=box
        positions={'left':(a,i-2),'near':(a-1,j),'far':(a-2,j)}
        def evaluate(q):
            result={m:predict(old,q,patch,programs,m)[0] for m in ('generated','largest')}
            result.update({m:forecast(q,old,patch,box,demo,m)[0] for m in ('row','box')})
            return result
        steps=[]
        for ex in seq[1:]:
            q=ex.inp
            if q.key==demo.inp.key:continue
            clean=evaluate(q)
            entries={'key':q.key,'clean':{m:frame_hash(g) for m,g in clean.items()}}
            for kind,(r,s) in positions.items():
                if not (0<=r<q.x.shape[0] and 0<=s<q.x.shape[1]) or q.x[r,s]==color:continue
                def insert(frame):
                    out=frame.copy()
                    out[r,s]=color
                    return out
                x=insert(q.x)
                pred=evaluate(replace(q,x=x,values=facts(x),origins=anchors(x),key=''))
                actual=insert(ex.y)
                item=dict(overwrite=bool(ex.y[r,s]!=q.x[r,s]),target=frame_hash(actual))
                for m,g in pred.items():
                    item[m]=dict(hash=frame_hash(g),hit=bool(np.array_equal(g,actual)),
                                 base=bool(np.array_equal(clean[m],ex.y)),
                                 stable=bool(np.array_equal(g,insert(clean[m]))))
                entries[kind]=item
            steps.append(entries)
        output[k]=dict(positions=positions,steps=steps)
    return dict(traces=output,report=summarize([r for clip in output.values() for r in clip['steps']]))


if __name__=='__main__':
    result=run(Path(sys.argv[1]))
    write(sys.argv[2],result)
    print(result['report'])
