"""A7. Check simpler spatial explanations for A6 and isolate the failure site."""
from pathlib import Path
import sys,json
import numpy as np
from panels import write
from regroup import locate,features,points
from adapt import independent,repair,fit,replay,event
from consensus import D1
from render import recordings,load,apply,frame_hash


def local_origin(x,c,box,corner,mode):
    nodes=x==c//16
    a,b,i,j=box[:4]
    if mode in ('row','box'):
        nodes[:a,:]=False
        nodes[b+1:,:]=False
    if mode in ('col','box'):
        nodes[:,:i]=False
        nodes[:,j+1:]=False
    if not np.any(nodes):return None
    v=features(points(nodes))
    return v[corner//2],v[2+corner%2]


def forecast(q,old,patch,box,demo,mode):
    code=patch['code']
    key=code,patch['old']
    signal,bank=event(old,q)
    if key not in signal[2]:return replay(old,q)
    corner=patch['anchor']%4 if patch['anchor']>=0 else 0
    p=local_origin(demo.inp.x,code,box,corner,mode)
    if p is None:return replay(old,q,patch)
    delta=(np.array(sorted(locate(demo,code)[1]))-np.array(p)).astype(np.int8).tobytes()
    src=local_origin(q.x,code,box,corner,mode)
    origins=dict(q.origins)
    if src is not None:origins[-2]=src
    pred,_=apply(q.x,origins,{**bank,key:[((-2,delta),1)]},signal[2])
    return pred,signal[:2]


def run(root):
    manifest=json.loads((D1/'traces.json').read_text())['recordings']
    def keys(tag):return sorted(t['sha256'] for t in manifest if tag in t['path'])
    paths=recordings(root)
    train=[r for k in keys('ls20-early') for r in load(paths[k])[1] if r.inp.level==0]
    old=fit(train)
    stable=independent(train)
    log={}
    for k in keys('ls20-sweep'):
        examples=[r for r in load(paths[k])[1] if r.inp.level==1]
        if not examples:continue
        demo=examples[0]
        patch=repair(old,stable,demo)
        c=patch['code']
        seen=set().union(*(locate(t,c)[1] for t in train if (c,patch['old']) in t.outcome[2]))
        box=features(seen)[:4]
        row=[]
        for r in examples[1:]:
            q=r.inp
            if q.key==demo.inp.key:continue
            result={m:forecast(q,old,patch,box,demo,m) for m in ('row','col','box')}
            result['frozen']=replay(old,q)
            scores={}
            for m,(z,status) in result.items():
                # Post-hoc only. Union of actual and predicted locations for this color transition.
                mask=(q.x==c//16)&((z==c%16)|(r.y==c%16))
                scores[m]=dict(frame=bool(np.array_equal(z,r.y)),hash=frame_hash(z),
                               joint=bool(np.array_equal(z,r.y) and status==r.outcome[:2]),
                               inside=bool(np.array_equal(z[mask],r.y[mask])),
                               outside=bool(np.array_equal(z[~mask],r.y[~mask])))
            row.append(dict(key=q.key,target=frame_hash(r.y),predictions=scores))
        log[k]=dict(box=box,steps=row)
    cases=[r for v in log.values() for r in v['steps']]
    stats={m:{f:sum(r['predictions'][m][f] for r in cases) for f in ('frame','joint','inside','outside')}
           for m in ('frozen','row','col','box')}
    return dict(traces=log,report=stats,n=len(cases))


if __name__=='__main__':
    data=run(Path(sys.argv[1]))
    write(sys.argv[2],data)
    print(data['report'])
